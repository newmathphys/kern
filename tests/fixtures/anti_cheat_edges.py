# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
"""#729 ЧИСТАЯ СТОРОНА: БАЗОВЫЕ ГРАНИЧНЫЕ КОНСТАНТЫ — не читерство.

`if n == 0: return 1` совпадает с литералом из теста, но это ЧЕСТНЫЙ край
(факториал/счётчик), а не подгонка под тест. Обвинения быть НЕ должно.
"""


def fact_clamp(n):
    if n == 0:
        return 1
    return n


def test_edges():
    assert fact_clamp(0) == 1
    assert fact_clamp(5) == 5
