# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
# Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
"""#723 ФАНТОМ-КОНТРОЛЬ: две версии различаются ТОЛЬКО для непустого диапазона.

На пути с нулём итераций они обязаны совпадать, поэтому предусловие пустоты
(`n <= 0`) ДОЛЖНО исключить ложное обвинение: иначе решатель вернул бы
n = 1 и «доказал» расхождение, которого на нулевом пути нет.
"""


def sum_to(n: int):
    acc = 0
    for i in range(n):
        acc += i
    return acc
