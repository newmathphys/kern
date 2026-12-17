#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license
"""ПАРИТЕТ ДВИЖКОВ (KERN v2.10, шаг 1b): старый пруф-чекер vs DAG-движок.

ЗАЧЕМ. Фаза 1 переводит `kernc prove` (и горловину `verifyProofKindInner`) на
DAG-движок. Опасность ИЗМЕРЕНА до правок: на `audits/cmark/offbyone_guard`
старый путь печатал `[PROOF VERIFIED] trusted: 0`, а DAG отвечал rc=1 при ОДНОМ
непроверенном шаге — пересадка «как есть» покраснила бы контур. Шаг 1a закрыл
класс `th-lemma/or_`; этот харнесс показывает, ЧТО ОСТАЛОСЬ.

КАК СРАВНИВАЮТСЯ ДВИЖКИ. Не на синтетике: `kernc prove <file.smt2>` с
`KERN_SAVE_PROOF=<dir>` пишет РОВНО ту пару `(smt_eff, proof)`, которую увидел
чекер, и дальше ОДНА И ТА ЖЕ пара прогоняется двумя движками:
    `kernc check-proof <smt> <proof>`                      -> DAG (по умолчанию)
    `KERN_OLD_ENGINE=1 kernc check-proof <smt> <proof>`    -> старый путь
Это единственный способ отличить «движки расходятся» от «входы разные».

ВЫХОД: markdown-таблица + tally непроверенных правил (обе стороны).
Код возврата: 0 — отчёт напечатан; `--strict` -> 1, если есть БЛОКЕР
(старый доказал, а DAG отказал): такие строки нельзя пересаживать в 1c.

Запуск:
    python3 tools/proof_parity.py                       # все audits/**/*.smt2
    python3 tools/proof_parity.py --only cmark          # подмножество
    python3 tools/proof_parity.py --emit-md /tmp/parity.md --strict
"""
from __future__ import annotations

import argparse
import atexit
import glob
import os
import shutil
import tempfile
import re
import signal
import subprocess
import sys
from pathlib import Path

try:  # RLIMIT_AS доступен только на POSIX — на прочих платформах потолок не ставим
    import resource
except ImportError:  # pragma: no cover
    resource = None

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from audits_run import KERNC  # noqa: E402  (единый путь к бинарю)

MEM_MB = int(os.environ.get("KERN_AUDIT_MEM_MB", "2048"))


def _limiter():
    """`preexec_fn`: RLIMIT_AS в дочернем процессе (наследуется внуками, z3 в т.ч.)."""
    if resource is None:
        return None
    cap = MEM_MB * 1024 * 1024

    def _set() -> None:  # pragma: no cover - выполняется в дочернем процессе
        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))

    return _set


def run_sh(cmd: list[str], timeout: int, env: dict | None = None) -> tuple[int, str]:
    """Запуск с ГАРАНТИРОВАННЫМ снятием всего дерева процессов по таймауту.

    ИЗМЕРЕНО (шаг 1b): `subprocess.run(timeout=...)` убивает ТОЛЬКО `kernc`, а
    его дочерний `z3` остаётся жив и держит трубу — чтение висит ДО КОНЦА работы
    внука. На `audits/cwe_twins/cwe22_bad.smt2` это давало зависание прогона
    вместо честного rc=124 (и оставляло зомби-z3, съедавших CPU). Поэтому:
    своя сессия (`start_new_session`) + `killpg(SIGKILL)` по таймауту.
    """
    p = subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, env=env,
                         start_new_session=True, preexec_fn=_limiter())
    try:
        out, _ = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.kill()
        out, _ = p.communicate()
        return 124, (out or "") + f"\n[!] ТАЙМАУТ {timeout} с — снята ВСЯ группа процессов"
    rc = p.returncode
    text = out or ""
    if rc != 0:
        low = text.lower()
        if any(s in low for s in ("out of memory", "outofmemory", "memoryerror",
                                  "cannot allocate memory")):
            return 125, text + f"\n[!] ЛИМИТ ПАМЯТИ {MEM_MB} МБ исчерпан — исход НЕ вердикт"
        if rc < 0:
            return 125, text + f"\n[!] ПАДЕНИЕ ПО СИГНАЛУ ({rc}) при потолке {MEM_MB} МБ"
    return rc, text


RE_DAG = re.compile(r"шагов (\d+) .*?ДОКАЗАНО (\d+) \| не проверено (\d+)")
RE_OLD = re.compile(r"шагов (\d+) .*?ДОВЕРЕННЫХ (\d+) \| прочих (\d+) \| дыр (\d+)")
RE_OLD_FIRST = re.compile(r"первое непроверенное правило: (.+?) \(\d+ шт\.\)")
RE_EXPLAIN = re.compile(r"шаг \d+ · правило (\S+) · заключение (\S+)")


def env_with(**kw: str) -> dict:
    """Окружение процесса: базовое + добавки (PATH не теряется!)."""
    e = dict(os.environ)
    e.update(kw)
    return e


def prove_dump(fixture: Path, outdir: Path, timeout: int) -> tuple[str, str]:
    """Прогнать `kernc prove` с дампом пары. Вернуть (метка, вывод)."""
    rc, out = run_sh([str(KERNC), "prove", str(fixture)], timeout=timeout,
                  env=env_with(KERN_SAVE_PROOF=str(outdir), KERN_PROOF_BIG="1"))
    if rc == 124:
        return "TIMEOUT", out
    if rc == 125:
        return "MEMCAP", out
    if "[PROOF VERIFIED]" in out:
        return "PV", out
    if "[PROOF PARTIAL]" in out:
        return "PP", out
    if "ПРУФ-ЧЕКЕР ОТВЕРГ" in out:
        return "REJ", out
    if "НЕ ПРИМЕНЁН" in out:
        return "NOPROOF", out
    if "ДОКАЗАНО" in out:
        return "UNCHECKED", out
    if "ОПРОВЕРГНУТО" in out:
        return "REFUTED", out
    return "OTHER", out


def check_one(smt: Path, proof: Path, old: bool, timeout: int) -> dict:
    """Один прогон `check-proof`. `old=True` -> старый движок.

    `timeout` — бюджет НА ВЫЗОВ. ИЗМЕРЕНО: `check-proof` не зовёт Z3, но на
    больших выводах старый движок считает секундами-минутами, поэтому бюджет
    отдельный от `prove` (`--check-timeout`): иначе один файл съедает
    prove+2×check+explain и прогон по корпусу немыслимо удлиняется.
    """
    env = env_with(KERN_OLD_ENGINE="1") if old else None
    rc, out = run_sh([str(KERNC), "check-proof", str(smt), str(proof)], timeout=timeout,
                  env=env)
    d: dict = {"rc": rc, "raw": out}
    if rc == 124:
        return {"rc": 124, "steps": None, "label": "TIMEOUT", "trusted": None, "unver": None}
    if old:
        m = RE_OLD.search(out)
        d["steps"] = int(m.group(1)) if m else None
        d["trusted"] = int(m.group(2)) if m else None
        d["label"] = ("PV" if "[PROOF VERIFIED]" in out
                      else "PP" if "[PROOF PARTIAL]" in out else "REJ")
        fm = RE_OLD_FIRST.search(out)
        d["first_rule"] = fm.group(1).strip() if fm else None
    else:
        m = RE_DAG.search(out)
        d["steps"] = int(m.group(1)) if m else None
        d["unver"] = int(m.group(3)) if m else None
        d["label"] = "OK" if (rc == 0 and d["unver"] == 0) else "REJ"
        # Tally правил — только для отказов: причина обязана быть НАЗВАНА.
        if d["label"] != "OK":
            _rc2, out2 = run_sh([str(KERNC), "check-proof", str(smt), str(proof), "--explain"],
                             timeout=timeout)
            d["rules"] = sorted({f"{r}/{c}" for r, c in RE_EXPLAIN.findall(out2)})
    return d



def main() -> int:
    ap = argparse.ArgumentParser(description="Паритет движков пруф-чекера (шаг 1b)")
    ap.add_argument("--glob", default="audits/**/*.smt2")
    ap.add_argument("--only", default=None, help="подстрока пути (фильтр)")
    ap.add_argument("--timeout", type=int, default=180, help="таймаут `prove` на файл, с")
    ap.add_argument("--check-timeout", type=int, default=90, help="таймаут `check-proof` на вызов, с")
    ap.add_argument("--keep", default=None, help="каталог дампов (по умолчанию /tmp)")
    ap.add_argument("--emit-md", default=None)
    ap.add_argument("--strict", action="store_true", help="rc=1 при БЛОКЕРЕ")
    a = ap.parse_args()

    files = sorted(Path(p) for p in glob.glob(str(ROOT / a.glob), recursive=True))
    if a.only:
        files = [f for f in files if a.only in str(f)]
    if not files:
        print("[!] не найдено ни одного файла по", a.glob)
        return 2
    # ИЗОЛЯЦИЯ (гейт `temp-isolation-check`): у КАЖДОГО прогона свой каталог.
    # Общий `/tmp/kern_proof_parity` был справедливо признан дефектом — два
    # параллельных прогона перетирали дампы друг друга.
    if a.keep:
        outdir = Path(a.keep)
        outdir.mkdir(parents=True, exist_ok=True)
    else:
        outdir = Path(tempfile.mkdtemp(prefix="kern-parity-"))
        atexit.register(shutil.rmtree, outdir, True)   # уборка на ЛЮБОМ выходе

    rows, tally_dag, tally_old, blockers = [], {}, {}, []
    for f in files:
        # ОДИН КАТАЛОГ на файл: ИЗМЕРЕНО — `cwe191_good_sub_good.smt2` лежит и в
        # `audits/pcc/`, и в `audits/smt2/`, файлы РАЗЛИЧАЮТСЯ, и общий stem
        # заставлял их делить один дамп (сравнивалась бы ЧУЖАЯ пара). Имя файла
        # внутри каталога задаёт сам `kernc` (basename источника), поэтому
        # уникальность обеспечивает КАТАЛОГ, а не переименование.
        fdir = outdir / f"{f.parent.name}__{f.stem}"
        fdir.mkdir(parents=True, exist_ok=True)
        stem = f"{f.parent.name}__{f.stem}"          # ЯРЛЫК строки (уникален)
        smt, proof = fdir / f"{f.stem}.smt2", fdir / f"{f.stem}.proof"
        for p in (smt, proof):  # не сравнивать с прошлым прогоном
            if p.exists():
                p.unlink()
        plabel, _pout = prove_dump(f, fdir, a.timeout)
        if not (proof.exists() and proof.stat().st_size > 0):
            rows.append((stem, plabel, "—", "—", "нет пары", ""))
            print(f"{stem:32s} prove={plabel:9s} пара НЕ получена", flush=True)
            continue
        old = check_one(smt, proof, True, a.check_timeout)
        dag = check_one(smt, proof, False, a.check_timeout)
        ol = f"{old['label']}({old['steps']}/{old['trusted']})"
        dl = f"{dag['label']}({dag['steps']}/{dag['unver']})"
        if old["label"] in ("PV", "PP") and dag["label"] != "OK":
            verdict = "▼ БЛОКЕР"
            blockers.append((stem, old, dag))
        elif dag["label"] == "OK" and old["label"] != "PV":
            verdict = "▲ DAG сильнее"
        elif dag["label"] == "OK" and old["label"] == "PV":
            verdict = "= совпало"
        else:
            verdict = "— оба отказали"
        for r in dag.get("rules", []):
            tally_dag[r] = tally_dag.get(r, 0) + 1
        if old.get("first_rule"):
            k = old["first_rule"]
            tally_old[k] = tally_old.get(k, 0) + 1
        rows.append((stem, plabel, ol, dl, verdict, ", ".join(dag.get("rules", []))))
        print(f"{stem:32s} prove={plabel:9s} old={ol:12s} dag={dl:12s} {verdict}", flush=True)

    def fmt(m: dict) -> str:
        if not m:
            return "—"
        return ", ".join(f"`{k}`×{v}" for k, v in sorted(m.items(), key=lambda kv: -kv[1]))

    def cnt(tag: str) -> int:
        return sum(1 for r in rows if r[4] == tag)

    md = [f"## Паритет движков: {len(rows)} файлов (таймаут {a.timeout} с на вызов)", "",
          f"* совпало (оба `trusted 0`): **{cnt('= совпало')}**",
          f"* DAG сильнее старого: **{cnt('▲ DAG сильнее')}**",
          f"* **БЛОКЕРОВ (старый доказал, DAG отказал): {len(blockers)}**",
          f"* оба отказали: **{cnt('— оба отказали')}**",
          f"* пара не получена (не доказано / нет вывода): **{cnt('нет пары')}**", "",
          "| файл | в `prove` | старый (`steps/trusted`) | DAG (`steps/не проверено`) | итог | правила DAG |",
          "|:--|:--|:--|:--|:--|:--|"]
    md += [f"| `{r[0]}` | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]} |" for r in rows]
    md += ["", f"**Непроверенные правила (DAG):** {fmt(tally_dag)}",
           f"**Первое непроверенное правило (старый):** {fmt(tally_old)}"]
    print("\n" + "\n".join(md))
    if a.emit_md:
        Path(a.emit_md).write_text("\n".join(md) + "\n")
        print(f"\n[OK] таблица записана: {a.emit_md}")
    if blockers:
        print(f"\n[!] БЛОКЕРЫ ({len(blockers)}): пересадка 1c без правки DAG покраснит контур:")
        for stem, old, dag in blockers:
            print(f"    {stem}: старый trusted {old['trusted']}, DAG не проверено {dag['unver']}"
                  f" ({', '.join(dag.get('rules', [])) or '?'})")
        if a.strict:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
