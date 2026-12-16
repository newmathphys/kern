#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""Генератор MCP-манифестов из ЕДИНСТВЕННОГО источника — `examples/kern_mcp_server.py`.

ЗАЧЕМ. Внешние каталоги (m8ven.ai, Smithery, Glama, Official MCP Registry)
читают декларативный манифест в корне репозитория. Раньше его не было, и
`m8ven.ai` писал «tool surface unread» — при том что сервер исправно отдаёт
8 инструментов через `tools/list`.

ПРИНЦИП. Манифесты НЕ пишутся руками: они ГЕНЕРИРУЮТСЯ из `TOOLS`, чтобы
имена, `inputSchema` и `annotations` не могли разъехаться с кодом.

  python3 tools/gen_mcp_manifests.py           # перезаписать манифесты
  python3 tools/gen_mcp_manifests.py --check   # проверить синхронность (rc!=0 при расхождении)

Выход:
  server.json            — карточка сервера для реестров (все 8 инструментов)
  mcp.json               — готовый конфиг для MCP-клиентов
  .well-known/mcp.json   — discovery-документ (tools + entrypoint)

🔴 ЧЕСТНАЯ ГРАНИЦА: `$schema` — ссылка на схему реестра, но мы НЕ заявляем,
что файл прошёл валидацию официального реестра (офлайн её выполнить нельзя).
Проверяется собственная структурная корректность и ПОЛНАЯ синхронность с кодом.
"""
from __future__ import annotations

import importlib.util
import re
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "examples" / "kern_mcp_server.py"

# ДЕФЕКТ #292: версия была ЗАШИТА здесь ("2.5.2") и не участвовала в
# `version_check` — то есть генератор манифестов был ещё одним местом, где
# версия живёт отдельно. Теперь единственный источник — server.json.
def _repo_version() -> str:
    return json.loads((ROOT / "server.json").read_text(encoding="utf-8"))["version"]


VERSION = _repo_version()
# Лицензия: строго как в LICENSE (GNU AGPL-3.0-or-later, source-available).
LICENSE_FIELD = "AGPL-3.0-or-later"
LICENSE_TEXT = "GNU AGPL-3.0-or-later"

DESCRIPTION = (
    "Zero-trust verification gateway: Z3 + a native Zig proof-DAG checker "
    "(trusted steps 0), Belnap B4 logic, Lean 4 soundness theorems, and "
    "zero-annotation X-ray for Python, Zig, C, Rust and TS/JS "
    "(Go files are parsed but yield no obligations — reported as an explicit SKIP)."
)


def load_tools() -> tuple[list[dict], dict]:
    spec = importlib.util.spec_from_file_location("kern_mcp_server", SERVER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return list(mod.TOOLS), dict(mod.SERVER_INFO)


def manifest_tools(tools: list[dict]) -> list[dict]:
    out = []
    for t in tools:
        ann = t.get("annotations") or {}
        out.append({
            "name": t["name"],
            "description": t["description"],
            "inputSchema": t["inputSchema"],
            "annotations": {
                "title": ann.get("title", t["name"]),
                "readOnlyHint": bool(ann.get("readOnlyHint")),
                "destructiveHint": bool(ann.get("destructiveHint")),
                "idempotentHint": bool(ann.get("idempotentHint")),
                "openWorldHint": bool(ann.get("openWorldHint")),
            },
        })
    return out



def build(tools: list[dict], info: dict) -> dict[str, dict]:
    t = manifest_tools(tools)
    # УСТАНОВКА (v2.9.1). Основной путь — РАСПАКОВАННЫЙ РЕЛИЗНЫЙ АРХИВ: в нём
    # лежат `kerna` (onefile со своим Python), `zig-out/bin/kernc` и `.venv/bin/z3`,
    # поэтому клиенту НЕ нужны ни клон репозитория, ни системный Python, ни Zig.
    # Замер: `env -i PATH=/nonexistent ./kerna mcp` даёт 9 инструментов и
    # `verdict_code: proven`. Dev-запуск из репозитория оставлен ЗАПАСНЫМ и назван.
    archive_run = {"command": "./kerna", "args": ["mcp"]}
    dev_run = {"command": "python3", "args": ["examples/kern_mcp_server.py"]}
    asset = f"kerna-dist-v{VERSION}.tar.gz"
    install = {
        "kind": "release-archive",
        "asset": asset,
        "url": (f"https://github.com/newmathphys/kern/releases/download/"
                f"v{VERSION}/{asset}"),
        "unpack": f"tar -xzf {asset} && cd kerna-dist-v{VERSION}",
        "run": archive_run,
        "doctor": "./kerna --doctor",
        "requires_runtime": "none: own Python inside, kernc + z3 next to the binary",
        "dev_alternative": dict(dev_run, note="only with a cloned repository"),
    }
    common = {
        "name": "io.github.newmathphys/kern",
        "title": "KERN — zero-trust verification gateway",
        "description": DESCRIPTION,
        "version": VERSION,
        "license": LICENSE_FIELD,
        "repository": {
            "url": "https://github.com/newmathphys/kern",
            "source": "github",
        },
        "homepage": "https://newmathphys.github.io/kern/",
        "keywords": [
            "formal-verification", "z3", "smt", "lean4", "belnap-logic",
            "ai-safety", "zero-trust", "mutation-testing", "blake3", "zig",
        ],
    }
    server = {
        "$schema": "https://static.modelcontextprotocol.io/schemas/2025-07-09/server.schema.json",
        **common,
        "transport": {"type": "stdio"},
        "entrypoint": archive_run,
        "install": install,
        "serverInfo": {"name": info.get("name", "kern"),
                       "version": info.get("version", VERSION)},
        "tools": t,
    }
    # Клиентский сниппет: основной вариант — архив (то, что человек вставляет в
    # конфиг), dev-вариант — рядом и назван, чтобы не пришлось угадывать.
    desktop = {
        "mcpServers": {
            "kern": {"command": "/abs/path/kerna", "args": ["mcp"]},
            "kern-dev": dict(dev_run, env={"PYTHONUNBUFFERED": "1"}),
        }
    }
    wellknown = {
        "name": common["name"],
        "title": common["title"],
        "version": VERSION,
        "description": DESCRIPTION,
        "license": LICENSE_FIELD,
        "homepage": common["homepage"],
        "transport": "stdio",
        "entrypoint": archive_run,
        "install": install,
        "tools": [{"name": x["name"], "title": x["annotations"]["title"],
                   "inputSchema": x["inputSchema"], "annotations": x["annotations"]}
                  for x in t],
    }
    # Glama.ai: свой манифест с maintainers + аннотациями (каталог ищет
    # `glama.json` в корне; без него карточка остаётся неразмеченной).
    glama = {
        "$schema": "https://glama.ai/mcp/schemas/server.json",
        "name": common["name"],
        "title": common["title"],
        "version": VERSION,
        "description": DESCRIPTION,
        "repository": "https://github.com/newmathphys/kern",
        "homepage": common["homepage"],
        "license": LICENSE_FIELD,
        "maintainers": ["newmathphys"],
        # Glama различает типы рантайма; архивный апплаенс — это `binary`
        # (внутри свой Python). Раньше стояло `python`, и клиент шёл в клон.
        "runtime": "binary",
        "startCommand": {"type": "stdio", "command": archive_run["command"],
                         "args": archive_run["args"]},
        "install": install,
        "tools": [{"name": x["name"], "description": x.get("description", ""),
                   "annotations": x["annotations"]} for x in t],
    }
    return {
        "server.json": server,
        "mcp.json": desktop,
        ".well-known/mcp.json": wellknown,
        "glama.json": glama,
    }


def write(docs: dict[str, dict]) -> int:
    for rel, doc in docs.items():
        p = ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                     encoding="utf-8")
        n = len(doc.get("tools", doc.get("mcpServers", {})))
        print(f"[ok] {rel} ({n} записей)")
    return 0


def check(docs: dict[str, dict]) -> int:
    """Манифесты == код · аннотации на месте · лицензия консистентна."""
    bad = 0
    tools, _info = load_tools()
    names = [t["name"] for t in tools]
    # 9, а не 8: `kern_rlvr_reward` (RLVR-оракул наград) стал девятым инструментом.
    # Число здесь — не «сколько получится», а ЗАМОК: манифест, потерявший инструмент
    # молча, ломает обещание снаружи. Поэтому меняется вместе с инструментом.
    if len(names) != 9 or len(set(names)) != 9:
        print(f"[!] в TOOLS ожидалось 9 уникальных инструментов, получено {names}")
        bad += 1

    for t in tools:
        ann = t.get("annotations") or {}
        for key in ("title", "readOnlyHint", "destructiveHint",
                    "idempotentHint", "openWorldHint"):
            if key not in ann:
                print(f"[!] {t['name']}: нет annotations.{key}")
                bad += 1

    for rel, doc in docs.items():
        p = ROOT / rel
        if not p.is_file():
            print(f"[!] нет файла {rel} — запустите без --check")
            bad += 1
            continue
        try:
            on_disk = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            print(f"[!] {rel}: невалидный JSON ({e})")
            bad += 1
            continue
        if on_disk != doc:
            print(f"[!] {rel}: УСТАРЕЛ (расходится с examples/kern_mcp_server.py)")
            bad += 1

    # Smithery.yaml — статический шаблон запуска; проверяем, что он не
    # разъехался с версией/точкой входа/лицензией манифестов.
    # ДЕФЕКТ #249: проверка зависела от PyYAML. В окружении без PyYAML
    # гейт печатал «No module named 'yaml'» и объявлял МАНИФЕСТЫ расходящимися,
    # то есть отсутствие инструмента выдавалось за дрейф. Здесь достаточно
    # четырёх полей — читаем их регулярками, без внешней зависимости. Сами
    # поля проверяются так же строго.
    sm_text = (ROOT / "smithery.yaml").read_text(encoding="utf-8")

    def _sm(field: str) -> str:
        m = re.search(rf'^\s*{field}:\s*(.+)$', sm_text, re.M)
        value = m.group(1).strip() if m else ""
        return value.strip(chr(39) + chr(34))

    try:
        assert _sm("version") == VERSION, _sm("version")
        assert _sm("license") == LICENSE_FIELD, _sm("license")
        assert re.search(r'^\s*type:\s*stdio\s*$', sm_text, re.M), "startCommand.type != stdio"
        assert "examples/kern_mcp_server.py" in sm_text, "нет точки входа сервера"
    except AssertionError as e:  # noqa: BLE001
        print(f"[!] smithery.yaml: {e}")
        bad += 1
    lic = (ROOT / "LICENSE").read_text(encoding="utf-8", errors="replace")
    if LICENSE_TEXT not in lic:
        print(f"[!] LICENSE не содержит «{LICENSE_TEXT}», "
              f"а манифесты объявляют {LICENSE_FIELD}")
        bad += 1
    for rel in ("server.json", ".well-known/mcp.json"):
        p = ROOT / rel
        if p.is_file():
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("license") != LICENSE_FIELD:
                print(f"[!] {rel}: license={d.get('license')!r}, "
                      f"ожидалось {LICENSE_FIELD!r}")
                bad += 1

    if bad:
        print(f"[!] ecosystem: {bad} расхождени(й) — манифесты НЕ синхронны")
        return 1
    print(f"[ok] ecosystem: {len(names)} инструментов синхронны с манифестами; "
          f"license={LICENSE_FIELD}; annotations на месте у всех")
    return 0


def main() -> int:
    tools, info = load_tools()
    docs = build(tools, info)
    if "--check" in sys.argv[1:]:
        return check(docs)
    return write(docs)


if __name__ == "__main__":
    sys.exit(main())
