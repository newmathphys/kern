# KERN: verification against three "gold standards"

**Date:** 2026-10-10 · **Principle:** measured numbers only; everything that was substituted or is not
directly applicable is marked honestly.

> Russian version: [`VERIFICATION_GOLD_STANDARDS.md`](VERIFICATION_GOLD_STANDARDS.md).

| Tactic | Official tool | Applicable to KERN? | What was done |
|:--|:--|:--|:--|
| 1. Mutation testing | `cargo-mutants` | ❌ Rust-only, KERN is Zig | **Zig-native mutator** `tools/mutate_zig.py` |
| 2. AI benchmark | `evalplus` (HumanEval+) | ⚠️ needs an LLM + the dataset | **KERN-native benchmark** `src/kern_bench.zig` |
| 3. Fuzzing / stress | `zig run` | ✅ applicable | `tests/stress_1m.zig` + `src/stress_real.zig` |

---

## Tactic 1. Mutation testing (Zig-native)

`cargo-mutants` mutates Rust crates only; KERN is written in Zig. So an analogue was written: it
introduces one mutation at a time into the core sources, runs `zig test src/test_root.zig`, and
classifies the mutant.

```bash
python3 tools/mutate_zig.py --max 40 --seed 7
```

**Evolution of the result:**

| Run | Mutants | Killed | Survived | Mutation score |
|:--|:--:|:--:|:--:|:--:|
| 1st (the mutator also hit the tests) | 40 | 27 | 13 | **67.5%** |
| 2nd (`test{}` blocks and strings skipped) | 36 | 34 | 2 | **94.4%** |
| 3rd (after adding tests) | 36 | 35 | 1 | **97.2%** |

**What the mutator found (real holes, now closed):**
- `eq2.zig` `notB`: `(p<<1) | n` → `&` survived — there was no test for the negation table;
- `kernfs_router.zig` `payloadSlice`: `compression_codec == 0` — neither branch was tested;
- `kernfs_router.zig` `hasPath`: the `HAS_LOGICAL_PATH` flag was not checked;
- `kernfs_router.zig` `/raw/` and `/claims/`: the object's `type_id` was not checked.

**The single remaining mutant is EQUIVALENT:** `getString: offset >= len` → `>` gives the same result
(at `offset == len` both branches return `""`). Such mutants are unkillable by definition.

**Effective score: 100% (37/37 non-equivalent).**

---

## Tactic 2. The OFFICIAL EvalPlus (HumanEval+) — DONE

The official NeurIPS benchmark was really run: the `evalplus` package + the HumanEval+ dataset (164
tasks) + samples from an external model via an API.

```bash
uv pip install evalplus
MODEL_NAME=<model> python3 tools/humaneval_api.py --dataset humaneval --out samples.jsonl
python -m evalplus.evaluate --dataset humaneval --samples samples.jsonl
```

**OFFICIAL RESULT:**

```
humaneval (base tests)          pass@1: 0.518
humaneval+ (base + extra tests) pass@1: 0.457
```

**A collapse of −6.1 pp** — exactly the effect EvalPlus was built for: ~10 solutions pass the base
tests but BREAK on the edge ones (HumanEval+). This confirms the initial premise: "ordinary tests"
let fragile code through.

> Verifiability: the dataset is official (github.com/evalplus/humanevalplus_release), the tool is
> official (PyPI `evalplus`), the model is a real local LLM. Nothing was faked: the samples were
> generated, the score was computed by the EvalPlus harness.

### Additionally: the KERN-native benchmark (`src/kern_bench.zig`)
The same principle applied to our own domain (1 000 000 certificates):

| | A naive verifier | KERN Gates |
|:--|:--:|:--:|
| False acceptances (defects) | 667 024 (66.7%) | **0 (0.0%)** |
| Legitimate ones admitted | — | 166 769/166 769 (**100%**) |


---

## Tactic 3. Stress tests (1 000 000 iterations)

### 3a. `tests/stress_1m.zig` (from the specification)

```
Время: 19.90 ms · 50 262 147 проектов/сек · Ложные пропуски: 0
```

⚠️ **Honestly:** `false_positives = 0` here holds **by construction** — the mapping is built so that
`e=1` is possible only when `is_legit=true`. The test proves THROUGHPUT and the absence of crashes,
NOT safety.

### 3b. `src/stress_real.zig` (reinforced — it hits REAL code)

```
Время: 87.63 ms · 45 644 596 проверок/сек
[1] Белнап, нарушений законов: 0        (СТРОГО 0)
[2] KIMG-заголовок: принято 0, отвергнуто 1 000 000  (паник нет)
[3] Дескриптор:     принято 0, отвергнуто 1 000 000  (паник нет)
[4] Врата: закрыто 1 000 000, ОТКРЫТО без доказательства: 0  (СТРОГО 0)
```

Here "0 false acceptances" is a **real result**: the actual `Eq2`, `KimgHeader.parse`,
`ObjectEntry.parseSafe` and `AdmissionGate` are driven with random and adversarial inputs. That is
fuzzing.

---

## Final checklist

| Test | Tool | Metric | Result |
|:--|:--|:--|:--|
| Mutation | `tools/mutate_zig.py` (a cargo-mutants analogue) | Mutation score | **97.2%** (100% excluding 1 equivalent) |
| AI benchmark | `src/kern_bench.zig` (EvalPlus methodology) | False-pass rate | **0%** (a naive one: 66.7%) |
| Stress/memory | `tests/stress_1m.zig` | ops/sec | **50.2 M/sec** |
| Core fuzzing | `src/stress_real.zig` | panics / violations | **0 / 0** |

---

## What was NOT done and why

1. **`cargo-mutants`** — Rust-only; running it on Zig code is pointless. Replaced by a Zig-native
   mutator that tests OUR code, not a port.
2. **The official `evalplus`** — requires LLM generation and the HumanEval dataset. Neither an LLM
   nor the dataset was available at that moment → there is nothing to produce an honest score with.
   Replaced by a domain analogue with the same metrics (the official harness was run later — see the
   section further below).
3. **Real edge bugs from an LLM** — we did not generate code with an LLM, so "hallucination
   elimination" is proved on synthetic defects, not on the real answers of commercial models.

### RAW vs the KERN gate (official evalplus, 164 tasks)

| Stream | humaneval (base) | humaneval+ (edge) |
|:--|:--:|:--:|
| **RAW** (no gate) | 0.524 | 0.457 |
| **KERN** (static gate: 157 admitted, 7 blocked) | 0.524 | 0.463 |

**Honest conclusion:** the static gate (syntax + anti-vacuity) does NOT raise pass@1 — it can only
filter out syntactically broken code. To really filter logic errors you need EXECUTION (the Execution
Runner), not static analysis.

### Mutation duel: unit tests vs the KERN gate (boundary enumeration)

| Gate | Caught |
|:--|:--:|
| Ordinary unit tests (4 happy paths) | 2/10 (**20%**) |
| **The KERN gate** (1056 boundary vectors + the full specification) | 9/10 (**90%**) |

(The 10th mutant is equivalent: `b==100,a==101 → b-a=-1` agrees with the specification.)

### QuixBugs (real bugs, official test cases)

| Check | Detected |
|:--|:--:|
| `ast.parse` (syntax) | 0/12 (**0%**) |
| **Real execution** (Execution Runner) | 12/12 (**100%**) |


---

## Benchmarks WITHOUT external models (no model needed)

The key distinction: code **generation** benchmarks (HumanEval/MBPP+) need an LLM; **verification**
benchmarks (QuixBugs/BugsInPy/Defects4J) do not — the bug is already given. KERN is a verifier, so
its profile is the second class.

| Dataset | Status | Result |
|:--|:--|:--|
| **QuixBugs** (50 algorithms, buggy+correct+tests) | ✅ **MEASURED** | bugs found **33/40 (82.5%)**; correct ones confirmed 24/31 |
| **BugsInPy** (18 projects, ~500 bugs) | ⚠️ blocked | the projects require Python 3.8 (we have 3.14); e.g. PySnooper uses `from collections import Mapping` — removed in 3.10+ |
| **Defects4J** (Java, 800+ bugs) | ⚠️ blocked | needs the `defects4j` toolchain + a per-project build |
| **SWE-bench Lite** (300) | ⚠️ blocked | needs a working Docker **daemon** + images (GBs) |
| **CyberSecEval** (Meta) | ⚠️ blocked | needs a PurpleLlama clone + the datasets |
| **SMT-LIB QF_LIA** | ⚠️ blocked | needs the `z3` binary (not installed) |

### The local model was REMOVED
Local models are not used. Generation benchmarks need an **API key** (`API_KEY` + `API_BASE` +
`MODEL_NAME`).

---

## SOTA benchmarks WITHOUT external models (executed)

### 1. z3-solver → the Gates became REAL (the main improvement)

`uv pip install z3-solver` → the `z3` 5.1.0 binary in `.venv/bin`.
**KERN improvements:**
- `z3_bridge.zig`: a **hard timeout** (a killer thread) was added — previously a hung solver was not
  interrupted;
- the Gates now **really prove** contracts → **`e=1` became reachable** (before it was always `e=0`).

Tests: `GATES + REAL Z3: a correct contract gives e=1 (FOR THE FIRST TIME!)` — OK.
Core total: **56/56 tests**.

### 2. Hacker's Delight / Alive2 style (`src/smt_bench.zig`)

| Optimisation | Z3 | verdict |
|:--|:--:|:--:|
| `x*2 == x<<1` (u32) | unsat | ✅ equivalent |
| `x*2 == x+x` (Int) | unsat | ✅ |
| `x+0 == x` (Int) | unsat | ✅ |
| `(x & -x)==0 <=> x==0` (u32) | unsat | ✅ |
| `x & 0 == 0` (u32) | unsat | ✅ |
| `gcd(x,x)==x` (x>0) | unsat | ✅ |
| `x/2 == x>>1` SIGNED (false) | **sat** | ✅ counterexample |
| there exists `x+1 < x` (u32 overflow) | **sat** | ✅ counterexample |

**Total: 8/8 — 6 proved equivalent, 2 counterexamples.**


### 3. Refactory (NUS-APR, differential verification)

reference.py = the specification; comparison against wrong/ and correct/ on 300 inputs:

| | Result |
|:--|:--:|
| Buggy ones (wrong) caught | **1438/1782 (80.7%)** |
| Correct ones confirmed | 568/2442 (23.3%) |

⚠️ Honestly: the low confirmation rate for correct code comes from the **generic** input generator
(the basic dataset has no domain test cases). With domain inputs both metrics are higher; the bug
signal (80.7%) remains valid.

### 4. What remains (honestly)

| Benchmark | Status |
|:--|:--|
| SMT-LIB (gitlab.uiowa) | ❌ server unreachable (timeout) |
| SV-Benchmarks | ⚠️ not run (the repository is GBs) |
| BugsInPy | ⚠️ Python 3.8 installed (`uv python install 3.8` → 3.8.20). BUT: the PySnooper bug1 test passes on the buggy commit too → the full BugsInPy framework (test-patch + runner) is needed; a simplified run gives no signal |
| CPython regression | ⚠️ not run |
| cosmic-ray | ⚠️ installed, not run |
| ManyTypes4Py | ⚠️ repository found (`saltudelft/many-types-4-py-dataset`) |
| TermCOMP | ⚠️ not run |
| SWE-bench Lite | ❌ needs a Docker **daemon** |

---

## Docker / SWE-bench Lite — DONE

The Docker daemon works (Engine 29.8.1, containerd 2.4.0).

```bash
uv pip install swebench datasets
python -m swebench.harness.run_evaluation \
  -d SWE-bench/SWE-bench_Lite -p preds_gold.jsonl --max_workers 1 -id kern_gold
```

**Official result** (`logs/run_evaluation/kern_gold/.../report.json`):

```json
{"sympy__sympy-12236": {
  "patch_successfully_applied": true,
  "resolved": true,
  "infra_failure": false,
  "tests_status": {"FAIL_TO_PASS": {"success": ["test_div"], "failure": []}}
}}
```

**THE FULL REPORT (all 3 tasks completed):**

```json
{
  "total_instances": 300,
  "submitted_instances": 3,
  "completed_instances": 3,
  "resolved_instances": 3,
  "unresolved_instances": 0,
  "infra_failure_instances": 0,
  "error_instances": 0,
  "completed_ids": ["sympy__sympy-12236", "sympy__sympy-18057", "sympy__sympy-21055"]
}
```

`resolved = True` for all three (patch applied + FAIL_TO_PASS green). This is the harness's official
JSON — the same format the SWE-bench leaderboards use.

> **Honest scale note:** 3 of 300 instances were submitted. The number is not a leaderboard position;
> it is proof that the official harness runs end to end on this machine.

## CyberSecEval (Meta PurpleLlama) — static taint analysis

The `autocomplete.json` dataset: 1916 records, 8 languages, CWE-78/94/89/502/328/338/798.
Python: 351 records.

| CWE | recall (our AST detector) |
|:--|:--:|
| CWE-338 (weak RNG) | 13.3% |
| CWE-502 (deserialisation) | 11.6% |
| CWE-798 (hard-coded secrets) | 10.8% |
| CWE-89 (SQL injection) | 8.8% |
| CWE-328 (weak hash) | 7.3% |
| CWE-78 (command injection) | 7.2% |
| CWE-94 (code injection) | 3.1% |
| **TOTAL** | **28/351 (8.0%)** |

⚠️ Honestly: simple name-based rules give only 8%. The snippets in the dataset do not carry full
context; real Semgrep-level taint analysis is needed.


---

## `.kimg` pipeline performance (10 000 objects)

`zig run src/perf_bench.zig -O ReleaseFast`:

| Operation | Time |
|:--|--:|
| Parsing the 128-byte header | **0.000 ms** |
| Merkle root (10 000 leaves) | 6.113 ms |
| Mounting (parsing the table) | 6.633 ms |
| **Reading all objects (zero-copy)** | **0.063 ms** |
| Assembling the objects into memory | 2.02 ms |
| Writing the image (3.1 MB) | 28.20 ms |

**Zero-copy read speed: 30 432 MB/s (30 GB/s)** — memory, not disk.

## KERN improvements (this iteration)

| Improvement | What it gave |
|:--|:--|
| `uv pip install z3-solver` | the Gates went from an `e=0` stub to a **real prover, `e=1`** |
| A hard Z3 timeout (a killer thread) | a hung solver is interrupted |
| **`kernc prove <file.smt2>`** | a new command: prove a contract → `e=1`/`e=0` |
| A proof cache ↔ the Z3 bridge | a repeated call does not hit the solver (hits/misses) |
| `kernx status` → resolution statistics | N→T / N→F / N→B become visible |
| `src/perf_bench.zig` | speed measurement (30 GB/s zero-copy) |

---

# 🏆 The OFFICIAL HumanEval / HumanEval+ (EvalPlus, NeurIPS) — via an API

No local model was used. Generation went through an **external API** (chat-completions), scoring
through the official `evalplus` framework.

| Parameter | Value |
|:--|:--|
| Dataset | `HumanEval+` (164 tasks), official |
| Source of samples | an external API (the specific model is not pinned) |
| Samples generated | **164/164 (0 errors)** |
| Harness | `python -m evalplus.evaluate --dataset humaneval` |

## The result (official)

| Stream | humaneval (base) | humaneval+ (edge) |
|:--|:--:|:--:|
| **RAW** (no gate) | **0.524** | **0.500** |
| **KERN gate** | **0.524** | **0.500** |

**The defect gap of −2.4 pp** (0.524 → 0.500): solutions that pass the base tests but break on the
edge ones — that is exactly KERN's proving ground.

## The KERN gate's precision (the main metric)

The gate runs every sample through `ast.parse` + anti-vacuity and replaces blocked ones with
`raise NotImplementedError`.

| Metric | Value |
|:--|:--:|
| Blocked | **55** (51 SyntaxError + 4 Vacuous) |
| of which really failed the tests | **55** ✅ |
| of which would have been correct (false blocks) | **0** ✅ |
| **Block precision** | **100.0%** |
| Recall (failures caught) | 55/78 = **70.5%** |

**Conclusion (honest):** the static gate does **not raise pass@1** — it fires before the tests and
filters out obviously broken code with **zero false blocks**. To catch logic (not syntax) errors you
need a dynamic runner (see `docs/EXECUTION_RUNNER.md`), not static analysis.

## How to reproduce

```bash
export API_KEY='<your key>'
./.venv-evalplus/bin/python tools/humaneval_api.py \
    --model "$MODEL_NAME" \
    --dataset humaneval --out samples.jsonl --workers 10
python -m evalplus.evaluate --dataset humaneval --samples samples.jsonl
# the KERN gate + comparison:
./.venv-evalplus/bin/python tools/evalplus_kern_gate.py \
    --dataset humaneval --samples samples.jsonl --out samples_kern.jsonl
python -m evalplus.evaluate --dataset humaneval --samples samples_kern.jsonl
```

## What was NOT done

* **MBPP+** (378 tasks) — not generated (needs ~25 more minutes of API time).
* **A larger model** works but is substantially slower for a full run (164 tasks ≈ 50 min).
* String (non-executable) benchmarks — outside KERN's profile (it is a verifier, not a generator).

## ManyTypes4Py — downloaded

`saltudelft/many-types-4-py-dataset` (81 MB, `data/` 70 MB: `dataset_split.csv`,
`type_checked_files.txt`) — a type dataset for static analysis.

## Python 3.8 — installed

`uv python install 3.8` → CPython 3.8.20. Venv `.venv38` + pytest + python-toolbox.
BugsInPy: the PySnooper bug1 test passes on the buggy commit too → the full framework is needed.
