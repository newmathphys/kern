# Compatibility policy (release cadence and supported environments)

`matrix-check` reports what this machine has. This page states what KERN **supports** — and the
same ranges are enforced in `tools/env_snapshot.py` (`SUPPORTED`), so a machine outside them
fails the gate instead of producing numbers nobody can compare.

## 1. Supported ranges

| Tool | Range | Where it matters |
|---|---|---|
| **Zig** | `0.17.x` — **exact** | the core (`kernc`) is built with it; 0.13 breaks the build (`root_module`) |
| **Python** | `>= 3.11` | control runs, gates, `tools/` |
| **gcc** | `>= 11` | `confirm_c` — `-fsanitize=signed-integer-overflow` must be available |
| **rustc** | `>= 1.70` | `confirm_rust` — edition 2021 probe crates |
| **z3** | solver of any recent version, CLI **or** `z3-solver` module | `xray`/`live_replay`; absence is a `SKIP`, not an error |

Outside these ranges the project makes **no claim**: numbers may differ, and `matrix-check`
refuses.

## 2. Cadence

| Event | Trigger | What ships |
|---|---|---|
| **Patch** (v2.8.x) | a defect in KERN itself, or a precision fix | code + can-fail case + regenerated contract/evidence/matrix |
| **Minor** (v2.9.0) | a release decision: new detector/law, or widened `SUPPORTED` | changelog entry **first**, then code, then artefacts |
| **Baseline tag** | after a clean-clone run of all gates | annotated tag `baseline-YYYY-MM-DD` |

A release is cut only from a commit where a **clean clone from GitHub** passes every gate —
locally green is not evidence (it caught four defects in this session that local runs missed).

## 3. Acceptable drift vs degradation

| Change | Verdict |
|---|---|
| `SKIP` appears with a **named reason** because a tool is absent | **acceptable** — the contract working |
| `skipped`/`checked` ratio changes **without** a code change | **degradation** — investigate before releasing |
| a new `CONFIRMED` finding, reproduced physically | acceptable; it is a finding, add a case |
| a new `CONFIRMED` from a **shape match** only | **not acceptable** — must stay `LAW_CANDIDATE` |
| `out_of_policy` non-empty | **release blocked** |
| contract/evidence/matrix differ from the tree | **release blocked** |

## 4. What is versioned together

`facts.json` (numbers) → `CONTRACT.md` (claims) → `evidence/index.json` (traces) →
`COMPATIBILITY.md` (environment) → `scorecard.json` (passport). All five are generated and each
has a gate; a release note that disagrees with any of them is a defect, not a wording issue.
