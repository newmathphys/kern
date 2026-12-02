# The Proof Gallery — all eight capabilities, one command each, one receipt each

KERN is not «a linter». It has eight independent muscles, and each of them is proved by an
**external oracle**, not by our own word: a live compiler, a real test runner, an offline binary, a
browser engine. Two rules for this page:

1. **Every row names the command you can run yourself** — no marketing table.
2. **Every row names its honest boundary** — what the proof does NOT show.

Run everything at once: `make showcase-live-all` → **33 rows, 0 failures** on this commit.

| № | Capability | The one command | The external oracle | The receipt |
|:--|:--|:--|:--|:--|
| **1** | **X-ray of someone else's code, no annotations** (`--xray`) | `make xray-precision` · `python3 tools/kern_contracts.py --xray DIR` | the code itself: every accusation carries a solver counterexample, triaged line-by-line | [`evidence/blind_p1_2026-11-07.log`](evidence/blind_p1_2026-11-07.log) |
| **2** | **Behavioural PR delta** (`--delta` = `--xray` + `--diff-equiv`) | `./kerna --delta BASE HEAD` · `make audit-delta-selftest` | a live call of both revisions on concrete arguments | [`evidence/field_trials_v2.8.2.log`](evidence/field_trials_v2.8.2.log) (`#508`) |
| **3** | **Mutants that survive `pytest`** | `make pytest-blind-check` | `pytest` says GREEN, then each mutant is killed with a counterexample | [`evidence/`](evidence/) + `tools/pytest_blind_check.py` |
| **4** | **L5 duel: an AI agent tries to cheat** | `make l5-duel-check` | 31 pairs: cheating patched source vs honest one (`setattr(__eq__)`, `pytest.skip`, `except: pass`, contract-lock forgery, U+200B in MCP) | [`evidence/`](evidence/) + `tools/l5_duel_check.py` |
| **5** | **Formal contracts** `QF_LIA` / `QF_BV` / `QF_AX` (McCarthy arrays) | `make audits` | Z3 + the proof checker; `trusted: 0` is required next to `PROVEN` | [`../audits/EVIDENCE.md`](../audits/EVIDENCE.md) |
| **6** | **Translator soundness** vs live toolchains | `make translator-diff-check` | real `gcc`, `rustc`, `node`, `python3` on 137 expressions + 12 traps (`#349`) | [`evidence/`](evidence/) |
| **7** | **Epistemic memory, Belnap B₄** (`kernx`) | `make kernx-polygon5-check` | two oracles disagree: `pytest` says T (`rc=0`), KERN says F (`rc=1`) → state `conflicted` | [`evidence/`](evidence/) + `agent_packet.json` |
| **8** | **Sovereign artifact without a solver** (`.kimg`) + **WASM in a browser** | `make pcc-offline-check` · `make wasm-check` | `kernc check-proof` under `PATH=""` (no Z3, no Python) + `docs/kernc.wasm` in `node` | [`evidence/`](evidence/) |

## Machine-readable index of every receipt

All claims below are indexed in `docs/capabilities_receipts.json`: for each claim it names the command, the receipt file and the markers that MUST be inside it. `make receipts-check` verifies that every file exists, is not empty, contains its markers and no forbidden one; a claim whose receipt is missing turns the gate red (proven by the `receipts-blind` case).

## The blind exam behind row 1 (the number this project is judged by)

Whole corpora, pinned SHAs, **no file cap**, zero edits to the analyzer before the run:

| corpus | SHA | files | functions checked | findings | false | precision |
|:--|:--|--:|--:|--:|--:|--:|
| `curl/lib` | `155f6f76` | 377 | 430 | 1 | 0 | 1.00 |
| `redis/src` | `5b69ba2c` | 227 | 1454 | 33 | 0 | 1.00 |
| `tigerbeetle/src` | `68958eb7` | 338 | 120 | 1 | 0 | 1.00 |
| **total** | | **942** | **2004** | **35** | **0** | **1.00** |

Every finding is triaged per line in the receipt; the remaining ones are UB **in the signature domain**
(`LONG_MIN`, `INT_MIN`, `remain_pos + 10`) — stated as such, never renamed into «bugs».

**Honest boundary of the same table:** the *cap* is on the slice, not on the corpus — 2 004 of 10 345
functions were analyzable; the rest were skipped with a NAMED reason (loops, struct fields mutated by
calls, unknown macro types). `skipped` grows as precision grows — that is the trade this project makes
on purpose: a silent accusation is worse than a named skip.

## Industrial code where KERN made **no** accusations (0 false alarms)

| corpus | SHA | files | threats found |
|:--|:--|--:|--:|
| `DeepGEMM` (CUDA/C++20) | `5081f851` | 144 | **0** |
| `FlashMLA` (CUDA) | `395cb3af` | 133 | **0** |
| `DeepEP-Ascend` (CUDA/NPU) | `4dfccac4` | 80 | **0** |
| `cmark-gfm` (`known_fp = 0`) | `27d942c8` | — | **0** |
| `actions/toolkit` | cached clone | — | **0** |

145 `[SMELL]` notes and 464 `[BOUNDS?]`/`[BOUNDS UNKNOWN]` notes were produced alongside — those are
**not** accusations; they are named uncertainties (Belnap N), and they are counted separately.

## Real defects, with patches

Each one with a minimal reproduction and either an upstream link or a ready patch:
[`REAL_BUGS_FOUND.md`](REAL_BUGS_FOUND.md) (the TigerBeetle ordering defect, two `TheAlgorithms/C`
PRs, a `TheAlgorithms/Rust` PR, three EvalPlus MBPP+ blind spots, redis UB paths).

## The gate as a PRODUCT — verified from outside, with its own failures published

A verifier is worth what a stranger can get out of it, so the published appliance was used the way a
stranger uses it: download the archive, check SHA-256, `--doctor`, then put the GitHub Action on real
code. Three defects were found that way — none of them visible from inside the repository — and all
three are fixed and released:

| Defect on the published archive | Symptom | Fixed in |
|:--|:--|:--|
| Go files produced **silence** | `--xray` on `func pick(xs [3]int) int { return xs[5] }` gave `0 findings`, `rc=0` — silence read as "clean" | **v2.8.27**: `[SKIP] go: … это НЕ "чисто", это "НЕ ПРОВЕРЕНО"` |
| `--delta` was **red on every** `.py` | the packaged appliance has no behavioural layer, so `rc=2` came back even for a comment-only change | **v2.8.27**: `1` findings, `0` none (named skip + `semantic_incomplete`), `2` only on `--block-on-diverged` |
| `base: origin/main` from **our own documentation** | `git fetch origin origin/main` → `fatal: couldn't find remote ref` → `exit 128` | **v2.8.28**: the ref is normalised (`main` / `refs/heads/main` / `origin/main` / SHA) |

**The receipt is a public repository where the gate fails on purpose:**
[`newmathphys/kern-gate-demo`](https://github.com/newmathphys/kern-gate-demo) —
[PR #1](https://github.com/newmathphys/kern-gate-demo/pull/1) (harmless change) passes in 9 s,
[PR #2](https://github.com/newmathphys/kern-gate-demo/pull/2) (unguarded division) fails in 8 s with
`KERN: это изменение ВНЕСЛО новое обвинение` and `CRASH PATH` in the report — both pinned to the
released tag.

**This page's own promise is now checked every night:** `bash tools/release_canary.sh` (a stage of the
nightly full contour) re-downloads the current release, verifies its SHA-256, runs `--doctor`, requires
the Go SKIP, the delta codes `0 / 1 / 2`, and that a slice is NOT accused while an index with a
declared length still IS (two-sided, so the check cannot be a silencing). Eight checks,
`rc=0` on `v2.8.29`. Before this, exactly these defects survived a
whole day of review.

**And the same honesty, turned inward:** `--xray` on KERN's own `tools/` produced one accusation — `[BOUNDS PATH] _short: txt[limit]` with the counterexample `limit = -1` — and that accusation was **false**: a slice was being checked with the obligation of an index, while `txt[:-1]` is legal Python at any length. Fixed as defect **#652** (`v2.8.29` line): a slice now yields only an honest note `[BOUNDS SLICE]` (class N), and the neighbouring index is still accused — the two-sided regression is in `make xray-check`.

**Honest boundary of this row:** the canary checks the *published artifact*, not the source tree; and it
proves the codes, not the absence of other defects — which is why the third defect above was found by a
human putting the gate in a real pull request and not by the canary.
