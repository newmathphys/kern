# KERN v2.8.22 — `midpoint` proved in full (`trusted: 0`)

## The main thing: the proof checker verifies Euclid's axioms for `div`/`mod`

Before this release the reference example `midpoint` (`low <= low + (high - low) / 2 <= high`) came
out with the status `[PROOF PARTIAL]`: 5 `th-lemma arith` steps were "trusted", that is accepted
without verification. The cause was named by measurement: Z3's derivation contains the axioms of
integer division.

> Russian original: [`RELEASE_NOTES_v2.8.22.md`](RELEASE_NOTES_v2.8.22.md).

Now the proof checker verifies them itself (`src/verifier/proof_check.zig`, the `euclidAxiomEq` rule):

| What is verified | The acceptance condition |
|:--|:--|
| the division identity | `A = k*div(A,k) + mod(A,k)` with an integer `k > 0` |
| the lower bound of the remainder | `mod(A,k) >= 0` |
| the upper bound of the remainder | `mod(A,k) <= k-1` |
| two reformulations | `(not (= A RHS)) or (>= X 0)` / `(<= X 0)`, where `X` is linearly equal to `A - RHS` |

Soundness is provided by two checks rather than by trust: (a) `k` is the same positive literal in
every occurrence; (b) `A` inside `div`, inside `mod` and in the equality is **one polynomial** by the
canonical key (terms sorted by name), so `(- high low)` and `(+ (* (- 1) low) high)` count as the same
thing.

**Measured on `examples/anatomy/law_ok.py` (`workspace` → `midpoint.smt2`):**

```
[PROOF VERIFIED] steps: 58 | premises bound: 3/4 | mp: 8 | rewrite (linear): 11 | farkas: 7 | trusted: 0 | holes: 0
```

It was `trusted: 5` (and `trusted: 12` before the fixes of that session).

## Two-sided control (without it this would be a hole)

- `make proof-tamper`: **35 forgeries, 0 ACCEPTED**;
- `make evm-proof-check`: `SDIV(MIN, -1) = MIN` is still proved **without trusted steps** — the
  canonical key is enabled only as a fallback (constant `div`/`mod` go the old path);
- forgeries of the form `(<= (mod A 2) 0)` and `A = 3*div(A,2) + mod(A,2)` do not pass: `0 != k-1`,
  the coefficient `3 != k`.

## What this changes in the reports

- `docs/ANATOMY_OF_A_PROOF.md`: `midpoint` is now shown as a **full** certificate, while
  `[PROOF PARTIAL]` stays next to it as an example of an honest partial verification (on other
  formulas).
- The trophy bank: 94 cases, `SKIPPED 0`, `ABSENT 0`; full certificates — per the actual run.

## Infrastructure

- The registry of upstream reports was brought in line with the facts: `#1598`/`#1600` were closed by
  us as false positives, while `#1599` (a real ASan crash at `n = 10`) stays open.
- The release gate `#620` is in force: the tag must match the version from `server.json`.

## What was checked

`ci-fast`, `proof-tamper` (35/35), `evm-proof-check`, `wasm-check` (28 parity checks),
`receipts-check` (19 receipts), `metrics-guard`, the Ed25519 attestation with an external key.
