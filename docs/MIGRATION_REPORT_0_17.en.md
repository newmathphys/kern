# KERN's migration to Zig 0.17.0 — a status report

> ⚠️ **HISTORICAL ARCHIVE (v1.3, 2026-10-10).** The document describes the state at v1.3 and is NOT
> current. For the current state see `README.md`, `docs/METRICS.md` (the `CURRENT STATE` block) and
> `docs/CAPABILITY_STATUS.md`.

> Copyright (c) 2026 Vital Kalinousky. All rights reserved.
> Licensed under the GNU AGPL-3.0-or-later.
> Commercial use requires a license from the copyright holder. See LICENSE.

> Russian original: [`MIGRATION_REPORT_0_17.md`](MIGRATION_REPORT_0_17.md).

**Branch:** `zig-0.17-migration` · **Toolchain:** Zig 0.17.0 (`~/opt/zig-x86_64-linux-0.17.0`)
**Baseline (`main`):** Zig 0.13.0 — **frozen, attested, green**.

## ✅ STATUS: THE MIGRATION IS COMPLETE (commit `de66086`)

```
zig build        → RC=0   (kernc, kernx, kern-attack, kernc-hermetic)
zig build test   → RC=0   (core tests)
zig build test-next → RC=0 (KERN-Next tests)
```

All 3 blockers of §3 are closed, plus 13 further API changes uncovered by the tests.

---

## 1. The main conclusion: this is NOT "74 sites", it is a rewrite of the I/O layer

The initial estimate ("replace `@intFromEnum`, `allocPrint`, `addArgs` — 74 places") turned out to be
**wrong**. Checking against the real 0.17.0 compiler showed:

| Claim | 0.17.0 check | Verdict |
|:--|:--|:--|
| `@intFromEnum` → `@backingInt` (20 sites) | ✅ compiles as is | **NOT a blocker** |
| `@enumFromInt` → `@fromBackingInt` (6) | ✅ compiles | **NOT a blocker** |
| `std.fmt.allocPrint` → `alloc.print` (43) | ✅ the function exists (`fmt.zig:625`) | **NOT a blocker** |
| `std.builtin` → `std.lang` (4) | ✅ `std.builtin` is an alias of `lang` | **NOT a blocker** |
| `[_]u8{0} ** N` | ❌ the operator was removed | **blocker** |
| `std.ArrayList(T).init(alloc)` | ❌ became unmanaged | **blocker** |
| `std.fs.cwd()` | ❌ removed → `std.Io.Dir` + `io` | **blocker (76 sites)** |
| `std.io.*` | ❌ removed → `std.Io` | **blocker** |
| `std.process.argsAlloc` | ❌ → `main(init)` + `toSlice` | **blocker** |
| `std.process.Child.init/spawn` | ❌ → `std.process.spawn(io, …)` | **blocker** |
| `std.heap.GeneralPurposeAllocator` | ❌ → `DebugAllocator` | **blocker** |
| `@typeInfo().Enum.fields` | ❌ → `.@"enum".field_names` (strings) | **blocker** |
| `@cImport` | ❌ → `addTranslateC` in build.zig | **blocker** |
| `std.mem.split` | ❌ → `splitScalar`/`splitSequence` | **blocker** |
| `std.fmt.allocPrintZ` | ❌ → `allocPrintSentinel` | **blocker** |
| `std.posix.open` / `fsync` | ❌ → `openat` / `fdatasync` | **blocker** |
| `File.writeAll/close/sync` | ❌ → `writeStreamingAll(io,…)`/`close(io)` | **blocker** |

**Bottom line:** Zig 0.17 performed a full revision of I/O (`std.Io`, "Writergate 2.0"). File
operations now require an **explicit `io` parameter** that has to be threaded through signatures.
That is ~250 sites, not 74.

---

## 2. What was DONE on the branch (commits `245d9cd`, `7e3e229`)

| What | Sites | How |
|:--|--:|:--|
| `[_]u8{v} ** N` → `@as([N]u8, @splat(v))` | **93** | `tools/migrate_017.py` |
| `GeneralPurposeAllocator` → `DebugAllocator` | 8 | regex |
| `@typeInfo().Enum.fields` → `.@"enum".field_names` | 8 | regex |
| `std.ArrayList(` → `std.array_list.Managed(` | 63 | regex |
| `std.fs.cwd().X` → `compat.X` | **76** | regex + a shim |
| `main()` → `main(init)` + `setIo(init.io)` | 3 | by hand |
| `argsAlloc` → `Args.toSlice(init.minimal.args, alloc)` | 3 | by hand |
| `File.writeAll/close/sync` → `compat.file*` | ~20 | regex |
| `std.mem.split` → `splitScalar` | 2 | regex |
| `allocPrintZ` → `allocPrintSentinel` | 1 | regex |
| `std.posix.open/fsync` → `openat/fdatasync` | 2 | regex |
| `build.zig`: the `compat` module for all targets | — | by hand |

**A new artefact:** `src/compat.zig` — the compatibility layer. It holds the process-global `std.Io`
(from `main(init)` in the CLI, `std.testing.io` in tests) and wraps file operations. This is the key
to making the replacement of 76 sites **mechanical** instead of requiring every signature to be
edited.

---

## 3. Blockers (ALL CLOSED, commit `de66086`)

```
src/next/catalog.zig:13          @cImport (SQLite)  → addTranslateC in build.zig
src/verifier/z3_bridge.zig:118   Child.init         → std.process.spawn(io, opts)
Writer layer: ArrayList.writer() (16 sites)         → std.Io.Writer.Allocating
```

### 3.1. `@cImport` (SQLite) — 1 site
Create `src/sqlite_c.h` with `#include <sqlite3.h>`, and in `build.zig`:

```zig
const sqlite_c = b.addTranslateC(.{ .root_source_file = b.path("src/sqlite_c.h") });
kernx_mod.addImport("sqlite_c", sqlite_c.createModule());
```

In `catalog.zig`: `const c = @import("sqlite_c");` instead of `@cImport`.

### 3.2. The Z3 bridge (`Child`) — 2 sites
The new API: `std.process.spawn(io, .{ .argv = …, .stdin = .pipe, .stdout = .pipe })`.
**A simplification:** `std.process.run(gpa, io, .{ .argv, .stdout_limit, .stderr_limit, .timeout })`
appeared, which reads the pipes itself and keeps the timeout — this **eliminates the killer thread**
together with a whole class of `ECHILD` races we had been catching earlier.

### 3.3. The Writer layer — 16 sites
`ArrayList(u8).writer()` → `std.Io.Writer.Allocating`:

```zig
var aw: std.Io.Writer.Allocating = .init(alloc);
defer aw.deinit();
const w = &aw.writer;
// … w.writeAll / w.print …
return aw.toOwnedSlice();   // instead of buf.toOwnedSlice()
```

**Remaining estimate:** 2–4 hours of careful work + a full re-run of the verification.

---

## 4. An honest risk assessment

| | |
|:--|:--|
| **Upside of migrating** | a fresh compiler, `translate-c` instead of `@cImport`, BSP, std bug fixes |
| **Cost** | 🔴 **the whole verified baseline is zeroed**: 192 tests, SMT-LIB 1796/1796, ARM64/PPC64 191/191, the SLSA attestation, 16 fixed bugs — all measured on 0.13.0 |
| **Risk** | ~250 sites threading `io`; a mistake → a leak or a crash. That is why the migration goes **in an isolated branch** and `main` is untouched |
| **Benefit for KERN** | moderate: the unique part of KERN is the mathematics and the `.kimg` format, and neither depends on the Zig version |

---

## 5. The state of the branches

| Branch | Toolchain | Status |
|:--|:--|:--|
| **`main`** | Zig 0.13.0 | ✅ **frozen**: `zig build` rc=0, decision coverage 100% (30/30), 192 tests — the attested baseline |
| **`zig-0.17-migration`** | Zig 0.17.0 | ✅ **complete**: `zig build` / `test` / `test-next` / cross-arch / SLSA — RC=0 |

**The rule (DO-330):** `main` is the immutable basis of trust; a migration has no right to break the
reference. Until the branch is fully green, there is no merge.

---

## 6. What the migration process itself produced (already)

1. **A KERN defect was found:** the scanner `scan_to_kern.py` was blind to `.zig` — KERN **could not
   scan itself**. Fixed (already in `main`). A scan of Zig 0.17.0: 5000 artefacts, **276 unfinished
   places**, including in `compiler/Maker.zig` — the very new component of the 0.17.0 build system.
2. **The API contracts of 0.17.0 were proved** (3/3): `std.lang.Optimize` distinguishes 4 modes;
   `@splat` is equivalent to `**`; `LinkMode.static ≠ dynamic`.
3. **An exact map of 17 API changes** — instead of a wrong list of 5.

---

## 7. Reproduction

```bash
# The reference (0.13.0)
git checkout main && export PATH="$PWD/.venv/bin:$PATH"
zig build && zig build test          # → rc=0, 192 tests

# The migration (0.17.0)
git checkout zig-0.17-migration
export PATH="$HOME/opt/zig-x86_64-linux-0.17.0:$PATH"
zig build 2>&1 | head               # → 3 blockers (see §3)

# The automatic `**` migrator
python3 tools/migrate_017.py --dry-run src/
```

