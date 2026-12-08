#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Пик RSS подпроцесса + потолок памяти с НАЗВАННЫМ исходом (#752).

ЗАЧЕМ. `kernc prove` на `QF_BV/add_three.4_bit.smt2` съел 10.6 ГБ RSS и был убит
OOM-киллером ядра (`Out of memory: Killed process (kernc)
total-vm:32605740kB, anon-rss:10667920kB`). Диагностики при этом НЕ осталось:
ядро убивает молча, а `/usr/bin/time -v` в этой системе ОТСУТСТВУЕТ (проверено:
`command -v /usr/bin/time` → нет). Поэтому пик снимается через
`resource.getrusage(RUSAGE_CHILDREN).ru_maxrss` — это и есть «Maximum resident
set size» ядра, без внешних пакетов.

Потолок ставится ТЕМ ЖЕ способом, что #470 (`tools/audits_run.py`):
`RLIMIT_AS` в `preexec_fn`, исход НАЗВАН (`rc=125` + причина), а не сырое `-9`.

ЧЕГО ЗДЕСЬ НЕТ И ПОЧЕМУ ЭТО ВАЖНО:
* `RLIMIT_AS` ограничивает АДРЕСНОЕ ПРОСТРАНСТВО, а не RSS. У измеренного
  процесса `total-vm` был втрое больше `anon-rss` (32.6 ГБ против 10.6 ГБ),
  поэтому потолок `--max-mb` — это потолок VM: он срабатывает РАНЬШЕ, чем кончится
  RSS. Для измерения пика запускайте БЕЗ `--max-mb`.
* Профиля аллокаций (heaptrack / valgrind massif / perf) в системе нет
  (проверено: ни одной из утилит). Значит этот инструмент называет ВЕЛИЧИНУ и
  момент смерти, но НЕ место взрыва в коде. Место ищется отдельно — счётчиками
  аллокатора или cgroup `memory.peak` по шагам.

Использование:
    python3 tools/rss_probe.py --label 8bit -- $PWD/zig-out/bin/kernc prove FILE
    python3 tools/rss_probe.py --max-mb 3072 --label 4bit -- ... prove FILE
"""
from __future__ import annotations

import argparse
import resource
import subprocess
import sys
import time


_SIGNAL_NAMES = {4: "SIGILL", 6: "SIGABRT", 8: "SIGFPE", 9: "SIGKILL",
                 11: "SIGSEGV", 15: "SIGTERM"}
_OOM_MARKERS = ("out of memory", "outofmemory", "memoryerror",
                "cannot allocate memory", "memory limit exceeded")


def _limiter(max_mb: int):
    """`preexec_fn`: RLIMIT_AS в ДОЧЕРНЕМ процессе (наследуется внуками)."""
    cap = max_mb * 1024 * 1024

    def _set() -> None:                     # pragma: no cover - дочерний процесс
        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))

    return _set


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Пик RSS подпроцесса и/или потолок памяти (#752)")
    ap.add_argument("--max-mb", type=int, default=0,
                    help="потолок адресного пространства (0 = без потолка)")
    ap.add_argument("--label", default="-", help="метка строки отчёта")
    ap.add_argument("--timeout", type=int, default=0, help="секунд (0 = без)")
    ap.add_argument("cmd", nargs=argparse.REMAINDER,
                    help="-- команда (первый элемент передаётся как есть)")
    a = ap.parse_args(sys.argv[1:] if argv is None else list(argv))
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd:
        print("usage: rss_probe.py [--max-mb N] [--label L] -- <cmd...>",
              file=sys.stderr)
        return 2

    # Базовый замер ДО запуска: `RUSAGE_CHILDREN` отдаёт максимум по всем
    # дожда��ным потомкам, поэтому пик надо считать от текущего значения.
    base = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=a.timeout or None,
                           preexec_fn=_limiter(a.max_mb) if a.max_mb else None)
        rc, out, err = p.returncode, p.stdout or "", p.stderr or ""
    except subprocess.TimeoutExpired:
        rc, out, err = 124, "", ""
    wall = time.time() - t0
    peak_kb = max(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss, base)
    peak_mb = peak_kb / 1024.0

    # Исход НАЗЫВАЕТСЯ, а не отдаётся сырым кодом (#470): молчаливого «упало»
    # быть не должно, но и ложного обвинения тоже — сигнал мог дать сам решатель.
    why = ""
    if rc == 124:
        why = f"ТАЙМАУТ {a.timeout} с"
    elif a.max_mb and rc != 0:
        low = (out + err).lower()
        if any(s in low for s in _OOM_MARKERS):
            why = f"ЛИМИТ ПАМЯТИ {a.max_mb} МБ исчерпан (сказал сам аллокатор)"
        elif rc < 0:
            sig = _SIGNAL_NAMES.get(-rc, f"signal {-rc}")
            why = (f"ПАДЕНИЕ ПО СИГНАЛУ {sig} (rc={rc}) при потолке {a.max_mb} МБ; "
                   f"обычная причина — исчерпан RLIMIT_AS")
    print(f"[RSS] label={a.label} rc={rc} wall={wall:.1f}с "
          f"peak_rss={peak_mb:.0f}МБ" + (f" | {why}" if why else ""))
    if err.strip():
        # Хвост stderr печатается: причина падения часто только там.
        tail = err.strip().splitlines()[-3:]
        for line in tail:
            print(f"      {line[:160]}")
    return rc if rc >= 0 else 128 + (-rc)


if __name__ == "__main__":
    sys.exit(main())
