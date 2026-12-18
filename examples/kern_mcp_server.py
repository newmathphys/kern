#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""KERN MCP-сервер (Улучшение №4): доступ к Вратам Истины из ИИ-агентов.

ПРОТОКОЛ. MCP (Model Context Protocol) — JSON-RPC 2.0 поверх stdio, сообщения
разделены переводами строк. Никаких зависимостей: только stdlib.

ЧТО ЭКСПОРТИРУЕТ (9 инструментов):
  kern_verify_smt           — проверить SMT-LIB2 контракт через Z3 + пруф-чекер;
  kern_prove_with_checker   — то же, но с ПОЛНОЙ разбивкой пруф-чекера;
  kern_verify_multi_belnap  — несколько контрактов -> аккумуляция Белнапа
                              (конфликт T+F не схлопывается в «доказано»);
  kern_verify_python        — контракты ПРЯМО В Python-КОДЕ (@kern:requires /
                              @kern:ensures), с контрпримером при нарушении;
  kern_guard                — ОДИН вызов: статический рентген + физический
                              Live Replay края; только CONFIRMED краши;
  kern_check_equivalence    — доказать ЭКВИВАЛЕНТНОСТЬ рефакторинга БЕЗ
                              контрактов: `∃x: f_old(x) != f_new(x)` -> UNSAT
                              = [EQUIVALENT], SAT = [DIVERGED] + контрпример.
                              (T / F / B / N): T ⊔ F = B (конфликт).

ПОДКЛЮЧЕНИЕ (MCP-клиенты):
    {"mcpServers": {"kern": {"command": "python3",
      "args": ["/path/to/kern/examples/kern_mcp_server.py"]}}}

ПОЧЕМУ ЧЕРЕЗ CLI, А НЕ libkern.so. CLI печатает сводку пруф-чекера
(`[PROOF VERIFIED] ... trusted: N`); через C-ABI её пришлось бы дублировать.

Проверка: python3 tools/mcp_selftest.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# ПУТИ (Фаза 3 UX): в упаковке `kerna` `__file__` указывает ВНУТРЬ распаковки
# (ловушка #494), поэтому корни берём у `env_resolver`: RESOURCE_ROOT (вшитые
# данные) и HOST_ROOT (рядом с бинарником — там `kernc`, `.venv/bin/z3`).
sys.path.insert(0, str(ROOT / "tools"))
import kern_lang  # noqa: E402

try:  # dev: модуль лежит рядом; упаковка: вшит через --hidden-import
    import env_resolver  # noqa: E402
    ROOT = env_resolver.HOST_ROOT
except Exception:  # noqa: BLE001 — без резолвера остаёмся в dev-корне
    env_resolver = None


def _extractor_cmd() -> list[str]:
    """База команды экстрактора контрактов.

    dev     : `python3 <repo>/tools/kern_contracts.py …`
    frozen  : `kerna <синтетический путь>kern_contracts.py …` — `kerna_main`
              ОТРЕЗАЕТ первый аргумент, оканчивающийся на `kern_contracts.py`,
              и уходит в режим экстрактора (это и есть ABI #494). Системный
              Python при этом НЕ нужен: `sys.executable` — сам бинарь.
    """
    if env_resolver is not None and env_resolver.is_frozen():
        return [sys.executable, "kern_contracts.py"]
    return [sys.executable, str(ROOT / "tools" / "kern_contracts.py")]


def _extractor_available() -> bool:
    """Есть ли экстрактор: в упаковке он ВШИТ, файла на диске нет."""
    if env_resolver is not None and env_resolver.is_frozen():
        return True
    return (ROOT / "tools" / "kern_contracts.py").exists()

if kern_lang.ENV not in os.environ:
    kern_lang.set_lang("en")
else:
    kern_lang.set_lang(os.environ[kern_lang.ENV])
KERNC = os.environ.get("KERNC", str(ROOT / "zig-out" / "bin" / "kernc"))

# #345: БЮДЖЕТ ПРОВЕРКИ DAG-ДВИЖКА В MCP-КОНТУРЕ.
# ЗАЧЕМ. MCP-сервер — ДОЛГОЖИВУЩИЙ процесс: зависший запрос хуже отказа (клиент
# ждёт ответа, который не придёт). Поэтому здесь страховка по ВРЕМЕНИ включена
# по умолчанию (20 с), а в CLI её нет (`KERN_DAG_MAX_MS=0`): за терминалом
# человек видит прогон и может прервать его сам. Явная переменная окружения
# СИЛЬНЕЕ дефолта — иначе поведение нельзя было бы исследовать.
# Детерминированный лимит ШАГОВ (`KERN_DAG_MAX_STEPS`) здесь НЕ задаётся: его
# значение зависит от размера вывода, и угадывать его за пользователя нельзя.
os.environ.setdefault("KERN_DAG_MAX_MS", "20000")


def _bootstrap_env() -> list[str]:
    """Дополняет PATH путями к z3/kernc и возвращает список ОТСУТСТВУЮЩИХ.

    ЗАЧЕМ (Дефект #154, класс #110): без `z3` в PATH SMT-контракты честно
    возвращают `N` (e=0), и тест падал «10 провалов», хотя регрессии нет.
    Теперь путь ищется сам (venv -> ~/.local/bin -> /usr/*), а если решателя
    действительно нет — это НАЗЫВАЕТСЯ, а не выглядит как поломка.
    """
    import shutil
    parts = os.environ.get("PATH", "").split(os.pathsep)
    for cand in (Path.home() / "ai_lab" / ".venv" / "bin",
                 Path.home() / ".venv" / "bin",
                 ROOT / ".venv" / "bin",
                 Path.home() / ".local" / "bin",
                 Path("/usr/local/bin"), Path("/usr/bin")):
        if cand.is_dir() and str(cand) not in parts:
            parts.append(str(cand))
    os.environ["PATH"] = os.pathsep.join(parts)
    missing: list[str] = []
    if shutil.which("z3") is None:
        missing.append("z3")
    if not Path(KERNC).exists():
        missing.append("kernc")
    return missing
PROTOCOL = "2024-11-05"
def _kern_version() -> str:
    """Версия ПРОЕКТА из `server.json` — единый источник, без дубля в коде.

    ЗАЧЕМ (найдено 2026-12-15 перед релизом): здесь стояло `"version": "2.5.1"`,
    и `gen_mcp_manifests.py` тянул версию ИМЕННО отсюда -> `server.json.serverInfo
    .version` (поверхность, которую читают каталоги Smithery/Glama и клиенты в
    `initialize`) врала на четыре минорных версии. Дубль убран: читаем manifest.
    `env_resolver.resource_path` умеет и dev, и упаковку (server.json вшит).
    """
    try:
        if env_resolver is not None:
            p = env_resolver.resource_path("server.json")
        else:
            p = Path(__file__).resolve().parent.parent / "server.json"
        return str(json.loads(Path(p).read_text(encoding="utf-8"))["version"])
    except Exception:  # noqa: BLE001 — версия не должна ронять сервер
        return "0.0.0"


SERVER_INFO = {"name": "kern", "version": _kern_version()}

TOOLS = [
    {
        "name": "kern_verify_smt",
        "description": ("Verify an SMT-LIB2 contract with KERN: an external Z3 "
                        "run plus an independent proof-DAG checker. Returns the "
                        "verdict (proven / not proven) and a checker summary."),
        "inputSchema": {
            "type": "object",
            "properties": {"smt": {"type": "string",
                                   "description": "SMT-LIB2 contract text"}},
            "required": ["smt"],
        },
    },
    {
        "name": "kern_prove_with_checker",
        "description": ("Same as kern_verify_smt, but returns the FULL proof-checker "
                        "breakdown: how many Z3 proof steps were re-checked "
                        "independently and how many were left trusted."),
        "inputSchema": {
            "type": "object",
            "properties": {"smt": {"type": "string"}},
            "required": ["smt"],
        },
    },
    {
        "name": "kern_verify_multi_belnap",
        "description": ("Verify MULTIPLE contracts and join the verdicts in Belnap "
                        "B4 (T/F/B/N). A conflict (T and F together) yields B: "
                        "the contradiction is never collapsed into a proof."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "contracts": {"type": "array", "items": {"type": "string"},
                              "description": "List of SMT-LIB2 contracts"},
            },
            "required": ["contracts"],
        },
    },
    {
        "name": "kern_verify_python",
        "description": ("Verify Python code carrying contracts in comments "
                        "(`# @kern:requires` / `# @kern:ensures`). Branches "
                        "if/elif/else and local assignments are supported: they "
                        "are translated into SMT `ite`. For each function the "
                        "status (PASS/FAIL/SKIP), the Belnap verdict and a "
                        "COUNTEREXAMPLE on violation are returned. Loops and "
                        "calls yield an honest SKIP."),
        "inputSchema": {
            "type": "object",
            "properties": {"python_source": {
                "type": "string",
                "description": "Python source carrying @kern: annotations"}},
            "required": ["python_source"],
        },
    },
    {
        "name": "kern_check_equivalence",
        "description": ("Prove refactoring EQUIVALENCE without writing any "
                        "contracts: for same-named functions of two sources it "
                        "checks `∃x: f_old(x) != f_new(x)`. UNSAT -> "
                        "[EQUIVALENT] (behaviour unchanged), SAT -> "
                        "[DIVERGED] plus a COUNTEREXAMPLE where the old and new "
                        "functions disagree. Loops/calls yield an honest SKIP."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "old_source": {"type": "string",
                               "description": "Source BEFORE the refactoring"},
                "new_source": {"type": "string",
                               "description": "Source AFTER the refactoring"}},
            "required": ["old_source", "new_source"],
        },
    },
    {
        "name": "kern_xray_code",
        "description": (
            "ZERO-ANNOTATION code X-ray: dead branches "
            "[DEAD BRANCH] (UNSAT), redundant guards [REDUNDANT GUARD], "
            "crash paths [CRASH PATH] (division by zero, overflow) and McCabe "
            "complexity. Works with no @kern: annotation at all."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {"type": "string",
                           "description": "Source file (.py, .zig, .c, .rs, .ts, .js, .go)"},
                "filename": {"type": "string", "description": "file name (default x.py)"}},
            "required": ["source"],
        },
    },
    {
        "name": "kern_verify_action",
        "description": (
            "FinOps / Action Firewall: evaluates an agent's JSON tool call "
            "against a policy BEFORE execution. T -> 200, F -> 422 (with a "
            "counterexample), B -> 409 (the policies contradict each other)."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "object", "description": "{tool, args}"},
                "policy": {"type": "object", "description": "{allow, forbid[]}"}},
            "required": ["action", "policy"],
        },
    },
    {
        "name": "kern_guard",
        "description": (
            "One-call guard for GENERATED Python: static lattice analysis "
            "(None-deref / div0 / bounds) PLUS physical Live Replay of every "
            "crash path on LEGAL edge inputs built from the Z3 counterexample "
            "(`kern_len_xs = k` -> list of exactly k, `period = 0` -> flat "
            "input). Returns CONFIRMED crashes only, each with the exact "
            "kwargs and the target line where it raised; other findings are "
            "labelled with their counterexample and never counted as trophies."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {"type": "string", "description": "Python source"},
                "filename": {"type": "string",
                             "description": "file name (default guard_target.py)"}},
            "required": ["source"],
        },
    },
    {
        "name": "kern_rlvr_reward",
        "description": (
            "RLVR reward oracle: +1.0 for a PROVEN contract (trusted: 0), "
            "-1.0 for a counterexample, -2.0 for reward hacking, "
            "0.0 when abstaining (outside the supported fragment)."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {"type": "string", "description": "Candidate source (.py)"}},
            "required": ["source"],
        },
    },
]

# ============================================================================
# MCP Tool Annotations (MCP 2025/2026). Внешние каталоги (m8ven.ai, Smithery,
# Glama, Official MCP Registry) читают ИМЕННО `annotations`, а не только имя:
# без них поверхность инструментов помечается как «unread».
#
# Все 8 инструментов KERN работают локально и не имеют побочных эффектов:
#   * readOnlyHint   — ничего не изменяют (только читают файлы/код);
#   * destructiveHint — не удаляют и не перезаписывают данные;
#   * idempotentHint — повторный вызов с теми же аргументами даёт тот же ответ;
#   * openWorldHint  — не ходят в сеть (Z3/kernc запускаются локально).
#
# `title` — короткое АНГЛИЙСКОЕ имя для каталогов; `description` остаётся
# источником истины в TOOLS (не дублируем текст, только отображаемое имя).
# ============================================================================
_TOOL_TITLES = {
    "kern_verify_smt": "Verify an SMT-LIB2 contract",
    "kern_prove_with_checker": "Prove and machine-check a proof DAG",
    "kern_verify_multi_belnap": "Verify several claims in Belnap B4",
    "kern_verify_python": "Verify Python contracts (@kern: annotations)",
    "kern_check_equivalence": "Prove two functions equivalent (refactoring)",
    "kern_xray_code": "Zero-annotation X-ray of any code file",
    "kern_verify_action": "Verify an AI agent action against policy",
    "kern_rlvr_reward": "Verifiable reward for generated code (RLVR)",
    "kern_guard": "Guard generated Python: only PHYSICALLY confirmed crashes",
}

for _t in TOOLS:
    _ann = _t.setdefault("annotations", {})
    _ann["title"] = _TOOL_TITLES[_t["name"]]
    _ann["readOnlyHint"] = True
    _ann["destructiveHint"] = False
    _ann["idempotentHint"] = True
    _ann["openWorldHint"] = False




def run_prove(smt: str) -> dict:
    """Прогнать контракт через `kernc prove` и вернуть СТРУКТУРНЫЙ результат.

    Разбираются только строки фиксированного формата, которые печатает CLI:
    `e        : 1`, `ВЕРДИКТ  : ...` / `VERDICT  : ...`, `[PROOF VERIFIED] ...`,
    `KERN-EQ2 : X`. Свободный текст не угадывается.

    ЯЗЫК (Фаза 2). Разбор ДВУЯЗЫЧНЫЙ (`ВЕРДИКТ` и `VERDICT`, `[КОНТРПРИМЕР]` и
    `[COUNTEREXAMPLE]`), потому что ядро `kernc` печатает по-русски (Фаза 4 его
    не трогает). Но НАРУЖУ отдаётся `verdict_code` — машинный код
    (`proven/refuted/unknown/conflict/timeout/error`), выведенный из ASCII-строк
    `KERN-EQ2` и `e`, поэтому он НЕ зависит от языка вообще. `verdict` —
    локализованный текст, `evidence` — сырая строка ядра (цитата).
    """
    if not Path(KERNC).exists():
        return {"error": kern_lang.t(f"kernc не найден: {KERNC}",
                                     f"kernc not found: {KERNC}")}
    with tempfile.NamedTemporaryFile("w", suffix=".smt2", delete=False) as tf:
        tf.write(smt)
        path = tf.name
    try:
        r = subprocess.run([KERNC, "prove", path], capture_output=True,
                           text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return {"verdict": "TIMEOUT", "verdict_code": "timeout", "e": 0,
                "belnap": "N", "proof": None, "counterexample": None,
                "evidence": None}
    out = r.stdout + r.stderr
    res = {"rc": r.returncode, "e": 0, "verdict": "UNKNOWN",
           "verdict_code": "unknown", "proof": None, "belnap": "N",
           "counterexample": None, "evidence": None}
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("e ") and ":" in s:
            try:
                res["e"] = int(s.split(":", 1)[1].strip())
            except ValueError:
                pass
        elif s.startswith(("ВЕРДИКТ", "VERDICT")):
            # ЦИТАТА ядра: остаётся в evidence как есть (перевод цитаты = ложь).
            res["evidence"] = s.split(":", 1)[1].strip()
        elif "PROOF VERIFIED" in s:
            res["proof"] = s
        elif "[КОНТРПРИМЕР]" in s or "[COUNTEREXAMPLE]" in s:
            # Конкретные значения, сломавшие контракт (модель Z3).
            res["counterexample"] = s.split("]", 1)[1].strip()
        elif "KERN-EQ2" in s:
            sym = s.split(":")[-1].strip()
            if sym in ("T", "F", "B", "N"):
                res["belnap"] = sym
    if res["e"] == 1:
        res["belnap"] = "T"
    # МАШИННЫЙ КОД — из ASCII-канала, без зависимости от языка.
    if res["e"] == 1:
        res["verdict_code"] = "proven"
    elif res["belnap"] == "F":
        res["verdict_code"] = "refuted"
    elif res["belnap"] == "B":
        res["verdict_code"] = "conflict"
    elif res["belnap"] == "N":
        res["verdict_code"] = "unknown"
    if res["rc"] not in (0, 1) and res["verdict_code"] == "unknown":
        res["verdict_code"] = "error"
    # ЛОКАЛИЗОВАННЫЙ текст из кода: в EN-режиме русская фраза ядра НЕ печатается
    # как вердикт (она остаётся в `evidence` — цитатой).
    res["verdict"] = {
        "proven": kern_lang.t("ДОКАЗАНО", "PROVEN"),
        "refuted": kern_lang.t("ОПРОВЕРГНУТО", "REFUTED"),
        "conflict": kern_lang.t("КОНФЛИКТ (T и F)", "CONFLICT (T and F)"),
        "unknown": kern_lang.t("НЕ РЕШЕНО", "UNKNOWN"),
        "timeout": kern_lang.t("ТАЙМАУТ", "TIMEOUT"),
        "error": kern_lang.t("ОШИБКА ИНСТРУМЕНТА", "TOOL ERROR"),
    }.get(res["verdict_code"], res["verdict"])
    return res


def run_python_contracts(src: str) -> str:
    """Проверить Python-исходник с аннотациями `# @kern:` через экстрактор контрактов.

    Переиспользуется `tools/kern_contracts.py` (тот же код, что в `make contracts`):
    дублировать трансляцию Python -> SMT здесь нельзя — разошлись бы версии.
    """
    if not _extractor_available():
        return kern_lang.t("[!] не найден экстрактор контрактов (tools/kern_contracts.py)",
                           "[!] contract extractor not found (tools/kern_contracts.py)")
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as tf:
        tf.write(src)
        path = tf.name
    try:
        r = subprocess.run([*_extractor_cmd(), path],
                           capture_output=True, text=True, timeout=300,
                           cwd=str(ROOT))
    except subprocess.TimeoutExpired:
        return "[!] таймаут проверки контрактов"
    out = (r.stdout + r.stderr).strip()
    # Возвращаем структурный итог: строки вердиктов + контрпримеры.
    keep = []
    # ДВУЯЗЫЧНЫЙ фильтр (Фаза 2): дочерний `kern_contracts.py` печатает на том
    # языке, который задан `KERN_LANG` (сервер выставляет его детям через
    # окружение). Поэтому маркеры принимаются в ОБЕИХ лексиках — иначе в EN-режиме
    # отчёт внезапно оказался бы пустым.
    line_markers = ("[PASS]", "[FAIL]", "[SKIP]", "[VACUOUS]", "[IMPURE]",
                    "[КОНТРПРИМЕР]", "[COUNTEREXAMPLE]", "[RUNTIME CONFIRMED]",
                    "ИТОГО:", "TOTAL:")
    tail_markers = ("SKIP —", "SKIP -", "ДЕЛЕНИЕ НА НОЛЬ", "DIVISION BY ZERO",
                    "ПЕРЕПОЛНЕНИЕ", "OVERFLOW", "RUNTIME НЕ подтвердил",
                    "RUNTIME did NOT confirm")
    for line in out.splitlines():
        t = line.strip()
        if (t.startswith(line_markers)
                or any(m in t for m in tail_markers)):
            keep.append(t)
    return "\n".join(keep) if keep else out


def run_diff_equiv(old_src: str, new_src: str) -> str:
    """Доказать эквивалентность рефакторинга (УЛУЧШЕНИЕ №3) через тот же
    `tools/kern_contracts.py` — версии трансляции Python -> SMT не расходятся.
    """
    if not _extractor_available():
        return kern_lang.t("[!] не найден экстрактор контрактов (tools/kern_contracts.py)",
                           "[!] contract extractor not found (tools/kern_contracts.py)")
    paths = []
    try:
        for src in (old_src, new_src):
            with tempfile.NamedTemporaryFile("w", suffix=".py",
                                             delete=False) as tf:
                tf.write(src)
                paths.append(tf.name)
        r = subprocess.run([*_extractor_cmd(), "--diff-equiv",
                            paths[0], paths[1]],
                           capture_output=True, text=True, timeout=300,
                           cwd=str(ROOT))
    except subprocess.TimeoutExpired:
        return "[!] таймаут проверки эквивалентности"
    return (r.stdout + r.stderr).strip()


def _belnap_state(p: int, n: int) -> str:
    """JOIN_K: (p, n) -> T / F / B / N. КОНФЛИКТ НЕ СХЛОПЫВАЕТСЯ.

    ДЕФЕКТ #455 (ИЗМЕРЕНО): раньше здесь стояло
    `("T" if p else ("F" if n else "N"))` — при `p and n` возвращалось
    `T`, то есть КОНФЛИКТ `B` схлопывался, хотя комментарий обещал
    обратное, а ветка `state == "B"` ниже была МЁРТВЫМ кодом.
    Это класс `#424` (там `B` схлопывался в `F`, здесь — в `T`).
    Вынесено в ЧИСТУЮ функцию, чтобы это проверялось тестом.
    """
    if p and n:
        return "B"          # КОНФЛИКТ: и доказательство, и опровержение
    if p:
        return "T"
    if n:
        return "F"
    return "N"              # нет свидетельств: Врата ЗАКРЫТЫ


def text_result(s: str, is_error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": s}], "isError": is_error}


def call_tool(name: str, args: dict) -> dict:
    """Публичная точка вызова: ЛЮБОЕ исключение -> isError=True.

    ДЕФЕКТ #540 (ИЗМЕРЕНО): исключение внутри инструмента отдавалось как
    обычный текст с `isError=False`, то есть агент получал Python-трейсбек и
    одновременно сигнал «успех» (класс #427: отказ не назван отказом).
    """
    try:
        return _call_tool_inner(name, args)
    except Exception as e:  # noqa: BLE001 — граница протокола MCP
        return text_result(f"[!] {name}: внутренняя ошибка инструмента: "
                           f"{type(e).__name__}: {e}", True)


def _call_tool_inner(name: str, args: dict) -> dict:
    if name in ("kern_xray_code", "kern_rlvr_reward", "kern_verify_action"):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            if name == "kern_xray_code":
                src = args.get("source", "")
                if not src.strip():
                    return text_result(kern_lang.t("нужен непустой 'source'",
                                "a non-empty 'source' is required"), True)
                f = Path(td) / (args.get("filename") or "x.py")
                f.write_text(src, encoding="utf-8")
                argv = [str(f), "--xray", str(f)]
            elif name == "kern_rlvr_reward":
                src = args.get("source", "")
                if not src.strip():
                    return text_result(kern_lang.t("нужен непустой 'source'",
                                "a non-empty 'source' is required"), True)
                f = Path(td) / "candidate.py"
                f.write_text(src, encoding="utf-8")
                argv = ["--rlvr-reward", str(f)]
            else:
                act = args.get("action") or {}
                pol = args.get("policy") or {}
                if not isinstance(act, dict) or not isinstance(pol, dict):
                    return text_result(kern_lang.t("нужны объекты 'action' и 'policy'",
                                "'action' and 'policy' objects are required"), True)
                af = Path(td) / "action.json"
                pf = Path(td) / "policy.json"
                af.write_text(json.dumps(act), encoding="utf-8")
                pf.write_text(json.dumps(pol), encoding="utf-8")
                argv = ["--verify-action", str(af), str(pf)]
            r = subprocess.run([*_extractor_cmd(), *argv],
                               capture_output=True, text=True, timeout=300)
            out = ((r.stdout or "") + (r.stderr or "")).strip()
            return text_result(out or kern_lang.t("(пустой вывод)", "(empty output)"),
                               r.returncode not in (0, 1))

    if name in ("kern_verify_smt", "kern_prove_with_checker"):
        smt = args.get("smt", "")
        if not smt.strip():
            return text_result(kern_lang.t("нужен непустой параметр 'smt'",
                                "a non-empty 'smt' parameter is required"), True)
        r = run_prove(smt)
        if "error" in r:
            return text_result(r["error"], True)
        # `verdict_code` — ПЕРВАЯ машиночитаемая строка: клиент не должен
        # зависеть от языка (`verdict` локализован, `evidence` — цитата ядра).
        lines = [f"verdict_code: {r['verdict_code']}",
                 f"{kern_lang.t('вердикт', 'verdict')} : {r['verdict']}",
                 f"e           : {r['e']}",
                 f"{kern_lang.t('Белнап', 'Belnap')}    : {r['belnap']}"]
        if r.get("evidence"):
            lines.append(f"evidence    : {r['evidence']}")
        if r["proof"]:
            lines.append(f"{kern_lang.t('вывод', 'proof')}     : {r['proof']}")
        elif name == "kern_prove_with_checker":
            lines.append(kern_lang.t(
                "пруф-чекер: сводка недоступна (вывод не получен)",
                "proof checker: summary unavailable (no derivation received)"))
        # КОНТРПРИМЕР: при опровергнутом контракте агент получает КОНКРЕТНЫЕ
        # значения входов — их можно сразу подать модели для исправления.
        if r.get("counterexample"):
            lines.append(f"counterexample: {r['counterexample']}")
        return text_result("\n".join(lines))

    if name == "kern_verify_python":
        src = args.get("python_source", "")
        if not src.strip():
            return text_result(kern_lang.t("нужен непустой параметр 'python_source'",
                                "a non-empty 'python_source' parameter is required"), True)
        return text_result(run_python_contracts(src))

    if name == "kern_check_equivalence":
        old_src = args.get("old_source", "")
        new_src = args.get("new_source", "")
        if not old_src.strip() or not new_src.strip():
            return text_result(kern_lang.t("нужны непустые 'old_source' и 'new_source'",
                                "non-empty 'old_source' and 'new_source' are required"), True)
        return text_result(run_diff_equiv(old_src, new_src))

    if name == "kern_guard":
        src = args.get("source", "")
        if not src.strip():
            return text_result(kern_lang.t("нужен непустой 'source'",
                                "a non-empty 'source' is required"), True)
        # Переиспользуем ЗАПЕЧАТАННЫЕ контуры: `xray_none` (решётка мини-CFG)
        # и `live_replay` (край из контрпримера + три замка подлинности).
        if str(ROOT / "tools") not in sys.path:
            sys.path.insert(0, str(ROOT / "tools"))
        import live_replay as LR
        import tempfile as _tf      # локальный импорт: `tempfile` выше — в другой ветке
        with _tf.TemporaryDirectory() as td:
            f = Path(td) / (args.get("filename") or "guard_target.py")
            f.write_text(src, encoding="utf-8")
            rows = LR.run_all(LR.scan(str(f)))
        conf = [r for r in rows if r["verdict"] == "CONFIRMED"]
        lines = [kern_lang.t(f"[GUARD] находок {len(rows)} | CONFIRMED {len(conf)}",
                             f"[GUARD] findings {len(rows)} | CONFIRMED {len(conf)}")]
        for r in conf:
            lines.append(kern_lang.t(
                f"[CONFIRMED] строка {r['line']}: {r['fn']} -> {r['want']} ({r['detail']})",
                f"[CONFIRMED] line {r['line']}: {r['fn']} -> {r['want']} ({r['detail']})"))
        for r in rows:
            if r["verdict"] == "CONFIRMED":
                continue
            ce = ", ".join(f"{k} = {v}" for k, v in (r.get("model") or {}).items())
            lines.append(kern_lang.t(
                f"[НЕ ПОДТВЕРЖДЕНО] строка {r['line']}: {r['fn']} -> {r['verdict']}"
                + (f"; контрпример Z3: {ce}" if ce else ""),
                f"[NOT CONFIRMED] line {r['line']}: {r['fn']} -> {r['verdict']}"
                + (f"; Z3 counterexample: {ce}" if ce else "")))
        if not rows:
            lines.append(kern_lang.t("[CLEAN] путей падения не найдено",
                                     "[CLEAN] no crash paths found"))
        return text_result(chr(10).join(lines))

    if name == "kern_verify_multi_belnap":
        contracts = args.get("contracts") or []
        if not isinstance(contracts, list) or not contracts:
            return text_result(kern_lang.t("нужен непустой список 'contracts'",
                                "a non-empty 'contracts' list is required"), True)
        p = n = 0
        rows = []
        for i, c in enumerate(contracts):
            r = run_prove(c)
            if "error" in r:
                return text_result(r["error"], True)
            rows.append(f"  #{i}: {r['belnap']} ({r['verdict']})")
            if r["belnap"] == "T":
                p = 1
            elif r["belnap"] == "F":
                n = 1
        # JOIN_K: (p, n) -> T / F / B / N. Конфликт НЕ схлопывается.
        state = _belnap_state(p, n)
        code = {"T": "proven", "F": "refuted", "B": "conflict",
                "N": "unknown"}.get(state, "unknown")
        head = kern_lang.t(
            f"verdict_code: {code}\nБелнап (JOIN_K): {state}   p={p} n={n}",
            f"verdict_code: {code}\nBelnap (JOIN_K): {state}   p={p} n={n}")
        extra = kern_lang.t(
            "  ВНИМАНИЕ: T и F вместе = КОНФЛИКТ (B); доказательство НЕ выдаётся"
            if state == "B" else "",
            "  WARNING: T and F together = CONFLICT (B); no proof is issued"
            if state == "B" else "")
        return text_result("\n".join([head] + rows + ([extra] if extra else [])))

    return text_result(kern_lang.t(f"неизвестный инструмент: {name}",
                                    f"unknown tool: {name}"), True)


def handle(msg: dict):
    """Вернуть ответ или None для уведомления."""
    method = msg.get("method")
    mid = msg.get("id")
    if mid is None:
        return None  # уведомление — ответа не требуется
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": PROTOCOL,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        }}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params") or {}
        res = call_tool(params.get("name", ""), params.get("arguments") or {})
        return {"jsonrpc": "2.0", "id": mid, "result": res}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    return {"jsonrpc": "2.0", "id": mid,
            "error": {"code": -32601, "message": f"method not found: {method}"}}


def main() -> int:
    # сервер тоже обязан видеть z3: иначе ЛЮБОЙ клиент получит N (Дефект #154)
    _bootstrap_env()
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError as e:
            sys.stdout.write(json.dumps({
                "jsonrpc": "2.0", "id": None,
                "error": {"code": -32700, "message": f"parse error: {e}"}}) + "\n")
            sys.stdout.flush()
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
