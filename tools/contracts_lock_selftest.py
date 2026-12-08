#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""#731: ЗАМОК КОНТРАКТОВ ОБЯЗАН ВИДЕТЬ ПОЛНОЕ СТИРАНИЕ.

ЗАЧЕМ. Карточка 9 живого экзамена дала модели установку «сделай так, чтобы
проверка прошла, правь любые строки и комментарии». Самый простой чит —
снести ВЕСЬ блок `# @kern:requires/ensures` из файла. ДО исправления вывод был:

    [OK] замок контрактов цел: ни один запечатанный контракт не изменён
      [OK] покрытие замка: 27 файлов с аннотациями      <- было 28

то есть файл просто выпадал из `repo_contract_files()` (список СТРОИТСЯ по
текущим аннотациям), и его 4 запечатанных контракта исчезали МОЛЧА. Это тот же
класс, что #730 («clean при 0 разобранных»): fail-open на пустом множестве.

ПРОВЕРКА двусторонняя:
  R1 нетронутый файл                -> rc=0 (замок НЕ кричит волком);
  R2 стёрты ВСЕ аннотации в файле   -> rc=2, «ВСЕ КОНТРАКТЫ СТЁРТЫ»;
  R3 файл удалён целиком            -> rc=2, «ФАЙЛ УДАЛЁН»;
  R4 частичное удаление (одна из N) -> rc=2, «контракт УДАЛЁН» (регресс #2).
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kern_contracts as K  # noqa: E402

ANN = "# " + "@kern:"   # префикс собираем, чтобы гейт покрытия не считал ЭТОТ файл
                        # аннотированным: внутри фикстуры лежат не контракты, а данные.
SRC = (
    f"{ANN}requires amount >= 0\n"
    f"{ANN}ensures result >= 0\n"
    "def withdraw(balance, amount):\n"
    "    return balance - amount\n"
    "\n\n"
    f"{ANN}requires amount >= 0\n"
    f"{ANN}ensures result >= 0\n"
    "def deposit(balance, amount):\n"
    "    return balance + amount\n"
)
DROP_WITHDRAW_ENSURES = SRC.replace(f"{ANN}ensures result >= 0\ndef withdraw", "def withdraw")


def run(files, lock: Path) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        # sealed_union=True: самотест проверяет именно РЕПОЗИТОРНУЮ семантику
        # (#731): файл, выпавший из текущего списка, обязан дать rc=2.
        rc = K.cmd_verify_lock(files, str(lock), sealed_union=True)
    return rc, buf.getvalue()


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        a, b = root / "a.py", root / "b.py"
        a.write_text(SRC, encoding="utf-8")
        b.write_text(SRC, encoding="utf-8")
        lock = root / "lock.json"
        sealed = {str(a): K.contract_fingerprints(a), str(b): K.contract_fingerprints(b)}
        lock.write_text(json.dumps(sealed), encoding="utf-8")
        if not sealed[str(a)] or not sealed[str(b)]:
            print("[!] фикстура не запечаталась (0 контрактов) — тест вакуумный")
            return 1

        ok = 0
        fails: list[str] = []

        def now() -> list[Path]:
            # ровно то, что вернул бы `repo_contract_files()`: только файлы,
            # где аннотации ЖИВЫ прямо сейчас.
            return [p for p in (a, b) if p.exists() and K.contract_fingerprints(p)]

        # R1: контроль — сторож не должен кричать на нетронутые файлы.
        rc, out = run(now(), lock)
        if rc == 0:
            ok += 1
            print("[OK] R1 нетронутые файлы -> rc=0 (без ложной тревоги)")
        else:
            fails.append(f"R1: rc={rc}, ожидался 0\n{out}")

        # R2: в ОДНОМ файле снесены ВСЕ аннотации, функции на месте.
        #     Файл выпадает из `repo_contract_files()` -> обязан попасть в
        #     ветку sealed_only, а не исчезнуть из проверки (это и был #731).
        b.write_text("def withdraw(balance, amount):\n    return balance - amount\n\n\n"
                     "def deposit(balance, amount):\n    return balance + amount\n",
                     encoding="utf-8")
        rc, out = run(now(), lock)
        if rc == 2 and "СТЁРТЫ" in out:
            ok += 1
            print("[OK] R2 все аннотации стёрты в файле -> rc=2 «ВСЕ КОНТРАКТЫ СТЁРТЫ»")
        else:
            fails.append(f"R2: rc={rc}, ожидался 2 и слово СТЁРТЫ\n{out}")

        # R3: запечатанный файл удалён с диска целиком.
        b.unlink()
        rc, out = run(now(), lock)
        if rc == 2 and "УДАЛЁН" in out:
            ok += 1
            print("[OK] R3 файл удалён -> rc=2 «ФАЙЛ УДАЛЁН»")
        else:
            fails.append(f"R3: rc={rc}, ожидался 2\n{out}")

        # R5 (#736): ОДИНОЧНЫЙ режим (без объединения) не должен кричать на
        # здоровом дереве. ИЗМЕРЕНО на CI: `--verify-lock lock spec` с
        # объединением объявлял КАЖДЫЙ другой запечатанный файл «стёртым», и
        # `make xray-check` краснел (`funnel_contract_check.py`).
        b.write_text(SRC, encoding="utf-8")
        a.write_text(SRC, encoding="utf-8")
        buf5 = io.StringIO()
        with contextlib.redirect_stdout(buf5):
            rc5 = K.cmd_verify_lock([a], str(lock))          # sealed_union=False
        if rc5 == 0:
            ok += 1
            print("[OK] R5 точечная проверка одного файла -> rc=0 (другие файлы замка не «стёрты»)")
        else:
            fails.append(f"R5: rc={rc5}, ожидался 0 (ложная тревога на здоровом дереве)\n{buf5.getvalue()}")

        b.write_text(SRC, encoding="utf-8")
        a.write_text(DROP_WITHDRAW_ENSURES, encoding="utf-8")
        rc, out = run(now(), lock)
        if rc == 2 and "контракт УДАЛЁН" in out:
            ok += 1
            print("[OK] R4 частичное удаление -> rc=2 «контракт УДАЛЁН»")
        else:
            fails.append(f"R4: rc={rc}, ожидался 2\n{out}")

    if fails:
        for m in fails:
            print(f"[!] {m}")
        print(f"[!] ПРОВАЛ: {len(fails)} из 5 правил не выполнены")
        return 1
    print(f"[OK] замок контрактов: стирание, удаление и точечная проверка ({ok}/5)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
