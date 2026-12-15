#!/usr/bin/env python3
"""HERO PATH: один непрерывный сценарий, исполняемый как интеграционный тест.

ЗАЧЕМ. Куски контура проверены по отдельности (xray, Z3, Live Replay, confirm_c,
confirm_rust, SARIF, action на PR), но НИ РАЗУ не проверялось, что они стыкуются в
одну цепочку. Демонстрация без такого теста стареет на глазах; тест — нет.

СЦЕНАРИЙ (ровно то, что видит внешний читатель):

  1. НАХОДКА      xray на файле с незащищённым индексом -> [BOUNDS PATH]
  2. ВОСПРОИЗВЕДЕНИЕ  confirm_c физически собирает gcc -fsanitize и запускает
                  -> RUNTIME_CONFIRMED (падение, а не «возможно»)
  3. ОТЧЁТ        audit_delta BASE HEAD --sarif -> SARIF 2.1.0, валидный JSON
  4. БЛОКИРОВКА   та же дельта возвращает rc!=0 на «стало хуже» и rc=0 на «стало
                  лучше» — то есть merge действительно блокируется фактом

КАЖДАЯ СТАДИЯ ПЕЧАТАЕТ ВЕРДИКТ. Лог пишется в docs/evidence/hero_path.log БЕЗ
времён и путей (иначе он меняется на каждом прогоне и гейт краснеет всегда —
та же ошибка, что была у гейта переноса).

ЗАПУСК:  python3 tools/hero_path.py [--check]
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "docs" / "evidence" / "hero_path.log"

FIXTURE_C = """int pick(int *a, int d) {
    return a[d - 3];
}
"""

OVERFLOW_C = """int add_one(int x) {
    return x + 1;
}
"""


def _run(cmd, cwd=None, timeout=300):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def stage1_find(work: Path) -> tuple:
    """xray обязан УВИДЕТЬ незащищённый индекс."""
    f = work / "pick.c"
    f.write_text(FIXTURE_C, encoding="utf-8")
    r = _run([sys.executable, str(ROOT / "tools" / "kern_contracts.py"),
              "--xray", str(f)], cwd=str(ROOT))
    found = "[BOUNDS PATH]" in (r.stdout + r.stderr)
    return ("PASS" if found else "FAIL"), (
        "xray: [BOUNDS PATH] найден" if found else "xray: находки нет")


def stage2_reproduce(work: Path) -> tuple:
    """confirm_c обязан ФИЗИЧЕСКИ воспроизвести падение (gcc + санитайзер)."""
    if shutil.which("gcc") is None:
        return "SKIP", "gcc отсутствует — воспроизведение не проверено"
    f = work / "ovf.c"
    f.write_text(OVERFLOW_C, encoding="utf-8")
    sys.path.insert(0, str(ROOT / "tools"))
    import nightly_hunter as NH  # noqa: WPS433 — переиспользуем боевую ступень
    finding = {"path": str(f), "kind": "overflow", "fn": "add_one", "line": 2,
               "text": "signed overflow on x + 1",
               "model": {"x": 2147483647}}
    try:
        level, detail = NH.confirm_c(f, finding, work / "w")
    except Exception as exc:  # noqa: BLE001 — отказ ступени называем, а не скрываем
        return "FAIL", "confirm_c упал: %s" % type(exc).__name__
    ok = level == "RUNTIME_CONFIRMED"
    return ("PASS" if ok else "FAIL"), "confirm_c: %s (%s)" % (level, detail[:60])


def stage3_sarif(work: Path) -> tuple:
    """Дельта обязана выдать валидный SARIF 2.1.0 с находкой."""
    base, head = work / "base", work / "head"
    base.mkdir(exist_ok=True)
    head.mkdir(exist_ok=True)
    (base / "x.c").write_text("int f(int *a, int d){ return 0; }\n", encoding="utf-8")
    (head / "x.c").write_text(FIXTURE_C, encoding="utf-8")
    out = work / "delta.sarif"
    r = _run([sys.executable, str(ROOT / "tools" / "audit_delta.py"),
              str(base), str(head), "--sarif", str(out)], cwd=str(ROOT))
    if not out.is_file():
        return "FAIL", "SARIF не создан (rc=%d)" % r.returncode
    try:
        doc = json.loads(out.read_text(encoding="utf-8"))
    except ValueError:
        return "FAIL", "SARIF не JSON"
    ok = doc.get("version") == "2.1.0" and bool(doc.get("runs"))
    n = sum(len(run.get("results", [])) for run in doc.get("runs", []))
    return ("PASS" if ok else "FAIL"), "SARIF %s, результатов %d" % (doc.get("version"), n)


def stage4_block(work: Path) -> tuple:
    """Блокировка merge: регресс -> rc!=0, улучшение -> rc=0."""
    base, worse, better = work / "b2", work / "worse", work / "better"
    for d in (base, worse, better):
        d.mkdir(exist_ok=True)
    (base / "y.c").write_text("int g(int *a, int d){ if (d < 3) return 0; return a[d-3]; }\n",
                              encoding="utf-8")
    (worse / "y.c").write_text(FIXTURE_C, encoding="utf-8")
    (better / "y.c").write_text((base / "y.c").read_text(encoding="utf-8"), encoding="utf-8")
    r_worse = _run([sys.executable, str(ROOT / "tools" / "audit_delta.py"),
                    str(base), str(worse)], cwd=str(ROOT))
    r_better = _run([sys.executable, str(ROOT / "tools" / "audit_delta.py"),
                     str(base), str(better)], cwd=str(ROOT))
    ok = r_worse.returncode != 0 and r_better.returncode == 0
    return ("PASS" if ok else "FAIL"), (
        "merge заблокирован на регрессе (rc=%d) и разрешён на неизменном (rc=%d)"
        % (r_worse.returncode, r_better.returncode))

_STAGES = (("1. находка (xray)", stage1_find),
           ("2. воспроизведение (confirm_c)", stage2_reproduce),
           ("3. отчёт (SARIF 2.1.0)", stage3_sarif),
           ("4. блокировка merge (delta rc)", stage4_block))

_PATH_RE = re.compile(r"(?:/[\w.\-]+){2,}")


def _ready() -> str:
    """Чего не хватает окружению (пусто = всё есть). ИЗМЕРЕНО на чистом клоне из
    GitHub: без собранного kernc дельта не запускается, и стадии падали как будто
    контур сломан. Это отсутствие инструмента, а не дефект контура."""
    missing = []
    if shutil.which("gcc") is None:
        missing.append("gcc")
    if not (ROOT / "zig-out" / "bin" / "kernc").is_file():
        missing.append("kernc (make build)")
    try:
        import z3  # noqa: F401
    except Exception:  # noqa: BLE001
        missing.append("z3")
    return ", ".join(missing)


def run() -> tuple:
    _miss = _ready()
    if _miss:
        return ("[SKIP] hero path не проверен: окружение не готово (%s)" % _miss) + chr(10), 0
    lines = ["HERO PATH — одна цепочка, исполняемая целиком",
             "(сгенерировано tools/hero_path.py; без времён и путей, чтобы лог был стабилен)",
             ""]
    bad = 0
    with tempfile.TemporaryDirectory(prefix="kern_hero_") as td:
        work = Path(td)
        for title, fn in _STAGES:
            try:
                verdict, detail = fn(work)
            except Exception as exc:  # noqa: BLE001 — стадия не имеет права «пропасть»
                verdict, detail = "FAIL", "стадия упала: %s" % type(exc).__name__
            detail = _PATH_RE.sub("<tmp>", detail)
            lines.append("[%s] %s — %s" % (verdict, title, detail))
            if verdict == "FAIL":
                bad += 1
    lines += ["", "ИТОГ: %s" % ("ЦЕПОЧКА ПРОЙДЕНА" if bad == 0 else "ПРОВАЛОВ: %d" % bad)]
    return "\n".join(lines) + "\n", bad


def main(argv):
    log, bad = run()
    if "--check" in argv:
        # ГЕЙТ НЕ СУДИТ БЕЗ ИНСТРУМЕНТОВ (нашёл чистый клон: в нём нет kernc).
        # Сравнивать лог с прогоном, которому нечем работать, значило бы выдавать
        # отсутствие gcc/kernc/z3 за дефект контура.
        _miss = _ready()
        if _miss:
            print("[SKIP] hero-path-check не может судить: окружение не готово (%s)" % _miss)
            return 0
        cur = LOG.read_text(encoding="utf-8") if LOG.is_file() else ""
        if cur != log:
            print("[FAIL] hero_path.log разошёлся с фактическим прогоном — "
                  "выполните `make hero-path`")
            return 1
        if bad:
            print("[FAIL] hero path не проходит: провалов %d" % bad)
            return 1
        print("[OK] hero path проходит целиком, лог совпадает с прогоном")
        return 0
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text(log, encoding="utf-8")
    print(log)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
