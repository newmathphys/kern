# KERN v2.9.0

> Русская версия: [`RELEASE_NOTES_v2.9.0.ru.md`](RELEASE_NOTES_v2.9.0.ru.md).

The release that makes the proof checker **usable**: 4 MB instead of 4.1 GB, a machine-readable
verdict for CI, and the soundness gate wired into the pipeline instead of a manual ritual.

## 1. DAG proof checker: 4.1 GB (OOM) -> 4 MB, 1.5 s

`kernc check-proof` used to walk Z3's proof as a tree. It is now a DAG checker keyed by `NodeId`:
every shared subterm is interned once. Measured on `QF_BV/add_three.8_bit` (14 999 steps):

| | before | v2.9.0 |
|:--|--:|--:|
| memory | **4.1 GB (OOM)** | **4 MB** |
| time | — | **~1.5 s** |
| steps proved | — | **14 997 / 14 999** (`trusted: 0`, `holes: 0`) |
| `unit-resolution` / `def-axiom` unproved | 241 / 379 | **0 / 0** |
| open hypotheses | 1 (u64 mask cap) | **0** (446 hypotheses) |

`abs`, IEEE-754 and QF_S fixtures are at **100 %** (`trusted: 0`, `holes: 0`).
The two remaining steps are documented completeness debt, not a soundness hole.

## 2. `--json` and `--explain`: a contract for machines

```bash
kernc check-proof contract.smt2 proof.txt --json
# {"schema_version":1,"verdict":"verified","steps":51,"proven":51,"unverified":0,
#  "open_hyps":0,"trusted":0,"holes":0,"time_ms":0,"unproven":[]}
```

`rc=0` only when verified. Unproved steps come back as `{"sid","rule","why"}` — a refusal with a
reason, never a silent pass. `--explain` prints the same list for humans.

## 3. The gate is in CI, not in a habit

* `make proof-tamper`: **40 forgeries of real Z3 output -> 0 accepted** — now a CI stage.
* `make json-contract`: validates the JSON contract on the *built binary* (green path and a
tampered proof), and **fails loudly if the mutation did not apply** — an anti-vacuous lock.

## 4. Soundness fixes found by review (three of them)

Three holes were found while closing the a8 file, each caught by a sabotage test *before* the
false claim could ship: `eq(atom, atom)` with two unknown-width sides, `eq` being treated as a
type witness in the Bool pass, and `ite` marking its branches as Bool. All three now fail closed.

## 5. Documentation contour

`make sync` was pinned by the can-fail anchor `case_proof_tamper` (a literal line in `src/main.zig`);
the refactor that moved it broke the lock, which is exactly what the lock is for. Restored, and the
test evidence (`docs/evidence/core_tests.log`) is regenerated from a real run: **605 tests**.
