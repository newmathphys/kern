# KERN v2.10.0

> Русская версия: [`RELEASE_NOTES_v2.10.0.ru.md`](RELEASE_NOTES_v2.10.0.ru.md).

The release where **one engine answers every proof question**, a **P0 soundness hole
is closed**, and the **MCP server works in all 9 tools** (two were broken in v2.9.1).

## 1. One DAG engine behind `kernc prove`, `check-proof`, PCC and MCP

Before: two checkers lived side by side — the legacy clause-based one and the DAG
checker — and they disagreed on VALID proofs (measured: `rii_d6_scales_dimensions.smt2`
was `PROOF PARTIAL, trusted 3` on one path and `trusted 0` on the other).

Now there is one switch (`KERN_OLD_ENGINE=1` brings the old path back for one session)
and one meaning of the verdict. Measured on the RII fixture: **35/35 steps,
`trusted: 0`**, and `tools/proof_parity.py --strict` reports **0 blockers**.

What makes the DAG path catch up with the legacy one:

- `th-lemma` integrality tightening (Int only, fail-closed) and `and-elim`;
- array axioms ROW-hit / ROW-else;
- constant folding, `normCmp` normal form chosen by the atoms actually available;
- `asserted` comparison up to constants, `ite` lifting;
- **`define-fun` unfolding** (see §3).

## 2. P0: two `@kern:ensures` no longer hide each other

Before: with several postconditions the extractor kept only the **last** one, so a
function with two `@kern:ensures` got `[PASS]` even when the first was violated —
a false «proven». Now they are conjoined with `and`. The gate
`make multi-ensures-check` is non-vacuous: it fails on the old behaviour.

Same class, also fixed:

- `->` and unknown identifiers in a contract now produce a **named** refusal
  (`rc=2`, with line and identifier) instead of a traceback or a silent skip;
- `kernc audit -h/--help` prints help; any non-flag argument is `rc=2`.

## 3. `evm-proof-check` is green for the first time: 3/3, `trusted 0`

Measured before the fix (and on v2.9.1, and on `main` before this cycle):
`[ПРОВАЛ] EVM DIV(a, 0) = 0` — the solver's proof was **correct**, but the
`asserted` step carried the *unfolded* definition while the assertion in the formula
was written as a **call**. Cause: Z3 substitutes the body of `define-fun` into its
own proof.

Now `define-fun` is unfolded before the texts are joined (`collectDefFuns` +
`expandDefFuns`, argument substitution by **tokens**, arity checked, depth limited),
`div`/`mod` are folded on constants with the **Euclidean** SMT-LIB semantics
(`(div (- 7) 2) = -4`, `(mod (- 7) 2) = 1`), and `asserted` comparison accepts
numbers written differently (`-2147483648` vs `(- 2147483648)`) plus symmetry of `=`.

```
make evm-proof-check → [OK] 3/3, trusted=0, holes=0, rc=0
```

## 4. MCP: 9/9 tools, and the flag list can no longer drift

Before: the MCP server passed a **hand-written** flag list to the extractor; two of
nine tools were broken. Now the list is built from the extractor's own `argparse`
(52 flags), and `make mcp-all-tools-check` exercises every tool.

## 5. `z3-solver` stays at 5.3.1.0 — 5.4.1.0 was REJECTED on evidence

Dependabot offered `5.3.1.0 → 5.4.1.0`. The first pass looked green (tests,
`proof-tamper` 40/0, translator 137/137, cwe-twins 12/12, deal 4/4, audits 30/15/0,
evm 3/3, PROVEN 20 = 20), but `proven-regressions` caught what that set missed:

- `--diff-equiv` on an **equivalent** refactoring returns `[EQUIVALENT?]`
  (the proof is not accepted) instead of `[EQUIVALENT]`;
- deeper: `kernc prove` **panics** — `index out of bounds: index 2863311530
  (0xAAAAAAAA…), len 374` inside `verifyWithDag → verifyDagPair`.

On 5.3.1.0 the same files give `[EQUIVALENT] clamp` and `proven_regressions` 42/0.
So the pin stays at **5.3.1.0**. Leaving this in the release notes on purpose: a
solver bump is part of the evidence chain and must be checked by **all** gates,
including `proven-regressions` and `real-cases`.

## 6. CI hygiene and the 6.4 GB `/tmp` leak

- `canfail` now traps `SIGTERM/SIGINT/SIGHUP` → `SystemExit`, so `finally` runs and
  worktrees are removed; `git worktree prune --expire=now` is called; the temp-dir
  harness checks dangling worktrees and `/tmp/kern-canfail-*` older than 30 min.
- Dependabot PRs applied on the current `main` (all four were based on 2026-11-28,
  493–829 commits behind): `codeql-action` 3 → 4, `actions/cache` 4 → 6,
  `upload-artifact` 4 → 7.
- Two `canfail` cases that had gone vacuous were fixed at the root: `grep-arrays`
  now renames ARRAY tests in all `src/**/*.zig`, `smtlib-proof-depth` runs the
  legacy parser explicitly, and `evm-fundef` mutates the **current** place
  (DAG unfolding) instead of the legacy `loadFunDefs`.

## Known limitations (not regressions)

- **`#345`:** `kernc prove` on `audits/smt2/binary_search_mid_safe.smt2` (QF_BV,
  proof deeper than 4096) does not finish within 120 s. Reproduced on `d2e66172`
  **without** this cycle's changes — a DAG-path defect, not in `ci.sh`.
- The DAG checker should never **panic** on a valid proof; the path that reproduces
  it is Z3 5.4.1 (`/tmp/real_eq.smt2`). Tracked as a debt.

## How to verify (every number is a command)

```bash
make proof-tamper            # 40 forged proofs, 0 accepted
make evm-proof-check         # 3/3 identities, trusted 0, rc=0
make proven-regressions-check # 42 two-sided controls, 0 failures
make multi-ensures-check     # non-vacuous: fails on the old behaviour
make mcp-all-tools-check     # 9/9 MCP tools
python3 tools/proof_parity.py --strict   # 0 blockers
bash tools/version_check.sh  # 16 version surfaces, one version
```
