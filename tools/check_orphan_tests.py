#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a license.
"""Сторож «тестов-сирот»: тест объявлен, но НИ ОДИН корень его не запускает.

ЗАЧЕМ: аудит нашёл, что `585 объявлений` ≠ `выполнено`. Тесты в файлах, не
достижимых из корневых модулей, — это мёртвый вес в метрике: число растёт,
покрытие нет.

КОРНИ (каждый — отдельный `zig test`): 
  src/test_root.zig, src/axes_test_root.zig, src/ledger_test_root.zig,
  src/core_test_root.zig, src/next/test_root.zig, src/compat.zig (запускается
  целью `make test`).

Импорты разрешаются ОТНОСИТЕЛЬНО каталога корня. Выход 1 при сиротах.
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOTS = [
    "src/test_root.zig",
    "src/axes_test_root.zig",
    "src/ledger_test_root.zig",
    "src/core_test_root.zig",
    "src/next/test_root.zig",
    "src/fault_root.zig",  # zig build test-fault
    "src/sim_test.zig",  # zig build (тесты симулятора)
    "src/compat.zig",  # запускается отдельной командой в `make test`
]

TEST_DECL = re.compile(r'^test "', re.M)
IMPORT = re.compile(r'@import\("([^"]+)"\)')


def main() -> int:
    files = {p.resolve(): len(TEST_DECL.findall(p.read_text(encoding="utf-8")))
             for p in pathlib.Path("src").rglob("*.zig")}
    files = {f: n for f, n in files.items() if n}

    covered: set[pathlib.Path] = set()
    for root in ROOTS:
        rp = pathlib.Path(root)
        if not rp.exists():
            print(f"[FAIL] корень не найден: {root}")
            return 1
        covered.add(rp.resolve())
        for name in IMPORT.findall(rp.read_text(encoding="utf-8")):
            # именованные модули (`compat`, `atomic`, `c_sqlite`) — не файлы
            cand = (rp.parent / name).resolve()
            if cand.exists():
                covered.add(cand)

    orphans = sorted((f, n) for f, n in files.items() if f not in covered)
    total = sum(files.values())
    reached = total - sum(n for _, n in orphans)
    if orphans:
        print(f"[FAIL] тестов-сирот: {len(orphans)} (объявлено {total}, "
              f"запускается {reached})")
        for f, n in orphans:
            print(f"   {f}  {n}")
        print("   ЛЕЧЕНИЕ: добавить файл в один из корней ROOTS (или в ROOTS).")
        return 1
    print(f"[OK] тестов-сирот нет: {total} объявлений достижимы из корней")
    return 0


if __name__ == "__main__":
    sys.exit(main())
