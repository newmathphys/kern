# KERN v2.8.21 — what changed

The release closes the cycle "a proof instead of a guess": the tool no longer passes off a hint
without a law as a found bug, and every number below comes from a run, not from an estimate.

> Russian original: [`RELEASE_NOTES_v2.8.21.md`](RELEASE_NOTES_v2.8.21.md).

## The main things

- **The two modes are separated in code and in the documentation.** With a law
  (`@kern:requires`/`@kern:ensures` or `KERN.md`) KERN **decides**: `PROVED` or `CONTRACT VIOLATED` +
  a counterexample confirmed by a live run. Without a law `--xray` is a **hint-giver for hidden
  preconditions**: the proof that these are different things is that the *correct* midpoint formula
  `low + (high - low) / 2` also gets `[OVERFLOW PATH]`, because without the law `high >= low` it is
  obliged to consider `high = INT_MIN`.
- **`KERN_DOMAIN_CLAMP="0:1000"`** narrows the counterexample search to the working domain — in one
  common point for all 7 languages, with the applied domain printed explicitly (no silent weakening).
- **The trophy and proof bank** (`make trophy-bank`): **94 cases**, of which 59 are confirmed by an
  external judge (`gcc -fsanitize=address,undefined`, `rustc`, `python3`, `sqlite3`, `node`, the
  native `kernc`), **0 unavailable**, **13** full certificates `trusted: 0 | holes: 0`.
- **The anatomy of a proof** (`docs/ANATOMY_OF_A_PROOF.md` + `make anatomy-live`): 7 end-to-end
  examples — from the code and the `.smt2` equation to an `AddressSanitizer` crash and the proof
  checker's verdict.

## The proof checker

- `#619a`: a `false` constant inside a disjunct (`(or false $x99)`) no longer blocks
  `unit-resolution` — on the reference `midpoint.smt2` the trusted steps dropped **12 → 5**.
- The canonical key for `(div A k)`/`(mod A k)` is enabled **only as a fallback** (when variables are
  inside): constant cases keep the old path, so the EVM proof `SDIV(MIN, -1) = MIN` stayed complete.
- Soundness is checked two-sidedly: **35 forged proofs, 0 ACCEPTED**.

## Honest limitations (not hidden)

- The remaining 5 steps of `midpoint.smt2` are Euclid's axioms for `div`/`mod` in `th-lemma`; the
  proof checker does not verify them yet, so the verdict stays `[PROOF PARTIAL]`, not "proved".
- `--xray` without a law is not a bug hunt: an upstream report requires reproduction through a
  **public call on an ordinary input**.
- The Go corpus is not claimed in the bank (no clone, no `go` in `PATH`) — instead of "proved" there
  is an honest reason.

## Infrastructure

- `#620`: a checkpoint tag is no longer published as a release. `release.yml` compares the tag with
  the version from `server.json`; on a mismatch it prints both versions and does not publish.

## What was checked

`ci-fast` (41 two-sided controls), `proof-tamper` (35/35), `evm-proof-check`, `wasm-check` (28 parity
checks), `receipts-check` (19 receipts), `metrics-guard`, the Ed25519 attestation with an external key.
