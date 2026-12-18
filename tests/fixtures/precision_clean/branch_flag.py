# ФАЗА 3 (#764): гард зависит от переменной, которой присваивают ВНУТРИ ветви.
# Такой гард НЕ избыточен: значение зависит от ветви, и `opened` бывает True.
# ИЗМЕРЕНО на `dateutil/tz/_tzfile.py:152` (`file_opened_here`): без этого
# правила прибор выдавал ложное `[REDUNDANT GUARD] (not false)`.
# Обязательство: находок 0.


def init(kind=False):
    opened = False
    if kind:
        opened = True
    if not opened:
        return 0
    return 1
