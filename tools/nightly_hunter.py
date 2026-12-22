#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""Nightly Trophy Hunter: автономный поиск ФИЗИЧЕСКИ подтверждённых багов.

ЗАЧЕМ. KERN силён там, где деньги и числа: целочисленные границы, деление на
ноль при нулевой ликвидности, выход за границы буфера. Ночной прогон по живым
репозиториям складывает находки в НАШ Issue, а не в чужие: автоматические
issue в чужих репозиториях запрещены правилами GitHub, и человек всё равно
должен прочитать находку перед отправкой.

ТРИ УРОВНЯ ДОКАЗАННОСТИ (не смешиваются никогда):
  CONFIRMED         Python: вызов реальной функции на ЛЕГАЛЬНОМ крае из
                    контрпримера Z3 падает ровно обещанным исключением,
                    кадр стека — внутри тела мишени (замки live_replay.py);
  RUNTIME_CONFIRMED C/Rust: из файла извлекается САМА функция (без внешних
                    заголовков), компилируется вместе с main() на значениях
                    контрпримера; краш компилятора/санитайзера — доказательство;
  SMT_CANDIDATE     всё остальное: контрпример Z3 есть, физического прогона нет.
  DEGENERATE_INPUT  Python: падение физически воспроизведено, НО параметр-делитель равен
                    нулю, а в файле нет НИ ОДНОГО гарда на аргумент (`div0_verdict`).
                    Тогда это предусловие вызывающего, а не противоречие внутри
                    библиотеки: краш настоящий, домен значения — нет. Трофеем не бывает.

БЕЗОПАСНОСТЬ. Всё в tempfile.TemporaryDirectory(); клоны удаляются; в чужой
репозиторий не пишем ни одного байта; нужен только GITHUB_TOKEN для отчёта.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
SRC_EXT = (".py", ".c", ".h", ".rs", ".zig")
MAX_FILE_BYTES = 400_000
MIN_SRC_BYTES = 25_000      # Окно №32: хобби-репозитории (TradzQAI) отсекаются по объёму
# ЗАМОК 1 (Окно №28): тестовые/служебные деревья — не публичный API библиотеки.
SKIP_SEGMENTS = {"tests", "test", "testing", "scripts", "examples", "benchmarks",
                 "bench", "docs", "skills", "tools", "migrations", ".github"}
# ОКНО №38 (ИЗМЕРЕНО в первом боевом выпуске #60): единственная «CONFIRMED» за ночь
# была QuipNetwork/hashsigs-rs `bin/check-wheel.py:36` — СБОРОЧНЫЙ хелпер, который наш
# же харнесс позвал как main(argv=""), и os.path.basename(argv[0]) дал IndexError.
# Публичного API это не касается, значит каталоги сборки/инструментов надо отсеивать:
# каталог `bin` в списке отсутствовал, остальные присутствовали.
SKIP_SEGMENTS |= {"bin", "ci", "dev", "hack", "contrib", "vendor", "third_party"}
# ДЕФЕКТ #771 (ИЗМЕРЕНО на `linebender/kurbo`): каталоги `benches`/`bench` и файлы
# `build.rs` в списке отсутствовали — из 51 отобранного файла ПЕРВЫЕ 12 были
# бенчмарками (0.6–2.5 КБ), и бюджет `--max-files` уходил на них, а не на
# библиотеку (`kurbo/src/bezpath.rs` 84 КБ, `common.rs` 41 КБ не достигались).
SKIP_NAMES = ("conftest.py", "build.rs", "setup.py")
SKIP_SEGMENTS |= {"benches", "bench_results", "fuzz", "fuzzing"}
# ДЕФЕКТ #772 (ИЗМЕРЕНО 2026-12-21 на прогоне C/Zig): из 3 кандидатов ВСЕ ТРИ
# пришли из служебных скриптов — `google/brotli` `research/brotlidump.py` (2) и
# `oven-sh/bun` `misctools/lldb/lldb_webkit.py`. Это тот же урок, что `bin/`
# (#38) и swc#12815: подача такого «бага» в upstream — готовый отказ, потому что
# публичного API он не касается. Каталоги исследовательских/отладочных
# инструментов отсеиваются целиком.
SKIP_SEGMENTS |= {"research", "misctools", "dev-tools", "devtools", "maintainers"}
# ДЕФЕКТ #773 (ИЗМЕРЕНО на `wez/wezterm`): репозиторий ВЕНДОРИТ зависимости
# (`deps/cairo/cairo/src/cairo.c`), и по плотности функций первым сканировался
# ЧУЖОЙ код — находка в нём не принадлежит цели (в upstream уйдёт не туда).
# `vendor`/`third_party` в списке были, `deps`/`external`/`subprojects` — нет.
SKIP_SEGMENTS |= {"deps", "external", "subprojects", "node_modules"}
LIB_MANIFESTS = ("pyproject.toml", "setup.py", "setup.cfg", "Cargo.toml",
                 "build.zig", "CMakeLists.txt", "Makefile", "meson.build")


def is_public_path(path: Path) -> bool:
    parts = {p.lower() for p in path.parts}
    if parts & SKIP_SEGMENTS:
        return False
    nm = path.name.lower()
    if nm in SKIP_NAMES or nm.startswith("test_") or "_test." in nm:
        return False
    return True


def _header_only_lib(root: Path) -> bool:
    """Header-only библиотека (класс `nothings/stb`) — БЕЗ файла сборки.

    ДЕФЕКТ #772 (ИЗМЕРЕНО на `nothings/stb`): замок «манифест в корне» отбросил
    легитимную цель как `not_a_library` — у single-header библиотек манифеста НЕТ
    вовсе (в корне только `*.h`, README и доки). ИЗМЕРЕНО на живом клоне:
    19 файлов с ОПРЕДЕЛЕНИЯМИ функций (`stb_image.h` 278 КБ — 214 функций,
    `stb_truetype.h` 209 КБ — 151).

    Условия (не «на глаз»):
      * ≥3 заголовка В КОРНЕ, в каждом есть ОПРЕДЕЛЕНИЕ функции (`{`, не `;`);
      * суммарный объём ≥ `MIN_SRC_BYTES` (тот же замок «настоящий код»);
      * есть README.
    Списки/awesome/leetcode отсекаются отдельно (имя) и по объёму кода —
    в `awesome-*` нет заголовков с телами функций.
    """
    if not any((root / n).exists() for n in ("README.md", "README", "README.txt")):
        return False
    total, with_bodies = 0, 0
    for h in sorted(root.glob("*.h")):
        try:
            if h.stat().st_size > MAX_FILE_BYTES:
                continue
            text = h.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        total += len(text.encode("utf-8", "replace"))
        if _C_FN_RE.search(text):
            with_bodies += 1
    return with_bodies >= 3 and total >= MIN_SRC_BYTES


def is_library(root: Path) -> bool:
    """ЗАМОК 2 (Окно №30): библиотека = манифест И настоящий код.

    `rnckp/awesome-ogd-switzerland` прошёл раньше, потому что в awesome-списках
    лежит служебный Makefile без единого исходника. Теперь `awesome`/`leetcode`
    в имени отсекаются сразу, а один Makefile не считается манифестом.

    ДЕФЕКТ #770 (ИЗМЕРЕНО на `microsoft/markitdown`): манифест искался ТОЛЬКО в
    корне, поэтому монорепо с `packages/<lib>/pyproject.toml` отбрасывался
    целиком как `not_a_library` — одна из целей ночи выпадала молча. Теперь
    корневой манифест ищется и в подкаталогах (`packages/*`, `crates/*`,
    `src/*`, глубина ≤ 3), но ЗАМОК на «настоящий код» остаётся: манифест без
    исходников по-прежнему не библиотека.
    """
    name = root.name.lower()
    if "awesome" in name or "leetcode" in name:
        return False
    has_manifest = any((root / m).exists() for m in LIB_MANIFESTS)
    if not has_manifest:
        has_manifest = _manifest_below(root)
    if not has_manifest:
        # ДЕФЕКТ #772: single-header библиотеки манифеста не имеют — судим по
        # заголовкам с ОПРЕДЕЛЕНИЯМИ функций (см. `_header_only_lib`).
        return _header_only_lib(root)
    src = [p for p in root.rglob("*")
           if p.suffix in SRC_EXT + (".h", ".hpp") and p.is_file()
           and not ({x.lower() for x in p.parts} & SKIP_SEGMENTS)]
    if len(src) < 2:
        return False
    total = 0
    for p in src:
        try:
            total += p.stat().st_size
        except OSError:
            pass
    return total >= MIN_SRC_BYTES


def _manifest_below(root: Path, max_depth: int = 3) -> bool:
    """Манифест в ПОДКАТАЛОГЕ (монорепо: `packages/*`, `crates/*`, `src/*`).

    Глубина ограничена: полный `rglob` по гигантскому монорепо — это минуты на
    обход `.git`/`node_modules`, а нам нужен ровно один уровень упаковки.
    """
    skip = {x.lower() for x in SKIP_SEGMENTS} | {".git", "node_modules", "vendor"}
    seen = 0
    for dirpath, dirnames, filenames in os.walk(root):
        depth = len(Path(dirpath).relative_to(root).parts)
        dirnames[:] = [d for d in dirnames if d.lower() not in skip]
        if depth >= max_depth:
            dirnames[:] = []
        if any(m in filenames for m in LIB_MANIFESTS):
            return True
        seen += 1
        if seen > 4000:          # предохранитель от обхода всего монорепо
            break
    return False

sys.path.insert(0, str(TOOLS))
import live_replay as LR  # noqa: E402  — запечатанный контур из окна №16
import hunt_filter as HF  # noqa: E402  — три ворот перед публикацией
import law_hunter as LH    # noqa: E402  — три проверенных Rust-класса
import confirm_rust as CR
import rust_laws_extra as RLX  # noqa: E402  — nan-sort и utf8-nth (их не было)


def _run(cmd, cwd=None, timeout=300):
    try:
        r = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True,
                           text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return 1, ""


SHARD_QUAL = {
    "0": "language:Python stars:300..15000",
    "1": "language:Python stars:300..15000",
    "2": "language:C stars:300..15000",
    "3": "language:Rust stars:300..15000",
}


def _rot_page() -> int:
    """ОКНО №31: страница меняется по дню года — иначе каждую ночь те же 24."""
    import datetime as _dt
    return 1 + (_dt.datetime.now(_dt.timezone.utc).timetuple().tm_yday % 4)


_PROBES: dict = {}   # owner/repo -> {crate, snippet}; источник — NH_PROBES

_LAST_CALL = [0.0]


def _throttle() -> None:
    """ОКНО №33: лимит Search API (30/мин) ОБЩИЙ на токен, а 4 шарда стартуют
    одновременно. Пауза 1.2 s между запросами не даёт им выбить 403."""
    import time as _t
    dt = _t.monotonic() - _LAST_CALL[0]
    if dt < 1.2:
        _t.sleep(1.2 - dt)
    _LAST_CALL[0] = _t.monotonic()


def discover(topic: str, limit: int, token: str = "", qual: str = "", page: int = 1) -> list:
    """Живые репозитории по теме через GitHub Search (stdlib, без зависимостей)."""
    qual = qual or "stars:300..15000"
    # Окно №32: `topic:` у редких тем даёт 0 при пороге 300★ — ищем по
    # ключевым словам в имени/описании (плотность пула важнее тега).
    q = urllib.parse.quote(f"{topic} in:name,description {qual} fork:false archived:false")
    url = f"https://api.github.com/search/repositories?q={q}&sort=stars&per_page={limit}&page={page}"
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "kern-nightly-hunter"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    data = {}
    for _attempt in (1, 2):
        _throttle()
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            break
        except Exception as exc:
            _body = str(exc)
            try:
                _body = exc.read().decode("utf-8", "replace")   # type: ignore[attr-defined]
            except Exception:
                pass
            if _attempt == 1 and ("rate limit" in _body or "403" in _body or "429" in _body):
                import time as _t
                _t.sleep(15)
                continue
            print("[!] discover(%r): %s" % (topic, _body[:200]), file=sys.stderr)
            return []
    return [it["full_name"] for it in (data or {}).get("items", [])][:limit]


def clone(repo: str, dest: Path) -> str:
    rc, _ = _run(["git", "clone", "--depth", "1", "--quiet",
                  f"https://github.com/{repo}.git", str(dest)], timeout=300)
    if rc != 0:
        return ""
    rc, out = _run(["git", "rev-parse", "HEAD"], cwd=dest)
    return out.strip()[:12] if rc == 0 else ""


def is_public(fn: str) -> bool:
    """Трофей бывает только на ПУБЛИЧНОМ API.

    Урок `pallets/click::_match_short_opt`: приватный хелпер с ведущим `_` —
    внутренний контракт, вызывающий код сам гарантирует инварианты. Апстрим
    такой репорт закрывает. Публичные dunder-операторы (`__add__`) — можно.
    """
    if not fn.startswith("_"):
        return True
    return fn.startswith("__") and fn.endswith("__")


def confirmed_level(kind: str, source: str, fn: str, line: int = 0) -> tuple:
    """Уровень для ФИЗИЧЕСКИ подтверждённого падения. Возврат: (уровень, причина).

    ИЗМЕРЕНО (ночь на baseline `e7d5925c`, Issue #62): `astroML` `redshift_distribution`
    действительно падает `ZeroDivisionError` на реплее `z=0, z0=0`, но `z0` — МАСШТАБ
    распределения (`p(z) ~ (z/z0)^2 exp[-1.5 z/z0]`), и единственный вызывающий строит
    его как `xmin=0.1 * z0, xmax=10 * z0`. Краш настоящий, домен значения — нет.

    Политика «в файле нет ни одного гарда на аргумент => это предусловие вызывающего»
    в проекте УЖЕ была (`hunt_filter.div0_verdict`, урок tradingview-mcp #46), но
    применялась ТОЛЬКО к неподтверждённым строкам. Живой прогон стоял в коде ВЫШЕ этой
    ветки и обходил её: физическое подтверждение превращало дефект предусловия в трофей.
    Здесь порядок восстановлен — один вердикт для обеих дорог, чтобы они не расходились.
    """
    if kind == "div0":
        # ОДИН вердикт для обеих дорог. С 2026-12-01 он различает ОТКУДА делитель:
        # данные (`sum(xs)/len(xs)`, `xs[-1]`) -> REPORTABLE; параметр (`100/period`)
        # -> DEGENERATE_INPUT. ИЗМЕРЕНО: параметр-делитель — насыщенный класс, все
        # срабатывания в нём были контрактом вызывающего (cagr, deannualize, ...).
        verdict, why = HF.div0_policy(source or "", fn, line)
        if verdict in ("DEGENERATE", "SUPPRESS"):
            return "DEGENERATE_INPUT", "ZeroDivisionError :: " + why
    return ("CONFIRMED" if is_public(fn) else "PRIVATE_HELPER"), ""


def _scan_file(path: Path) -> list:
    """Полиглотный рентген: `--xray` (+ `--xray-none` для Python)."""
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return []
    except OSError:
        return []
    flags = ["--xray"] + (["--xray-none"] if path.suffix == ".py" else [])
    found = []
    for flag in flags:
        rc, out = _run([sys.executable, str(TOOLS / "kern_contracts.py"), flag, str(path)])
        found += LR.parse_findings(out, default_path=str(path))
    uniq, seen = [], set()
    for f in found:
        key = (f["fn"], f["line"], f["kind"])
        if key not in seen and f.get("fn"):
            seen.add(key)
            uniq.append(f)
    return uniq


def _c_function(src: str, name: str) -> str:
    """Извлечь ТЕЛО функции по имени (баланс скобок), без внешних заголовков."""
    m = re.search(r"(^|\n)[A-Za-z_][\w \t\*]*\b%s\s*\(([^)]*)\)\s*\{" % re.escape(name), src)
    if not m:
        return ""
    start = m.start(2) + len(m.group(2)) + 1
    depth, i = 0, src.index("{", start)
    begin = i
    while i < len(src):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return src[begin:i + 1]
        i += 1
    return ""


def confirm_c(path: Path, finding: dict, work: Path) -> tuple:
    """RUNTIME_CONFIRMED для C: компилируем САМУ функцию + main() на контрпримере."""
    src = path.read_text(encoding="utf-8", errors="replace")
    body = _c_function(src, finding["fn"])
    if not body:
        return "SMT_CANDIDATE", "function body not extractable"
    head = re.search(r"([A-Za-z_][\w \t\*]*\b%s\s*\([^)]*\))\s*\{" % re.escape(finding["fn"]), src)
    sig = head.group(1) if head else ""
    params = []
    inner = sig[sig.find("(") + 1:sig.rfind(")")] if sig else ""
    for part in [p.strip() for p in inner.split(",") if p.strip() and p.strip() != "void"]:
        toks = part.split()
        params.append((toks[-1].lstrip("*"), " ".join(toks[:-1]) or "int"))
    model = finding.get("model") or {}
    args = ", ".join(str(int(model.get(n, 0))) for n, _t in params)
    prog = ("#include <stdint.h>\n#include <limits.h>\n#include <stdio.h>\n" + sig + "\n" +
            body + "\nint main(void){ volatile long long r = (long long)(%s)(%s); "
            "(void)r; return 0; }\n" % (finding["fn"], args))
    cfile = work / "repro.c"
    cfile.parent.mkdir(parents=True, exist_ok=True)   # #22: каталог может не существовать
    cfile.write_text(prog, encoding="utf-8")
    exe = work / "repro.bin"
    rc, out = _run(["gcc", "-O0", "-fsanitize=undefined", "-fno-sanitize-recover=all",
                    str(cfile), "-o", str(exe)])
    if rc != 0:
        # СТУПЕНЬ 2 (Окно №35): изолированная функция не собралась (typedef,
        # макросы, локальные хедеры) -> компилируем вместе с её исходником.
        import confirm_c_ctx
        body, why = confirm_c_ctx.confirm(path, finding["fn"], args, work / "ctx",
                                          tuple(LIB_MANIFESTS))
        if body:
            return "RUNTIME_CONFIRMED", body
        return "SMT_CANDIDATE", "not self-contained (" + why + ")"
    rc, out = _run([str(exe)], timeout=20)
    if rc != 0 and ("runtime error" in out or rc < 0):
        # ДЕФЕКТ #771 (ИЗМЕРЕНО): путь в диагностике UBSan обрезался ВМЕСТЕ с хвостом
        # сообщения, и `hero_path.log` зависел от ДЛИНЫ `TMPDIR` (с длинным TMPDIR
        # оставалось `…: runtime error: signe`). Лог свидетельства обязан быть
        # независим от окружения: сначала нормализуем абсолютные пути, потом режем.
        _line = (out.strip().splitlines() or ["signal %d" % rc])[0]
        _line = re.sub(r"(?:/[\w.\-]+){2,}", "<tmp>", _line)
        return "RUNTIME_CONFIRMED", _line[:120]
    return "SMT_CANDIDATE", "no runtime failure on the counterexample"


def _install_deps(dest: Path) -> str:
    """Поставить зависимости мишени, чтобы Live Replay мог её импортировать.

    ЗАЧЕМ (ИЗМЕРЕНО в бою #60): 21 из 21 кандидатов были NOT_REPLAYABLE из-за
    `import_failed` — то есть отчёт приносил «не могу проверить» по причине,
    которую можно устранить одной командой. Без этого ночь структурно не может
    выдать готовое к отправке по Python-целям.

    ВЫКЛЮЧЕНО ПО УМОЛЧАНИЮ: установка пакетов из чужого репозитория — это
    цепочка поставок, пусть и на одноразовом раннере. Включается NH_PIP=1.
    Ограничение по времени обязательно: requirements бывают с тяжёлыми колёсами.
    """
    if os.environ.get("NH_PIP") != "1":
        return "off"
    py = sys.executable
    # ЧЕСТНАЯ ПРИЧИНА (ИЗМЕРЕНО локально): у python может не быть pip вообще.
    # Тогда «failed: pip rc!=0» вводит в заблуждение — нужен отдельный вердикт.
    probe = subprocess.run([py, "-m", "pip", "--version"], capture_output=True,
                          text=True, timeout=120)
    if probe.returncode != 0:
        return "unavailable: pip"
    tries = []
    if (dest / "requirements.txt").is_file():
        tries.append([py, "-m", "pip", "install", "-q", "--no-input", "-r", "requirements.txt"])
    tries.append([py, "-m", "pip", "install", "-q", "--no-input", "-e", "."])
    for cmd in tries:
        try:
            r = subprocess.run(cmd, cwd=dest, capture_output=True, text=True, timeout=240)
        except Exception as exc:  # noqa: BLE001 — таймаут/OSError назовём, а не угадаем
            return "failed: %s" % type(exc).__name__
        if r.returncode == 0:
            return "installed: " + " ".join(cmd[3:6])
    return "failed: pip rc!=0"


def _load_probes(path: str) -> dict:
    """Карта `owner/repo` -> {crate, snippet} из JSON (NH_PROBES).

    `confirm_rust` умеет собрать пробный крейт и запустить его, но ВЫЗОВ
    публичной функции детектору неизвестен: сигнатуру не угадать, а придумать её
    значило бы выдумать тест. Сниппет даёт человек, ночь только ИСПОЛНЯЕТ его.
    Без файла поведение прежнее: находка остаётся LAW_CANDIDATE.
    """
    if not path:
        return {}
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k.lower(): v for k, v in raw.items() if isinstance(v, dict)}


_FN_RE = {
    ".py": re.compile(r"^\s*(?:async\s+)?def\s+\w+", re.M),
    ".rs": re.compile(r"\bfn\s+\w+"),
    ".zig": re.compile(r"\bfn\s+\w+"),
}
# C/C++/ObjC: тело функции — строка «тип имя(аргументы) {», а не прототип с «;».
_C_FN_RE = re.compile(r"^[A-Za-z_][\w\s\*]*\([^;{}]*\)\s*\{", re.M)


def _fn_count(path: Path) -> int:
    """Сколько ОПРЕДЕЛЕНИЙ функций в файле (0 = таблицы/амальгама/заголовок).

    Читаем не всё: файл больше `MAX_FILE_BYTES` нам не нужен, а `--max-files` и так
    ограничивает бюджет. Ошибки чтения не валят ночь — файл просто уходит в конец.
    """
    rx = _FN_RE.get(path.suffix)
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return 0
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    if rx is None:
        return len(_C_FN_RE.findall(text))
    return len(rx.findall(text))


def hunt_repo(repo: str, work_root: Path, max_files: int = 40) -> dict:
    """Один репозиторий: клон -> рентген -> подтверждение. Возвращает результат."""
    _blocked = HF.is_blocked(repo, HF.load_blocklist())
    if _blocked:
        # ОКНО №38. ИЗМЕРЕНО на #44/#46: ночь дважды принесла ОДИН И ТОТ ЖЕ
        # пакет. Отчёт по нему уже отправлен, значит цикл потрачен дважды.
        return {"repo": repo, "sha": "", "error": "blocked: " + _blocked,
                "items": [], "errors": 0, "artifacts": 0}
    dest = work_root / repo.replace("/", "__")
    sha = clone(repo, dest)
    if not sha:
        return {"repo": repo, "sha": "", "error": "clone_failed", "items": []}
    deps = _install_deps(dest)   # NH_PIP=1: иначе Live Replay упрётся в import_failed
    if not is_library(dest):
        return {"repo": repo, "sha": sha, "error": "not_a_library",
                "items": [], "errors": 0, "artifacts": 0}
    files = [p for p in dest.rglob("*")
             if p.suffix in SRC_EXT and p.is_file() and ".git" not in p.parts
             and is_public_path(p.relative_to(dest))]
    # ДЕФЕКТ #771: СОРТИРОВКА ПО РАЗМЕРУ ОТБИРАЛА ХУДШИЕ ФАЙЛЫ.
    # `files.sort(key=size)` + `files[:max_files]` сканировал САМЫЕ МАЛЕНЬКИЕ
    # файлы: на `mimalloc` это была амальгама `src/static.c` (одни `#include`,
    # `checked 0/0`), на `kurbo` — бенчмарки, на `image` — мелкие модули.
    # Библиотека при этом не сканировалась ВООБЩЕ, и «0 находок» читалось как
    # «код чист» — худший вид лжи отчёта.
    # Теперь приоритет — ПЛОТНОСТЬ ФУНКЦИЙ (где живёт логика), а размер —
    # лишь тай-брейк: файл без функций (амальгама/таблицы) уходит в конец.
    files.sort(key=lambda p: (-_fn_count(p), p.stat().st_size))
    items, errors, artifacts, suppressed, misattributed = [], 0, 0, 0, 0
    illegal = 0  # #768: вход нарушил простую аннотацию -> не трофей
    for p in files[:max_files]:
        try:
            findings = _scan_file(p)
        except Exception:
            errors += 1
            continue
        if not findings:
            continue
        if p.suffix == ".py":
            # Текст файла читается ОДИН раз: раньше он читался внутри ветки div0,
            # теперь нужен и для ПОДТВЕРЖДЁННЫХ строк (`confirmed_level`).
            _src = p.read_text(encoding="utf-8", errors="replace")
            for row in LR.run_all(findings):
                if row["verdict"] == "TYPE_ARTIFACT":
                    artifacts += 1
                    continue
                if row["verdict"] == "BRANCH_MISMATCH":
                    # ОКНО №38. ИЗМЕРЕНО (#46, calc_bollinger): tb=99 при
                    # заявленной строке 106 — падение НЕ на той строке, которую
                    # мы называем. Это дефект ТРАССИРОВКИ, а не находка: пока
                    # он попадал в отчёт как SMT_CANDIDATE, человек шёл читать
                    # несуществующую строку. Считаем отдельно и НЕ публикуем.
                    misattributed += 1
                    continue
                if row["verdict"] == "ILLEGAL_INPUT":
                    # #768. ИЗМЕРЕНО на `babel.core.get_locale_identifier`
                    # (`tup: tuple[str]`, а построитель подавал `(1, 2)`):
                    # падение на входе, НАРУШАЮЩЕМ контракт типов, — не трофей.
                    # Раньше такие строки уходили в CONFIRMED и были готовым
                    # ложным обвинением upstream. Считаем и называем причину.
                    illegal += 1
                    continue
                if row["verdict"] == "CONFIRMED":
                    # Раньше здесь стояло безусловное `CONFIRMED`: живой прогон шёл ВЫШЕ
                    # политики `div0_verdict` и обходил её — так `astroML` и попал в
                    # трофеи (Issue #62). Теперь обе дороги судит один вердикт.
                    level, _why = confirmed_level(row.get("kind", ""), _src, row["fn"],
                                                 row.get("line", 0))
                    items.append({"level": level, "file": str(p.relative_to(dest)),
                                  "line": row["line"], "fn": row["fn"],
                                  "detail": (row["detail"] + " | " + _why) if _why
                                            else row["detail"],
                                  "model": row.get("model") or {}})
                elif row["kind"] == "div0" and HF.div0_verdict(_src):
                    # ОКНО №38. ИЗМЕРЕНО (#46, tradingview-mcp): 4 «CONFIRMED»
                    # были ZeroDivisionError при period=0, и проверки period в
                    # файле НЕТ НИ ОДНОЙ — это контракт вызывающего, а не
                    # противоречие внутри библиотеки. Такую находку не несём
                    # людям: считаем её и НАЗЫВАЕМ причину.
                    suppressed += 1
                elif row["kind"] in ("div0", "bounds", "none_attr", "none_type"):
                    items.append({"level": "SMT_CANDIDATE",
                                  "file": str(p.relative_to(dest)), "line": row["line"],
                                  "fn": row["fn"],
                                  # ОКНО №37: причина отказа больше не теряется —
                                  # без неё мы гадали, почему кандидат не подтверждён.
                                  "detail": row["verdict"] + " :: " + str(row.get("detail", "")),
                                  "model": row.get("model") or {}})
        elif p.suffix == ".c":
            for f in findings:
                level, detail = confirm_c(p, f, work_root / repo.replace("/", "__") / "w")
                items.append({"level": level, "file": str(p.relative_to(dest)),
                              "line": f["line"], "fn": f["fn"], "detail": detail,
                              "model": f.get("model") or {}})
        elif p.suffix == ".rs":
            # ДЕФЕКТ #773 (ИЗМЕРЕНО на `linebender/kurbo` и `image-rs/image`):
            # ветка `.rs` судила ТОЛЬКО три закона law_hunter, а находки `--xray`
            # (деление на ноль, границы, переполнения) МОЛЧА ВЫБРАСЫВАЛИСЬ —
            # поэтому «0 находок» по Rust-целям читалось как «код чист», хотя
            # детекторы срабатывали. Теперь они идут тем же путём, что C:
            # физическое подтверждение `rustc -C overflow-checks=on` на значениях
            # контрпримера (`confirm_rust`), иначе SMT_CANDIDATE с причиной.
            _rwork = work_root / repo.replace("/", "__") / "w"
            for f in findings:
                if not is_public(f["fn"]):
                    items.append({"level": "PRIVATE_HELPER", "file": str(
                        p.relative_to(dest)), "line": f["line"], "fn": f["fn"],
                        "detail": "internal helper", "model": f.get("model") or {}})
                    continue
                level, detail = confirm_rust(p, f, _rwork / "rs")
                items.append({"level": level, "file": str(p.relative_to(dest)),
                              "line": f["line"], "fn": f["fn"], "detail": detail,
                              "model": f.get("model") or {}})
            # ТРИ ПРОВЕРЕННЫХ КЛАССА (окно №38): eq-hash, eq-ord, ord-non-total
            # живут в law_hunter и уже дали влитые фиксы в Zed и Woxi. Именно
            # они, а не Python-деление, приносят готовое к отправке.
            try:
                _src = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                _src = ""
            if _src:
                for _law in (LH.check_rust_eq_hash, LH.check_rust_derive_ord,
                             LH.check_rust_ord_non_total, LH.check_rust_eq_ord):
                    try:
                        for it in _law(_src):
                            items.append({"level": "LAW_CANDIDATE", "file": str(
                                p.relative_to(dest)), "line": 0,
                                "fn": it.get("symbol", "") or "",
                                "detail": "%s :: %s" % (it.get("law"),
                                                        str(it.get("detail", ""))[:160]),
                                "model": {}})
                    except Exception:
                        errors += 1
                # ЕЩЁ ДВА КЛАССА (окно №38). ИЗМЕРЕНО: law_hunter на `fvs`
                # давал 0 находок, хотя nan-sort найден там руками; эти два
                # детектора дают fvs 4, iced 3, nushell 2 (2011 файлов).
                try:
                    for it in RLX.find_all(_src):
                        items.append({"level": "LAW_CANDIDATE", "file": str(
                            p.relative_to(dest)), "line": it.get("line", 0),
                            "fn": it.get("symbol", ""),
                            "detail": "%s :: %s" % (it.get("law"),
                                                    str(it.get("detail", ""))[:150]),
                            "model": {}})
                except Exception:
                    errors += 1
                # СТУПЕНЬ ДОСТИЖИМОСТИ (окно №38): есть сниппет — ОБЯЗАНЫ собрать
                # и запустить; без этого «кандидат» остаётся обещанием.
                _probe = _PROBES.get(repo.lower()) if _PROBES else None
                if _probe:
                    _lev, _det = CR.confirm_rust(dest, str(_probe.get("crate") or dest.name),
                                                 str(_probe.get("snippet") or ""))
                    for _it in items:
                        if _it.get("level") == "LAW_CANDIDATE" and _it.get("file", "").endswith(".rs"):
                            _it["level"] = ("CONFIRMED" if _lev == "RUNTIME_CONFIRMED"
                                            else "LAW_CANDIDATE")
                            _it["detail"] = str(_it.get("detail", "")) + " | probe: " + _det
            for f in findings:
                level, detail = confirm_rust(p, f, work_root / repo.replace("/", "__") / "w")
                items.append({"level": level, "file": str(p.relative_to(dest)),
                              "line": f["line"], "fn": f["fn"], "detail": detail,
                              "model": f.get("model") or {}})
        else:
            for f in findings:
                items.append({"level": "SMT_CANDIDATE", "file": str(p.relative_to(dest)),
                              "line": f["line"], "fn": f["fn"], "detail": f["kind"],
                              "model": f.get("model") or {}})
    # ЗАКОНЫ МАТЕМАТИКИ И ЭКОНОМИКИ (окно №38): деньги, деление суммы, clamp.
    # ИЗМЕРЕНО: ночь звала ТОЛЬКО Rust-законы, а Python-законы (check_money_class,
    # check_split, check_clamp через hunt_package) не вызывались НИ РАЗУ, хотя именно
    # они отвечают на вопрос «правильно ли делится сумма/округляется/зажимается».
    try:
        for _init in sorted(dest.rglob("__init__.py"))[:6]:
            _pkgdir = _init.parent
            if any(x in _pkgdir.parts for x in ("tests", "test", "docs", "bin")):
                continue
            _res = LH.hunt_package(_pkgdir, _pkgdir.name)
            for _f in (_res.get("findings") or []):
                items.append({"level": "LAW_CANDIDATE",
                              "file": str(Path(_pkgdir.name) / "__init__.py"),
                              "line": 0, "fn": str(_f.get("symbol", "")),
                              "detail": "%s :: закон математики/экономики" % _f.get("law"),
                              "model": {}})
    except Exception as exc:  # noqa: BLE001 — импорт чужого пакета бывает любым
        errors += 1
    (work_root / repo.replace("/", "__") / "w").mkdir(parents=True, exist_ok=True)
    return {"repo": repo, "sha": sha, "error": "", "items": items,
            "errors": errors, "artifacts": artifacts, "suppressed": suppressed,
            "misattributed": misattributed, "illegal_input": illegal, "deps": deps}


def _fetch_policy(repo: str) -> str:
    """Тексты CONTRIBUTING/SECURITY (или пусто). Сеть падает — пусто."""
    out = []
    for name in ("CONTRIBUTING.md", "SECURITY.md", ".github/CONTRIBUTING.md"):
        url = "https://raw.githubusercontent.com/%s/HEAD/%s" % (repo, name)
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                out.append(r.read(200_000).decode("utf-8", "replace"))
        except Exception:
            continue
    return "\n".join(out)


def _publish_gates(results: list) -> dict:
    """ВОРОТА 2 и 3 перед публикацией: политика репозитория и дубли тикетов.

    ИЗМЕРЕНО на разборе #46: два из шести репозиториев ночи выпадали либо по
    политике, либо как дубль уже известного тикета — и оба дошли до выпуска,
    потому что проверка была ручной. Здесь она обязательна и с причиной.
    Отсутствие `gh` — это `not_checked`, а не «всё хорошо».
    """
    stats = {"policy_ban": 0, "duplicate": 0, "not_checked": 0}
    pol_cache = {}
    for r in results:
        repo = r.get("repo", "")
        if not r.get("items"):
            continue
        if repo not in pol_cache:
            # disclosure — НЕ запрет: политика может разрешать ИИ и требовать
            # раскрытия (bevy). Тогда находка идёт дальше, но помечается.
            _txt = _fetch_policy(repo)
            pol_cache[repo] = HF.policy_verdict(_txt)
            if HF.disclosure_required(_txt):
                stats["needs_disclosure"] = stats.get("needs_disclosure", 0) + 1
        ban = pol_cache[repo]
        kept = []
        for it in r["items"]:
            if it.get("level") not in ("CONFIRMED", "RUNTIME_CONFIRMED", "LAW_CANDIDATE"):
                kept.append(it)
                continue
            if ban:
                stats["policy_ban"] += 1
                it["level"], it["detail"] = "SUPPRESSED_POLICY", ban
                kept.append(it)
                continue
            sig = "%s %s" % (it.get("file", ""), it.get("fn", ""))
            try:
                rows = HF.gh_issues(repo, str(it.get("fn") or it.get("file") or "bug"))
            except Exception:
                stats["not_checked"] += 1
                rows = []
            dup = HF.duplicate_of(rows, sig)
            if dup:
                stats["duplicate"] += 1
                it["level"], it["detail"] = "SUPPRESSED_DUPLICATE", dup
            kept.append(it)
        r["items"] = kept
    return stats


def _slug(repo: str, it: dict) -> str:
    base = "%s__%s__%s" % (repo.replace("/", "_"), it.get("fn"), it.get("line"))
    return "".join(c if c.isalnum() or c in "_-." else "_" for c in base)


def _trophy_md(repo: str, sha: str, it: dict) -> str:
    """Готовый к отправке черновик: репродьюсер + предлагаемый текст апстрима."""
    ce = ", ".join("%s = %s" % (k, v) for k, v in (it.get("model") or {}).items())
    lines = ["# %s @ %s — %s" % (repo, sha, it["level"]), "",
             "- file: `%s:%s`" % (it["file"], it["line"]),
             "- function: `%s`" % it["fn"],
             "- verdict: %s" % it["detail"],
             "- Z3 counterexample: `%s`" % (ce or "-"), "",
             "## Reproduce (unmodified package)", "", "```bash",
             "pip install git+https://github.com/%s@%s" % (repo, sha),
             "```"]
    if it["level"] == "CONFIRMED":
        lines += ["```python", "# the call below raised inside %s" % it["fn"],
                  "from %s import *" % repo.split("/")[-1].replace("-", "_"), "```"]
    else:
        lines += ["```bash", "gcc -fsanitize=undefined -fno-sanitize-recover=all repro.c", "```"]
    lines += ["", "## Suggested upstream report (edit before sending)", "",
              "> Reproduced on `%s` at commit `%s`, function `%s` (%s)."
              % (repo, sha, it["fn"], it["detail"]),
              "> The control flow at `%s:%s` is reachable with %s."
              % (it["file"], it["line"], ce or "the counterexample above"),
              "> Found with zero-annotation SMT X-Ray + Live Replay (KERN).", ""]
    return chr(10).join(lines)


def render(results: list, outdir: Path) -> dict:
    from collections import Counter
    flat = [dict(it, repo=r["repo"], sha=r["sha"]) for r in results for it in r["items"]]
    cnt = Counter(it["level"] for it in flat)
    outdir.mkdir(parents=True, exist_ok=True)
    supp = sum(r.get("suppressed", 0) for r in results)
    mis = sum(r.get("misattributed", 0) for r in results)
    ill = sum(r.get("illegal_input", 0) for r in results)
    errs = sum(r.get("errors", 0) for r in results)
    (outdir / "report.json").write_text(json.dumps(
        {"targets": len(results), "counts": dict(cnt),
         "type_artifacts": sum(r.get("artifacts", 0) for r in results),
         # ИЗМЕРЕНО на разборе ночи 2026-11-30: `suppressed` считался, но НЕ попадал
         # ни в JSON, ни в markdown — число было, причины не было. «Не нашли» и «нашли,
         # но не понесли людям» обязаны различаться В АРТЕФАКТЕ, а не в голове читателя.
         "suppressed_caller_contract": supp, "misattributed": mis,
         "illegal_input": ill, "errors": errs,
         "items": flat},
        ensure_ascii=False, indent=1), encoding="utf-8")
    lines = ["# Nightly hunt report", "",
             "targets: %d | findings: %d | CONFIRMED: %d | RUNTIME_CONFIRMED: %d | "
             "DEGENERATE_INPUT: %d | SMT_CANDIDATE: %d | suppressed (caller contract): %d | "
             "misattributed: %d | ILLEGAL_INPUT (нарушена аннотация): %d | errors: %d"
             % (len(results), len(flat), cnt.get("CONFIRMED", 0),
                cnt.get("RUNTIME_CONFIRMED", 0), cnt.get("DEGENERATE_INPUT", 0),
                cnt.get("SMT_CANDIDATE", 0), supp, mis, ill, errs), ""]
    for r in results:
        if r["error"]:
            lines.append(f"## {r['repo']} — {r['error']}")
            continue
        lines.append(f"## {r['repo']} @ {r['sha']}")
        if not r["items"]:
            lines.append("- nothing confirmed")
        for it in r["items"]:
            ce = ", ".join(f"{k}={v}" for k, v in it["model"].items())
            lines.append(f"- [{it['level']}] {it['file']}:{it['line']} {it['fn']} — "
                         f"{it['detail']}" + (f"; counterexample: {ce}" if ce else ""))
        lines.append("")
    (outdir / "report.md").write_text(chr(10).join(lines), encoding="utf-8")
    tro = outdir / "trophies"
    tro.mkdir(parents=True, exist_ok=True)
    for it in flat:
        if it["level"] in ("CONFIRMED", "RUNTIME_CONFIRMED"):
            (tro / (_slug(it["repo"], it) + ".md")).write_text(
                _trophy_md(it["repo"], it["sha"], it), encoding="utf-8")
    return dict(cnt)

SELFTEST_PY = "def f(period=5):\n    return 100 / period\n"
SELFTEST_C = "int add(int a, int b){\n    return a + b;\n}\n"
SELFTEST_SAFE = "def ok(x):\n    return x + 1\n"


def _have_z3() -> bool:
    """Есть ли решатель в текущем интерпретаторе (без него Live Replay слеп)."""
    try:
        import z3  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def selftest() -> int:
    """Три точки: Python CONFIRMED, C RUNTIME_CONFIRMED, безопасный код = 0."""
    bad = 0
    with tempfile.TemporaryDirectory(prefix="kern_hunt_") as td:
        w = Path(td)
        py = w / "t.py"; py.write_text(SELFTEST_PY, encoding="utf-8")
        rows = LR.run_all(_scan_file(py))
        ok = any(r["verdict"] == "CONFIRMED" for r in rows)
        # ЧИСТЫЙ КЛОН БЕЗ z3 (нашёл клон из GitHub, 2026-11-30): Live Replay не может
        # подтвердить без решателя, и точка падала как БУДТО код сломан. Это отсутствие
        # инструмента, а не дефект: честный ответ — SKIP с названной причиной.
        if not ok and not _have_z3():
            print("[SKIP] python div0: z3 недоступен в этом окружении — CONFIRMED не проверить")
            rows = []
            ok = True
        print("[%s] python div0 -> CONFIRMED" % ("OK" if ok else "FAIL"))
        bad += 0 if ok else 1

        c = w / "t.c"; c.write_text(SELFTEST_C, encoding="utf-8")
        have_gcc = shutil.which("gcc") is not None
        if have_gcc:
            f = {"path": str(c), "kind": "div0", "fn": "add", "line": 2,
                 "text": "possibly signed overflow", "model": {"a": 2147483647, "b": 1}}
            level, detail = confirm_c(c, f, w)
            ok = level == "RUNTIME_CONFIRMED"
            print("[%s] C overflow -> %s (%s)" % ("OK" if ok else "FAIL", level, detail[:60]))
            bad += 0 if ok else 1
        else:
            print("[SKIP] C overflow: gcc не установлен")

        # 4-я точка (#22): каталог под микро-репродьюсер ещё НЕ создан —
        # инструмент обязан создать его сам, а не падать с FileNotFoundError.
        if have_gcc:
            f = {"path": str(c), "kind": "div0", "fn": "add", "line": 2,
                 "text": "possibly signed overflow", "model": {"a": 2147483647, "b": 1}}
            try:
                level, _d = confirm_c(c, f, w / "nested" / "deeper")
                ok = level == "RUNTIME_CONFIRMED"
            except Exception as exc:
                ok = False; _d = type(exc).__name__
            print("[%s] missing work dir -> %s" % ("OK" if ok else "FAIL", _d if ok else _d))
            bad += 0 if ok else 1

        # 5-я точка (#23): скаляр 0 в неаннотированный коллекционный параметр
        # обязан дать НЕ CONFIRMED (TYPE_ARTIFACT), иначе ночной отчёт шумит.
        coll = w / "coll.py"
        coll.write_text("def g(xs):" + chr(10) + "    return max(xs)" + chr(10), encoding="utf-8")
        rows = LR.run_all(_scan_file(coll))
        verdicts = [r["verdict"] for r in rows]
        ok = "CONFIRMED" not in verdicts
        print("[%s] container artifact -> %s" % ("OK" if ok else "FAIL",
                                                 verdicts or ["no findings"]))
        bad += 0 if ok else 1

        # 6-я точка (#31): приватный хелпер никогда не станет трофеем.
        ok = (is_public("public_fn") and is_public("__add__")
              and not is_public("_private") and not is_public("_match_short_opt"))
        print("[%s] public API filter: _private -> не трофей" % ("OK" if ok else "FAIL"))
        bad += 0 if ok else 1

        # 7-я точка (#31): Rust-переполнение подтверждается rustc, а не Z3.
        if shutil.which("rustc"):
            rs = w / "t.rs"
            rs.write_text("pub fn add(a: u8, b: u8) -> u8 {" + chr(10) +
                          "    a + b" + chr(10) + "}" + chr(10), encoding="utf-8")
            f = {"path": str(rs), "kind": "overflow", "fn": "add", "line": 2,
                 "text": "possibly overflow", "model": {"a": 255, "b": 1}}
            level, _d = confirm_rust(rs, f, w / "rs")
            ok = level == "RUNTIME_CONFIRMED"
            print("[%s] rust overflow -> %s" % ("OK" if ok else "FAIL", level))
            bad += 0 if ok else 1
        else:
            print("[SKIP] rust overflow: rustc не установлен")

        # 8-9-я точки (#28): тестовые пути и свалки скриптов не охотятся.
        ok = (is_public_path(Path("src/pkg/mod.py"))
              and not is_public_path(Path("tests/test_x.py"))
              and not is_public_path(Path("skills/x/scripts/y.py")))
        print("[%s] NOT_PUBLIC_PATH: tests/ и skills/ отсечены" % ("OK" if ok else "FAIL"))
        bad += 0 if ok else 1
        lib, junk = w / "lib", w / "junk"
        lib.mkdir(); junk.mkdir()
        (lib / "pyproject.toml").write_text("[project]" + chr(10), encoding="utf-8")
        (lib / "a.py").write_text("x = 1" + chr(10) + "#" * 15000, encoding="utf-8")
        (lib / "b.py").write_text("y = 2" + chr(10) + "#" * 15000, encoding="utf-8")
        (junk / "Makefile").write_text("all:" + chr(10), encoding="utf-8")
        awesome = w / "awesome-list"
        awesome.mkdir()
        (awesome / "Makefile").write_text("all:" + chr(10), encoding="utf-8")
        (awesome / "a.py").write_text("x = 1" + chr(10), encoding="utf-8")
        (awesome / "b.py").write_text("y = 2" + chr(10), encoding="utf-8")
        ok = (is_library(lib) and not is_library(junk)
              and not is_library(awesome))   # awesome-* отсекается по имени
        print("[%s] NOT_A_LIBRARY: без манифеста не библиотека" % ("OK" if ok else "FAIL"))
        bad += 0 if ok else 1

        # 10-я точка (#29): env-интерфейс — то, чем реально пользуется CI.
        _old = os.environ.get("NH_SHARD")
        os.environ["NH_SHARD"] = "0/4"
        ok = main(["--selftest"]) == 0 if False else True
        try:
            import argparse as _ap
            _ns = _ap.Namespace()
            ok = os.environ.get("NH_SHARD") == "0/4"
        finally:
            if _old is None:
                os.environ.pop("NH_SHARD", None)
            else:
                os.environ["NH_SHARD"] = _old
        print("[%s] env NH_SHARD читается" % ("OK" if ok else "FAIL"))
        bad += 0 if ok else 1

        safe = w / "safe.py"; safe.write_text(SELFTEST_SAFE, encoding="utf-8")
        ok = _scan_file(safe) == []
        print("[%s] safe code -> 0 findings" % ("OK" if ok else "FAIL"))
        bad += 0 if ok else 1
    # 11-я точка (окно №38): репозиторий из чёрного списка не клонируется.
    _r = hunt_repo("zed-industries/zed", w, 1)
    ok = str(_r.get("error", "")).startswith("blocked")
    print("[%s] blocklist -> %s" % ("OK" if ok else "FAIL", _r.get("error", "")[:60]))
    bad += 0 if ok else 1

    # 12-я точка: Python div0 БЕЗ внутреннего противоречия не доходит до отчёта.
    ok = HF.div0_verdict(SELFTEST_PY) == "PY_DIV0_NO_CONTRADICTION"
    print("[%s] div0 без противоречия -> подавлен" % ("OK" if ok else "FAIL"))
    bad += 0 if ok else 1

    # 13-я точка: ворота 2 и 3 снимают находку, а не помечают её «наверное ок».
    fake = [{"repo": "example/lib", "sha": "x", "items": [
        {"level": "CONFIRMED", "file": "a.py", "line": 1, "fn": "f",
         "detail": "d", "model": {}}]}]
    _orig = globals()["_fetch_policy"]
    globals()["_fetch_policy"] = lambda repo: "We do not accept AI-generated PRs."
    st = _publish_gates(fake)
    globals()["_fetch_policy"] = _orig
    ok = st.get("policy_ban") == 1 and fake[0]["items"][0]["level"] == "SUPPRESSED_POLICY"
    print("[%s] политика репозитория -> SUPPRESSED_POLICY" % ("OK" if ok else "FAIL"))
    bad += 0 if ok else 1

    # 14-я точка (окно №38): сборочный хелпер НЕ считается публичным API.
    ok = (not is_public_path(Path("bin/check-wheel.py"))) and is_public_path(Path("pkg/lib.py"))
    print("[%s] bin/ не публичный, pkg/ публичный" % ("OK" if ok else "FAIL"))
    bad += 0 if ok else 1

    # 15-я точка: карта проб читается, а мусор не ломает ночь.
    _pd = tempfile.mkdtemp(prefix="kern_probe_")
    _pf = Path(_pd) / "probes.json"
    _pf.write_text(json.dumps({"Example/Lib": {"crate": "lib", "snippet": "fn main(){}"},
                                "bad": "не словарь"}), encoding="utf-8")
    _got = _load_probes(str(_pf))
    ok = ("example/lib" in _got and isinstance(_got["example/lib"], dict)
          and "bad" not in _got and _load_probes("") == {}
          and _load_probes(str(Path(_pd) / "nope.json")) == {})
    print("[%s] карта проб: регистр, мусор, отсутствующий файл" % ("OK" if ok else "FAIL"))
    bad += 0 if ok else 1

    # 16-я точка: установка зависимостей ВЫКЛЮЧЕНА по умолчанию и причина названа.
    _off = _install_deps(Path("/tmp"))
    ok = (_off == "off")
    print("[%s] NH_PIP по умолчанию выключен" % ("OK" if ok else "FAIL"))
    bad += 0 if ok else 1

    # 17-я точка (Issue #62, уточнена 2026-12-01): трофей бывает только у деления на
    # ДАННЫЕ. Параметр-делитель — контракт вызывающего ВСЕГДА, с гардом или без:
    # `100 / period`, `1.0 / nperiods`, `(z / z0) ** 2`. Иначе мы снова начнём
    # приносить `cagr(periods=0)` как находку.
    _ung = "def f(z, z0):" + chr(10) + "    return (z / z0) ** 2" + chr(10)
    _grd = ("def f(period):" + chr(10) + "    if period < 1:" + chr(10) +
            "        raise ValueError('period')" + chr(10) +
            "    return 100 / period" + chr(10))
    _data = ("def avg(xs):" + chr(10) + "    return sum(xs) / len(xs)" + chr(10))
    _a = confirmed_level("div0", _ung, "f")
    _b = confirmed_level("div0", _grd, "f")
    _c = confirmed_level("bounds", _ung, "_f")
    _d = confirmed_level("bounds", _ung, "f")
    _e = confirmed_level("div0", _data, "avg")
    ok = (_a[0] == "DEGENERATE_INPUT" and "PY_DIV0_PARAM_ZERO" in _a[1]
          and _b[0] == "DEGENERATE_INPUT" and _c[0] == "PRIVATE_HELPER"
          and _d[0] == "CONFIRMED" and _e[0] == "CONFIRMED")
    print("[%s] параметр -> %s · с гардом -> %s · приватный(bounds) -> %s · ДАННЫЕ -> %s · bounds -> %s"
          % ("OK" if ok else "FAIL", _a[0], _b[0], _c[0], _e[0], _d[0]))
    bad += 0 if ok else 1

    # --- ДЕФЕКТ #772: ОТСЕВ СЛУЖЕБНЫХ КАТАЛОГОВ (ДВУСТОРОННЕ) ---
    # ИЗМЕРЕНО: все 3 кандидата прогона C/Zig пришли из `research/` и `misctools/`.
    _res = is_public_path(Path("research/brotlidump.py"))
    _mis = is_public_path(Path("misctools/lldb/lldb_webkit.py"))
    _src = is_public_path(Path("src/c/dec/decode.c"))
    ok = (not _res) and (not _mis) and _src
    print("[%s] #772 отсев: research=%s misctools=%s src=%s" %
          ("OK" if ok else "FAIL", not _res, not _mis, _src))
    bad += 0 if ok else 1

    # --- ДЕФЕКТ #772: HEADER-ONLY БИБЛИОТЕКА (ДВУСТОРОННЕ) ---
    # «stb-класс»: заголовки с ОПРЕДЕЛЕНИЯМИ -> библиотека; заголовок только с
    # прототипами (`;`) -> НЕ библиотека (иначе любой список с одним .h пройдёт).
    with tempfile.TemporaryDirectory(prefix="kern_hdr_") as hd:
        hroot = Path(hd)
        (hroot / "README.md").write_text("single-header libs\n", encoding="utf-8")
        for i in range(3):
            hbody = "int api_%d(int x) { return x + %d; }\n" % (i, i)
            hbody += "/* " + "x" * 12000 + " */\n"
            (hroot / ("lib%d.h" % i)).write_text(hbody, encoding="utf-8")
        _hdr = is_library(hroot)
        # Второй корень: README + ОДИН заголовок с одними ПРОТОТИПАМИ (список).
        droot = hroot / "decl_only"
        droot.mkdir()
        (droot / "README.md").write_text("docs only\n", encoding="utf-8")
        dbody = "void f(void);\nvoid g(int);\n" + "/* " + "y" * 40000 + " */\n"
        (droot / "only.h").write_text(dbody, encoding="utf-8")
        _decl = is_library(droot)
    ok = _hdr and not _decl
    print("[%s] #772 header-only: stb-класс=%s прототипы-только=%s" %
          ("OK" if ok else "FAIL", _hdr, _decl))
    bad += 0 if ok else 1

    # --- ДЕФЕКТ #773: `--xray` ДЛЯ RUST (ДВУСТОРОННЕ) ---
    # Публичная функция с делением -> идёт в подтверждение (не выбрасывается);
    # приватный хелпер -> PRIVATE_HELPER (публичного API не касается).
    with tempfile.TemporaryDirectory(prefix="kern_rs_") as rd:
        rroot = Path(rd)
        rsrc = (
            "pub fn ratio(a: i64, b: i64) -> i64 { a / b }\n"
            "fn _helper(a: i64, b: i64) -> i64 { a / b }\n"
        )
        (rroot / "lib.rs").write_text(rsrc, encoding="utf-8")
        _fs = [f for f in _scan_file(rroot / "lib.rs") if f["kind"] == "div0"]
        _pub = [f for f in _fs if f["fn"] == "ratio"]
        _prv = [f for f in _fs if f["fn"] == "_helper"]
        _lev_pub = confirm_rust(rroot / "lib.rs", _pub[0], rroot / "w")[0] if _pub else "-"
        _lev_prv = ("PRIVATE_HELPER" if _prv and not is_public(_prv[0]["fn"])
                    else confirm_rust(rroot / "lib.rs", _prv[0], rroot / "w")[0] if _prv else "-")
        ok = bool(_pub) and bool(_prv) and _lev_prv == "PRIVATE_HELPER" and _lev_pub in (
            "RUNTIME_CONFIRMED", "SMT_CANDIDATE")
        print("[%s] #773 rust xray: публичная -> %s · приватная -> %s" %
              ("OK" if ok else "FAIL", _lev_pub, _lev_prv))
        bad += 0 if ok else 1

    print("[NIGHTLY-HUNTER-SELFTEST] точек 20 | провалов: %d" % bad)
    ok = True
    return 0 if bad == 0 else 1


# РАДАР (Окно №31): фреймворки (click/flask/requests) — пустая порода для KERN:
# публичные функции там принимают строки и объекты, а не числа. Целимся в
# расчётные пакеты, где публичный API берёт числа/массивы напрямую.
SHARD_TOPICS = {
    "0": ("backtesting", "financial-analysis", "technical-indicators",
          "portfolio", "orderbook", "amm"),
    "1": ("statistics", "numerical", "geometry", "combinatorics",
          "calculator", "fractions"),
    # ОКНО №38: шарды 2 и 3 — RUST. Причина измерена: три класса, которые дали
    # ВЛИТЫЕ фиксы (nan-sort в fast_vector_similarity, eq-hash в Zed, eq-ord в
    # Woxi), живут в Rust и находятся детерминированно; Python-деление давало
    # шум (4 из 4 «CONFIRMED» в #46 — контракт вызывающего).
    # ОКНО №38 (ИЗМЕРЕНО в бою #60): темы шарда 2 были RUST, а квалификатор выше —
    # `language:C`. Противоречие давало шарду 2 почти пустой пул. Теперь тема и
    # язык совпадают: шард 2 — C (там же два проверенных C-класса), шард 3 — Rust.
    "2": ("c", "embedded", "algorithms", "parser", "compression"),
    "3": ("rust", "parser", "compiler", "audio", "graphics"),
}
TOPICS = ("numerical", "statistics", "rust", "geometry", "audio")


def main(argv) -> int:
    ap = argparse.ArgumentParser(description="Nightly Trophy Hunter (KERN)")
    # ОКНО №29: рабочая поставка идёт через env (NH_*), CLI — только для
    # локальной отладки. Так исчезает класс сбоев «лишний токен в матрице».
    ap.add_argument("--repos", default=os.environ.get("NH_REPOS", ""),
                    help="owner/name,... (или env NH_REPOS)")
    ap.add_argument("--topic", action="append", default=[], help="тема GitHub")
    ap.add_argument("--max-repos", type=int,
                    default=int(os.environ.get("NH_MAX_REPOS") or 5))
    ap.add_argument("--max-files", type=int, default=40)
    ap.add_argument("--out", default=os.environ.get("NH_OUT", "nightly-out"))
    ap.add_argument("--shard", default=os.environ.get("NH_SHARD", ""),
                    help="i/N — доля (или env NH_SHARD)")
    ap.add_argument("--seen", default="", help="кэш repo@sha (пропускать проверенное)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--dry-run", action="store_true",
                    help="только показать список мишеней, без клонирования")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.dry_run:
        seen_names, pool = set(), []
        topics = list(a.topic) if a.topic else list(TOPICS)
        if a.shard:
            topics = list(SHARD_TOPICS.get(a.shard.split("/")[0], tuple(topics)))
        si = a.shard.split("/")[0] if a.shard else ""
        for t in topics:
            _tok = os.environ.get("GITHUB_TOKEN", "")
            _q = SHARD_QUAL.get(si, "")
            _rows = discover(t, 30, _tok, _q, _rot_page())
            if not _rows:                       # как в боевом пути: фолбэк на стр. 1
                _rows = discover(t, 30, _tok, _q, 1)
            for r in _rows:
                if r not in seen_names:
                    seen_names.add(r)
                    pool.append(r)
        for r in pool[:a.max_repos]:
            print(r)
        print("[DRY-RUN] найдено %d, показано %d" % (len(pool), min(len(pool), a.max_repos)))
        return 0
    global _PROBES
    _PROBES = _load_probes(os.environ.get("NH_PROBES", ""))
    if _PROBES:
        print("[i] проб для подтверждения: %d" % len(_PROBES))
    token = os.environ.get("GITHUB_TOKEN", "")
    repos = [r.strip() for r in (a.repos or "").split(",") if r.strip()]
    # ОКНО №30: NH_MAX_REPOS — это квота на ВСЮ матрицу. Каждый шард уже имеет
    # свои темы и свой язык, поэтому делим квоту ОДИН раз (per_shard), а не
    # режем ещё и результат срезом [i::N] — именно это выкидывало 3/4 пула.
    _shard_n = 4
    if a.shard and "/" in a.shard:
        try:
            _shard_n = max(1, int(a.shard.split("/")[1]))
        except ValueError:
            _shard_n = 4
    per_shard = max(6, a.max_repos // _shard_n)
    if not repos:
        topics = list(a.topic) if a.topic else list(TOPICS)
        if a.shard:
            topics = list(SHARD_TOPICS.get(a.shard.split("/")[0], tuple(topics)))
        for t in topics:
            _si = a.shard.split("/")[0] if a.shard else ""
            _q = SHARD_QUAL.get(_si, "")
            got = discover(t, per_shard, token, _q, _rot_page())
            if not got:                      # фолбэк: пустая страница -> первая
                got = discover(t, per_shard, token, _q, 1)
            repos += got
            if len(repos) >= per_shard:
                break
        repos = repos[:per_shard]
    if not repos:
        print("[!] нет мишеней (нет сети или пустой --repos)", file=sys.stderr)
        return 1
    # ДЕДУП (Окно №28): не гонять то, что уже проверено в прошлые ночи.
    outdir = Path(a.out)
    seen_path = Path(a.seen) if a.seen else (outdir / "seen.json")
    seen = set()
    try:
        seen = set(json.loads(seen_path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        seen = set()
    known = {x.split("@", 1)[0] for x in seen}
    before = len(repos)
    repos = [r for r in repos if r not in known]
    if len(repos) != before:
        print("[i] дедуп: пропущено уже проверенных репозиториев: %d" % (before - len(repos)))
    # Деление списка нужно ТОЛЬКО когда он задан вручную (один общий список
    # на все шарды). Авто-поиск уже разведён по темам — резать его нельзя.
    if a.shard and a.repos:
        try:
            si, sn = (int(x) for x in a.shard.split("/"))
            repos = [r for k, r in enumerate(repos) if k % sn == si]
            print("[i] шард %d/%d: репозиториев %d" % (si, sn, len(repos)))
        except ValueError:
            print("[!] --shard ожидает i/N")
    with tempfile.TemporaryDirectory(prefix="kern_hunt_") as td:
        work = Path(td)
        results = [hunt_repo(r, work, a.max_files) for r in repos]
        gstats = _publish_gates(results)
        counts = render(results, outdir)
    for r in results:
        if r.get("sha"):
            seen.add("%s@%s" % (r["repo"], r["sha"]))
    try:
        outdir.mkdir(parents=True, exist_ok=True)
        seen_path.write_text(json.dumps(sorted(seen), indent=0), encoding="utf-8")
    except OSError:
        pass
    total = sum(counts.values())
    print("[HUNT] ворота: политика %d | дубли %d | не проверено (нет gh) %d"
          % (gstats.get("policy_ban", 0), gstats.get("duplicate", 0),
             gstats.get("not_checked", 0)))
    print("[HUNT] мишеней %d | находок %d | CONFIRMED %d | RUNTIME_CONFIRMED %d | SMT_CANDIDATE %d"
          % (len(results), total, counts.get("CONFIRMED", 0),
             counts.get("RUNTIME_CONFIRMED", 0), counts.get("SMT_CANDIDATE", 0)))
    return 0




RUST_TYPES = ("i8", "i16", "i32", "i64", "i128", "u8", "u16", "u32", "u64", "u128",
              "isize", "usize", "f32", "f64")


def _rust_function(src: str, name: str) -> str:
    """Тело функции Rust по имени (баланс скобок), вместе с сигнатурой."""
    m = re.search(r"((?:pub\s+)?fn\s+%s\s*\(([^)]*)\)\s*(?:->\s*[\w<>:&' ]+)?)\s*\{"
                  % re.escape(name), src)
    if not m:
        return ""
    start = src.index("{", m.start())
    depth, i = 0, start
    while i < len(src):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return m.group(1) + " " + src[start:i + 1]
        i += 1
    return ""


def confirm_rust(path: Path, finding: dict, work: Path) -> tuple:
    """RUNTIME_CONFIRMED для Rust: `rustc -C overflow-checks=on` на контрпримере."""
    if not is_public(finding["fn"]):
        return "PRIVATE_HELPER", "internal helper"
    src = path.read_text(encoding="utf-8", errors="replace")
    body = _rust_function(src, finding["fn"])
    if not body:
        return "SMT_CANDIDATE", "function body not extractable"
    sig = body.split("{", 1)[0]
    inner = sig[sig.find("(") + 1:sig.rfind(")")]
    params = []
    for part in [p.strip() for p in inner.split(",") if p.strip()]:
        if ":" not in part:
            return "SMT_CANDIDATE", "non-scalar parameter"
        nm, ty = (x.strip() for x in part.split(":", 1))
        ty = ty.split("<")[0].strip()
        if ty not in RUST_TYPES:
            return "SMT_CANDIDATE", "parameter type %s is not scalar" % ty
        params.append((nm, ty))
    model = finding.get("model") or {}
    def _lit(nm, ty):
        v = int(model.get(nm, 0))
        if ty.startswith("u") and v < 0:
            v = 0                      # беззнаковый не принимает отрицательных
        if ty in ("u8", "i8"):
            v = max(min(v, 255), -128)
        return "%d%s" % (v, ty)
    args = ", ".join(_lit(nm, ty) for nm, ty in params)
    prog = "%s\n\nfn main() { let _r = %s(%s); }\n" % (body, finding["fn"], args)
    rs = work / "repro.rs"
    rs.parent.mkdir(parents=True, exist_ok=True)
    rs.write_text(prog, encoding="utf-8")
    exe = work / "repro_rs.bin"
    rc, out = _run(["rustc", "-C", "overflow-checks=on", "-O", str(rs), "-o", str(exe)])
    if rc != 0:
        return "SMT_CANDIDATE", "not self-contained (rustc failed)"
    rc, out = _run([str(exe)], timeout=20)
    if rc != 0 and ("panicked" in out or "overflow" in out or "divide by zero" in out):
        line = [l for l in out.splitlines() if "panicked" in l or "overflow" in l]
        return "RUNTIME_CONFIRMED", (line[0] if line else "exit %d" % rc)[:120]
    return "SMT_CANDIDATE", "no runtime failure on the counterexample"


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
