# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
# Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
"""#725 HAVOC-КОНТРОЛЬ (эталон): реальный HumanEval/150 `x_or_y`.

Вложенный `def is_prime` с генератором НЕ инлайнится и превращается в
`_havoc_k`. Два независимых havoc всегда «различны», поэтому нулевой путь
«доказывал» расхождение, которого в Python НЕТ (EvalPlus: `plus_status=pass`).
Гейт требует: обвинения НЕТ.
"""


def x_or_y(n, x, y):
    def is_prime(a):
        return not (a < 2 or any(a % x == 0 for x in range(2, int(a ** 0.5) + 1)))
    return x if is_prime(n) else y
