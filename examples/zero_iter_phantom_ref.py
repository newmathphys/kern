# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
# Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
"""#723 ФАНТОМ-КОНТРОЛЬ (эталон): отличается от `zero_iter_phantom.py` ТОЛЬКО
внутри цикла (`acc += i + 1`), поэтому на пустом диапазоне они равны."""


def sum_to(n: int):
    acc = 0
    for i in range(n):
        acc += i + 1
    return acc
