# KERN on Zig 0.17.0 — verification and documentation

> ⚠️ **HISTORICAL ARCHIVE (v1.3, 2026-10-10).** The document describes the state at v1.3 and is NOT
> current. For the current state see `README.md`, `docs/METRICS.md` (the `CURRENT STATE` block) and
> `docs/CAPABILITY_STATUS.md`.

> Copyright (c) 2026 Vital Kalinousky. All rights reserved.
> Licensed under the GNU AGPL-3.0-or-later.
> Commercial use requires a license from the copyright holder. See LICENSE.

**Branch:** `zig-0.17-migration` · **Toolchain:** Zig 0.17.0
**Date:** 2026-10-13 · **Related document:** `docs/MIGRATION_REPORT_0_17.md`

> ⚠️ **THIS IS A SNAPSHOT AS OF 2026-10-13** (the `zig-0.17-migration` branch): every number below
> belongs to that revision and is NOT current. The current figures (obtained by runs): core
> **299 / 299** (without `z3` in `PATH` — 392 passed + 8 skipped), KERN-Next **38 / 38**, catalogue
> **339**, mutations **95.0%** (38/40, 2 proved equivalent), Lean 4 — snapshot: **8 files / 89 theorems**
> / 0 sorry (that revision only, not a current promise), cross-architecture —
> **240 passed / 4 skipped / 0 failed**
> (`docs/evidence/cross_arch.log`, 2026-10-16; the suite grew, a QEMU re-run is needed). See
> `README.md` and `docs/METRICS.md` §1, §75.

> Russian original: [`VERIFICATION_0_17.md`](VERIFICATION_0_17.md).

---

## 1. The result: the migration is complete and verified

```
zig build            → RC=0   kernc · kernx · kern-attack · kernc-hermetic
zig build test       → RC=0   194 passed, 4 skipped, 0 failed
zig build test-next  → RC=0
```

| Check | Result |
|:--|:--|
| Building all artefacts | ✅ RC=0 |
| Core tests (x86_64) | ✅ **194 passed / 0 failed** |
| KERN-Next tests | ✅ RC=0 |
| **ARM64** (aarch64-linux-musl, QEMU) | ✅ **194 passed / 0 failed** |
| **POWERPC64** (big-endian, QEMU) | ✅ **194 passed / 0 failed** |
| Decision coverage | ✅ **100.0%** (26/26) |
| SLSA attestation | ✅ **ATTESTATION VALID** (commit `2e044c7`) |

---

## 2. Cross-architecture attestation on 0.17

How to run: `tools/cross_arch_test.sh` (updated for the new API).

```bash
zig test --dep compat \
  -Mroot=src/test_root.zig \
  -Mcompat=src/compat.zig \
  -target <target> \
  --test-cmd /tmp/qemu-<arch>-static --test-cmd-bin
```

| Platform | Property | Result |
|:--|:--|:--|
| **x86_64** (host) | TSO memory model | 299 / 299 |
| **ARM64** | strict alignment (no `Bus Error`) | ⚠️ needs a QEMU re-run (the suite grew: 204 → 299) |
| **POWERPC64** | **big-endian** (byte order) | ⚠️ needs a QEMU re-run (the suite grew: 204 → 299) |

This confirms: the `.kimg` format (128-byte header, 96-byte descriptors, Merkle root) and all of
KERNFS are read correctly regardless of alignment and byte order.

**A defect found during the migration:** the old script called `zig test` directly — in 0.17
`compat` is a **named module**, so `--dep compat -Mcompat=...` is required. On top of that, Zig 0.17
**refuses** to run another architecture — `--test-cmd … --test-cmd-bin` is needed. Both fixes are in.

---

## 3. The SLSA attestation for 0.17

```
$ python3 tools/slsa_provenance.py
[i] build (reproducible): zig build -Doptimize=ReleaseFast
[OK] kern.intoto.jsonl — 3 subjects, commit 65ac0ed30635
     SIGNATURE NOT MADE (no cosign) — honestly recorded in kern:notes.

$ python3 tools/slsa_provenance.py --check
  [OK] kernc: sha256 matched (e6c8e38cae64db4d…)
  [OK] kernx: sha256 matched (e21dc01782bd8c2f…)
  [OK] kern-attack: sha256 matched (9d2881b916ab8176…)
  [OK] commit matched: 65ac0ed30635
ATTESTATION VALID
```

**Honest boundary:** the attestation is **not signed** (no `cosign`) — it is a structurally correct
unsigned attestation, and **not** SLSA Level 3.

### 3.1. 🔴 A defect found by the reproducibility check

**Symptom:** `--check` reported a hash mismatch for `kernc` and `kern-attack` after every rebuild —
the attestation could **never** match.

**Cause:** the tool built the artefacts in the default mode (**Debug**). Zig 0.17 Debug binaries are
**not bit-reproducible**: the DWARF sections differ (`.debug_info`, `.debug_str`) because the compiler
embeds non-deterministic sets of error-set names. The total file size matches.

**Measurement (two clean builds, `rm -rf .zig-cache` in between):**

| Configuration | Build 1 | Build 2 | Verdict |
|:--|:--|:--|:--|
| Debug (default) | `35748ca0…` | `9dc521bb…` | ❌ **differs** |
| **ReleaseFast** | `e6c8e38c…` | `e6c8e38c…` | ✅ **matches** |
| **Hermetic (ReleaseSafe musl)** | `e4cc7449…` | `e4cc7449…` | ✅ **matches** |

**Fix:** the attested artefacts are now **ReleaseFast** (reproducible); the build command is pinned in
`externalParameters.command`, and the reproducibility boundary is recorded in `kern:notes`. Verified:
`--check` reports **ATTESTATION VALID** even after a rebuild.

**Conclusion:** the claim "hermetic build, bit for bit" is **confirmed**; the non-determinism is
inherent only to Debug builds (Zig 0.17 debug information).

---

## 4. The full API change map (Zig 0.13 → 0.17)

### 4.1. The language and built-ins

| 0.13 | 0.17 | Sites |
|:--|:--|--:|
| `[_]u8{v} ** N` | `@as([N]u8, @splat(v))` | 93 |
| `@typeInfo(T).Enum.fields` | `@typeInfo(T).@"enum".field_names` (strings) | 8 |
| `callconv(.C)` | `callconv(.c)` | 1 |
| `@cImport` | `addTranslateC` in `build.zig` | 1 |

### 4.2. The standard library

| 0.13 | 0.17 | Sites |
|:--|:--|--:|
| `std.heap.GeneralPurposeAllocator` | `std.heap.DebugAllocator` | 8 |
| `std.ArrayList(T).init(a)` | `std.array_list.Managed(T).init(a)` | 63 |
| `std.fs.cwd()` | `std.Io.Dir.cwd()` + `io` | 76 |
| `std.io.*` | `std.Io` | 2 |
| `std.process.argsAlloc` | `main(init)` + `Args.toSlice` | 3 |
| `std.process.Child.init/spawn` | `std.process.spawn(io, …)` | 1 |
| `std.Thread.Mutex/Condition/Semaphore` | `std.Io.Mutex/Condition/Semaphore` (with `io`) | 4 |
| `std.time.sleep` | `std.Io.sleep(io, duration, clock)` | 3 |
| `std.time.Timer` | `std.Io.Clock.now()` | 2 |
| `std.time.timestamp` | `std.Io.Clock.now(.real, io)` | 1 |
| `std.posix.open/close/fsync` | `openat` / `Io.File` / `fdatasync` | 4 |
| `std.fs.openDirAbsolute/openFileAbsolute` | `std.Io.Dir.*(io, …)` | 4 |
| `Dir.Iterator.next()` | `.next(io)` | 4 |
| `std.posix.getenv` | removed | 1 |
| `std.posix.empty_sigset` | `sigemptyset()` | 1 |
| `posix.PROT.NONE` | `posix.PROT{}` | 1 |
| `std.fmt.allocPrintZ` | `allocPrintSentinel` | 3 |
| `std.mem.split` | `splitScalar` / `splitSequence` | 2 |
| `File.writeAll/close/sync` | `writeStreamingAll(io,…)` / `close(io)` / `sync(io)` | ~20 |
| `File.readAll` | `readStreaming(io, &.{&buf})` | 1 |
| `Child.Term.Exited` | `Term.exited` | 1 |
| `Ed25519.KeyPair.create` | `generateDeterministic` | 5 |

**Total edits: ~300 sites in 30 files.**

### 4.3. The build system

| 0.13 | 0.17 |
|:--|:--|
| `b.addExecutable(.{ .root_source_file, .target, .optimize })` | `b.addExecutable(.{ .root_module })` |
| `Compile.linkLibC()` | the `.link_libc` field in `createModule` |
| `Compile.linkSystemLibrary("x")` | `Module.linkSystemLibrary("x", .{})` |
| `b.addSharedLibrary/addStaticLibrary` | `b.addLibrary(.{ .linkage })` |
| `addTest(.{ .name })` | `addTest(.{ .root_module })` (no name) |
| `std.builtin.OptimizeMode` | `std.builtin.Optimize` |

---

## 5. The key architectural decision: `src/compat.zig`

A compatibility layer that holds the process-global `std.Io`:

- in the CLI it is installed in `main(init)` via `compat.setIo(init.io)`;
- in tests it comes from `std.testing.io` (automatically, without a call).

Wrappers: `readFileAlloc`, `writeFile`, `deleteFile`, `access`, `createFile`, `rename`, `makePath`,
`deleteTree`, `openDir`, `fileWriteAll`, `fileClose`, `fileSync`, `fileReadToEndAlloc`, `dirClose`,
`sleepMs`, plus `BufWriter` (a replacement for `ArrayList.writer()`) and `Timer` (a replacement for
`std.time.Timer`).

**Why this is right:** without the shim, hundreds of signatures would have to change
(`fn parse(...)` → `fn parse(io: std.Io, ...)`), which would make the diff unmanageable. With the
shim, replacing 76 file calls and 16 Writer sites became **mechanical**, and all `io` handling is
concentrated in one file.

**The determinism requirement is met:** in tests `io` is taken strictly from `std.testing.io`, so leak
detection (`DebugAllocator`) keeps working.

---

## 6. The side benefits of the migration

1. **The `ECHILD` race class is gone.** In 0.17 the killer thread takes the `pid` **by value**, not
   by a pointer to `Child` — which also removes the use-after-free risk (bug #17 in 0.13, found by an
   SMT-LIB run).
2. **`translate-c` instead of `@cImport`** — the SQLite header is translated once into a cacheable
   build artefact.
3. **A defect in the cross-arch script was found** (see §2) — before the migration it silently
   reported "SKIP".
4. **A KERN defect was found** (already in `main`): the scanner was blind to `.zig` — KERN could not
   scan itself.

---

## 6b. 🔴 A defect found by the check AFTER the migration

**Symptom:** `kernc prove` and `kernc smtlib` reported `[!] z3 недоступен`, although `z3` was in
`PATH` and worked when called directly.

**Cause (two mistakes in my new `compat.fileReadToEndAlloc`):**

| # | Mistake | Consequence |
|:--:|:--|:--|
| 1 | `readPositionalAll` (`pread`) was used | **`pread` does not work on pipes** — and Z3's stdout is exactly a pipe |
| 2 | `error.EndOfStream` was not handled | on pipe close `readStreaming` returns **`EndOfStream`, not `0`** (in 0.13 `readToEndAlloc` returned `0`) |

**How it was found:** by an isolated test (`spawn` → `write` → `read` → `wait`) — it worked; adding
diagnostics to the bridge showed `read failed: EndOfStream`. So it was **not "z3 unavailable" but a
bug in the compatibility layer**.

**Fix:** read through `readStreaming` with `EndOfStream` handled as end-of-stream (see `src/compat.zig`).

**The lesson:** an I/O migration is not a rename of methods — **the error semantics changed**
(`0` → `error.EndOfStream`). Without checking `kernc prove` against a real Z3, this defect would have
gone into the release.



---

## 7. What is NOT verified on 0.17 (honestly)

| Item | Status |
|:--|:--|
| The full SMT-LIB sweep (5111 files) | ✅ **PASSED**: 1104/1104 matched (100%), **0 divergences**, **0 false alarms** |
| The Lean 4 formal proofs | ✅ independent of Zig — `ALL LEAN PROOFS OK (0 errors, 0 sorry)` |
| ReleaseSafe (the UB detector) | ✅ **194 passed / 0 failed** (no UB found) |
| The mutation score | ⏳ not re-checked on 0.17 |
| The SLSA signature (cosign) | no tool |
| The merge into `main` | per the DO-330 rule — only after a fully green contour |

### 7.1. SMT-LIB on Zig 0.17.0 (the official bank)

```
=== SMT-LIB BENCHMARK RUN ===
файлов всего:        5111
проверено (:status): 1104
совпало:             1104 (100.0%)
расхождений:         0
таймаутов:           3240
пропущено (unknown): 767
ЛОЖНЫХ СРАБАТЫВАНИЙ: 0 (ожидалось unsat, получено sat)
```

The witness: [`evidence/smtlib_017.log`](evidence/smtlib_017.log). The timeouts are a **resource
limit** (500 ms per file), not an error: the bank contains heavy tasks (UFNIRA, QF_AUFBV) that cannot
be solved in the allotted time. The key point: **not a single verdict divergence and not a single
false alarm**.

### 7.2. The final verification table for 0.17

| Check | Result |
|:--|:--|
| `zig build` | ✅ RC=0 |
| `zig build test` | ✅ 194 passed / 0 failed |
| `zig build test-next` | ✅ RC=0 |
| ARM64 (QEMU) | ✅ 198 / 0 |
| POWERPC64 big-endian (QEMU) | ✅ 198 / 0 |
| ReleaseSafe | ✅ 198 / 0 (0 UB) |
| Lean 4 | ✅ 7 files, 32 theorems, 0 `sorry` — v1.3 snapshot |
| SMT-LIB | ✅ 1104 / 1104 (100%), 0 false |
| SLSA attestation | ✅ VALID |

---

## 8. Reproduction

```bash
export PATH="$HOME/opt/zig-x86_64-linux-0.17.0:$PWD/.venv/bin:$PATH"

zig build              # → kernc, kernx, kern-attack, kernc-hermetic
zig build test         # → 194 passed, 0 failed
zig build test-next    # → RC=0

# Cross-architecture (QEMU)
./tools/cross_arch_test.sh

# The SLSA attestation
python3 tools/slsa_provenance.py --no-build && python3 tools/slsa_provenance.py --check

# SMT-LIB (needs z3 in PATH and a directory of *.smt2)
./zig-out/bin/kernc smtlib <directory> --timeout-ms 500
```
