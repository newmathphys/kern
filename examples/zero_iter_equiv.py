# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
# Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
"""#723 CLEAN: та же линейная логика, но с `% p` в конце — эквивалентна ref
на пути с нулём итераций, поэтому обвинения быть НЕ должно."""


def modp(n: int, p: int):
    ret = 1
    for _ in range(n):
        ret = (2 * ret) % p
    return ret % p
