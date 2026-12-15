# Platforms: what is verified, what builds, what is not supported

> **Document status:** filled in from actual runs (0K.11). Not a single line below is a promise:
> where it says "builds", that was checked by a command; where it says "not supported", the exact
> blocker is named.

> Russian version: [`PLATFORMS.md`](PLATFORMS.md).

## The matrix

| Target | Core (`kernc`) | C-ABI (`libkern`) | Tests | How it is checked |
|:--|:--|:--|:--|:--|
| **x86_64-linux** | ✅ | ✅ | ✅ 402 | `make ci-fast`, `make ci` |
| **aarch64-linux** | ✅ | ✅ | ✅ 394 passed + 8 skipped | QEMU, `make cross-arch` |
| **powerpc64-linux (big-endian)** | ✅ | ✅ | ✅ 394 passed + 8 skipped | QEMU, `make cross-arch` |
| **x86_64-linux-musl (static)** | ✅ | — | — | `zig build hermetic` (the attested artefact) |
| **wasm32** | ✅ | — | — | `zig build wasm` (`kernc.wasm`, 121 486 B) |
| **aarch64-macos** | ❌ | ✅ | — | CI: `zig build lib -Dtarget=aarch64-macos` |
| **x86_64-windows** | ❌ | ❌ | — | does not build, see the blockers |

## Why macOS gets the library only

`kernc` for macOS can be built, but `zig build` (the `install` step) pulls in `kernx`, which links
against the system `sqlite3`:

```
error: unable to find dynamic system library "sqlite3" using strategy paths_first
```

Zig's cross-compilation does not ship macOS SDK stubs for `libsqlite3.tbd`. The `libkern.dylib`
library, however, does build and is checked in CI.

## Why Windows is not supported

Three compilation errors in POSIX-specific code (checked with
`zig build lib -Dtarget=x86_64-windows-gnu`):

| File:line | Reason |
|:--|:--|
| `src/compat.zig:143` | `process.Environ.GlobalBlock` has no `slice` field outside POSIX |
| `src/verifier/z3_bridge.zig:227` | expected `i32`, got `*anyopaque` (a type from a POSIX call) |
| `src/core/kimg_writer.zig:219` | `c.AT.FDCWD` (`AT_FDCWD`) is absent from the Windows CRT |

On top of that, `kernx` requires `-lsqlite3`, for which there is no Windows artefact in CI.

**This is not a "known limitation for the future" but an honest boundary:** the core code uses the
POSIX API for processes and file descriptors. Windows support is a separate track (backlog), not
something that "should work".

## What is checked automatically

| Gate | What it proves |
|:--|:--|
| `make cross-arch` | the core passes its tests on aarch64 and ppc64 (big-endian) under QEMU |
| CI job `cross-compile` | `libkern` builds for `aarch64-macos` |
| `make c-abi-test`, `make c-abi-threads` | the C-ABI links and works (including 8 threads) |
| `make hermetic` | a static musl binary, byte-for-byte reproducible |

## The rule

If a platform is not in this table, it is **not supported**, even if it happens to build. Adding a
platform starts with running the tests on it, not with a line in the README.
