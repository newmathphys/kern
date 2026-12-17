#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license
"""ФОРМА КОНТРАКТА: КОНЪЮНКЦИЯ АННОТАЦИЙ И FAIL-CLOSED НА ОШИБКАХ (#B1/#B2/#B3).

ЗАЧЕМ. Полевой прогон на реальном проекте (RII VPN) нашёл ТРИ дефекта входа:

  #B1 (P0, звучность): `tools/kern_contracts.py` собирал контракт так, что
      каждая следующая строка `# @kern:ensures …` ПЕРЕЗАПИСЫВАЛА предыдущую.
      Два постусловия (ложное первым, истинное вторым) давали ЗЕЛЁНОЕ `proven`:
      первое молча выкидывалось.
  #B2 (P0, fail-closed): `->` в постусловии ронял инструмент СЫРЫМ трейсбеком
      `SyntaxError` (через MCP выглядит как падение).
  #B3 (P0, fail-closed): опечатка в имени (`ensures result >= y`) объявлялась
      «неизвестным значением»; kernc отвечал N, и пользователь видел
      «НЕ РЕШЕНО» без указания, что дело в КОНТРАКТЕ.

ЧТО ПРОВЕРЯЕТСЯ (ДВУСТОРОННЕ — иначе проверка вакуумна):
  1. ложное 1-е + истинное 2-е `ensures`  -> НАРУШЕНИЕ (не PASS);
  2. несовместные `requires`              -> VACUOUS (N), НЕ ложное `proven`;
  3. два ИСТИННЫХ постусловия             -> ДОКАЗАНО (конъюнкция не ломает);
  4. одна истинная аннотация (КОНТРОЛЬ)   -> ДОКАЗАНО;
  5. `->` в ensures                       -> rc=2 + причина, БЕЗ трейсбека;
  6. неизвестное имя в ensures            -> rc=2 + имя, БЕЗ трейсбека.

Запуск: python3 tools/contracts_multi_ensures_check.py   (`make multi-ensures-check`)
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "kern_contracts.py"

PASS_RE = re.compile(r"\[PASS\]\s+(\w+)\s*:")
FAIL_RE = re.compile(r"\[FAIL\]\s+(\w+)\s*:")
# Несовместные посылки: ядро честно отвечает `[VACUOUS] … N` (пустой домен,
# Белнап N). Это НЕ `proven`: доказательство при пустых посылках ничего не
# говорит о коде (дефект #207 / политика вакуумной истины).
VACUOUS_RE = re.compile(r"\[VACUOUS\]\s+(\w+)\s*:")


def run_contract(src: str) -> tuple[int, str]:
    """Прогнать экстрактор на тексте кандидата. Возвращает (rc, вывод)."""
    with tempfile.TemporaryDirectory(prefix="kern-multiens-") as d:
        f = Path(d) / "cand.py"
        f.write_text(src, encoding="utf-8")
        r = subprocess.run([sys.executable, str(TOOL), str(f)],
                           cwd=str(ROOT), capture_output=True, text=True, timeout=300)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


SEMANTIC_CASES = [
    (
        "ens_ложное_первое",
        "# @kern:requires x >= 0\n"
        "# @kern:ensures result <= -1\n"
        "# @kern:ensures result >= 0\n"
        "def bad2(x):\n    return x + 1\n",
        "fail",
        "#B1: первое постусловие ЛОЖНО — обязано давать нарушение",
    ),
    (
        "req_несовместные",
        "# @kern:requires x <= -1\n"
        "# @kern:requires x >= 0\n"
        "# @kern:ensures result == x + 1\n"
        "def bad3(x):\n    return x + 1\n",
        "vacuous",
        "#B1: требования несовместны -> пустой домен -> VACUOUS (N), не proven",
    ),
    (
        "ens_контроль_одно",
        "# @kern:requires x >= 0\n"
        "# @kern:ensures result == x + 1\n"
        "def good(x):\n    return x + 1\n",
        "pass",
        "КОНТРОЛЬ: одна истинная аннотация обязана доказываться",
    ),
    (
        "ens_два_истинных",
        "# @kern:requires x >= 0\n"
        "# @kern:ensures result >= 0\n"
        "# @kern:ensures result == x + 1\n"
        "def good2(x):\n    return x + 1\n",
        "pass",
        "ДВА истинных постусловия обязаны доказываться (конъюнкция не ломает)",
    ),
]

SHAPE_CASES = [
    (
        "стрелка_в_ensures",
        "# @kern:requires x >= 0\n"
        "# @kern:ensures (x > 0) -> (result > 0)\n"
        "def f(x):\n    return x\n",
        "->",
        "#B2: `->` — названный отказ rc=2, а не сырой SyntaxError",
    ),
    (
        "неизвестное_имя",
        "# @kern:requires x >= 0\n"
        "# @kern:ensures result >= y\n"
        "def g(x):\n    return x\n",
        "'y'",
        "#B3: опечатка в имени — названный отказ rc=2 с именем переменной",
    ),
]


def main() -> int:
    bad = 0
    print("СЕМАНТИКА: несколько аннотаций = КОНЪЮНКЦИЯ (#B1)")
    for name, src, want, why in SEMANTIC_CASES:
        rc, out = run_contract(src)
        fn = re.search(r"def (\w+)\(", src)
        if VACUOUS_RE.search(out):
            got = "vacuous"
        elif fn and PASS_RE.search(out):
            got = "pass"
        elif FAIL_RE.search(out):
            got = "fail"
        else:
            got = "other"
        ok = got == want
        print(f"  {'[OK]  ' if ok else '[FAIL]'} {name}: ожидали {want:7s}, "
              f"получили {got:7s} — {why}")
        if not ok:
            bad += 1
            for line in out.splitlines():
                if any(t in line for t in ("PASS", "FAIL", "[N]", "VACUOUS")):
                    print("        ", line.strip()[:120])

    print("\nFAIL-CLOSED: ошибка контракта = rc=2 с причиной (#B2/#B3)")
    for name, src, marker, why in SHAPE_CASES:
        rc, out = run_contract(src)
        ok = rc == 2 and marker in out and "Traceback" not in out
        print(f"  {'[OK]  ' if ok else '[FAIL]'} {name}: rc={rc} (ожидали 2), "
              f"маркер {marker!r}: {marker in out}, без трейсбека: "
              f"{'Traceback' not in out} — {why}")
        if not ok:
            bad += 1
            for line in out.splitlines()[:6]:
                print("        ", line.strip()[:120])

    if bad:
        print(f"\n[FAIL] #B1/#B2/#B3: расхождений {bad} — контракт склеивается "
              f"НЕ конъюнкцией ИЛИ ошибка контракта не даёт rc=2")
        return 1
    print("\n[OK] #B1/#B2/#B3: аннотации — конъюнкция; ошибка контракта — "
          "названный отказ rc=2 (без трейсбеков)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
