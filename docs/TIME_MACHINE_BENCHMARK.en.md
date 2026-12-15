# TIME MACHINE BENCHMARK — refactoring equivalence, measured

**The idea.** A human or an AI agent rewrote a function "more cleanly". The tests are green. The
question is: **is the behaviour the same?** There is no law to write — it is universal:

```
∀x: f_old(x) == f_new(x)
```

Here is what was measured today, with one command.

> Russian original: [`TIME_MACHINE_BENCHMARK.md`](TIME_MACHINE_BENCHMARK.md).

## The command

```bash
python3 tools/migration_bench.py                     # built-in pairs
python3 tools/migration_bench.py old.py new.py       # your own pair
```

The output (verbatim):

```
вердикт          кейс                                       detail
ЭКВИВАЛЕНТНО     чистая переписка clamp                     [EQUIVALENT] clamp_value: рефакторинг
                                                            математически эквивалентен на всём домене Z
РАСХОЖДЕНИЕ      переписка с переставленными границами      [DIVERGED] clamp_value: РЕФАКТОРИНГ ИЗМЕНИЛ ПОВЕДЕНИЕ
```

The counterexample for the second pair (printed by the tool and checked in `python3`):

```
[КОНТРПРИМЕР] lo = 1, hi = -1, x = 0:  res_old = 1, res_new = -1
python3:        old = 1 | new = -1 | расходятся: True
```

**Why this matters:** on the normal domain (`lo < hi`) both versions agree and the unit tests are
silent. The divergence lives on **inverted bounds** — exactly the class an agent does not check and a
human does not notice in a diff.

## A boundary measured on a live example

The first version of the stand used a "discount" `amount * rate` and got:

```
[!] нет одноимённых функций в подмножестве — сравнивать нечего
    причины: apply_discount: нелинейное умножение
```

That is, `--diff-equiv` covers **bounds, thresholds, branches, comparisons, `div`/`mod` by a
constant**, but not a product of two variables. The stand prints that as `НЕ СРАВНИМО` ("not
comparable") — and not as "equivalent".

## What is needed to run the four experiments from the plan

| Experiment | What it requires from us | Status |
|:--|:--|:--|
| 1. A blind audit of real `refactor` commits | a clone with history (`git clone` without `--depth`), BEFORE/AFTER extracted into two files, the stand run | **not done**: in that session the repositories were downloaded as tarballs without history |
| 2. Breaking IAM/RBAC via Belnap | translating JSON policies into SMT + `JOIN_K(T,F)=B`; we have `[B] CONFLICT` on KERN.md, but not on IAM | **not done**, a policy → formula mapper is needed |
| 3. RLVR against "cheating" | 30 tasks + an agent; we have `--anti-cheat`, `contracts.lock`, `rlvr_oracle_check.sh` | **not done**: a run with a live model is needed (in that session the models timed out) |
| 4. DeFi rounding (`no_arbitrage`) | an AMM function + the law "splitting gives no more" | **a demo exists** in `no_arbitrage` (the splitting exploit `a1=100, a2=1` was found), but not on a real contract from an audit |

## Attempt #1 on REAL history (archetype-py, 32 commits to `check.py`)

Cloned with history (`--depth 80`), took real "before/after" pairs:

| Pair | Result | What it means |
|:--|:--|:--|
| `check.py` `bd62b86~1` -> `bd62b86` (1033 -> 1034 lines) | **`UNKNOWN` — our defect** | the tool **crashed**: `TypeError: NoneType is not a container`; the function body was not extracted, and the code went into it as if it were a string. Fixed (`#625`): now `[SKIP] ... body not extracted` instead of a traceback |
| the same pair after the fix | `NOT COMPARABLE` | not a single function of the pair fell into the subset (dataclasses, decorators, non-linear arithmetic) |
| `config.py` `ef4ee38` -> `582f4e0` | `NOT COMPARABLE` | "no same-named functions in the subset": the file grew from 1 to 10 functions |

**The conclusion that must be accepted:** "a blind audit of arbitrary refactor commits" **does not
work as advertised** — not because the engine is bad, but because an arbitrary pair of commits rarely
contains THE SAME function inside one subset. A real benchmark needs selection: first find commits
where one specific function changed as a whole within linear arithmetic.

What the attempt *did* give is something synthetics cannot: **a live crash on a 1033-line file**, which
CI did not have (its examples are small).

## The honest bottom line

- **Works and is measured:** refactoring equivalence — `EQUIVALENT` with a certificate or
  `DIVERGED` with a concrete input, without a single human annotation.
- **Not done:** real historical commits, IAM policies, a run with a live model, an audit of a real
  DeFi contract. Each item needs data that was not available in that session.
- **Not promised:** "it will find any broken refactoring". Non-linear arithmetic is outside the
  subset, and the stand says so out loud.

