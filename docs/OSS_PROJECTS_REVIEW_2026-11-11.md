# Checking other people's projects from the r/opensource "Contributors wanted" thread (2026-11-11)

**The rule this was done by:** we publish nothing and open no reports. The check runs locally, the
code is downloaded into `/tmp` (not `~/.cache` — we are careful with the disk), and any "defect" must
be confirmed by a **live compiler/runtime**, otherwise it stays a hint.

> Русская версия: [`ПРОВЕРКА_ЧУЖИХ_ПРОЕКТОВ_2026-11-11.md`](ПРОВЕРКА_ЧУЖИХ_ПРОЕКТОВ_2026-11-11.md).

## Method

```bash
curl -sSL -o p.tgz https://codeload.github.com/<owner>/<repo>/tar.gz/HEAD
tar xzf p.tgz -C /tmp/p_<repo> --strip-components=1
KERN_DOMAIN_CLAMP=0:1000 python3 tools/kern_contracts.py --xray /tmp/p_<repo>
# then ANY finding is checked: rustc / python3 / node / gcc -fsanitize
```

`KERN_DOMAIN_CLAMP=0:1000` narrows the counterexample search to the working domain and **prints**
that fact (one line per run), so that "0 findings" cannot be read as "clean code".

## Results (measured)

| Project | Licence | Language | Files | Functions checked | Findings | Confirmed defects |
|:--|:--|:--|--:|:--|:--|--:|
| `MossabArektout/archetype-py` | MIT | Python | 64 | 41 / 676 (47 skipped) | 6 (all `SMELL`) | **0** |
| `onyks-os/NetworkSandboxEngine` | MIT | Python | 18 | 15 / 65 (14 skipped) | 4 (+21 `BOUNDS?`, 8 `SMELL`) | **0** |
| `emieks/pencil-puzzles` | MIT | Rust | 153 | 62 / 770 (159 skipped) | 12 (11 `CRASH PATH`) | **0** (see below) |
| `darshi1337/apogee` | MIT | JS | 243 | 127 / 773 (254 skipped) | 1 (`CRASH PATH`) | **0** (see below) |
| `Aletheore/Aletheore` | AGPL-3.0 | Python/TS | 831 (9083 total) | 608 / 8419 (1033 skipped) | 194 hints (41 CRASH, 41 BOUNDS, 9 DEAD, 159 SMELL) | **0 verified** (sample) |

## Two false alarms — in MY tool, not in their code

### 1. A divisor inside an empty range (`pencil-puzzles`, 11 × `CRASH PATH`)

The tool warned: `crates/core/src/grid.rs: neighbours: possible division by zero: cols == 0`.
The code:

```rust
pub fn neighbours(rows: usize, cols: usize) -> Vec<Vec<usize>> {
    (0..rows * cols).map(|i| { let (r, c) = (i / cols, i % cols); /* … */ })
}
```

With `cols == 0` the expression `rows * cols` is zero, the range is **empty**, and the closure body
never executes. Checked with a live `rustc`:

```
cols=0 -> []
cols=2 -> [[0, 0], [0, 1], [1, 0], [1, 1]]
exit=0
```

**Verdict: a false alarm.** The tool's defect class: a divisor taken from a loop bound whose range is
empty when the divisor is zero. There is nothing to tell the author — their code is correct.

### 2. Division by zero in JavaScript is not a crash (`apogee`, 1 × `CRASH PATH`)

```
lib/summarize/mapReduce.js: pickFanIn: possible division by zero: maxChunks == 0
```

In JS `1/0 === Infinity` (checked with `node`) and there is no exception. Moreover the code itself
carries a contract in a comment: "Caller guarantees partialCount > maxChunks". So this is a hidden
precondition, not a crash.

**Verdict: a false alarm** (class "the semantics of division depends on the language"). At most the
author gets the note "the precondition is worth checking at runtime", nothing more.

## What this says about KERN itself

Both cases are real defects of the `--xray` classifier, and they are recorded rather than papered
over:

1. division by the bound of an **empty** range cannot execute — reachability of the loop body is
   needed before `[CRASH PATH]` may be claimed;
2. in JS/Python division by zero is not a "crash" — `Infinity`/`ZeroDivisionError` are different
   things, and the class must be named per language.

Until this is fixed the rule stands: **`--xray` without a law is a hint-giver**, and not a single
line of it goes into a maintainer report or an issue.

## What could be written to the authors (without exaggeration)

- **archetype-py**: "I ran my verifier over 64 files: 0 confirmed defects, 6 complexity remarks
  (`print_results`, CC=32). There are 47 functions my tool honestly skipped with reasons — if you
  are interested I can send the list of reasons: it shows where your code lacks length annotations."
- **NetworkSandboxEngine**: "0 confirmed defects; 21 places where the array length is not statically
  known (these are not errors but points where explicit checks would help)."
- **pencil-puzzles**: "your `neighbours(rows, 0)` is safe — I checked with `rustc`, the range is
  empty. My tool was wrong, and I recorded that on my side. I have no useful report about your code."
- **apogee**: "on JS I have no provable results; the single alarm turned out to be a precondition
  from a comment. For now I have nothing to add to your testing."

## Laws over THEIR functions (this is what KERN exists for)

The file: `examples/oss_laws.py`. The functions are rewritten from the real repositories (the
arithmetic is preserved), with `@kern:requires` / `@kern:ensures` laws next to them.

```
$ python3 tools/kern_contracts.py examples/oss_laws.py
  [PASS] pick_fan_in: ДОКАЗАНО
  [FAIL] pick_fan_in_too_strong: КОНТРАКТ НАРУШЕН
         ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F)
         [КОНТРПРИМЕР] max_chunks = 1, partial_count = 3, result = 3
         [RUNTIME CONFIRMED] нарушение подтверждено и в рантайме (0% ложных срабатываний)
  cell_index (стр. 34): SKIP — нелинейное умножение
  [PASS] violations_total: ДОКАЗАНО
ИТОГО: доказано 2 | нарушено 1 | НЕ РЕШЕНО 0 | ЛОЖНЫХ ТРЕВОГ 0
```

### `apogee :: pickFanIn` (JS, MIT)

The source: `Math.max(2, Math.ceil(partialCount / maxChunks))`, with the contract in a comment
"Caller guarantees partialCount > maxChunks".

| Law | Verdict |
|:--|:--|
| `requires p > m and m >= 1` ⇒ `ensures 2 <= result <= p` | **PROVED** |
| `requires p > m and m >= 1` ⇒ `ensures result <= m` (deliberately too strong) | **REFUTED**: `m = 1, p = 3, result = 3` |

The counterexample was verified independently, in their own runtime:

```
python3: pickFanIn(3,1) = 3 > max_chunks = 1   -> нарушено: True
node   : f(3,1) = 3        f(3,2) = 2
```

What it means for the author: the upper bound `result <= partial_count` holds **always** in the
declared domain (that is proved), while `result <= maxChunks` does **not** hold — and here is the
input: `(3, 1)`. No "possibly", exactly one number.

### `pencil-puzzles :: cell index` (Rust, MIT)

The law `r < rows ∧ c < cols ⇒ 0 <= r*cols + c < rows*cols` — **SKIP: non-linear multiplication**.
An honest reason: the contract path solves linear arithmetic (`QF_LIA`), and a product of two
variables is outside the subset. This is a limitation of the tool, and it is named, not hidden.

### `archetype-py :: sum of violations` (Python, MIT)

`ensures result >= a and result >= b` with `a, b >= 0` — **PROVED** (trivially, but this is a path
check, not a demonstration).

### The conclusion that cannot be avoided

On **their** code KERN produced: one proof, one exact counterexample confirmed in their runtime, and
one honest "outside the subset". That is the difference between a scanner's "0 findings" and a
verifier's work: a law plus an answer that can be checked.

### `archetype-py :: _ensure_workers` (Python, MIT)

The source: `archetype/config.py:57` — on `raw < 1` it raises `ValueError`, on a valid input it
returns the value. Inside the law (`raw >= 1`) the exception branch is unreachable, the transcription
is faithful.

```
[PASS] ensure_workers: ДОКАЗАНО
       [PROOF VERIFIED] steps: 29 | premises bound: 3/3 | mp: 5 | rewrite (linear): 8 | trusted: 0 | holes: 0
[FAIL] ensure_workers_floor_100: КОНТРАКТ НАРУШЕН
       [КОНТРПРИМЕР] raw = 1, result = 1
       [RUNTIME CONFIRMED]
```

So: "the validator does not distort the value and preserves the lower bound" — **proved in full**
(all 29 steps verified, `trusted: 0`), and "the validator raises the value to 100" — **refuted** on
`raw = 1`. The second law I invented myself so that the control is two-sided: without it, `PROVED`
would prove nothing.

### Totals for the laws over their functions

```
ИТОГО: доказано 3 | нарушено 2 | НЕ РЕШЕНО 0 | ЛОЖНЫХ ТРЕВОГ 0 | вне подмножества 1
```

| Project | Law | Verdict |
|:--|:--|:--|
| apogee `pickFanIn` | `p > m ≥ 1 ⇒ 2 ≤ result ≤ p` | PROVED |
| apogee `pickFanIn` | `p > m ≥ 1 ⇒ result ≤ m` | REFUTED `(3,1)` |
| archetype-py `_ensure_workers` | `raw ≥ 1 ⇒ result == raw ∧ result ≥ 1` | **PROVED, `trusted: 0`** |
| archetype-py `_ensure_workers` | `raw ≥ 1 ⇒ result ≥ 100` | REFUTED `(1)` |
| archetype-py sum of violations | `a,b ≥ 0 ⇒ result ≥ a ∧ ≥ b` | PROVED |
| pencil-puzzles cell index | `r<rows ∧ c<cols ⇒ …` | SKIP (non-linear) |



### `archetype-py :: new_violations` (Python, MIT) — the second full certificate

The source: `archetype/check.py:183` — `ViolationCounts(total=total, new=total - suppressed, …)`.

```
[PASS] new_violations: ДОКАЗАНО
       [PROOF VERIFIED] steps: 53 | premises bound: 3/3 | mp: 10 | rewrite (linear): 15 | trusted: 0 | holes: 0
[FAIL] new_violations_always_positive: КОНТРАКТ НАРУШЕН
       [КОНТРПРИМЕР] suppressed = 0, result = 0, total = 0
```

What it means for the author: "new = all minus waived" and "new cannot be negative" — **proved in
full** (53 steps verified, `trusted: 0`). And the statement "new is always greater than zero" is
**false**, and here is the input: `total = 0, suppressed = 0`. Checked in Python:

```
new = 0 | закон result>0: False        (total=0, suppressed=0)
new = 3 | инвариант result+suppressed==total: True   (total=5, suppressed=2)
```

### The summary of verdicts over all the laws

| Project | Law | Verdict |
|:--|:--|:--|
| apogee `pickFanIn` | `p > m ≥ 1 ⇒ 2 ≤ result ≤ p` | PROVED |
| apogee `pickFanIn` | `… ⇒ result ≤ m` | REFUTED `(3,1)` |
| archetype-py `_ensure_workers` | `raw ≥ 1 ⇒ result == raw ∧ ≥ 1` | **PROVED, `trusted: 0`** (29 steps) |
| archetype-py `_ensure_workers` | `… ⇒ result ≥ 100` | REFUTED `(1)` |
| archetype-py `new_violations` | `0 ≤ s ≤ total ⇒ result ≥ 0 ∧ result+s == total` | **PROVED, `trusted: 0`** (53 steps) |
| archetype-py `new_violations` | `… ⇒ result > 0` | REFUTED `(0,0)` |
| archetype-py sum | `a,b ≥ 0 ⇒ result ≥ a ∧ ≥ b` | PROVED |
| pencil-puzzles index | `r<rows ∧ c<cols ⇒ …` | SKIP (non-linear) |

```
доказано 4 | нарушено 3 | НЕ РЕШЕНО 0 | ЛОЖНЫХ ТРЕВОГ 0 | вне подмножества 1
```

## What this report does NOT contain

- Not a single issue/PR/comment on GitHub — **nothing was sent**.
- Not a single number "by eye": all four projects were downloaded and run in this session.
- `Aletheore`: the scan COMPLETED (831 files, 608 functions, 194 hints), but **none was confirmed**:
  the sample could not be triaged, and the scan itself ran BEFORE the `#621` fixes, so part of the
  `CRASH PATH` there belongs to an already-removed false-alarm class. I write "0 verified", not
  "clean".
