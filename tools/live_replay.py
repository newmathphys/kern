#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""ОКНО №15: Live Replay, ведомый моделью Z3 (краевой конструктор входов).

ЗАЧЕМ. Окно №14 показало разрыв: `--xray` находит край (kern_len_xs = 0,
period = 0), а реплей подавал норму ([1.0, 2.0, 3.0]) и не мог воспроизвести
путь падения — 43 находки ушли в OTHER не потому, что Z3 наврал, а потому
что харнесс выбросил сам контрпример.

КОНТРАКТ МОДУЛЯ:
    build(model, params, kinds) -> dict аргументов СТРОГО легальных типов;
    run(finding) -> (verdict, detail), где verdict ∈
        CONFIRMED       легальные типы + ровно обещанный класс исключения;
        GUARDED_RAISE   функция штатно отвергла вход (ValueError и т.п.);
        SURVIVED        вызов отработал без падения;
        NOT_REPLAYABLE  легальный вход построить нельзя (внешний тип).

ЗАКОН ЛЕГАЛЬНОСТИ (урок finta.PSAR): `None` вместо коллекции/DataFrame —
нарушение контракта типа, а не край. Пустая коллекция, ряд длины 0/1 и
плоский ряд (high == low) — законные краевые данные предметной области.
"""
from __future__ import annotations

import ast
import importlib
import importlib.util
import inspect
import io
import json
import re
import sys
from pathlib import Path

WANT = {"div0": "ZeroDivisionError", "bounds": "IndexError",
        "none_attr": "AttributeError", "none_type": "TypeError"}

LINE_CRASH = re.compile(
    r"^(.*?):\s*\[(CRASH|BOUNDS) PATH\]\s+(\w+):\s+(?:строка|line)\s+(\d+)\s+—\s+(.*)$")
LINE_CRASH_BARE = re.compile(
    r"^\s*\[(CRASH|BOUNDS) PATH\]\s+(\w+):\s+(?:строка|line)\s+(\d+)\s+—\s+(.*)$")
LINE_BOUNDS_BARE = re.compile(
    r"^\s*\[BOUNDS PATH\]\s+(\w+):\s+`(.*?)`\s+\((?:строка|line)\s+(\d+)\)\s+—\s+(.*)$")
LINE_BOUNDS = re.compile(
    r"^(.*?):\s*\[BOUNDS PATH\]\s+(\w+):\s+`(.*?)`\s+\((?:строка|line)\s+(\d+)\)\s+—\s+(.*)$")
# ДЕФЕКТ #773: номер строки может стоять В КОНЦЕ сообщения — `… (строка N)`.
# Так его отдаёт C-like путь, не меняя начало сообщения (якоря can-fail целы).
# Без этого правила `--xray` по Rust давали находки, которых парсер не видел:
# охотник считал «0 находок», хотя детекторы срабатывали.
LINE_CRASH_TAIL = re.compile(
    r"^\s*\[(CRASH|BOUNDS) PATH\]\s+(\w+):\s+(.*?)\s*\((?:строка|line)\s+(\d+)\)\s*$")
MODEL = re.compile(r"([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(-?\d+)")


def parse_findings(text: str, default_path: str = "") -> list:
    """Строки `--xray` -> [{'path','kind','fn','line','text','model'}] (без дублей)."""
    out, seen = [], set()
    for raw in text.splitlines():
        raw = raw.strip()
        m = LINE_CRASH.match(raw)
        if m:
            path, cls, fn, line, text = m.groups()
        else:
            m = LINE_BOUNDS.match(raw)
            if m:
                path, fn, _expr, line, text = m.groups()
                cls = "BOUNDS"
            else:
                mb = LINE_BOUNDS_BARE.match(raw)
                if mb:
                    fn, _expr, line, text = mb.groups()
                    path, cls = default_path, "BOUNDS"
                else:
                    mb = LINE_CRASH_BARE.match(raw)
                    if not mb:
                        # #773: строка в конце — `[CRASH PATH] fn: текст (строка N)`.
                        mt = LINE_CRASH_TAIL.match(raw)
                        if not mt:
                            continue
                        cls, fn, text, line = mt.groups()
                        path = default_path
                    else:
                        cls, fn, line, text = mb.groups()
                        path = default_path
        if cls == "BOUNDS":
            kind = "bounds"
        elif "деление на ноль" in text or "division by zero" in text:
            kind = "div0"
        elif "разыменование None" in text or "None dereference" in text:
            kind = "none_attr" if "AttributeError" in text else "none_type"
        else:
            kind = "other"
        model = {}
        # Маркер двуязычен: RU-дефолт `[КОНТРПРИМЕР]`, EN-режим `[COUNTEREXAMPLE]`
        # (#769/б). Парсер обязан понимать оба: иначе прогон в EN терял бы модели.
        _tag = "КОНТРПРИМЕР" if "КОНТРПРИМЕР" in text else "COUNTEREXAMPLE"
        if _tag in text:
            body = text.split(_tag, 1)[1]
            model = {k: int(v) for k, v in MODEL.findall(body)}
        key = (path.strip(), fn, int(line), kind)
        if key in seen:
            continue
        seen.add(key)
        out.append({"path": path.strip(), "kind": kind, "fn": fn,
                    "line": int(line), "text": text, "model": model})
    return out

DICT_METHODS = ("get", "items", "keys", "values", "setdefault", "popitem")
ITER_CALLS = ("len", "max", "min", "sum", "sorted", "list", "set", "tuple", "iter", "next")


def _container_role(node, name):
    """Чем параметр является в теле: 'dict' | 'seq' | '' (роль не видна)."""
    role = ""
    for sub in ast.walk(node):
        if (isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name)
                and sub.value.id == name and sub.attr in DICT_METHODS):
            return "dict"
        if (isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name)
                and sub.value.id == name
                and sub.attr in ("shape", "ndim", "dtype", "astype", "size", "reshape")):
            # ОКНО №38: доступ к массивному атрибуту — это ndarray, а не список
            # (урок resampler.py: `.shape` проверяется в хелпере, tb=9).
            return "ndarray"
        if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name)
                and sub.func.id in ITER_CALLS
                and any(isinstance(a, ast.Name) and a.id == name for a in sub.args)):
            role = "seq"
        if (isinstance(sub, (ast.For, ast.comprehension))
                and isinstance(sub.iter, ast.Name) and sub.iter.id == name):
            role = "seq"
        if (isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Name)
                and sub.value.id == name):
            role = "seq"
    return role


FILL = {"str": "abc", "int": 3, "float": 1.5, "bool": True,
        "list": [1.0, 2.0, 3.0], "dict": {"a": 1}, "tuple": (1, 2)}
OHLC = ("open", "high", "low", "close", "volume")


_LAST_IMPORT_ERROR = [""]   # причина отказа импорта, НЕ теряется

def load_target(path):
    """Импорт мишени как части её пакета (относительные импорты иначе падают)."""
    p = Path(path).resolve()
    parts, cur = [p.stem], p.parent
    while (cur / "__init__.py").exists():
        parts.insert(0, cur.name)
        cur = cur.parent
    if str(cur) not in sys.path:
        sys.path.insert(0, str(cur))
    dotted = ".".join(parts)
    # КЭШ МОДУЛЕЙ (найдено в Окне №18): два разных `guard_target.py` из разных
    # temp-каталогов получали имя одно и то же -> второй вызов видел ПЕРВЫЙ
    # файл, резолвер не находил тело и отдавал NOT_REPLAYABLE. Сбрасываем.
    for _k in [k for k in sys.modules if k == dotted or k.startswith(dotted + ".")]:
        sys.modules.pop(_k, None)
    old = sys.stdout
    sys.stdout = io.StringIO()
    try:
        return importlib.import_module(dotted)
    except Exception as exc:  # noqa: BLE001 — причина нужна вызывающему
        # ИЗМЕРЕНО (#60, 21 из 21 NOT_REPLAYABLE): причина была «import_failed» без
        # подробностей, и потолок был НЕ ДЕЙСТВУЕМ: нельзя отличить отсутствующий
        # пакет (ставится за минуту) от синтаксической ошибки (не ставится вообще).
        _LAST_IMPORT_ERROR[0] = "%s: %s" % (type(exc).__name__, exc)
        return None
    finally:
        sys.stdout = old


def _series_maker():
    try:
        import pandas as pd
        return pd
    except Exception:
        return None


def frame(k: int, flat: bool = False):
    """OHLC длины k. flat=True — нулевая волатильность (high == low)."""
    pd = _series_maker()
    if pd is None:
        return None
    if flat:
        base = [10.0] * k
        return pd.DataFrame({c: list(base) for c in OHLC})
    return pd.DataFrame({
        "open": [1.0 + i for i in range(k)],
        "high": [2.0 + i for i in range(k)],
        "low": [0.5 + i for i in range(k)],
        "close": [1.5 + i for i in range(k)],
        "volume": [10.0 + i for i in range(k)]})


def _by_ann(name, ann, k, flat):
    """Легальное значение ровно длины k по аннотации (None = не знаем тип)."""
    a = ann or ""
    # ОКНО №36: научные и финансовые пакеты принимают массивы и Decimal —
    # без этого десятки кандидатов уходили в NOT_REPLAYABLE.
    if "ndarray" in a or "NDArray" in a or "np." in a or name in ("arr", "xs", "values") and "numpy" in a:
        try:
            import numpy as np
            return np.full(k, 10.0) if flat else np.zeros(k, dtype=float)
        except Exception:
            return None
    if "Decimal" in a:
        try:
            from decimal import Decimal
            return Decimal("0") if k == 0 else (Decimal("10") if flat else Decimal("1"))
        except Exception:
            return None
    if "Fraction" in a:
        try:
            from fractions import Fraction
            return Fraction(0) if k == 0 else Fraction(1)
        except Exception:
            return None
    if "DataFrame" in a or name in ("ohlc", "df", "data") and "Series" in a:
        return frame(k, flat)
    if "Series" in a:
        pd = _series_maker()
        return None if pd is None else pd.Series([10.0 if flat else 1.0 + i for i in range(k)])
    if a.startswith("str") or "str" in a:
        return "a" * k
    if "tuple" in a or "Tuple" in a:
        return tuple([1] * k)
    if "dict" in a or "Dict" in a:
        return {i: 1 for i in range(k)}
    if "list" in a or "List" in a or "Sequence" in a or "ndarray" in a:
        return [10.0] * k if flat else [1.0 + i for i in range(k)]
    return None


def build(finding, sig, flat=False, force_empty=False):
    """Аргументы из модели Z3. Возврат: (kwargs, blocked) — blocked = нелегальные."""
    if isinstance(sig, dict):          # Окно №23: нужен и AST-узел тела
        sig_node = sig
        names, anns, defs = sig["names"], sig["anns"], sig["defs"]
    else:
        sig_node, (names, anns, defs) = None, sig
    model = dict(finding.get("model") or {})
    hint = ""
    m = re.search(r":\s*(\w+)\s*==\s*0", finding["text"])
    if m:
        hint = m.group(1)
    out, blocked = {}, []
    for n in names:
        k = model.get("kern_len_" + n)
        if k is not None:
            k = 0 if force_empty else max(int(k), 0)
            v = _by_ann(n, anns.get(n), k, flat)
            if v is None:
                # ОКНО №40: ПЕРЕХВАТ ИСПРАВЛЕН. Раньше для неаннотированного
                # параметра здесь сразу строился список и ветка ndarray не
                # достигалась (находка x=[] при role=ndarray, has_numpy=True).
                role0 = _container_role(sig_node.get("node"), n) if sig_node else ""
                if role0 == "ndarray" or (sig_node and sig_node.get("has_numpy")):
                    arr = _by_ann(n, "ndarray", k, flat)
                    if arr is None:
                        # numpy недоступен: НИКОГДА не подменяем массив списком.
                        blocked.append(n + "(numpy)")
                        continue
                    out[n] = arr
                    continue
                v = [10.0] * k if flat else [1.0 + i for i in range(k)]
            out[n] = v
            continue
        ann = anns.get(n, "")
        # ЗАКОН ЛЕГАЛЬНОСТИ: `ohlc = 0` из модели НЕ заменяет DataFrame —
        # скаляр вместо коллекции нарушает контракт типа (урок finta.PSAR).
        if "DataFrame" in ann or "Series" in ann:
            k0 = model.get("kern_len_" + n, 5)
            v = _by_ann(n, ann, max(int(k0), 0), flat)
            if v is None:
                blocked.append(n + "(frame)")
            else:
                out[n] = v
            continue
        if not ann:
            role = _container_role(sig_node.get("node"), n) if sig_node else ""
            if role == "dict":
                out[n] = {}
                continue
            if role == "seq":
                # ОКНО №39: в модуле с numpy пробуем МАССИВ той же длины из модели
                # Z3 (kern_len_<p>), а не константу: иначе проверяется «всё хорошо».
                if sig_node and sig_node.get("has_numpy"):
                    kk = model.get("kern_len_" + n, 0)
                    v = _by_ann(n, "ndarray", max(int(kk), 0), flat)
                    if v is not None:
                        out[n] = v
                        continue
                out[n] = []
                continue
            if role == "ndarray":
                v = _by_ann(n, "ndarray", 3, flat)
                if v is None:
                    blocked.append(n + "(ndarray)")
                    continue
                out[n] = v
                continue
        # КЛАСС в аннотации (например `_ParsingState`) нельзя заменить нулём:
        # скаляр вместо объекта даёт ложный CONFIRMED (случай click._match_short_opt).
        _root = (ann.split("[")[0] or "").strip().lstrip("_")
        if (_root and _root[0].isupper()
                and _root not in ("DataFrame", "Series")
                and not any(k in ann for k in ("List", "Dict", "Tuple", "Optional"))):
            blocked.append(n + "(" + _root + ")")
            continue
        if n in model:
            v = int(model[n])
            out[n] = float(v) if "float" in ann else v
            continue
        if n == hint:
            out[n] = 0.0 if "float" in ann else 0
            continue
        root = (ann.split("[")[0] or "").strip()
        # Окно №31: аннотация вида `_ParsingState` (свой класс) — НЕ повод
        # подставлять 0. Скаляр вместо объекта класса даёт ложный CONFIRMED
        # (ровно случай click._match_short_opt). Честный отказ важнее трофея.
        if root in FILL:
            out[n] = FILL[root]
        elif n in defs and defs[n] == "None":
            # `x=None` в сигнатуре — это и есть законный край для nullable:
            # подача None НЕ нарушает контракт типа (в отличие от коллекции).
            out[n] = None
        else:
            out[n] = 0
    return out, blocked


def _has_numpy(tree) -> bool:
    """ОКНО №39: модуль работает с массивами (import numpy / from numpy import ...)."""
    for n in ast.walk(tree):
        if isinstance(n, ast.Import) and any(a.name.split(".")[0] == "numpy" for a in n.names):
            return True
        if isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] == "numpy":
            return True
    return False


def signature(path, fn, line):
    """Строгая привязка находки к ФИЗИЧЕСКОМУ телу: (qualname, lineno, end_lineno, args).
    ЗАЧЕМ. Окно №15 дало ложный CONFIRMED на finta.PSAR: `getattr` по классам
    находил ОДНОИМЁННЫЙ объект, не тот, что на строке находки. Теперь побеждает
    только определение, в чей диапазон строк реально попадает `line`.
    """
    try:
        tree = ast.parse(Path(path).read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return None
    best = None

    def walk(node, stack):
        nonlocal best
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                inner = stack + [child.name]
                if (isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and child.name == fn and child.lineno <= line
                        and (getattr(child, "end_lineno", child.lineno) or child.lineno) >= line):
                    cand = (".".join(inner), child)
                    if best is None or child.lineno > best[1].lineno:
                        best = cand
                walk(child, inner)
            else:
                walk(child, stack)

    walk(tree, [])
    if best is None:
        return None
    qual, node = best
    a = node.args
    names = [x.arg for x in a.args if x.arg not in ("self", "cls")]
    anns = {x.arg: ast.unparse(x.annotation)
            for x in a.args if x.annotation is not None}
    nd = len(a.defaults)
    defs = {}
    if nd:
        for x, d in zip(a.args[len(a.args) - nd:], a.defaults):
            defs[x.arg] = ast.unparse(d)
    deco = {ast.unparse(d).split("(")[0].strip().split(".")[-1]
            for d in node.decorator_list}
    first = min([node.lineno] + [d.lineno for d in node.decorator_list])
    return {"qualname": qual, "lineno": node.lineno, "first_lineno": first,
            "has_numpy": _has_numpy(tree),
            "node": node,
            "end_lineno": getattr(node, "end_lineno", node.lineno) or node.lineno,
            "names": names, "anns": anns, "defs": defs,
            "static": "staticmethod" in deco, "classm": "classmethod" in deco}


def resolve(mod, sig):
    """Объект по qualname + ЗАМОК подлинности: co_firstlineno == def_lineno."""
    obj, owner = mod, None
    for part in sig["qualname"].split("."):
        owner, obj = obj, getattr(obj, part, None)
        if obj is None:
            return None, "no_attr:%s" % part
    target = inspect.unwrap(obj)
    code = getattr(target, "__code__", None)
    # co_firstlineno у декорированной функции указывает на ПЕРВЫЙ декоратор,
    # у AST — на `def`; допускаем обе границы, но не чужое тело.
    if code is not None and code.co_firstlineno not in (sig["lineno"], sig["first_lineno"]):
        return None, "foreign:%s@%d!=%d" % (sig["qualname"],
                                            code.co_firstlineno, sig["first_lineno"])
    if owner is not None and isinstance(owner, type) and not sig["static"]             and not sig["classm"]:
        try:
            inst = owner()
        except Exception:
            return None, "no_instance:%s" % sig["qualname"]
        obj = getattr(inst, sig["qualname"].split(".")[-1])
    # ДЕФЕКТ #770 (ИЗМЕРЕНО на `gruns/furl`: 3 из 3 находок уходили с ПУСТОЙ
    # причиной «NOT_REPLAYABLE :: »): `getattr` для PROPERTY исполняет её тело и
    # может вернуть `None` на неинициализированном объекте. Тогда «не нашли» и
    # «нашли пустоту» были неразличимы — отчёт молчал о причине, а по нашему
    # правилу причина обязана быть названа.
    if obj is None:
        return None, "resolved_none:%s" % sig["qualname"]
    return obj, ""


ART_MSGS = ("is not iterable", "is not subscriptable", "has no len()",
            "object is not", "cannot be interpreted as an integer",
            "unsupported operand type", "not supported between instances",
            # ИЗМЕРЕНО 2026-12-02 (ffn, ночной отчёт): мы подставили скаляр 0 там, где
            # ждут DataFrame, и получили `'int' object has no attribute 'columns'`.
            # Классификатор такого не знал, и АРТЕФАКТ конструктора уезжал в отчёт как
            # `SMT_CANDIDATE`. Берём ТОЛЬКО «контейнерные» атрибуты: они не бывают у
            # int/float/ndarray, поэтому правило узкое и настоящую находку не съест.
            "has no attribute 'columns'", "has no attribute 'index'",
            "has no attribute 'values'", "has no attribute 'shape'",
            "has no attribute 'pct_change'", "has no attribute 'shift'",
            "has no attribute 'resample'", "has no attribute 'to_frame'",
            "has no attribute 'iteritems'")


def _is_type_artifact(got, msg, kwargs):
    """Скаляр int/float на месте контейнера — артефакт конструктора, не баг мишени."""
    if got not in ("TypeError", "AttributeError"):
        return False
    if not any(isinstance(v, (int, float)) and not isinstance(v, bool)
               for v in kwargs.values()):
        return False
    return any(m in (msg or "") for m in ART_MSGS)


# ============================================================================
# ЗАКОН ЛЕГАЛЬНОСТИ ПО АННОТАЦИЯМ (#768)
#
# ИЗМЕРЕНО (Фаза 3, охота по `python-babel/babel`): `get_locale_identifier`
# объявлена как `tup: tuple[str] | tuple[str, str | None] | ...`, а построитель
# входов подставлял `FILL["tuple"] = (1, 2)` — ЧИСЛА. Функция честно падала
# `TypeError: sequence item 0: expected str instance, int found`, и охотник
# помечал это `CONFIRMED`. То есть «доказанный баг» держался на входе,
# нарушающем контракт типов: отчёт upstream был бы ЛОЖНЫМ ОБВИНЕНИЕМ.
#
# Существующий `_is_type_artifact` этот класс НЕ ловил: он ищет скаляр int/float
# на верхнем уровне kwargs, а здесь числа лежат ВНУТРИ кортежа.
#
# ПРАВИЛО. Значение, несовместимое с ПРОСТОЙ аннотацией, — не край, а нарушение
# контракта: вердикт `ILLEGAL_INPUT`, трофеем не становится. Сложные и
# неизвестные аннотации не судим (`None` = «не знаю»), чтобы не выдумывать.
# ============================================================================

_SIMPLE_TYPES = {
    "str": lambda v: isinstance(v, str),
    # bool — подкласс int: `True` вместо `2` не должен считаться законным int
    "int": lambda v: isinstance(v, int) and not isinstance(v, bool),
    # numeric tower: int законен там, где ждут float
    "float": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "bool": lambda v: isinstance(v, bool),
    "bytes": lambda v: isinstance(v, (bytes, bytearray)),
    "None": lambda v: v is None,
    "NoneType": lambda v: v is None,
    "list": lambda v: isinstance(v, list),
    "tuple": lambda v: isinstance(v, tuple),
    "dict": lambda v: isinstance(v, dict),
    "set": lambda v: isinstance(v, (set, frozenset)),
}
_CONTAINERS = {"list", "tuple", "set", "List", "Tuple", "Set", "Sequence",
               "Iterable", "MutableSequence"}


def _split_top(text: str, sep: str) -> list[str]:
    """Разбить по `sep` на ВЕРХНЕМ уровне (не внутри [] ())."""
    out, depth, cur = [], 0, []
    for ch in text:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == sep and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return [x.strip() for x in out if x.strip()]


def _ann_alternatives(ann: str) -> list[str]:
    """Варианты union: `a | b`, `Optional[x]`, `Union[a, b]` (верхний уровень)."""
    a = (ann or "").strip()
    if not a:
        return []
    if a.startswith(("Optional[", "typing.Optional[")) and a.endswith("]"):
        inner = a[a.index("[") + 1:-1]
        return _ann_alternatives(inner) + ["None"]
    if a.startswith(("Union[", "typing.Union[")) and a.endswith("]"):
        return [x for part in _split_top(a[a.index("[") + 1:-1], ",") for x in _ann_alternatives(part)]
    parts = _split_top(a, "|")
    if len(parts) > 1:
        return [x for part in parts for x in _ann_alternatives(part)]
    return [a]


def _elem_checkers(ann: str) -> list[list]:
    """Проверки ЭЛЕМЕНТОВ для параметризованного контейнера; [] = не судим."""
    a = ann.strip()
    if "[" not in a or not a.endswith("]"):
        return []
    base = a.split("[")[0].split(".")[-1].strip()
    if base not in _CONTAINERS:
        return []
    inner = a[a.index("[") + 1:-1]
    parts = _split_top(inner, ",")
    if not parts:
        return []
    if len(parts) >= 2 and parts[-1] == "...":      # tuple[X, ...]
        return [_checker_of(parts[0])]
    return [_checker_of(p) for p in parts]           # фиксированная длина


def _checker_of(ann: str):
    """Проверка значения по аннотации; None = «не знаю».

    ВАЖНО (нашёл мой же `--selftest`): union — это «ЛЮБОЙ из вариантов», а не
    первый. Первая версия возвращала проверку первого варианта, и `Optional[str]`
    с `None` считался нарушением, хотя `None` — законный член union.
    """
    checks = []
    for alt in _ann_alternatives(ann):
        name = alt.split("[")[0].split(".")[-1].strip()
        if name in _SIMPLE_TYPES:
            checks.append(_SIMPLE_TYPES[name])
        elif name in _CONTAINERS:          # вложенный контейнер — проверяем класс
            base = {"List": "list", "Tuple": "tuple", "Set": "set"}.get(name, name)
            if base in _SIMPLE_TYPES:
                checks.append(_SIMPLE_TYPES[base])
    if not checks:
        return None
    return lambda v: any(c(v) for c in checks)


def illegal_by_ann(kwargs: dict, anns: dict) -> str | None:
    """Несовместимость аргументов с ПРОСТЫМИ аннотациями -> причина или None.

    Двусторонность проверяется в `--selftest`: `tuple[str]` + `(1, 2)` -> причина,
    `tuple[str]` + `('a', 'b')` -> None; неизвестная аннотация -> None (не судим).
    """
    for name, val in kwargs.items():
        ann = (anns or {}).get(name) or ""
        if not ann:
            continue
        # контейнер с параметрами: судим ПО ЭЛЕМЕНТАМ
        checks = _elem_checkers(ann)
        if checks and isinstance(val, (list, tuple, set, frozenset)):
            seq = list(val)
            for i, chk in enumerate(checks):
                if chk is None:
                    continue                      # элемент не судим
                if i >= len(seq):
                    break                         # короче — не наша забота
                if not chk(seq[i]):
                    return (f"{name}[{i}]={seq[i]!r} не соответствует аннотации "
                            f"`{ann}`")
            continue                              # контейнер проверен целиком
        chk = _checker_of(ann)
        if chk is None:
            continue                              # сложная аннотация — не судим
        if not chk(val):
            return f"{name}={val!r} не соответствует аннотации `{ann}`"
    return None


def invoke(obj, kwargs, target=""):
    """Вызов + (тип, строка, кадров В ЦЕЛИ, текст исключения).

    ЗАМОК ПОДЛИННОСТИ №2: исключение, поднятое ДО входа в тело мишени (или
    глубоко в pandas), не доказывает найденный путь падения. Требуем хотя бы
    один кадр стека с именем целевого файла.
    """
    if obj is None:
        return "NO_FUNCTION", 0, 0, ""
    want_fn = (target or {}).get("fn") if isinstance(target, dict) else ""
    lo = (target or {}).get("lineno", 0) if isinstance(target, dict) else 0
    hi = (target or {}).get("end_lineno", 0) if isinstance(target, dict) else 0
    target = (target or {}).get("path", "") if isinstance(target, dict) else (target or "")
    name = Path(target).name if target else ""
    try:
        res = obj(**kwargs)
        if inspect.isgenerator(res):
            for _ in res:
                pass
        return "SURVIVED", 0, 0, ""
    except Exception as exc:
        tb = exc.__traceback__
        line, inside = 0, 0
        while tb is not None:
            code = tb.tb_frame.f_code
            if (name and Path(code.co_filename).name == name
                    and code.co_name == want_fn and lo <= tb.tb_lineno <= hi):
                line = tb.tb_lineno
                inside += 1
            tb = tb.tb_next
        return type(exc).__name__, line, inside, str(exc)


def replay_one(finding, mod, sig):
    """(verdict, detail) с ТОЧНЫМ репродьюсером для каждой CONFIRMED."""
    want = WANT.get(finding["kind"], "")
    if mod is None:
        return "NOT_REPLAYABLE", "import_failed: " + (_LAST_IMPORT_ERROR[0][:130] or "unknown")
    if sig is None:
        return "NOT_REPLAYABLE", "no_body_on_line"
    obj, err = resolve(mod, sig)
    if obj is None:
        # #770: причина обязана быть названа ВСЕГДА (пустая строка = неотличимо
        # от «не проверяли»).
        return "NOT_REPLAYABLE", (err or "unresolved:" + str(sig.get("qualname", "?")))
    # ЗАМОК 4 (Окно №28): нет края из Z3 — нет трофея. Шаблонные 'abc'/{'a':1}
    # дают падения, которые к делу не относятся. 0-аргументные вызовы и модели
    # с kern_len_*/len_self (boltons IndexedSet.pop) остаются законными.
    model = finding.get("model") or {}
    _hint = re.search(r":\s*(\w+)\s*==\s*0", finding["text"])
    _edge_from_text = bool(_hint and _hint.group(1) in sig["names"])
    # Только для div0/bounds край обязан приходить ИЗ МОДЕЛИ. Для None-края
    # законный вход даёт сам nullable-дефолт (`x=None`), модель не нужна.
    if (finding["kind"] in ("div0", "bounds")
            and sig["names"] and not model and not _edge_from_text):
        return "NO_Z3_EDGE", "модель Z3 пуста — вход шаблонный"
    tried, blocked = [], []
    for flat, empty in ((False, False), (True, False), (False, True)):
        kwargs, blk = build(finding, sig, flat=flat, force_empty=empty)
        blocked += [x for x in blk if x not in blocked]
        if blk:
            continue
        # #768: аргумент, нарушающий ПРОСТУЮ аннотацию (например `(1, 2)` при
        # `tuple[str]`), — не край, а нарушение контракта вызывающего. Трофеем
        # быть не может: иначе отчёт upstream держится на нелегальном входе.
        _ill = illegal_by_ann(kwargs, (sig or {}).get("anns") or {})
        if _ill:
            return "ILLEGAL_INPUT", _ill
        tried.append(kwargs)
        got, tb_line, inside, msg = invoke(obj, kwargs, {"path": finding["path"], "fn": finding["fn"], "lineno": sig["lineno"], "end_lineno": sig["end_lineno"]})
        if _is_type_artifact(got, msg, kwargs):
            return "TYPE_ARTIFACT", "%s kwargs=%s: %s" % (
                sig["qualname"], _short(kwargs), msg[:60])
        if got == want and inside >= 1:
            # ЗАМОК 3 (Окно №28): падение должно быть РЯДОМ со строкой находки,
            # иначе одно падение размножается на все ветки функции.
            if tb_line and abs(tb_line - finding["line"]) > 5:
                return "BRANCH_MISMATCH", "tb=%d vs line=%d" % (tb_line, finding["line"])
            return "CONFIRMED", "%s kwargs=%s tb=%d" % (
                sig["qualname"], _short(kwargs), tb_line)
    if not tried:
        return "NOT_REPLAYABLE", "needs " + (",".join(blocked) or "unknown_reason")
    got, tb_line, inside, msg = invoke(obj, tried[0], {"path": finding["path"], "fn": finding["fn"], "lineno": sig["lineno"], "end_lineno": sig["end_lineno"]})
    if _is_type_artifact(got, msg, tried[0]):
        return "TYPE_ARTIFACT", "%s kwargs=%s: %s" % (
            sig["qualname"], _short(tried[0]), msg[:60])
    if got in ("NO_FUNCTION",):
        return "NOT_REPLAYABLE", got
    if got == "ValueError":
        return "GUARDED_RAISE", "ValueError tb=%d" % tb_line
    if got == "SURVIVED":
        return "SURVIVED", "no exception"
    return "OTHER:" + str(got), "%s tb=%d kwargs=%s" % (got, tb_line, _short(tried[0]))


def _short(kwargs, limit=90):
    parts = []
    for k, v in kwargs.items():
        if hasattr(v, "shape"):
            parts.append("%s=<%s %s>" % (k, type(v).__name__, getattr(v, "shape", "")))
        else:
            parts.append("%s=%r" % (k, v if not hasattr(v, "__len__") or len(str(v)) < 24
                                    else type(v).__name__ + "(%d)" % len(v)))
    txt = ", ".join(parts)
    return txt if len(txt) <= limit else txt[:limit] + "..."


def run_all(findings, stats_only=False):
    """Прогон всех находок: список вердиктов + сводка по пакетам/классам."""
    rows, mods = [], {}
    for f in findings:
        path = f["path"]
        if path not in mods:
            mods[path] = load_target(path)
        sig = signature(path, f["fn"], f["line"])
        verdict, detail = replay_one(f, mods[path], sig)
        rows.append(dict(f, verdict=verdict, detail=detail,
                         want=WANT.get(f["kind"], "")))
    if stats_only:
        from collections import Counter
        for key, n in sorted(Counter((r["kind"], r["verdict"]) for r in rows).items()):
            print("%-8s %-14s %d" % (key[0], key[1], n))
    return rows


FIXTURES = {
    "div0.py": "def f(period=5):\n    return 100 / period\n",
    "bounds.py": "def g(xs):\n    return xs[0]\n",
    "guarded.py": "def h(xs):\n    if not xs:\n        raise ValueError(\"empty\")\n    return xs[0]\n",
    "never_none.py": "def m(xs=None):\n    if xs is None:\n        raise TypeError(\"no none\")\n    return len(xs)\n",
    "ok.py": "def s(x):\n    return x + 1\n",
    "collect.py": "def f(xs):\n    return max(xs)\n",
}


CASES = [
    ("div0.py", "f", "возможно деление на ноль: period == 0", {}, "CONFIRMED"),
    ("bounds.py", "g", "возможен выход за границы", {'kern_len_xs': 0}, "CONFIRMED"),
    ("guarded.py", "h", "возможен выход за границы", {'kern_len_xs': 0}, "GUARDED_RAISE"),
    ("never_none.py", "m", "возможен выход за границы", {'kern_len_xs': 0}, "SURVIVED"),
    ("ok.py", "s", "возможно деление на ноль: x == 0", {'x': 0}, "SURVIVED"),
    ("collect.py", "f", "возможен выход за границы", {'xs': 0}, "GUARDED_RAISE"),
    ("collect.py", "f", "возможен выход за границы", {'kern_len_xs': 0}, "GUARDED_RAISE"),
]

NL = chr(10)


GHOSTS = {
    "ghost.py": NL.join(["class A:", "    @staticmethod", "    def PSAR(ohlc):",
                             "        return ohlc[0]", "", "",
                             "def PSAR(ohlc):", "    return 1", ""]),
    "klass.py": NL.join(["class Box:", "    def __init__(self):",
                             "        self.items = []", "",
                             "    def pop(self):", "        return self.items.pop()", ""]),
}


def selftest_resolver(work):
    """Три замка Окна №16: свой qualname, чужой qualname, метод экземпляра."""
    bad = 0
    for name, src in GHOSTS.items():
        (work / name).write_text(src, encoding="utf-8")
    cases = [
        ("ghost.py", "PSAR", 4, {"kern_len_ohlc": 0}, "CONFIRMED"),
        ("ghost.py", "PSAR", 9, {"kern_len_ohlc": 0}, "NOT_REPLAYABLE"),
        ("klass.py", "pop", 6, {"kern_len_items": 0}, "CONFIRMED"),
    ]
    for name, fn, line, model, want in cases:
        f = {"path": str(work / name), "kind": "bounds", "fn": fn,
             "line": line, "text": "возможен выход за границы", "model": model}
        verdict, detail = replay_one(f, load_target(f["path"]),
                                     signature(f["path"], fn, line))
        if verdict != want:
            print("[FAIL] resolver %-11s %-5s L%d -> %s (%s), ожидалось %s"
                  % (name, fn, line, verdict, detail, want))
            bad += 1
        else:
            print("[OK] resolver %-11s %-5s L%d -> %s" % (name, fn, line, verdict))
    return bad


def selftest_illegal_by_ann() -> int:
    """#768: ДВУСТОРОННЯЯ проверка законности по аннотациям (без исполнения).

    ИЗМЕРЕНО на `babel.core.get_locale_identifier` (`tup: tuple[str] | …`):
    построитель подставлял `(1, 2)`, функция падала `TypeError`, охотник писал
    `CONFIRMED`. Здесь фиксируется правило: несовместимость с ПРОСТОЙ аннотацией —
    нарушение контракта, а не край; неизвестная аннотация — «не судим».
    """
    bad = 0
    cases = [
        # (аннотация, значение, должно_быть_нарушением)
        ("tuple[str]", (1, 2), True),
        ("tuple[str]", ("a", "b"), False),
        ("tuple[str, str | None]", ("a", None), False),
        ("tuple[str, str | None]", (1, None), True),
        ("tuple[str, ...]", ("a", "b", "c"), False),
        ("list[int]", [1, 2], False),
        ("list[int]", ["a"], True),
        ("str", 5, True),
        ("str", "abc", False),
        ("float", 3, False),        # numeric tower: int законен для float
        ("int", True, True),        # bool — подкласс int, но НЕ int по смыслу
        ("Optional[str]", None, False),
        ("tuple[str] | tuple[str, str | None]", ("a",), False),
        ("MyClass", 0, False),      # свой класс — не судим
        ("", 123, False),           # без аннотации — не судим
    ]
    for ann, val, must in cases:
        got = illegal_by_ann({"p": val}, {"p": ann})
        if bool(got) != must:
            print("[FAIL] illegal_by_ann %r=%r -> %r, ожидалось нарушение=%s"
                  % (ann, val, got, must))
            bad += 1
    if bad == 0:
        print("[OK] illegal_by_ann: %d двусторонних проб (#768)" % len(cases))
    return bad


def selftest():
    """5 точек: край из модели, закон легальности типа, штатный отказ, норма."""
    import tempfile
    work = Path(tempfile.mkdtemp(prefix="kern_replay_"))
    for name, src in FIXTURES.items():
        (work / name).write_text(src, encoding="utf-8")
    bad = 0
    bad += selftest_resolver(work)
    bad += selftest_illegal_by_ann()
    bad += selftest_parse_bilingual()
    bad += selftest_reason_named()
    for name, fn, text, model, want in CASES:
        f = {"path": str(work / name), "kind": ("div0" if "деление" in text else "bounds"),
             "fn": fn, "line": 1, "text": text, "model": model}
        mod = load_target(f["path"])
        verdict, detail = replay_one(f, mod, signature(f["path"], fn, 1))
        if verdict != want:
            print("[FAIL] %-14s %-4s -> %s (%s), ожидалось %s" % (name, fn, verdict, detail, want))
            bad += 1
        else:
            print("[OK] %-14s %-4s -> %s" % (name, fn, verdict))
    # 6-я точка (ИЗМЕРЕНО 2026-12-02, отчёт по ffn): АРТЕФАКТ КОНСТРУКТОРА должен
    # узнаваться по «контейнерному» атрибуту, а посторонний AttributeError — нет.
    _art = _is_type_artifact("AttributeError",
                             "'int' object has no attribute 'columns'", {"df": 0})
    _not_art = _is_type_artifact("AttributeError",
                                 "'Foo' object has no attribute 'bar'", {"df": 0})
    if _art and not _not_art:
        print("[OK] artifact: скаляр вместо DataFrame -> TYPE_ARTIFACT, чужой атрибут -> нет")
    else:
        print("[FAIL] artifact: классификатор ошибся (%s, %s)" % (_art, _not_art))
        bad += 1
    print("[LIVE-REPLAY-SELFTEST] точек %d | провалов %d" % (len(CASES) + 6, bad))
    return 0 if bad == 0 else 1


def selftest_parse_bilingual() -> int:
    """ДВУСТОРОННЯЯ проверка парсера: RU и EN дают ОДНУ находку (#769/б).

    ЗАЧЕМ. MCP по умолчанию говорит по-английски, и `kern_guard` разбирает ВЫВОД
    ядра. Когда print-сайты стали двуязычными, русскоязычные регулярки
    (`строка (\\d+) —`, `деление на ноль`) перестали матчить EN-строки, и
    `kern_guard -> ZeroDivisionError` отдавал `[CLEAN]`. Поймал `mcp_selftest`,
    а не гейт вывода: вывод был чистым, сломался ПОТРЕБИТЕЛЬ вывода.
    Здесь стерегутся оба направления и негативный контроль: строка без причины
    НЕ должна выдавать себя за div0.
    """
    ru_div = ("  [CRASH PATH] div_unguarded: строка 5 — возможно деление на ноль: b == 0")
    en_div = ("  [CRASH PATH] div_unguarded: line 5 — possible division by zero: b == 0")
    ru_bo = ("  [BOUNDS PATH] idx: `data[i]` (строка 18) — возможен выход за границы "
             "0..2; контрпример: [КОНТРПРИМЕР] i = -1, kern_len_data = 3")
    en_bo = ("  [BOUNDS PATH] idx: `data[i]` (line 18) — possible out-of-bounds "
             "0..2; counterexample: [COUNTEREXAMPLE] i = -1, kern_len_data = 3")
    other = "  [CRASH PATH] f: line 3 — переполнение типа `i32` в `-x`"
    bad = 0

    def one(text, path="t.py"):
        rows = parse_findings(text, path)
        return rows[0] if rows else None

    a, b = one(ru_div), one(en_div)
    if not (a and b and a["kind"] == b["kind"] == "div0"
            and a["fn"] == b["fn"] == "div_unguarded" and a["line"] == b["line"] == 5):
        print(f"[FAIL] bilingual div0: RU={a} EN={b}")
        bad += 1
    a, b = one(ru_bo), one(en_bo)
    if not (a and b and a["kind"] == b["kind"] == "bounds"
            and a["line"] == b["line"] == 18 and a["model"] == b["model"]
            and a["model"] == {"i": -1, "kern_len_data": 3}):
        print(f"[FAIL] bilingual bounds/model: RU={a} EN={b}")
        bad += 1
    c = one(other)
    if not (c and c["kind"] == "other"):
        print(f"[FAIL] негативный контроль: строка без причины дала {c}")
        bad += 1
    if bad == 0:
        print("[OK] parser: RU/EN -> одна находка, модель из обоих маркеров, "
              "без причины -> other")
    return bad


def selftest_reason_named() -> int:
    """#770: `NOT_REPLAYABLE` обязана нести ИМЯ причины (пустая = «не проверяли»).

    ИЗМЕРЕНО на `gruns/furl`: три находки уходили как `NOT_REPLAYABLE :: ` —
    пустая причина, и по отчёту нельзя было понять, чего именно не хватило.
    Корень: `getattr` по PROPERTY исполняет её тело и на неинициализированном
    объекте возвращает `None`, а `resolve` отдавал `(None, "")`.
    """
    class _Holder:
        @property
        def val(self):        # property, которая законно отдаёт None
            return None

    sig = {"qualname": "val", "lineno": 1, "first_lineno": 1, "end_lineno": 1,
           "static": False, "classm": False, "names": ["val"], "anns": {}}
    bad = 0
    obj, err = resolve(_Holder(), sig)
    if obj is not None or not err:
        print(f"[FAIL] resolved_none: obj={obj!r}, причина={err!r}")
        bad += 1
    finding = {"kind": "none_type", "fn": "val", "line": 1,
               "path": "<selftest>", "text": ""}
    verdict, detail = replay_one(finding, _Holder(), sig)
    if verdict != "NOT_REPLAYABLE" or not str(detail).strip():
        print(f"[FAIL] пустая причина: {verdict!r} :: {detail!r}")
        bad += 1
    if bad == 0:
        print("[OK] reason: NOT_REPLAYABLE несёт имя причины (#770)")
    return bad


def scan(target):
    """ЖИВОЙ скан исходника: `--xray` (div0/bounds) + `--xray-none` (None).

    В отличие от `collect` (разбор ГОТОВОГО отчёта), здесь kern_contracts
    запускается по файлу мишени, а находки дедуплицируются по (fn, line, kind).
    """
    import subprocess
    here = Path(__file__).resolve().parent / "kern_contracts.py"
    found, seen = [], set()
    for flag in ("--xray", "--xray-none"):
        proc = subprocess.run([sys.executable, str(here), flag, str(target)],
                              capture_output=True, text=True)
        for f in parse_findings(proc.stdout + chr(10) + proc.stderr,
                                default_path=str(target)):
            key = (f["fn"], f["line"], f["kind"])
            if key not in seen:
                seen.add(key)
                found.append(f)
    return found


def collect(target):
    """Находки из файла отчёта или из живого `--xray <каталог|файл>`."""
    p = Path(target)
    if not p.is_dir():
        return parse_findings(p.read_text(encoding="utf-8", errors="replace"),
                              default_path=str(p))
    import subprocess
    here = Path(__file__).resolve().parent / "kern_contracts.py"
    proc = subprocess.run([sys.executable, str(here), "--xray", str(p)],
                          capture_output=True, text=True)
    return parse_findings(proc.stdout + NL + proc.stderr, default_path=str(p))


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description="Live Replay, ведомый моделью Z3")
    ap.add_argument("--findings", help="файл с выводом --xray")
    ap.add_argument("--dir", help="каталог/файл: находки собираются живым --xray")
    ap.add_argument("--json", help="куда записать вердикты (JSON)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    src = a.findings or a.dir
    if not src:
        ap.error("нужен --findings или --dir")
    rows = run_all(collect(src), stats_only=True)
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1),
                                encoding="utf-8")
    confirmed = [r for r in rows if r["verdict"] == "CONFIRMED"]
    for r in confirmed:
        print("[CONFIRMED] %s:%d %s (%s)" % (Path(r["path"]).name, r["line"],
                                             r["fn"], r["detail"]))
    print("[LIVE-REPLAY] находок %d | CONFIRMED %d" % (len(rows), len(confirmed)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
