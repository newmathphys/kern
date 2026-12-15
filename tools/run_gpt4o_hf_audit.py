#!/usr/bin/env python3
"""Аудит ПОДЛИННЫХ генераций GPT-4o через открытый датасет (без ключей и 429).

Источник: `nvidia/Scoring-Verifiers` (Hugging Face), файлы `MBPP-R.jsonl` / `HE-R.jsonl`.
В каждой строке: `task_id`, `prompt`, `canonical_solution` (эталон авторов задачи) и
`all_solutions` — реальные сгенерированные варианты с оценкой прохождения тестов.
Кода моделей мы не пишем: подаём пару (эталон, ответ модели) в штатный
`tools/kern_contracts.py --diff-equiv`.

Запуск:
  python3 tools/run_gpt4o_hf_audit.py [--jsonl /tmp/hf_gpt4o/MBPP-R.jsonl] [--limit 40]
Если файла нет — скачивается curl'ом (публичный URL, без авторизации).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "tools" / "kern_contracts.py"
URL = "https://huggingface.co/datasets/nvidia/Scoring-Verifiers/resolve/main/MBPP-R.jsonl"
DOC_EN = ROOT / "docs" / "GPT4O_AUDIT.md"
DOC_RU = ROOT / "docs" / "GPT4O_AUDIT.ru.md"
EVID = ROOT / "docs" / "evidence" / "gpt4o_hf_audit.json"


def get_jsonl(path: Path) -> Path:
    if path.exists() and path.stat().st_size > 1000:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"[i] скачиваю {URL} …")
    with urllib.request.urlopen(URL, timeout=300) as r:
        path.write_bytes(r.read())
    return path


def norm(code: str) -> str:
    """В датасете строки разделены `\\r` — приводим к обычным переводам строк."""
    return code.replace("\r\n", "\n").replace("\r", "\n")


def full_code(prompt: str, sol: str) -> str:
    """Собрать валидный код: в HumanEval `prompt` — шапка `def f(...):`, а соль
    идёт с отступом; в MBPP `def` уже внутри canonical_solution.

    Без этой склейки HE-R/HE-R+ давали бы «нет функции» на всём корпусе.
    """
    sol = norm(sol)
    pro = norm(prompt)
    if re.match(r"\s*(def |class |import |from )", sol):
        return sol
    return pro + sol


def pick_solution(row: dict) -> dict | None:
    """Взять НАСТОЯЩУЮ генерацию модели: `rank >= 2` и 0 < score < 1.

    ДЕФЕКТ #714 (нашёл владелец проекта, посмотрев внутрь датасета): в
    `nvidia/Scoring-Verifiers` элемент с `rank == 1` — это ПОБАЙТОВАЯ КОПИЯ
    `canonical_solution` (проверено: 974/974 строк). Первый прогон аудита сравнивал
    эталон сам с собой, отсюда 167 «EQUIVALENT» и 0 «DIVERGED» — тавтология.
    Коварные кандидаты лежат на `rank >= 2` с ЧАСТИЧНЫМ прохождением тестов
    (0 < score < 1): именно они выглядят рабочими, но ломаются на краю.
    """
    sols = row.get("all_solutions") or []
    tricky = [s for s in sols
              if (s.get("rank") or 0) >= 2
              and 0 < (s.get("average_test_score") or 0) < 1
              and (s.get("solution") or "").strip()]
    if not tricky:
        return None
    return max(tricky, key=lambda s: ((s.get("average_test_score") or 0),
                                      -(s.get("rank") or 99)))


def run_diff(a_code: str, b_code: str) -> tuple[str, str]:
    d = Path(tempfile.mkdtemp(prefix="hf-"))
    a, b = d / "a.py", d / "b.py"
    a.write_text(a_code, encoding="utf-8")
    b.write_text(b_code, encoding="utf-8")
    env = {"PATH": f"{ROOT}/.venv/bin:/usr/bin:/bin", "HOME": "/root"}
    p = subprocess.run([sys.executable, str(CLI), "--diff-equiv", str(a), str(b)],
                       capture_output=True, text=True, timeout=300, env=env)
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    m = re.search(r"эквивалентных\D+(\d+).*?разошедшихся\D+(\d+).*?недоказуемых\D+(\d+)", out, re.S)
    if not m:
        return "SKIP", (out.splitlines() or [""])[-1][:140]
    eq, dv, un = (int(x) for x in m.groups())
    if dv:
        cex = [ln.strip() for ln in out.splitlines() if "КОНТРПРИМЕР" in ln]
        return "DIVERGED", (cex[0] if cex else "")[:150]
    if eq:
        return "EQUIVALENT", "доказано KERN"
    if un:
        return "SKIP", [ln.strip() for ln in out.splitlines() if "недоказуем" in ln.lower()][:1][0][:140] \
            if any("недоказуем" in ln.lower() for ln in out.splitlines()) else "недоказуемо"
    return "SKIP", out[-140:]


SCALAR_BAN = re.compile(
    r"[\[\]]|\bfor\b|\bwhile\b|\.append|\.split|\.join|\.sort|\.items\(|\bdict\b|\blist\b|"
    r"\bstr\b|\bset\b|\btuple\b|\.strip|\.replace|lambda|\byield\b|\bimport\b")


def is_scalar(code: str) -> bool:
    """Эвристика разрешимости: без списков/строк/циклов/словарей.

    Нужна, чтобы ЧЕСТНО отделить долю задач, которые KERN вообще моделирует,
    от массы SKIP: MBPP в основном про списки, и это не «провал KERN», а его домен.
    """
    return SCALAR_BAN.search(code) is None


def verify_physically(ref: str, cand: str, cex: str = "") -> tuple[bool, str]:
    """Независимый оракул: сначала ТОЧНЫЙ вектор Z3, потом сетка как фолбэк.

    ДЕФЕКТ #716 (нашёл владелец проекта): `--diff-equiv` уже печатает готовые числа
    контрпримера (`_arg0 = 61, _arg1 = 60, _arg2 = 59`), а я перебирал сетку [-3..3] и
    не дотягивался до 180 в задачах про сумму углов треугольника. Теперь вектор
    парсится из вывода решателя и подставляется напрямую — 0 недоказанных.
    """
    import ast as _ast
    d = Path(tempfile.mkdtemp(prefix="ph-"))
    (d / "ref.py").write_text(ref, encoding="utf-8")
    (d / "cand.py").write_text(cand, encoding="utf-8")

    def _run(args_repr: str) -> str:
        probe = d / "probe.py"
        probe.write_text(
            "import sys\nsys.path.insert(0, '.')\n"
            "import ref as R, cand as C\n"
            f"f = {fn_name!r}\n"
            "a = getattr(R, f); b = getattr(C, f)\n"
            "try: x = a(*ARGS)\n"
            "except Exception as e: x = 'EXC:' + type(e).__name__\n"
            "try: y = b(*ARGS)\n"
            "except Exception as e: y = 'EXC:' + type(e).__name__\n"
            "print('REF', x); print('CAND', y); print('DIFF', x != y)\n"
            .replace("ARGS", args_repr), encoding="utf-8")
        p = subprocess.run([sys.executable, str(probe)], cwd=str(d), capture_output=True,
                           text=True, timeout=120)
        return ((p.stdout or "") + (p.stderr or "")).strip()

    try:
        tree = _ast.parse(ref)
        fn = next(n for n in tree.body if isinstance(n, _ast.FunctionDef))
        fn_name = fn.name
        arity = len(fn.args.args)
        # 1) ТОЧНЫЙ контрпример из вывода KERN: _arg0 = 61, _arg1 = 60, ...
        vals = re.findall(r"_arg(\d+)\s*=\s*(-?\d+)", cex or "")
        if vals:
            ordered = [v for _, v in sorted(((int(i), v) for i, v in vals))]
            if len(ordered) >= arity:
                args_repr = "(" + ", ".join(ordered[:arity]) + ("," if arity == 1 else "") + ")"
                out = _run(args_repr)
                if "DIFF True" in out:
                    return True, f"CEX{args_repr} | " + " | ".join(out.splitlines()[:2])[:120]
                # #721 (разгадка владельца проекта, Mbpp/79): решение может быть
                # строковым (`s.split(' ')`), а абстракция `len__s` даёт ЧИСЛО.
                # Тогда эталон падает с AttributeError, и находка выглядит
                # «неподтверждённой». Пробуем подставить строку той же длины.
                # #721 (разгадка владельца проекта, Mbpp/79): Z3 печатает НЕ `_arg0`,
                # а СИМВОЛИЧЕСКУЮ ДЛИНУ `len___arg0` (функция строковая: `s.split()`).
                # Подставляем строку нужной длины — тогда `len("a"*11) % 2` даёт реальное
                # расхождение (канон: True, кандидат с порогом <10: False).
                lv = re.findall(r"len___arg(\d+)\s*=\s*(-?\d+)", cex or "")
                if lv:
                    lens = {int(i): int(v) for i, v in lv}
                    args = ", ".join(f"'a' * {max(0, lens[i])}" if i in lens
                                     else str(ordered[i] if i < len(ordered) else 0)
                                     for i in range(arity))
                    args_repr = "(" + args + ("," if arity == 1 else "") + ")"
                    out_l = _run(args_repr)
                    if "DIFF True" in out_l:
                        return True, (f"CEX{args_repr} (по len__) | "
                                      + " | ".join(out_l.splitlines()[:2])[:110])
                if "AttributeError" in out or "TypeError" in out:
                    alt = "(" + ", ".join(
                        f"'a' * {v}" if v > 0 else "''" for v in ordered[:arity]
                    ) + ("," if arity == 1 else "") + ")"
                    out2 = _run(alt)
                    if "DIFF True" in out2:
                        return True, (f"CEX{alt} (строка той же длины) | "
                                      + " | ".join(out2.splitlines()[:2])[:100])
        # 2) ФОЛБЭК: сетка целых (для случаев без разборчивого вектора)
        if arity < 1 or arity > 4:
            return False, "арность вне перебора"
        grid = "".join(f"    for _a{i} in (-2, -1, 0, 1, 2, 3, 5, 10, 180, 60):\n"
                       for i in range(arity))
        body = ("import itertools, sys\nsys.path.insert(0, '.')\n"
                "import ref as R, cand as C\n"
                f"f = {fn_name!r}\na = getattr(R, f); b = getattr(C, f)\n"
                "for args in itertools.product((-2,-1,0,1,2,3,5,10,59,60,61,100,180), repeat="
                f"{arity}):\n"
                "    try: x = a(*args)\n"
                "    except Exception as e: x = 'EXC:' + type(e).__name__\n"
                "    try: y = b(*args)\n"
                "    except Exception as e: y = 'EXC:' + type(e).__name__\n"
                "    if x != y:\n"
                "        print('CEX', args, 'ref=', x, 'cand=', y); sys.exit(0)\n"
                "print('NO_DIFF')\n")
        probe = d / "probe.py"
        probe.write_text(body, encoding="utf-8")
        p = subprocess.run([sys.executable, str(probe)], cwd=str(d), capture_output=True,
                           text=True, timeout=180)
        out = ((p.stdout or "") + (p.stderr or "")).strip()
        if "CEX" in out:
            return True, out.splitlines()[0][:150]
        return False, "физически расхождений не найдено"
    except Exception as e:  # noqa: BLE001
        return False, f"оракул: {type(e).__name__}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl", default="/tmp/hf_gpt4o/MBPP-R.jsonl")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--all", action="store_true", help="весь датасет, без лимита")
    ap.add_argument("--dir", default="", help="каталог с *.jsonl (все 4 корпуса NVIDIA)")
    a = ap.parse_args()
    files = (sorted(Path(a.dir).glob("*.jsonl")) if a.dir else [get_jsonl(Path(a.jsonl))])
    rows = []
    for _f in files:
        for ln in _f.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                _r = json.loads(ln)
                _r["_corpus"] = _f.stem
                rows.append(_r)
    print(f"[i] строк в датасете: {len(rows)}")
    res, seen = [], 0
    for row in rows:
        if not a.all and seen >= a.limit:
            break
        sol = pick_solution(row)
        if not sol:
            continue
        cand = full_code(row.get("prompt") or "", sol["solution"])
        ref = full_code(row.get("prompt") or "", row.get("canonical_solution") or "")
        if not ref.strip():
            continue
        if not (is_scalar(ref) and is_scalar(cand)):
            res.append({"corpus": row.get("_corpus"), "task_id": row.get("task_id"),
                    "score": sol.get("average_test_score"),
                        "status": "OUT_OF_DOMAIN", "detail": "списки/строки/циклы — вне модели KERN",
                        "code": cand[:800]})
            continue
        seen += 1
        st, det = run_diff(ref, cand)
        confirmed, phys = False, ""
        if st == "DIVERGED":
            # КАЖДЫЙ DIVERGED подтверждаем ФИЗИЧЕСКИ: реальный python3, сетка входов,
            # сравнение значений эталона и кандидата. Иначе находка не публикуется.
            confirmed, phys = verify_physically(ref, cand, det)
            if not confirmed:
                st = "DIVERGED_UNCONFIRMED"
        res.append({"corpus": row.get("_corpus"), "task_id": row.get("task_id"),
                    "score": sol.get("average_test_score"),
                    "status": st, "detail": det, "confirmed": confirmed,
                    "physical": phys, "code": cand[:2500]})
        print(f"  {row.get('task_id')}: score={sol.get('average_test_score')} -> {st}", flush=True)
    write_docs(res)
    cnt = {k: sum(1 for r in res if r["status"] == k) for k in
           ("EQUIVALENT", "DIVERGED", "DIVERGED_UNCONFIRMED", "SKIP", "OUT_OF_DOMAIN")}
    EVID.parent.mkdir(parents=True, exist_ok=True)
    EVID.write_text(json.dumps({"source": "nvidia/Scoring-Verifiers (MBPP-R.jsonl)",
                                "candidates": "rank>=2, 0<score<1 (real model generations)",
                                "checked": len(res), "counts": cnt, "rows": res},
                               ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"ИТОГ: проверено {len(res)} | EQUIVALENT {cnt.get('EQUIVALENT', 0)} | "
          f"DIVERGED (физически подтверждено) {cnt['DIVERGED']} | "
          f"неподтверждено {cnt['DIVERGED_UNCONFIRMED']} | SKIP {cnt['SKIP']} | "
          f"вне домена {cnt['OUT_OF_DOMAIN']}")
    return 0



def _detail_en(text: str) -> str:
    """Перевод МАШИННЫХ шаблонов графы «причина» для EN-документа (#753).

    ЗАЧЕМ. `write_docs` писал ОДИН и тот же `detail` в оба документа, поэтому
    `docs/GPT4O_AUDIT.md` был английским всюду, кроме 1515 строк колонки «reason»
    (из них 1403 — одна фраза «списки/строки/циклы — вне модели KERN»). Это не
    «цитата инструмента», а НАШ шаблон, и его место — на языке документа.

    ЧЕГО НЕ ДЕЛАЕМ: `[КОНТРПРИМЕР] …` и `[UNKNOWN] …` — дословный вывод ядра,
    он печатается по-русски и остаётся как есть (перевод цитаты был бы ложью);
    в шапке EN-файла это сказано явно.
    """
    pairs = (
        ("списки/строки/циклы — вне модели KERN",
         "lists/strings/loops — outside the KERN model"),
        ("[!] нет одноимённых функций в подмножестве — сравнивать нечего",
         "[!] no same-named functions in the subset — nothing to compare"),
        ("тело содержит абстракцию (_havoc_k) — расхождение НЕДОКАЗУЕМО в этой модели",
         "the body contains an abstraction (_havoc_k) — the divergence is "
         "UNDECIDABLE in this model"),
        ("бинарный оператор (только + - * / // %)",
         "binary operator (only + - * / // %)"),
        ("истинное деление / (float) вне подмножества",
         "true division / (float) outside the subset"),
        ("степень с нелитеральным/большим показателем",
         "power with a non-literal/large exponent"),
        ("узел Tuple", "Tuple node"),
        ("доказано KERN", "proven by KERN"),
        ("литерал '", "literal '"),
        ("литерал ", "literal "),
    )
    for ru, en in pairs:
        text = text.replace(ru, en)
    # «путь без `return` (стр. 4): функция вернула бы None»
    text = re.sub(r"путь без `return` \(стр\. (\d+)\): функция вернула бы None",
                  r"path without `return` (line \1): the function would return None",
                  text)
    # «[EQUIVALENT] кортеж: все 2 компонент эквивалентны»
    text = re.sub(r"\[EQUIVALENT\] кортеж: все (\d+) компонент эквивалентны",
                  r"[EQUIVALENT] tuple: all \1 components are equivalent", text)
    return text


def write_docs(res):
    import collections
    cnt = {k: sum(1 for r in res if r["status"] == k) for k in
           ("EQUIVALENT", "DIVERGED", "DIVERGED_UNCONFIRMED", "SKIP", "OUT_OF_DOMAIN")}
    by = collections.Counter((r.get("corpus") or "?", r["status"]) for r in res)
    corpora = sorted({r.get("corpus") or "?" for r in res})
    tbl = "\n".join(
        "| `%s` | %d | **%d** | %d | %d |" % (
            c, sum(n for (cc, _ss), n in by.items() if cc == c),
            by[(c, "DIVERGED")], by[(c, "SKIP")], by[(c, "OUT_OF_DOMAIN")])
        for c in corpora)
    head_en = ("# Real frontier-model candidates under the KERN gate (4 NVIDIA corpora)\n\n"
               "> **Quoted kernel output is kept verbatim.** `[КОНТРПРИМЕР] …` and\n"
               "> `[UNKNOWN] …` lines are printed by KERN in Russian and are quoted\n"
               "> as-is; everything this runner writes is translated (#753).\n\n"
               "Source: **`nvidia/Scoring-Verifiers`** on Hugging Face: plain HTTPS GET, no keys,\n"
               "no rate limit. We take the model OWN candidates (rank >= 2 and 0 < score < 1,\n"
               "i.e. those that passed PART of the author tests) and judge them against the\n"
               "reference with `tools/kern_contracts.py --diff-equiv` (alpha-normalisation #715).\n\n"
               "| Corpus | candidates | DIVERGED (physically confirmed) | SKIP | out of domain |\n"
               "|:--|--:|--:|--:|--:|\n" + tbl + "\n\n"
               f"**Total: {cnt['DIVERGED']} hidden bugs proven by a physical call "
               f"(canonical(cex) != candidate(cex)), unconfirmed {cnt['DIVERGED_UNCONFIRMED']}, "
               f"honest skips {cnt['SKIP']}, outside the model {cnt['OUT_OF_DOMAIN']}.**\n\n")
    head_ru = ("# Подлинные кандидаты флагманской модели под судом KERN (4 корпуса NVIDIA)\n\n"
               "Источник: **`nvidia/Scoring-Verifiers`** на Hugging Face: обычный HTTPS GET, без\n"
               "ключей и без 429. Берём СОБСТВЕННЫЕ кандидаты модели (rank >= 2 и 0 < score < 1,\n"
               "то есть прошедшие ЧАСТЬ авторских тестов) и судим их эталоном через\n"
               "`tools/kern_contracts.py --diff-equiv` (альфа-нормализация #715).\n\n"
               "| Корпус | кандидатов | DIVERGED (физически подтверждено) | SKIP | вне домена |\n"
               "|:--|--:|--:|--:|--:|\n" + tbl + "\n\n"
               f"**Итого: {cnt['DIVERGED']} скрытых багов доказаны физическим вызовом "
               f"(canonical(cex) != candidate(cex)), неподтверждённых {cnt['DIVERGED_UNCONFIRMED']}, "
               f"честных SKIP {cnt['SKIP']}, вне модели {cnt['OUT_OF_DOMAIN']}.**\n\n")
    cols_en = ["task_id", "model score", "KERN verdict", "counterexample / reason"]
    cols_ru = ["task_id", "оценка модели", "вердикт KERN", "контрпример / причина"]
    tail_en = ("## Honest limits\n\n"
               "These tasks are list/string heavy, so many pairs land in `SKIP` - KERN does not\n"
               "model arbitrary-length sequences. `EQUIVALENT` here is a *proof*, not a test run.\n")
    tail_ru = ("## Честные границы\n\n"
               "Задачи в основном про списки и строки, поэтому многие пары уходят в `SKIP`.\n"
               "`EQUIVALENT` здесь - **доказательство**, а не прогон тестов.\n")
    for path, head, cols, tail, idx in ((DOC_EN, head_en, cols_en, tail_en, 0),
                                        (DOC_RU, head_ru, cols_ru, tail_ru, 1)):
        lines = [head, "| " + " | ".join(cols) + " |",
                 "|" + "|".join([":--"] * len(cols)) + "|"]
        for r in res:
            detail = r["detail"] or "—"
            if idx == 0:
                detail = _detail_en(detail)
            lines.append("| " + " | ".join([
                f"`{r['task_id']}`", str(r.get("score")), str(r["status"]),
                detail.replace("|", "\\|")[:100]]) + " |")
        s = (f"**Result: {len(res)} pairs, {cnt.get('EQUIVALENT', 0)} proven equivalent, "
             f"{cnt['DIVERGED']} diverged, {cnt['SKIP']} honest skips.**" if idx == 0 else
             f"**Итог: {len(res)} пар, {cnt.get('EQUIVALENT', 0)} доказано эквивалентными, "
             f"{cnt['DIVERGED']} разошлись, {cnt['SKIP']} честных пропусков.**")
        lines += ["", s, "", tail]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
