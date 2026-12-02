# How to check a law: three commands

A law is two comments above a function. From there the machine decides: it either proves it or gives
you a number.

> Русская версия: [`КАК_ПРОВЕРИТЬ_ЗАКОН.md`](КАК_ПРОВЕРИТЬ_ЗАКОН.md).

```python
# @kern:requires partial_count > max_chunks and max_chunks >= 1
# @kern:ensures  result >= 2 and result <= partial_count
def pick_fan_in(partial_count: int, max_chunks: int) -> int:
    fan = (partial_count + max_chunks - 1) // max_chunks
    return fan if fan > 2 else 2
```

## Command 1 — the verdict

```bash
python3 tools/kern_contracts.py examples/law_demo.py
```
```
  [PASS] pick_fan_in: ДОКАЗАНО
  [FAIL] pick_fan_in_wrong_law: КОНТРАКТ НАРУШЕН
         ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F)
         [КОНТРПРИМЕР] max_chunks = 1, partial_count = 3, result = 3
         [RUNTIME CONFIRMED] нарушение подтверждено и в рантайме (0% ложных срабатываний)
ИТОГО: доказано 1 | нарушено 1 | НЕ РЕШЕНО 0 | ЛОЖНЫХ ТРЕВОГ 0
```

How to read it: `PROVED` means there is no counterexample inside the law; `COUNTEREXAMPLE` gives the
concrete numbers that break it; `[RUNTIME CONFIRMED]` means those numbers were substituted into the
live function.

## Command 2 — look at the equation itself

```bash
python3 tools/kern_contracts.py --emit-smt2 /tmp/demo examples/law_demo.py
cat /tmp/demo/law_demo_pick_fan_in.smt2
```
```lisp
(set-logic ALL)
(declare-const partial_count Int)
(declare-const max_chunks Int)
(declare-const result Int)
(assert (and (> partial_count max_chunks) (>= max_chunks 1)))   ; LAW: what holds on the way in
(assert (= result (ite (> … ) (div (- (+ partial_count max_chunks) 1) max_chunks) …)))  ; CODE
(assert (not (and (>= result 2) (<= result partial_count))))    ; NEGATION of the law
(check-sat)
```

No magic: three lines — "what is allowed on the way in", "what the function does", "suppose the law
is broken". `unsat` = no such numbers exist, `sat` = the solver will produce them.

## Command 3 — an independent re-check of the derivation (we do not take Z3 on faith)

```bash
./zig-out/bin/kernc prove /tmp/demo/law_demo_pick_fan_in.smt2
```

## How to read the proof checker — two honest cases from the same session

**Case A (a full certificate):** `archetype-py :: _ensure_workers`
```
[PASS] ensure_workers: ДОКАЗАНО
  [PROOF VERIFIED] steps: 29 | premises bound: 3/3 | mp: 5 | rewrite (linear): 8 | trusted: 0 | holes: 0
```
`trusted: 0` and `holes: 0` — **every** step was verified. That is the goal.

**Case B (the law is proved, but the derivation is only partially verified):** `pick_fan_in`
```
ВЕРДИКТ  : ДОКАЗАНО (допущено)
[ПРУФ-ЧЕКЕР] шагов 94 | посылок 3/4 | mp 9 | резолюция 15 | Фаркаш 1 | rewrite(лин.) 17
[PROOF PARTIAL] … НЕ ПОДТВЕРЖДЕНО: доверенных шагов 12
```
Here Z3 proved it, but 12 steps are not structurally checked by the checker (arithmetic with
`ite`/`div`). So the verdict is `PROVED`, but **not** `[PROOF VERIFIED]`. The difference is shown, not
smoothed over.

## What to do to reach `trusted: 0`

Formulate the body and the law in linear arithmetic without branches inside the expression:
comparisons, addition/subtraction, multiplication by a constant, `div`/`mod` by a positive constant.
The example is `_ensure_workers` above (29 steps, `trusted: 0`). As soon as the body has an `ite` over
a variable or a product of two variables — you get either `PROOF PARTIAL` or `SKIP` ("non-linear
multiplication").

## Checking the counterexample by hand (30 seconds)

```bash
python3 -c "import math; p,m=3,1; print(max(2, math.ceil(p/m)))"   # 3
node -e "console.log(Math.max(2, Math.ceil(3/1)))"                 # 3
```
If the numbers match the `[COUNTEREXAMPLE]`, the law really is false and this can be shown to a
maintainer.

## What this method does NOT do

- It does not hunt bugs in code without a law: `--xray` is a hint-giver for hidden preconditions (see
  `docs/CAPABILITY_PASSPORT.md`), and its line is not an accusation.
- It does not prove non-linear arithmetic (`r * cols`) — an honest `SKIP`.
- It sends nothing outside: a report to someone's repository is made only by hand, and only when the
  defect reproduces through a public call on an ordinary input.
