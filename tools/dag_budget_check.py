#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""ДЕФЕКТ #345: БЮДЖЕТ ПРОВЕРКИ обязан ОСТАНАВЛИВАТЬ и НАЗЫВАТЬ отказ.

ЗАЧЕМ. `#345` — зависание DAG-движка на тяжёлом выводе (следствие — висящий
MCP-запрос). Лечение: лимит ШАГОВ (`KERN_DAG_MAX_STEPS`, детерминированный:
вердикт не зависит от загрузки машины) + страховка по ВРЕМЕНИ
(`KERN_DAG_MAX_MS`). Лимит, который нечем проверить, живёт «на честном слове»,
поэтому здесь ДВА ИСХОДА, и оба обязательны:

  Т1 (СТОП ровно в лимите): `KERN_DAG_MAX_STEPS=8` на валидной паре ->
     rc != 0, в выводе «бюджет проверки исчерпан (шагов: 8)», и НЕТ
     «[PROOF VERIFIED]». Точное число 8 важно: сравнение `>=` даёт ровно 8,
     а испорченное (кейс canfail `dag-budget` меняет `>=` на `>`) даёт 9 —
     и этот гейт обязан ПОКРАСНЕТЬ.
  Т2 (БЕЗ лимита — доказано): та же пара без переменных окружения ->
     rc == 0 и «[PROOF VERIFIED: dag] trusted 0». Без него лимит мог бы
     «резать нужное» и никто бы не заметил.
  Т3 (СТРАХОВКА по времени жива): `KERN_DAG_MAX_MS=1` -> rc != 0 и
     «бюджет проверки исчерпан (<N> мс, шагов: <K>)». Измерено: на паре
     abs срабатывает стабильно (разбор + проверка ≈ 10 мс при лимите 1 мс).

ЗВУЧНОСТЬ НЕ ЗАТРАГИВАЕТСЯ: гейт только читает вывод бинаря.

Запуск: python3 tools/dag_budget_check.py
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "zig-out" / "bin" / "kernc"
SMT = ROOT / "tests" / "fixtures" / "abs_contract.smt2"
PRF = ROOT / "tests" / "fixtures" / "abs_proof.txt"

STEPS_LIMIT = 8
STOP_STEPS = f"бюджет проверки исчерпан (шагов: {STEPS_LIMIT})"
VERIFIED = "[PROOF VERIFIED"


def run(limit_env: dict[str, str]) -> tuple[int, str]:
    env = dict(os.environ)
    for k in ("KERN_DAG_MAX_STEPS", "KERN_DAG_MAX_MS"):
        env.pop(k, None)
    env.update(limit_env)
    p = subprocess.run([str(BIN), "check-proof", str(SMT), str(PRF)],
                       capture_output=True, text=True, timeout=300, env=env)
    return p.returncode, p.stdout + p.stderr


def main() -> int:
    if not BIN.exists():
        print(f"[FAIL] нет бинаря {BIN} — сначала `zig build`")
        return 2
    if not (SMT.exists() and PRF.exists()):
        print(f"[FAIL] нет фикстуры {SMT} / {PRF}")
        return 2
    bad = 0

    # ---- Т1: СТОП ровно в лимите шагов и НАЗВАННЫЙ отказ -------------------
    rc, out = run({"KERN_DAG_MAX_STEPS": str(STEPS_LIMIT)})
    if rc == 0:
        print(f"[FAIL] Т1: с лимитом {STEPS_LIMIT} шагов rc=0 — лимит не работает")
        bad += 1
    elif STOP_STEPS not in out:
        print(f"[FAIL] Т1: нет строки «{STOP_STEPS}» — лимит остановил не на том шаге")
        bad += 1
    elif VERIFIED in out:
        print("[FAIL] Т1: напечатано «[PROOF VERIFIED]» при исчерпанном бюджете")
        bad += 1
    else:
        print(f"[OK]   Т1: остановка ровно на {STEPS_LIMIT} шагах, отказ назван")

    # ---- Т2: без лимита та же пара ДОКАЗАНА -------------------------------
    rc, out = run({})
    if rc != 0 or "[PROOF VERIFIED: dag] trusted 0" not in out:
        print(f"[FAIL] Т2: без лимита нет «[PROOF VERIFIED: dag] trusted 0» (rc={rc})")
        print("       хвост: " + " | ".join(out.strip().splitlines()[-3:]))
        bad += 1
    else:
        print("[OK]   Т2: без лимита вывод доказан (лимит не режет нужное)")

    # ---- Т3: страховка по ВРЕМЕНИ жива и называет себя ---------------------
    rc, out = run({"KERN_DAG_MAX_MS": "1"})
    if rc == 0:
        print("[FAIL] Т3: с лимитом 1 мс rc=0 — страховка по времени декоративна")
        bad += 1
    elif "бюджет проверки исчерпан (" not in out or " мс, шагов: " not in out:
        print("[FAIL] Т3: отказ по времени не назван в форме «(N мс, шагов: K)»")
        bad += 1
    elif VERIFIED in out:
        print("[FAIL] Т3: напечатано «[PROOF VERIFIED]» при отказе по времени")
        bad += 1
    else:
        print("[OK]   Т3: страховка по времени останавливает и называет отказ")

    print(f"[{'OK' if bad == 0 else 'FAIL'}] DAG-бюджет (#345): проверок {3 - bad}/3")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
