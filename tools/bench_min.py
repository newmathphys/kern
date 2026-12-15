#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Минимальный стенд для can-fail: ОДИН файл официального банка в свой каталог.

ЗАЧЕМ. Ворота `smtlib-proof-check` обходят ВЕСЬ каталог теории в кэше
(`~/.cache/kern/smtlib4/<теория>`). Для `QF_BV` это два файла, и
`add_three.4_bit.smt2` на текущем чекере уходит в OOM: ИЗМЕРЕНО ядром
`Out of memory: Killed process (kernc) total-vm:32605740kB, anon-rss:10667920kB`
(дефект #752). Прогон ворот ради ОДНОГО класса поломки не должен стоить 180 с и
10 ГБ, поэтому кейс собирает каталог из нужных файлов и передаёт его через уже
поддерживаемый флаг `--dir`.

ЧЕГО ЗДЕСЬ НЕТ (названо явно): выдуманных задач. Файл берётся из КЭША
официального банка (`ensure_sample`), то есть побеждает ровно тот вход, который
видели ворота. Если кэша нет и скачать не удалось — выход 2 и причина, а не
пустой каталог, который прошёл бы «зелёным».

Использование:
    python3 tools/bench_min.py QF_BV add_three.8_bit.smt2 -o /tmp/minbench
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import smtlib_proof_check as gate                      # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Стенд из одного файла банка (can-fail)")
    ap.add_argument("theory", help="например QF_BV")
    ap.add_argument("names", nargs="+", help="имена файлов внутри теории")
    ap.add_argument("-o", "--out", type=Path, required=True,
                    help="каталог стенда; внутри будет <теория>/<файл>")
    ap.add_argument("--symlink", action="store_true",
                    help="символической ссылкой (НЕ по умолчанию: kernc smtlib её не видит)")
    a = ap.parse_args(sys.argv[1:] if argv is None else list(argv))

    bank, why = gate.ensure_sample()
    if bank is None:
        print(f"[SKIP] банк недоступен: {why}", file=sys.stderr)
        return 2
    src_dir = bank / a.theory
    if not src_dir.is_dir():
        print(f"[FAIL] нет теории {a.theory} в кэше {bank}", file=sys.stderr)
        return 1
    dst_dir = a.out / a.theory
    dst_dir.mkdir(parents=True, exist_ok=True)
    made = []
    for name in a.names:
        src = src_dir / name
        if not src.exists():
            # Имя названо, а файла нет: молчать нельзя — стенд был бы неполным.
            print(f"[FAIL] нет файла {src}", file=sys.stderr)
            return 1
        dst = dst_dir / name
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        if a.symlink:
            # ИЗМЕРЕНО: `kernc smtlib` на символической ссылке даёт
            # `файлов всего: 0` — задача не видна. Копия по умолчанию именно
            # поэтому: иначе банковская половина ворот молча смотрит в пустоту,
            # а учёт (`файлов всего` == проверено) при этом СХОДИТСЯ.
            dst.symlink_to(src)
        else:
            shutil.copyfile(src, dst)
        made.append(dst)
    for d in made:
        print(d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
