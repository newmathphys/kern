#!/usr/bin/env python3
"""СНИМОК ОКРУЖЕНИЯ: с чем именно измерены числа (матрица совместимости, данные).

ЗАЧЕМ. «Работает» без указания версий — не утверждение, а настроение. Числа проекта
верны ТОЛЬКО для конкретного окружения: версии kernc, Python, наличия z3/gcc/rustc.
Матрица делает это проверяемым: она ГЕНЕРИРУЕТСЯ и сравнивается гейтом.

Отсутствие инструмента — не ошибка: это строка `missing`, и она объясняет, почему
гейт может напечатать SKIP.

ЗАПУСК: python3 tools/env_snapshot.py [--check]
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_MD = ROOT / "docs" / "COMPATIBILITY.md"
OUT_JSON = ROOT / "docs" / "compatibility.json"
SCHEMA = "kern.compatibility/1"

SUPPORTED = {
    # ПОЛИТИКА СОВМЕСТИМОСТИ, а не факт прохождения: диапазоны, вне которых проект
    # не обещает ни чисел, ни вердиктов. Проверяются гейтом matrix-check.
    "python": (3, 11, "min"),      # интерпретатор контрольных прогонов
    "zig": (0, 17, "exact"),       # ядро собрано этим; 0.13 ломает сборку (root_module)
    "gcc": (11, 0, "min"),         # confirm_c: -fsanitize=signed-integer-overflow
    "rustc": (1, 70, "min"),       # confirm_rust: edition 2021
}

STAGE_DEPS = {
    "xray (C/Python/Rust)": ["kernc", "z3"],
    "live_replay (Python)": ["z3"],
    "confirm_c": ["gcc"],
    "confirm_rust": ["cargo", "rustc"],
    "audit_delta / SARIF": ["kernc"],
    "hero-path": ["kernc", "z3", "gcc"],
}


def _ver(cmd: list) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        line = (out.stdout or out.stderr).strip().splitlines()
        return line[0][:80] if line else ""
    except Exception:  # noqa: BLE001
        return ""


def _num(txt: str):
    import re as _re
    m = _re.search(r"(\d+)\.(\d+)", txt or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def _out_of_policy(versions: dict, missing: list, have: dict | None = None) -> list:
    """Какие инструменты ВНЕ политики совместимости (пусто = всё в диапазоне)."""
    bad = []
    for tool, (maj, mi, kind) in SUPPORTED.items():
        key = {"python": "python", "zig": "kernc", "gcc": "gcc", "rustc": "rustc"}[tool]
        txt = versions.get(key, "")
        # ЗАМЕР ПОЙМАЛ СВОЮ ЖЕ ОШИБКУ: `kernc --version` печатает «v2.8.26 (Zig 0.17.0)»,
        # и первый же числовой шаблон давал 2.8 вместо 0.17 — политика «падала» на
        # здоровом окружении. Для zig берём число ПОСЛЕ слова Zig.
        if tool == "zig":
            import re as _re
            _m = _re.search(r"Zig\s+(\d+)\.(\d+)", txt or "")
            got = (int(_m.group(1)), int(_m.group(2))) if _m else None
        else:
            got = _num(txt)
        if got is None:
            # ЧИСТЫЙ КЛОН (нашёл клон из GitHub): kernc не собран — это «здесь не
            # собрано», а НЕ «вне политики». Политику нарушает ПРИСУТСТВУЮЩИЙ
            # инструмент неверной версии; отсутствие — названный SKIP.
            if have is not None and not have.get({"zig": "git", "python": "git",
                                                "gcc": "gcc", "rustc": "rustc"}.get(tool, tool), True):
                continue
            if tool in ("zig",) and have is not None and not (ROOT / "zig-out" / "bin" / "kernc").is_file():
                continue
            bad.append("%s: версия не определена (SKIP стадий, зависящих от неё)" % tool)
            continue
        ok = (got == (maj, mi)) if kind == "exact" else (got >= (maj, mi))
        if not ok:
            bad.append("%s: %d.%d вне политики (%s %d.%d)" % (tool, got[0], got[1], kind, maj, mi))
    return bad


def collect() -> dict:
    have = {t: shutil.which(t) is not None
            for t in ("z3", "gcc", "cargo", "rustc", "git")}
    try:
        import z3 as _z3  # noqa: F401
        have["z3 (python module)"] = True
    except Exception:  # noqa: BLE001
        have["z3 (python module)"] = False
    kernc = ROOT / "zig-out" / "bin" / "kernc"
    versions = {
        "python": platform.python_version(),
        "platform": platform.platform()[:80],
        "kernc": (_ver([str(kernc), "--version"]).splitlines() or [""])[0]
                  if kernc.is_file() else "",
        "z3 (cli)": _ver(["z3", "--version"]),
        "gcc": _ver(["gcc", "--version"]),
        "rustc": _ver(["rustc", "--version"]),
        "cargo": _ver(["cargo", "--version"]),
    }
    missing = [k for k, v in have.items() if not v]
    out_of_policy = _out_of_policy(versions, missing, have)

    facts = json.loads((ROOT / "docs" / "facts.json").read_text(encoding="utf-8"))
    present = {k.split(" (")[0] for k, v in have.items() if v}
    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generator": "tools/env_snapshot.py",
        "have": have,
        "versions": versions,
        "missing": missing,
        "out_of_policy": out_of_policy,
        "stage_dependencies": STAGE_DEPS,
        "facts_measured_here": {
            "version": facts.get("version"),
            "core_tests": facts.get("core_tests"),
            "check_targets": facts.get("check_targets"),
            "canfail_cases": facts.get("canfail_cases"),
            "registry_targets": facts.get("registry_targets"),
        },
        "skips_this_environment_can_produce": sorted(
            s for s, deps in STAGE_DEPS.items() if any(d not in present for d in deps)),
    }

_MD = """# Compatibility matrix (GENERATED, do not edit)

Generated by `{gen}` at {when}. This file answers one question: **with what exactly were the
numbers measured?** Structural source: `compatibility.json`; `make matrix-check` fails when the
file disagrees with the machine.

## Environment

| Tool | Present | Version |
|---|---|---|
{tools}

**Missing here:** {missing}

**Out of the supported policy:** {policy}

## What each stage needs

| Stage | Requires | Consequence when absent |
|---|---|---|
{stages}

A stage whose tools are absent does not fail and does not lie: it prints `SKIP` with the name of
what is missing (`hunt-gates`, `hero-path-check` — measured).

## Numbers measured in this environment

| Fact | Value |
|---|--:|
{facts}

These counters are valid **for this environment**: a different Python or a missing z3 changes
which findings can be replayed, and therefore which can reach `CONFIRMED`.

## Acceptable deviation

* `SKIP` with a named reason — **acceptable**: the contract working, not breaking;
* a **new** `CONFIRMED` finding — acceptable only after physical reproduction
  (`confirm_c` / `confirm_rust` / Live Replay), never from a shape match;
* changed `skipped`/`checked` counts with no code change — **not acceptable**: that is drift.
"""


def _render(d: dict) -> str:
    NL = chr(10)
    tools = NL.join("| %s | %s | %s |" % (k, "да" if v else "**нет**",
                                          d["versions"].get(k, "") or "—")
                    for k, v in sorted(d["have"].items()))
    stages = NL.join("| %s | %s | SKIP с причиной |" % (s, ", ".join(deps))
                     for s, deps in d["stage_dependencies"].items())
    facts = NL.join("| `%s` | %s |" % (k, v) for k, v in d["facts_measured_here"].items())
    return _MD.format(gen=d["generator"], when=d["generated_at"], tools=tools,
                      missing=", ".join(d["missing"]) or "—",
                      policy="; ".join(d.get("out_of_policy") or []) or "nothing — every tool matches `SUPPORTED`",
                      stages=stages, facts=facts)


_VOLATILE = re.compile(r"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def main(argv: list[str]) -> int:
    check = "--check" in argv
    d = collect()
    files = {"docs/compatibility.json": json.dumps(d, ensure_ascii=False, indent=1) + chr(10),
             "docs/COMPATIBILITY.md": _render(d)}
    if check:
        # СРАВНИВАЕМ НЕ ТЕКСТ, А ФАКТЫ И ВЕРСИИ (нашёл venv: он даёт свой `z3`, и
        # поле «Present» законно различается между оболочками). Требовать совпадения
        # присутствия инструментов значило бы требовать, чтобы две машины были одной.
        # Версии сравниваем только там, где инструмент есть В ОБЕИХ оболочках.
        cur_p = ROOT / "docs" / "compatibility.json"
        bad = []
        try:
            cur = json.loads(cur_p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cur = {}
        for key in ("facts_measured_here", "stage_dependencies", "schema", "generator"):
            if cur.get(key) != d.get(key):
                bad.append("docs/compatibility.json:%s" % key)
        v_cur, v_new = cur.get("versions", {}), d.get("versions", {})
        # ДЕФЕКТ #659 (2026-12-04, нашёл ночной полный контур): гейт сравнивал
        # ВСЕ версии, включая версии ХОСТА, и потому не мог быть зелёным в CI —
        # на раннере GitHub другие gcc/python/rustc/cargo, чем на машине, где
        # матрицу сняли. Гейт, который не может быть зелёным, приучает игнорировать
        # красное: за двое суток он тянул за собой ещё и `flake-check` («цель красная
        # во ВСЕХ прогонах»), и красный контур перестал читаться.
        #
        # Разделение по ПРИРОДЕ версии:
        #   PINNED — выбирает сам проект (kernc собран из этого дерева, Zig задан
        #            setup-zig'ом). Расхождение = матрица описывает другую сборку -> FAIL.
        #   HOST   — имущество машины. Расхождение печатается как класс «окружение»
        #            и НЕ валит гейт; строгий режим для машины-владельца матрицы —
        #            KERN_ENV_STRICT=1.
        PINNED_VERSIONS = ("kernc",)
        HOST_VERSIONS = ("python", "gcc", "rustc", "cargo", "z3 (cli)")
        strict = os.environ.get("KERN_ENV_STRICT") == "1"
        env_diff = []
        for k in set(v_cur) & set(v_new):
            if k == "platform":
                continue
            if not (v_cur[k] and v_new[k]) or v_cur[k] == v_new[k]:
                continue
            if k in PINNED_VERSIONS:
                bad.append("docs/compatibility.json:versions.%s" % k)
            elif k in HOST_VERSIONS:
                env_diff.append("%s: %s -> %s" % (k, v_cur[k], v_new[k]))
                if strict:
                    bad.append("docs/compatibility.json:versions.%s (KERN_ENV_STRICT=1)" % k)
            else:
                bad.append("docs/compatibility.json:versions.%s" % k)
        md = ROOT / "docs" / "COMPATIBILITY.md"
        if not md.is_file() or "Compatibility matrix" not in md.read_text(encoding="utf-8"):
            bad.append("docs/COMPATIBILITY.md")
        if bad:
            print("[FAIL] матрица разошлась с окружением: %s — `make matrix`" % ", ".join(bad))
            return 1
        if env_diff:
            print("[i] окружение отличается (класс «окружение», НЕ провал): %s"
                  % "; ".join(env_diff))
            print("    матрица снята на другой машине; строгая проверка — KERN_ENV_STRICT=1")
        if d.get("out_of_policy"):
            print("[FAIL] окружение ВНЕ политики совместимости: %s" % "; ".join(d["out_of_policy"]))
            return 1
        print("[OK] матрица соответствует окружению (нет: %s)"
              % (", ".join(d["missing"]) or "всё на месте"))
        return 0
    for n, body in files.items():
        (ROOT / n).write_text(body, encoding="utf-8")
    print("[OK] матрица совместимости: нет инструментов — %s"
          % (", ".join(d["missing"]) or "ничего не отсутствует"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
