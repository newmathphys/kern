#!/usr/bin/env python3
"""ИНДЕКС ДОКАЗАТЕЛЬСТВ: для каждой цели — трасса происхождения, собранная из данных.

ЗАЧЕМ. До сих пор «доказательства» лежали папкой: 149 файлов в `docs/evidence/`, 270
can-fail кейсов, реестр целей, контракт и `facts.json`. Связь между ними держалась на
соглашении («этот лог относится к этой цели»), а соглашение не проверяется. Индекс делает
связь МАШИННОЙ и проверяемой.

ЧТО СТРОИТСЯ ДЛЯ КАЖДОЙ ЦЕЛИ (ни одной выдуманной связи):

    spec      -> contract.json: раздел, где цель описана (генерируется, не пишется)
    cases     -> registry.CASE_TARGET: can-fail кейсы, доказывающие, что цель УМЕЕТ падать
    witness   -> сами имена кейсов (саботаж + ожидание отказа = свидетельство)
    evidence  -> файлы docs/evidence/, чьё имя содержит имя цели (иначе "none")
    status    -> ВЫЧИСЛЯЕТСЯ: guarded / unguarded / not_a_check
                 (статус НЕ хранится отдельно — иначе он разъедется с данными)

ПРАВИЛА, КОТОРЫЕ ЗДЕСЬ СОБЛЮДАЮТСЯ:
  * второго ручного реестра нет: всё выводится из registry.py, contract.json, canfail;
  * связи не живут только в markdown: структурный источник — `index.json`, `index.md` — рендер;
  * статус не дублируется: он функция от данных и пересчитывается каждый раз;
  * индекс проверяем: `--check` сравнивает с деревом и падает при дрейфе, а `--strict`
    дополнительно требует, чтобы НИ ОДНА проверочная цель не была без кейса.

ЗАПУСК:  python3 tools/gen_evidence_index.py [--check] [--strict]
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_JSON = ROOT / "docs" / "evidence" / "index.json"
OUT_MD = ROOT / "docs" / "evidence" / "index.md"
SCHEMA = "kern.evidence-index/1"

# Цель -> префикс имени файла-свидетельства. Не «догадка»: имя цели в snake_case,
# как его пишут в именах логов (`xray_precision.log`, `canfail_*.log`).
def _evidence_by_target(names: list, target: str) -> list:
    key = target.replace("-", "_")
    stem = key.split("_")[0]
    hits = [n for n in names if key in n or (len(stem) > 4 and stem in n)]
    return sorted(hits)


def _load_registry():
    sys.path.insert(0, str(ROOT / "tools"))
    import registry  # noqa: WPS433 — данные, а не копия данных
    return (getattr(registry, "CLASS", {}) or {},
            getattr(registry, "CASE_TARGET", {}) or {})


def collect() -> dict:
    facts = json.loads((ROOT / "docs" / "facts.json").read_text(encoding="utf-8"))
    contract_path = ROOT / "docs" / "contract.json"
    contract = (json.loads(contract_path.read_text(encoding="utf-8"))
                if contract_path.is_file() else {})
    class_map, case_target = _load_registry()
    # ТОЛЬКО СУЩЕСТВУЮЩИЕ ЦЕЛИ. ИЗМЕРЕНО: в CLASS есть ключ `kern`, которого нет в
    # Makefile (о нём же предупреждает комментарий #356). Считать его «целью без
    # кейса» было бы неправдой: цели нет вовсе. Такие ключи выносим отдельно.
    make_text = (ROOT / "Makefile").read_text(encoding="utf-8", errors="replace")
    real_targets = set(re.findall(r"^([A-Za-z0-9_.-]+):", make_text, re.M))
    stale = sorted(k for k in class_map if k not in real_targets)
    class_map = {k: v for k, v in class_map.items() if k in real_targets}
    ev_names = sorted(p.name for p in (ROOT / "docs" / "evidence").iterdir()
                      if p.is_file())
    # обратная карта: цель -> кейсы (источник — регистрация кейсов, не текст)
    cases_by_target: dict = {}
    for case, target in case_target.items():
        cases_by_target.setdefault(str(target), []).append(str(case))

    targets = []
    for target in sorted(class_map):
        kind = class_map[target]
        cases = sorted(cases_by_target.get(target, []))
        ev = _evidence_by_target(ev_names, target)
        if kind == "CHECK":
            status = "guarded" if cases else "unguarded"
        else:
            status = "not_a_check"
        targets.append({
            "target": target,
            "class": kind,
            "spec": "docs/CONTRACT.md#4-goals-and-their-classification" if contract else "",
            "cases": cases,
            "witness": cases[:3],
            "evidence": ev,
            "status": status,
        })
    unguarded = [t["target"] for t in targets if t["status"] == "unguarded"]
    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generator": "tools/gen_evidence_index.py",
        "sources": {
            "registry": "tools/registry.py",
            "contract": "docs/contract.json",
            "facts": "docs/facts.json",
            "evidence_dir": "docs/evidence/",
        },
        "counts": {
            "targets": len(targets),
            "check_targets": sum(1 for t in targets if t["class"] == "CHECK"),
            "guarded": sum(1 for t in targets if t["status"] == "guarded"),
            "unguarded": len(unguarded),
            "with_evidence": sum(1 for t in targets if t["evidence"]),
            "evidence_files": len(ev_names),
            "canfail_cases": facts.get("canfail_cases"),
            "cases_linked": sum(len(t["cases"]) for t in targets),
            "stale_class_entries": len(stale),
        },
        "unguarded_targets": unguarded,
        "stale_class_entries": stale,
        "targets": targets,
    }

_MD_HEAD = """# Evidence index (GENERATED, do not edit)

Generated by `{gen}` at {when}. Structural source: `docs/evidence/index.json`; this file is
its render. Every link below is derived from `tools/registry.py` (goal classes and can-fail
cases), `docs/contract.json` and the files in this directory — no link is written by hand.

## Summary

| Measure | Value |
|---|--:|
| goals | {targets} |
| of them CHECK (must be able to fail) | {checks} |
| guarded by a can-fail case | {guarded} |
| **unguarded CHECK goals** | **{unguarded}** |
| goals with an evidence file | {with_ev} |
| evidence files in this directory | {ev_files} |
| can-fail cases linked to goals | {cases} |

`status` is computed, never stored: `guarded` = CHECK goal with at least one can-fail case,
`unguarded` = CHECK goal with none, `not_a_check` = MEASURE/BUILD/META/EXTERNAL.

## Trace per goal

| Goal | Class | Status | Spec | Can-fail case(s) | Evidence |
|---|---|---|---|---|---|
{rows}

A dash means **no link exists in the data**, and the index says so instead of inventing one:
that is the difference between a traceable claim and a pretty table.
"""


def _render(d: dict) -> str:
    NL = chr(10)
    rows = []
    for t in d["targets"]:
        cases = ", ".join("`%s`" % c for c in t["cases"][:3]) or "—"
        ev = ", ".join("`%s`" % e for e in t["evidence"][:2]) or "—"
        status = t["status"] if t["status"] != "unguarded" else "**unguarded**"
        rows.append("| `%s` | %s | %s | %s | %s | %s |"
                    % (t["target"], t["class"], status,
                       "contract §4" if t["spec"] else "—", cases, ev))
    c = d["counts"]
    return _MD_HEAD.format(gen=d["generator"], when=d["generated_at"],
                           targets=c["targets"], checks=c["check_targets"],
                           guarded=c["guarded"], unguarded=c["unguarded"],
                           with_ev=c["with_evidence"], ev_files=c["evidence_files"],
                           cases=c["cases_linked"], rows=NL.join(rows) or "| — | — | — | — | — | — |")


_VOLATILE = re.compile(r"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def main(argv: list[str]) -> int:
    strict = "--strict" in argv
    check = "--check" in argv
    d = collect()
    files = {
        "docs/evidence/index.json": json.dumps(d, ensure_ascii=False, indent=1) + chr(10),
        "docs/evidence/index.md": _render(d),
    }
    if check:
        bad = [n for n, body in files.items()
               if not (ROOT / n).is_file()
               or _VOLATILE.sub("<t>", (ROOT / n).read_text(encoding="utf-8"))
               != _VOLATILE.sub("<t>", body)]
        if bad:
            print("[FAIL] индекс доказательств разошёлся с деревом: %s — выполните "
                  "`make evidence-index`" % ", ".join(bad))
            return 1
        if strict and d["counts"]["unguarded"]:
            print("[FAIL] цели без can-fail кейса: %s" % ", ".join(d["unguarded_targets"][:12]))
            return 1
        print("[OK] индекс доказательств соответствует дереву: целей %d, guarded %d, "
              "unguarded %d" % (d["counts"]["targets"], d["counts"]["guarded"],
                                d["counts"]["unguarded"]))
        return 0
    for name, body in files.items():
        (ROOT / name).write_text(body, encoding="utf-8")
    c = d["counts"]
    print("[OK] индекс доказательств: целей %d (CHECK %d, guarded %d, unguarded %d), "
          "кейсов связано %d, файлов evidence %d"
          % (c["targets"], c["check_targets"], c["guarded"], c["unguarded"],
             c["cases_linked"], c["evidence_files"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
