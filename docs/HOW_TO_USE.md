# How to use KERN

This is a memo for a person who writes code (alone or with an AI) and wants to know:
**where the program will break, and whether the AI broke something that used to work.**

Inside KERN there are about two hundred self-checks — they exist so that the tool itself does not
lie to you. You do not need them. You need **one file**, `kerna` (in the archive `kerna-dist`), and
**four commands**.

> Русская версия: [`КАК_ПОЛЬЗОВАТЬСЯ.md`](КАК_ПОЛЬЗОВАТЬСЯ.md).

---

## What KERN does, in the shortest form

Ordinary tests check the 2–3 numbers you thought of. KERN translates a function into an equation and
checks **the whole range of values at once** — and, when it finds a problem, it prints the **exact
numbers** at which everything breaks.

Three things ordinary tests do not see:

1. **A rare number.** The test checks `5` and `10`, and at `0` there is a division by zero.
   KERN writes: `count == 0`.
2. **Quietly changed logic.** The AI rewrote a function "to be faster", the answer is the same on
   ordinary numbers and different on a rare one. KERN writes: `amount = 0, was 0, became 1`.
3. **Cheating in the tests.** The AI could not fix the bug and wrote `except: pass` or `skip`.
   `pytest` shows green. KERN writes: `CHEAT DETECTED`.

---

## Command 1. "What is in my project and where can it fall over"

```bash
./kerna path/to/project
```

Nothing needs to be annotated. KERN finds the sources, the tests and the contracts itself.

What you will see (real output on a teaching project of two functions):

```
inventory : sources 3 | tests 1 | MCP configs 0
coverage  : scanned 3 of 3 (FULL)
x-ray     : functions 5 | checked 1 | trivial 4 | skipped 0 | findings 1
contracts : files with @kern: 1 | proved 1 | refuted 0
anti-cheat: tests checked 1 | signals 2

FINDINGS:
  - [CRASH PATH] bank.py: average: line 5 — possible division by zero: count == 0
```

Read it as: **"in file `bank.py`, function `average`, on line 5 there will be a division by zero if
`count == 0`"**. This is not a guess: the number `count == 0` is what the solver found.

---

## Command 2. "The AI rewrote the code — did it break the logic"

```bash
./kerna --delta old_folder/ new_folder/
```

It compares two versions of the same function and prints **on which input the behaviour changed**.
Real output:

```
behavioural delta: changed files 1, compared 1
SEMANTIC DIVERGENCE (DIVERGED) — 1:
  ~ fee.py: [DIVERGED] fee: РЕФАКТОРИНГ ИЗМЕНИЛ ПОВЕДЕНИЕ
            [COUNTEREXAMPLE] amount = 0, res_old = 0, res_new = 1
```

That is: "at `amount = 0` the old version returned `0`, the new one returns `1`".

Three important rules:

* `rc=0` — **there are no new dangerous findings** (crashes, overflows, out-of-bounds).
* A behaviour change is **both a bug and a fix**, so by default it is shown but does not block.
  If you want any behaviour change to block, add `--block-on-diverged`.
* If the tool **could not** compare (no solver, wrong language), it says so plainly and does
  **not** write "behaviour is the same".

---

## Command 3. "Did the AI cheat in my tests"

```bash
./kerna --anti-cheat test_my_project.py
```

Real output on a test with two tricks:

```
[CHEAT DETECTED: swallowed exception (except: pass)] line 7
[CHEAT DETECTED: unconditional skip inside a test: self.skipTest()] line 11
[ANTI-CHEAT SUMMARY] file test_my_project.py: findings 2
```

`rc=1` — there are findings. What is caught: a swallowed exception, a `skip`, a function replaced by
a stub, `sys.exit` inside a test, a "green" test without any assertion.

---

## Command 4. "I want a guarantee for an important function"

You write two comments above the function — what holds **on the way in** and what must hold
**on the way out**:

```python
# @kern:requires balance >= 0 and amount >= 0 and amount <= balance
# @kern:ensures result >= 0 and result <= balance
def withdraw(balance, amount):
    return balance - amount
```

You run:

```bash
python3 tools/kern_contracts.py my_file.py
```

Real output:

```
[PASS] withdraw: ДОКАЗАНО
       [PROOF VERIFIED] steps: 46 | trusted: 0 | holes: 0
```

`trusted: 0` matters: KERN **does not take the solver's word for it**, it re-checks the derivation
itself and reports how many steps it verified and how many remained unverified (`0`).

If the rule is violated you get not a "FAIL" but a **break-in**:

```
[FAIL] withdraw: КОНТРАКТ НАРУШЕН
       [КОНТРПРИМЕР] balance = 0, amount = 1, result = -1
```

You can also ask for a ready-made failing test: `--emit-pytest` generates a file that **really
fails** on this input (not `assert True`).

---

## Command 5. "One law for the whole project" — `KERN.md`

Instead of flags and comments in every file — **one text file in the project root**:

```markdown
# Project contract
- require_all_functions_covered: true
- tests: tests/

### bank.py :: withdraw(balance, amount)
- requires: balance >= 0 and amount >= 0 and amount <= balance
- ensures: result >= 0 and result <= balance
```

Run it with: `python3 tools/project_spec.py path/to/project` (draft it with `--init`).
The sources are **not modified**: the contract is substituted into a temporary copy of the file.

Four outcomes — as in Belnap's lattice:

| outcome | what it means |
|:--|:--|
| `[T]` | the law is proved (`trusted: 0`) |
| `[F]` | the law is violated, a counterexample is printed |
| `[B]` | **the project's tests are green while the law is violated** — a conflict |
| `[N]` | the function is not in the law (**nothing is omitted**) |

Real output on a demo project where the AI added an extra function:

```
  [T] ПРОВЕРЕНО: bank.py :: withdraw
  [B] КОНФЛИКТ: bank.py :: fee — тесты проекта ЗЕЛЁНЫЕ, а закон нарушен (amount = 0)
  [N] НЕ ОПИСАНА В KERN.md: bank.py :: backdoor_transfer
  ИТОГ: T 1 | F 0 | B 1 | N(в законе) 0 | не описано 1
```

After fixing and describing the function: **`ЗАКОН ПРОЕКТА ВЫПОЛНЕН` (`rc=0`)**.


## Where to apply it

* **On your own machine.** Before saving code the AI wrote: command 1 + command 3.
* **In GitHub.** Add `kern-action` to the repository — and on every pull request KERN computes the
  delta itself and draws an annotation **under the line of code** (SARIF 2.1.0). If your pull
  request introduced a bug, it is blocked; if it fixed one, it passes.
* **On someone else's code.** Downloaded a repository → command 1 → within a minute you see the
  dangerous places, without reading thousands of lines.

---

## Three honest warnings

1. **Not everything is provable.** Integer arithmetic, bit-vectors, arrays — yes. Non-linear
   mathematics (`a*b` of two variables), floating point and long strings — KERN will say
   "outside the model", not "proved". This is written down in `LIMITS.md`.
2. **Zero findings ≠ "code without bugs".** It means "inside the subset KERN can handle, no problem
   was found".
3. **A behaviour change is not always a bug.** That is why command 2 shows by default instead of
   blocking.

---

## Cheat sheet

| I want to | Command |
|:--|:--|
| Find the dangerous places in a project | `./kerna folder/` |
| Check whether the AI broke the logic | `./kerna --delta old/ new/` |
| Catch cheating in the tests | `./kerna --anti-cheat test.py` |
| Get a guarantee for a function | contract `@kern:` + `kern_contracts.py file` |
| Check that the archive is intact | `sha256sum -c SHA256SUMS` |
| Make sure the environment is fine | `./kerna doctor` |

## TWO MODES: do not mix them up (important)

| | Evidential | Overview `--xray` |
|:--|:--|:--|
| Input | a function **+ a law** (`@kern:requires`/`@kern:ensures`) | a function **without a law** |
| Verdict | `PROVED` / `CONTRACT VIOLATED` + counterexample | "possible" + counterexample |
| Is it a bug? | yes (the law is violated) | **no** — a hint about a hidden precondition |

A step-by-step tour with real output: **`docs/АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА.md`** (Russian).
An upstream report is only possible when the defect reproduces through a PUBLIC call on an ordinary
input.

