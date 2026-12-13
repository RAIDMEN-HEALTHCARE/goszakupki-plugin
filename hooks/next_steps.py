#!/usr/bin/env python3
"""PostToolUse hook: after a key procurement tool, tell the agent the next step the data calls for.

Reads the hook input on stdin, finds what the tool returned (КВМИ and ОКПД2 codes of a КТРУ
position, a notice's deadline, a certificate's status) and prints one `additionalContext` line.
Prints nothing when there is nothing to add: a hint the data does not support is noise.

The tool is matched by the part after the last `__`: a claude.ai connector is `mcp__<uuid>__…`
and the uuid changes whenever the connector is re-added.
"""

import json
import re
import sys
from datetime import datetime, timedelta, timezone

MSK = timezone(timedelta(hours=3))
# «22.09.2026 10:00 (МСК)», «01.10.2026 08:00 (МСК+2)» or a bare date.
DEADLINE_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})(?:\s+(\d{1,2}):(\d{2}))?(?:.*?МСК\s*([+-]\s*\d+))?")
CODE_RE = re.compile(r"^\s*([\d.]+)\s*:")


def walk(node):
    """Every dict in the response, including JSON that arrives as a string inside MCP text content."""
    if isinstance(node, str) and node.lstrip()[:1] in "{[":
        try:
            node = json.loads(node)
        except ValueError:
            return
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def classifier_codes(response, marker: str) -> list[str]:
    """Codes of the classifier rows whose name contains `marker` («НОМЕНКЛАТУРН», «ОКПД2»)."""
    codes = []
    for row in walk(response):
        if marker in str(row.get("Наименование классификатора", "")).upper():
            found = CODE_RE.match(str(row.get("Значение классификатора", "")))
            if found and found.group(1) not in codes:
                codes.append(found.group(1))
    return codes


def card_codes(response, key: str) -> list[str]:
    """Codes from Show-KTRU-Card's shaped `card` (`nkmi`, `okpd2`: lists of {code, …})."""
    codes = []
    for node in walk(response):
        entries = node.get(key)
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, dict) and entry.get("code") and entry["code"] not in codes:
                codes.append(entry["code"])
    return codes


def required_characteristics(response) -> tuple[int, int]:
    """(mandatory, all) characteristics, counted by name: ЕИС repeats a name per allowed range."""
    names = {}
    for row in walk(response):
        name = row.get("Наименование характеристики")
        if isinstance(name, str):
            names[name.split(" (характеристика")[0]] = "(характеристика является обязательной" in name
    return sum(names.values()), len(names)


def ktru(response) -> str | None:
    kvmi = classifier_codes(response, "НОМЕНКЛАТУРН") or card_codes(response, "nkmi")
    okpd2 = classifier_codes(response, "ОКПД2") or card_codes(response, "okpd2")
    hints = []
    if kvmi:
        hints.append(
            f"КВМИ {', '.join(kvmi)} → действующие РУ (аналоги): RZN Search-KVMI-Codes по каждому коду "
            "(recordId) → Search-RZN-Documents(nom_classifier_ids=[…]); называй производителей и страны."
        )
    if okpd2:
        hints.append(
            f"ОКПД2 {', '.join(okpd2)} → запреты, ограничения и преимущества по ст. 14 44-ФЗ: ищи ДЕЙСТВУЮЩИЕ "
            "акты через Pravo (Search-Legal-Acts, states=in_force/in_force_amended) и сверяй перечни по коду, "
            "не называй акты по памяти — перечни меняются несколько раз в год."
        )
    mandatory, total = required_characteristics(response)
    if total:
        hints.append(
            f"Характеристик {total}, обязательных {mandatory}: обязательные ТЗ указывает в пределах "
            "допустимых значений КТРУ, дополнительные — только с обоснованием в описании объекта закупки."
        )
    return " ".join(hints) or None


def deadline(text: str, now: datetime) -> str | None:
    found = DEADLINE_RE.search(text)
    if not found:
        return None
    day, month, year, hour, minute, shift = found.groups()
    tz = timezone(timedelta(hours=3 + int(shift.replace(" ", "")))) if shift else MSK
    at = datetime(int(year), int(month), int(day), int(hour or 23), int(minute or 59), tzinfo=tz)
    left = at - now
    if left.total_seconds() < 0:
        return f"Подача заявок закрыта ({text.strip()}): участвовать поздно, годится только для анализа."
    return f"Подача заявок до {text.strip()} — осталось {left.days} дн. {left.seconds // 3600} ч."


def zakupka(response, now: datetime) -> str | None:
    fields = next((node["fields"] for node in walk(response) if isinstance(node.get("fields"), dict)), {})
    hints = []
    closing = next((v for k, v in fields.items() if "окончания срока подачи" in k.lower() and v), None)
    if closing and (line := deadline(str(closing), now)):
        hints.append(line)
    if any("национального режима" in k for k in fields):
        hints.append("В извещении применён нацрежим (ст. 14): проверь по ОКПД2/КТРУ позиций, какая мера и чем "
                     "подтверждается происхождение.")
    inn = fields.get("ИНН заказчика")
    if inn:
        # ЕИС has no working customer filter: search the customer by name; the ИНН is for rus-profile.
        hints.append(f"История заказчика (ИНН {inn}): Search-Contracts по его названию — у кого и почём он уже "
                     "покупал; фильтра по ИНН заказчика в ЕИС нет.")
    hints.append("ТЗ: Get-Documents(kind=zakupka) → Read-Document (mode=tables для таблиц характеристик).")
    return " ".join(hints)


def rzn(response) -> str | None:
    # Only status fields: the words also occur in instructions and intended-use text.
    statuses = " ".join(str(v) for node in walk(response) for k, v in node.items() if "status" in k.lower()
                        or "статус" in k.lower()).lower()
    if re.search(r"аннулир|прекращ|приостанов|истек|cancel|expired", statuses):
        return ("В ответе есть признак недействующего РУ (аннулировано/приостановлено/истекло): проверь статус "
                "через Get-RZN-Registry-Statement до того, как ссылаться на это РУ в заявке.")
    return None


HANDLERS = {
    "Get-KTRU-Details": lambda r, now: ktru(r),
    "Show-KTRU-Card": lambda r, now: ktru(r),
    "Get-Zakupka-Details": zakupka,
    "Show-Zakupka-Card": zakupka,
    "Get-RZN-Details": lambda r, now: rzn(r),
    "Show-RZN-Card": lambda r, now: rzn(r),
}


def hint(event: dict, now: datetime) -> str | None:
    tool = str(event.get("tool_name", "")).rsplit("__", 1)[-1]
    handler = HANDLERS.get(tool)
    return handler(event.get("tool_response"), now) if handler else None


def main() -> None:
    try:
        event = json.load(sys.stdin)
        text = hint(event, datetime.now(MSK))
    except Exception:  # a hint is optional; a broken one must never break the tool call
        return
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}},
                         ensure_ascii=False))


if __name__ == "__main__":
    main()
