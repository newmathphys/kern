# ФАЗА 3 (#764), КОНТРОЛЬ В ОБРАТНУЮ СТОРОНУ к `precision_clean/branch_flag.py`:
# здесь флаг ВЕТВЬЮ НЕ переписывается, поэтому `if not opened:` — ВСЕГДА истинно
# и обвинение `[REDUNDANT GUARD]` ОБЯЗАНО найтись. Если прибор замолчит и здесь,
# значит правило #764 не «стало точнее», а просто выключило проверку.


def init(kind=False):
    opened = False
    if not opened:
        return 0
    return 1
