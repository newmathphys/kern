#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""law_hunter: ТИХИЕ математические и денежные баги на ПУБЛИЧНОМ API.

ЧЕМ ОТЛИЧАЕТСЯ ОТ --xray. `--xray` ищет падения (div0, bounds, None). Зрелые
библиотеки их закрывают. Но функция может НЕ падать и молча вернуть НЕВЕРНОЕ
число: потерянный цент при разбиении суммы, `lcm(50000,50000) == -35899`,
`clamp`, вылезший за границу. Ровно на этом KERN ловил апстрим-баги.

ЖЕЛЕЗНЫЙ ФИЛЬТР ПУБЛИЧНОСТИ (урок `stftPitchShift`). Функция без ведущего `_`
— ещё НЕ публичный API. Кандидат рассматривается, только если имя реально
экспортируется корнем пакета (`__init__.py`: `__all__` либо `from .mod import name`).
Внутренний `resampler.linear` проваливает этот фильтр и не становится трофеем.

ЗАКОНЫ (каждый проверяется против ТОЧНОЙ арифметики Python, не эвристикой):
  * split   — sum(parts) == total на любых неделимых остатках;
  * clamp   — lo <= f(x, lo, hi) <= hi при lo <= hi и идемпотентность.

Находка обязана быть воспроизводима одной строкой публичного импорта.
"""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

CLAMP_NAMES = ("clamp", "clip", "bound", "saturate")
SPLIT_NAMES = ("allocate", "allocate_split", "distribute", "split_amount", "split")
MONEY_ARGS = ((0, [1, 1, 1]), (1, [1, 1, 1]), (100, [1, 1, 1]), (1, [1, 2, 3]),
              (0, [0, 1]), (-1, [1, 1]))
CLAMP_CASES = ((5, 0, 3), (0, 0, 3), (3, 0, 3), (-7, -5, 5), (10, -5, 5))
# Известные «контрактные» имена Money-объектов: если сумма не приводится к числу,
# закон не применяется (честно молчим, а не обвиняем).
CONTRACT_TYPE = object


def exported_names(init_py: Path) -> set:
    """Имена, реально доступные из корня пакета (__all__ либо `from .m import n`)."""
    try:
        tree = ast.parse(Path(init_py).read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError):
        return set()
    names = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "__all__":
                    try:
                        names |= {str(x) for x in ast.literal_eval(node.value)}
                    except (ValueError, SyntaxError):
                        pass
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                names.add(a.asname or a.name)
        elif isinstance(node, ast.Import):
            for a in node.names:
                names.add((a.asname or a.name).split(".")[0])
    return names


def _call(fn, *args):
    try:
        return fn(*args), None
    except Exception as exc:          # падение — не наш класс (это --xray)
        return None, type(exc).__name__


def check_clamp(fn) -> list:
    """Закон зажима: границы + идемпотентность. Возвращает находки."""
    out = []
    for x, lo, hi in CLAMP_CASES:
        got, err = _call(fn, x, lo, hi)
        if err or got is None:
            continue
        if not (lo <= got <= hi):
            out.append("clamp(%r, %r, %r) = %r вне [%r, %r]" % (x, lo, hi, got, lo, hi))
            continue
        again, err2 = _call(fn, got, lo, hi)
        if not err2 and again != got:
            out.append("clamp(clamp(%r)) = %r != %r (идемпотентность)" % (x, again, got))
    return out


def check_split(fn) -> list:
    """Закон сохранения денег: sum(parts) == total."""
    out = []
    for total, weights in MONEY_ARGS:
        got, err = _call(fn, total, weights)
        if err or got is None:
            continue
        try:
            parts = [int(p) for p in got]        # цент-целые части
        except (TypeError, ValueError):
            continue                              # Money-объекты: закон не применяем
        if sum(parts) != total:
            out.append("split(%r, %r) -> %r, сумма %d != %d (потеря/рождение цента)"
                       % (total, weights, got, sum(parts), total))
    return out


def hunt_symbol(name: str, fn) -> list:
    low = name.lower()
    if any(k in low for k in CLAMP_NAMES):
        return check_clamp(fn)
    if any(low.startswith(k) for k in SPLIT_NAMES):
        return check_split(fn)
    return []


def hunt_package(pkg_dir: Path, pkg_name: str) -> dict:
    """Проверить только ПУБЛИЧНЫЕ символы корня пакета."""
    import importlib
    import sys
    init = Path(pkg_dir) / "__init__.py"
    if not init.exists():
        return {"pkg": pkg_name, "checked": 0, "findings": [], "reason": "no __init__.py"}
    pub = exported_names(init)
    sys.path.insert(0, str(Path(pkg_dir).parent))
    try:
        mod = importlib.import_module(pkg_name)
    except Exception as exc:
        return {"pkg": pkg_name, "checked": 0, "findings": [],
                "reason": "import_failed: %s" % type(exc).__name__}
    checked, findings = 0, []
    for name in sorted(pub):
        fn = getattr(mod, name, None)
        if fn is None or not callable(fn):
            continue
        if inspect.isclass(fn):
            # ОКНО №42: деньги живут в МЕТОДАХ экспортируемого класса.
            hits = check_money_class(fn)
            if hits:
                checked += 1
                findings += [{"symbol": "%s.%s" % (pkg_name, name), "law": h} for h in hits]
            continue
        hits = hunt_symbol(name, fn)
        if hits:
            checked += 1
            findings += [{"symbol": "%s.%s" % (pkg_name, name), "law": h} for h in hits]
    return {"pkg": pkg_name, "checked": checked, "findings": findings, "reason": ""}


# ── ЗАКОН ДЕНЕГ ДЛЯ КЛАССОВ (Окно №42) ───────────────────────────────────────
# В py-moneyed / carlospalol/money сплит живёт в МЕТОДЕ экспортируемого класса:
#   Money("0.01", "USD").allocate([1, 1, 1])
# Свободной функции над int там нет, поэтому без этой ветки рейд даёт 0.
MONEY_METHODS = ("allocate", "split", "distribute", "divide")
MONEY_SUMS = ("0.00", "0.01", "-0.01", "-1.00", "1.00", "-0.05", "100.00")
MONEY_WEIGHTS = ([1, 1, 1], [1, 2, 3], [0, 1], [1, 0, 1])


def _money_amount(obj):
    """Сумма как Decimal; None, если объект не про деньги (честно молчим)."""
    from decimal import Decimal, InvalidOperation
    val = getattr(obj, "amount", obj)
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return None


def check_money_class(cls) -> list:
    """Инвариант Фаулера: sum(parts) == total, включая отрицательные суммы."""
    from decimal import Decimal
    out = []
    methods = [m for m in MONEY_METHODS if callable(getattr(cls, m, None))]
    if not methods:
        return out
    for text in MONEY_SUMS:
        try:
            money = cls(text, "USD")
        except Exception:
            try:
                money = cls(text)
            except Exception:
                return out            # конструктор не наш случай — не обвиняем
        total = _money_amount(money)
        if total is None:
            return out
        for mname in methods:
            for weights in MONEY_WEIGHTS:
                try:
                    parts = getattr(cls, mname)(money, weights)
                    parts = list(parts)
                except Exception:
                    continue          # падение — класс --xray, не наш
                amounts = [_money_amount(p) for p in parts]
                if any(a is None for a in amounts):
                    continue
                got = sum(amounts, Decimal(0))
                if got != total:
                    out.append(
                        "%s(%r).%s(%r) -> %s, сумма %s != %s (потеря/рождение цента)"
                        % (cls.__name__, text, mname, weights,
                           [str(a) for a in amounts], got, total))
                    continue
                # ОКНО №43: ИНВАРИАНТ ЗНАКА. На долге (-0.01) реализация может
                # вернуть [+0.01, -0.01, -0.01]: сумма сходится, но у должника
                # появился положительный актив. При total<0 долей >0 быть не может.
                if total < 0 and any(a > 0 for a in amounts):
                    bad = [str(a) for a in amounts if a > 0]
                    out.append(
                        "%s(%r).%s(%r) -> %s: положительные доли %s при долге %s"
                        % (cls.__name__, text, mname, weights, bad, total))
                elif total > 0 and any(a < 0 for a in amounts):
                    bad = [str(a) for a in amounts if a < 0]
                    out.append(
                        "%s(%r).%s(%r) -> %s: отрицательные доли %s при сумме %s"
                        % (cls.__name__, text, mname, weights, bad, total))
    return out


def hunt_symbol(name: str, fn) -> list:
    low = name.lower()
    if any(k in low for k in CLAMP_NAMES):
        return check_clamp(fn)
    if any(low.startswith(k) for k in SPLIT_NAMES):
        return check_split(fn)
    return []


# ========================================================================
# LAW derive-ord-mismatch (Rust): лексикографический порядок на числовом типе
# ========================================================================
# `#[derive(PartialOrd)]` над `struct Fraction { n, d }` сравнивает СНАЧАЛА `n`,
# потом `d`. Это порядок ПОЛЕЙ, а не чисел: (1,3) > (1,2), хотя 1/3 < 1/2.
# Компилятор молчит (синтаксис безупречен), rug/GMP не спасает (переполнения
# нет вовсе), и баг уходит в публичный API.
#
# ЧЕСТНЫЙ ФИЛЬТР (никаких обвинений Point{x,y} и Meter(i64)):
#   * есть derive(...PartialOrd...) либо derive(...Ord...);
#   * >= 2 полей числового типа;
#   * имена полей имеют МАТЕМАТИЧЕСКИЙ смысл дроби (num/den) или фиксированной
#     точки (mantissa/scale) — только для них лексикографика заведомо неверна;
#   * в файле есть нетривиальная алгебра (impl Add/Mul/Div) — иначе это пара
#     чисел без арифметики.
# Свидетели считаются ТОЧНО (fractions.Fraction), а не на глаз.

import re as _re
import tempfile as _tempfile

RUST_DERIVE_RE = _re.compile(
    r"#\[derive\((?P<derive>[^)]*)\)\]\s*(?:#\[[^\]]*\]\s*)*"
    r"(?:pub(?:\([^)]*\))?\s+)?struct\s+(?P<name>\w+)\s*\{(?P<body>[^}]*)\}", _re.S)
RUST_NUMERIC = ("i8", "i16", "i32", "i64", "i128", "isize",
                "u8", "u16", "u32", "u64", "u128", "usize", "f32", "f64")
# Произвольная точность: переполнения нет вовсе, но лексикографика так же неверна.
RUST_BIG = ("BigInt", "BigUint", "BigRational", "Int", "Integer", "Decimal", "Rational")
BIG_SCALARS = RUST_NUMERIC + RUST_BIG
FRAC_NUM = {"num", "n", "numerator", "numer", "nom"}
FRAC_DEN = {"den", "d", "denominator", "denom", "den_"}
DEC_MANT = {"mantissa", "mant", "unscaled", "coeff", "coefficient", "value"}
DEC_SCALE = {"scale", "exp", "exponent"}


def _rust_fields(body: str) -> list:
    """[(name, type)] из тела struct, только числовые поля."""
    out = []
    for line in body.split(","):
        part = line.split("//")[0].strip()
        m = _re.match(r"(?:pub\s+)?(\w+)\s*:\s*([\w:]+)", part)
        if m and m.group(2).split("::")[-1] in BIG_SCALARS:
            out.append((m.group(1), m.group(2).split("::")[-1]))
    return out


def _frac_witness():
    """(1,3) vs (1,2): по полям Greater, как дроби 1/3 < 1/2."""
    from fractions import Fraction as F
    a, b = (1, 3), (1, 2)
    lex = "Greater" if a > b else ("Less" if a < b else "Equal")
    va, vb = F(*a), F(*b)
    num = "Greater" if va > vb else ("Less" if va < vb else "Equal")
    return a, b, lex, num, va, vb


def _dec_witness():
    """(2,0) vs (100,2): по полям Less (2 < 100), как 2 vs 1.00 — Greater."""
    from fractions import Fraction as F
    a, b = (2, 0), (100, 2)
    lex = "Greater" if a > b else ("Less" if a < b else "Equal")
    va, vb = F(a[0], 10 ** a[1]), F(b[0], 10 ** b[1])
    num = "Greater" if va > vb else ("Less" if va < vb else "Equal")
    return a, b, lex, num, va, vb


def check_rust_derive_ord(src: str) -> list:
    """Находки derive-ord-mismatch в одном .rs файле."""
    out = []
    for m in RUST_DERIVE_RE.finditer(src):
        derive = m.group("derive")
        if "PartialOrd" not in derive and not _re.search(r"\bOrd\b", derive):
            continue
        name = m.group("name")
        fields = _rust_fields(m.group("body"))
        if len(fields) < 2:
            continue
        names = {f[0] for f in fields}
        has_alg = _re.search(r"impl\s+(?:Add|Sub|Mul|Div)\s*(?:<[^>]*>)?\s+for\s+"
                            + _re.escape(name) + r"\b", src) is not None
        big = any(t in RUST_BIG for _, t in fields)
        if not has_alg and not big:
            continue
        if (names & FRAC_NUM) and (names & FRAC_DEN):
            a, b, lex, num, va, vb = _frac_witness()
            out.append({
                "symbol": name, "law": "derive-ord-mismatch",
                "detail": "lexicographic (n, d): %s > %s by fields, but %s < %s as fractions"
                          % (a, b, va, vb),
                "witness": {"a": a, "b": b, "derive_says": lex, "math_says": num},
            })
        elif (names & DEC_MANT) and (names & DEC_SCALE):
            a, b, lex, num, va, vb = _dec_witness()
            out.append({
                "symbol": name, "law": "derive-ord-mismatch",
                "detail": "lexicographic (mantissa, scale): %s vs %s is %s by fields, "
                          "but %s vs %s is %s as decimals" % (a, b, lex, va, vb, num),
                "witness": {"a": a, "b": b, "derive_says": lex, "math_says": num},
            })
    return out


def _strip_test_mods(src: str) -> str:
    """ПРАВИЛО 0: вырезать `#[cfg(test)] mod ... { ... }` по балансу скобок.

    Урок ночи: `sonos/tract` дал срабатывание из-за `to_bits` в тестовом хвосте
    (строка 2881+), а не в рабочем коде.
    """
    out, i = [], 0
    while True:
        m = _re.search(r"#\[cfg\(test\)\]\s*mod\s+\w+\s*\{", src[i:])
        if not m:
            out.append(src[i:])
            return "".join(out)
        start = i + m.start()
        j = i + m.end() - 1
        depth = 0
        while j < len(src):
            if src[j] == "{":
                depth += 1
            elif src[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        out.append(src[i:start])
        i = j + 1


# ПУБЛИЧНОЕ ИМЯ (ночь 2026-11-30, kurbo): тот же инвариант нужен ВТОРОМУ детектору
# (`rust_laws_extra`), который `#[cfg(test)]` не вырезал и приносил находки из
# тестовых хелперов. Одна реализация на два детектора — чтобы они не разошлись.
strip_test_mods = _strip_test_mods


def _body_of(src: str, header_re: str):
    """Тело блока по балансу фигурных скобок от заголовка."""
    m = _re.search(header_re, src)
    if not m:
        return None
    brace = src.find("{", m.start())
    if brace < 0:
        return None
    depth, j = 0, brace
    while j < len(src):
        if src[j] == "{":
            depth += 1
        elif src[j] == "}":
            depth -= 1
            if depth == 0:
                break
        j += 1
    return src[brace + 1:j]


def check_rust_eq_hash(src: str) -> list:
    """LAW eq-hash-mismatch — БЛОЧНО-СВЯЗНЫЙ анализ (после калибровки на ночи).

    Правило 0: тестовые модули вырезаются.
    Подвид A (float-bits-hash): `to_bits` обязан быть ВНУТРИ тела
      `impl Hash for T`, а `PartialEq for T` не должен быть побитовым
      (иначе порядок тотальный и контракт соблюдён — урок `tract`).
    Подвид B (derive-hash-custom-eq): `derive(Hash)` без `PartialEq`
      + ручной `impl PartialEq for T`, где полей >= 2 и eq НЕ обращается
      ко всем полям (урок `datafusion::Extension` с одним полем — не баг).
    """
    src = _strip_test_mods(src)
    out = []
    for m in _re.finditer(r"impl(?:<[^>]*>)?\s+(?:[\w:]+::)?Hash\s+for\s+(\w+)", src):
        tname = m.group(1)
        # КАЛИБРОВКА №5: `#[cfg(test)]` может стоять над самим `impl`
        # (так живёт qdrant::OrderValue), а `_strip_test_mods` режет только
        # `#[cfg(test)] mod ...`. Тестовые реализации не считаем вовсе.
        prefix = src[max(0, m.start() - 120):m.start()]
        if _re.search(r"#\[cfg\([^\n]*test", prefix):
            continue
        body = _body_of(src, r"impl(?:<[^>]*>)?\s+(?:[\w:]+::)?Hash\s+for\s+"
                             + _re.escape(tname) + r"\b")
        if not body or ("to_bits" not in body and "integer_decode" not in body):
            continue
        eq_body = _body_of(src, r"impl\s+PartialEq\s+for\s+" + _re.escape(tname) + r"\b") or ""
        # КАЛИБРОВКА №8 (исправлена): подавляем ТОЛЬКО те случаи, где сравнение
        # действительно побитовое, как `to_bits()`:
        #   a) `total_cmp` прямо в PartialEq;
        #   b) PartialEq делегирует в `Ord::cmp`, а `Ord` построен на `total_cmp`.
        # `partial_cmp` НЕ подавляет: (0.0).partial_cmp(&-0.0) == Some(Equal),
        # то есть такой PartialEq расходится с to_bits() — это настоящий баг.
        if _re.search(r"total_cmp\s*\(", eq_body):
            continue
        ord_body = _body_of(
            src, r"impl(?:<[^>]*>)?\s+(?:[\w:]+::)?Ord\s+for\s+" + _re.escape(tname) + r"\b") or ""
        if _re.search(r"\bcmp\s*\(", eq_body) and _re.search(r"total_cmp\s*\(", ord_body):
            continue
        # c) Hash канонизирует ЗНАК НУЛЯ перед to_bits(). Ловим только две
        # реальные формы, без матча по слову `canonical`: константа
        # CANONICAL_NAN_BITS канонизирует лишь NaN и от -0.0 не спасает,
        # поэтому упоминание слова в коде ничего не доказывает.
        zero_canon = (
            _re.search(r"==\s*-?0\.0?\s*\{", body)              # if v == 0. { 0. }
            or _re.search(r"\+\s*0\.0?\s*\)?\s*\.to_bits", body)  # (v + 0.0).to_bits()
        )
        if zero_canon:
            continue
        # ПРАВИЛО 4: если у ТОГО ЖЕ типа нет PartialEq, нарушать нечего
        # (datafusion::Fl<T> — обёртка только для Hash, Eq у неё отсутствует).
        derived_eq = _re.search(
            r"#\[derive\([^)]*PartialEq[^)]*\)\][^;{]*?(?:pub\s+)?(?:struct|enum)\s+"
            + _re.escape(tname) + r"\b", src) is not None
        ast_node = _re.search(
            r"#\[ast_node[^\]]*\][^;{]*?(?:pub\s+)?(?:struct|enum)\s+"
            + _re.escape(tname) + r"\b", src) is not None
        if not (eq_body or derived_eq or ast_node):
            continue
        bitwise = _re.search(
            r"to_bits\([^)]*\)\s*==|==\s*[\w.]+\.to_bits\(|as_slice_unchecked::<i|to_ne_bytes|as i64\)",
            eq_body) is not None
        canonical = ("== 0.0" in body) or ("0.0 ==" in body)
        if bitwise or canonical:
            continue
        # КАЛИБРОВКА №23 (#664): тип БЕЗ `Eq` не может стать ключом `HashMap`/
        # `HashSet` — трейт-борунд `K: Eq + Hash`. ИЗМЕРЕНО на `iced`
        # (`LineHeight`: `derive(PartialEq)` без `Eq`, `impl Hash` с `to_bits()`):
        # нарушение контракта недостижимо, потому что ключа такого типа не
        # существует. Помечаем `unreachable_no_eq`, а не выдаём за закон.
        # Подстрочный поиск вместо длинной регулярки: регулярка на iced
        # возвращала False на заведомо присутствующем `impl Eq for T`
        # (проверено отдельно), поэтому сопоставление здесь простое и явное.
        has_eq = ("impl Eq for " + tname) in src
        if not has_eq:
            for _dm in _re.finditer(r"#\[derive\(([^)]*)\)\]", src):
                if "Eq" in [x.strip() for x in _dm.group(1).split(",")]:
                    _after = src[_dm.end():_dm.end() + 300]
                    if _re.search(r"(?:struct|enum)\s+" + _re.escape(tname) + r"\b", _after):
                        has_eq = True
                        break
        if not has_eq:
            out.append({
                "law": "unreachable_no_eq", "symbol": tname + "::Hash",
                "detail": ("Hash по битам при числовом PartialEq, но тип НЕ реализует Eq: "
                           "ключом HashMap/HashSet быть не может (борунд K: Eq + Hash) — "
                           "нарушение недостижимо, это не репорт"),
                "unreachable": True, "hot": False,
            })
            continue
        out.append({
            "law": "eq-hash-mismatch", "symbol": tname + "::Hash",
            "detail": "to_bits() inside impl Hash while PartialEq is numeric: "
                      "-0.0 == 0.0 but the bits differ",
            "witness": {"a": tname + "(0.0)", "b": tname + "(-0.0)",
                        "eq": True, "hash_equal": False},
        })
    for m in _re.finditer(r"#\[derive\(([^)]*)\)\][^;{]*?(?:pub\s+)?struct\s+(\w+)\s*\{", src):
        derive, name = m.group(1), m.group(2)
        if "Hash" not in derive or "PartialEq" in derive:
            continue
        eq_body = _body_of(src, r"impl\s+PartialEq\s+for\s+" + _re.escape(name) + r"\b")
        if not eq_body:
            continue
        sbody = _body_of(src, r"(?:pub\s+)?struct\s+" + _re.escape(name) + r"\s*\{") or ""
        fields = [m2.group(1) for m2 in _re.finditer(r"(?:pub\s+)?(\w+)\s*:", sbody)]
        if len(fields) < 2:
            continue
        ignored = [f for f in fields if f not in eq_body]
        transforms = _re.search(r"eq_ignore_ascii_case|to_lowercase|casefold|\*\s*\w+\.", eq_body) is not None
        if not ignored and not transforms:
            continue
        out.append({
            "law": "eq-hash-mismatch", "symbol": name,
            "detail": "derive(Hash) with hand-written PartialEq that ignores "
                      + ("fields " + ", ".join(ignored) if ignored else "field content (transforms)")
                      + ": ignored parts still enter the hash",
            "witness": {"a": name + "(+build1)", "b": name + "(+build2)",
                        "eq": True, "hash_equal": False},
        })
    return out


def check_rust_ord_non_total(src: str) -> list:
    """ord-non-total: `impl Ord` есть, а `PartialOrd` может вернуть `None`.

    Стандарт требует `a.partial_cmp(&b) == Some(a.cmp(&b))`. Если ручной
    `partial_cmp` возвращает `None` (обычно из-за NaN) или делегирует во
    float-`partial_cmp`, контракт `Ord` нарушен — а `sort()` в современном
    Rust на таком типе паникует с "user-provided comparison function does not
    correctly implement a total order".
    """
    out = []
    for m in _re.finditer(r"impl(?:<[^>]*>)?\s+(?:[\w:]+::)?Ord\s+for\s+(\w+)", src):
        name = m.group(1)
        pord = _body_of(
            src, r"impl(?:<[^>]*>)?\s+(?:[\w:]+::)?PartialOrd\s+for\s+"
            + _re.escape(name) + r"\b") or ""
        if not pord:
            continue
        if _re.search(r"Some\s*\(\s*self\.cmp\s*\(", pord) and "return None" not in pord:
            continue                       # эталон: total_cmp через cmp
        # КАЛИБРОВКА №12: `.partial_cmp(` сам по себе не порок — на u64/usize
        # он тотален. Нужен либо явный `return None`, либо float-поле.
        float_field = _re.search(r"\b\w+\s*:\s*f(?:32|64)\b", src) is not None or \
            _re.search(r"is_nan\s*\(|f64::NAN|f32::NAN", pord) is not None
        bad = bool(_re.search(r"return\s+None", pord)) or (
            bool(_re.search(r"\.partial_cmp\s*\(", pord)) and float_field)
        if not bad:
            continue
        out.append({
            "law": "ord-non-total", "symbol": name,
            "detail": "impl Ord is declared, but partial_cmp can return None "
                      "(NaN guard or float partial_cmp): Ord must be total",
            "witness": {"a": name + "(NaN)", "b": name + "(1.0)",
                        "partial_cmp": None, "cmp": "some Ordering"},
        })
    return out


def check_rust_eq_ord(src: str) -> list:
    """eq-ord-mismatch: `Eq` + числовой `PartialEq`, но `Ord` через `total_cmp`.

    `total_cmp` различает `-0.0` и `0.0`, а числовой `==` — нет, поэтому
    `a == b`, но `a.cmp(&b) == Less`. Это ломает аксиому `a == b <=> a.cmp(&b)
    == Equal`, на которой стоят `BTreeMap`, `BTreeSet`, `binary_search` и
    `sort`. Эталон — Graphite::Priority, где `PartialEq` сам идёт через `cmp`.
    """
    out = []
    for m in _re.finditer(r"impl(?:<[^>]*>)?\s+(?:[\w:]+::)?Ord\s+for\s+(\w+)", src):
        name = m.group(1)
        ord_body = _body_of(
            src, r"impl(?:<[^>]*>)?\s+(?:[\w:]+::)?Ord\s+for\s+" + _re.escape(name) + r"\b") or ""
        # total_cmp может жить и в PartialOrd, а Ord просто делегировать:
        # `self.partial_cmp(other).unwrap()`. Обе формы ломают аксиому.
        pord_body = _body_of(
            src, r"impl(?:<[^>]*>)?\s+(?:[\w:]+::)?PartialOrd\s+for\s+"
            + _re.escape(name) + r"\b") or ""
        if "total_cmp" not in ord_body and "total_cmp" not in pord_body:
            continue
        eq_body = _body_of(src, r"impl\s+PartialEq\s+for\s+" + _re.escape(name) + r"\b") or ""
        if _re.search(r"\bcmp\s*\(|total_cmp", eq_body):
            continue                       # эталон: сравнение уже побитовое
        if "to_bits" in eq_body:
            continue                       # makepad/river: `to_bits() ==` совпадает с total_cmp
        derives = ""
        for d in RUST_DERIVE_RE.finditer(src):
            if d.group("name") == name:
                derives = d.group("derive")
                break
        if not derives:
            # tuple-структуры вроде `pub struct Pixels(pub(crate) f32);` не
            # попадают в RUST_DERIVE_RE (он ждёт тело в скобках) — читаем
            # атрибут перед объявлением.
            pos = src.find(f"struct {name}")
            if pos < 0:
                pos = src.find(f"enum {name}")
            if pos > 0:
                found = _re.findall(r"#\[derive\(([^)]*)\)\]", src[max(0, pos - 300):pos])
                derives = found[-1] if found else ""
        has_eq = "impl Eq for" in src and _re.search(
            r"impl\s+Eq\s+for\s+" + _re.escape(name) + r"\b", src) is not None
        if not has_eq and not _re.search(r"\bEq\b", derives):
            continue
        numeric = bool(_re.search(r"\bPartialEq\b", derives)) or bool(
            _re.search(r"==\s*other\.|self\.\w+\s*==", eq_body))
        if not numeric:
            continue
        container = bool(_re.search(
            r"BTreeMap|BTreeSet|BinaryHeap|\.sort\s*\(|\.sort_unstable\s*\("
            r"|\.binary_search\s*\(", src))
        out.append({
            "law": "eq-ord-btree" if container else "eq-ord-mismatch", "symbol": name,
            "container": container,
            "detail": "Eq with a numeric PartialEq but Ord uses total_cmp: "
                      "-0.0 == 0.0 while cmp says Less, breaking BTreeMap/BTreeSet",
            "witness": {"a": name + "(-0.0)", "b": name + "(0.0)",
                        "eq": True, "cmp": "Less"},
        })
    return out


def hunt_rust_tree(root: Path) -> dict:
    """.rs вне target/tests/examples: сколько проверено и что найдено."""
    checked = 0
    findings = []
    for p in sorted(Path(root).rglob("*.rs")):
        if set(p.parts) & {"target", "tests", "examples", "benches"}:
            continue
        try:
            src = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        checked += 1
        for f in (check_rust_derive_ord(src) + check_rust_eq_hash(src)
                  + check_rust_eq_ord(src)):
            f["file"] = str(p)
            findings.append(f)
    return {"root": str(root), "checked": checked, "findings": findings}


def selftest() -> int:
    bad = 0

    def ok(cond, label):
        nonlocal bad
        print(("[OK]   " if cond else "[FAIL] ") + label)
        if not cond:
            bad += 1

    def broken_clamp(x, lo, hi):
        return max(lo, x)                      # верхнюю границу забыли

    def good_clamp(x, lo, hi):
        return max(lo, min(x, hi))

    def bad_split(total, weights):
        return [total // len(weights)] * len(weights)

    def good_split(total, weights):
        s = sum(weights) or 1
        parts = [total * w // s for w in weights]
        parts[0] += total - sum(parts)
        return parts

    ok(len(check_clamp(broken_clamp)) > 0, "сломанный clamp пойман")
    ok(check_clamp(good_clamp) == [], "правильный clamp молчит")
    ok(len(check_split(bad_split)) > 0, "потерянный цент пойман")
    ok(check_split(good_split) == [], "точный split молчит")

    import tempfile
    w = Path(tempfile.mkdtemp())
    pkg = w / "fixtpkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("from .impl import public_fn\n", encoding="utf-8")
    (pkg / "impl.py").write_text(
        "def public_fn():\n    return 1\n\n\ndef linear(x, factor):\n    return x\n",
        encoding="utf-8")
    pub = exported_names(pkg / "__init__.py")
    ok("public_fn" in pub and "linear" not in pub,
       "внутренний linear отвергнут фильтром __init__")
    broken_frac = '''
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct Fraction { pub n: i64, pub d: i64 }
impl Add for Fraction {
    fn add(self, rhs: Self) -> Self {
        Fraction::new(self.n * rhs.d + rhs.n * self.d, self.d * rhs.d)
    }
}
'''
    broken_dec = '''
#[derive(Debug, Clone, Copy, PartialEq, PartialOrd)]
pub struct Decimal { pub mantissa: i64, pub scale: u8 }
impl Add for Decimal { fn add(self, o: Self) -> Self { self } }
'''
    good_newtype = '''
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct Meter(i64);
'''
    good_money = '''
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct Money { pub dollars: i64, pub cents: u8 }
impl Add for Money { fn add(self, o: Self) -> Self { self } }
'''
    good_manual = '''
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Fraction { pub n: i64, pub d: i64 }
impl Add for Fraction { fn add(self, o: Self) -> Self { self } }
impl PartialOrd for Fraction {
    fn partial_cmp(&self, o: &Self) -> Option<Ordering> {
        ((self.n as i128) * (o.d as i128)).partial_cmp(&((o.n as i128) * (self.d as i128)))
    }
}
'''
    f1 = check_rust_derive_ord(broken_frac)
    f2 = check_rust_derive_ord(broken_dec)
    ok(len(f1) == 1 and f1[0]["witness"]["derive_says"] == "Greater"
       and f1[0]["witness"]["math_says"] == "Less",
       "derive-ord: Fraction{n,d} пойман (1/3 > 1/2 по полям)")
    ok(len(f2) == 1 and f2[0]["witness"]["derive_says"] == "Less"
       and f2[0]["witness"]["math_says"] == "Greater",
       "derive-ord: Decimal{mantissa,scale} пойман (2 vs 1.00)")
    ok(check_rust_derive_ord(good_newtype) == [], "derive-ord: newtype Meter(i64) молчит")
    ok(check_rust_derive_ord(good_money) == [], "derive-ord: Money{dollars,cents} молчит")
    ok(check_rust_derive_ord(good_manual) == [], "derive-ord: ручной i128 PartialOrd молчит")
    w2 = Path(_tempfile.mkdtemp())
    (w2 / "a.rs").write_text(broken_frac, encoding="utf-8")
    (w2 / "b.rs").write_text(good_money, encoding="utf-8")
    big_rat = '''
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Rational { pub numerator: BigInt, pub denominator: BigInt }
'''
    f3 = check_rust_derive_ord(big_rat)
    ok(len(f3) == 1 and f3[0]["witness"]["derive_says"] == "Greater"
       and f3[0]["witness"]["math_says"] == "Less",
       "derive-ord: Rational{numerator: BigInt, denominator: BigInt} без impl Add пойман")
    r2 = hunt_rust_tree(w2)
    ok(r2["checked"] == 2 and len(r2["findings"]) == 1,
       "derive-ord: hunt_rust_tree — 2 файла, 1 находка")

    float_bits = '''
impl PartialEq for F { fn eq(&self, o: &Self) -> bool { self.0 == o.0 } }
impl Hash for F { fn hash<H: Hasher>(&self, s: &mut H) { self.0.to_bits().hash(s); } }
'''
    total_float = '''
impl PartialEq for TotalFloat { fn eq(&self, o: &Self) -> bool { self.0.to_bits() == o.0.to_bits() } }
impl Hash for TotalFloat { fn hash<H: Hasher>(&self, s: &mut H) { self.0.to_bits().hash(s); } }
'''
    version_eq = '''
#[derive(Clone, Debug, Eq, Hash)]
pub struct Version { pub major: u64, pub build: String }
impl PartialEq for Version {
    fn eq(&self, o: &Self) -> bool { self.major == o.major }
}
'''
    ok(len(check_rust_eq_hash(float_bits)) == 1, "eq-hash: float-bits-hash (Boa) пойман")
    ok(check_rust_eq_hash(total_float) == [], "eq-hash: побитовый TotalFloat молчит (0 FP)")
    # КАЛИБРОВКА №23 (#664): тип без Eq не может быть ключом HashMap.
    _noeq = ("pub enum LH { R(f32) }\n"
             "impl PartialEq for LH { fn eq(&self, o: &Self) -> bool { true } }\n"
             "impl Hash for LH { fn hash<H>(&self, s: &mut H) { self.0.to_bits().hash(s) } }\n")
    ok(any(x["law"] == "unreachable_no_eq" for x in check_rust_eq_hash(_noeq)),
       "eq-hash: тип без Eq помечен unreachable_no_eq (не репорт)")
    ok(any(x["law"] == "eq-hash-mismatch"
           for x in check_rust_eq_hash(_noeq + "impl Eq for LH {}\n")),
       "eq-hash: тот же код с impl Eq — находка СОХРАНЕНА")

    ok(len(check_rust_eq_hash(version_eq)) == 1, "eq-hash: derive(Hash)+ручной PartialEq пойман")
    swc_number = '''
#[ast_node("Number")]
pub struct Number { pub span: Span, pub value: f64, pub raw: Option<Atom> }
impl Eq for Number {}
#[allow(clippy::derived_hash_with_manual_eq)]
impl Hash for Number {
    fn hash<H: Hasher>(&self, state: &mut H) {
        fn integer_decode(val: f64) -> (u64, i16, i8) {
            let bits: u64 = f64::to_bits(val);
            let sign: i8 = if bits >> 63 == 0 { 1 } else { -1 };
            (bits & 0xfffffffffffff, 0, sign)
        }
        self.span.hash(state);
        integer_decode(self.value).hash(state);
    }
}
'''
    ok(len(check_rust_eq_hash(swc_number)) == 1,
       "eq-hash: swc Number (f64::to_bits функцией + #[ast_node]) пойман")
    fl_no_eq = '''
struct Fl<T>(T);
macro_rules! h { () => {
    impl std::hash::Hash for Fl<f64> {
        fn hash<H: std::hash::Hasher>(&self, state: &mut H) {
            state.write(&u64::from_ne_bytes(self.0.to_ne_bytes()).to_ne_bytes())
        }
    }
}; }
'''
    ok(check_rust_eq_hash(fl_no_eq) == [],
       "eq-hash: обёртка Fl<T> без PartialEq молчит (0 FP, калибровка №4)")

    graphite_priority = '''
impl PartialEq for Priority {
    fn eq(&self, other: &Self) -> bool { self.cmp(other) == std::cmp::Ordering::Equal }
}
impl Eq for Priority {}
impl Ord for Priority {
    fn cmp(&self, other: &Self) -> std::cmp::Ordering { self.0.total_cmp(&other.0) }
}
impl Hash for Priority {
    fn hash<H: std::hash::Hasher>(&self, state: &mut H) { self.0.to_bits().hash(state); }
}
'''
    ok(check_rust_eq_hash(graphite_priority) == [],
       "eq-hash: Ord через total_cmp — эталон, не находка (калибровка №8a)")

    graphite_scroll = '''
impl PartialEq for ScrollDelta {
    fn eq(&self, other: &Self) -> bool { self.x == other.x && self.y == other.y }
}
impl Eq for ScrollDelta {}
impl Hash for ScrollDelta {
    fn hash<H: std::hash::Hasher>(&self, state: &mut H) {
        let no_negative_zero = |value: f64| if value == 0. { 0. } else { value };
        no_negative_zero(self.x).to_bits().hash(state);
    }
}
'''
    ok(check_rust_eq_hash(graphite_scroll) == [],
       "eq-hash: канонизация нуля в Hash — эталон (калибровка №8c)")

    partial_cmp_bug = '''
impl PartialEq for Money {
    fn eq(&self, other: &Self) -> bool {
        self.cents.partial_cmp(&other.cents) == Some(std::cmp::Ordering::Equal)
    }
}
impl Eq for Money {}
impl Hash for Money {
    fn hash<H: std::hash::Hasher>(&self, state: &mut H) { self.cents.to_bits().hash(state); }
}
'''
    ok(len(check_rust_eq_hash(partial_cmp_bug)) == 1,
       "eq-hash: partial_cmp + to_bits — НАСТОЯЩИЙ баг, не подавляется (0.0 == -0.0)")

    cosmic_letter_spacing = """
impl PartialEq for LetterSpacing {
    fn eq(&self, other: &Self) -> bool {
        if self.0.is_nan() { other.0.is_nan() } else { self.0 == other.0 }
    }
}
impl Eq for LetterSpacing {}
impl Hash for LetterSpacing {
    fn hash<H: Hasher>(&self, hasher: &mut H) {
        const CANONICAL_NAN_BITS: u32 = 0x7fc0_0000;
        let bits = if self.0.is_nan() {
            CANONICAL_NAN_BITS
        } else {
            // Add +0.0 to canonicalize -0.0 to +0.0
            (self.0 + 0.0).to_bits()
        };
        bits.hash(hasher);
    }
}
"""
    ok(check_rust_eq_hash(cosmic_letter_spacing) == [],
       "eq-hash: (x + 0.0).to_bits() — канонизация IEEE-754 (калибровка №10)")

    # Сторож: канонизация ТОЛЬКО NaN не спасает от -0.0, значит баг на месте
    nan_only = """
impl PartialEq for LetterSpacing {
    fn eq(&self, other: &Self) -> bool { self.0 == other.0 }
}
impl Eq for LetterSpacing {}
impl Hash for LetterSpacing {
    fn hash<H: Hasher>(&self, hasher: &mut H) {
        const CANONICAL_NAN_BITS: u32 = 0x7fc0_0000;
        let bits = if self.0.is_nan() { CANONICAL_NAN_BITS } else { self.0.to_bits() };
        bits.hash(hasher);
    }
}
"""
    ok(len(check_rust_eq_hash(nan_only)) == 1,
       "eq-hash: CANONICAL_NAN_BITS без канонизации нуля — всё ещё находка")

    # --- eq-ord-mismatch: числовой PartialEq + Ord через total_cmp ---
    zed_pixels = '''
#[derive(Copy, Clone, PartialEq)]
pub struct Pixels(pub(crate) f32);
impl Eq for Pixels {}
impl Ord for Pixels {
    fn cmp(&self, other: &Self) -> std::cmp::Ordering { self.0.total_cmp(&other.0) }
}
'''
    ok(len(check_rust_eq_ord(zed_pixels)) == 1,
       "eq-ord: derive(PartialEq) + total_cmp в Ord — находка (Zed::Pixels)")

    graphite_priority_ord = '''
impl PartialEq for Priority {
    fn eq(&self, other: &Self) -> bool { self.cmp(other) == std::cmp::Ordering::Equal }
}
impl Eq for Priority {}
impl Ord for Priority {
    fn cmp(&self, other: &Self) -> std::cmp::Ordering { self.0.total_cmp(&other.0) }
}
'''
    ok(check_rust_eq_ord(graphite_priority_ord) == [],
       "eq-ord: PartialEq через cmp — эталон (Graphite::Priority)")

    bitwise_eq_ord = '''
struct Entry { score: f64, packed: u64 }
impl PartialEq for Entry {
    fn eq(&self, other: &Self) -> bool {
        self.score.to_bits() == other.score.to_bits() && self.packed == other.packed
    }
}
impl Eq for Entry {}
impl Ord for Entry {
    fn cmp(&self, other: &Self) -> Ordering { self.score.total_cmp(&other.score) }
}
'''
    ok(check_rust_eq_ord(bitwise_eq_ord) == [],
       "eq-ord: PartialEq через to_bits — эталон (river::Entry, makepad)")

    zed_btree = (
        "#[derive(PartialEq)]\npub struct Px(f64);\n"
        "impl Eq for Px {}\n"
        "impl Ord for Px { fn cmp(&self, o: &Self) -> Ordering { self.0.total_cmp(&o.0) } }\n"
        "fn f() { let mut m: BTreeMap<Px, u8> = BTreeMap::new(); }\n")
    hits = check_rust_eq_ord(zed_btree)
    ok(len(hits) == 1 and hits[0]["law"] == "eq-ord-btree",
       "eq-ord: BTreeMap в файле поднимает подвид eq-ord-btree")

    non_total = '''
impl Ord for Candidate {
    fn cmp(&self, other: &Self) -> Ordering { self.q.total_cmp(&other.q) }
}
impl PartialOrd for Candidate {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        if self.q.is_nan() { return None };
        Some(self.cmp(other))
    }
}
'''
    ok(len(check_rust_ord_non_total(non_total)) == 1,
       "ord-non-total: impl Ord + return None — находка (redlib)")

    total_ok = '''
impl Ord for Candidate {
    fn cmp(&self, other: &Self) -> Ordering { self.q.total_cmp(&other.q) }
}
impl PartialOrd for Candidate {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> { Some(self.cmp(other)) }
}
'''
    ok(check_rust_ord_non_total(total_ok) == [],
       "ord-non-total: Some(self.cmp(other)) — эталон, молчит")

    u64_trace = chr(39)*3 + """
struct Trace { line: u64 }
impl Ord for Trace { fn cmp(&self, o: &Self) -> Ordering { self.line.cmp(&o.line) } }
impl PartialOrd for Trace { fn partial_cmp(&self, o: &Self) -> Option<Ordering> { self.line.partial_cmp(&o.line) } }
""" + chr(39)*3
    ok(check_rust_ord_non_total(u64_trace) == [],
       "ord-non-total: u64 partial_cmp тотален — эталон (tarpaulin)")

    print("[LAW-HUNTER-SELFTEST] провалов: %d" % bad)
    return 0 if bad == 0 else 1


def main(argv) -> int:
    import argparse
    import json
    ap = argparse.ArgumentParser(description="law_hunter: тихие математические баги")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--package", help="каталог пакета (с __init__.py)")
    ap.add_argument("--rust", help="каталог с .rs: закон derive-ord-mismatch")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.rust:
        res = hunt_rust_tree(Path(a.rust))
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
        else:
            _real = [f for f in res["findings"] if not f.get("unreachable")]
            _unreach = len(res["findings"]) - len(_real)
            print("%s: проверено %d .rs, находок %d%s"
                  % (res["root"], res["checked"], len(_real),
                     (" (+%d недостижимых, не репорт)" % _unreach) if _unreach else ""))
            for f in res["findings"]:
                # КАЛИБРОВКА №23: недостижимое (тип без Eq) печатается
                # ОТДЕЛЬНОЙ меткой и не считается находкой — иначе отчёт
                # выдаёт за закон то, что не может стать ключом HashMap.
                _tag = "[UNREACHABLE]" if f.get("unreachable") else "[LAW]"
                print("  %s %s :: %s" % (_tag, f["symbol"], f["detail"]))
        return 0
    if not a.package:
        ap.error("нужен --package, --rust или --selftest")
    p = Path(a.package)
    res = hunt_package(p, p.name)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print("%s: проверено %d, находок %d %s"
              % (res["pkg"], res["checked"], len(res["findings"]), res["reason"]))
    for f in res["findings"]:
        print("  [LAW] %s :: %s" % (f["symbol"], f["law"]))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
