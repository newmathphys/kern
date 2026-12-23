# KERN in one page: what it checks, why you can trust it, how to see it fail

> Russian version: [`PROOF.ru.md`](PROOF.ru.md).

This is the **proof story**, not documentation. Every claim points to something you can run.

## 1. What it checks

Code written by an AI, in C, Python and Rust, for classes where "looks right" fails:
unguarded indices and division by zero, integer overflow (including `malloc(w*h*c)` in a
32-bit `int`), dead branches, and float/ordering laws (`Eq`/`Hash`, `derive(Ord)`, signed
zero, `NaN`, `partial_cmp().unwrap()`, `chars().nth()`), plus the money law: a split whose
parts do not add up to the whole.

## 2. Why you can trust it — three things that are visible, not asserted

| Claim | Where you can check it |
|---|---|
| The answer has exactly three forms: **proven / counterexample / unknown** | [`CONTRACT.md`](CONTRACT.md) §1 — verdict strings counted **in the code** (23/9/64/17) |
| Every goal is guarded by a case that can fail | [`evidence/index.json`](evidence/index.json) — 228 of 228 CHECK goals have a can-fail case, `unguarded 0`, gated by `--strict` |
| The boundaries are named, not hidden | [`CONTRACT.md`](CONTRACT.md) §3 — five limits taken from `KNOWN_LIMITATIONS.md` |

## 3. How to reproduce — pick the time you have

| Time | Command | What you get |
|---|--:|---|
| 1 min | `python3 tools/hero_path.py` | find → physical reproduction → SARIF → merge blocked, four verdicts |
| 5 min | [`FIRST_RUN.md`](FIRST_RUN.md) | the release appliance on **your** folder, six-line report |
| 10 min | `./tools/ci.sh --fast` | 111 stages, `ВСЁ ЗЕЛЁНОЕ`, rc=0 |
| 10 s | `make evidence-index-check` | 319 goals, 228 guarded, 0 unguarded |

## 4. How to see it fail — three refusals you can trigger

1. **A named skip.** Point it at code using `break`/`goto` or an unmodelled subscript:
   the report says "пропущено" **with the reason**, and does not guess.
2. **A blocked merge.** `audit_delta` returns `rc=2` when a change introduces a finding and
   `rc=0` when it does not (hero path stage 4, measured).
3. **A tripwire.** Break any invariant and its gate refuses: `contract-check`,
   `evidence-index-check --strict`, `matrix-check`, `metrics-guard`. Each of these caught a
   real defect in this repository, most recently from a clean clone.

## 5. Independence — it is not tuned to this repository

Run on a repository we never touched: `DaveGamble/cJSON` @ `6d9f244`, release appliance,
`--sample 25`:

```
рентген : функций 65 | проверено 24 | тривиальных 10 | пропущено 31 | находок 0
ПОЧЕМУ ПРОПУЩЕНО (топ-3):
  - логическое отрицание `!` в форме, которую не переводим × 6
  - синтаксис Python после перевода C-like × 5
  - индекс массива не литерал окна — гард не переводим (#570) × 3
```

Full log: [`evidence/foreign_run_cjson.log`](evidence/foreign_run_cjson.log). Zero findings
and 31 named skips is the honest result — the tool says what it could not do.

## 6. What this environment can and cannot do

[`COMPATIBILITY.md`](COMPATIBILITY.md) is generated and gated: versions, which stages need
z3/gcc/cargo, and which stages must therefore print `SKIP`. A missing tool produces a named
skip, never a false verdict.

## 7. Provenance of the external evidence

24 public reports, **0 false**, **4 fixes merged upstream** (Zed, Woxi,
fast_vector_similarity, Lance), 1 maintainer-closed, and 1 pull request of ours open with all
checks green (bevy #26727). The hunt log with dates, classes and refutations:
[`HUNT_LOG.md`](HUNT_LOG.md).
