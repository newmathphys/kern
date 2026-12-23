# KERN v2.11.0

> Russian version: [`RELEASE_NOTES_v2.11.0.ru.md`](RELEASE_NOTES_v2.11.0.ru.md).

The release where the **solver moves to `z3-solver` 5.4.1.0** (after the real root cause
was fixed in our own code), `--lang en` finally means English **on the kernel's own
output**, and the trophy hunter stops lying: it now sees Rust and Zig findings instead
of silently dropping them.

## 1. `z3-solver` 5.4.1.0 — accepted, but only after the root cause was found

v2.10.0 rejected `5.3.1.0 → 5.4.1.0` on two symptoms: `--diff-equiv` lost
`[EQUIVALENT]`, and `verifyWithDag` panicked with `index 2863311530` (`0xAAAAAAAA`,
i.e. `undefined`). The cause was **ours**, not the solver's: `dag_check.zig` held
`const ar = pool.argSlice(node)` across a **recursive** call, and that recursion
interns new nodes, reallocating `pool.args` — the slice became dangling and the next
read returned `undefined`. On 5.3.1 the proof was shorter and no reallocation happened.

Fixed by construction: `argAt`/`argLen` carry only an **index** across calls and
re-read `.items` at the moment of access; five more sites of the same class were
converted (`foldBool .eq`, `foldBool .and_/.or_`, `dagStat`, `opCensus`, `dumpNode`).

Re-validated under 5.4.1: `proof-tamper` 40 forgeries / 0 accepted,
`proven-regressions` 41 checks / 0 unknown, `translator-diff-check` OK,
`cwe-twins` TP 12/12 · TN 12/12 (36/36), `evm-proof-check` 3/3 (`trusted: 0`),
`proof_parity.py --strict` 0 blockers, `zig build test` 645.

Honest boundary: there is **no deterministic unit test** for the dangling slice.
Two measured attempts turned out vacuous (`testing.allocator` reuses the block;
`page_allocator` grows by in-place remap), so the class is guarded by the gates on
real proofs, and the unit test only pins `argAt/argLen == argSlice` equivalence.

## 2. `--lang en` now means English on the kernel output

`--lang en` used to be decorative: `--xray --lang en` printed **114** Cyrillic
characters on the control fixtures. Now 13 real print sites are translated through
`kern_lang.t(ru, en)` — **0** Cyrillic on 5 fixtures plus `--xray-none` (26 → 0).

The Russian default is byte-identical (verified by diffing the output before/after on
5 fixtures, 5/5), because can-fail anchors point at it. The counterexample marker goes
through `_ce_tag()`: `[КОНТРПРИМЕР]` ↔ `[COUNTEREXAMPLE]`.

A real regression was caught by `mcp_selftest`, not by the output gate: `kern_guard`
(MCP speaks English by default) **parses the kernel's output** with Russian regexes,
so after the translation it answered `[CLEAN]` to a division by zero. The output was
clean — its **consumer** broke. `live_replay` is bilingual now, with a two-sided
selftest; `en-surface-check` runs the fixtures live in both languages and requires
0 Cyrillic **and** marker parity.

## 3. The hunter stops lying (`#770`–`#774`)

Five defects, each measured before the fix:

- **False `[BOUNDS PATH]` on an allocator.** `mimalloc` gave 3 of 3 findings of the form
  "`count <= max_count` allows `count == max_count`" — all false: that is a **cycle
  guard** while walking a linked list, nothing is indexed by `count`. The rule now
  requires real indexing `arr[var]`; `page.c` 2 → 0, `free.c` 1 → 0, with two-sided twins.
- **Empty `NOT_REPLAYABLE` reason.** On `furl` 3 of 3 findings were reported as
  `NOT_REPLAYABLE :: ` — `resolve` ran a property via `getattr`, got `None`, and returned
  `(None, "")`. Now `resolved_none:<qualname>` plus guards in `replay_one`.
- **Monorepos were dropped whole.** `markitdown` was rejected as `not_a_library` because
  the manifest was searched only at the root while `pyproject.toml` lives in
  `packages/markitdown/`. Now `_manifest_below` (depth ≤ 3) — and header-only libraries
  such as `nothings/stb` (19 headers with bodies) are accepted too.
- **The hunter scanned `benches/` instead of `src/`.** `files.sort(key=size)` picked the
  smallest files: on `kurbo` the first 12 of 51 were benchmarks, `bezpath.rs` (84 KB) was
  never reached; on `mimalloc` it was the `static.c` amalgamation (`checked 0/0`).
  Selection is now by **function density**, skipping `benches/`, `fuzz/`, `research/`,

## 4. Honest zeros on the trophy hunt (24 → 24)

18 repositories hunted read-only: `mimalloc`, `brotli`, `BitNet`, `markitdown`,
`humanize`, `furl`, `yarl`, `pendulum`; then `stb`, `cJSON`, `miniz`, the Ziggit five
(`http.zig`, `libvaxis`, `libxev`, `zls`, `arocc`), `wezterm`, `uv`, `alacritty`,
`ziglang/zig` (`std/compress`, `std/fmt`) and `libsoundio`. **No new trophies** — and the
reason is now measured rather than guessed: mature C libraries are OSS-Fuzz-saturated,
the Rust candidates were `impl Div<u8> for Pixel` with no caller dividing by zero, and
Zig coverage is still ~18 % (`libsoundio` 70/378, `std/compress` 18/99).

## 5. Numbers in this release

- core tests **645**, can-fail harness **279/279 non-vacuous** (0 vacuous, 0 dirty,
  0 errors, 0 skipped), **232** CHECK targets;
- full contour **118/118 stages green**;
- `--xray` precision: **40/40** buggy findings caught, **0** false accusations on the
  protected corpus.

One operational note: `canfail` clones a worktree per shard into `TMPDIR`. On a machine
where `/tmp` is tmpfs (RAM) with no swap, four shards can exhaust memory — set `TMPDIR`
to a disk path. This release also makes `hero_path.log` independent of `TMPDIR`
(paths are normalised **before** truncation), so that workaround no longer breaks the
evidence gate.

  `misctools/`, `deps/` (wezterm vendors cairo), `build.rs`.
- **Rust and Zig were half-blind.** The `.rs` branch judged only three `law_hunter` laws
  and dropped every `--xray` finding; the root cause was a **missing line number** in the
  C-like division message (the parser requires `строка N`) plus `_ln` being overwritten
  inside the loop. Now `.rs` goes through `confirm_rust` (`rustc -C overflow-checks=on`),
  and Zig models **slice length**: `s.len` becomes `kern_len_s ∈ [0, 2³¹-1]`, so
  `s[s.len - 1]` without a guard is caught while the guarded form stays silent
  (`httpz.zig` coverage 1/37 → 2/37, no new false positives).
