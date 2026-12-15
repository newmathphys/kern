# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
# Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
"""ДЕФЕКТ #720: контроль на уровне ОТДЕЛЬНОЙ функции, а не файла.

Файл изменился (значит проверка #713 «исходники идентичны» не срабатывает), но
`untouched` в обеих версиях ОДИН И ТОТ ЖЕ. `--diff-equiv` обязан:
  * увидеть расхождение в `touched`   (DIVERGED);
  * НЕ обвинять `untouched`           (тело идентично -> EQUIVALENT до решателя).
ИЗМЕРЕНО на PR `microsoft/apm#5821`: без этого правила 4 из 4 «расхождений»
приходились на функции, которых никто не касался.
"""


def touched(x, lo):
    if x < lo:
        return lo
    return x


def untouched(values, limit):
    if len(values) > limit:
        return limit
    return len(values)
