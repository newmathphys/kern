#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""Синхронизация чисел в документах из docs/facts.json.

ПРИНЦИП: число — данные, а не проза. В Markdown число остаётся видимым,
но рядом стоит невидимый якорь:

    <!-- fact:check_targets -->128

`make sync` пересчитывает факты и обновляет ТОЛЬКО число после якоря.
История, журнал дефектов и таблицы «было → стало» якорей не содержат,
поэтому физически не могут быть переписаны.

Использование:
    python3 tools/sync_state.py --write   # facts.json + якоря
    python3 tools/sync_state.py --check   # RC=1, если устарело
    python3 tools/sync_state.py --selftest
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FACTS = ROOT / "docs" / "facts.json"
SURFACES = (
    "README.md",
    "README.ru.md",
    "docs/index.html",
    "docs/ATTESTATION_PASSPORT.md",
    "docs/ATTESTATION_PASSPORT.en.md",
    "docs/CAPABILITIES.md",
    "docs/CAPABILITIES.en.md",
    "docs/CAPABILITY_STATUS.md",
    "docs/CAPABILITY_STATUS.en.md",
    "docs/CYBERNETIC_VISION.md",
    "docs/CYBERNETIC_VISION.en.md",
    "docs/METRICS.md",
    "docs/METRICS.en.md",
    "docs/ROADMAP.md",
    "docs/ROADMAP.en.md",
    "docs/kern-architecture.svg",
    # ОКНО №6: эти документы содержат якоря фактов, но не были в SURFACES,
    # поэтому `sync --check` честно падал «якоря вне SURFACES». Файл с якорем
    # обязан быть среди тех, кого `make sync` переписывает (#246/#311).
    "docs/CAPABILITY_MAP.md",
    "docs/CAPABILITY_MAP.ru.md",
    "docs/LIMITS.md",
    "docs/LIMITS.ru.md",
    # ДЕФЕКТ #691 (нашёл полный контур): «313 целей» в PROOF.ru.md устарело,
    # потому что ЯКОРЯ не было вовсе, а `make sync` переписывает только файлы
    # из SURFACES. Урок #246 гласит: якорь вне SURFACES опаснее отсутствия
    # якоря — здесь был третий случай: число БЕЗ якоря, то есть дрейф молча.
    "docs/PROOF.ru.md",
    "docs/PLAN_NEXT.md",
    "docs/PLAN_NEXT.ru.md",
    "docs/PLAN_takt24.md",
    "docs/PLAN_takt24.ru.md",
    "docs/TESTING_AND_SPEED_GUIDE.md",
    "docs/TESTING_AND_SPEED_GUIDE.en.md",
    "docs/PROJECT_SPECIFICATION.md",
    "docs/README.md",
    # ДЕФЕКТ #658 (2026-12-04): английское зеркало карты документации скопировало
    # якоря фактов вместе с текстом, но в SURFACES его не было — `sync --check`
    # честно упал «якоря в файлах вне SURFACES: docs/README.en.md». Тот же урок,
    # что #311/#320/#354/#246: файл с якорем обязан быть среди тех, кого
    # `make sync` переписывает, иначе его числа расходятся молча.
    "docs/README.en.md",
    "docs/RELEASE_NOTES_v2.5.1.md",
    "docs/RELEASE_NOTES_v2.5.1.en.md",
    # ДЕФЕКТ #311: путеводители генерируются с якорями, но в SURFACES их не
    # было — `sync --check` честно падал на «якоря вне SURFACES». Файл, который
    # кто-то обновляет, обязан быть в списке тех, кого обновляют.
    "docs/ALL_CAPABILITIES_LIVE_GUIDE.md",
    "docs/ALL_CAPABILITIES_LIVE_GUIDE.ru.md",
    # ДЕФЕКТ #320: план цикла содержит якоря (реестр/CHECK/кейсы), значит обязан
    # быть в списке тех, кого обновляют, — иначе `sync --check` честно падает.
    "docs/PLAN_v2.6.4.md",
    # ДЕФЕКТ #354: план v2.7.2 создан именно потому, что README ссылался на
    # несуществующий `docs/PLAN_v2.7.1.md`. Новый план несёт те же якоря
    # (реестр/CHECK/кейсы/теоремы), значит обязан быть среди тех, кого `make sync`
    # обновляет — иначе `sync --check` честно упадёт, как и предупреждал #320.
    "docs/PLAN_v2.7.2.md",
    # ЭТАП 3: документ покрытия CWE несёт те же якоря фактов, значит обязан быть
    # среди тех, кого `make sync` обновляет (тот же урок, что #311/#320/#354).
    "docs/CWE_COVERAGE.md",
    "docs/CWE_COVERAGE.ru.md",
    # Заметки релиза v2.7.2 несут якоря фактов (реестр/высший номер дефекта),
    # значит обязаны быть среди тех, кого `make sync` обновляет.
    "docs/RELEASE_NOTES_v2.7.2.md",
    # ДЕФЕКТ #658 (2026-12-04): английское зеркало тех же заметок унаследовало
    # якорь вместе с переводом — по тому же правилу обязано быть в списке.
    "docs/RELEASE_NOTES_v2.7.2.en.md",
    # ЭТАП 4А: полигон ИИ-ловушек несёт те же якоря фактов.
    "docs/AI_TRAPS_SHOWCASE.md",
    "docs/AI_TRAPS_SHOWCASE.ru.md",
    # ЭТАП 5: матрица реальных возможностей несёт те же якоря.
    "docs/REAL_WORLD_CAPABILITIES.md",
    "docs/REAL_WORLD_CAPABILITIES.ru.md",
    # ШАГ E плана: матрица возможностей несёт те же якоря фактов, значит обязана
    # быть среди тех, кого `make sync` обновляет (урок #311/#320/#354).
    "docs/CAPABILITY_MATRIX.md",
    "docs/CAPABILITY_MATRIX.ru.md",
    # §B плана: инвентарь корпусов несёт те же якоря фактов (тот же урок
    # #311/#320/#354: файл с якорями обязан быть среди тех, кого обновляют).
    "docs/CORPORA.md",
    "docs/CORPORA.en.md",
    # Десять доказательств: команды сверены с репозиторием, якоря фактов
    # присутствуют — значит файл обязан быть среди тех, кого `make sync`
    # обновляет (тот же урок #311/#320/#354; страж сирот это поймал).
    "docs/TEN_PROOFS.md",
    "docs/TEN_PROOFS.ru.md",
    # Передача дел между сессиями: несёт те же якоря фактов, значит `make sync`
    # обязан его обновлять (урок #311/#320/#354, страж сирот #246).
    "docs/NEXT_SESSION.md",
    "docs/NEXT_SESSION.ru.md",
    # ТАКТ 2.2: действующий план несёт якоря фактов и читается новой сессией
    # первой. Тот же класс, что #246/#311: файл с якорями вне SURFACES
    # дрейфует молча — страж сирот отказал, и был прав.
    "docs/PLAN_takt22.md",
    "docs/PLAN_takt22.ru.md",
    # Такт 2.3: план новой сессии — тот же класс (#246): вне SURFACES он дрейфует молча.
    "docs/PLAN_takt23.md",
    "docs/PLAN_takt23.ru.md",
    # ШАГ C: снимок состояния тоже содержит якоря фактов, значит `make sync`
    # обязан его обновлять. Тот же класс, что #311: файл вне SURFACES дрейфует
    # молча, и никто этого не видит.
    "docs/STATUS.md",
    "docs/STATUS.ru.md",
    # ШАГ D: самопроверка несёт блок фактов (якоря), значит обязана быть среди
    # тех, кого `make sync` обновляет — иначе `sync --check` честно падает.
    "docs/SELF_VERIFICATION.md",
    "docs/SELF_VERIFICATION.ru.md",
    # ШАГ E: устав тоже несёт блок фактов (якоря).
    "docs/CHARTER.md",
    "docs/CHARTER.ru.md",
    "docs/EXAMPLE_WHY_KERN.md",
    "docs/EXAMPLE_WHY_KERN.ru.md",
)
ANCHOR = re.compile(r"<!--\s*fact:([a-z0-9_.]+)\s*-->\s*(\d+)")
ANCHOR_ANY = re.compile(r"<!--\s*fact:([a-z0-9_.]+)\s*-->")


def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=ROOT,
                          capture_output=True, text=True, check=False, timeout=900)


def _fact_max_defect() -> int:
    """Наибольший номер в журнале дефектов `CAPABILITY_STATUS.md`.

    Число «#1–#NNN» стояло в пяти поверхностях и правилось руками при каждом
    новом дефекте; страж (`check_metrics_consistency`) это ловил, но исправлять
    приходилось вручную. Теперь это факт: `make sync` обновляет его сам.
    """
    nums = re.findall(r"^\|\s*\*\*(\d+)\*\*\s*\|",
                      (ROOT / "docs" / "CAPABILITY_STATUS.md").read_text(
                          encoding="utf-8"), re.M)
    return max((int(n) for n in nums), default=0)


def _fact_lean() -> int:
    """Считаем теоремы НАПРЯМУЮ по файлам, а не разбором вывода стража.

    ДЕФЕКТ (найден в Ф1): `check_lean_counter` печатает «теорем Lean 4: N»
    только когда витрина СОВПАДАЕТ; при расхождении он печатает FAIL, парсер
    возвращал 0 — и `make sync` записывал `lean_theorems: 0` в facts.json.
    Ноль в фактах хуже расхождения: он «чинит» доки в неправду.
    """
    n = 0
    for p in sorted((ROOT / "formal").glob("*.lean")):
        n += len(re.findall(r"^theorem\s", p.read_text(encoding="utf-8", errors="replace"), re.M))
    return n


def _fact_quixbugs() -> dict:
    smt = 0
    p = ROOT / "docs" / "evidence" / "quixbugs_stage1.log"
    if p.exists():
        m = re.search(r"Ступень 1 .*?DIVERGED\s+(\d+)",
                      p.read_text(encoding="utf-8", errors="replace"))
        smt = int(m.group(1)) if m else 0
    full = (ROOT / "docs" / "evidence" / "quixbugs_full.log").read_text(
        encoding="utf-8", errors="replace")
    m = re.search(r"^  EXPLORED\s+(\d+)\s*$", full, re.M)
    explored = int(m.group(1)) if m else 0
    # Итоговая таблица лога: одна задача — одна строка (в отличие от [s2]-блоков,
    # которые переносятся и рвут regex на «buggy=RuntimeError: Set / correct=ok»).
    rows = [l for l in full.splitlines()
            if "DIVERGED" in l and "buggy=" in l and not l.startswith("  [s2]")]
    crash = hang = value = 0
    for l in rows:
        m = re.search(r"buggy=(.*?)\s+correct=", l)
        bug = m.group(1) if m else ""
        if "TIMEOUT" in bug:
            hang += 1
        elif re.search(r"(Error|Exception)", bug) or "broken-iter" in bug:
            crash += 1
        else:
            value += 1
    return {"smt": smt, "differential": len(rows), "crash": crash,
            "hang": hang, "value": value, "explored": explored}


def validate_facts(facts: dict) -> dict:
    if facts.get("anchors") is None:
        raise ValueError("canfail --check-anchors не дал число — sync НЕ пишет None (#242)")
    for key, val in facts.items():
        if key not in ("quixbugs", "version") and not isinstance(val, int):
            raise ValueError(f"факт {key} = {val!r}: ожидалось целое (#242)")
    # Ноль в фактах — это не «нет данных», а ошибка сбора: лучше упасть,
    # чем переписать документацию в неправду (дефект Ф1).
    for key in ("core_tests", "next_tests", "catalog", "check_targets",
                "canfail_cases", "lean_theorems", "registry_targets"):
        if not facts.get(key):
            raise SystemExit(f"[!] сбор фактов: {key} = 0 — отказ записывать")
    return facts


def collect() -> dict:
    out = _run([str(ROOT / "tools" / "check_metrics_consistency.py"), "--json"])
    try:
        d = json.loads(out.stdout)
    except ValueError:
        raise SystemExit(f"[!] не удалось получить факты: {out.stdout[:200]}{out.stderr[:200]}")
    m = re.search(r'KERN_VERSION = "(v[0-9.]+)"',
                  (ROOT / "src" / "main.zig").read_text(encoding="utf-8"))
    facts = {
        "version": m.group(1) if m else "?",
        "core_tests": d["core_tests"],
        "next_tests": d["next_tests"],
        "catalog": d["catalog"],
        "check_targets": d["check_targets"],
        "canfail_cases": d["canfail_cases"],
        "mutation_sites": d["mutation_sites"],
        "mutation_files": d["mutation_files"],
        "registry_targets": d["registry_targets"],
        "meta_targets": d.get("meta_targets", 0),
        "build_targets": d.get("build_targets", 0),
        "cross_arch_passed": d.get("cross_arch_passed", 0),
        "cross_arch_skipped": d.get("cross_arch_skipped", 0),
        "anchors": d["canfail_anchors"],
        # Источник — страж; локальный скан только как запасной путь.
        "max_defect": d.get("max_defect") or _fact_max_defect(),
        "lean_theorems": _fact_lean(),
        "quixbugs": _fact_quixbugs(),
    }
    return validate_facts(facts)


def lookup(facts, key: str):
    cur = facts
    for part in key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise KeyError(key)
        cur = cur[part]
    return cur


def render(text: str, facts) -> str:
    def sub(m: re.Match) -> str:
        val = lookup(facts, m.group(1))
        if not isinstance(val, int):
            raise ValueError(f"fact:{m.group(1)} = {val!r}, ожидалось целое")
        return f"<!-- fact:{m.group(1)} -->{val}"
    return ANCHOR.sub(sub, text)


def anchor_without_number(text: str) -> list[str]:
    out = []
    for m in ANCHOR_ANY.finditer(text):
        tail = text[m.end():m.end() + 16].lstrip()
        if not tail[:1].isdigit():
            out.append(m.group(1))
    return out


def anchor_orphans() -> list[str]:
    """Файлы с якорями, которые `sync` НЕ обновляет.

    ДЕФЕКТ #246: `docs/PROJECT_SPECIFICATION.md` и `docs/README.md` содержали
    якоря `<!-- fact:registry_targets -->`, но их не было в SURFACES — число
    выглядело синхронизированным и молча устаревало. Якорь, который никто не
    переписывает, опаснее отсутствия якоря.
    """
    out = []
    for pat in ("*.md", "*.html", "*.svg"):
        for f in ROOT.rglob(pat):
            if any(part in (".venv", ".git", "zig-cache", "zig-out", "node_modules")
                   for part in f.parts):
                continue
            # ОКНО №6: `dist-release/` — ГЕНЕРИРУЕМЫЕ архивы релиза (gitignored),
            # а не источник утверждений: в чистом клоне каталога нет, и проверка
            # объявляла «сирот» только на машине, где архив уже распакован.
            if f.relative_to(ROOT).as_posix().startswith("dist-release/"):
                continue
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            # Примеры синтаксиса в код-спанах — не якоря (дефект #247).
            if ("<!-- fact:" in _strip_code(text)
                    and f.relative_to(ROOT).as_posix() not in SURFACES):
                out.append(f.relative_to(ROOT).as_posix())
    return sorted(out)


def _strip_code(text: str) -> str:
    """Убрать код-спаны и блоки: там якоря — ПРИМЕР синтаксиса, не данные.

    ДЕФЕКТ #247: `docs/RELEASE_NOTES_v2.5.1.md` документирует формат
    `<!-- fact:key -->N`. Проверка считала это якорем без числа и
    объявляла файл сломанным. Пример в обратных кавычках — не утверждение
    о факте.
    """
    text = re.sub(r"```.*?```", lambda m: "\n" * m.group(0).count("\n"),
                  text, flags=re.S)
    return re.sub(r"`[^`\n]*`", "", text)


def check() -> int:
    if not FACTS.exists():
        print(f"[FAIL] нет {FACTS} — запустите make sync")
        return 1
    facts = json.loads(FACTS.read_text(encoding="utf-8"))
    try:
        live = collect()
    except ValueError as e:
        print(f"[FAIL] {e}")
        return 1
    bad = 0
    orphans = anchor_orphans()
    if orphans:
        print(f"[FAIL] якоря в файлах вне SURFACES (их никто не обновляет): {orphans}")
        bad += 1
    if facts != live:
        print("[FAIL] docs/facts.json устарел — запустите make sync")
        for k in sorted(set(facts) | set(live)):
            if facts.get(k) != live.get(k):
                print(f"  {k}: facts={facts.get(k)!r} live={live.get(k)!r}")
        bad += 1
    for rel in SURFACES:
        p = ROOT / rel
        if not p.exists():
            continue
        text = _strip_code(p.read_text(encoding="utf-8"))
        for key in ANCHOR_ANY.findall(text):
            try:
                lookup(facts, key)
            except KeyError:
                print(f"[FAIL] {rel}: неизвестный якорь fact:{key}")
                bad += 1
        for key in anchor_without_number(text):
            print(f"[FAIL] {rel}: якорь fact:{key} без числа")
            bad += 1
        for m in ANCHOR.finditer(text):
            key, got = m.group(1), int(m.group(2))
            exp = lookup(facts, key)
            if got != exp:
                print(f"[FAIL] {rel}: fact:{key} = {got}, факт {exp}")
                bad += 1
    if bad:
        print(f"\n[FAIL] расхождений: {bad}")
        return 1
    print("[OK] facts.json и все якоря совпадают с фактами")
    return 0


def write() -> int:
    try:
        facts = collect()
    except (SystemExit, ValueError) as e:
        print(f"[FAIL] {e}")
        return 1
    FACTS.write_text(json.dumps(facts, ensure_ascii=False, indent=1) + "\n",
                     encoding="utf-8")
    changed = 0
    for rel in SURFACES:
        p = ROOT / rel
        if not p.exists():
            continue
        text = p.read_text(encoding="utf-8")
        try:
            new = render(text, facts)
        except ValueError as e:
            print(f"[FAIL] {rel}: {e}")
            return 1
        if new != text:
            tmp = p.with_suffix(p.suffix + ".tmp")
            tmp.write_text(new, encoding="utf-8")
            tmp.replace(p)
            changed += 1
            print(f"  updated {rel}")
    print(f"[OK] facts.json обновлён; файлов изменено: {changed}")
    return 0


def selftest() -> int:
    facts = {"check_targets": 128, "quixbugs": {"explored": 7}}
    clean = "x <!-- fact:check_targets -->128 y"
    stale = "x <!-- fact:check_targets -->125 y"
    hist = "| **125** | дефект: историческая запись |"
    bad = 0
    if render(clean, facts) != clean:
        print("[FAIL] selftest: чистый якорь изменён")
        bad += 1
    if render(clean, facts) != render(render(clean, facts), facts):
        print("[FAIL] selftest: рендер не идемпотентен")
        bad += 1
    if render(stale, facts) == stale:
        print("[FAIL] selftest: устаревший якорь не обновлён")
        bad += 1
    try:
        validate_facts({"anchors": None})
    except ValueError:
        pass
    else:
        print("[FAIL] selftest: None не отвергнут")
        bad += 1
    if anchor_without_number("x <!-- fact:anchors -->None") != ["anchors"]:
        print("[FAIL] selftest: якорь без числа не пойман")
        bad += 1
    if render(hist, facts) != hist:
        print("[FAIL] selftest: история задета")
        bad += 1
    try:
        lookup(facts, "missing.key")
    except KeyError:
        pass
    else:
        print("[FAIL] selftest: неизвестный ключ не отвергнут")
        bad += 1
    # ДЕФЕКТ #246: якорь вне SURFACES молча устаревает. Доказываем, что
    # проверка сирот СПОСОБНА упасть: временный файл с якорем обязан попасть
    # в список, после удаления — исчезнуть.
    probe = ROOT / "docs" / ".anchor_orphan_probe.md"
    try:
        probe.write_text("x <!-- fact:check_targets -->128\n", encoding="utf-8")
        if "docs/.anchor_orphan_probe.md" not in anchor_orphans():
            print("[FAIL] selftest: сирота с якорем не найдена")
            bad += 1
    finally:
        probe.unlink(missing_ok=True)
    if "docs/.anchor_orphan_probe.md" in anchor_orphans():
        print("[FAIL] selftest: сирота не удалена")
        bad += 1


    print(f"[{'OK' if bad == 0 else 'FAIL'}] sync_state selftest: ошибок {bad}")
    return 0 if bad == 0 else 1


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if "--selftest" in args:
        return selftest()
    if "--check" in args:
        return check()
    if "--write" in args:
        return write()
    print("usage: tools/sync_state.py [--write|--check|--selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
