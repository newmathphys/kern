# KERN v2.8.25

A release about **blindness nobody had noticed**, and about three classes of C arithmetic that the
bounds detector used to confuse into one.

> Russian version: [`RELEASE_NOTES_v2.8.25.md`](RELEASE_NOTES_v2.8.25.md).

## The main thing: `#501b` — stdint, integer promotion and unsigned wrap

The bounds detector (`--xray`) now distinguishes three physically different realities behind one and
the same breach predicate (`index_expr < 0` in the Int model):

| Class | Types | What actually happens |
|:--|:--|:--|
| **A** signed | `int`, `int8_t…int64_t`, `ssize_t`, `ptrdiff_t`, `i8…i64` | a plain negative index |
| **B** narrow unsigned **in C/C++** | `uint8_t`, `uint16_t`, `unsigned char/short`, `typedef uint8_t u8` | **integer promotion** (C11 §6.3.1.1): `(uint8_t)0 - 1 == -1` → `b[-1]`, a read **before** the buffer |
| **C** wide unsigned + **all** unsigned Rust/Zig | `uint32_t`, `uint64_t`, `size_t`, `u8…u64`, `usize` | unsigned underflow / wrap-around: `SIZE_MAX` or a panic |

The reason it did not work: `_c_type_key()` returned the key `uint8_t`, which is absent from
`_CLIKE_RANGES`, so the parameter **silently dropped out** of `ranges` — producing an honest but
useless skip "index type UNKNOWN".

Two-sided regressions in `make xray-check` — **7/7**: without a guard we accuse, under `if (i < 1)` we
stay silent; `u8` in Rust does **not** get the promotion diagnosis; `typedef uint8_t u8` in `.c` stays
class B. On clean corpora (cmark-gfm, C-like B2, `#318`) — **0 false positives**: one predicate, so a
harmless `buf[i]` with `i >= 0` is never accused.

## Demonstrations of value (self-checking, `rc=0`)

- `examples/iam_belnap_conflict.py` — two cloud policies collide head-on: `JOIN_K(T, F) = B` →
  **409 Conflict** with the request vector, instead of a quiet "deny wins". It uses the **live**
  `JOIN_K` from the example server.
- `examples/rlvr_anticheat_demo.py` — five AI-agent cheats (a swallowed exception, `sys.exit(0)` in a
  test, a `mock` in the code under test, a swapped constant and a quiet edge break in a
  "refactoring"): **KERN blocks 5/5**, while pytest does not see them. The fixtures are created in
  `tempfile.TemporaryDirectory()` — so that the global `--anti-cheat` does not take the demo script
  itself for a cheat.
- `examples/defi_fee.py` — splitting the amount `666 + 334 = 1000` bypasses the fee: `fee_down`
  **REFUTED** by a counterexample, `fee_up` **PROVEN** with `trusted: 0`.

## Hermeticity of the contour

- `#650` the `mutation-lock` case was **vacuous** under the `#630` isolation: in a git worktree `.git`
  is a pointer file, and writing the marker failed silently. The case and the checker now take the
  path via `git rev-parse --git-dir`.
- `#649` `CASE_TARGET` for three new cases (class #356) + the capability map: 210 targets,
  **0 unclassified**.
- `#648` `version-check` and `scorecard-check` were "wired in" only in **comments** — the orphan gate
  was looking for a substring. They are now wired in for real; the orphan parser sees only
  `make [-flags] <target>` without comments, and `#` is stripped with quote awareness.
- `#646` three new canfail cases: `sabotage-guard`, `orphan-gates`, `tools-laws` (the last one breaks
  the **body** of a function under an intact contract — the code is checked, not the specification).
- `#645` the AST audit of canfail rules merged into `sabotage_guard`: 207 literal rules, **0
  sabotages** in HEAD, **0 stale anchors**.
- `#644b` `"$(PYTHON)"` is quoted in all **208** Makefile recipes (a path containing a space,
  `Рабочий стол`, produced `make: /home/.../Рабочий: No such file`).
- `#641` `examples/ci/kern-gate.yml` became the **14th version surface**: the example's pin drifted
  (v2.8.3) and tripped `action-check` at the gate step **before** publication — that is, it blocked
  releases. Drift is now caught by the version gate.

## Five sabotages found and removed in this cycle

`src/core/kimg_reader.zig` (×2 — silently disabling checks), `src/core/eq2.zig`,
`tools/kern_contracts.py` (`#471a` — logic distortion), `formal/KernAllMath.lean`
(`CANFAIL_PROBE : True := by by sorry`) — the last one was what broke the Lean 4 mathematical contour
on GitHub. The class is closed by the `ЛОМАЕМ|SABOTAGE|CANFAIL_PROBE` markers and by AST guarding of
all `patch()` rules.

## What was checked

```
./tools/ci.sh --fast        -> rc=0   (25 green stages, 0 failures)
make xray-check             -> rc=0   (regressions #501b 7/7)
bash tools/version_check.sh -> ВЕРСИИ СОГЛАСОВАНЫ (14 surfaces)
make seal                   -> АТТЕСТАТ ВАЛИДЕН (Ed25519, kid verified), dirty=False
canfail                     -> 254 non-vacuous | 0 vacuous | 0 case errors
```

The SLSA attestation (in-toto, Ed25519) is attached to the release: `kern.intoto.jsonl`,
`kern.intoto.sig`. Verify with: `make verify-attestation`.
