# KERN v2.5.0 — release notes

> **LICENCE NOTE (added 2026-11-30).** PolyForm Noncommercial 1.0.0 applies ONLY to v2.5.x.
> Starting with v2.8.x KERN is distributed under **AGPL-3.0-or-later OR a commercial licence** — see
> `LICENSE` and `LICENSE-COMMERCIAL.md`. The old release notes plus the current files look like a
> contradiction; this is history, not a second licence.

> Russian original: [`RELEASE_NOTES_v2.5.0.md`](RELEASE_NOTES_v2.5.0.md).

**Date:** 2026-10-19 · **Branch:** `v2.5-dev` → `main` · **Previous release:** `v2.4.0` (`28e6bb9`)

> This is not "yet another linter". Every claim below has machine evidence: either
> `trusted: 0 | holes: 0` in the proof checker, or a run that is **able to fail** (can-fail), or a
> Lean 4 theorem. Numbers that could not be measured are marked as unmeasured — they are not here.

## What changed: v2.4.0 → v2.5.0

| Metric | v2.4.0 | v2.5.0 |
|:--|--:|--:|
| Zig core tests | 299 | **401** (393 passed + 8 skipped, 0 failed) |
| KERN-Next | 38 | **53** |
| The test catalogue | 337 | **424** |
| Lean 4 theorems | 42 | **120** in 8 files (0 errors, **0 sorry**) |
| Mutations (canonical slice) | 95.0% (38/40) | **100.0%** (40/40) |
| Mutations (full barrage) | not run | **1345 / 1345 = 100.0%** (21 files) |
| Can-fail | 82/82 CHECK | **128/128 CHECK**, 144 non-vacuous cases, 0 vacuous |
| Proof forgeries | 30/30 | **40/40** rejected (QF_LIA, QF_S, IEEE-754) |
| Contract languages | 4 | **7** (+ `.ts`, `.js`, `.go`) |
| MCP tools | 5 | **8** (+ xray, verify_action, rlvr_reward) + annotations |
| WebAssembly | none | **`kernc.wasm`** (86 953 B; 5 `kern_wasm_*` functions including `verify_proof`; 7 export entries with `memory`/`__stack_pointer`) |
| Cross-architecture | 240 (a stale log) | **393 passed / 8 skipped / 0 failed** (ARM64 + PPC64 BE) |

## Eight echelons (40 items)

1. **Core (L3–L4)** — a built-in Fourier–Motzkin solver (`builtin_lia.zig`, 100 systems against Z3,
   0 divergences), SAT-model checking inside Zig, `musl abs.c` moved from `SKIP` to **PROVEN**
   (51 steps, `trusted: 0`), protection against a `let` bomb, counterexample minimisation, 64-bit
   admission code, a Z3 capsule (`RLIMIT_FSIZE = 0`, environment scrubbing).
2. **The container and witnesses** — Proof-Carrying `.kimg` (verifying an embedded proof **without
   Z3**, `PATH` may be empty), decay of stale witnesses (`T → N`), a Merkle chain of the verdict
   journal, a Bit-Rot Guard.
3. **Autopilot without contracts** — `--xray` (dead branches, redundant guards, crash paths, bounds,
   McCabe complexity), `--gen-tests`, `--infer-requires`, `[SUGGESTED FIX]`, `--simplify`, `--explain`,
   `--pr-summary`.
4. **Mathematics** — loops (`invariant`/`decreases`, Floyd's 4 obligations), array bounds without
   annotations, **IEEE-754 NaN** and **QF_S** with `trusted: 0`, state invariants.
5. **Breadth** — 7 languages, one-word presets, anti-arbitrage (DeFi), double charging, FFI
   boundaries, SQL/RLS, tariff matrices.
6. **The AI shield** — anti-cheat (`__eq__`, `sys.exit`, `mock`, overfitting), `--audit-mcp` + a schema
   lock, `@kern:secret` (2-safety), the Belnap swarm.
7. **Paradigms** — the Action/FinOps Firewall, contradiction hunting in documents, the RLVR reward
   oracle, a field `bug_hunter`.
8. **Packaging** — WASM, interactive `--html`, `kernc grep` over `.kimg`, 8 MCP tools, `install.sh`,
   `tests/fuzz_corpus/`, `--audit-repo`.

## Defects found by these very tools

The full journal is `docs/CAPABILITY_STATUS.md` (§6c–§6d) and `docs/METRICS.md` (§70–§116):
**#123–#184**. Three examples of "a green CI is not correctness":

* **#155** — the proof checker **accepted a forgery**: renaming a step's definition `@x147 → @x9` gave
  `farkas 3 → 0, trusted: 0, rc=0`. Fixed: a broken `@xN` reference is a refusal.
* **#166** — `builtin_lia` chose a variable with a zero coefficient → a false `unknown` in
  `kernc.wasm` where the CLI answers `SAT`.
* **#173** — the witness fuse **accused the harness itself** (the baseline contained artefacts the run
  rebuilds; the snapshot was overwritten mid-run). Now the snapshot is write-once, the products are
  excluded, and a dirty start → `rc=3`.

## How to verify the release

```bash
# 1) download and verify the binary
curl -fsSLO https://github.com/newmathphys/kern/releases/download/v2.5.0/kernc-x86_64-linux-musl
curl -fsSLO https://github.com/newmathphys/kern/releases/download/v2.5.0/SHA256SUMS
sha256sum -c SHA256SUMS
./kernc-x86_64-linux-musl --version

# 2) verify the attestation (Ed25519, no external services)
python3 tools/slsa_provenance.py --check      # АТТЕСТАТ ВАЛИДЕН

# 3) make sure the gates are able to fail (that is the point of can-fail)
python3 tools/canfail.py --check-anchors
```

## Honest limitations

* The extractor works on a **subset** (linear arithmetic, `if/else`, machine bounds); everything else
  is a `SKIP` with a reason, not "proved".
* For Python there is no type information: an attribute may be modelled as `Int`.
* The proof checker is conservative: an uncovered rule yields `trusted > 0`, and that is **never**
  passed off as `trusted: 0`.
* `align(32)` in `blake3_simd8` **did not** produce a measurable speed-up (2.42 vs 2.41 GB/s) — it is
  kept as a harmless edit, with no claim of a win.
* `tools/kern_contracts.py` contained 52 duplicate definitions (defect **#174**). **CLOSED**: all
  shadowed copies removed (**52 → 0**, −2003 lines), `tools/dup_defs_guard.py` pinned at baseline
  **0**; on the way a second `if __name__ == "__main__"` was found (it called `main()` before the
  functions in the second half of the file were defined — hence the earlier `NameError: cmd_xray`) and
  the `_xray_clike_file` routing was restored (in an earlier copy of `cmd_xray` it was newer, but the
  DEAD late one executed — C-like files simply were not scanned); restructuring the file is separate
  work.
* The licence is **PolyForm Noncommercial 1.0.0** (source-available): commercial use requires a
  licence from the rights holder.
