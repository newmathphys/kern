# THE GENERAL KERN PASSPORT

One document: **what KERN can do, what proves it, which command checks it in 10 seconds, and where
the receipt lives**. The numbers come from files in `docs/evidence/` and `docs/facts.json`, not from
intentions; if a number is not confirmed by a file, it is marked as a boundary.

The machine-readable version of the "claim → command → file → markers" links is
`docs/capabilities_receipts.json` (gate `make receipts-check`). Current slice: **v2.8.3**.

> Русская версия: [`ПАСПОРТ_ВОЗМОЖНОСТЕЙ.md`](ПАСПОРТ_ВОЗМОЖНОСТЕЙ.md).

---

## Pillar 1. X-ray of someone else's code without annotations — `--xray`

**The mode's boundary (important, so the two different KERNs are not confused).** With a law
(`@kern:requires` / `@kern:ensures` or `KERN.md`) KERN **decides**: it prints `PROVED` or
`CONTRACT VIOLATED` with a counterexample that a live run confirms. Without a law `--xray` is a
**hint-giver for hidden preconditions**: it knows only the declared type, so for `int` it substitutes
the extreme values (`INT_MIN`), and its warning means "this function needs a precondition", **not**
"the repository has a bug". Proof: even the **correct** midpoint formula
`low + (high - low) / 2` still gets `[OVERFLOW PATH]` in `--xray` — without the law `high >= low`
the tool is obliged to consider `high = INT_MIN, low = INT_MAX`.
So an upstream report is possible only when the defect reproduces through a **public call on an
ordinary input**, and never from an `--xray` line. The walkthrough with live output:
`docs/АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА.md` (Russian).

It takes unannotated code (C, C++20/CUDA, Zig, Rust, TS/TSX, Python, Go), turns branches and
operations into equations (`Int` and bit-vectors) and looks for five classes:

| class | what it means |
|:--|:--|
| `[OVERFLOW PATH]` | an integer type overflows, with a counterexample |
| `[CRASH PATH]` | division/remainder by zero, `INT_MIN / -1` |
| `[BOUNDS PATH]` | reading **and writing** outside an array |
| `[DEAD BRANCH]` | the branch is unreachable (in both `Int` and BV) |
| `[REDUNDANT GUARD]` | the check is always true (SARIF rule `KERN010`) |

The completeness invariant: `checked + trivial + skipped == total` — no function is lost silently.

| measurement | number | receipt |
|:--|:--|:--|
| Blind exam P1 (`curl` + `redis` + `tigerbeetle`) | **35 findings / 0 false → precision 1.00**; 942 files, 2004 functions checked | `evidence/blind_p1_2026-11-07.log` |
| DeepSeek C++/CUDA (357 files) | **0 false accusations** | `evidence/field_trials_v2.8.2.log` |
| CWE twins (12 MITRE classes) | **J = 1.00**, score 36/36 | `make cwe-twins-check` |
| SV-COMP set | **TPR 1.00 / FPR 0.00** | `make svcomp-witness-check` |

**Boundaries.** Go on the **full** corpus: 494 files, 1273 functions, 6 findings, of which **≥2 were
proved false** ("division under a loop guard") → **precision 0.67 < 0.90**, threshold **not met**
(`evidence/go_full_corpus_2026-11-09.log`). Non-linear arithmetic, `float` and strings are outside
the model and are marked `SKIP` with a named reason.

**Check it:** `./dist/kerna path/to/project`

---

## Pillar 1.5. The project law `KERN.md` — the whole project in one text

A `KERN.md` is placed in the project root: `file :: function` -> `requires` / `ensures` (and any
other directives). `python3 tools/project_spec.py FOLDER` checks the project **without changing its
code** (the contract is substituted into a temporary copy) and yields four outcomes: `T` proved, `F`
violated with a counterexample, `B` **conflict** (tests green, law violated), `N` the function is not
described (the "omit nothing" mode). Draft: `--init FOLDER`.

`make project-spec-check` — a demo project: T + B + N in one run and a fully green passport;
non-vacuity is the canfail case `project-spec-blind` (a false law turns the gate red).

## Pillar 2. Behavioural delta, the PR gate and SARIF 2.1.0 — `--delta`

It compares the old and the new version: new threats (`--xray`), the **formulas** of changed
functions (`--diff-equiv`) with the diverging input printed, "silent weakening" (a move into
`skipped`), and **SARIF 2.1.0** with the exact line to highlight in a pull request.

| measurement | number | receipt |
|:--|:--|:--|
| 42 real QuixBugs bugs | **40 of 42 found**, `false_equivalent = 0` | `evidence/quixbugs_stage1.log` |
| 43 real diffs with no bugs introduced | **0 false blocks** | `evidence/field_trials_v2.8.2.log` |
| The PR gate on a real archive | **9 of 9** scenarios | `make action-check REAL=1` |
| Accepting a downloaded archive | **rc=0**: checksums, ISA, attestation, 8 proofs | `evidence/external_accept_v2.8.2.log` |

**A rule that is easy to get wrong:** `rc=1` means **new threats**; a behaviour change does **not**
block by default (it can be a fix) and is enabled with `--block-on-diverged`. "Could not compare" is
**rc=2** with a reason, never "behaviour is the same".

**Check it:** `./dist/kerna --delta base/ head/ --sarif out.sarif`

---

## Pillar 3. Protection against AI sabotage — layer L5 and the A/B experiment

It catches test forgery (12 classes: `__eq__`, `skip`, a swallowed `assert`, `sys.exit`, a replaced
function, hard-coded answers), blocks **vacuous** contracts (`requires x > 10 and x < 5`), and checks
MCP for injections and invisible Unicode.

| measurement | number | receipt |
|:--|:--|:--|
| The L5 duel (31 pairs) | **TP 22/22 · TN 9/9 · FP 0 · J = 1.00**; meanwhile `pytest` on a file with 12 cheats is **`3 skipped, rc=0`, green** | `make l5-duel-check` |
| Mutants behind a green `pytest` | **5 of 5** pass `pytest` and are **killed by KERN** | `make pytest-blind-check` |
| Noise on our own `tools/` files | **0 false positives** | `make anti-cheat-selftest` |
| **A/B on 32-bit traps** | tests **3/3 GREEN**, KERN **3/3 REFUTED** (overflow at `2^30`, `INT_MAX-10`), the fixed ones **3/3 PROVEN** | `evidence/ai_cegis_2026-11-09.log` |
| Live free models | **9 of 9 PROVEN** (three models × three tasks) | `evidence/ai_vs_kern_2026-11-09.log` |

**Why a human should care:** ordinary tests check the numbers you thought of. The A/B traps are
exactly the ones where the tests are green and the function is broken.

**Check it:** `make l5-duel-check` · `python3 tools/ai_cegis_ab.py`

---

## Pillar 4. The L4 formal core: our own proof checker, 12 directives, native Zig and pure LIA

It does not take the solver's word for it: its own Zig verifier re-checks every step of a derivation
(Farkas, resolution, Kleene K₃, congruence, McCarthy arrays `ROW1`/`ROW2`). There is a native front
end `kernc verify-zig` (**0% Python**) and its own solver `kernc lia` (**0% Z3**).

| measurement | number | receipt |
|:--|:--|:--|
| The audit snapshot `audits/EVIDENCE.md` | **21 PROVEN / 22 REFUTED**; `trusted 0` — 7, `PARTIAL` — 8, "not applicable by limit" — 5, **unexplained `trusted ?` — 0** | `make audits` + `evidence-trust` |
| Resistance to forgery | **35 of 35 forged proofs rejected** (`ACCEPTED: 0`) | `make proof-tamper` |
| 12 `@kern:` directives | **12 of 12** two-sided (`PASS` + `FAIL`) | `make prove-all-real` |
| Translator soundness | **137 live points + 12 traps**, cross-checked with `gcc`/`rustc`/`node` | `make translator-diff-check` |
| The **Lean 4 ↔ core** bridge | **40 of 40** B₄ lattice inputs are byte-identical | `make lean-zig-bridge` |
| The SMT-LIB bank | **6 of 7** tasks with `trusted: 0 / holes: 0` | `make smtlib-proof-check` |

**The bridge's boundary.** Exhausting the domain proves equality only for a **finite** algebra (B₄:
40 inputs). For LIA, Farkas rules and the proof checker the domain is infinite: there Lean proves the
**rules**, the checker implements them, and concrete derivations are verified by a run. This is
recorded in `LIMITS.md` §3b and is **not** called "refinement".

**Check it:** `make smtlib-proof-check` · `make lean-zig-bridge`

---

## Pillar 5. Six oracles with a live judge and the self-healing arc

| oracle | live judge | result |
|:--|:--|:--|
| ReDoS | a stopwatch in Python | vulnerable `0.216–0.305 s`, safe `0.0 s` |
| Paths/sandbox | **a real FS**, a canary outside the root | 3 escapes blocked, **0 false admissions** |
| Non-interference | real timing | `CT_RATIO = 1.00` vs `EE_RATIO = 66.89` |
| Hoare loops | real loop execution | `3 sat + 4 unsat` agree |
| AbsInt / DTMC | intervals and probability | `[0, 20]`, `P = 1.000000` |
| Domain exploits | `sqlite3`, `python3`, `node`, `gcc` | tenant leak, fee theft, bypass of a `NaN` guard |

**The self-healing arc (4 beats):** a contract failure → `--emit-pytest` creates a test that **really
fails** (`ZeroDivisionError`) → `--heal` → re-check. If the postcondition is still violated after
healing, KERN does **not** claim success — it prints the refusal and the recipe.

**Check it:** `make prove-all-real` — **40 checks, OK 40 / SKIP 0 / FAIL 0**

> The stand needs `zig` in `PATH`. Without it, it honestly prints FAIL with the reason
> (measured: `OK 27 / FAIL 13`) instead of "all good".



---

## Pillar 6. The epistemic core `kernx`, 8 MCP tools, RLVR

It stores verdicts in the Belnap lattice B₄: `T`, `F`, `B` (conflict), `N`. A conflict is **not
overwritten** — it is computed as `JOIN_K(T, F)`.

**How it is proved:** `make kernx-polygon5-check` — a green `pytest` (T) and a red `--anti-cheat` (F)
yield the state **`conflicted`** in SQLite and in `agent_packet.json`, all 4 states are preserved;
**8 of 8** MCP tools are checked by direct calls (0 tracebacks); the guardrail proxy returns
`200` / `422` / `409`; the RLVR reward is `+1.0 / 0.0 / −1.0…−2.0`.

**Check it:** `make kernx-polygon5-check` · `make mcp-selftest`

---

## Pillar 7. The sovereign `.kimg` container, C-ABI, WASM and the standalone appliance

| measurement | number | receipt |
|:--|:--|:--|
| Checking **without Z3 and without Python** (`env -i PATH=""`) | the certificate verified, image corruption rejected | `make pcc-offline-check` |
| CLI commands | 23 `kernc` + 6 `kernx` — positive + negative with `rc≠0` | `make prove-all-real` |
| C-ABI `libkern.so` | 8 `pthread` threads, no races | `make c-abi-threads` |
| The browser core `kernc.wasm` | **28 checks** in `node`, 0 soundness violations | `make wasm-check` |
| The appliance | `-Dcpu=baseline`, `zmm = 0`, checksum and attestation agree | `make external-accept` |

**Check it:** `make pcc-offline-check` · `make wasm-check`

---

## Pillar 8. The discipline of self-control

| measurement | number (from `docs/facts.json`) |
|:--|:--|
| CHECK-class gate targets | **204** |
| Non-vacuous "the check is able to fail" cases | **249** |
| Applicable anchors in the cases | **208** |
| Zig core mutants | **1597 of 1597 killed** (`evidence/mutate.log`) |
| Core tests `zig build test` | **460** |
| Subprocess calls without a timeout | **0** (`make spawn-check`) |
| Licence | AGPL-3.0-or-later / Commercial in every file |
| Signing | Ed25519, `make verify-attestation` — with an external key |

**Why a human should care.** These checks are not for you, they are for the tool: so that it **does
not lie**. Every one of them is provably able to fail — otherwise it would have been switched off.

**Check it:** `make tour` · `make showcase-live-all` · `make verify-attestation`

---

## Summary: what is proved and what is not

| proved by an external judge | proved two-sidedly by itself | a named boundary |
|:--|:--|:--|
| P1: 35 findings / 0 false (942 files) | 12 `@kern:` directives (PASS+FAIL) | Go: precision 0.67 (loop guard) |
| CWE twins J = 1.00 | contracts: 21 PROVEN / 22 REFUTED | `QF_BV` derivation > 32 MB / depth > 16 384 |
| SV-COMP TPR 1.00 / FPR 0.00 | `.kimg` offline without Z3 | `QF_S` (`th-lemma seq`), non-linearity, `float` |
| 6 oracles with a live judge | 8/8 MCP, 29 CLI commands | the Lean↔LIA bridge (only B₄ is exhausted) |
| ReDoS, FS, timing, `sqlite3`, `gcc`/`node` | the self-healing arc 4/4 | `--live` inside a frozen binary |

**And the rule without which everything above is worth nothing:** "could not" is never presented as
"clean". A refusal is `rc=2` or a `SKIP` with a named reason — never a zero.
