#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""Утренний дайджест ночных контуров: одна страница вместо четырёх прогонов.

ЗАЧЕМ. Ночью работают четыре независимых контура: полный `tools/ci.sh` (без `--fast`),
ночной охотник (4 шарда), внешний аудит на чужом Go-корпусе и обычный CI. Утром нужно
не «почитать четыре прогона», а увидеть ОДНУ таблицу: что шло, чем кончилось, сколько
находок и каких уровней.

ЧЕСТНОСТЬ. Дайджест НЕ классифицирует находки. Он печатает числа из артефактов ночи
(сумма `report.json` по шардам) и прямые ссылки на прогоны; триаж остаётся человеческим
шагом, потому что `CONFIRMED` ещё не значит «репортабельно».

Запуск:  python3 tools/morning_digest.py [--out digest.md] [--repo owner/name]
         python3 tools/morning_digest.py --selftest
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys

WORKFLOWS = [
    ("полный контур (ci.sh, без --fast)", "nightly-full-contour.yml"),
    ("ночной охотник (4 шарда)", "nightly-hunter.yml"),
    ("внешний аудит (чужой Go-корпус)", "external-audit.yml"),
    ("KERN CI (push)", "ci.yml"),
]

MARK = {"success": "✅ success", "failure": "❌ failure", "cancelled": "◻️ cancelled"}

# ИЗМЕРЕНО 2026-12-01: ночное окно — 02:47 (полный контур) … 06:17 (дайджест), то есть
# ~3.5 ч. Порог 10 ч означает «этот прогон точно НЕ из сегодняшней ночи» и при этом
# прощает планировщику задержку в несколько часов (cron у GitHub — best-effort).
STALE_HOURS = 10

HONEST = ("`CONFIRMED` — это ещё НЕ трофей: трофей требует публичного API и отсутствия "
          "предусловия вызывающего. `DEGENERATE_INPUT` — падение физически воспроизведено, "
          "но параметр-делитель равен нулю и гарда на аргумент в файле нет (репорта не "
          "будет). `suppressed` — то же, но неподтверждённое, поэтому в список не попадает "
          "вовсе.")


def render(day: str, rows: list, counts: dict, dispatched: list | None = None) -> str:
    """Markdown дайджеста. `rows` = [(контур, вердикт, sha, когда-со-ссылкой, часы-возраста)]."""
    def cell(k: str) -> str:
        return str(int(counts.get(k, 0) or 0))

    out = ["Ночной дайджест **%s** (UTC). Числа — из артефактов прогонов, не из "
           "пересказа." % day, ""]
    out += ["| Контур | Вердикт | Коммит | Когда |", "|---|---|---|---|"]
    stale = []
    for row in rows:
        label, verdict, sha, when = row[:4]
        age = row[4] if len(row) > 4 and row[4] is not None else None
        mark = MARK.get(verdict, verdict)
        # ИЗМЕРЕНО 2026-12-01: GitHub cron — best-effort, и ночью 02:47/03:17/05:17
        # НЕ ЗАПУСТИЛОСЬ НИ ОДНОГО прогона. Дайджест без возраста показывал бы
        # вчерашний ✅ как сегодняшний — то есть врал бы ровно тем способом, от
        # которого проект и защищается. Поэтому старый прогон подписан явно.
        if age is not None and age > STALE_HOURS:
            mark += " · ⚠️ старше %d ч — ночью не запускался?" % int(age)
            stale.append(label)
        out.append("| %s | %s | `%s` | %s |" % (label, mark, sha, when))
    out += ["", "## Ночной охотник: находки по уровням", "",
            "| CONFIRMED | RUNTIME_CONFIRMED | DEGENERATE_INPUT | SMT_CANDIDATE | suppressed |",
            "|---|---|---|---|---|",
            "| %s | %s | %s | %s | %s |" % (cell("CONFIRMED"), cell("RUNTIME_CONFIRMED"),
                                            cell("DEGENERATE_INPUT"), cell("SMT_CANDIDATE"),
                                            cell("suppressed (caller contract)")),
            "", HONEST, ""]
    if stale:
        out += ["> ⚠️ **Нет свежего прогона (моложе %d ч):** %s. Планировщик GitHub —\n"
                "> best-effort (в проекте уже измерено: одиночный cron пропускался целиком).\n"
                "> Числа охотника ниже относятся к САМОМУ СВЕЖЕМУ прогону, а не обязательно\n"
                "> к сегодняшнему." % (STALE_HOURS, ", ".join("`%s`" % s for s in stale)), ""]
    if dispatched:
        out += ["> 🔁 **Дослано этим дайджестом:** %s — планировщик GitHub пропустил окно,\n"
                "> и ждать следующей ночи значило бы потерять сутки проверки."
                % ", ".join("`%s`" % d for d in dispatched), ""]
    out += ["Что смотреть утром: Issue с меткой `nightly-trophy` (если ночь дала CONFIRMED), "
            "Issue с меткой `nightly-full` (если полный контур красный), и ссылки на прогоны "
            "выше."]
    return "\n".join(out) + "\n"


def _gh(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True)


def _api(path: str) -> dict:
    r = _gh("api", path)
    if r.returncode != 0:
        return {}
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {}


def last_run(repo: str, wf: str):
    """Последний прогон workflow (None, если его ещё не запускали)."""
    d = _api("repos/%s/actions/workflows/%s/runs?per_page=1" % (repo, wf))
    runs = d.get("workflow_runs") or []
    if not runs:
        return None
    r = runs[0]
    when = r.get("created_at") or ""
    age = None
    if when:
        try:
            t = datetime.datetime.strptime(when, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=datetime.timezone.utc)
            age = (datetime.datetime.now(datetime.timezone.utc) - t).total_seconds() / 3600.0
        except ValueError:
            age = None
    return {"id": r.get("id"), "verdict": r.get("conclusion") or r.get("status") or "?",
            "when": when[:16].replace("T", " "), "age": age,
            "sha": (r.get("head_sha") or "")[:8], "url": r.get("html_url") or ""}


def hunter_counts(repo: str, run_id: int, workdir: str) -> dict:
    """Сумма `counts` по всем `report.json` из артефактов шардов.

    ИЗМЕРЕНО (ночь 2026-11-30): шарды пишут НЕЗАВИСИМЫЕ отчёты, поэтому сумма по
    артефактам — единственный честный источник ночных чисел: из Issue их не восстановить,
    туда попадают только срочные трофеи.
    """
    counts: dict = {}
    arts = _api("repos/%s/actions/runs/%s/artifacts" % (repo, run_id))
    for a in arts.get("artifacts") or []:
        name = a.get("name") or ""
        if not name.startswith("nightly-hunter"):
            continue
        _gh("run", "download", str(run_id), "-n", name, "-R", repo,
            "-D", os.path.join(workdir, name))
    for root, _dirs, files in os.walk(workdir):
        for f in files:
            if f != "report.json":
                continue
            try:
                d = json.load(open(os.path.join(root, f), encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for k, v in (d.get("counts") or {}).items():
                counts[k] = counts.get(k, 0) + int(v or 0)
            key = "suppressed (caller contract)"
            counts[key] = counts.get(key, 0) + int(d.get("suppressed_caller_contract") or 0)
    return counts


def build(repo: str, workdir: str, day: str = "", dispatch_missing: bool = False) -> str:
    day = day or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    rows, hunter, stale_wf = [], None, []
    for label, wf in WORKFLOWS:
        r = last_run(repo, wf)
        if r is None:
            rows.append((label, "нет прогонов", "—", "—", None))
            stale_wf.append((label, wf))
            continue
        rows.append((label, r["verdict"], r["sha"], "[%s](%s)" % (r["when"], r["url"]),
                     r.get("age")))
        if wf == "nightly-hunter.yml":
            hunter = r
        if r.get("age") is not None and r["age"] > STALE_HOURS:
            stale_wf.append((label, wf))
    dispatched = _dispatch(repo, stale_wf) if dispatch_missing else []
    counts = hunter_counts(repo, hunter["id"], workdir) if hunter else {}
    return render(day, rows, counts, dispatched)


# Досылаем ТОЛЬКО ночные контуры: CI и внешний аудит запускаются по своим поводам,
# и «дослать» их значило бы придумать прогон, которого не требовалось.
DISPATCHABLE = {"nightly-full-contour.yml", "nightly-hunter.yml"}


def _dispatch(repo: str, stale: list) -> list:
    sent = []
    for label, wf in stale:
        if wf not in DISPATCHABLE:
            continue
        r = _gh("workflow", "run", wf, "-R", repo)
        if r.returncode == 0:
            sent.append(label)
        else:
            print("[!] не удалось дослать %s: %s" % (wf, (r.stderr or "")[:120]))
    return sent




def selftest() -> int:
    """Две точки: полный набор полей и «пустая ночь». Форматирование — это контракт
    артефакта, поэтому оно проверяется, а не полагается на глаза."""
    bad = 0
    rows = [("полный контур (ci.sh, без --fast)", "success", "abc12345",
             "[2026-12-01 02:47](https://x/1)", 3.5),
            ("ночной охотник (4 шарда)", "failure", "abc12345", "[…](https://x/2)", 2.0),
            ("внешний аудит (чужой Go-корпус)", "нет прогонов", "—", "—", None),
            ("старый контур", "success", "abc12345", "[…](https://x/3)", 40.0)]
    counts = {"CONFIRMED": 2, "DEGENERATE_INPUT": 3, "SMT_CANDIDATE": 7,
              "suppressed (caller contract)": 4}
    md = render("2026-12-01", rows, counts)
    ok = ("✅ success" in md and "❌ failure" in md and "нет прогонов" in md
          and "| 2 | 0 | 3 | 7 | 4 |" in md and "НЕ трофей" in md)
    print("[%s] дайджест: вердикты, нули и честная оговорка" % ("OK" if ok else "FAIL"))
    bad += 0 if ok else 1

    # 3-я точка: прогон старше суток ОБЯЗАН быть подписан, иначе вчерашний ✅ читается
    # как сегодняшний (именно это случилось утром 2026-12-01: cron не сработал).
    ok = ("старше 40 ч" in md and "Нет свежего прогона" in md
          and "старше 3 ч" not in md)
    print("[%s] дайджест: старый прогон подписан, свежий — нет" % ("OK" if ok else "FAIL"))
    bad += 0 if ok else 1

    # 4-я точка: досланный прогон обязан быть назван в артефакте, иначе «кто-то
    # запустил» выглядит как «само сработало».
    sent = render("2026-12-01", [("x", "нет прогонов", "—", "—", None)], {},
                  dispatched=["ночной охотник (4 шарда)"])
    ok = "Дослано этим дайджестом" in sent and "ночной охотник" in sent
    print("[%s] дайджест: досланный прогон назван" % ("OK" if ok else "FAIL"))
    bad += 0 if ok else 1

    empty = render("2026-12-01", [("x", "нет прогонов", "—", "—", None)], {})
    ok = "| 0 | 0 | 0 | 0 | 0 |" in empty
    print("[%s] дайджест: пустая ночь даёт нули, а не пустоту" % ("OK" if ok else "FAIL"))
    bad += 0 if ok else 1
    print("[MORNING-DIGEST-SELFTEST] точек 4 | провалов: %d" % bad)
    return 0 if bad == 0 else 1


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description="Утренний дайджест ночных контуров (KERN)")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "newmathphys/kern"))
    ap.add_argument("--workdir", default="merged")
    ap.add_argument("--out", default="")
    ap.add_argument("--dispatch-missing", action="store_true",
                    help="дослать ночной контур, если планировщик пропустил окно")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    os.makedirs(a.workdir, exist_ok=True)
    md = build(a.repo, a.workdir, dispatch_missing=a.dispatch_missing)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(md)
    sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
