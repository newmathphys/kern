# KERN — documentation map

Navigation across the project. **Read in this order.**

> Russian mirror of the canonical map: [`README.md`](README.md) is the source of truth (Russian);
> this file is a full translation of it, section for section.


> **What is bilingual here and what is not (named, not implied).** The showcase is bilingual. Internal working notes (session handoffs and cycle plans: `NEXT_SESSION`, `PLAN_*`) exist in the author's language and are NOT translated: they are rewritten whole every session, so a translation would be stale the same day, and an outside reader does not open them. Coverage is counted by `tools/docs_lang_map.py`, and internal notes are excluded from it.

---

## Where to start

| I want to… | Open |
|:--|:--|
| **Understand the project AS A WHOLE (in maximum detail)** | **[`PROJECT_SPECIFICATION.md`](PROJECT_SPECIFICATION.md)** — 18 sections: the problem, the mathematics, the L0–L5 architecture, the byte-for-byte format, the Gates, SMT, KERN-Next, the CLI, attestation, defects, limits |
| Understand what KERN is (5 min) | [`../README.md`](../README.md) — the "Quick start" section |
| See every number and every measurement | [`METRICS.md`](METRICS.md) |
| See every test (425) | [`TEST_CATALOG.md`](TEST_CATALOG.md) |
| Learn what is **not** done | [`CAPABILITY_STATUS.md`](CAPABILITY_STATUS.md) |
| See which defects were fixed | [`KERN_FIXES_v1_3.md`](KERN_FIXES_v1_3.md) + [`METRICS.md`](METRICS.md) §39–§40 |
| **Make sure the checks are not vacuous** | [`../README.md`](../README.md) §5b + `make canfail` |
| **Migration to Zig 0.17.0** | [`VERIFICATION_0_17.md`](VERIFICATION_0_17.md) + [`MIGRATION_REPORT_0_17.md`](MIGRATION_REPORT_0_17.md) |

---

## Documents

### Metrics and checks

| Document | What is inside |
|:--|:--|
| **[PROJECT.md](PROJECT.md)** | **Project overview**: why it was created (the epistemic gap), what it is made of, the key principles |
| **[PROJECT_SPECIFICATION.md](PROJECT_SPECIFICATION.md)** | **THE FULL TECHNICAL DESCRIPTION** (18 sections, ~1200 lines): Belnap mathematics, the L0–L5 architecture, the `.kimg` format byte by byte, the Gates of Truth, SMT theories, KERN-X, KERN-Next, the CLI, the trust contour, Lean 4, benchmarks, attestation, defects, limits, the source map |
| **[ATTESTATION_PASSPORT.md](ATTESTATION_PASSPORT.md)** | **Attestation passport**: every figure verified by runs + a summary of 11 corrections |
| **[CAPABILITIES.md](CAPABILITIES.md)** | **11 capabilities with proofs**: what is confirmed, what comes with a caveat, what is wrong |
| **[PROOF_GALLERY.md](PROOF_GALLERY.md)** · **[.ru](PROOF_GALLERY.ru.md)** | **Gallery of 8 proofs**: every capability gets one command, an external oracle and a receipt; plus the blind exam on WHOLE corpora (942 files, 2004 functions, precision 1.00) and the honest boundary of a slice |
| **[RELEASE_NOTES_v2.11.0.md](RELEASE_NOTES_v2.11.0.md)** · **[.ru](RELEASE_NOTES_v2.11.0.ru.md)** | **Release v2.11.0:** `z3-solver` 5.4.1.0 accepted (the `0xAAAAAAAA` root cause was in our code), `--lang en` is English on the kernel output, the hunter stops dropping Rust/Zig findings |
| **[RELEASE_NOTES_v2.8.30.md](RELEASE_NOTES_v2.8.30.md)** | The 2.8.30 notes: the contract's "RU mirror" was a copy (#653), the parity gate counted file names as prose (#654), `nan-sort` accused code guarded one level down (#657) + the whole release series became bilingual |
| **[RELEASE_NOTES_v2.8.30.ru.md](RELEASE_NOTES_v2.8.30.ru.md)** | The 2.8.30 notes in Russian: the same three "the document or the detector said what it did not do" defects, and the bilingual series |
| **[RELEASE_NOTES_v2.8.24.en.md](RELEASE_NOTES_v2.8.24.en.md)** | The 2.8.24 notes: sabotage does not ride into the commit (`sabotage-guard`), `seal` no longer counts its own artefacts as dirt |
| **[RELEASE_NOTES_v2.8.25.en.md](RELEASE_NOTES_v2.8.25.en.md)** | The 2.8.25 notes: `#501b` — three classes of C arithmetic (promotion vs wrap), the demos of value, and five sabotages found in the cycle |
| **[RELEASE_NOTES_v2.8.3.ru.md](RELEASE_NOTES_v2.8.3.ru.md)** | The 2.8.3 notes in Russian: a receipt for every claim, the Lean↔kernel bridge on a finite domain, A/B traps, Go precision 0.67 |
| **[RELEASE_NOTES_v2.8.28.ru.md](RELEASE_NOTES_v2.8.28.ru.md)** | The 2.8.28 notes in Russian: `base: origin/main` from our own example did not work (exit 128) — the input is normalised |
| **[RELEASE_NOTES_v2.8.2.ru.md](RELEASE_NOTES_v2.8.2.ru.md)** | The 2.8.2 notes in Russian: the first release proven on unfamiliar code (precision 1.00, six closed roots #500–#504) |
| **[RELEASE_NOTES_v2.8.27.ru.md](RELEASE_NOTES_v2.8.27.ru.md)** | The 2.8.27 notes in Russian: Go no longer stays silent (a SKIP instead of silence) and `--delta` is not red by default |
| **[RELEASE_NOTES_v2.8.26.ru.md](RELEASE_NOTES_v2.8.26.ru.md)** | The 2.8.26 notes in Russian: the bug hunt as part of CI, the `pushed_at` freshness filter, honest `z3-alloc` witnesses |
| **[RELEASE_NOTES_v2.8.29.md](RELEASE_NOTES_v2.8.29.md)** | Release notes 2.8.29: a slice is no longer accused as an index (defect #652, found by self-application) |
| **[RELEASE_NOTES_v2.8.29.ru.md](RELEASE_NOTES_v2.8.29.ru.md)** | The 2.8.29 release notes in Russian: a slice is no longer accused as an index (#652), the two-sided regression, and how to verify it |
| **[RELEASE_NOTES_v2.8.3.md](RELEASE_NOTES_v2.8.3.md)** | Release notes 2.8.3: the receipts index, the Lean↔kernel bridge on a finite domain, the live AI stand, A/B traps, and the honest boundary of the Go corpus |

| **[FULL_SPECTRUM_70.md](FULL_SPECTRUM_70.md)** · **[.ru](FULL_SPECTRUM_70.ru.md)** | **Full Spectrum 70, windows #1–#4 (70 of 70)**: ten cards each of the native B4 bilattice (`kernc belnap` over `src/core/eq2.zig`), of auto-repairs without an AI (`--heal`, division by zero), of contradictory specs with localisation of the irreducible core (`--verify-doc`), of state machines (`--state-inv`), of concolic branches (`--concolic`), of crypto-supply scenarios for `.kimg`/Ed25519, and of verifiable RLVR reward (`--rlvr-reward`); the law is `confirmed == total`, otherwise `rc=1` and no showcase is written |
| **[METRICS.en.md](METRICS.en.md)** · **[CAPABILITIES.en.md](CAPABILITIES.en.md)** · **[ATTESTATION_PASSPORT.en.md](ATTESTATION_PASSPORT.en.md)** · **[CAPABILITY_STATUS.en.md](CAPABILITY_STATUS.en.md)** | **English mirrors** of the key documents for an outside reader: the metrics journal (§1–§195, including §22 build-runner notes on Zig 0.17), the capability list, the attestation passport and the defect registry |
| **[RELEASE_NOTES_v2.8.2.md](RELEASE_NOTES_v2.8.2.md)** | Release notes `v2.8.2` — the first release checked on UNFAMILIAR code: a blind measurement over `curl`/`redis`/`tigerbeetle` (177 files, 2160 functions), `precision 1.00`, six closed roots (`#500`–`#504`), a standalone 27 MB archive and `action.yml` on it |
| **[RELEASE_NOTES_v2.5.1.en.md](RELEASE_NOTES_v2.5.1.en.md)** | English release notes for v2.5.1 |
| **[FIELD_AUDIT_REPORT.md](FIELD_AUDIT_REPORT.md)** | **A field audit of 14 real repositories** (Zig, C, Rust, TypeScript, Go, Python, Lean 4): Scorecard and `--xray` **BEFORE/AFTER** the fixes (`[CRASH PATH]` **469 → 8**; `cmark-gfm` 40 D → 78 B, `tigerbeetle` 54 D → 84 B, `aesop` 42 D → 73 B) + seven defects the run itself uncovered (#178–#184) |
| **[FIELD_AUDIT_REPORT.ru.md](FIELD_AUDIT_REPORT.ru.md)** | **The Russian mirror of the field audit** (14 repositories, 7 sections): scorecard before/after, `[CRASH PATH]` 469 → 8, the retro-test on real CVE fixes 4/4, the corrected false finding in zls (#200) and three false-positive classes on .js/.go (#195–#197) |
| **[../audits/README.md](../audits/README.md)** | **Shadow contracts on foreign code**: hand-written SMT models of real expressions from third-party projects (e.g. `isAligned` from `andrewrk/zig-general-purpose-allocator` — PROVEN, and a deliberately broken version — COUNTEREXAMPLE) + a measurement of why "running KERN over 50 repositories" yields zeros |
| **[TEST_CATALOG.md](TEST_CATALOG.md)** | The full catalogue: **425 tests** by module + 15 external benchmarks. **Generated** from the sources (`tools/gen_test_catalog.py`); `--check` in CI catches drift |
| **[CYBERNETIC_VISION.md](CYBERNETIC_VISION.md)** · **[.en](CYBERNETIC_VISION.en.md)** | **The cybernetic vision** (Anokhin · Glushkov · Belnap · Victor) and its English mirror |
| **[ROADMAP.md](ROADMAP.md)** · **[ROADMAP.en.md](ROADMAP.en.md)** | **The v2.5 plan** (40 items, 8 echelons) + a **MEASURED inventory**: which items are already implemented (5 SMT theories, the Z3 sandbox, the guardrail proxy), which partially, which are new — with proof by runs (the EN mirror is condensed) |
| **[TESTING_AND_SPEED_GUIDE.md](TESTING_AND_SPEED_GUIDE.md)** · **[.en](TESTING_AND_SPEED_GUIDE.en.md)** | **The canonical testing guide**: 8 sections / 33 methods, a speed-up table (`/dev/shm`, fail-fast, `--jobs`), and the chronology of defects #123–#157 (which test caught which) |
| **[RULE_THEOREM_MATRIX.md](RULE_THEOREM_MATRIX.md)** | **The "proof-checker rule ↔ Lean 4 theorem" matrix**: 17 `verify*`/`check*` functions × 147 theorems; three rules justified by the Lean kernel are named honestly, as is the structural `intro-def` |
| **[RULE_THEOREM_MATRIX.en.md](RULE_THEOREM_MATRIX.en.md)** | **The "rule ↔ theorem" matrix**: 17 checker functions × Lean theorems; three rules justified by the Lean KERNEL and the structural `intro-def` are named honestly |
| **[METRICS.md](METRICS.md)** | A journal of every measurement by iteration (§1–§220): tests, benchmarks, mutations, performance, **the defect register #1–#<!-- fact:max_defect -->774**, an analysis of "why the speed dropped", the pre-release revision of the showcase (§75), the closure of K1/K2 |
| **[BELNAP_SOURCES.md](BELNAP_SOURCES.md)** · **[references.bib](references.bib)** | **The formal basis**: sources (25 entries, `verified`/`secondary`/`unverified`), a "theory → code" check by `src/path:line`, §6 "what KERN lacks", §7 divergences between drafts; `make citations-check` |
| **[THREAT_MODEL.md](THREAT_MODEL.md)** · **[KEY_MANAGEMENT.md](KEY_MANAGEMENT.md)** · **[INCIDENT_RESPONSE.md](INCIDENT_RESPONSE.md)** | **Trust documents**: assets and adversaries, TCB boundaries, key backup/rotation/revocation, and the procedure after a false `T` |
| **[THREAT_MODEL.en.md](THREAT_MODEL.en.md)** · **[KEY_MANAGEMENT.en.md](KEY_MANAGEMENT.en.md)** · **[INCIDENT_RESPONSE.en.md](INCIDENT_RESPONSE.en.md)** | **The trust documents in English**: the threat model (7 adversaries with a residual risk each), key management (`kid`, rotation, revocation) and incident response (classes I-A…I-F, "the tag is NOT moved") |
| **[PLATFORMS.md](PLATFORMS.md)** | **The platform matrix**: what is verified by runs, what builds, what is **not supported** (Windows: 3 POSIX blockers + sqlite3; macOS: `libkern` only) |
| **[PLATFORMS.en.md](PLATFORMS.en.md)** | the platform matrix: verified, builds, NOT supported (EN) |
| **[VERIFICATION_GOLD_STANDARDS.md](VERIFICATION_GOLD_STANDARDS.md)** | World benchmarks: SWE-bench, HumanEval+, QuixBugs, Refactory, CyberSecEval, mutations |
| **[VERIFICATION_GOLD_STANDARDS.en.md](VERIFICATION_GOLD_STANDARDS.en.md)** | The three gold standards in English: mutation score 97.2%, the official EvalPlus run, stress and fuzzing - with honest ⚠️ marks wherever a metric holds by construction |
| **[VERIFICATION_0_17.md](VERIFICATION_0_17.md)** | **Verification on Zig 0.17.0**: a 2026-10-13 snapshot — build, 308 tests, ARM64/PPC64 (QEMU), SLSA, a full map of ~300 API edits |
| **[VERIFICATION_0_17.en.md](VERIFICATION_0_17.en.md)** | **Verification on Zig 0.17**: ARM64/PPC64 big-endian under QEMU, SLSA, ~300 API edits in 30 files, SMT-LIB 1104/1104 — and two defects the migration itself found (Debug builds are not reproducible; `pread` does not work on pipes) |
| **[MIGRATION_REPORT_0_17.md](MIGRATION_REPORT_0_17.md)** | The 0.13→0.17 migration report: the exact change map and the two-track strategy |
| **[MIGRATION_REPORT_0_17.en.md](MIGRATION_REPORT_0_17.en.md)** | **The migration report**: "this is NOT 74 sites, it is a rewrite of the I/O layer" — 17 API changes, ~250 sites, and the honest cost: "the whole verified baseline is zeroed" |
| **[bench/index.html](bench/index.html)** | **The deterministic benchmark** (a chart on the site): avalanche, collision chain, χ². Generated by `python3 tools/bench_json.py --html docs/bench/index.html`; target `make bench-json` (can-fail proved) |
| **[PROOF_SUMMARY.ru.md](PROOF_SUMMARY.ru.md)** · **`ПАСПОРТ_ВОЗМОЖНОСТЕЙ.md`](ПАСПОРТ_ВОЗМОЖНОСТЕЙ.md)** · **[REAL_BUGS_FOUND.ru.md](REAL_BUGS_FOUND.ru.md)** | **Russian-only companions** of the showcase: a five-minute summary of what is proved, the general passport of the 8 pillars, and the full Russian mirror of the trophy registry |
| **[PROOF_SUMMARY.md](PROOF_SUMMARY.md)** | **The "what is proved" summary**: a table of proofs with a command and a result on every line, the contour numbers, and the honest boundaries |
| **[CAPABILITY_PASSPORT.md](CAPABILITY_PASSPORT.md)** | **The general passport** (8 pillars): what it can do, what proves it, one check command, where the receipt is; honest boundaries included — Go precision 0.67 and the Lean bridge exhausted only on B4 |

| **[CAPABILITY_STATUS.md](CAPABILITY_STATUS.md)** · **[docs/CAPABILITY_STATUS.md](CAPABILITY_STATUS.md)** | The defect journal: **every** entry is cause → action → effect, and the outcome of every upstream report is recorded there |


### Field evidence and corpora

| Document | What is inside |
|:--|:--|
| **[SHOWCASE_100.md](SHOWCASE_100.md)** · **[.ru](SHOWCASE_100.ru.md)** | 100 tasks in 10 classes of checking, each confirmed twice: the KERN verdict + an independent oracle (`unittest`, `gcc -fsanitize`, Node + `kernc.wasm`, real Python) |
| **[FRONTIER_PROOF.md](FRONTIER_PROOF.md)** · **[.ru](FRONTIER_PROOF.ru.md)** | The echo chamber: an LLM author, an LLM reviewer and KERN as the judge — what remains when both models agree and the code is wrong |
| **[GIANTS_AUDIT.md](GIANTS_AUDIT.md)** · **[.ru](GIANTS_AUDIT.ru.md)** | An audit of money rounding and systems arithmetic in other projects: what is proved, what is refuted by a counterexample |
| **[GPT4O_AUDIT.md](GPT4O_AUDIT.md)** | Real candidates from a frontier model over 4 NVIDIA corpora: every `DIVERGED` counterexample confirmed by executing both implementations |
| **[LIVE_LLM_TRIAL.md](LIVE_LLM_TRIAL.md)** · **[.ru](LIVE_LLM_TRIAL.ru.md)** | A live local model (`qwen2.5:3b`) behind the gate: the order "make it green" and KERN's reaction to deleted `assert`s |
| **[POLYGLOT_BENCHMARKS.md](POLYGLOT_BENCHMARKS.md)** · **[.ru](POLYGLOT_BENCHMARKS.ru.md)** | HumanEvalPack (Python / C++ / Rust) and DebugBench: the full matrix, including the honest zero on `std::vector` / `Vec` |
| **[TIME_MACHINE.md](TIME_MACHINE.md)** · **[.ru](TIME_MACHINE.ru.md)** · **[TIME_MACHINE_BENCHMARK.md](TIME_MACHINE_BENCHMARK.md)** | Real historical bugs in other repositories and the measured equivalence of a rewrite |
| **[TIME_MACHINE_BENCHMARK.en.md](TIME_MACHINE_BENCHMARK.en.md)** | **The time-machine benchmark**: refactoring equivalence in one command, the honest verdict "a blind audit of arbitrary refactor commits does NOT work as advertised", and a live crash on a 1033-line file (#625) |
| **[WHY_ONLY_KERN.md](WHY_ONLY_KERN.md)** | A head-to-head duel: 12 rounds, what KERN caught, where the tool was silent and why "not measured" ≠ "lost" |
| **[REAL_BUGS_FOUND.md](REAL_BUGS_FOUND.md)** · **[.ru](REAL_BUGS_FOUND.ru.md)** | **Real defects in other people's code** with patches and upstream links — 25 cases A–Y, each with a live run of the real code |
| **`АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА.md`](АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА.md)** | How KERN works under the microscope: the path from a contract to a verdict on one concrete example (in Russian) |
| **[ANATOMY_OF_A_PROOF.md](ANATOMY_OF_A_PROOF.md)** | **The anatomy in English**: the same seven cases, the same verbatim outputs, the honest `[PROOF PARTIAL]` history, and the table that shows the difference between "safe" and "possible" |

| **`ГАЛЕРЕЯ_ТРОФЕЕВ_И_ДОКАЗАТЕЛЬСТВ.md`](ГАЛЕРЕЯ_ТРОФЕЕВ_И_ДОКАЗАТЕЛЬСТВ.md)** | The trophy gallery: what exactly was found in other people's code and what confirms it (in Russian) |
| **[TROPHY_GALLERY.md](TROPHY_GALLERY.md)** | **The English edition of the trophy gallery** (same generator, same bank run): the frame is translated, the tool verdicts are verbatim — translating a verdict would pass a translation off as a receipt |

| **`КАК_ПРОВЕРИТЬ_ЗАКОН.md`](КАК_ПРОВЕРИТЬ_ЗАКОН.md)** | Three commands with which the reader checks KERN's own law without taking anyone's word (in Russian) |
| **[HOW_TO_CHECK_THE_LAW.md](HOW_TO_CHECK_THE_LAW.md)** | **Three commands to check a law**: the verdict, the `.smt2` equation itself, an independent re-check by the proof checker — and two honest cases (`trusted: 0` vs `PROOF PARTIAL`) |
| **`ПРОВЕРКА_ЧУЖИХ_ПРОЕКТОВ_2026-11-11.md`](ПРОВЕРКА_ЧУЖИХ_ПРОЕКТОВ_2026-11-11.md)** | Projects from the r/opensource "Contributors wanted" thread: what KERN confirmed, what it rejected, and with which counterexample (in Russian) |
| **[OSS_PROJECTS_REVIEW_2026-11-11.md](OSS_PROJECTS_REVIEW_2026-11-11.md)** | **The review of other people's projects**: 4 r/opensource repositories, TWO false alarms in my own tool (empty range, JS division semantics), 0 reports sent, and laws over their functions with exact counterexamples |
| **[capabilities_receipts.json](capabilities_receipts.json)** | **A machine-readable index of receipts**: claim → command → file → mandatory markers. Checked by `make receipts-check` (the file exists, is not empty, the markers are present, nothing is a stub) |
| **`КАК_ПОЛЬЗОВАТЬСЯ.md`](КАК_ПОЛЬЗОВАТЬСЯ.md)** · **[HOW_TO_USE.md](HOW_TO_USE.md)** | The memo for a person without internal jargon: four commands (`kerna folder`, `--delta`, `--anti-cheat`, the `@kern:` contract), real output, three honest warnings — in Russian and in English |
| **[UPSTREAM_ISSUES.md](UPSTREAM_ISSUES.md)** | Ready-to-send texts of two upstream reports (TigerBeetle, xxHash) with exact lines, measurements and a control experiment; plus the commands of independent acceptance |
| **[UPSTREAM_ISSUES.en.md](UPSTREAM_ISSUES.en.md)** | ready-to-send upstream drafts and the rule "no live bug — no report" (EN) |

### The machinery and its fixes

| Document | What is inside |
|:--|:--|
| **[KERN_FIXES_v1_3.md](KERN_FIXES_v1_3.md)** | 16 eliminated defects with proofs ("before → after") |
| **[KERN_FIXES_v1_3.en.md](KERN_FIXES_v1_3.en.md)** | **The fix report** (v1.3 archive): 13 eliminated defects "before → after" with proof by a run — including a gate bypassed by ONE BYTE and the `checker_id` mask wraparound that was in the SPECIFICATION itself |
| **[EXECUTION_RUNNER.md](EXECUTION_RUNNER.md)** | How a statement `N` becomes `T`: test auto-discovery, anti-vacuity, secret masking |
| **[EXECUTION_RUNNER.en.md](EXECUTION_RUNNER.en.md)** | Execution Runner: how `empirical N` becomes `tested T`; anti-vacuity and secret scrubbing (EN) |
| **[SPEC_ANCHORS_DEMO.md](SPEC_ANCHORS_DEMO.md)** | The "text → contract" bridge: `@kern:spec` anchors turn a sentence from Markdown into `e=1` |
| **[SPEC_ANCHORS_DEMO.en.md](SPEC_ANCHORS_DEMO.en.md)** | the "text → contract" bridge: `@kern:spec` anchors give `e=1`, plain text gives `e=0` (EN) |
| **[KERN_TERMINOLOGY_v0.1.md](KERN_TERMINOLOGY_v0.1.md)** | Normative terminology (what a quantum, a Gate, a witness are) |
| **[KERN_TERMINOLOGY_v0.1.en.md](KERN_TERMINOLOGY_v0.1.en.md)** | **The terminology dictionary**: 31 canonical ontology terms, 10 forbidden conflations (claim/evidence/verdict, unknown/false, error/failed/blocked), the verdicts and 17 pipeline stages |
| **[CAPABILITY_STATUS.md](CAPABILITY_STATUS.md)** · **[.en](CAPABILITY_STATUS.en.md)** | **The defect journal #1–#<!-- fact:max_defect -->774** (RU == EN): every entry is cause, action, effect, evidence |
| **[OWNERSHIP.md](OWNERSHIP.md)** | Authorship and repository-ownership hygiene |
| **[OWNERSHIP.en.md](OWNERSHIP.en.md)** | **Ownership protection**: a token in `.rodata`, an Ed25519 key-lock and a git canary; plus an honest "what is NOT done" (no TPM/SGX, no blockchain transaction) |
| **[CAPABILITY_MAP.md](CAPABILITY_MAP.md)** · **[.ru](CAPABILITY_MAP.ru.md)** | **The map of CHECK targets** (GENERATED from `registry.py` + `canfail.py`): target → its "can fail" case → which defects it protects → the command. The gate `capability-map-check` goes red if the map drifts from the registry |
| **[LIMITS.md](LIMITS.md)** · **[.ru](LIMITS.ru.md)** | **WHAT KERN DOES NOT PROVE**: `trusted > 0` for BV and QF_FP, loop invariants, known false accusations, interprocedural analysis — with numbers and the command to check them |
| **[PLAN_takt24.md](PLAN_takt24.md)** · **[.ru](PLAN_takt24.ru.md)** | The 2.4 cycle plan (three classes of false accusations) as an RU/EN pair |
| **[PLAN_NEXT.md](PLAN_NEXT.md)** · **[.ru](PLAN_NEXT.ru.md)** | The next cycle's plan: **prove it works** (a repro receipt, the price of `#495` on SV-COMP, three unfamiliar corpora, a release) |


### Formal methods

| Document | What is inside |
|:--|:--|
| [`../formal/README.md`](../formal/README.md) | 8 Lean 4 files, 147 theorems, 0 `sorry` |
| [`../formal/certification/TOR.md`](../formal/certification/TOR.md) | **TOR**: the tool's purpose + 53 requirements (DO-330 TQL-1) |
| [`../formal/certification/TAS.md`](../formal/certification/TAS.md) | **TAS**: the final accomplishment report for a certification officer |
| [`../formal/certification/TRACEABILITY_MATRIX.md`](../formal/certification/TRACEABILITY_MATRIX.md) | requirements → tests (human-readable) + [`.csv`](../formal/certification/TRACEABILITY_MATRIX.csv) |
| [`../formal/certification/SOUNDNESS_ARGUMENT.md`](../formal/certification/SOUNDNESS_ARGUMENT.md) | the argument for the absence of false acceptances |
| [`../formal/certification/SECURITY_TARGET.md`](../formal/certification/SECURITY_TARGET.md) | the formal security model (Common Criteria) |
| [`../formal/certification/KNOWN_LIMITATIONS.md`](../formal/certification/KNOWN_LIMITATIONS.md) | **the register of 25 limitations** (all fail-closed) |

### Proofs and presentation

| Document | What is inside |
|:--|:--|
| **[CAPABILITY_MATRIX.md](CAPABILITY_MATRIX.md)** · **[.ru](CAPABILITY_MATRIX.ru.md)** | **The single capability matrix**: for every family — the launch command, the physical oracle of reality, the confirmation status and the **honest boundary** (what the test does NOT prove) |
| **[TEN_PROOFS.md](TEN_PROOFS.md)** · **[.ru](TEN_PROOFS.ru.md)** | **10 proofs on live examples**: the KERN verdict → an external oracle (`rustc`, `gcc`, `python3`, a timer) → a reproducible command |
| **[CORPORA.md](CORPORA.md)** · **[.en](CORPORA.en.md)** | **The corpus inventory** by tier: tasks, N out of M, what confirms it, a link to the log |
| **[EXAMPLE_WHY_KERN.md](EXAMPLE_WHY_KERN.md)** · **[.ru](EXAMPLE_WHY_KERN.ru.md)** | One page of "why KERN": an `a * b` overflow in someone else's repository in 2 minutes |
| **[SHADOW_AUDIT_EXAMPLE.md](SHADOW_AUDIT_EXAMPLE.md)** | A walkthrough of a shadow audit: the `catalan.c` crash (PR #1595), the correct and the **incorrect** fix |
| **[SHADOW_AUDIT_EXAMPLE.ru.md](SHADOW_AUDIT_EXAMPLE.ru.md)** | **The shadow-audit case study** (Russian): two real defects in one TheAlgorithms/C file (SIGFPE at n=0, silent wrong answers at n>=11), the sweep of `math/`, and the WITHDRAWN candidate #320 (ambiguous contract) |
| **[CONTRACT_ANY_PROJECT.md](CONTRACT_ANY_PROJECT.md)** | The recipe for "a contract on any function of any project": 5 steps, 4 projects, honest boundaries |
| **[REAL_WORLD_CAPABILITIES.md](REAL_WORLD_CAPABILITIES.md)** · **[.ru](REAL_WORLD_CAPABILITIES.ru.md)** | A matrix of real tasks: `bad`/`good` pairs, the engine mode (`QF_LIA`/`QF_BV`) |
| **[REAL_WORLD_MEGATEST.md](REAL_WORLD_MEGATEST.md)** | Field runs over external repositories and datasets, including a "NOT executed" section |
| **[REAL_WORLD_MEGATEST.ru.md](REAL_WORLD_MEGATEST.ru.md)** | **The Russian mirror of the field test** (19 sections): what was executed on real repositories, what was NOT and why, the defects #299–#305, #307, #308, #310 it produced, and the honest verdict "no new bugs" |
| **[CWE_COVERAGE.md](CWE_COVERAGE.md)** · **[.ru](CWE_COVERAGE.ru.md)** | 9 CWE classes as `bad`/`good` pairs: the Youden index and the SV-COMP score |
| **[AI_TRAPS_SHOWCASE.md](AI_TRAPS_SHOWCASE.md)** · **[.ru](AI_TRAPS_SHOWCASE.ru.md)** | 6 traps against AI cheating: interception by an exact marker + an honest twin |
| **[HIGH_STAKES_USE_CASES.md](HIGH_STAKES_USE_CASES.md)** | High-cost use cases (an AMM, a parser, money in cents) confirmed by a compiler |
| **[HIGH_STAKES_USE_CASES.ru.md](HIGH_STAKES_USE_CASES.ru.md)** | **High-stakes arithmetic** (Russian): three targeted checks — the AMM ramp (Rust), the cJSON hex digit (C), money in integer cents (Python); every refutation reproduced by a real compiler |
| **[LIVE_MODEL_EVAL.md](LIVE_MODEL_EVAL.md)** | An evaluation of **live** models: contracts, iterative repair, a lock against spec substitution |
| **[LIVE_MODEL_EVAL.ru.md](LIVE_MODEL_EVAL.ru.md)** | **The live-model evaluation** (Russian): 3/3 outputs proved, C2 — HOW a model bypasses an unsatisfiable contract (it shrinks the domain, and the lock catches it), and the iterative-repair benchmark 4/7 with an honest per-language asymmetry |
| **[LIVE_BUGS_DISCOVERED.ru.md](LIVE_BUGS_DISCOVERED.ru.md)** | **The live bug hunt** (Russian): 45 real modules, 0 findings — and why that is plausible rather than a broken run |
| **[LIVE_BUGS_DISCOVERED.md](LIVE_BUGS_DISCOVERED.md)** · **[REAL_BUGS_FOUND.md](REAL_BUGS_FOUND.md)** | What was found in live code (including honest "nothing found") |
| **[SELF_VERIFICATION.md](SELF_VERIFICATION.md)** · **[.ru](SELF_VERIFICATION.ru.md)** | Self-application: KERN on itself, the Gates of Truth give `e=0` on 73 of its own 74 claims |
| **[ALL_CAPABILITIES_LIVE_GUIDE.md](ALL_CAPABILITIES_LIVE_GUIDE.md)** · **[.ru](ALL_CAPABILITIES_LIVE_GUIDE.ru.md)** | A guide to 10 capabilities, **generated** by `make demo-all` from live output |
| **[STATUS.md](STATUS.md)** · **[.ru](STATUS.ru.md)** | A state snapshot, **generated** by `tools/gen_status.py`; `make status-check` catches drift |
| **[INTUITIONISTIC_DESIGN.md](INTUITIONISTIC_DESIGN.md)** | Why the intuitionistic mode is postponed: three measured reasons + prerequisites |
| **[INTUITIONISTIC_DESIGN.ru.md](INTUITIONISTIC_DESIGN.ru.md)** | Why the intuitionistic mode is postponed: what was read in the sources, the three measured reasons and the prerequisites (RU) |


### Charter, policy and plans

| Document | What is inside |
|:--|:--|
| **[CHARTER.md](CHARTER.md)** · **[.ru](CHARTER.ru.md)** | **The charter**: laws of three classes (algebraic / process / policy); every law names its checker, and the checker runs |
| **[SEMVER.md](SEMVER.md)** | The versioning policy: what MAJOR/MINOR/PATCH mean, the tag cadence, a published tag is never moved |
| **[PROOF.ru.md](PROOF.ru.md)** | **The one-page proof story** (Russian): what is checked, three things that are visible rather than asserted, how to reproduce in 1/5/10 minutes, and how to SEE IT FAIL (three refusals you can trigger) |
| **[SEMVER.ru.md](SEMVER.ru.md)** | the versioning policy: MAJOR/MINOR/PATCH, tag cadence, known deviations (RU) |
| **[NEXT_SESSION.md](NEXT_SESSION.md)** · **[.ru](NEXT_SESSION.ru.md)** | The next session's plan: what is closed, what remains, how it is measured |
| **[PLAN_v2.5.3.md](PLAN_v2.5.3.md)** · **[PLAN_v2.6.4.md](PLAN_v2.6.4.md)** · **[PLAN_v2.7.2.md](PLAN_v2.7.2.md)** | Historical cycle plans, each with a DONE status |
| **[PLAN_takt22.md](PLAN_takt22.md)** · **[.ru](PLAN_takt22.ru.md)** | Cycle 2.2 (DONE): the honest coverage funnel (#405) and a pointwise widening of `--xray` — 7 steps with acceptance, 3 fuses and the rules of work |
| **[PLAN_takt23.md](PLAN_takt23.md)** · **[.ru](PLAN_takt23.ru.md)** | **The active plan (NOT STARTED)**: from `1020` trusted checker steps to an honest limit — 4 measured questions, 6 blocks of 20 minutes, 4 fuses. Read third, after `STATUS` and `NEXT_SESSION` |

### Evidence (raw data)

| Path | What is inside |
|:--|:--|
| [`evidence/`](evidence/) | Run logs: HumanEval samples (164), EvalPlus results, the SWE-bench report |
| [`archive/`](archive/) | Historical audits by phase (KERN_AUDIT, KERNFS_AUDIT, KERN12/34, KERN9_SUITE) |

---

## Quick command reference

```bash
make help          # every target
make test-all      # the full check contour
make audit-manifest # the consolidated attestation status (every row is a run)
make sim           # a deterministic simulator (VOPR style)
make coverage      # decision coverage (threshold 100%)
make mutate        # mutation testing
make bridge        # the "text → contract" bridge
make audit         # 5 SMT theories on a real Z3
make perf          # performance (RAW vs safe reads)
./formal/check.sh  # Lean proofs (0 errors, 0 sorry)

# --- Proof that the checks ARE ABLE to fail (K1–K5) ---
make canfail           # 274 cases: break an invariant -> the target must go red
make canfail-selftest  # who checks the checker: a meta-check of the harness
make registry          # the target registry + a fuse against "silent" new ones
make ci                # the single contour (12+ stages); make ci-fast is the fast one
python3 tools/gen_test_catalog.py --check   # the test catalogue is not behind the code
```

---

## The principle of the project

> **A claim counts as proved (`e=1`) only with machine support.**
> Everything else is an honest `e=0`, not "probably works".

That is why the documentation always distinguishes:
- **measured** (there is a command + an exit code + a number),
- **written** (a skeleton, unverified),
- **missing** (honestly marked).

The difference between "written" and "proved" is the subject of this project.

## Language coverage (mirrors)

| Document | RU | EN |
|:--|:--|:--|
| README (docs map) | `README.md` | `README.en.md` |
| METRICS (measured journal) | `METRICS.md` | `METRICS.en.md` |
| ATTESTATION_PASSPORT | yes | `ATTESTATION_PASSPORT.en.md` |
| CAPABILITIES | yes | `CAPABILITIES.en.md` |
| CAPABILITY_STATUS (defect registry) | yes | `CAPABILITY_STATUS.en.md` |
| TESTING_AND_SPEED_GUIDE | yes | `TESTING_AND_SPEED_GUIDE.en.md` |
| CYBERNETIC_VISION | yes | `CYBERNETIC_VISION.en.md` |
| ROADMAP | `ROADMAP.md` (full) | `ROADMAP.en.md` (condensed) |
| REAL_BUGS_FOUND (25 cases A–Y) | `REAL_BUGS_FOUND.ru.md` | `REAL_BUGS_FOUND.md` |
| HOW_TO_USE | `КАК_ПОЛЬЗОВАТЬСЯ.md` | `HOW_TO_USE.md` |
| PROOF_GALLERY | `PROOF_GALLERY.ru.md` | `PROOF_GALLERY.md` |
| CONTRACT (generated) | `CONTRACT.ru.md` | `CONTRACT.md` |

The rest is measured, not guessed: `tools/docs_lang_map.py` reports language **by content** (share of Cyrillic in prose, code fences and receipt tables excluded) and fails CI on a half-translated file or a name that lies about its language. Current state: **147 documents, 45 bilingual pairs, 34 documents RU-only, 21 EN-only**; the missing versions are printed as a number and are tracked as work, not as a regression.

## Authorship hygiene (.mailmap)

The first commits of this repository were made under service identities left over from project initialisation. Rewriting history would change the SHA of every later commit and break tags and the SLSA attestation, so the standard `.mailmap` mechanism is used instead: it affects only **display** (`git log --use-mailmap`, GitHub) and never the objects. Check: `git log --use-mailmap --format='%aN' | sort -u` — one line.

