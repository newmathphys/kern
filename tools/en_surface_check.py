#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""en_surface_check.py — ХРАПОВИК кириллицы на публичных EN-поверхностях (#769).

ЗАЧЕМ (ИЗМЕРЕНО 2026-12-19). `--lang en` принимается, но `tools/kern_contracts.py`
печатает русский текст: миграция на `kern_lang.t()` покрывала 18 сайтов при 728
литералах с кириллицей вне `t()`. Живой прогон `--xray --lang en` давал 114
кириллических символов. Публичные EN-поверхности при этом были засорены:
`smithery.yaml` 267, `docs/index.html` 176, `README.md` 455.

ЧТО СЧИТАЕТСЯ УТЕЧКОЙ. Только ПРОЗА. ДОСЛОВНЫЙ вывод CLI — не утечка: он
показывает, что инструмент реально печатает, и перевод его был бы ложью
(ровно поэтому земля `--diff-equiv` на сайте снабжена английским пересказом,
а не заменена им). Отсюда два режима:

  * `zero_prose` — кириллицы в прозе быть не должно ВООБЩЕ (маркетплейс, сайт,
    README). Verbatim-блоки маскируются и в счёт не входят, но их СОДЕРЖИМОЕ
    обязано быть помечено в файле как verbatim (это проверяет человек, а гейт
    считает только прозу);
  * `ratchet` — число фиксируется в базе `docs/en_surface_baseline.json`,
    расти ему НЕЛЬЗЯ (внутренний журнал дефектов чистится отдельным заходом).

ТРЕТЬЯ ПРОВЕРКА — ЖИВОЙ ВЫВОД (не текст). Файловый храповик не видит `print()`:
новый русский литерал без `kern_lang.t()` не меняет ни одного файла. Поэтому
гейт прогоняет контрольные фикстуры (`OUTPUT_CASES`) в ОБОИХ языках и требует
двух свойств сразу: `--lang en` печатает 0 кириллических символов, а маркер
контрпримера переведён в EN (`[COUNTEREXAMPLE]`) и НЕ переведён в RU
(`[КОНТРПРИМЕР]`) — см. `lang_parity_two_sided()`. Так «перевести RU целиком»
(ломает can-fail якоря) гейт не пропустит.

Запуск:
    python3 tools/en_surface_check.py            # проверка (rc=1 при утечке/росте)
    python3 tools/en_surface_check.py --write    # осознанно переписать базу
    python3 tools/en_surface_check.py --report   # числа по поверхностям, rc=0
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "docs" / "en_surface_baseline.json"
CYR = re.compile(r"[\u0400-\u04FF]")

# (путь, режим, причина)
SURFACES: tuple[tuple[str, str, str], ...] = (
    ("smithery.yaml", "zero_prose",
     "манифест маркетплейса Smithery — англоязычная витрина"),
    ("docs/index.html", "zero_prose",
     "публичный сайт; дословный вывод CLI маскируется как verbatim"),
    ("README.md", "zero_prose",
     "английский README; цитаты вывода CLI маскируются как verbatim"),
    ("glama.json", "zero_prose", "реестр MCP-каталога"),
    ("server.json", "zero_prose", "манифест MCP-сервера"),
    ("docs/CAPABILITY_STATUS.en.md", "ratchet",
     "внутренний журнал дефектов: чистится отдельным заходом, рост запрещён"),
)

# Маскируемые блоки: их содержимое — ДОСЛОВНЫЙ вывод, а не проза документа.
FENCE_MD = re.compile(r"^```.*?^```", re.S | re.M)
# ИНЛАЙН-КОД (`` `…` ``): цитата маркера вывода (`КОНТРПРИМЕР` = counterexample),
# имя файла (`docs/АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА.md`), значение поля. Это ЛИТЕРАЛ, а не
# проза: переводить его нельзя (иначе глоссарий перестанет объяснять реальный
# вывод). ИЗМЕРЕНО: без этой маски README показывал «207 утечек», из которых
# 207 — именно такие цитаты.
INLINE_MD = re.compile(r"`[^`\n]*`")
PRE_HTML = re.compile(r"<pre\b[^>]*>.*?</pre>", re.S | re.I)
CODE_HTML = re.compile(r"<code\b[^>]*>.*?</code>", re.S | re.I)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)


def prose_of(path: Path, text: str) -> str:
    """Текст БЕЗ дословных блоков: только проза/разметка документа."""
    suffix = path.suffix.lower()
    if suffix == ".md":
        return INLINE_MD.sub("", FENCE_MD.sub("", text))
    if suffix in (".html", ".htm"):
        return CODE_HTML.sub("", PRE_HTML.sub("", HTML_COMMENT.sub("", text)))
    return text


def count(rel: str) -> tuple[int, int]:
    """(кириллица в прозе, кириллица в дословных блоках)."""
    p = ROOT / rel
    if not p.exists():
        return 0, 0
    text = p.read_text(encoding="utf-8", errors="replace")
    prose = len(CYR.findall(prose_of(p, text)))
    total = len(CYR.findall(text))
    return prose, total - prose


def load_baseline() -> dict[str, int]:
    if not BASELINE.exists():
        return {}
    try:
        return {k: int(v) for k, v in (json.loads(BASELINE.read_text(encoding="utf-8"))
                                       .get("surfaces") or {}).items()}
    except (ValueError, OSError):
        return {}


# ЖИВОЙ ВЫВОД `--lang en` (в отличие от ТЕКСТА поверхностей выше — это прогон).
# ЗАЧЕМ ОТДЕЛЬНО. Храповик по файлам ловит утечку в документе, но не в ПЕЧАТИ:
# новый `print(f"...по-русски...")` без `kern_lang.t()` не меняет ни один файл и
# проходил бы мимо гейта. ИЗМЕРЕНО 2026-12-21 (до #769/б): живой `--xray --lang en`
# печатал 114/36/108/177/274 кириллических символа на пяти фикстурах — теперь 0.
# RU-ДЕФОЛТ НЕ ТРОГАЕТСЯ: на нём стоят can-fail якоря, поэтому проверка требует
# ОБА свойства (EN = 0 И RU = прежний вывод) — см. lang_parity_two_sided().
OUTPUT_CASES: tuple[tuple[str, str], ...] = (
    ("tests/fixtures/precision_buggy/buggy.py", "--xray"),
    ("tests/fixtures/precision_buggy/branch_flag_off.py", "--xray"),
    ("tests/fixtures/precision_clean/branch_flag.py", "--xray"),
    ("tests/fixtures/precision_buggy/buggy.rs", "--xray"),
    ("tests/fixtures/precision_buggy/buggy.c", "--xray"),
    ("tests/fixtures/precision_buggy/buggy.py", "--xray-none"),
)


def _run_case(rel: str, mode: str, lang: str) -> str:
    """stdout+stderr живого прогона `kern_contracts.py <mode> <fixture> --lang <lang>`."""
    import subprocess
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "kern_contracts.py"),
                        mode, str(ROOT / rel), "--lang", lang],
                       cwd=ROOT, capture_output=True, text=True, timeout=900)
    return r.stdout + r.stderr


def output_cyrillic() -> list[tuple[str, str, int]]:
    """(фикстура, режим, кириллица в `--lang en`); -1 = фикстуры нет."""
    rows: list[tuple[str, str, int]] = []
    for rel, mode in OUTPUT_CASES:
        if not (ROOT / rel).exists():
            rows.append((rel, mode, -1))
            continue
        rows.append((rel, mode, len(CYR.findall(_run_case(rel, mode, "en")))))
    return rows


def lang_parity_two_sided() -> list[str]:
    """ДВУСТОРОННЯЯ проверка языка вывода — оба свойства сразу.

    ЗАЧЕМ. Требование «EN без кириллицы» выполнимо и неправильным путём: если
    перевести RU-строку целиком (а не через `t(ru, en)`), EN станет чистым, но
    поедут can-fail якоря, которые смотрят на RU-дефолт. Поэтому гейт требует:

      1) `--lang en`  — 0 кириллических символов;
      2) маркер контрпримера ПЕРЕВЕДЁН в EN и НЕ переведён в RU:
         `[КОНТРПРИМЕР]` встречается в RU там же, где `[COUNTEREXAMPLE]` в EN.

    Свойство (2) — дешёвый структурный свидетель того, что RU-канал не тронут:
    он ловит и «перевели RU», и «сломали маркер в EN». Голден-файлы не нужны —
    байт-в-байт RU стерегут can-fail якоря, здесь не дублируем.
    """
    bad: list[str] = []
    for rel, mode in OUTPUT_CASES:
        if not (ROOT / rel).exists():
            continue
        ru, en = _run_case(rel, mode, "ru"), _run_case(rel, mode, "en")
        n_cyr = len(CYR.findall(en))
        if n_cyr:
            bad.append(f"{rel} {mode}: `--lang en` печатает кириллицу {n_cyr} "
                       f"(нужно 0) — переведите print-сайт через kern_lang.t(ru, en)")
        ru_ru = ru.count("[КОНТРПРИМЕР]")
        en_en = en.count("[COUNTEREXAMPLE]")
        if en.count("[КОНТРПРИМЕР]"):
            bad.append(f"{rel} {mode}: в `--lang en` остался RU-маркер "
                       f"`[КОНТРПРИМЕР]` (используйте _ce_tag())")
        if "[COUNTEREXAMPLE]" in ru:
            bad.append(f"{rel} {mode}: в `--lang ru` появился EN-маркер "
                       f"`[COUNTEREXAMPLE]` — RU-дефолт изменён")
        if ru_ru != en_en:
            bad.append(f"{rel} {mode}: маркеры не парны: RU `[КОНТРПРИМЕР]`×{ru_ru} "
                       f"≠ EN `[COUNTEREXAMPLE]`×{en_en}")
    return bad


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    base = load_baseline()
    rows: list[tuple[str, str, int, int, str]] = []
    bad: list[str] = []
    for rel, mode, why in SURFACES:
        prose, verb = count(rel)
        rows.append((rel, mode, prose, verb, why))
        if mode == "zero_prose":
            if prose:
                bad.append(f"{rel}: кириллицы в ПРОЗЕ {prose} (нужно 0) — {why}")
        else:
            ref = base.get(rel)
            if ref is None:
                bad.append(f"{rel}: нет базовой линии в {BASELINE.name} — "
                           f"зафиксируйте `--write` (сейчас {prose})")
            elif prose > ref:
                bad.append(f"{rel}: проза выросла {ref} -> {prose} "
                           f"(храповик: рост запрещён)")
    if "--report" in args or "--write" in args:
        print("EN-ПОВЕРХНОСТИ: кириллица в прозе / в дословных блоках")
        for rel, mode, prose, verb, _why in rows:
            print(f"  {rel:32s} {mode:10s} проза={prose:5d}  verbatim={verb:5d}")
    # ЖИВОЙ ВЫВОД: отдельный замер (это прогон, а не текст файла).
    out_rows = output_cyrillic()
    if "--report" in args or "--write" in args:
        print("EN-ВЫВОД `--lang en`: кириллица на контрольных фикстурах (нужно 0)")
        for rel, mode, n in out_rows:
            shown = "нет файла" if n < 0 else str(n)
            print(f"  {rel:44s} {mode:12s} кириллица={shown:>8s}")
    if "--write" in args:
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text(json.dumps(
            {"note": "храповик #769: проза EN-поверхностей не растёт",
             "surfaces": {rel: prose for rel, mode, prose, _v, _w in rows
                          if mode == "ratchet"}},
            ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"[OK] база записана: {BASELINE.relative_to(ROOT)}")
        return 0
    if "--report" in args:
        return 0
    # ДВУСТОРОННЯЯ проверка вывода: EN без кириллицы, RU без перевода.
    for b in lang_parity_two_sided():
        bad.append(b)
    if bad:
        for b in bad:
            print(f"[FAIL] {b}")
        print(f"\n[FAIL] en-surface-check: нарушений {len(bad)}. "
              f"Дословный вывод CLI переводить НЕЛЬЗЯ — правьте только прозу.")
        return 1
    print("[OK] EN-поверхности: проза без кириллицы, храповик не превышен, "
          "`--lang en` без кириллицы, маркеры парны")
    return 0


if __name__ == "__main__":
    sys.exit(main())
