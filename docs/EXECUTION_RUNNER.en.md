# Execution Runner: from `empirical → N` to `tested → T (e=1)`

It closes the epistemic gap: the system does not only READ code, it physically records the fact of
execution.

> Russian version: [`EXECUTION_RUNNER.md`](EXECUTION_RUNNER.md).

## The chain

```
README "✅ verified" → Scanner → Claim(empirical, N)
                                     │  Execution Runner (runs the test)
                                     ▼  exit_code + sha256 of logs
                       Claim(execution) + evidence + link(supported_by)
                                     │  Belnap accumulator joinK
                                     ▼
              Gates: e=1 ONLY under strict T (p=1,n=0)
```

## Files

| File | Role |
|:--|:--|
| `tools/kern_exec_runner.py` | isolated run, timeout, hashes, secret scrubbing, anti-vacuity |
| `tools/run_project_verification.py` | test AUTO-discovery (no manual list) |
| `src/next/truth.zig` | the Belnap accumulator `joinK` (status resolution) |

## Four reinforcements from the audit — implemented

### 1. Belnap accumulator (not overwrite!) — `src/next/truth.zig`

```zig
pub fn join(a: Bit, b: Bit) Bit { return .{ .p = a.p or b.p, .n = a.n or b.n }; }
```

If one test is green (p=1) and another is red (n=1) → `joinK(T,F) = B` (CONFLICT), `e=0`.
"Overwrite by the last test" is a vulnerability, and it is closed.
Test: `TRUTH KEY: green + red = CONFLICT B (not overwrite!)`.

### 2. Anti-vacuity (Zero-Assertion Pass)

`test_is_non_vacuous()` parses the test AST and requires `assert`s/checks. A stub with
`exit_code=0` does NOT yield `T` — it is marked `vacuous`.

### 3. Test auto-discovery

`discover()` finds `test_*.py` and the `test:` target in the Makefile itself — the manual `targets`
list is no longer needed.

### 4. Secret scrubbing

`scrub_secrets()` removes API keys, tokens, JWTs, `Bearer`, `sk-` **BEFORE** the log is written and
the sha256 is computed — a secret reaches neither the log nor the `.kimg`.

## A demonstration on "LIBRARY-CONVEYOR"

```
test_kern_demo.py        exit=0, non_vacuous=True   → T  (proved)
test_async_search.py     exit=124 (timeout), vacuous → F  (refuted)
test_repair.py           exit=124 (timeout), vacuous → F  (refuted)
```

**A real finding:** the project's "tests" turned out to be network benchmarks without a single
`assert` — KERN exposed it (anti-vacuity + timeout).

## Self-analysis: KERN on itself

```
kernx build /tmp/kern_self.kern   → 16 claims
status tested: 6   (5 machine runs exit=0 + 1 test file)
status verified: 9 (documentation)
status blocked: 1  (TODO)
errors: 0
```

Five machine witnesses: `zig build test`, `zig build test-next`, `./formal/check.sh`,
`src/stress_real.zig`, `src/kern_bench.zig` — all `exit=0`.
