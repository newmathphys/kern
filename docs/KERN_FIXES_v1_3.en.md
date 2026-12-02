# KERN v1.3 — defect-elimination report (with proofs)

> ⚠️ **HISTORICAL ARCHIVE (v1.3, 2026-10-10).** The document describes the state at v1.3 and is NOT
> current. For the current state see `README.md`, `docs/METRICS.md` (the `CURRENT STATE` block) and
> `docs/CAPABILITY_STATUS.md`.

> Russian original: [`KERN_FIXES_v1_3.md`](KERN_FIXES_v1_3.md).

**Date:** 2026-10-10 · **Method:** build, run, tests in Debug and ReleaseFast.
**Rule:** every statement is confirmed by a command, an exit code and output.

Earlier audits (`docs/archive/KERN34_AUDIT.md`, `docs/archive/KERN9_SUITE_AUDIT.md`) recorded the
defects. Here is what was FIXED and how that is proved.

---

## FIX 1: the Gates of Truth were bypassed by ONE BYTE

**Before:** `runTrustedChecker` read the verdict from `payload[0]`:

```zig
const magic = payload[0];          // <-- a byte from the AI
if (magic == 0xAA) return .Proved; // <-- the AI controlled the verdict
```

**After:** the verdict is formed ONLY by `TrustedChecker` (an external solver process);
`cert.witness_payload` is an INPUT to the checker, not the verdict. With no checker configured →
`.Unknown` → `e=0` (safe by default).

**Proof (a live `kern-attack` run):**

```
########## АТАКА 1: ИИ присылает ОДИН БАЙТ вместо доказательства ##########
Вердикт: N, e=0
>>> ИТОГ: код НЕ допущен — один байт больше не работает <<<
```

**Tests:** `FIX OF ATTACK 1: a single byte 0xAA no longer gives e=1` (in admission_gate) and
`FIX OF ATTACK 1: a single byte 0xAA does NOT give e=1 (the vulnerability is closed)` (in
exhaustive_suite) — both OK. `runTrustedChecker` was deleted.

---

## FIX 2: KERNFS could not find a single file (Phases 1/3 were incompatible)

**Before:** the v1.2 golden vector contained ONE object of type `0x0001` with no path; there was no
string pool; `payload_offset` was treated as absolute.

**After:** the **v1.3** image (`tools/golden_v1_3.py`, 410 bytes):

- a string pool between the object table and the payload;
- a source object `0x0002` and a claim object `0x0005` — BOTH with paths;
- `payload_offset` and `logical_path_offset` are RELATIVE to `data_payload_offset` (exactly as the
  KIMG spec says: "Data offset (from data_payload_offset)", "Index of the file name in the string
  pool");
- the Belnap status moved to flag bits 2-3 so it does not collide with `HAS_LOGICAL_PATH` (bit 1 from
  the spec).

**Proof (a live `kern-attack` run):**

```
########## АТАКА 2: KERNFS на согласованном образе v1.3 ##########
  /raw/src/main.zig -> НАЙДЕНО (22 б): pub fn main() void {}
  /claims/L0_AlignmentInvariant.kern/status -> НАЙДЕНО (view): T
  /claims/L0_AlignmentInvariant.kern/contract.json -> НАЙДЕНО (28 б): {"pre":"true","post":"true"}
  запись -> ошибка: AccessDenied (ожидаем AccessDenied)
>>> ИТОГ: роутер находит объекты — Фазы 1 и 3 согласованы <<<
```

**Tests:** `FIX OF PHASES 1/3: mountFromBytes finds a file and returns a zero-copy slice` — OK.

---

## FIX 3: `MerkleRootMismatch` was declared but NEVER returned

**After:** `KimgHeader.verifyMerkleRoot` recomputes the root over the object table and compares it
with `root_digest`. One scheme for Python and Zig:

```
leaf_i = SHA256(0x00 || "KIMG-ENTRY-LEAF-V1\0" || entry_bytes_i)
root   = SHA256(0x00 || "KIMG-MERKLE-ROOT-V1\0" || leaf_0 || ... || leaf_{n-1})
```

**Tests:** `MERKLE: recomputing the root matches and catches substitution`,
`FIX MERKLE: substituting a byte in the image breaks mounting` — OK.

---

## FIX 4: `AccessDenied` was declared but `FileNotFound` was returned

**After:** KERNFS has an explicit `write()` that returns `AccessDenied` (CONF-06). KERNFS is
read-only.

**Test:** `FIX CONF-06: writing to KERNFS is rejected with AccessDenied` — OK.

---

## FIX 5: the semantics of the `allowed_checkers` mask

The mask is `1 << checker_id`. So `allowed_checkers = 1` allows checker 0, NOT checker 1; checker 1
needs `2`. `VerificationPolicy.allows()` was added, with the test
`policy: allowed_checkers is a bit mask 1 << checker_id`.

---

## FIX 6: "Fake Witness Rejection" did not work as advertised

The mechanism "reject witnesses shorter than 8 bytes" was DELETED together with the
`FakeWitnessRejected` error: that was not a defence but a disguise. A refusal is now a direct
consequence of the fact that with no external checker there is no verdict (test
`AI-01b: a short witness without an external checker is not admitted`).

---

## FIX 7: `verify`/`ls`/`cat`/`report` were stubs

**After:** every `kernc` command mounts KERNFS through `mountFromBytes` (header parsing + Merkle
verification + safe table parsing) and really reads the image. `report` builds the report FROM THE
IMAGE.

**Proof:**

```
$ kernc check-integrity tests/fixtures/valid_v1_3.kimg
[OK] Целостность: заголовок + Merkle-корень совпали. Эпоха: 1.3, объектов: 2
$ kernc ls tests/fixtures/valid_v1_3.kimg
[L3] Объектов в образе: 2
  type=0x0002 size=22 path=`src/main.zig`
  type=0x0005 size=28 path=`L0_AlignmentInvariant.kern`
$ kernc cat tests/fixtures/valid_v1_3.kimg /raw/src/main.zig
pub fn main() void {}
$ kernc verify tests/fixtures/valid_v1_3.kimg
  claim `L0_AlignmentInvariant.kern`: ЗАЯВЛЕННЫЙ статус в образе = T
    Врата Истины: e=0 (N) — внешний прувер не сконфигурирован
```

---

## FIX 8: mask wraparound of `checker_id` (the vulnerability was ALSO in the spec itself)

**Where:** `VerificationPolicy.allows()`.

**Before (both in the document's specification and in our code):**

```zig
const checker_mask = @as(u32, 1) << @as(u5, @truncate(cert.checker_id));
```

`@truncate(checker_id)` (u32 → u5) **wraps** the index: 32 → 0, 64 → 0, … So an untrusted checker
with `checker_id = 32` obtained **the rights of checker 0**. If the policy allowed checker 0, then
"checker 32" passed the Gates of Truth.

**After:**

```zig
if (checker_id >= 32) return false;              // fail-closed
const mask = @as(u32, 1) << @as(u5, @intCast(checker_id));
```

**Proof:** the test `🔴 FIX: checker_id >= 32 does NOT get the rights of checker 0` verifies that
`allows(32) = allows(64) = allows(96) = allows(maxInt(u32)) = false` even with
`allowed_checkers = 0xFFFFFFFF`.

> IMPORTANT: this is a defect of the **specification itself**, not only of the implementation. KERN is
> deliberately STRICTER than the spec: what the spec lets through, KERN rejects.

---

## FIX 9: the `.kimg` parser skipped 2 mandatory checks from the specification

**Where:** `KimgHeader.parse()`.

The specification (`src/core/kimg_reader.zig`) requires:

```zig
if (header.major != 1) return KimgError.UnsupportedVersion;
if (header.hash_algo != 1 and header.hash_algo != 2) return KimgError.InvalidHashAlgo;
```

**Before:** the fields were read but **not checked**:
* an image with another major version (a different layout) was parsed by v1 rules SILENTLY;
* an image with an arbitrary hash algorithm was accepted, and the diagnostic was **FALSE** ("Merkle
  mismatch" instead of "wrong algorithm").

**After:** both checks added; the `UnsupportedVersion` / `InvalidHashAlgo` errors exist; field 20..24
was renamed `schema_version` → `hash_algo` (the spec's name; the values matched: 2 = SHA-256).

**Proof:** the tests `🔴 SPEC: a major version != 1 is rejected` and
`🔴 SPEC: hash_algo outside {1,2} is rejected`.

**Found on the side:** 18 tests started failing after the checks were added — their fixtures built
the header BY HAND and forgot fields. A single constructor `KimgHeader.fillValid()` was introduced to
rule out drift.



---

## FIX 10: `Eq2.encode(p, n)` from the specification was missing

The spec's public API (16.1.7) contains `Eq2.encode(pos, neg)` (`code = p | (n<<1)`) and the methods
`p()`/`n()`. We did not have them (nobody called them, but the API was incomplete). Added, together
with the aliases and an exhaustive test.

---

## FIX 11: the mutation tester WROTE INTO THE SOURCES (it destroyed edits)

**Where:** `tools/mutate_zig.py`.

**What happened.** The mutator opened the **original** file for writing, injected a mutation, ran the
tests and "restored" the source from a copy read BEFORE the mutation.

Consequences (all three were really observed):
1. **Destroying other people's edits.** Edits in `kernfs_router.zig` made during the run were
   **annihilated** by restoring a stale copy — two new tests vanished without a trace.
2. **False failures.** A parallel `zig test` (or a build) saw the MUTANT instead of the real code:
   tests "failed" sometimes with `InvalidReservedBytes`, sometimes with `FileNotFound`, and with a
   **different set** from run to run. Individually every test passed — a classic race.
3. **Corrupting the repository on a crash.** If the process is killed mid-mutation, the mutant stays
   in the sources.

**After:**
* mutations are injected ONLY into a **copy of the tree** (`tempfile.mkdtemp` + `copytree`); the
  original files are never opened for writing;
* a lock file `.mutation.lock` forbids parallel runs (in `.gitignore`);
* at the start and the end a **sha256 of the whole `src/`** is computed — if the original changed,
  CRITICAL is printed;
* the working copy is removed in `finally`.

**Proof:** the run prints `[i] original integrity confirmed (sha256 9c96c2006d1d4bda…)`.

---

## FIX 12: false "surviving" mutants from mutations INSIDE comments

**Where:** `tools/mutate_zig.py`, `collect()`.

The line `PayloadTampered, // SHA-256(payload) != digest` — the mutation `!=` → `==` was applied to
the **comment text**, changed no behaviour, and yet was reported as a "surviving mutant" (a false
"hole in the tests"). Now the tail after `//` is cut off before mutation sites are searched for.

---

## FIX 13: "51 GB/s" is RAW addressing, not reading data

The full explanation and measurements are in `docs/METRICS.md` §4. In short:

| Path | Speed |
|:--|--:|
| RAW (slice addressing, no verification) | **76 008 MB/s** |
| Safe read (+ SHA-256 verification) | **231 MB/s** (330× slower) |

An explicit `objectPayloadRaw()` was introduced with the warning "does not verify integrity";
`perf_bench` prints BOTH numbers.

---

## Python ↔ Zig CROSS-COMPATIBILITY confirmed

```
$ kernc check-integrity tests/fixtures/valid_v1_3.kimg   # image built by Python
[OK] Целостность: заголовок + Merkle-корень совпали. Эпоха: 1.3, объектов: 2

$ kernc build examples/hello_world.kern -o /tmp/zig_made.kimg   # image built by Zig
$ python3 - <<'PY'   # parsing the image in Python
magic      : b'KIMG\r\n\x1a\n'
major/minor: 1 3
header_size: 128 algo: 2
checksum OK: True
Merkle OK  : True
PY
```

The format and the Merkle domains (`\x00KIMG-ENTRY-LEAF-V1\x00`, `\x00KIMG-MERKLE-ROOT-V1\x00`) match
byte for byte.

---

## KERN-Next: the readiness criteria (§20) — all 10 met

| # | Criterion | Proof |
|:--|:--|:--|
| 1 | read `.kern` | `parser.zig`, test `PARSER: the full project from example §6` |
| 2 | a SQLite catalogue | `catalog.zig`; `sqlite3 .kernnext/project.kdb "SELECT ..."` works |
| 3 | claims/evidence/relations | the `claims`, `evidence`, `relations` tables are filled |
| 4 | snapshot | `.kernnext/project.ksnap` (deterministic, sorted) |
| 5 | report | `.kernnext/report.md` |
| 6 | agent packet | `.kernnext/agent_packet.json` |
| 7 | snapshot diff | `kernx diff` → `[DIFF] +2 / -2` with exact lines |
| 8 | parser/validator tests | 13 KERN-Next tests, all OK |
| 9 | stable IDs | `stableId = kind:slug`; a test re-parses |
| 10 | skipping unchanged work | a repeated `kernx build` → `[=] No changes — skipped (cache)` |

---

## Final runs

| Run | Result |
|:--|:--|
| `zig build` | exit 0 (kernc, kern-attack, kernx) |
| `zig test src/test_root.zig` (Debug) | **36/36 OK** |
| `zig test src/next/test_root.zig -lc -lsqlite3` (Debug) | **13/13 OK** |
| `python3 tools/golden_v1_3.py` | 410 bytes, the root matches Zig |
| `./zig-out/bin/kern-attack` | both attacks closed |
