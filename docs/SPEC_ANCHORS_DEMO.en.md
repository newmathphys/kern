# A demonstration of the "text → contract" architectural bridge

This file shows how a sentence from the documentation acquires the status **`e=1`** (PROVED) instead
of remaining mere text.

> Russian version: [`SPEC_ANCHORS_DEMO.md`](SPEC_ANCHORS_DEMO.md).

## How it works

Free text cannot be proved — it is just letters. So next to the sentence an **machine anchor** is
placed, pointing at a contract (`.smt2`) or at a witness of execution (`.jsonl`):

```html
```html
<!-- @kern:spec path="formal/gate_mask.smt2" -->
```
The text of the claim.
```

The scanner `tools/scan_to_kern.py` extracts the anchor and links the sentence to the contract.
`kernc build` puts the contract into the `.kimg` image. `kernc verify` finds it and **runs it through
Z3**: `unsat` → `e=1`, `sat` → `e=0` (counterexample).

---

## Claim 1 (a contract exists → PROVABLE)

```html
<!-- @kern:spec path="formal/gate_mask.smt2" claim="Gates: checker_id >= 32 does not get the rights of checker 0" -->
```
The Gates of Truth do not allow an untrusted checker with `checker_id >= 32` to obtain the rights
of checker 0 (mask wraparound is excluded).

**Why it is provable:** this is a claim about the **logic of a bit mask**, not about a physical
quantity. Z3 checks it over the WHOLE range of values (2³² combinations), not on selected examples.

---

## Claim 2 (no contract → NOT provable)

```html
<!-- @kern:evidence path="docs/evidence/kern-gold.kern_gold.json" claim="The SWE-bench run is recorded by the official harness" -->
```
The HumanEval+ result was produced by the official EvalPlus harness.

**Why this is a different class:** here the claim is about a **fact of execution**, not about a
mathematical property. It cannot be proved by a formula — only a **witness** can be attached (a run
log with an exit code and a hash). The `@kern:evidence` anchor does exactly that.

---

## Summary

| Claim type | Anchor | Confirmed by | Status |
|:--|:--|:--|:--|
| A mathematical property | `@kern:spec` → `.smt2` | the Z3 verdict (unsat) | `e=1` |
| A fact of execution | `@kern:evidence` → `.jsonl` | the run log + hash | `admitted` |
| Just text | (none) | nothing | `e=0` |

**The key principle:** the scanner does NOT try to understand the meaning of the sentence — otherwise
a strict verifier would turn into an unreliable language model. It only **links** text to a contract,
and the solver establishes the truth.
