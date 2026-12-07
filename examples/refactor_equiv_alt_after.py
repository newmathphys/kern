# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
# Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
"""Положительный контроль SMT (долг #720): тот же `pick`, но текст ДРУГОЙ.

`if b <= a: return b` — та же минимальная из двух, записанная иначе. Ранний
выход #713/#720 здесь НЕ срабатывает (тела различаются), поэтому вердикт
EQUIVALENT может дать только решатель.
"""


def pick(a, b):
    if b <= a:
        return b
    return a
