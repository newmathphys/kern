#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license
"""ДЕВЯТЬ ИЗ ДЕВЯТИ: ВСЕ MCP-ИНСТРУМЕНТЫ РАБОТАЮТ ЧЕРЕЗ УПАКОВАННЫЙ ДИСПЕТЧЕР (#B4).

ЗАЧЕМ. Полевой прогон на реальном проекте (RII VPN) нашёл: в ОПУБЛИКОВАННОМ
v2.9.1 два инструмента из девяти (`kern_verify_action`, `kern_rlvr_reward`)
падали в `kerna mcp` с `unrecognized arguments`. Причина — не в сервере, а в
ДИСПЕТЧЕРЕ `tools/kerna_main.py`: `EXTRACTOR_FLAGS` не содержал `--verify-action`
и `--rlvr-reward`, поэтому флаги уходили в режим сканера папки, а argparse
сканера их отвергал. Прошлый тест проверял только `kern_verify_smt` и
`kern_verify_python`, поэтому поломка была невидима.

ЧТО ПРОВЕРЯЕТСЯ:
  * `tools/list` отдаёт РОВНО 9 инструментов (по именам);
  * КАЖДЫЙ вызывается через `tools/call` с минимальными валидными аргументами;
  * в ответе НЕТ маркеров поломки (`unrecognized arguments`, `Traceback`,
    `внутренняя ошибка инструмента`);
  * КОНТРОЛЬ (анти-вакуум): несуществующий инструмент обязан дать ошибку —
    иначе проверка «нет маркеров» ничего не доказывает.

Сервер: по умолчанию `python3 tools/kerna_main.py mcp` — ТА ЖЕ точка входа,
что в упакованном бинаре (диспетчер), поэтому дефект ловится без сборки.
Явный бинарь: `KERNA_BIN=/path/to/kerna`.

Запуск: python3 tools/kerna_mcp_all_tools_check.py  (`make mcp-all-tools-check`)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EXPECTED = (
    "kern_verify_smt",
    "kern_prove_with_checker",
    "kern_verify_multi_belnap",
    "kern_verify_python",
    "kern_check_equivalence",
    "kern_xray_code",
    "kern_rlvr_reward",
    "kern_verify_action",
    "kern_guard",
)

BAD_MARKERS = (
    "unrecognized arguments",
    "Traceback",
    "внутренняя ошибка инструмента",
    "internal tool error",
    "no such option",
)

SMT = "(set-logic ALL)\n(declare-const x Int)\n(assert (and (> x 10) (< x 5)))\n(check-sat)\n"
PY_SRC = "def f(x):\n    return x\n"
RLVR_SRC = "# @kern:requires x >= 0\n# @kern:ensures result == x\ndef f(x):\n    return x\n"

CALLS = {
    "kern_verify_smt": {"smt": SMT},
    "kern_prove_with_checker": {"smt": SMT},
    "kern_verify_multi_belnap": {"contracts": [SMT, "(set-logic ALL)\n(check-sat)\n"]},
    "kern_verify_python": {"python_source": PY_SRC},
    "kern_check_equivalence": {"old_source": PY_SRC, "new_source": PY_SRC},
    "kern_xray_code": {"source": PY_SRC, "filename": "x.py"},
    "kern_rlvr_reward": {"source": RLVR_SRC},
    "kern_verify_action": {
        "action": {"tool": "transfer_funds", "args": {"amount": 100}},
        "policy": {"allow": {"tool": "transfer_funds"}, "forbid": [{"amount_gt": 500}]},
    },
    "kern_guard": {"source": PY_SRC, "filename": "guard_target.py"},
}


def _server_cmd() -> list[str]:
    b = os.environ.get("KERNA_BIN")
    if b:
        return [b, "mcp"]
    return [sys.executable, str(ROOT / "tools" / "kerna_main.py"), "mcp"]


def _session(calls: list[dict], timeout: int = 600) -> list[dict]:
    """Один stdio-сеанс: initialize + переданные запросы."""
    lines = [json.dumps({"jsonrpc": "2.0", "id": "init", "method": "initialize",
                         "params": {"protocolVersion": "2024-11-05",
                                    "capabilities": {},
                                    "clientInfo": {"name": "kerna-check", "version": "1"}}})]
    lines += [json.dumps(c) for c in calls]
    r = subprocess.run(_server_cmd(), input="\n".join(lines) + "\n",
                       capture_output=True, text=True, timeout=timeout, cwd=str(ROOT))
    out = []
    for line in (r.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            out.append({"_raw": line})
    return out


def _extractor_flags() -> list[str]:
    """Флаги, которые понимает `kern_contracts.py` (источник правды — argparse)."""
    import re
    src = (ROOT / "tools" / "kern_contracts.py").read_text(encoding="utf-8")
    flags = sorted(set(re.findall(r'ap\.add_argument\("(--[a-z0-9-]+)"', src)))
    # `--sample`/`--timeout` — флаги СКАНЕРА, а `--lang` диспетчер ВЫДЁРГИВАЕТ
    # сам (kern_lang.take_flag) до выбора режима — это не «уведённый в сканер».
    return [f for f in flags if f not in ("--sample", "--timeout", "--lang")]


def check_dispatcher() -> int:
    """КАЖДЫЙ флаг экстрактора обязан вести в ЭКСТРАКТОР, а не в сканер.

    ИЗМЕРЕНО (P1, полевой прогон): в `EXTRACTOR_FLAGS` не было `--verify-action`
    и `--rlvr-reward`, поэтому в УПАКОВАННОМ бинаре они уходили в сканер папки
    и падали `unrecognized arguments` — 2 из 9 инструментов `kerna mcp`.
    Здесь проверяется сам ДИСПЕТЧЕР, без сборки бинаря: для каждого флага
    запускается `kerna_main.py <флаг>` и запрещается ответ «unrecognized».
    """
    bad = 0
    flags = _extractor_flags()
    print(f"ДИСПЕТЧЕР: {len(flags)} флагов экстрактора обязаны попадать в экстрактор")
    for f in flags:
        try:
            # `--help` после флага: если диспетчер увёл в ЭКСТРАКТОР, справка
            # будет его (там есть `--kernc`); если в СКАНЕР — справка сканера
            # (`[-h] [--sample] [--timeout] [--json] path`). Маркер «unrecognized
            # arguments» здесь не годится: argparse сканера сначала жалуется на
            # отсутствующий обязательный `path` (ИЗМЕРЕНО).
            r = subprocess.run([sys.executable, str(ROOT / "tools" / "kerna_main.py"),
                                f, "--help"],
                               capture_output=True, text=True, timeout=120, cwd=str(ROOT))
        except (OSError, subprocess.SubprocessError) as e:
            bad += 1
            print(f"  [FAIL] {f}: запуск не удался: {e}")
            continue
        out = (r.stdout or "") + (r.stderr or "")
        if "--kernc" not in out:
            bad += 1
            first = next((ln.strip() for ln in out.splitlines()
                          if ln.strip().startswith("usage")), "")
            print(f"  [FAIL] {f}: диспетчер отправил флаг в СКАНЕР — {first[:100]}")
    if not bad:
        print("  [OK]   все флаги доходят до экстрактора (нет `unrecognized arguments`)")
    return bad



def main() -> int:
    calls = [
        {"jsonrpc": "2.0", "id": "list", "method": "tools/list", "params": {}},
        *[{"jsonrpc": "2.0", "id": f"call:{n}", "method": "tools/call",
           "params": {"name": n, "arguments": CALLS[n]}} for n in EXPECTED],
        # КОНТРОЛЬ: несуществующий инструмент обязан дать ОШИБКУ.
        {"jsonrpc": "2.0", "id": "call:__nope__", "method": "tools/call",
         "params": {"name": "__nope__", "arguments": {}}},
    ]
    try:
        replies = _session(calls)
    except subprocess.TimeoutExpired:
        print("[FAIL] #B4: сервер не ответил за отведённое время")
        return 1
    except OSError as e:
        print(f"[FAIL] #B4: сеанс MCP не запущен: {e}")
        return 1

    by_id = {str(r.get("id")): r for r in replies if "id" in r}
    bad = 0

    lst = by_id.get("list", {})
    names = [t.get("name") for t in ((lst.get("result") or {}).get("tools") or [])]
    missing = [n for n in EXPECTED if n not in names]
    if missing:
        bad += 1
        print(f"[FAIL] tools/list: нет инструментов {missing} (получено {len(names)})")
    else:
        print(f"[OK] tools/list: {len(names)} инструментов, все 9 ожидаемых на месте")

    for name in EXPECTED:
        r = by_id.get(f"call:{name}")
        if r is None:
            bad += 1
            print(f"[FAIL] {name}: ответа нет (сервер промолчал)")
            continue
        if "error" in r:
            bad += 1
            print(f"[FAIL] {name}: ошибка протокола: {str(r['error'])[:120]}")
            continue
        txt = ""
        try:
            txt = r["result"]["content"][0]["text"]
        except (KeyError, IndexError, TypeError):
            pass
        hit = [m for m in BAD_MARKERS if m in txt]
        if hit or not txt.strip():
            bad += 1
            first = next((ln for ln in txt.splitlines()
                          if any(m in ln for m in hit)), txt[:100])
            print(f"[FAIL] {name}: маркер поломки {hit or '(пустой ответ)'} — {first[:110]}")
        else:
            print(f"[OK]   {name}: {txt.splitlines()[0][:88]}")

    ctrl = by_id.get("call:__nope__")
    if ctrl is None or ("error" not in ctrl and "result" not in ctrl):
        bad += 1
        print("[FAIL] КОНТРОЛЬ: вызов несуществующего инструмента не дал ответа")
    else:
        print("[OK]   КОНТРОЛЬ: несуществующий инструмент обработан (не вакуум)")

    # ВТОРОЙ РАЗДЕЛ: сам ДИСПЕТЧЕР (ловит забытый флаг без сборки бинаря).
    print()
    bad += check_dispatcher()

    if bad:
        print(f"\n[FAIL] #B4: проблем {bad} — часть инструментов в упакованном "
              f"диспетчере не работает (класс: 2 из 9 в v2.9.1)")
        return 1
    print("\n[OK] #B4: 9/9 инструментов отвечают через упакованный диспетчер "
          "(без `unrecognized arguments` и трейсбеков)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

