# KERN v2.8.24 — sabotage does not ride into the commit

This release closes five defects, each found **by measurement**, not by guessing. Three of them are in
the project's own gates.

> Russian version: [`RELEASE_NOTES_v2.8.24.md`](RELEASE_NOTES_v2.8.24.md).

## `#627`/`#628`: an interrupted `canfail` landed in the commit

The `canfail` stand proves that the checks are able to fail: it **temporarily** injects the marker
`ЛОМАЕМ` ("we break") and deliberately wrong code into the sources. If the stand is interrupted, the
sabotage stays in the tree.

**Measured:** three committed sabotages.

| File | What sat in the commit | Effect |
|:--|:--|:--|
| `src/core/kimg_reader.zig` | `return MerkleRootMismatch; // ЛОМАЕМ: always a mismatch` | the build failed: `error: unused local constant` |
| `src/core/eq2.zig` | `… // ЛОМАЕМ: ~ is no longer an inversion` | the same |
| `src/core/kimg_reader.zig` | `… // ЛОМАЕМ: no check` | **silently removed the object-table bounds check** |

All three were restored from the pre-injection version. A fuse was added —
`tools/sabotage_guard.py` (target `make sabotage-guard`, a stage in `ci-fast`, registered as `CHECK`):

* `R1` no sabotage markers (`ЛОМАЕМ` / `SABOTAGE`) in `src/` at `HEAD`;
* `R2` `tools/canfail.py` — a **named** exception (the stand must know the markers);
* `R3` the gate **is able to fail**: a file with a marker in a temporary tree yields `rc=1`.

The scan looks **only at the commit** (`git grep HEAD -- src`): during a run other stands legitimately
inject and remove markers, and scanning the working tree produced a false alarm (also measured and
fixed the same day).

## `#626`: `seal` counted its own artefacts as dirt

`dirtyTree=true` appeared from a perfectly clean start: `kern.intoto.*` and the regenerated
`docs/evidence/all_capabilities_real_*.log` — which `seal` itself creates — were counted. That made the
"seal → commit → seal" cycle never converge, and `verify-attestation` failed forever.

Its own artefacts are now excluded **by name** (the list is printed), and everything else is counted.
Checked on a live run:

```
[OK] kern.intoto.jsonl — 1 subject, commit ca277e09ae9f, dirty=False
ATTESTATION VALID → ATTESTATION VERIFIED (with an external key)
```

## `#624`: a `canfail` anchor was nailed to a version

Case `N13` replaced the **hard-coded** string `releases/download/v2.8.3` in the README. After the 2.8.23
release the anchor disappeared → CI went red. The local `ci-fast` was green because `canfail` is not
part of it — that gap is exactly what produced the red cross. The version is now read from
`server.json`, and the case remains able to fail.

## `#625`: `--diff-equiv` crashed on a real file

An audit of the `archetype-py` history (cloned with `--depth 80`) exposed
`TypeError: NoneType is not a container` on a 1033-line file: the function body was not extracted, and
the code tested `"_havoc_" in ba`. Now you get `[SKIP] body not extracted` instead of a traceback.

The honest result of the same attempt: after the fix both real commit pairs returned `NOT COMPARABLE`
— arbitrary commits rarely contain the same function inside one subset. A "blind audit of refactor
commits" requires **selecting pairs** (`docs/TIME_MACHINE_BENCHMARK.en.md`).

## Added

* `tools/migration_bench.py` — "is the rewrite equivalent?" in one command: `EQUIVALENT` /
  `DIVERGED` (with the input) / `NOT COMPARABLE` (non-linear arithmetic — honestly).
* `docs/TIME_MACHINE_BENCHMARK.{md,en.md}`, `docs/КАК_ПРОВЕРИТЬ_ЗАКОН.md` + its English edition.

## What was checked

`ci-fast` (208 CHECK targets), `sabotage-guard` + its selftest, `proof-tamper` (35 forgeries — 0
accepted), `wasm-check`, `metrics-guard`, `registry` (defect numbers unique, 563 rows), the Ed25519
attestation.
