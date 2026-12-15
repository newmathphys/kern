# The anatomy of a proof: how KERN works under the microscope

A tour with no black box: **what goes in**, **which equation it becomes**, **how the solver finds the
break-in**, **how the proof checker verifies the proof**. Every output below is verbatim, captured
from the tool.

> Русская версия: [`АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА.md`](АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА.md).

---

## Part 0. Two modes — and they must not be confused

| | **Mode 1: evidential** | **Mode 2: overview (`--xray`)** |
|:--|:--|:--|
| What comes in | a function **+ a law** (`@kern:requires` / `@kern:ensures`) | a function **without a law** |
| What is known about the inputs | exact bounds from the law | only the declared **type** (`int` = ±2³¹) |
| What it does | translates into an equation and looks for **a proof or a violation** | walks the **extremes of the type** (`INT_MIN`) |
| Verdict | `PROVED` / `CONTRACT VIOLATED` + counterexample | "an overflow is **possible**" + counterexample |
| Is it a bug in the repository? | **yes** (the law is violated) | **no** — "a **hint about a hidden precondition**" |
| Precision | 100% inside the law | a hint; a human must check it |

**The conclusion that cost us dearly:** `--xray` without a law is not "a 0-day hunt in foreign code",
it is a **hint-giver**: "this function needs `1 <= r <= 63` to be safe". Writing to someone's
repository on the strength of such a hint is a mistake (Part 4).

---

## Part 1. Law + code → verdict

```python
# @kern:requires 0 <= low and low <= high
# @kern:ensures  low <= result and result <= high
def midpoint(low: int, high: int) -> int:
    return low + (high - low) // 2
```

```
python3 tools/kern_contracts.py examples/anatomy/law_ok.py

  [PASS] midpoint: ДОКАЗАНО
ИТОГО: доказано 1 | нарушено 0 | НЕ РЕШЕНО 0 | ЛОЖНЫХ ТРЕВОГ 0
```

(The summary line reads: proved 1 | violated 0 | NOT SOLVED 0 | FALSE ALARMS 0.)

---

## Part 2. This is the equation itself (a real file, 8 lines)

`--emit-smt2` saves the equation to disk. The full content of `law_ok_midpoint.smt2`:

```lisp
(set-logic ALL)
(declare-const low Int)
(declare-const high Int)
(declare-const result Int)
(assert (and (<= 0 low) (<= low high)))                  ; LAW: what is allowed on the way in
(assert (= result (+ low (div (- high low) 2))))         ; CODE: what the function does
(assert (not (and (<= low result) (<= result high))))    ; NEGATION: "suppose the law is broken"
(check-sat)
```

In plain words:

1. `low`, `high`, `result` are **symbols** — "any numbers", not one example.
2. Line 5 is the **law**: `0 <= low` and `low <= high`.
3. Line 6 is the **body of the function** as an equality.
4. Line 7 is the **negation of the law**: "suppose the result fell outside `[low, high]`".
5. `(check-sat)` asks: **do such numbers exist?**

From here mathematics decides, not enumeration: `unsat` — such numbers **do not exist** (the law
always holds); `sat` — the solver produces **concrete numbers** where the law breaks (a
counterexample).

---

## Part 3. What a break-in looks like: the law is violated

Code that returns one more than the law allows:

```python
# @kern:requires 0 <= low and low <= high
# @kern:ensures  low <= result and result <= high
def midpoint(low: int, high: int) -> int:
    return high + 1
```

```
  [FAIL] midpoint: КОНТРАКТ НАРУШЕН
         [КОНТРПРИМЕР] low = 0, result = 1, high = 0
         [RUNTIME CONFIRMED] нарушение подтверждено и в рантайме (0% ложных срабатываний)
```

Two important details:

1. The solver produced **not "a problem somewhere"** but exact numbers: `low = 0, high = 0`.
2. KERN **did not take the solver's word for it**: it substituted those numbers into the live
   function and got `1` where the law demands `0`. Hence `[RUNTIME CONFIRMED]` — this is a fact of a
   run, not a formula on paper.

---

## Part 4. Why `--xray` without a law is only a hint-giver

The same task in **C** and **without a law** (only the type `int` is known):

```c
int midpoint(int low, int high) {
    return (low + high) / 2;      /* the classic overflow bug */
}
```

```
python3 tools/kern_contracts.py --xray examples/anatomy/midpoint_bug.c

  [OVERFLOW PATH] midpoint: переполнение типа `i32` ([-2147483648, 2147483647])
                  в `low + high` — UB до возврата;
                  [КОНТРПРИМЕР] high = -2147483648, low = ...
```

The tool **honestly said what it knows**: the type `i32` and the expression `low + high`. It **does
not know** that the real domain is `0 <= low <= high`, which is why its counterexample starts with a
**negative** number.

Now the **fixed** formula `low + (high - low) / 2`:

```
  [OVERFLOW PATH] midpoint_fixed: переполнение типа `i32` в `high - low` — UB до возврата
```

The same "alarm", although the formula is the textbook one. **There is one reason:** without the law
`high >= low` the tool is obliged to consider `high = INT_MIN, low = INT_MAX`, where `high - low`
overflows.

**The lesson (it cost one withdrawn report to someone else's repository):** until the law is given,
`--xray` is a hint about a precondition, not a bug. Once the law is given, the question is settled
mathematically.

---

## Part 5. Verifying the proof with a proof checker (not "we trust Z3")

Z3 can be taken on faith, or its **steps can be checked**. That is what `kernc` does:

```
./zig-out/bin/kernc prove /tmp/smt/law_ok_midpoint.smt2

[L4] SMT-доказательство: /tmp/smt/law_ok_midpoint.smt2
  KERN-EQ2 : T
  e        : 1
  ВЕРДИКТ  : ДОКАЗАНО (допущено)
  [ПРУФ-ЧЕКЕР] шагов 58 | посылок 3/4 | mp 8 | резолюция 3 | Фаркаш 0 | rewrite(лин.) 9
  [PROOF PARTIAL] steps: 58 | premises bound: 3/4 | ... | НЕ ПОД...
```

**Read it honestly:** the verdict is `PROVED`, but the proof checker writes `PROOF PARTIAL` and
"premises 3/4" — some steps are verified in full, some are not. KERN **does not hide this**: the
`[PROOF PARTIAL]` line stands next to the verdict. When every step is checked, the line reads
`trusted: 0, holes: 0`.

---

## Summary: what counts as a result

| Question | A law exists | No law (`--xray`) |
|:--|:--|:--|
| "Does the function do what it promises?" | **proved / violated + counterexample** | not asked |
| "Where can it fall over?" | counterexample + confirmation by a run | "a precondition is probably needed" |
| "Should I write to someone's repository?" | yes, if a **public** law is violated | **no**, only a private note |

**The project's rule:** `--xray` is a microscope for **your own** code and for finding **hidden
preconditions**. An upstream report is possible only when the violation reproduces through a
**public call on an ordinary input** (an example: `prime_sieve(10)` corrupts the heap under ASan).

---

## How to repeat all of it yourself (4 commands)

---

# THE LIVE STAND: `make anatomy-live`

`tools/anatomy_live.py` runs **6 cases** and prints 4 steps for each. The full log is
`docs/evidence/anatomy_live_v2.8.8.log`. If a tool is unavailable, `[НЕ ДОСТУПНО]` ("not available")
is printed with the **verbatim** reason (success is never staged).

## Case 1. Live ASan on a real `prime_sieve.c`

**STEP 1** — the code as it is in TheAlgorithms/C:

```c
void prime(int *p)
{
	for(long long int i=3;i<=MAX_SIZE;i+=2) { p[i]=1; }
	for(long long int i=3;i<=MAX_SIZE;i+=2)
	{
		if(p[i]==1) {
		    for(long long int j=i*i;j<=MAX_SIZE;j+=i) {
```

`malloc(MAX_SIZE * sizeof(int))` gives indices `0..MAX_SIZE-1`, while the loop writes `p[MAX_SIZE]`.

**STEP 3 [F]** — `gcc -fsanitize=address,undefined`, verbatim:

```
==251847==ERROR: AddressSanitizer: heap-buffer-overflow on address 0x7bc5d0dff100 ...
WRITE of size 4 at 0x7bc5d0dff100 thread T0
0x7bc5d0dff100 is located 0 bytes after 4000000-byte region [0x7bc5d0a2e800,0x7bc5d0dff100)
```

**`0 bytes after` — exactly one element past the end.** This is not "a problem somewhere", it is an
exact address.

**STEP 4 [T]** — the same function with `<=` replaced by `<`:

```
живой прогон исправленной версии: rc=1, сообщений ASan нет = выхода за буфер нет
хвост вывода: SUMMARY: AddressSanitizer: 4000000 byte(s) leaked in 1 allocation(s).
```

That is what an honest stand looks like: the `heap-buffer-overflow` **disappeared**, but a **leak**
remained (`malloc` was not freed) — the stand does not say "all good", it says exactly what is left.

## Case 2. `(l+r)/2` falls over, `l+(r-l)/2` does not (live UBSan)

```
ШАГ 3 — ВЗЛОМ [F]: живой UBSan при l = r = 1073741824
    вариант A: ПАДЕНИЕ — mid_a.c:2:35: runtime error: signed integer overflow: 1073741824 ...
    вариант B: чисто
```

The same law `0 <= l <= r`, **two different answers** — the only difference is the formula.

**STEP 2** — the equation KERN built (`.smt2`):

```lisp
(set-logic ALL)
(declare-const low Int)
(declare-const high Int)
(declare-const result Int)
(assert (and (<= 0 low) (<= low high)))
(assert (= result (+ low (div (- high low) 2))))
(assert (not (and (<= low result) (<= result high))))
(check-sat)
```

**STEP 4 [T]** — the verdict and the proof checker:

```
[PASS] midpoint: ДОКАЗАНО
ВЕРДИКТ  : ДОКАЗАНО (допущено)
  [ПРУФ-ЧЕКЕР] шагов 58 | посылок 3/4 | mp 8 | резолюция 3 | Фаркаш 0 | rewrite(лин.) 9
  [PROOF PARTIAL] steps: 58 | premises bound: 3/4 | ... | НЕ ПОДТВЕРЖДЕН
```

`PROOF PARTIAL` stands **next to** `PROVED` — part of the steps were not confirmed by the proof
checker, and that is printed, not hidden.

> **WHY `PARTIAL` WAS THERE — AND WHY IT IS GONE NOW (measured).** One explanation was once offered:
> "the checker requires Z3 to use ALL premises of the file, and `midpoint` is proved without
> `low >= 0`, hence `3/4` and a penalty". That is **false**: `premises_bound` is the number of
> premises actually bound to clauses, and it need not equal the number of `assert`s (an unused
> `assert` violates nothing). The counters of that run (`KERN_DEBUG_TRUSTED=1`):
>
> ```
> [dbg-counters] steps=58 holes=0 prem=3/4 unbound=0 mp_bad=0 unitres_bad=0
>                farkas_bad=0 rewrite_bad=0 unknown_rules=0 trusted=12 concl_false=true
> ```
>
> What stood in the way was **`trusted=12`** — `th-lemma arith` steps the checker did not verify.
> The counter was then lowered **by measurement**, each step with a two-sided control (35 forged
> proofs):
>
> | Change | `trusted` | What was confirmed |
> |:--|--:|:--|
> | initially | 12 | — |
> | `false` in a disjunct (`false ∨ X ≡ X`) | 9 | 3 `unit-resolution` steps |
> | canonical `div`/`mod` key as a **fallback** | 5 | 2 `rewrite` steps (`rewrite_bad=0`) |
> | Euclid's axioms for `k > 0` | **0** | the division identity + remainder bounds |
>
> ```
> [PROOF VERIFIED] steps: 58 | premises bound: 3/4 | mp: 8 | rewrite (linear): 11 | farkas: 7 | trusted: 0 | holes: 0
> ```
>
> `[PROOF PARTIAL]` stays in this document as **an example of an honest partial verification** — it
> simply applies to other formulas now, not to this example.

## Case 3. `XXH_rotl64` and the domain of the shift

```
ШАГ 3 — ВЗЛОМ [F]: живой UBSan при r = 0 (закон домена нарушен)
    rot.c:3:68: runtime error: shift exponent 64 is too large for 64-bit type 'long unsigned int'
ШАГ 4 — ДОКАЗАТЕЛЬСТВО [T]: почему на реальном файле тревоги нет
    упоминаний XXH_rotl64 в выводе: 0 (0 = закон мест вызова соблюдён)
```

The same code: `r = 0` — a crash, real call sites (`r = 1..31`) — **zero findings**. What makes the
difference is the **law of the domain**, not luck.


```bash
python3 tools/kern_contracts.py examples/anatomy/law_ok.py         # the proof
python3 tools/kern_contracts.py examples/anatomy/law_broken.py     # the violation + counterexample
python3 tools/kern_contracts.py --emit-smt2 /tmp/smt examples/anatomy/law_ok.py
cat /tmp/smt/law_ok_midpoint.smt2                                  # the equation
./zig-out/bin/kernc prove /tmp/smt/law_ok_midpoint.smt2            # the proof checker
```


## Case 4. TigerBeetle `div_ceil.zig`: native, 4 obligations

The file is `examples/anatomy/div_ceil.zig`, with contracts on a **real** TigerBeetle function
(`src/stdx/stdx.zig:67`):

```zig
/// @kern:requires numerator >= 0 and denominator > 0
/// @kern:ensures  result == (numerator + denominator - 1) / denominator
pub fn divCeil(numerator: i32, denominator: i32) i32
```

```
=== KERN verify-zig: НАТИВНЫЙ ФРОНТЕНД `std.zig.Ast` (Python не вызывался) ===
  [PASS] ДОКАЗАНО divCeil | обязательств 4 | обязательства безопасности и постусловие выполнены
  [FAIL] КОНТРАКТ НАРУШЕН divCeilBuggy | обязательств 3 | overflow: переполнение i32: (+ (div numerator denomi...
ИТОГ: доказано 1 | нарушено 1 | пропущено 0
```

(The banner says: the NATIVE `std.zig.Ast` front end, Python was not invoked.)

**4 obligations** on the genuine function are proved, and the **twin mutant** (`divCeilBuggy` — the
subtraction of one is forgotten) is caught by the same binary. Python is honestly reported as unused
in that line.

## Case 5. Loops: induction, violation, refusal

```
вложенный цикл (двухуровневая индукция) (sieve_real.py):
  [PASS] sieve_first_block: PROVEN (invariant & termination verified)

нарушение внешнего инварианта (nested_annot_bad.py):
  [FAIL] two_level_bad: LOOP INVARIANT VIOLATED (не сохраняется); [КОНТРПРИМЕР] start = 2, ...

гипотеза Коллатца (ОТКРЫТАЯ задача) (collatz_open.py):
  [FAIL] collatz_len: NON-TERMINATING LOOP (вариант не убывает); [КОНТРПРИМЕР] n = 2, steps = 0
```

Three different outcomes on three files: **proved**, **refuted with numbers**, **refused**. The
refusal on Collatz is not "we could not" — it is "stop counting this as proved".

## Case 6. `./dist/kerna` + `KERN.md`: `[T]` / Belnap `[B]` / `[N]`, rc=1 → 0

The appliance looks for `kernc` and `z3` **next to itself** (`<own dir>/zig-out/bin/kernc`,
`<own dir>/.venv/bin/z3`) — so the stand lays them out and runs `./kerna` from the sandbox (the same
recipe `R11` as in `tools/kerna_check.py`).

**The project:** `bank.py` with `fee(amount) = amount // 100 + 1`, the test `assert fee(1000) == 11`
is **green**, while the `KERN.md` law demands `result == amount // 100`. Plus `backdoor_transfer`,
which is absent from the law.

```
ШАГ 3 — ВЗЛОМ [F]/КОНФЛИКТ [B]: rc=1
    [T] ДОКАЗАНО: bank.py :: withdraw — steps: 46 | premises bound: 3/3 | mp: 12 | rewrite (linear): 13
      [B] КОНФЛИКТ: тесты зелёные, закон нарушен: bank.py :: fee — тесты проекта ЗЕЛЁНЫЕ, а закон
          нарушен (amount = 0, result = 1)
      [N] НЕ ОПИСАНА В KERN.md: bank.py :: backdoor_transfer
    ИТОГ: T 1 | F 0 | B 1 | N(в законе) 0 | не описано 1
```

**There it is — Belnap's conflict, live:** `pytest` is green while the law is violated, which makes
it `[B]`, not `[F]`. That is a statement which "green tests" hide by construction.

**After the fix** (`fee` returns `amount // 100`, `transfer` is described in the law):

```
    rc=0
    [T] ДОКАЗАНО: bank.py :: withdraw — steps: 46 | premises bound: 3/3 ...
    [T] ДОКАЗАНО: bank.py :: fee — steps: 19 | premises bound: 2/2 | mp: 2 | rewrite (linear): 6
    [T] ДОКАЗАНО: bank.py :: transfer — steps: 3 | premises bound: 2/2 ...
    ИТОГ: T 3 | F 0 | B 0 | N(в законе) 0 | не описано 0
    ЗАКОН ПРОЕКТА ВЫПОЛНЕН: все законы доказаны, все функции описаны
```

(The last line reads: THE PROJECT LAW IS SATISFIED — every law proved, every function described.)


## Case 7. QF_AX: McCarthy's theory of arrays on C

The law is taken from `tests/fixtures/project_spec_multi/KERN.md` — with an `array` directive:

```
### ring.c :: array_write_hit
- array: buf
```

The C function: `buf[idx] = val; return buf[idx];`

```
[T] ДОКАЗАНО: ring.c :: array_write_hit — steps: 6 | premises bound: 2/2 | mp: 1 | rewrite (linear): 1
  [T] ДОКАЗАНО: money.py :: withdraw — доказано
ИТОГ: T 2 | F 0 | B 0 | N(в законе) 0 | не описано 0
ЗАКОН ПРОЕКТА ВЫПОЛНЕН: все законы доказаны, все функции описаны
```

**STEP 2** — the equation built for this function (a real file,
`audits/smt2/ring_slot_array_write_hit.smt2`):

```lisp
(set-logic ALL)
(declare-const buf (Array Int Int))                      ; AN ARRAY — not separate numbers
(declare-const idx Int)
(declare-const val Int)
(declare-const result Int)
(assert (and (>= idx -2147483648) (<= idx 2147483647)))  ; the int32 type
(assert (and (>= val -2147483648) (<= val 2147483647)))
(assert (>= idx 0))                                      ; law: the index is non-negative
(assert (= result (select (store buf idx val) idx)))      ; CODE: wrote and read back
(assert (not (= result val)))                             ; NEGATION: "the wrong value was read"
(check-sat)
```

Here **McCarthy's theory of arrays** works, not index enumeration: `(store buf idx val)` is the new
version of the array, `(select … idx)` is a read. The axiom `select(store(a,i,v),i) = v` yields
`unsat`.

**STEPS 3-4** — the boundary is visible on three files:

```
row 1 Маккарти: записанное по idx читается обратно:
  ВЕРДИКТ  : ДОКАЗАНО (допущено)
изоляция БЕЗ гарда (write_idx != read_idx не задан):
  ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F)

изоляция при write_idx != read_idx:
  ВЕРДИКТ  : ДОКАЗАНО (допущено)
  [ПРУФ-ЧЕКЕР] шагов 16 | посылок 3/3 | mp 5 | резолюция 1 | Фаркаш 0 | rewrite(лин.) 4
  [PROOF VERIFIED] steps: 16 | premises bound: 3/3 | mp: 5 | rewrite (linear): 4 | farkas: 0 | trusted: 0 | holes: 0
```

**This is the line everything was built for:** `trusted: 0 | holes: 0` — **every** step was verified
by the proof checker, none is trusted. And next to it, an honest "not proved" where the guard is
absent.

## A full proof over linear contracts

The same cycle on `tests/fixtures/project_spec` — linear contracts, where the proof checker verifies
**every step** (compare with the `[PROOF PARTIAL]` of Case 2):

```
  [T] ДОКАЗАНО: bank.py :: fee — steps: 3 | premises bound: 2/2 | mp: 0 | rewrite (linear): 0
      | farkas: 0 | trusted: 0 | holes: 0
  [T] ДОКАЗАНО: bank.py :: transfer — steps: 3 | premises bound: 2/2 | ... | trusted: 0 | holes: 0
  ЗАКОН ПРОЕКТА ВЫПОЛНЕН: все законы доказаны, все функции описаны
```

This is how **both** outcomes look side by side, and the difference needs no explanation:

| | Case 2 (`midpoint`) | Case 6 (`fee`, `transfer`) |
|:--|:--|:--|
| Steps | 58 | 3 |
| Premises bound | **3/4** | **2/2** |
| Trusted steps | > 0 | **`trusted: 0`** |
| Holes | > 0 | **`holes: 0`** |
| Label | `[PROOF PARTIAL]` | a full proof |

---

## The stand in one table

| Case | The law | Break-in `[F]` | Proof `[T]` |
|:--|:--|:--|:--|
| 1 `prime_sieve.c` | `i < limit` | ASan: `heap-buffer-overflow WRITE`, `0 bytes after` | the crash is gone, a `leak` remains |
| 2 `(l+r)/2` | `0 <= l <= r` | UBSan: `signed integer overflow` | `PROVED` + `PROOF PARTIAL` |
| 3 `XXH_rotl64` | `1 <= r <= 63` | UBSan: `shift exponent 64` | 0 findings on the real file |
| 4 `div_ceil.zig` (TigerBeetle) | `n>=0, d>0` | the mutant `divCeilBuggy` → `CONTRACT VIOLATED` | **4 obligations proved** natively |
| 5 Python loops | `invariant`/`decreases` | `LOOP INVARIANT VIOLATED` + numbers | `PROVEN` + a refusal on Collatz |
| 6 `./dist/kerna` | `KERN.md` | `[B] CONFLICT` (tests green!) + `[N]` | after the fix `rc=0`, `trusted: 0 \| holes: 0` |
| 7 `ring.c` (QF_AX) | `- array: buf` | isolation without a guard → "not proved" | `[PROOF VERIFIED] steps: 16 \| trusted: 0 \| holes: 0` |

**What this table proves:** KERN does not "guess from the code". It takes a **law**, builds an
equation, and then either **finds a number** that breaks the code (and a live compiler confirms it)
or **proves** that no such number exists. The difference between "safe" and "possible" is the
difference between a law and its absence.

