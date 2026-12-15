# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
# Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
"""#723 REFERENCE: исправленное EvalPlus решение HumanEval/49 (`modp`)."""


def modp(n: int, p: int):
    res, x = 1, 2
    while n != 0:
        if n % 2 == 1:
            res = res * x % p
        x = x * x % p
        n //= 2
    return res % p
