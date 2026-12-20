#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""canfail_summary.py — АГРЕГАТ сводок шардов `canfail --jobs N`.

ЗАЧЕМ (дефект #766, ИЗМЕРЕНО 2026-12-18). С `--jobs 4` каждый воркер печатает
СВОЙ `ИТОГ:` (он видит только свою долю кейсов), а `ci.sh` показывает лишь
5 последних строк стадии. В результате из лога читалось «не-вакуумных 68» —
число ОДНОГО шарда, а не 277 по контуру. Число без агрегата хуже отсутствия
числа: его цитируют как итог.

ЧТО ДЕЛАЕТ. Печатает все сводки по порядку и их АРИФМЕТИЧЕСКУЮ СУММУ.
НИЧЕГО не решает: код возврата всегда 0, вердикт даёт сам харнесс
(`rc` = максимум по шардам). Это отчёт, а не гейт — поэтому он не может
ни скрыть падение, ни выдумать «зелено».

Запуск: python3 tools/canfail_summary.py <лог>
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# `ИТОГ: не-вакуумных 277 | ВАКУУМНЫХ 0 | ГРЯЗНЫХ 0 | ЛОЖНЫХ СРАБАТЫВАНИЙ ХАРНЕССА 0 | ОШИБОК КЕЙСОВ 0 | пропущено 1`
RE_TOTAL = re.compile(
    r"^ИТОГ:\s*не-вакуумных\s+(\d+)\s*\|\s*ВАКУУМНЫХ\s+(\d+)\s*\|\s*ГРЯЗНЫХ\s+(\d+)"
    r"\s*\|.*?ОШИБОК КЕЙСОВ\s+(\d+)\s*\|\s*пропущено\s+(\d+)", re.M)


def parse(text: str) -> list[tuple[int, int, int, int, int]]:
    """Все сводки в порядке появления: (не-вакуумных, вакуумных, грязных, ошибок, пропущено)."""
    return [tuple(int(g) for g in m.groups()) for m in RE_TOTAL.finditer(text)]  # type: ignore[misc]


# `[SKIP] <имя> <описание> (предусловие не выполнено)` — имя кейса и причина.
RE_SKIP = re.compile(r"^\s*\[SKIP\]\s+(\S+)\s*(.*)$", re.M)


def skipped_cases(text: str) -> list[tuple[str, str]]:
    """ИМЕНА пропущенных кейсов.

    ЗАЧЕМ (дефект #766, измерено 2026-12-18): счётчик `пропущено N` без имён
    прячет РАЗНИЦУ между прогонами — последовательный давал «277 | 1», шардовый
    «276 | 2», и по числам нельзя было понять, какой кейс выпал и почему.
    Пропуск без имени — это молчание, а не отчёт.
    """
    out = []
    for m in RE_SKIP.finditer(text):
        name, why = m.group(1), m.group(2).strip()
        if name != "canfail":            # служебные строки самого харнесса
            out.append((name, why[:120]))
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("употребление: canfail_summary.py <лог>")
        return 0
    path = Path(argv[1])
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"[i] сводку не прочитать ({exc}) — см. хвост лога")
        return 0
    rows = parse(text)
    if not rows:
        print("[i] сводок «ИТОГ:» в логе нет (стадия прервана?) — см. хвост лога")
        return 0
    if len(rows) == 1:
        n, v, g, e, s = rows[0]
        print(f"[i] canfail: не-вакуумных {n} | ВАКУУМНЫХ {v} | ГРЯЗНЫХ {g} | "
              f"ОШИБОК КЕЙСОВ {e} | пропущено {s}")
        for nm, why in skipped_cases(text):
            print(f"      · пропущен {nm}: {why or 'без причины'}")
        return 0
    for i, (n, v, g, e, s) in enumerate(rows, 1):
        print(f"[i] шард {i}/{len(rows)}: не-вакуумных {n} | ВАКУУМНЫХ {v} | "
              f"ГРЯЗНЫХ {g} | ОШИБОК {e} | пропущено {s}")
    n = sum(r[0] for r in rows)
    v = sum(r[1] for r in rows)
    g = sum(r[2] for r in rows)
    e = sum(r[3] for r in rows)
    s = sum(r[4] for r in rows)
    print(f"[i] АГРЕГАТ по {len(rows)} шардам: не-вакуумных {n} | ВАКУУМНЫХ {v} | "
          f"ГРЯЗНЫХ {g} | ОШИБОК КЕЙСОВ {e} | пропущено {s}")
    sk = skipped_cases(text)
    if sk:
        print(f"[i] ПРОПУЩЕННЫЕ КЕЙСЫ ({len(sk)}) — имя и причина:")
        for nm, why in sk:
            print(f"      · {nm}: {why or 'без причины'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
