#!/usr/bin/env python3
"""Распаковать замороженный фикстур доказательства Z3 для замеров dag_check.

ЗАЧЕМ: эталон раньше лежал в /tmp и был СТЁРТ очисткой /tmp (systemd-tmpfiles).
Теперь он в репозитории: tests/fixtures/a8.proof.gz (160 КБ вместо 875 КБ).
Доказательство получено из банка SMT-LIB:

    add_three.8_bit.smt2  (~/.cache/kern/smtlib4/QF_BV/)
    + (set-option :produce-proofs true) + (check-sat) + (get-proof)
    -> z3

ВАЖНО: вывод Z3 НЕ детерминирован между билдами и запусками, поэтому
замороженный файл — единственная честная база для сравнения «до/после».
Контрольная сумма проверяется, чтобы подмена файла не прошла молча.

Использование:
    python3 tools/fixture_unpack.py            # -> ~/.cache/kern/a8.proof
    python3 tools/fixture_unpack.py /path/out  # -> указанный путь
"""
from __future__ import annotations

import gzip
import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GZ = ROOT / "tests" / "fixtures" / "a8.proof.gz"
# sha256 РАСПАКОВАННОГО файла: фиксирует именно то, на чём сняты замеры.
EXPECTED_SHA256 = "650930d33bad636891b1b6d8709239a3f6fe5e5963512bda18ce6f9b8d50d882"
EXPECTED_SIZE = 875681


def main(argv: list[str]) -> int:
    out = pathlib.Path(argv[1]) if len(argv) > 1 else pathlib.Path.home() / ".cache/kern/a8.proof"
    if not GZ.is_file():
        print(f"[FAIL] нет фикстуры: {GZ}", file=sys.stderr)
        return 2
    data = gzip.decompress(GZ.read_bytes())
    if len(data) != EXPECTED_SIZE:
        print(f"[FAIL] размер {len(data)} != {EXPECTED_SIZE}", file=sys.stderr)
        return 1
    digest = hashlib.sha256(data).hexdigest()
    if EXPECTED_SHA256 != "PLACEHOLDER" and digest != EXPECTED_SHA256:
        print(f"[FAIL] sha256 {digest} != {EXPECTED_SHA256}", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    print(f"[OK] {out} ({len(data)} байт, sha256 {digest[:16]}…)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
