# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
# Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
"""#723 BUGGY: реальное решение модели nemotron-4b-sft (дамп
`abhilash1910/nemosmith-evalplus-samples`). Штатные тесты HumanEval зелёные
(`base_status=pass`), EvalPlus поймал на `plus_fail_tests=[[0, 1]]`:
при n = 0 цикл не исполняется, и функция возвращает 1 вместо 0."""


def modp(n: int, p: int):
    ret = 1
    for _ in range(n):
        ret = (2 * ret) % p
    return ret
