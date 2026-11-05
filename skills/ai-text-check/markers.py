#!/usr/bin/env python3
"""Density of AI-writing markers in a text (ru + en), per 1000 words.

    python3 markers.py text.txt        # or: pbpaste | python3 markers.py -
    python3 markers.py --test

Counts word-boundary matches of the marker phrases from SKILL.md and the hard artifacts
(oaicite, utm_source=chatgpt, unfilled [placeholders], Markdown). A count is a lead for
reading, not a verdict: one or two hits mean nothing on their own.
"""

import json
import re
import sys
from collections import Counter

# Strong: chat leftovers and artifacts. Almost never written by a person by accident.
STRONG = [
    r"contentReference\[oaicite", r"oaicite", r"utm_source=(?:chatgpt|openai)", r"turn\d+search\d+",
    r"\[(?:ваше|ваш|укажите|вставьте|опишите|your|insert|describe)[^\]]{0,60}\]",
    r"надеюсь, это поможет", r"i hope this helps", r"хотите, я", r"would you like me to",
    r"отличный вопрос", r"great question", r"по состоянию на (?:мою )?дату (?:обучения|отсечки)",
    r"as of my (?:last )?(?:knowledge )?(?:update|cutoff)",
]
# Medium/weak: vocabulary and formulas. Literal phrases, word boundaries.
VOCAB = [
    # ru
    "играет ключевую роль", "играет важную роль", "играет значительную роль", "ключевой", "ключевую",
    "подчёркивает", "подчеркивает", "подчёркивая", "подчеркивая", "является свидетельством",
    "служит напоминанием", "символизирует", "уникальный", "уникальное", "богатое наследие",
    "богатую историю", "многогранный", "в современном мире", "стоит отметить", "важно отметить",
    "необходимо отметить", "в заключение", "подводя итог", "погрузиться в", "раскрыть потенциал",
    "неотъемлемой частью", "неотъемлемая часть", "представляет собой", "служит", "выступает",
    "не только", "несмотря на", "сталкивается с", "отражая", "демонстрируя", "способствуя",
    "в самом сердце", "может похвастаться", "живописн",
    # en
    "additionally", "boasts", "bolstered", "crucial", "delve", "emphasizing", "enduring", "garner",
    "intricate", "interplay", "landscape", "meticulously", "pivotal", "underscore", "underscores",
    "tapestry", "testament", "vibrant", "align with", "enhance", "fostering", "foster", "highlighting",
    "showcasing", "leverage", "multifaceted", "nestled", "in the heart of", "renowned",
    "groundbreaking", "stands as", "serves as", "not just", "not only", "it is important to note",
    "in conclusion", "in summary", "despite its",
]
MARKDOWN = [r"\*\*[^*\n]+\*\*", r"(?m)^#{1,6} ", r"(?m)^---+$", r"\[[^\]\n]+\]\(https?://", r"```"]


def words(text: str) -> int:
    return len(re.findall(r"\w+", text))


def count(text: str) -> dict:
    low = text.lower()
    vocab = Counter()
    for phrase in VOCAB:
        hits = len(re.findall(rf"(?<!\w){re.escape(phrase)}\w*", low))
        if hits:
            vocab[phrase] = hits
    strong = {p: n for p in STRONG if (n := len(re.findall(p, low)))}
    markdown = {p: n for p in MARKDOWN if (n := len(re.findall(p, text)))}
    n_words = words(text) or 1
    return {
        "words": n_words,
        "markers_per_1000_words": round(sum(vocab.values()) * 1000 / n_words, 1),
        "top_markers": vocab.most_common(15),
        "strong_artifacts": strong,
        "markdown": markdown,
        "em_dashes_per_1000_words": round(text.count("—") * 1000 / n_words, 1),
    }


def test() -> None:
    human = "Иванов родился в 1950 году в Туле. Он работал на заводе и умер в 2001 году."
    ai = ("Город играет ключевую роль в регионе, подчёркивая богатое наследие. Стоит отметить, что он "
          "не только красив, но и уникальный. Надеюсь, это поможет! **Итог:** [Вставьте дату]")
    h, a = count(human), count(ai)
    assert h["markers_per_1000_words"] == 0 and not h["strong_artifacts"], h
    assert a["markers_per_1000_words"] > 100 and len(a["strong_artifacts"]) == 2 and a["markdown"], a
    assert count("Additionally, it underscores the tapestry.")["markers_per_1000_words"] > 0
    print("ok")


def main() -> None:
    if sys.argv[1:] == ["--test"]:
        return test()
    source = sys.stdin if sys.argv[1:] in ([], ["-"]) else open(sys.argv[1], encoding="utf-8")
    print(json.dumps(count(source.read()), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
