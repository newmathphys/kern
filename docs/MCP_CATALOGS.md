# MCP catalogs: submission kit for v2.9.1

Everything here describes the **same** thing: the server runs from the unpacked
release archive, without a repository clone, without a system Python and without Zig.
Measured: `env -i PATH=/nonexistent ./kerna mcp` → `tools/list` = 9 tools,
`kern_verify_smt` → `verdict_code: proven`, `kern_verify_python` → `CONTRACT VIOLATED`,
stdout carries only JSON-RPC, stderr stays empty.

Version: `2.9.1` · License: `AGPL-3.0-or-later` · Transport: `stdio` · Tools: `9`

## Install (canonical)

```bash
curl -fSLO https://github.com/newmathphys/kern/releases/download/v2.9.1/kerna-dist-v2.9.1.tar.gz
tar -xzf kerna-dist-v2.9.1.tar.gz && cd kerna-dist-v2.9.1
./kerna --doctor        # dependencies inside the archive: OK
./kerna mcp             # the MCP server itself
```

Client config (Cursor / Claude Desktop / OpenCode — identical JSON):

```json
{
  "mcpServers": {
    "kern": {
      "command": "/absolute/path/kerna-dist-v2.9.1/kerna",
      "args": ["mcp"]
    }
  }
}
```

*Answers in English by default* (`KERN_LANG=ru` switches to Russian). Every reply starts
with a machine-stable `verdict_code` — `proven | refuted | conflict | unknown | timeout |
error` — then the localized text, then `evidence`: the kernel's own verdict line quoted
verbatim.

Developer fallback (cloned repository only): `python3 examples/kern_mcp_server.py`.

## Short card (≤ 200 characters)

> KERN — zero-trust verification for AI-written code: Z3 + a native Zig proof-DAG
> checker (trusted steps 0), Belnap B4, 7-language X-Ray. Runs from one archive, no clone.

## Medium description (≤ 500 characters)

> KERN gates AI-written code with proofs, not opinions. An SMT contract is checked by Z3
> **and** re-checked by a native Zig proof-DAG checker (trusted steps 0); contradictions
> are joined in Belnap B4 (`T ⊔ F = B`, never collapsed into a proof); 147 Lean 4
> theorems, 0 `sorry`; a zero-annotation X-Ray covers Python, Zig, C, Rust, TS/JS, Go.
> The MCP server ships inside one release archive: unpack, `./kerna mcp`, done — no
> clone, no pip, no Zig. Replies carry `verdict_code` + a verbatim `evidence` quote.

## Tags

`formal-verification`, `z3`, `smt`, `lean4`, `theorem-prover`, `static-analysis`,
`belnap`, `ai-safety`, `zero-trust`, `code-review`, `proof-checker`, `zig`

## Smithery

`smithery.yaml` in the repository root already declares `runtime: binary` and a
`startCommand` with a `kern_dir` config field. Submission: point the crawler at the
repository; the manifest (`server.json`) and the tool list are generated from
`examples/kern_mcp_server.py`, so the catalog cannot drift from the code.

## Glama

`glama.json` declares `runtime: binary`, `startCommand {"command": "./kerna",
"args": ["mcp"]}` and an `install` block with the archive URL. Maintainers:
`newmathphys`.

## PulseMCP

Use the *Short card* above and the install block; the protocol version is
`2024-11-05`, transport `stdio`, no network access at run time (all 9 tools carry
`openWorldHint: false`).

## awesome-mcp-servers (PR body)

```markdown
### KERN — zero-trust verification gateway (proofs, not opinions)

- **What it does:** checks SMT contracts with Z3 *and* re-checks the derivation with a
  native Zig proof-DAG checker (`trusted steps: 0`); joins contradictions in Belnap B4
  (`T ⊔ F = B`); 147 Lean 4 theorems, `0 sorry`; zero-annotation X-Ray for Python, Zig,
  C, Rust, TS/JS (Go parses but yields no obligations — reported as an explicit SKIP).
- **Why it is different:** the verdict is machine-stable (`verdict_code`) and the raw
  kernel line is quoted as `evidence` — a quote is never translated.
- **Install:** one release archive, no clone and no Python:
  `curl -fSLO …/kerna-dist-v2.9.1.tar.gz && tar -xzf … && ./kerna mcp`
- **Tools (9):** `kern_verify_smt`, `kern_prove_with_checker`, `kern_verify_multi_belnap`,
  `kern_verify_python`, `kern_check_equivalence`, `kern_xray_code`, `kern_verify_action`,
  `kern_guard`, `kern_rlvr_reward`.
- **Repository:** https://github.com/newmathphys/kern · **License:** AGPL-3.0-or-later
```

## Do not publish

- the old `python3 examples/kern_mcp_server.py` entrypoint as the *primary* path — it
  requires a clone (kept only as `kern-dev` in `mcp.json` and as a comment in
  `smithery.yaml`);
- any claim of "8 tools" (there are **9** since `kern_rlvr_reward` landed);
- any statement that the archive needs Python/Zig — it does not (measured).
