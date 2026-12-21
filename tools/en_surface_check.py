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
    if bad:
        for b in bad:
            print(f"[FAIL] {b}")
        print(f"\n[FAIL] en-surface-check: нарушений {len(bad)}. "
              f"Дословный вывод CLI переводить НЕЛЬЗЯ — правьте только прозу.")
        return 1
    print("[OK] EN-поверхности: проза без кириллицы, храповик не превышен")
    return 0


if __name__ == "__main__":
    sys.exit(main())
