#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""ЯЗЫКОВАЯ КАРТА ДОКУМЕНТАЦИИ — измерение, а не догадка.

ЗАЧЕМ. Первый замер покрытия переводами был сделан ПО ИМЕНИ ФАЙЛА и соврал:
`docs/CAPABILITIES.md`, `docs/PROJECT.md`, `docs/README.md` названы по-английски,
а написаны по-русски. Из «56 документов без русского» настоящих оказалось 14 —
и в обратную сторону дыра больше: 45 документов есть ТОЛЬКО на русском.
Классический класс этого проекта: гейт мерил не то, что думал.

ЧТО МЕРЯЕТ. Язык по СОДЕРЖИМОМУ (доля кириллицы среди букв), затем пары
по стволу имени (`X.md` / `X.ru.md` / `X.en.md`).

ТРИ СОСТОЯНИЯ, и только два из них — дефект:
  • `EN` / `RU`  — норма;
  • `MIX`        — файл переведён НАПОЛОВИНУ (дефект: читатель не знает, какой
                   версии верить);
  • ЛОЖЬ В ИМЕНИ  — `X.ru.md`, внутри которого английский (или наоборот)
                   (дефект: имя обещает одно, содержимое другое).

ПОЧЕМУ `--check` НЕ КРАСНЫЙ ИЗ-ЗА ОТСУТСТВУЮЩИХ ПЕРЕВОДОВ. 45+14 недостающих
версий — это работа, а не регрессия; гейт, который краснеет от объёма работы,
выключают через неделю. Поэтому `--check` падает только на ЛЖИ и ПОЛОВИНЕ,
а покрытие печатается числом, чтобы оно не могло «незаметно» ухудшиться.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# ВНУТРЕННИЕ РАБОЧИЕ ЗАПИСИ — НЕ ВИТРИНА. Вопрос «зачем нам история сессий на GitHub»
# справедлив: это handoff-записи и планы тактов. Они полезны тому, кто продолжает
# работу (это запись МЕТОДА, а не реклама), но переводить их бессмысленно дважды:
#   (а) они переписываются целиком каждую сессию — перевод устареет в тот же день;
#   (б) это 200+ КБ текста, который внешний читатель не открывает.
# Поэтому они названы явно и НЕ считаются пробелом покрытия. Молча исключить их
# было бы тем же враньём, что и молча их переводить.
INTERNAL = {
    "NEXT_SESSION": "handoff-запись сессии (переписывается целиком каждую сессию)",
    "PLAN_NEXT": "план следующего такта (рабочая запись)",
    "PLAN_takt22": "план такта 2.2 (историческая рабочая запись)",
    "PLAN_takt23": "план такта 2.3 (рабочая запись)",
    "PLAN_takt24": "план такта 2.4 (рабочая запись)",
    "PLAN_v2.5.3": "план цикла (историческая рабочая запись)",
    "PLAN_v2.6.4": "план цикла (историческая рабочая запись)",
    "PLAN_v2.7.2": "план цикла (историческая рабочая запись)",
    # ТЕХНИЧЕСКОЕ ОПИСАНИЕ ДЛЯ РАЗРАБОТЧИКА, а не витрина: 107 КБ описания архитектуры (L0–L5, формат .kimg байт-в-байт, CLI). Внешнему читателю нужен ПАСПОРТ и ГАЛЕРЕЯ; тот, кто будет собирать KERN, всё равно читает исходники и `CONTRACT.md`. Поэтому — внутренние, с названной причиной, а не «не успели».
    "PROJECT_SPECIFICATION": "техническое описание архитектуры для разработчика",
    "PROJECT": "обзор проекта для разработчика (дублирует шапку README)",
}


CYR = re.compile("[А-Яа-яЁё]")
DOCS = Path(__file__).resolve().parent.parent / "docs"

# ГЕНЕРИРУЕМЫЕ документы: их «перевод» бессмыслен — они пересобираются командой.
GENERATED = {
    "METRICS": "генерируется журналом измерений (§1–§N)",
    "CAPABILITY_STATUS": "журнал дефектов, растёт с каждым фиксом",
    "TEST_CATALOG": "генерируется `tools/gen_test_catalog.py`",
    "STATUS": "генерируется `tools/gen_status.py`",
    # СГЕНЕРИРОВАННЫЕ инструментами: перевод руками разъехался бы на первом же
    # прогоне — это дефект #653 с другого бока. Их двуязычность делается ПЕРЕВОДОМ
    # ГЕНЕРАТОРА (как #655 для галереи трофеев), а не копией текста.
    "COMPATIBILITY": "генерируется `tools/env_snapshot.py` (снимок окружения)",
    "WHY_ONLY_KERN": "генерируется `make head-to-head` (вердикты конкурентов)",
    "CONTRACT": "генерируется `tools/gen_contract.py` (уже двуязычен, #653)",

}


def prose_of(text: str) -> str:
    """Только ПРОЗА: блоки кода и строки таблиц выброшены.

    Квитанции (вывод `kernc`, `cargo test`, сообщения решателя) и таблицы фактов
    обязаны быть дословными — русская строка внутри английского документа это
    норма, а не «половина перевода». Первый замер этого не учитывал и объявил
    дефектными 20 документов из 147 — то есть снова измерил не то, что думал.
    Документ, состоящий ТОЛЬКО из таблицы, к этому моменту остаётся без букв —
    для него берём всё содержимое, иначе он превратился бы в «?».
    """
    def scan(drop_tables: bool) -> str:
        out, in_fence = [], False
        for line in text.splitlines():
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            if drop_tables and line.lstrip().startswith("|"):
                continue
            out.append(line)
        return "\n".join(out)

    body = scan(True)
    if sum(1 for c in body if c.isalpha()) < 200:
        body = scan(False)
    return body


def lang_of(path: Path) -> tuple[str, float]:
    try:
        text = prose_of(path.read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        return "?", 0.0
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "?", 0.0
    share = sum(1 for c in letters if CYR.match(c)) / len(letters)
    if share >= 0.35:
        return "RU", share
    if share <= 0.15:
        return "EN", share
    return "MIX", share


# ПАРЫ С РАЗНЫМИ ИМЕНАМИ В РАЗНЫХ ЯЗЫКАХ. Без этой карты `АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА`
# и `ANATOMY_OF_A_PROOF` считаются двумя разными документами, и число
# «не хватает перевода» ЗАВЫШАЕТСЯ — то есть замер снова врёт, только тише.
NAME_ALIASES = {
    "АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА": "ANATOMY_OF_A_PROOF",
    "ГАЛЕРЕЯ_ТРОФЕЕВ_И_ДОКАЗАТЕЛЬСТВ": "TROPHY_GALLERY",
    "КАК_ПОЛЬЗОВАТЬСЯ": "HOW_TO_USE",
    "ПАСПОРТ_ВОЗМОЖНОСТЕЙ": "CAPABILITY_PASSPORT",
    "КАК_ПРОВЕРИТЬ_ЗАКОН": "HOW_TO_CHECK_THE_LAW",
    "PROOF_SUMMARY": "PROOF_SUMMARY",
    "ПРОВЕРКА_ЧУЖИХ_ПРОЕКТОВ_2026-11-11": "OSS_PROJECTS_REVIEW_2026-11-11",
}


def stem_of(name: str) -> str:
    s = name[:-3] if name.endswith(".md") else name
    for suf in (".ru", ".en"):
        if s.endswith(suf):
            s = s[: -len(suf)]
            break
    return NAME_ALIASES.get(s, s)


def declared_lang(name: str) -> str | None:
    if name.endswith(".ru.md") or CYR.search(name):
        return "RU"
    if name.endswith(".en.md"):
        return "EN"
    return None


def main(argv: list[str]) -> int:
    check = "--check" in argv
    files = sorted(DOCS.glob("*.md"))
    by_stem: dict[str, dict[str, list[Path]]] = {}
    lies: list[str] = []
    mixed: list[str] = []

    for f in files:
        lang, share = lang_of(f)
        decl = declared_lang(f.name)
        if lang == "MIX":
            mixed.append(f"{f.name}: кириллицы {share:.0%} — файл переведён наполовину")
        if decl and lang in ("EN", "RU") and decl != lang:
            lies.append(f"{f.name}: имя обещает {decl}, содержимое {lang} ({share:.0%} кириллицы)")
        by_stem.setdefault(stem_of(f.name), {}).setdefault(lang, []).append(f)

    only_ru, only_en, pairs = [], [], []
    for stem, langs in sorted(by_stem.items()):
        gen = next((why for key, why in GENERATED.items() if key in stem), None)
        if gen is None:
            gen = next((why for key, why in INTERNAL.items() if key == stem), None)
        if "RU" in langs and "EN" in langs:
            pairs.append(stem)
        elif "RU" in langs:
            only_ru.append((stem, max(p.stat().st_size for p in langs["RU"]), gen))
        elif "EN" in langs:
            only_en.append((stem, max(p.stat().st_size for p in langs["EN"]), gen))

    print(f"[языковая карта] документов {len(files)} · двуязычных пар {len(pairs)}")
    print(f"[RU без EN] {len(only_ru)} · [EN без RU] {len(only_en)}")
    ru_work = [x for x in only_ru if not x[2]]
    en_work = [x for x in only_en if not x[2]]
    print(f"  внутренние рабочие записи (переводить не нужно): {len([x for x in only_ru + only_en if x[2]])}")
    print(f"  из них РАБОТЫ (без генерируемых и внутренних): RU->EN {len(ru_work)} "
          f"({sum(x[1] for x in ru_work) // 1024} КБ), EN->RU {len(en_work)} "
          f"({sum(x[1] for x in en_work) // 1024} КБ)")
    for stem, size, _ in sorted(en_work, key=lambda x: -x[1])[:5]:
        print(f"    EN->RU  {size // 1024:>4} КБ  {stem}")
    for stem, size, _ in sorted(ru_work, key=lambda x: -x[1])[:5]:
        print(f"    RU->EN  {size // 1024:>4} КБ  {stem}")

    bad = mixed + lies
    if bad:
        print("[ПРОВАЛ] файлы, которые врут о своём языке:")
        for line in bad:
            print("   -", line)
    if check and bad:
        return 1
    print("[OK] ни один файл не выдаёт половину перевода за перевод и не врёт именем")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
