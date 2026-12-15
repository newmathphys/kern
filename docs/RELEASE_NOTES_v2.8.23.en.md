# KERN v2.8.23 — checking other people's projects, and two false alarms withdrawn

## The main thing: the tool was checked on foreign code, not on its own examples

Four projects from the r/opensource "Contributors wanted" thread and one big one (`Aletheore`) were
downloaded locally and run through `--xray` with `KERN_DOMAIN_CLAMP=0:1000`.

> Russian original: [`RELEASE_NOTES_v2.8.23.md`](RELEASE_NOTES_v2.8.23.md).

| Project | Files | Functions | Findings | Confirmed defects |
|:--|--:|:--|:--|--:|
| `archetype-py` (MIT) | 64 | 41 / 676 | 6 (`SMELL`) | **0** |
| `NetworkSandboxEngine` (MIT) | 18 | 15 / 65 | 4 + 21 `BOUNDS?` | **0** |
| `pencil-puzzles` (MIT) | 153 | 62 / 770 | 12 (11 `CRASH PATH`) | **0** |
| `apogee` (MIT) | 243 | 127 / 773 | 1 (`CRASH PATH`) | **0** |
| `Aletheore` (AGPL-3.0) | 831 | 608 / 8419 | 194 hints | 0 verified (sample) |

## Two false alarms — in OUR classifier, both withdrawn

- **`#621a` JS/TS:** `1/0 === Infinity` is not a crash. The `[CRASH PATH]` class no longer applies to
  `.js/.ts`; instead of a finding, a named reason is printed (checked with `node`).
- **`#621b` empty range:** if the divisor is a factor of the iteration bound
  (`(0..rows * cols).map(|i| i / cols)`), then with `cols == 0` the range is empty and the body never
  runs. Checked with a live `rustc`: `neighbours(3, 0) -> []`, `exit=0`. There were 11 alarms, now 0.

## Laws over their functions (what the tool exists for)

`examples/oss_laws.py` — real functions rewritten into the subset, with laws next to them.

| Project | Law | Verdict |
|:--|:--|:--|
| apogee `pickFanIn` | `p > m ≥ 1 ⇒ 2 ≤ result ≤ p` | **PROVED** |
| apogee `pickFanIn` | `p > m ≥ 1 ⇒ result ≤ m` | **REFUTED** `(3,1) → 3` |
| archetype-py `_ensure_workers` | `raw ≥ 1 ⇒ result == raw ∧ result ≥ 1` | **PROVED, `trusted: 0`** (29 steps) |
| archetype-py `_ensure_workers` | `raw ≥ 1 ⇒ result ≥ 100` | **REFUTED** `raw = 1` |
| archetype-py sum of violations | `a,b ≥ 0 ⇒ result ≥ a ∧ ≥ b` | PROVED |
| pencil-puzzles cell index | `r<rows ∧ c<cols ⇒ …` | SKIP — non-linear multiplication |

```
ИТОГО: доказано 3 | нарушено 2 | НЕ РЕШЕНО 0 | ЛОЖНЫХ ТРЕВОГ 0 | вне подмножества 1
```

The counterexample for `apogee` was checked in the authors' runtime: `node: f(3,1) = 3`.

## Honest boundaries

- **Nothing was sent outside**: no comment, no issue, no pull request.
- `Aletheore` — 194 hints, **not a single one confirmed**; moreover the scan ran before the `#621`
  fixes, so part of the `CRASH PATH` there belongs to an already-withdrawn false-alarm class.
- Non-linear arithmetic (`r * cols`) in the contract path is `SKIP`, not "proved".
- Go was not checked: there is no toolchain.

## What was checked

`ci-fast`, `proof-tamper` (35/35 forgeries rejected), `evm-proof-check`, `wasm-check`,
`receipts-check` (19 receipts), `metrics-guard`, the Ed25519 attestation with an external key.
The contract lock: 27 files, 95 contracts.
