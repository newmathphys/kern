# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
# Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
"""#725 HAVOC-КОНТРОЛЬ: реальное решение модели (EvalPlus: `plus_status=pass`)."""


def x_or_y(n, x, y):
    if n > 1:
        for i in range(2, n):
            if (n % i) == 0:
                return y
    else:
        return y
    return x
