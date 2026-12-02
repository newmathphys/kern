#!/usr/bin/env python3
"""ДВА ДЕТЕКТОРА RUST, КОТОРЫХ НЕ БЫЛО В АВТОМАТИКЕ: `nan-sort` и `utf8-nth`.

ЗАЧЕМ (измерено, а не предположено). План окна №38 требовал перевести ночные
шарды на три «проверенных» класса Rust. Проверка фактом показала: `law_hunter`
покрывает `eq-hash`, `eq-ord`, `ord-non-total`, но НЕ покрывает два класса,
которые дали ВЛИТЫЕ фиксы:

    $ python3 tools/law_hunter.py --rust ~/.cache/kern/repos/fvs
    … проверено 1 .rs, находок 0          <- а `nan-sort` найден там РУКАМИ

Значит «переключить шарды на проверенные классы» без этих двух детекторов
означало бы переключить их на пустоту. Оба класса детерминированы и не требуют
решателя: это чистое сопоставление формы, зато с отсевом законных случаев.

КЛАСС 1 — `nan-sort`: `partial_cmp(...).unwrap()` над вычисленным значением в
ПУБЛИЧНОЙ функции. `NaN.partial_cmp(x)` = `None` → паника в сортировке, которую
вызывает пользователь. ЗАКОННЫЕ случаи отсеиваются: `unwrap_or(Equal)`,
`total_cmp`, явная проверка `is_nan`, и типы без NaN (`Instant`, `Duration`,
`SystemTime`) — там `partial_cmp` тотален.

КЛАСС 2 — `utf8-nth`: `chars().nth(k).unwrap()` в ПУБЛИЧНОЙ функции без проверки
длины/`starts_with`/`is_char_boundary` рядом. `nth` за пределами строки даёт
`None` → паника на входе, который API не запрещает.

ЗАПУСК:  python3 tools/rust_laws_extra.py --selftest [--rs DIR]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# ЕДИНЫЙ инвариант с `law_hunter`: тестовые модули — не публичный код.
from law_hunter import strip_test_mods

# `partial_cmp(...)` с `.unwrap()`/`.expect(` в той же цепочке, но НЕ `unwrap_or`.
_NAN_SORT = re.compile(
    r"partial_cmp\s*\([^)]*\)\s*\.\s*(?:unwrap\s*\(\s*\)|expect\s*\()")
_NAN_OK = re.compile(r"unwrap_or|total_cmp|is_nan|NAN|is_none|is_finite")
# ДЕФЕКТ, НАЙДЕННЫЙ ЧТЕНИЕМ (iced/core/src/gradient.rs:70): гард
# `if offset.is_finite() && (0.0..=1.0).contains(&offset)` делает
# `partial_cmp` тотальным, а детектор без `is_finite` объявлял панику — ЛОЖНО.
# Такие примеры идут в калибровку (`_FINITE`), а не в отчёт.

_NO_NAN_TYPES = re.compile(r"\b(Instant|Duration|SystemTime|SystemTimeError)\b")
# `chars().nth(k).unwrap()` / `.expect(`.
_UTF8_NTH = re.compile(
    r"chars\s*\(\s*\)\s*\.\s*nth\s*\([^)]*\)\s*\.\s*(?:unwrap\s*\(\s*\)|expect\s*\()")
_UTF8_OK = re.compile(
    r"is_char_boundary|char_indices|starts_with|ends_with|\.len\s*\(\s*\)\s*[<>]="
    r"|\.get\s*\(|\.chars\s*\(\s*\)\s*\.count|chars\.count|nth_or")
_PUB_FN = re.compile(r"\bpub(?:\([^)]*\))?\s+(?:async\s+)?fn\s+([A-Za-z_]\w*)")
_FN_ANY = re.compile(
    r"\b(?P<pub>pub(?:\s*\([^)]*\))?\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?fn\s+"
    r"(?P<name>[A-Za-z_]\w*)")
_IMPL_DECL = re.compile(r"impl(?:<[^>]*>)?\s+(?:[\w:<>,&'\s]*?\s+for\s+)?([A-Za-z_]\w*)[^{]*\{")


def _block_end(src: str, brace: int) -> int:
    """Индекс закрывающей скобки для `{` в позиции `brace` (баланс)."""
    depth, j = 0, brace
    while j < len(src):
        if src[j] == "{":
            depth += 1
        elif src[j] == "}":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return len(src) - 1


def _fn_spans(src: str) -> list:
    """Интервалы тел функций: [(start, end, name, is_pub)]."""
    spans = []
    for m in _FN_ANY.finditer(src):
        brace = src.find("{", m.end())
        if brace < 0:
            continue
        spans.append((m.start(), _block_end(src, brace), m.group("name"),
                      bool(m.group("pub"))))
    return spans


def _impl_type_at(src: str, pos: int) -> str:
    """Тип из ближайшего `impl ... {`, ВНУТРИ тела которого лежит `pos`."""
    best = ""
    for m in _IMPL_DECL.finditer(src):
        brace = src.find("{", m.start())
        if brace < 0 or brace > pos:
            continue
        if pos <= _block_end(src, brace):
            best = m.group(1)
    return best


def _enclosing_fn(src: str, pos: int) -> tuple:
    """Ближайшая ОБЪЕМЛЮЩАЯ функция: (имя, публична ли) или ("", False).

    ДЕФЕКТ, НАЙДЕННЫЙ НА ЖИВОМ ФАЙЛЕ (kurbo/src/cubicbez.rs:974): прежняя версия
    брала ЛЮБУЮ `pub fn` ВЫШЕ по файлу и подписывала находку ЧУЖИМ именем —
    `solve_monotonic_for_y` вместо реально объемлющей `CubicBez::extrema`. Человек
    шёл читать не ту функцию (класс `BRANCH_MISMATCH` из ночного контура).
    Второе: метод трейта (`impl Curves for Bez { fn extrema(..) }`) не помечен
    `pub`, хотя путь публичный — публичность берём из типа в заголовке `impl`.
    """
    best, best_span = ("", False), None
    for start, end, name, is_pub in _fn_spans(src):
        if start <= pos <= end:
            span = end - start
            if best_span is None or span < best_span:
                if is_pub:
                    public = True
                else:
                    ty = _impl_type_at(src, start)
                    public = bool(ty) and re.search(
                        r"pub\s+(?:struct|enum|trait|type)\s+" + re.escape(ty) + r"\b",
                        src) is not None
                best, best_span = (name, public), span
    return best


def _window(src: str, pos: int, before: int = 4, after: int = 1) -> str:
    lines = src.splitlines(keepends=True)
    idx, acc = 0, 0
    for i, ln in enumerate(lines):
        acc += len(ln)
        if acc > pos:
            idx = i
            break
    return "".join(lines[max(0, idx - before): idx + after + 1])


def _fn_body(src: str, pos: int) -> str:
    """Тело функции, содержащей позицию: от `{` после её заголовка до парной `}`.

    Нужно, чтобы отличить «сортируем то, что пришло аргументом» от «сортируем то,
    что вернул хелпер»: во втором случае защита (`is_finite`) может стоять ВНУТРИ
    хелпера, и обвинение без чтения вызываемого кода — догадка.
    """
    head = src.rfind("fn ", 0, pos)
    if head < 0:
        return ""
    open_brace = src.find("{", head)
    if open_brace < 0:
        return ""
    depth = 0
    for i in range(open_brace, min(len(src), open_brace + 20000)):
        ch = src[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[open_brace:i + 1]
    return ""


_SORT_RECV = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*\.\s*sort(?:_unstable)?_by")
# `let mut xs = helper(...)` / `let xs = helper(...)` / `xs = helper(...)`
_CALL_ASSIGN = r"^\s*(?:let\s+(?:mut\s+)?%s\s*=|%s\s*=)\s*[A-Za-z_][\w:]*\s*(?:::<[^>]*>)?\s*\("


def nan_sort(src: str) -> list:
    out = []
    src = strip_test_mods(src)     # тестовые хелперы — не публичный API (kurbo: mod tests)
    for m in _NAN_SORT.finditer(src):
        line = src.count("\n", 0, m.start()) + 1
        fn, public = _enclosing_fn(src, m.start())
        if not (fn and public):
            continue                      # приватный путь — не наш отчёт
        ctx = _window(src, m.start(), before=4, after=1)
        if _NAN_OK.search(m.group(0)) or _NAN_OK.search(ctx):
            continue                      # уже защищено или unwrap_or(Equal)
        if _NO_NAN_TYPES.search(ctx):
            continue                      # Instant/Duration: NaN невозможен
        # ДЕФЕКТ #657 (найдено охотой на greptimedb/polars/qdrant): ЗАЩИТА НА
        # УРОВЕНЬ НИЖЕ. `collect_window_values(...)` отфильтровал `is_finite()`
        # внутри себя, и `partial_cmp().unwrap()` над его результатом безопасен.
        # Детектор без межпроцедурного чтения обвинял — три ложных срабатывания
        # на трёх живых проектах подряд. Теперь это ЗАМЕТКА (класс N) с названной
        # причиной, а не находка: честнее сказать «слайс пришёл из вызова, проверьте
        # фильтр внутри», чем обвинить верный код.
        recv = _SORT_RECV.search(src[max(0, m.start() - 200): m.end()])
        body = _fn_body(src, m.start())
        if recv and body:
            var = re.escape(recv.group(1))
            if re.search(_CALL_ASSIGN % (var, var), body, re.M):
                out.append({"law": "nan-sort", "line": line, "symbol": fn,
                            "note": "слайс `%s` получен ВЫЗОВОМ функции: фильтр "
                                    "`is_finite` может стоять внутри неё — это "
                                    "НЕОПРЕДЕЛЁННОСТЬ (N), не находка" % recv.group(1)})
                continue
        out.append({"law": "nan-sort", "line": line, "symbol": fn,
                    "detail": "partial_cmp().unwrap() над float в публичной "
                              "функции: NaN даёт None → паника в сортировке"})
    return out


def utf8_nth(src: str) -> list:
    out = []
    src = strip_test_mods(src)     # тот же инвариант, что у nan_sort
    for m in _UTF8_NTH.finditer(src):
        line = src.count("\n", 0, m.start()) + 1
        fn, public = _enclosing_fn(src, m.start())
        if not (fn and public):
            continue
        ctx = _window(src, m.start(), before=5, after=0)
        if _UTF8_OK.search(ctx):
            continue                      # длина/граница проверена рядом
        out.append({"law": "utf8-nth", "line": line, "symbol": fn,
                    "detail": "chars().nth(k).unwrap() без проверки длины: "
                              "k за концом строки → паника"})
    return out




def find_all(src: str) -> list:
    return nan_sort(src) + utf8_nth(src)


# КАЛИБРОВКА: формы взяты из ЖИВЫХ файлов, а не придуманы.
_FVS_PREFIX = """
use rayon::prelude::*;
pub struct FastVectorSimilarity;
impl FastVectorSimilarity {
    pub fn compute_densities(&self, x: &[f64], y: &[f64]) -> Vec<f64> {
        let mut ranks: Vec<(usize, f64)> = vec![];
        ranks.par_sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap());
        ranks.iter().map(|v| v.1).collect()
    }
}
"""
_FVS_FIXED = _FVS_PREFIX.replace(".unwrap()", ".unwrap_or(std::cmp::Ordering::Equal)")
_GUARDED = _FVS_PREFIX.replace(
    "a.1.partial_cmp(&b.1).unwrap()",
    "if a.1.is_nan() { std::cmp::Ordering::Equal } else { "
    "a.1.partial_cmp(&b.1).unwrap() }")
_FINITE = """
impl Gradient {
    pub fn add_stop(mut self, offset: f32) -> Self {
        if offset.is_finite() && (0.0..=1.0).contains(&offset) {
            let idx = self.stops.binary_search_by(|s| s.offset.partial_cmp(&offset).unwrap());
            let _ = idx;
        }
        self
    }
}
"""
_INSTANT = """
pub fn oldest(times: &[(u64, Instant)]) -> Instant {
    times.iter().min_by(|a, b| a.1.partial_cmp(&b.1).unwrap()).unwrap().1
}
"""
_PRIVATE = """
fn helper(v: &[f64]) -> f64 {
    v.iter().min_by(|a, b| a.partial_cmp(b).unwrap()).copied().unwrap()
}
"""
_VGER = """
impl Tree {
    pub fn nth_char(&self, text: &str, i: usize) -> char {
        let c = text.chars().nth(i).unwrap();
        c
    }
}
"""
_VGER_FIXED = _VGER.replace("let c = text.chars().nth(i).unwrap();",
                            "if !text.starts_with(\"\") || i >= text.len() { return ' '; }\n"
                            "        let c = text.chars().nth(i).unwrap();")


# КАЛИБРОВКА (kurbo, ночь 2026-11-30): два дефекта САМОГО детектора, оба из живого файла.
# 1) Тестовый хелпер внутри `#[cfg(test)] mod tests` — не публичный код, но старая
#    версия его резала и приносила находку `common.rs:970`.
_TEST_MOD_TAIL = """pub fn sort_me(v: &mut Vec<f64>) {
    v.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let _ = v;
}
#[cfg(test)]
mod tests {
    fn verify(mut v: Vec<f64>) {
        v.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let _ = v;
    }
}
"""
# 2) Находка внутри метода трейта: старая версия подписывала её ЧУЖИМ именем
#    (`solve_monotonic_for_y`), потому что брала любую `pub fn` выше по файлу.
# ДЕФЕКТ #657: слайс пришёл из ВЫЗОВА хелпера (внутри может стоять `is_finite`) —
# это заметка N, а не находка. Форма взята из greptimedb iqr.rs (охота 2026-12-02).
_HELPER_GUARD = """pub fn iqr(array: &Float64Array, range: &Range<usize>) -> Result<f64> {
    let mut window_values = collect_window_values(array, range);
    window_values.sort_unstable_by(|a, b| a.partial_cmp(b).unwrap());
    Ok(window_values[0])
}
"""
# Двусторонний контроль: срез ИЗ АРГУМЕНТА публичной функции (как plotters quartiles.rs)
# обязан остаться находкой — иначе «починка» была бы глушением детектора.
_RAW_ARG = """pub fn new<T: Into<f64> + Copy + PartialOrd>(s: &[T]) -> Self {
    let mut s = s.to_vec();
    s.sort_unstable_by(|a, b| a.partial_cmp(b).unwrap());
    Self { s }
}
"""

_ATTR = """pub struct Bez;

pub fn earlier_helper(x: f64) -> f64 {
    x
}

impl Curves for Bez {
    fn extrema(&self) -> Vec<f64> {
        let mut xs = vec![1.0];
        xs.sort_by(|a, b| a.partial_cmp(b).unwrap());
        xs
    }
}
"""


def _selftest() -> int:
    """Каждый детектор — ПОЛОЖИТЕЛЬНЫЙ и ОТРИЦАТЕЛЬНЫЙ случай, иначе он
    декорация (урок #475: гейт, который не умеет отказать, ничего не сторожит)."""
    bad = 0

    def ok(cond, name):
        nonlocal bad
        if not cond:
            bad += 1
            print(f"  [FAIL] {name}")

    ok(len(nan_sort(_FVS_PREFIX)) == 1, "nan-sort: форма из fvs найдена (1)")
    ok(len(nan_sort(_FVS_FIXED)) == 0, "nan-sort: unwrap_or(Equal) — не находка")
    ok(len(nan_sort(_GUARDED)) == 0, "nan-sort: гард is_finite — не находка (iced)")
    ok(len(nan_sort(_FINITE)) == 0, "nan-sort: гард is_finite — не находка (iced)")
    ok(len(nan_sort(_INSTANT)) == 0, "nan-sort: Instant/Duration отсеян")
    ok(len(nan_sort(_PRIVATE)) == 0, "nan-sort: приватная функция не отчёт")

    ok(len(utf8_nth(_VGER)) == 1, "utf8-nth: форма из vger найдена (1)")
    ok(len(utf8_nth(_VGER_FIXED)) == 0, "utf8-nth: проверка длины рядом — не находка")
    ok(len(utf8_nth(_FVS_PREFIX)) == 0, "utf8-nth: чужой класс не срабатывает")

    # 10-11-я точки (kurbo, 2026-11-30): дефекты САМОГО детектора, найденные на живом
    # файле. Без них «находка» уходила человеку с чужим именем функции и из тестов.
    ok(len(nan_sort(_TEST_MOD_TAIL)) == 1,
       "nan-sort: #[cfg(test)] mod tests не считается (kurbo common.rs:970)")
    _attr = nan_sort(_ATTR)
    ok(len(_attr) == 1 and _attr[0]["symbol"] == "extrema",
       "nan-sort: символ — объемлющая extrema, а не earlier_helper (kurbo cubicbez.rs:974)")
    # ДЕФЕКТ #657 (охота на greptimedb/polars/qdrant, 2026-12-02): ЗАЩИТА НА УРОВЕНЬ
    # НИЖЕ. Слайс пришёл из `collect_window_values(...)`, а `is_finite` стоит ВНУТРИ
    # хелпера — детектор без межпроцедурного чтения обвинял верный код (три проекта
    # подряд). Теперь это заметка (N), а НЕ находка. Двусторонне: plotters (срез из
    # аргумента публичной функции) обязан остаться находкой.
    ok(len([x for x in nan_sort(_HELPER_GUARD) if "detail" in x]) == 0
       and len([x for x in nan_sort(_HELPER_GUARD) if "note" in x]) == 1,
       "nan-sort: слайс из вызова -> заметка N, не находка (greptimedb iqr.rs:153)")
    ok(len([x for x in nan_sort(_RAW_ARG) if "detail" in x]) == 1,
       "nan-sort: срез из аргумента -> по-прежнему находка (plotters quartiles.rs:48)")
    print(f"[RUST-LAWS-SELFTEST] точек 13 | провалов: {bad}")
    return 0 if bad == 0 else 1


def _scan_dir(root: Path) -> None:
    skip = {"examples", "example", "tests", "test", "benches", "bench"}
    files = [p for p in root.rglob("*.rs")
             if ".git" not in p.parts and not (skip & set(p.parts))]
    total = 0
    for p in files:
        try:
            src = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for it in find_all(src):
            total += 1
            print(f"{p}:{it['line']} [{it['law']}] {it['symbol']} — {it['detail'][:70]}")
    print(f"{root}: проверено {len(files)} .rs, находок {total}")


def main(argv: list[str]) -> int:
    if "--selftest" in argv:
        return _selftest()
    if "--rs" in argv:
        _scan_dir(Path(argv[argv.index("--rs") + 1]))
        return 0
    print("usage: rust_laws_extra.py --selftest | --rs DIR")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
