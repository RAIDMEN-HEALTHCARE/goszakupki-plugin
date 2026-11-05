"""Run: python3 -m unittest discover tests"""

import json
import subprocess
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks"))
import next_steps  # noqa: E402

SCRIPT = Path(__file__).parent.parent / "hooks" / "next_steps.py"
NOW = datetime(2026, 9, 18, 12, 0, tzinfo=next_steps.MSK)

# Trimmed from a live Get-KTRU-Details for 32.50.13.190-02616.
KTRU = {
    "code": "32.50.13.190-02616",
    "fields": {"Код по ОКПД2": "32.50.13.190: Инструменты …"},
    "classifiers": [
        {"Наименование классификатора": "Общероссийский классификатор продукции по видам экономической деятельности (ОКПД2)",
         "Значение классификатора": "32.50.22.195: Стенты"},
        {"Наименование классификатора": "НОМЕНКЛАТУРНАЯ КЛАССИФИКАЦИЯ МЕДИЦИНСКИХ ИЗДЕЛИЙ ПО ВИДАМ",
         "Значение классификатора": "155760: Стент для коронарных артерий …"},
        {"Наименование классификатора": "НОМЕНКЛАТУРНАЯ КЛАССИФИКАЦИЯ МЕДИЦИНСКИХ ИЗДЕЛИЙ ПО ВИДАМ",
         "Значение классификатора": "155800: Стент …"},
    ],
    "characteristics": [
        {"Наименование характеристики": "Диаметр стента (характеристика является обязательной для применения)"},
        {"Наименование характеристики": "Диаметр стента (характеристика является обязательной для применения)"},
        {"Наименование характеристики": "Материал стента (характеристика не является обязательной для применения)"},
    ],
}
ZAKUPKA = {"fields": {
    "Дата и время окончания срока подачи заявок": "22.09.2026 10:00 (МСК)",
    "Применение национального режима по ст. 14 Закона № 44-ФЗ": "…",
    "ИНН заказчика": "7714082636",
}}


def event(tool: str, response) -> dict:
    return {"hook_event_name": "PostToolUse", "tool_name": f"mcp__6a73eeb3-uuid__{tool}", "tool_response": response}


class NextSteps(unittest.TestCase):
    def test_ktru_names_kvmi_okpd2_and_mandatory_count(self):
        text = next_steps.hint(event("Get-KTRU-Details", KTRU), NOW)
        self.assertIn("КВМИ 155760, 155800", text)
        self.assertIn("ОКПД2 32.50.22.195", text)
        self.assertIn("Характеристик 2, обязательных 1", text)  # grouped by name, not by row

    def test_mcp_text_content_is_unwrapped(self):
        wrapped = [{"type": "text", "text": json.dumps(KTRU, ensure_ascii=False)}]
        self.assertIn("155760", next_steps.hint(event("Show-KTRU-Card", wrapped), NOW))

    def test_zakupka_deadline_countdown_and_closed(self):
        text = next_steps.hint(event("Get-Zakupka-Details", ZAKUPKA), NOW)
        self.assertIn("осталось 3 дн. 22 ч.", text)
        self.assertIn("нацрежим", text)
        late = next_steps.hint(event("Get-Zakupka-Details", ZAKUPKA), datetime(2026, 9, 23, tzinfo=next_steps.MSK))
        self.assertIn("закрыта", late)

    def test_deadline_offset_from_moscow(self):
        # 10:00 МСК+2 is 08:00 in Moscow: at 07:00 MSK one hour is left.
        text = next_steps.deadline("22.09.2026 10:00 (МСК+2)", datetime(2026, 9, 22, 7, 0, tzinfo=next_steps.MSK))
        self.assertIn("осталось 0 дн. 1 ч.", text)

    def test_rzn_status_only_from_status_fields(self):
        self.assertIsNotNone(next_steps.hint(event("Get-RZN-Details", {"status": "Аннулировано"}), NOW))
        # The same word in the intended-use text is not a status.
        self.assertIsNone(next_steps.hint(event("Get-RZN-Details", {"function": "прекращение кровотечения"}), NOW))

    def test_other_tools_and_garbage_are_silent(self):
        self.assertIsNone(next_steps.hint(event("Search-Zakupki", KTRU), NOW))
        run = subprocess.run([sys.executable, SCRIPT], input="not json", capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout), (0, ""))

    def test_script_prints_hook_json(self):
        run = subprocess.run([sys.executable, SCRIPT], input=json.dumps(event("Get-KTRU-Details", KTRU)),
                             capture_output=True, text=True)
        out = json.loads(run.stdout)
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        self.assertIn("155760", out["hookSpecificOutput"]["additionalContext"])


if __name__ == "__main__":
    unittest.main()


class AiTextMarkers(unittest.TestCase):
    def test_self_check(self):
        script = Path(__file__).parent.parent / "skills" / "ai-text-check" / "markers.py"
        run = subprocess.run([sys.executable, script, "--test"], capture_output=True, text=True)
        self.assertEqual(run.stdout.strip(), "ok", run.stderr)
