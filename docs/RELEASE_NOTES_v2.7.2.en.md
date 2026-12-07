# KERN v2.7.2 — Stages 1–2 (core and semantics) cleaned down to zero

A patch release about **soundness and honesty**. No new capabilities: every item is a found defect,
closed by a gate that is able to fail. Fourteen defects, including **a soundness landmine in our own
proof checker** (found by a plan revision and confirmed by measuring Z3) and **a charter that
contradicted its own gate**.

> Russian original: [`RELEASE_NOTES_v2.7.2.md`](RELEASE_NOTES_v2.7.2.md).

## Core soundness

- **#349 `evalConstInt` divided differently: a false identity + a PANIC + a dead guard.** The earlier
  implementation computed `div`/`mod` as floor for **any** sign of the divisor, while SMT-LIB2 defines
  them as **Euclidean** for the sort `Int`. MEASURED in Z3: `(div 1 (- 2)) = 0`, `(mod 1 (- 2)) = 1`,
  `(div (- 7) (- 2)) = 4` (not `3`). Consequences: `(= (div 1 (- 2)) (- 1))` was accepted as
  **proved**; `@mod(a, b)` with `b < 0` **panics** in Zig; the overflow guard was **dead code** — the
  literal `-9223372036854775808` (MIN) was not parsed at all (the modulus `2^63` does not fit `i64`),
  and a test "passed" for the wrong reason. Fixed: Euclidean `div`/`mod`, explicit MIN parsing,
  checked arithmetic, a `q == minInt → null` guard. **Four Lean theorems** (§95.4, `0 sorry`),
  including `euclid_neg_denom_unique` via the kernel's `Int.ediv_emod_unique'`.
- **#353 seven places took a language property from LITERALS instead of a table.** The obligation
  "signed overflow at `MIN / -1`" was derived from the file extension. The table gained four fields
  (`signed_min_div_trap`, `signed_min_neg_trap`, `allow_bv_fallback`, `bounded_ints`) and the code
  reads them. **KILL CRITERIA met:** no verdict moved (`codecheck` `TP=6, TN=6, FP=0, FN=0`;
  `contracts` 11/4).
- **#344/#341 `define-fun` unfolding + constant arithmetic.** The proof checker reads `define-fun`
  from the SMT file header and expands calls by substituting arguments. MEASURED: it was
  `premises 0/1 | TRUSTED 1 | derivation REJECTED` → now `premises 1/1 | TRUSTED 0 | holes 0` on all
  three EVM identities.

## The charter and the documentation

- **#350 THE CHARTER LIED ABOUT THE STATE OF THE CORE.** `docs/CHARTER.md` claimed "6 proved, 2 not
  covered", while `make charter-check` measured `8 | 8 | 0`. The table → PROVEN, §3 rewritten as the
  **history of the boundary** (not deleted), and the `charter-text-check` gate was created.
- **#354 THE v2.7.1 RELEASE README LINKED TO A NON-EXISTENT DOCUMENT.** The release commit added to
  **both** READMEs a link to `docs/PLAN_v2.7.1.md`, which never existed — the first document a visitor
  clicks led to a 404 for the whole life of the release. `docs/PLAN_v2.7.2.md` was created, and the
  `make readme-link-check` gate (it checks **every** relative link of both READMEs against the file
  system; the boundaries are named: no network, no anchors, README only).

## Parsers and front ends

- **#325 the Allman style (`{` on the next line) produced a SILENT skip** — the function was not
  recognised at all ("total 0"). MEASURED: Allman → 1 check.
- **#322 three classes of FALSE `[BOUNDS PATH]` in Python.** MEASURED: `6 → 1`.
- **#342 `lang="evm"` was set by no parsing path.** Now the directive `# @kern:lang evm` works
  **two-sidedly**: with it `2 PASS`, without it the same code **violates** the contract.
- **#351 the last false positives on our own code.** Self-application `--xray tools/` →
  **0 `[BOUNDS PATH]`, 0 `[CRASH PATH]`**.

## Process honesty

- **#345 the `temp-isolation` case was VACUOUS** (the sabotage matched the allow-list). MEASURED:
  `VACUOUS 1` → `0`.
- **#346 the SIGTERM rollback lost the `+x` bit on 30 scripts**, which made some cases reach a "green"
  target for the wrong reason.
- **#348 the harness MASKED the verdict** (a non-UTF-8 byte crashed a case with an exception).
- **#335 the defect journal EN == RU** (307 = 307) + the `journal-parity-check` gate.
- **#312** the journal contradicted the code about C-type coverage.

## The numbers of this release

| Metric | Value |
|:--|:--|
| Lean 4 | **147 theorems, `0 sorry`** |
| can-fail | **189 non-vacuous / 0 vacuous / 0 case errors** |
| `--xray tools/` (self-application) | **0 `[BOUNDS PATH]`, 0 `[CRASH PATH]`** |
| The registry | **<!-- fact:registry_targets -->318 targets**, the highest defect number **<!-- fact:max_defect -->688** |
| `codecheck` | `TP=6, TN=6, FP=0, FN=0` |
| An adversarial check of the solver | z3 5.1.0.0 → **5.3.1.0**: `trusted: 0` holds, `proof-tamper` 40 forgeries / 0 accepted |

## What is NOT included (named explicitly, not hidden)

- There is no EVM bytecode disassembler (`0x6080...`): the front end accepts **expressions and
  contracts**, not bytecode.
- Full `while` loop invariants (`#315`) — the verdict degrades honestly to `UNKNOWN` with a named
  reason.
- `a ** b` with a variable exponent (`#307`) — outside the decidable subset.
- An exact rational mode for DTMC probabilities (`f64`, the error `2.17e-19` is documented).
- Interprocedural contracts, separation logic, differential Datalog — there is no implementation, and
  no claim.

The attestation `kern.intoto.jsonl` links the **source** (the commit and `tree_sha256`), while
`SHA256SUMS` covers the **bytes of the artefact**. One is never passed off as the other.
