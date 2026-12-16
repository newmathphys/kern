# KERN v2.9.1

> Русская версия: [`RELEASE_NOTES_v2.9.1.ru.md`](RELEASE_NOTES_v2.9.1.ru.md).

The release that makes the **MCP server installable**: one unpacked archive, no clone,
no system Python, no Zig. Plus three fixes that were found by putting the appliance
gate into the real pipeline.

## 1. `kerna mcp` — MCP server straight from the release archive

Before: `server.json` pointed at `python3 examples/kern_mcp_server.py`, so an MCP client
needed a **cloned repository and a system Python**. The appliance (`kerna-dist`) did not
mention MCP at all — measured: 0 occurrences in `README-RUN.txt` of v2.8.3.

Now the unpacked archive is enough:

```json
{"mcpServers": {"kern": {"command": "/abs/path/kerna", "args": ["mcp"]}}}
```

Measured on a sterile environment — `env -i PATH=/nonexistent ./kerna mcp` (no Python
in `PATH` at all):

| call | result |
|:--|:--|
| `initialize` + `tools/list` | **9 tools** |
| `kern_verify_smt` | `verdict_code: proven` |
| `kern_verify_python` | `[FAIL] withdraw_missing_neg: CONTRACT VIOLATED` (frozen extractor call through `sys.executable`) |
| stdout | **protocol only** (diagnostics go to stderr) |

## 2. MCP answers in English, with a machine-stable verdict

Every answer starts with `verdict_code` — `proven | refuted | conflict | unknown |
timeout | error` — derived from the ASCII channels `KERN-EQ2` and `e`, so it **does not
depend on language**. Then the localized text, then `evidence`: the kernel's own verdict
line quoted verbatim (KERN prints it in Russian; a quote is not translated).

The CLI stays Russian by default (`[КОНТРПРИМЕР]`, `ДОКАЗАНО` are anchors for 606 tests
and 228 can-fail cases); `--lang en` / `KERN_LANG=en` switches it, and the MCP server
turns English on for itself.

## 3. Three defects found before the tag

| defect | before | now |
|:--|:--|:--|
| `--anti-cheat` on a non-Python file | raw `SyntaxError` traceback from `ast.parse` | named refusal, `rc=2`, with a hint to use `--xray` |
| `kerna-check` R3 | magic baseline `EXPECTED_FINDINGS = 5` while the analysis produced **36** — the gate reddened on a healthy appliance; and the target was **an orphan** (marked `CHECK`, never called by `ci.sh`) | live parity `packaged == dev`; the gate is wired into the full contour |
| `kerna-check` R7 | demanded `rc≠0` from `--delta`, contradicting its documented contract (named skip) | asserts the refusal is **named** *and* that `--block-on-diverged` returns `rc=2` |
| `SERVER_INFO.version` | hard-coded `2.5.1` → `server.json:serverInfo` lied by four minor versions to Smithery / Glama / clients | read from `server.json`; surfaced by `version_check.sh` as the **16th** version surface |

## 4. Numbers

`606` core tests · `637` catalog entries · `228` CHECK targets · `275` can-fail cases ·
`147` Lean theorems, `0 sorry` · attestation: two-step scheme, `trusted: 0` proofs.
