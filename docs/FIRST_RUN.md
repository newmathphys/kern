# First run: 5 minutes, no clone, no internals

This page is the **shortest path** from zero to a report. It does not explain how KERN works
inside; if you want the contract and the boundaries, read [`CONTRACT.md`](CONTRACT.md).

## 1. Get the appliance (one file, ~25 MB)

```bash
mkdir -p ~/kern && cd ~/kern
curl -fSLO https://github.com/newmathphys/kern/releases/download/v2.8.26/kerna-dist-v2.8.26.tar.gz
tar -xzf kerna-dist-v2.8.26.tar.gz
```

The appliance carries its own Python and solver. No `pip`, no Zig, no `.venv`, no network at
run time.

## 2. Point it at a folder

```bash
cd ~/kern/kerna-dist-v2.8.26
./kerna ~/your-project --sample 20        # 20 files to start; drop --sample to scan all
```

`--sample` exists so the first run costs a minute, not an hour.

## 3. Read the report

Six lines carry the whole answer:

```
  инвентарь : исходников N | тестов N | MCP-конфигов N
  охват     : просканировано N из N (ПОЛНЫЙ)
  рентген   : функций N | проверено N | тривиальных N | пропущено N | находок N
  контракты : файлов с @kern: N | доказано N | опровергнуто N | пропущено N
  анти-чит  : проверено тестов N | сигналов N
  ПАСПОРТ: УГРОЗ N | стиль (SMELL) N | читов в тестах N | доказано контрактов N
```

Every number is one of:

* **находка** — a counterexample is attached: concrete inputs on which the code misbehaves;
* **пропущено** — a **named** reason (mechanism not modelled, no contract, missing input);
* **ничего** — no obligation arose for that function, which is **not** the same as "safe".

## 4. Machine-readable

```bash
./kerna ~/your-project --sample 20 --json > report.json
```

## 5. What this run does not claim

A `0` in the report means "no obligation arose or no counterexample was found", not "the code
is correct". The five named trust boundaries are listed in [`CONTRACT.md`](CONTRACT.md#3-where-trust-ends-named-boundaries-from-known_limitationsmd),
and they come from `formal/certification/KNOWN_LIMITATIONS.md` — not from marketing.

## Checked on this page (2026-11-30)

```
$ ./kerna /tmp/mydir --sample 5
  инвентарь : исходников 1 | тестов 0 | MCP-конфигов 0
  охват     : просканировано 1 из 1 (ПОЛНЫЙ)
  рентген   : функций 1 | проверено 0 | тривиальных 1 | пропущено 0 | находок 0
  ПАСПОРТ: УГРОЗ (краш/переполнение/границы/ветвь) 0 | стиль (SMELL) 0 ...
$ ./kerna /tmp/mydir --sample 5 --json | tail -3
    "where": []
  }
```

If you want a gate on pull requests instead of a one-off run, use
[`ACTION_PR_DELTA.md`](ACTION_PR_DELTA.md): it reports only what a change introduced.

## 4. MCP server for Cursor / Claude Desktop / OpenCode (no clone, no Python)

The unpacked archive is already everything the MCP server needs — **no repository
clone, no `pip`, no Zig, no system Python**. The server speaks JSON-RPC 2.0 over
stdio and never writes anything but protocol lines to stdout (all diagnostics go
to stderr).

```json
{
  "mcpServers": {
    "kern": {
      "command": "/abs/path/kerna-dist-v2.9.0/kerna",
      "args": ["mcp"]
    }
  }
}
```

Same snippet for Claude Desktop (`claude_desktop_config.json`) and OpenCode.

What you get: 9 tools. Every answer starts with a **machine-stable
`verdict_code`** (`proven | refuted | conflict | unknown | timeout | error`) that
does not depend on language, then the localized text, then `evidence` — the
kernel's own verdict line quoted verbatim (KERN prints it in Russian; a quote is
not translated).

Language: the MCP server answers in **English** by default; `"env":
{"KERN_LANG": "ru"}` switches it to Russian (the CLI itself stays Russian unless
you pass `--lang en`).

Check the appliance before wiring it in: `./kerna --doctor`.
