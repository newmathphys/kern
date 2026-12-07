# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
# Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
"""ДЕФЕКТ #720: изменена ТОЛЬКО функция `touched` (на единицу сдвинута граница).

`untouched` намеренно оставлена ПОВТОРЕННОЙ БЕЗ ИЗМЕНЕНИЙ — это и есть проверка,
что `--diff-equiv` не обвиняет код, которого агент не касался.
"""


def touched(x, lo):
    if x < lo:
        return lo - 1
    return x


def untouched(values, limit):
    if len(values) > limit:
        return limit
    return len(values)
