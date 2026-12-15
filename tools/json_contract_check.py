#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a license.
"""КОНТРАКТ `--json` ДЛЯ `kernc check-proof`: ДВА БИНАРНЫХ ТЕСТА.

ЗАЧЕМ. `--json` — точка интеграции для CI, скриптов и MCP-агентов. Если она
сломается молча (лишний баннер в stdout, пропавшее поле, неверный rc), внешние
парсеры упадут ПОСЛЕ релиза. Поэтому контракт проверяется на СОБРАННОМ БИНАРЕ,
а не моками.

ТЕСТ 1 (зелёный путь): abs-фикстура -> rc=0, валидный JSON, schema_version=1,
verdict="verified", unproven=[].
ТЕСТ 2 (подделка): та же фикстура с точечным искажением -> rc!=0, валидный JSON,
verdict="unverified", unproven НЕПУСТОЙ и в каждом элементе есть sid/rule/why.

ЗВУЧНОСТЬ НЕ ЗАТРАГИВАЕТСЯ: тест только читает вывод бинаря.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = ROOT / "zig-out" / "bin" / "kernc"
SMT = ROOT / "tests" / "fixtures" / "abs_contract.smt2"
PRF = ROOT / "tests" / "fixtures" / "abs_proof.txt"
KEYS = ("schema_version", "verdict", "steps", "proven", "unverified",
        "open_hyps", "trusted", "holes", "time_ms", "unproven")
# Точечные искажения: берём ПЕРВОЕ, которое реально меняет текст.
MUTATIONS = (("(quote ", "(quote  "), ("(or ", "(and "), ("(<= ", "(< "),
             ("(+ ", "(- "), ("@", "@x"))


def run_json(proof: pathlib.Path) -> tuple[int, str]:
    p = subprocess.run([str(BIN), "check-proof", str(SMT), str(proof), "--json"],
                       capture_output=True, text=True)
    return p.returncode, p.stdout


def main() -> int:
    if not BIN.exists():
        print(f"[FAIL] нет бинаря {BIN} — сначала `zig build`")
        return 2
    bad = 0

    # ---------------- ТЕСТ 1: зелёный путь ----------------
    rc, out = run_json(PRF)
    try:
        d = json.loads(out)
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] Т1: stdout не валидный JSON: {exc}; хвост: {out[:160]!r}")
        return 1
    miss = [k for k in KEYS if k not in d]
    if miss:
        print(f"[FAIL] Т1: нет полей {miss}")
        bad = 1
    if d.get("schema_version") != 1:
        print(f"[FAIL] Т1: schema_version={d.get('schema_version')!r}, ждали 1")
        bad = 1
    if d.get("verdict") != "verified" or d.get("unproven") != [] or rc != 0:
        print(f"[FAIL] Т1: rc={rc}, verdict={d.get('verdict')!r}, unproven={d.get('unproven')!r}")
        bad = 1
    if not bad:
        print(f"[OK] Т1 abs: JSON валиден, schema_version=1, verdict=verified, "
              f"unproven=[], steps={d['steps']}, rc=0")

    # ---------------- ТЕСТ 2: подделка ----------------
    src = PRF.read_text(encoding="utf-8")
    tampered, label = None, None
    for pat, rep in MUTATIONS:
        if pat in src:
            tampered, label = src.replace(pat, rep, 1), f"{pat!r} -> {rep!r}"
            break
    if tampered is None:
        print("[FAIL] Т2: ни одна мутация не применилась — тест стал вакуумным")
        return 1
    with tempfile.TemporaryDirectory() as td:
        tp = pathlib.Path(td) / "tampered.txt"
        tp.write_text(tampered, encoding="utf-8")
        rc2, out2 = run_json(tp)
    try:
        d2 = json.loads(out2)
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] Т2: stdout не валидный JSON: {exc}; хвост: {out2[:160]!r}")
        return 1
    up = d2.get("unproven") or []
    if rc2 == 0:
        print(f"[FAIL] Т2: подделка ({label}) ПРОШЛА (rc=0) — чекер не звучим")
        bad = 1
    if d2.get("verdict") != "unverified":
        print(f"[FAIL] Т2: verdict={d2.get('verdict')!r}, ждали unverified")
        bad = 1
    if not up:
        print("[FAIL] Т2: unproven пуст — отказ без причины")
        bad = 1
    else:
        for item in up:
            if not all(k in item for k in ("sid", "rule", "why")):
                print(f"[FAIL] Т2: в unproven нет sid/rule/why: {item!r}")
                bad = 1
                break
    if not bad:
        print(f"[OK] Т2 подделка ({label}): JSON валиден, verdict=unverified, "
              f"unproven={len(up)} шт. с sid/rule/why, rc={rc2}")
    print("[OK] контракт --json соблюдён" if not bad else "[FAIL] контракт --json нарушен")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
