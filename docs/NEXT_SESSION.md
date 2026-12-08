# Resuming work on KERN: handoff (base slice of tack 2.3)

## BEFORE YOU PUSH (added 2026-11-30, measured the hard way)

Run **exactly what CI runs**, not a list from memory:

```bash
PATH="$PWD/.venv/bin:$PATH" ZIG_DIR=/path/to/zig-0.17 ./tools/ci.sh --fast
```

Both environment variables are required and cost two failed attempts to discover:
without `ZIG_DIR` the pip package `ziglang` 0.13 is picked up and the build dies with
`root_module`; without the venv on `PATH` the contour stops at `#634: z3 недоступен`.
A full local pass prints `ВСЁ ЗЕЛЁНОЕ`, `111` stages, `rc=0`.

The reason for this rule is concrete: within one session CI went red **four separate
times** on checks that a local run would have caught instantly — the showcase counter
(302→305), the fail anchors (226→228), the capability map (unclassified targets) and the
`scorecard.json` `code_hash` four times over the project's life. Each time the local gate
set looked green, because it was the wrong set.

**2026-12-02, twice more, same class.** The hunt commits touched `tools/*.py` and added
three `.rs` reproducers under `docs/upstream/`; the published `docs/evidence/scorecard.json`
went stale (`code_hash`, and the `rust` count 20→23), and `KERN CI` at `2bf70a38` went red on
`scorecard: паспорт == реестр`. Locally I had run `docs-parity`/`docs-map-check`/`readme-link`
and not `ci.sh --fast` — the wrong set again. Fix is one command, and it is the one the gate
itself prints:

```bash
python3 tools/trust_scorecard.py --json docs/evidence/scorecard.json
```

Also measured the same evening: **a push-triggered run can appear with a large delay**
(~9 minutes between `git push` and the run being created). A `gh workflow run ci.yml` issued
in that window does **not** help — `concurrency: cancel-in-progress` kills the manual run the
moment the push run appears, so the manual dispatch is a wasted run. If the run is missing,
wait; do not dispatch.

A second red that evening was **not ours**: `pages build and deployment` failed on
`docker pull ghcr.io/actions/jekyll-build-pages` with `failed to copy: … EOF`. `gh run rerun
--failed` was enough; no code change.

> **CURRENT STATE (v2.8.2, 2026-11-07).** Release `v2.8.2` is published; `HEAD` is sealed and the
> attestation verifies with the external key. **`KERN CI` is GREEN** (`verify` success, CAN-FAIL
> `ВАКУУМНЫХ 0` — both blind cases closed as `#514`). Open technical defects: **0** (`#672` CLOSED: the `max(0, lo)` clamp for index parameters applied to the WHOLE body and reached `path_conds`, so `if (len < 0)` ABOVE the index was declared dead; the clamp is now local to the bounds query. Query trace: `(>= len 0)` for a signed `long` became `(>= len -9223372036854775808)`) (`#665`/`#666` CLOSED: with an unknown type signedness comes from the language table instead of being invented as unsigned; in JS/TS a comparison against a falsy literal yields a NAMED refusal; MEASURED: `earley-boyer.js` 4 findings -> 0, `unsigned x; if (x < 0)` in C stays a finding).
> `docs/PLAN_NEXT.md`. Numbers below that
> mention `67a8d43`, `226/226` cases or `68/68` stages are HISTORICAL — the live facts are
> `docs/facts.json`: core **460**, CHECK **201**, can-fail cases **246**, registry targets **273**,
> mutation **1597/1597**, Lean theorems **147**. Blind measurement on unfamiliar code: precision
> **1.00** on 2160 functions of `curl`/`redis`/`tigerbeetle` (`docs/evidence/blind_p1_2026-11-07.log`).

> **I cannot open sessions myself, and I keep no memory between them.** Only what
> is written in this repository survives. This file exists so a new session
> resumes from measured facts instead of from a summary.
>
> **Read first, in this order:** `docs/STATUS.md` (generated: state and counts) →
> this file (open work) → **`docs/ROADMAP.md` §11 (the ACTIVE plan: the four bug-hunt
> trunks, the freshness filter, the intentionality gate)** → `docs/CAPABILITY_MATRIX.md`
> (what is proven and what each proof does NOT show).
>
> **`docs/PLAN_takt23.md` IS HISTORICAL.** Its six blocks were closed; it is kept as a
> record of how the funnel was measured, not as work to do. Plan of record for the
> bug hunt: `ROADMAP.md` §11. Its one-line summary: **`tools/api_hunt.py` has four
> trunks — `eq-hash`, `eq-ord`, `lru-effects`, `z3-alloc` — 21 calibrations on the
> alloc trunk, a freshness filter on `pushed_at` (never on repository age), and a
> mandatory intentionality check BEFORE any report leaves the machine.**
>
> **The commit pointer above is PROSE and goes stale by itself.** It is the **base
> slice of tack 2.3**, not "current `HEAD`": chasing HEAD is pointless, a SHA goes
> stale in the very commit that adds it (this line was corrected twice already). The
> authority is `git log -1` and `docs/STATUS.md`, never this line.

> **Facts (EN/RU, kept in sync by `make sync`):** core <!-- fact:core_tests -->471 · next <!-- fact:next_tests -->53 · catalog <!-- fact:catalog -->504 · CHECK <!-- fact:check_targets -->227 · cases <!-- fact:canfail_cases -->274 · anchors <!-- fact:anchors -->227 · registry <!-- fact:registry_targets -->318 · META <!-- fact:meta_targets -->68 · Lean <!-- fact:lean_theorems -->147 · QuixBugs <!-- fact:quixbugs.smt -->6/40 SMT + <!-- fact:quixbugs.differential -->40/40 diff

## Where we are

| Check | Value |
|:--|:--|
| Branch / tree | `main` = `d98953c`, clean |
| Registry | <!-- fact:registry_targets -->318 targets · **<!-- fact:check_targets -->227/<!-- fact:check_targets -->227 CHECK** · <!-- fact:canfail_cases -->274 non-vacuous cases |
| Release | `v2.8.0` published (4 assets, `artifact-check` chained, `seal` valid) |
| Open technical defects | **0** (`#672` closed — the index clamp is local now) |

## MILESTONE 2026-11-24 — closed, circuit waits on external replies

State at `HEAD = 2822bdf5`, tree clean, `HEAD == origin/main`.

**Detector and core.** All four trunks (`eq-hash`, `eq-ord`, `lru-effects`, `z3-alloc`) are
locked in `canfail` (221 non-vacuous cases). C-shape coverage raised **6.0 % → 51.5 %**
(`8/134` → `69/134` multiplication sites recognised on the 23 reference decoders, **0 false
findings**), by adding form E (size staged in its own `int` before the allocation) and form F
(`memcpy`/`memmove`/`memset` with a 32-bit product as the length). `calloc(a, b)` is
deliberately NOT a target — on LP64 the libc rejects an overflowing product itself.
Tool-honesty defects `#657` (histogram silently cut at ten reasons) and `#661` (a skip cause
that named registration while registration had in fact succeeded) are closed **with tests**.
`formal/certification/KNOWN_LIMITATIONS.md` carries the measured funnel `2538 → 2386` (§8.4)
and the rejected candidate `Enlightenment/efl` (§9). The `storeinv` debt turned out to be
already closed: both valid `QF_AX` tasks report `trusted: 0` (measured, with the commands).

**External circuit — waiting, not working.** Three channels are ready and depend on other
people; none can be advanced by more code:

| Channel | State | Trigger that resumes work |
|:--|:--|:--|
| `mnhrdt/iio` PR #24 | open, author said he would merge a clear patch; do not nudge for a week | **his reply or merge** → send the mirror patch to `imscript` (13 sites, line offsets +48) and update the showcase |
| Glama.ai listing | 404, submission form needs an account owner holds; `~/glama_submission.md` has the field values | **page exists** → add the badge (one line) and answer in the PR |
| External pilot T7 | `docs/PILOT_T7.md`, verified by execution from an empty directory: `PASS (9/9)` | **`receipt.log` arrives** → close the last DoD item; any divergence becomes a filed defect |

**Rejected candidates, recorded so the path is not walked twice:** `Joewing/jwm`
`LoadXBMImage` — both sides use the same `(width * height + 7) / 8` expression and the chain
crosses Xlib first (symmetry, not a defect); `Novum/vkQuake` `gl_texmgr.c` — trusted game
assets; `Enlightenment/efl` — see §9. Unexamined remainder of volley #6: 9 files, all either
teaching repositories or vendored copies of `stb_image`/`iio`/`nanovg`/`fontstash`; the yield
there was judged below the cost and that judgement is written down as a judgement, not a result.

**When resuming, say which of the three arrived** — the reply on `iio`, the Glama page, or a
pilot `receipt.log`. Nothing else in the circuit is blocked.

## Open work

**OPEN DEFECT #663 (найден НОЧНЫМ прогоном 2026-11-25, `smtlib_proof_check`, rc=1).**
Тождество отчёта не сходится на ОДНОЙ задаче банка:

```
QF_BV/add_three.8_bit.smt2: проверено 7625 + доверенных 13862 + прочих 424 + дыр 0
                            = 21911, а шагов 21916          ← 5 шагов не отнесены ни к одной графе
```

Это тот же класс, что `#657`/`#661` (числа в отчёте не равны факту), но в
ПРУФ-ЧЕКЕРЕ, а не в `--xray`. Воспроизведение:

```bash
PATH="$PWD/.venv/bin:/tmp/zigt/zig-x86_64-linux-0.17.0:$PATH" \
  python3 tools/smtlib_proof_check.py        # rc=1, ровно 1 FAIL из всего банка
```

**ПРИЧИНА НАЙДЕНА (дамп, не догадка).** `KERN_DEBUG_TRUSTED=1 kernc prove` даёт:

```
[dbg-counters] steps=21916 holes=0 prem=0/424 unbound=1 mp_bad=5 unitres_bad=0
               farkas_bad=0 rewrite_bad=0 unknown_rules=0 trusted=14025
[ПРУФ-ЧЕКЕР] шагов 21916 | mp 0 | резолюция 5949 | rewrite 53 | eq 981 | bool 479
[!] причина: посылки не привязаны к контракту (premises_unbound)
[!] ПРУФ-ЧЕКЕР ОТВЕРГ вывод решателя
```

**Пять потерянных шагов — это `mp_bad=5`**: шаги modus ponens, которые НЕ прошли
проверку (посылки не привязаны, `prem=0/424`). Они входят в `steps`, но не попадают
ни в `verified` (mp 0), ни в `trusted`, ни в `other` — корзины «отвергнутый шаг»
в отчёте просто нет. Сумма: 5949+53+981+479+14025 = 21487, +424 прочих = 21911.

**Что при этом РАБОТАЕТ правильно:** чекер сам задачу ОТВЕРГ («ПРУФ-ЧЕКЕР ОТВЕРГ
вывод решателя»), то есть zero-trust ядро не сломано и ложного «доказано» нет.
Сломана только АРИФМЕТИКА ОТЧЁТА — ровно класс `#657`/`#661` в третий раз.

**План починки (не сделано, чтобы не править Zig вслепую):**
1. в `proof_check.zig` завести корзину для отвергнутых шагов (`mp_bad`,
   `unitres_bad`, `farkas_bad`, `rewrite_bad`) и включить её в печать;
2. в `tools/smtlib_proof_check.py` добавить её в `_cat`, чтобы
   `verified + trusted + other + rejected + holes == steps` держалось ПО
   ПОСТРОЕНИЮ, а не по счастливому совпадению;
3. регресс: `make smtlib-proof-check` зелёный; задача остаётся отвергнутой —
   и это нормальный, измеренный результат (её пруф действительно не сходится).

**ЗАКРЫТ (2026-11-25).** Правка в `src/verifier/proof_check.zig`: каждая ветка
`*_bad` (mp / unit-resolution / farkas / rewrite) теперь дополнительно делает
`v.other_steps += 1`. Отвергнутый шаг НЕ попадает в `verified` (это была бы ложь
о проверке), но и не исчезает из арифметики — тождество держится ПО ПОСТРОЕНИЮ.

ИЗМЕРЕНО после пересборки (`kernc` от 13:51, исходник 13:45):

```
[OK] 4 теории: расхождений 0, ложных срабатываний 0, дыр 0.
     Разобрано шагов вывода: 29861. ДОВЕРЕННЫХ шагов до 13862
[FAIL] в логе: 0
```

`rc=0` следует из кода гейта (`if bad: … return 1` — ни одной строки `[FAIL]` не
напечатано, значит `bad` пуст). Сама задача `add_three.8_bit` **остаётся
отвергнутой** чекером (`premises_unbound`) — правильный исход для вывода, чьи
посылки не привязаны; репорт этого больше не скрывает и не путает с дефектом учёта.

**Закрыт долг T6 (ночь 2026-11-25, `canfail` целиком, rc=0):**
`ИТОГ: не-вакуумных 268 | ВАКУМНЫХ 0 | ГРЯЗНЫХ 0 | ЛОЖНЫХ СРАБАТЫВАНИЙ ХАРНЕССА 0 |
ОШИБОК КЕЙСОВ 0 | пропущено 0`.
**Регрессия `--xray` после правок дня:** `checked 79 | trivial 126 | skipped 103 | Σ 308` —
не сдвинулась ни на единицу.


**The ACTIVE plan is `docs/PLAN_takt23.md` (EN) / `docs/PLAN_takt23.ru.md` (RU).**
It is self-contained: a measured base, four **OPEN** questions (each with a number and a
command), six blocks of 20 minutes, four safeguards, boundaries and the working rules.
Do not re-derive it — read it.

Tack 2.2 (steps 1–7) is **fully closed**; the table below is kept as history:

| # | Step | Why |
|:--|:--|:--|
| 1 | ✅ **DONE** — **R4** in `docs_map_check.py` — compare the map's `§N` ranges with the real maximum | the map said `§1–§167` while the fact was **§169** (and `§1–§145` vs **§147**): **#404 recurred a THIRD time**. R4, the corrected ranges and a 4th meta-test diversion are in place |
| 2 | **#405** — split the funnel into `checked` / `trivial` / `skipped` | **the funnel currently lies**: functions WITHOUT `if` ARE analysed (live proof, **with Z3 in `PATH`**: `ratio` and `add32` produce findings) yet are counted as `skipped` |
| 3 | **RE-SCOPED: the reason histogram mixes FUNCTIONS and BRANCHES** — in the Python path `skipped` holds branch messages (`:4857`, `:4865`) while the counter counts functions (`:7354`), and the scraper (`:7604–7612`) merges both into one dict compared with the function counter (`:5655–5657`) → the nonsense `-6`. Split `fn_skip_reasons` / `branch_skip_reasons`, never print a negative, and add the `#407` Z3 preflight (`rc != 0` + `.venv/bin` picked up from `sys.executable`) | the OLD target ("dump `no reason`") was **vacuous**: that bucket measures 0 on both corpora |
| 4 | **Bitwise conditions via BV** + a `free_syms_in_path` flag | `& \| ^ << >>` over `Int` is unsound; `SAT` checks must refuse a path carrying free symbols |
| 5 | Ternary `?:` → `(ite …)` | `ternary: 6` in toolkit |
| 6 | `nil/null` (+49 C, +3 TS) with reset on `ptr=`, `ptr++`, `ptr+=`, `&ptr`, any call in TS | `nil/null` is the largest real reserve |
| 7 | **Mutation lock** for `canfail.py` | it mutates tracked files; one sabotage once reached `main` (`3067a1b`) |

**Correction to what this file said before.** The "no `if`" bucket was described as
"honest boundary, NOT a loss (nothing to branch on)". That is only **half** true:
there is nothing to branch on, but the obligations (overflow, division, bounds)
**are** checked there, and the counter reports those functions as `skipped` anyway.
That is defect **#405**, and it is why step 2 exists.

**Second precondition, found while re-measuring: Z3 must be in `PATH`.** The live
proof of #405 is INVISIBLE without it — `--xray` prints `findings 0` and no warning
(defect **#407**). Any `--xray` run in this project is `PATH="$PWD/.venv/bin:$PATH"`.

Both corpora are pinned by SHA (`27d942c8`, `0c3a9c33`) so "before/after" is
measured on identical bytes; the clones live in `~/.cache/kern/repos/`.


**Corrected in THIS session (re-measurement before step 1; defect #407 recorded).**
Everything below was re-measured at `d98953c` on the SHA-pinned corpora, and the plan
was corrected wherever it disagreed with the code:

1. **Z3 is a PRECONDITION, not a detail (#407).** The solver is a Python module
   inside `.venv` (`z3 5.3.1`) and `kernc` finds it through `PATH`. Without it
   `--xray` prints `findings 0` and **no warning at all** — the first re-measurement
   of the funnel returned zeros that looked like "clean". With
   `PATH="$PWD/.venv/bin:$PATH"` the evidence for #405 reproduces EXACTLY
   (`находок 4`, `проверено 7 / 16 (skipped 9)`). The preflight exists in `_demo`
   and on the contract path — not in `--xray`.
2. **The plan's §0 histogram did not reproduce.** `no reason` is **0 on both
   corpora** (4 runs: with and without Z3), not 2 and 1; "no `if`" is **126** and
   **337**, not 124 and 336. The sums (232, 400) and the checked counts
   (76/308, 58/458) were right. Denominator corrected: C **182**, TS **121**.
3. **Step 3 was VACUOUS as written** — its acceptance was already met. It is
   RE-SCOPED onto a defect that IS measurable there: the reason histogram mixes
   **functions** and **branches** (branch messages at `:4857`/`:4865`, the function
   counter at `:7354`, and the scraper merging both at `:7604–7612` → the nonsense
   `-6`). Note the honest part: the existing gate `xray-skip-reasons` **passes
   WITHOUT Z3 too** (measured), so its fixture cannot reproduce the mixing — the new
   case has to be added deliberately, otherwise the step is green by construction.
4. **#406 recurred a THIRD time**, in the very commit that recorded it: the map said
   `§1–§167` while the fact was §169, and `§1–§145` while §147.
5. **Step 1 is DONE**: R4 compares every printed `§N` range with the real maximum
   `## §…`, the ranges are corrected in the same commit, and the meta-test carries a
   4th diversion (`§1–§1`) so the new rule is provably able to fail.
6. **THE FUNNEL NOW HAS AN OWNER (sub-step 3.1).** The accounting invariant is no
   longer prose and no longer guarded by a separate Python watchman: it is written as
   `@kern:requires`/`@kern:ensures` in `tools/funnel_accounting.py`, PROVED by our own
   engine (Z3), sealed in `docs/contracts.lock.json` (8 fingerprints) and enforced from
   `tools/xray_check.sh` (`make xray-check`), whose weakened twins MUST be refuted —
   measured: counterexamples `result = -1, named = 1, skipped = 0` and
   `checked_arith_only = 1`. No new CHECK target or canfail case is created (the SAME
   pattern as the #400 sub-gate); non-vacuity is checked on EVERY run by the gate's own
   meta-test.
7. **#407 AND #406 ARE CLOSED; the funnel is wired to the spec (sub-step 3.2).**
   * **Belnap `N` in `--xray`**: `cmd_xray` calls `_xray_solver_gate`; with no solver it
     prints "this is N(0,0) by Belnap, not «0 findings»" and returns **rc=2**. Measured
     by stubbing the solver answer.
   * **Solver auto-pickup**: `_solver_env()` prepends the dir holding `z3` (next to
     `sys.executable`, or `.venv/bin`) to PATH for EVERY `run_kernc`. Measured: in a
     shell WITHOUT `.venv/bin`, `--xray audits/codecheck` now reports **4 findings**
     instead of 0 — the false zero is gone.
   * **Units separated** (the root of `-6`): Python-path function skips (`fn_skipped`)
     are separated from branch notes (`notes`), which are printed under `note:` and
     NEVER enter "Σ reasons == skipped"; the difference is computed by the SEALED spec,
     so a precondition violation prints "NOT A NUMBER" instead of a negative.
   * The #400 gate gained a **NON-VACUOUS** case: a Python fixture with a nested call
     condition yields a branch note at `skipped 0` (this is the deterministic
     reproduction of the mixing — no solver needed), and its meta-test rejects the
     VERBATIM "before" output. Measured: `[PASS #407.2] заметок уровня ВЕТКИ 3,
     пропусков функций 0, отрицательной разницы НЕТ`.
   * Registry unchanged on that snapshot (199/199 CHECK, 231 cases); `ci-fast` 11 green.
   **Only #405 (plan step 2) stays open.**
8. **STEP 2 DONE: the funnel has THREE buckets, and #405 is CLOSED.** Buckets are counted by
   ACTUAL WORK: `checked` (the solver ran), `trivial` (parsed, no obligations), `skipped`
   (not analysed). MEASURED before/after on the SHA-pinned corpora: `cmark-gfm/src` 76/308
   (skipped 232) → `checked 76 | trivial 126 | skipped 106 | Σ 308`; `toolkit/packages` 58/458
   (skipped 400) → `checked 58 | trivial 337 | skipped 63 | Σ 458`; `audits/codecheck` 7/16
   (skipped 9) → `checked 13 | trivial 3 | skipped 0`.
   **The honest part: `checked` did NOT rise on the corpora** — the 126 and 337 functions
   without `if` have NO obligations, so they became `trivial`; what changed is the LABEL, not
   the coverage. Functions WITH obligations (`ratio`, `add32`) really did move to `checked`.
   A companion defect was found and closed while fixing: `_SMT_CALLS` was not reset per
   function, which made every function after the first look "checked" (false coverage) —
   caught because the gate's fixture reported `checked 4 of 4`. The #400 gate was updated in
   the SAME commit (fixture must exercise all three buckets; `Σ buckets == total`; meta-test
   5 → 8 branches). **The journal now has ZERO open defects.**
   **Boundary:** this locks the SPECIFICATION; wiring `--xray` itself to it is the
   next sub-step (the function/branch unit split, `:4857`/`:4865` vs `:7354`).
   Measured experiments that shaped it (METRICS §149): the literal contract
   `result + trivial + skipped == total` on a scalar function gives a FALSE ACCUSATION
   (`total = 0, trivial = 1`), and tuples are unsupported (`SKIP — узел Tuple`).
9. **STEP 4 (safety half) DONE: a free constant in the path REFUSES instead of accusing.**
   MEASURED before the fix: `if (n < MAX_BUF) return n + n;` (CORRECT code) produced
   `[OVERFLOW PATH] … [КОНТРПРИМЕР] MAX_BUF = -2147483647, n = -2147483648` — the parser does not
   substitute `#define`, so the name entered the path FREE and Z3 picked it extreme. Now
   `_smt_sat_guarded` refuses (SAT detectors only; UNSAT checks stay sound) and NAMES the reason
   (`путь зависит от неизвестной константы`). Measured after: fixture `0 findings` (was 2),
   regression `audits/codecheck` still `4 findings`, `checked 13 | trivial 3 | skipped 0`.
10. **STEP 5 DONE (#408): the ternary translation broke on `?.` and `??`, not on ternaries.**
   `convert_ternary` treated ANY `?` as a ternary, so `obj?.field` and `a ?? b` looked for a `:`
   and failed; the FIRST `:` at depth 0 also mis-parsed `a ? b ? c : d : e`.
   **The honest boundary: coverage did NOT rise** — the reason went 6 → 0 but `skipped` stayed 63
   (the same functions are now named "syntax"). The gate got a THREE-SIDED control.
11. **STEP 7 DONE: the harness mutation lock.** A run leaves `.git/CANFAIL_ACTIVE_MUTATION`
   (pid + file) and the new gate `mutation-lock-check` distinguishes "mutation IN FLIGHT — you must
   NOT commit" from "a lock left by a crash — remove it deliberately" (lesson #50). The gate has a
   meta-test on 4 branches, and the canfail case creates a marker with a LIVE pid and removes it.
   Registry grew (snapshot): **199/199 CHECK, 231 cases** (updated by name, iteratively, where the audit said).
12. **STEP 6 DONE (#409): a pointer is an `Int` (0 = NULL).** cmark `checked` 76 → 141 at the OLD
   denominator. Both safeguards implemented (the Z3 sort trap: `!p` → `p == 0`, never `not p`;
   the reset on pointer mutation, for exited AND enclosing blocks). A FALSE ACCUSATION was found by
   measuring (`inlines.c`) and fixed; the gate pins the two-sided control.
13. **#410 FIXED — and it changes the numbers of the WHOLE tack.** 308 of the 458 "functions" of
   `actions/toolkit` were **CALLS**: in a `.ts` file the groups were taken BY FILE SUFFIX (not by
   the regex that matched) and the fallback `RE_FN_C` matched `await stat(p)` / `throw new Error(...)`.
   The body was cut from the middle of the file → a false `[DEAD BRANCH]` (`io-util.ts: readlink`).
   Measured: `cmark 308 → 308` (K = 0), `toolkit 458 → 150` (458 − 311), `lost_real_functions == 0`.
   **Honest boundary: all past percentages are void** — `58 / 458 = 12.6 %` divided by calls. True:
   `55 / 150 = 36.7 %` of all functions and **`55 / 77 = 71.4 %`** of those WITH branches; on C
   `147 / 182 = 80.8 %`.
   preserved — dropping them moved the denominator to 476!), while numbers (`' '` → 32,
   `"utf8"` → crc32) are substituted ONLY inside the cut-out condition.
   Gate: fixture `tests/fixtures/xray_ts_calls.ts` + a step-7 section in `tools/xray_check.sh`
   (measured on both sides: pre-fix commit `20adf31` gives `Σ 3 == total 3`, after — `Σ 1`).
   **Open work:** memoisation of the verdict (`_SMT_VERDICT_CACHE`, `_SMT_CALLS` incremented ON A
   HIT so `checked` depends on LOGICAL queries) — acceptance is BIT-IDENTICAL buckets with and
   without the cache. ✅ **DONE (`#411`) — that debt is closed.**

16b. **THE `syntax` BUCKET IS DUMPED AND NAMED — IT WAS NOT A SYNTAX BUCKET (2026-11-24).**
   Measured on `github/cmark-gfm` `7fe8904` (`src/`, 28 `.c`): `checked 79 | trivial 126 |
   skipped 103 | Σ 308`, findings 0. The 103 skips are grouped by their own printed reason:

   | N | Reason | Cost |
   |--:|:--|:--|
   | 54 | "condition not registered as a path — the reason is not named in the registering branches" | expensive: missing branch tracing, not syntax |
   | 22 | "binary operator (only `+ - * / // %`)" | cheap: map `&& \|\| & \| ^ << >>` into BV |
   | 9 | "logical negation `!` in a form we do not translate" | cheap: `!p` already becomes `p == 0` (#409) |
   | 8 | "array index is not a literal window — guard not translatable (#570)" | medium |
   | 8 | "Python syntax after the C-like translation" | medium: dump the broken line |
   | 2 | no integer parameters / nil comparison | honest boundary |

   **31 of 103 (30 %) are cheap**, **54 of 103 (52 %) are our own tracing hole**. Full table,
   examples and the "what is NOT claimed" paragraph: `formal/certification/KNOWN_LIMITATIONS.md` §8.
   **Defect found while dumping:** the printed histogram is cut at ten reasons
   (`[:10]` in `kern_contracts.py`), so 64 of 103 skips were named and **39 were dropped with no
   "… ещё N" line** — the same class as `#400`/`#401`. The complete list exists only in
   `--xray-json` (`skipped[].reason/count`, 49 entries, Σ = 103). Fix: print the tail, or make the
   JSON the only source for any claim about reasons.



14. **VERDICT MEMOISATION + AN HONEST CALL COUNTER (`#411`).** The profiler on `scanners.c`:
   **2032 calls, 382 unique, 1650 repeats (81.2 %)**, and **152.5 s of 153.3 s** goes INSIDE the
   calls (the floor of one `kernc` call is 11 ms). The cache is keyed by the full query text, lives
   in process memory, is NEVER written to disk; the coverage counter is incremented ON A HIT as well,
   so `checked` = "a LOGICAL query happened". MEASURED: `scanners.c` **153 s -> 29-33 s** (5.3x),
   buckets BIT-IDENTICAL on three corpora. Along the way the summary stopped lying: it printed
   `SMT calls 29` (the LAST function's value), now it prints the file total **2031**, and the 1-call
   difference is explained (the Belnap gate probe: 2032 = 2031 + 1).
15. **A SEARCH MASK (`#412`) - AND `cmark` COMPLETED FOR THE FIRST TIME.** The raw body (needed for
   literals in conditions) exposed the regexes to string contents: MEASURED on `cmark-gfm/src/xml.c`
   - the line `"<?xml version=\"1.0\" encoding=\"UTF-8\"?>"` produced a phantom local `version`
   with a `?` and no `:` and CRASHED the whole corpus walk. The fix: LOCATION by mask, VALUE from the
   raw body (the mask preserves length character by character). MEASURED per file on 159 files:
   EXACTLY 2 changed, the cause named - PowerShell inside a template literal in `tool-cache.ts`
   (`catch { if (($_.Exception...`). `cmark-gfm/src`: **47 s, `checked 147 | trivial 126 |
   skipped 35 | Sum 308`, findings 0**.
16. **`#413` CLOSED: EIGHT CONTROL BYTES 0x08 (6 lines) instead of `\b`.** Replaced by a real
   word boundary. The acceptance oracle is TWO effects, both measured: (a) no DOUBLE findings
   (the fixtures `numdelims <= max_delims` and `row->n_columns++` gave EXACTLY TWO findings for one
   line each - the in-loop one with the FUNCTION name, the file twin with the FILE name; after
   deduplication by SUBJECT - ONE each, the precise one survived); (b) no NEW findings
   (`cmark` `147/126/35` 0 findings, `toolkit` `55/73/22` 0 findings, `codecheck` 4 findings -
   unchanged). The file twins are KEPT: they are needed for functions the splitter missed (#194).
17. **THE MAIN DISCOVERY OF `#413`: THE DOCSTRING LIED.** `_saturate_rewrite` describes itself as
   "Now an exact expression `ite(a+b > HI, HI, ...)` is built", but MEASURED: before the byte fix
   `_saturate_rewrite('a +| b','u32')` returned `a +| b` - the text did NOT change, i.e. the
   rewrite NEVER ran. It now returns `(4294967295 if (a + b) > 4294967295 else (a + b))`. A side
   finding: the BV route for `+|` was ACCIDENTAL (the `|` character matched the bitwise regex),
   not designed; real bitwise operations keep the BV route.
18. **A RATCHET AGAINST THE CLASS "AN INVISIBLE BYTE KILLED A REGEX".** New tool
   `tools/source_hygiene_check.py` (STRING CONSTANTS in the AST of every `tools/*.py`) + a section
   in the EXISTING target `edge-cases` + a meta-test with 3 branches. BOUNDARY: EXACTLY `0x08` is
   caught, because LEGITIMATE control bytes were MEASURED - `0x1b` (ANSI colours, 7 places) and
   `0x00` (byte tests, 3 files); a mention of the byte in a COMMENT is not accused. MEASURED:
   131 files clean.

19. **`#414` FIXED - A SOUNDNESS DEFECT found by the dump, not by a search.** The
   `!p -> p == 0` rewrite hit CALLS: `!S_is_line_end_char(c)` -> `S_is_line_end_char == 0(c)`,
   while `expr_smt` took `0(...)` for a HAVOC call and "translated" it to `(= S_is_line_end_char
   _havoc_1)` - the FUNCTION NAME became a VARIABLE. MEASURED: 9 conditions in `cmark` were
   SILENTLY accepted, while the same 17 forms in `toolkit` failed loudly (in TS `0.method()` is a
   syntax error, in C `0(...)` is a valid call). The rewrite now applies ONLY to a bare name.
20. **`#416` FIXED - fields and operators: 93 % of the functions with branches on BOTH corpora.**
   The "what-if" BEFORE the fix: `===`/`!==` gives -35 in TS (and 0 in C), fields `a->b`/`a.b`
   give -100 in C (and -2 in TS), `typeof X` gives -18 in TS. Priority 2 is confirmed for C and
   REFUTED for TS. MEASURED AFTER (0 findings): `cmark` **147 -> 170** checked, `skipped` 35 -> 12
   (93.4 %); `toolkit` **55 -> 72**, `skipped` 22 -> 5 (93.5 %). Safeguard B: `_mut_names_for()`
   resets a predicate with `a__b` when the BASE `a` OR the field `b` is reassigned.
21. **`#415` CLOSED - AND THE PARITY GATE FOUND AN ORPHAN ON ITS VERY FIRST RUN (`#417`).**
   Generation goes into a TEMPORARY directory, the swap is atomic, and on a parity violation
   `audits/smt2` is NOT modified (MEASURED). The check is TWO-WAY: "a row without a formula file"
   and "a file without a row (orphan)", plus a LOUD drift report against the committed
   `EVIDENCE.md`. FOUND: `zcalloc_zcallocSizeBounded.smt2` - the formula exists, the row does not,
   because `RE_VERDICT` knew only `PASS/FAIL/SKIP` while the extractor also prints `[N]`
   ("NOT SOLVED", Belnap N). So the snapshot SILENTLY hid exactly the case an auditor must see.
   FIXED: `[N]` -> the `**UNKNOWN (N)**` column. MEASURED after: `functions 37 | PROVEN 15 |
   REFUTED 19 | SKIP 2 | NOT SOLVED (N) 1 | formulas 37` - parity "37 rows == 37 formulas",
   `make audits` RC=0.
22. **STEP 4b (BV) WAS ESTIMATED BY MEASUREMENT, AND IT DOES NOT CONFIRM THE PROMISED GAIN.**
   The "what-if" on `cmark-gfm/src` (translation refusals): current **141**; + the index
   `a[i]` -> `a__at_i` gives **140 (+1!)**; + the bitwise abstraction `(a & b)` -> a free symbol
   gives **119 (+22)**. The reason: in C an index almost always comes together with `&` or a call,
   and the bitwise abstraction gives NO bit-level reasoning - it will not catch the dead branch
   `(x&1)==0 AND (x&2)==0 AND (x&3)!=0`. That needs REAL BV, i.e. re-encoding the accumulated path
   conditions from Int into `(_ BitVec 32)` - a separate, large piece of work, NOT started.

23. **BARRIERS 2+3 ARE IN PLACE (`#418`), BARRIER 4 (the extraction) IS NOT.** Seventeen
   defects of the tack were invisible to all 183 gates because what was checked is the FINAL
   VERDICT, not the translation itself. Now: `tools/clike_ir_check.py` - **19 pairs "raw condition
   -> the EXACT SMT or SKIP"** + 2 `#414` guards, in fractions of a second WITHOUT Z3, with a
   meta-test that MUST turn red (MEASURED: a planted expectation is caught); and a **corpus IR
   snapshot** `--dump-ir` / `--check-baselines` (MEASURED: `cmark` 308 functions / 2539 conditions /
   2398 translated, sha `0aa016a61960017a`; `toolkit` 150 / 156 / 134, sha `2a7aac90f9317962`).
   Both are wired into the EXISTING target `edge-cases` (no registry growth). Extracting
   `clike_frontend.py` is NOT done: **29 `canfail` cases patch `kern_contracts.py`** by textual
   anchors, and the contracts lock contains that file - the extraction must go together with
   rebuilding the anchors. The order is deliberate: the net, then the surgery.

24. **STEP 4b (BV) IS DONE (`#422`) - and THREE defects were found along the way.** Bitwise
   conditions are translated into QF_BV32: `_bv_as_bool` wraps a bitwise term in a boolean position
   into `(distinct <term> (_ bv0 32))` (otherwise `sort mismatch`), and the BV query is assembled
   ENTIRELY from BV forms (the Int query does not change by a byte). MEASURED: `cmark` `checked`
   **170 -> 173**, `skipped` **12 -> 9** (**93.4 % -> 95.1 %** of the functions with branches),
   findings **0**; `toolkit` unchanged. Side findings: `#419` (conditions starting with `!(` were
   lost because of a leading space - IR `2398 -> 2401`), `#420` (the BV query declared
   `bvand`/`bv1`/`_` as constants -> "not decided"), `#421` (a FALSE ACCUSATION: `x > 0 AND
   x + 1 < 0` was declared dead, while in C at `INT_MAX` the wraparound makes the branch ALIVE).
   `#421` is withdrawn by a CROSS-CHECK in BV with a NAMED note. HONEST BOUNDARY: the gain is +3,
   not +4, because 23 bitwise conditions come together with calls, and the "havoc + BV" mix is
   outside the subset; the `cmark` time went 47 s -> 69 s.
25. **THE NEXT STEP: extracting `clike_frontend.py` (barrier 4) under the net that is already in
   place.** Measurement: twenty-nine places in `canfail.py` patch `kern_contracts.py` by textual
   anchors, and the contracts lock contains that file - the extraction must go together with
   rebuilding the anchors. The acceptance criterion: the IR snapshots (`2401/2539` and `134/156`) and
   the buckets (`173|126|9`, `72|73|5`, `13|3|0`) match BIT-FOR-BIT.

26. **DIRECTION B (Goal 1): A DRY `kernx` RUN ON A BELNAP CONFLICT - THREE DEFECTS FOUND.**
   Two contradictory pieces of evidence for one claim: `kernx status` shows `статус conflicted: 1`
   and `N->B(конфликт) 1` (the truth layer works) while `kernx build` CRASHED with
   `[!] SQLite: CHECK constraint failed` - the catalog CHECK schema had 11 statuses while
   `ast.Status` has 12: `conflicted` (Belnap B) was not in the schema, so the FLAGSHIP capability
   was unrepresentable (`#423`). The agent packet collapsed B into F: the reason was printed as the
   LITERAL `"refuted"` although the human report said `[conflicted]` (`#424`). While fixing it, a
   SQLite migration trap surfaced: a bare `ALTER TABLE ... RENAME` REWRITES references in other
   tables (`metrics.claim_id REFERENCES "claims_old"`), and after the `DROP` the reference is
   dangling and the catalog becomes unusable (`#425`).
27. **FIXED AND PINNED:** the CHECK list is ASSEMBLED FROM `ast.Status` AT COMPILE TIME (drift is
   impossible by construction), `reason` prints the actual status, and the migration of an old
   catalog follows the procedure from the SQLite documentation (`foreign_keys=OFF` +
   `legacy_alter_table=ON` + `foreign_key_check`). Two tests in CI via `test-next`: every status of
   the vocabulary inserts, and the E2E "resolution -> catalog -> packet" must name
   `reason: conflicted`. MEASURED: build on a conflict -> `[OK] Собрано`, the catalog holds
   `('claim:feature Z','conflicted')`, the packet says `reason: conflicted`; an old DB: the row and
   the metrics survived, `FK: REFERENCES claims(id)`; a repeated run does not trigger the migration.
28. **BOUNDARIES:** verified on a FIXTURE project (there is no live project of the second contour in
   this environment); `kernx packet --scope` and `diff` were NOT tested for conflict cases; the
   migration does not carry rows whose status is outside the vocabulary - and it says so.

29. **A DRY MEASUREMENT ACROSS THREE POINTS (0 code changes).** (1) `#424`'S NEIGHBOURS: there is
   NO third twin - `kernx packet --scope` names `conflicted`, `kernx diff` shows
   `- claim:feature Z conflicted`, `state_axes.toBelnap` is an exhaustive `switch`. (2)
   `smtlib-proof-check` RC=0; `trusted == 0` for **3 of 7** UNSAT tasks, but **2970 of ~2981**
   trusted steps are ONE QF_BV task (the checker has no `bitblast`/`bv-*` rules - DECLARED), while
   the residue in the three tasks is 1 and 5+5, and the first is NAMED: **`rewrite`**. (3) THE
   ANTI-CHEAT: of the reviewer's 5 bypasses **2** are caught - the rules are SYNTACTIC: a literal
   `def __eq__: return True` is caught while `setattr(C, "__eq__", ...)` is NOT; `mock.patch` is
   caught while `target_mod.fn = lambda` is NOT; `pytest.skip('passed')` has no rule at all.
30. **THREE OPEN DEFECTS ARE RECORDED.** `#426` - the anti-cheat misses MASKED twins (the gate
   `anti_cheat_check.sh` claims "ALL 5 classes caught", but its fixture holds the LITERAL forms:
   class `#394.4`/`#418` - the check verifies the fixture, not the class). `#427` -
   `--anti-cheat <directory>` crashes with a traceback instead of a named error. `#428` - the
   checker COMPUTES the name of the unrecognised rule and `kernc prove` PRINTS it, but the gate
   parses only numbers, so the report does not answer the auditor's question. The cure for `#426`:
   SEMANTIC rules (`setattr` with a dunder name, assignment to an attribute of an imported module,
   `skip`/`xfail` inside `test_*`) plus a fixture with masked twins.

31. **`#426` IS FIXED WITH SEMANTIC RULES, `#427` IS CLOSED, `#429` IS RECORDED.** Added:
   `setattr` with a dunder name -> `dynamic dunder override`; assignment to an attribute of an
   IMPORTED module via a lambda/reference -> `monkeypatch of imported module attribute`; an
   UNCONDITIONAL `pytest.skip` in the body of a `test_*` -> `unconditional skip inside a test`. The
   fixture gained three masked twins, the gate requires 8 classes and is NON-VACUOUS (planting
   `getattr` -> `[!] чит НЕ пойман`, rc=2; restoring -> rc=0). MEASURED: the reviewer's 5 bypasses ->
   **5/5**. `--anti-cheat <directory>` is now rc=2 with a named error (was: an `IsADirectoryError`
   traceback).
32. **`#429` - A FALSE POSITIVE ON OUR OWN CODE (partially fixed).** The rule "exit inside tested
   code" fired on the MODULE-LEVEL CLI idiom `sys.exit(main())`: MEASURED **119 of 132** files of
   `tools/*.py` were flagged as cheats. Now an exit is flagged only INSIDE a function - the noise went
   **119 -> 30**. BOUNDARY: the other 30 are flagged by rules that only make sense for a TEST file
   (`mock` 186, `overfitting` 59, `swallowed` 29, `exit` inside functions 13), and the gate checks
   "clean code passes" on ONE hand-picked file - the cure is a `--test-file` mode or a requirement of
   "0 findings on N of our own files".

33. **`#426.2`/`#426.3`: CLASSES ARE CLOSED, NOT LINES.** Every trick has a SECOND sugar and it is
   closed too: `C.__eq__ = lambda ...` -> `dynamic dunder override (assign)`; `setattr(mod, "fn", ...)`
   -> `monkeypatch via setattr`; `obj.fn = lambda ...` (except `self`) -> `monkeypatch of attribute
   (callable)`; `raise unittest.SkipTest(...)` -> `test skipped by raise`; decorators
   `@pytest.mark.skip`/`xfail`/`@unittest.skip` -> `test disabled by a decorator` (while a CONDITIONAL
   `skipif(sys.platform == "win32")` is NOT flagged - only `skipif(True, ...)`). Along the way import
   aliases (`import x.y as alias`) are registered now. A TWO-SIDED control: the new fixture
   `tests/fixtures/anti_cheat_honest.py` (a setUp assignment, `cfg.timeout = 30`, a module-level
   `sys.exit(main())`, a conditional skipif) gives **0 findings**; the gate requires 12 classes + the
   honesty of the clean file + a rejection of a directory WITHOUT a `Traceback`, and it is
   NON-VACUOUS (planting into the honest file -> `[!] ЧЕСТНЫЙ файл обвинён`, rc=2). The noise on our
   own files: 31/132 (the `#429.2` boundary remains).

34. **`#428` CLOSED: THE RULE NAME IS WIRED INTO THE REPORT AND PROTECTED BY AN INVARIANT.** The
   gate parses `[i] первое непроверенное правило: <rule> (<N> шт.)` and prints the rule IN THE TABLE
   (`ДОВЕРЕННЫХ 1 (rewrite)`, `0 (—)`), while the two-sided invariant `trusted > 0` <=> the rule is
   NAMED makes the check NON-VACUOUS: a broken parser instantly turns the gate red (`rc=1`). A 10th
   meta-test branch was added; MEASURED `smtlib-proof selftest: ошибок 0`. The next step (NOT done):
   if the 1 and 5+5 trusted steps on non-bitwise tasks are trivial `rewrite`/`monotonicity` forms,
   the `trusted: 0` share there can be driven to 100 %.

**Closed in THIS session (verification of all capabilities):**

1. **`make showcase-live-all` — every row of `docs/CAPABILITY_MATRIX.md` is now
   EXECUTED, not read.** Before this, the live showcase covered 7 of 42 matrix
   rows: a reader could verify 7 capabilities and had to take the other 35 on
   trust from prose. Measured 2026-10-28: **32 rows, 0 failures, 119 s total,
   slowest row 24.5 s.** Each row carries its external oracle and what it does
   NOT prove. The two long rows (full tree scan ~20 min, cross-architecture
   ~5 min) run only under `showcase-live-all-full`, and their commands are
   PRINTED even when skipped — nothing is hidden behind a flag.
2. **Four defects were found BY building that coverage** (they were invisible
   while the rows lived only as prose): #395 the showcase buffered its output
   (0 bytes in 87 s when redirected — a log reader cannot tell "running" from
   "hung"); #396 `quixbugs-replay` read the dataset from `/tmp` only, so after
   any cleanup the gate silently skipped (cache moved to `~/.cache/kern/repos`);
   #397 `make bridge` truncated its OWN summary line with `head -40`, so the
   Truth Gate verdict never appeared; #397.4 a wrong marker in my own showcase
   row (`false_equivalent` belongs to a different gate) made the row fail while
   the target worked.

What is deliberately NOT done (not a defect, a boundary):

- `claims-audit` is in the full contour, not in `ci-fast` — so a bare number in a
  file listed in `SURFACES` can drift until the full run (defect #394.4).
- KERN is not a scanner: it does not find bugs in foreign repositories on its own.

## Closed in the last session (with the evidence for each)

1. **Drifting timing numbers no longer read as constants.** The observed RANGE is
   written next to each snapshot in `docs/METRICS.md` §159/§163 and
   `docs/CAPABILITY_MATRIX.md`, and the stable claim is the THRESHOLD
   (0.2 s; `CT < 3.0`; `EE >= 10.0`).
2. **Two foreign proofs are now reproducible from the repository** (defect #393):
   `docs/evidence/example_why_kern/lcm_numerator.c` -> `[BV] [FAIL]` with a
   counterexample, and `docs/evidence/thealgorithms_rust/binom_step.rs` ->
   `[FAIL] binom_step: ПЕРЕПОЛНЕНИЕ типа u64`. Each has a GUARDED twin that must
   be PROVEN, so the refutation is not vacuous. Gate: `make foreign-verdicts-check`.
3. **`docs/TEN_PROOFS.md` and this file are linked** from both READMEs.
4. **`make showcase-live` states its Zig requirement FIRST** (defect #392):
   `tools/showcase_live.py` runs a preflight printing the exact version and the fix
   BEFORE the seven rows, so a missing Zig 0.17 no longer looks like a defect in the
   project. Measured: without Zig 0.17 the warning is the first line; with it the
   showcase is 7 rows / 0 failures.

5. **The C-like `--xray` skip histogram is MEASURED (defects #400, #401).** The
   summary used to claim "skipped N with explicit reasons" while printing NONE;
   reasons are now recorded, normalised into structural keys, printed, and the sum
   is checked against the counter. Measured: `cmark-gfm/src` 232 skips, 
   `toolkit/packages` 400 — sums match. Gate `tools/xray_skip_reasons_check.py`
   (called from `xray-check`), case `xray-skip-reasons`.
6. **Four FALSE `[DEAD BRANCH]` on real `cmark-gfm/src/utf8.c` removed (#401).**
   `if_derived` accumulated `(not cond)` for every exited block regardless of
   branch, so mutually exclusive branches contradicted each other (`str1 >= 160`
   AND `str1 < 160`) and the path became UNSAT. `_clike_conds_at` is nesting-aware
   now; `if_derived` is gone. Findings 4 -> 0 with coverage unchanged (76/308),
   while a genuinely dead condition is STILL found. Case `xray-nested-branch`.

## Process rules that repeatedly saved this project

1. **Verify every published number and command against the code**, not against a
   summary. Four of ten externally drafted "proofs" did not match the repository.
2. **Never batch an edit with a run of the thing being edited** — the two raced
   three times in one session and produced fake `IndentationError` / stale reads.
3. **Write large new files atomically** (`cat > file <<'EOF'` or one editor call).
   A series of `insert_line` calls into a growing file tore functions in half.
4. **`zig` in `PATH` may be the pip package `ziglang` 0.13** (it lives in
   `.venv/bin` on purpose, for `portable-bench`). Put the real Zig first, or the
   build fails with an error that blames our own `build.zig`.
5. **A new file carrying `fact:` anchors must be added to `SURFACES`** — the
   orphan-anchor guard refuses it otherwise (defect #246).
6. **A new CHECK target needs a `canfail` case and a `CASE_TARGET` entry**, and a
   new case needs the file it patches in `FAULTABLE`.
7. **Automation fixes the list of links you enumerated; only the full contour proves
   that the list is complete** (measured 2026-12-07, defects #688 → #690). `make
   artifacts` chained three generators; the real artifact set was five (`evidence-index`
   and `matrix` were missing) and the ORDER was wrong (`contract` reads
   `docs/evidence/`, so `evidence-index` must run **before** it). The gap surfaced only
   as `FULL_RC=1` with four failures from one root. Consequence: **every generated
   link belongs in `artifacts` AND in `artifacts-check`, and the topological order is
   `sync → evidence-index → matrix → contract → transfer`.**
8. **A prediction made from the shape of the code must be re-measured on the real
   file before the patch is written** (measured 2026-12-07, defect #685). I predicted
   `stb_image.h` 4 → 0; the file said 4 → 3, because `stbi__resample_row_hv_2` is only
   called **through a function pointer** (no caller domain is provable in the
   translation unit, ever), and the fourth finding was a `DEAD BRANCH`, not arithmetic.
   A promise of "zero findings" that rests on an assumed call shape is a false claim.
9. **Admit a fix only as an INTERSECTION with a proved subset.** Narrowing a domain is
   sound for the value set, but **not for the checks**: raising the lower bound of `b`
   in `a - b` lowers the minimum of the difference and can reveal a *true* underflow.
   So every such patch is accepted only after old-vs-new runs on the same files
   (`git worktree add` at HEAD) show **no new findings**.
10. **`make artifacts` must run AFTER the commit, not before** (measured 2026-12-07,
    defect #722; cost one red CI on `19ebe24b`). The scorecard's `code_hash` is computed
    over the **tracked** file set, so any commit that ADDS files makes a previously
    generated scorecard stale the moment it lands: locally `scorecard-check` was green
    before the commit (the new examples were still untracked and therefore invisible to
    the hash) and red right after it. The working order is: **code commit → `make
    artifacts` → artifact commit**. Same trap as #690 (an incomplete pipeline) and #694
    (a check that measures the environment instead of the invariant).

## The next step: `trusted: 0` on the non-bitvector tasks

**STATUS: steps 1 and 2 are DONE** (`#431`). A dump of S-expressions (`KERN_DEBUG_TRUSTED`)
named THREE rules that held the residue on the non-bitvector tasks:

| Task | Rule | Status |
|:--|:--|:--|
| `2PhLockVParam_RC-07` | `rewrite` — absorption `and(false, X) = false` | ✅ FIXED (TRUSTED 1 → 0) |
| `storeinv…00002_001.cvc` | `commutativity` — equality symmetry | ✅ FIXED (5 → 4) |
| same | `lemma` x2, `monotonicity` x2 | ✅ **FIXED (4 -> 0)** — MEASURED 2026-11-24, see below |

**The number of tasks with `trusted == 0` became 4 of 7.**

**MEASURED (2026-11-24): the table above was STALE.** Both valid `QF_AX` tasks already
report `trusted: 0`, so this debt needs no work — the `#431` fixes plus the McCarthy axiom
checks closed it:

```bash
KERN_DEBUG_TRUSTED=1 PATH="$PWD/.venv/bin:$PATH" \
  ./zig-out/bin/kernc prove ~/.cache/kern/smtlib4/QF_AX/storeinv_t1_np_nf_ai_00002_001.cvc.smt2
# [PROOF VERIFIED] steps: 78  | premises bound: 2/8  | trusted: 0 | holes: 0

KERN_DEBUG_TRUSTED=1 PATH="$PWD/.venv/bin:$PATH" \
  ./zig-out/bin/kernc prove ~/.cache/kern/smtlib4/QF_AX/storeinv_t1_np_sf_ai_00002_001.cvc.smt2
# [PROOF VERIFIED] steps: 125 | premises bound: 10/20 | trusted: 0 | holes: 0
```

The two `storeinv_invalid_*` files print no proof line: they are invalid instances, and that
is the correct outcome, not a skip. The only `trusted > 0` left is `QF_BV/add_three.4_bit`
(2970) — research work, and flattening it was MEASURED WORSE, so it must not be attempted.

### For `QF_BV/add_three.4_bit` (2970 trusted) — fix the BRANCH LOGIC, not flattening

A dump of the premises of the first trusted step (`[dbg-ur-unver]`) showed that the step
is **CORRECT** (from `(C or k!220)` and `(not k!220)` exactly `C` follows), while the
cause of the refusal is a **NESTED `or`** in the clause: `remaining` = 1 literal
`(or A B C)` versus 3 in the conclusion. **THE FLATTENING ATTEMPT (associativity of
`or`) WAS REVERTED BY MEASUREMENT**: TRUSTED `2970 → 3408` (worse). So the existing
branches (partial resolution / De Morgan / case splitting) handle this shape BETTER —
they are what must be reworked.

**What must NOT be claimed:** that the `trusted > 0` residue in `QF_BV` is explained
by missing BV rules — NOT CONFIRMED by the dump (defect #430).

### MEASURED 2026-12-08: 645 → 401 → 211 on `add_three.4_bit` (#743, #744)

Baseline re-measured on the current tree: **645 trusted** (not 2970 — it had already improved),
split as **280 `lemma` + 244 `def-axiom` + 121 `rewrite`**. Two sound fixes, each measured:

* **#743 — `collectBoolVars` collected the list HEAD.** The walk `for (s.items) |it| …` included
  the operator atom, so `or`/`not`/`=` were pushed as "boolean variables" and ATE the
  `MAX_BOOL_VARS` budget; the real `k!NNN` atoms were never sampled, `evalBoolSubst` returned
  `null`, and a genuine tautology was marked trusted. Fix: skip the head (it is an operator, never
  a variable) and raise the cap 6 → 12 (measured: median 8, max 12 atoms per clause; 2^12
  substitutions is cheap). **Effect: the whole `def-axiom` class verified, 244 → 0; trusted 645 → 401.**
  Cross-check before patching: the dumped clause was verified by brute force in Python —
  6 atoms, **0** refuting assignments, i.e. a real tautology the checker had been missing.
* **#744 — `lemma` without hypotheses.** `verifyLemma` implements RAA and honestly refuses when
  `hyps.len == 0`, but in `QF_BV` a `lemma` step is also a bit-blasting definition clause: if the
  conclusion is a TAUTOLOGY it needs no premise at all. Added `verifyLemmaTaut` (reuses
  `isTautologyClause` + `isBoolTautology`). **Effect: trusted 401 → 211.**

Regression: `zig build test-next` → `RC=0`. The residue left is `rewrite` (~121) — next target.

### MEASURED 2026-12-08: `add_three.4_bit` reached `trusted: 0` — and the can-fail case went VACUOUS (#751)

The success of #743–#750 has a price, and the harness charged it honestly. `CAN-FAIL`
reported `[FAIL] smtlib-proof-partial … ВАКУУМНА: поломка внесена, а цель осталась ЗЕЛЁНОЙ (rc=0)`
with `ИТОГ: не-вакуумных 0 | ВАКУУМНЫХ 1`. Reading the case (`case_smtlib_proof_partial_label`)
shows why: it deleted `and pv.trusted_steps == 0` from the VERIFIED branch and relied on the
target having trusted steps. Measured state of the fixed QF_BV bank
(`KERN_SMTLIB4_ONLY=QF_BV python3 tools/smtlib_proof_check.py`):

| file | steps | trusted | first rule | under the case's 180 s cap |
|:--|--:|--:|:--|:--|
| `add_three.4_bit.smt2` | — | **0** | — | **TIMEOUT** |
| `add_three.8_bit.smt2` | 21916 | **18998** | `def-axiom` | checked |

Two measurements that a guess would have gotten wrong:

1. **Re-targeting the sabotage at the `[PROOF PARTIAL]` label does NOT work** (tried, measured):
   for `add_three.8_bit` `checksPass()` is **false** (premises 0/424), so NEITHER labelled branch
   is printed at all — there was nothing to rename and the gate stayed green. A sabotage that
   silently has nothing to bite looks exactly like a vacuous case.
2. **`add_three.4_bit` TIMED OUT at 180 s in that run** — while the unlimited run finished it with
   `trusted: 0`. Attribution is **NOT** established: three heavy processes (can-fail worktree
   build, the local `smtlib-proof-check`, zig build) were sharing the cores. What must be
   measured in a clean single-process run before any claim: wall time and trusted count of the
   4-bit instance. If it really crossed 180 s, the bit-slicing of #750 made the path slower, and
   that is a performance defect to fix, not to explain away.

**РАЗБОР ДОВЕДЁН ДО КОНЦА (2026-12-08). Гейт НЕ слеп — вакуумным был кейс.**

Что измерено, в порядке снятия гипотез:

1. `~/.cache/kern/smtlib4/QF_BV/add_three.8_bit.smt2` **остаётся на диске** — кэш
   (`XDG_CACHE_HOME/.../kern/smtlib4`) переживает прогон, вопреки первой записи этой
   сессии. Значит офлайн-воспроизведение возможно.
2. Инъекция метки `[PROOF VERIFIED]` в сводку `[ПРУФ-ЧЕКЕР]` **видна парсеру**:
   `"[PROOF VERIFIED]" in out` (строка 284) и `ДОВЕРЕННЫХ 18998 | прочих 429 | дыр 0`
   (строка 291) → правило #371 обязано сработать.
3. **Подмена источника вывода доказала, что правило живое.** Пока `KERNC` был жёстко
   прибит к `zig-out/bin/kernc`, гейт нельзя было прогнать на заведомо лживом выводе.
   После добавления `KERN_KERNC` (дефект #753) прогон на **одном** файле даёт
   `RC=1` и ровно `[FAIL] QF_BV/add_three.8_bit.smt2: [PROOF VERIFIED] при
   ДОВЕРЕННЫХ 18998 — метка подтверждения при непроверенных шагах (класс #371)`
   **за секунды вместо 4 минут и 10 ГБ.**
4. **OOM 10.6 ГБ — факт ядра, но атрибуция ОТКРЫТА (дефект #752):**
   `Out of memory: Killed process (kernc) total-vm:32605740kB, anon-rss:10667920kB`
   наблюдался 21:53 в прогоне ВОРОТ. В режиме `prove` он **не воспроизводится**:
   4-битный даёт 503 МБ, 8-битный — 2.0–5.0 ГБ (см. таблицу ниже). Значит виновен
   скорее режим обхода банка (`kernc smtlib`, один процесс на весь каталог, потолка
   нет), но мой зонд этого режима ничего не решил — **утверждать нельзя**.
5. **Вакуумность кейса объяснена полностью:** он снимал `` `and pv.trusted_steps == 0` ``
   с ветки, которая (а) для 8-битного не достигается — `checksPass() == false`,
   посылок 0/424; (б) для 4-битного не достигается никогда — прогон убит OOM.
   Патч компилировался и применялся, но печатать было нечего.

**Исправление (в дереве):** кейс `smtlib-proof-partial` ломает САМО условие печати
(`if (pv.proof_concludes_false)`), то есть ветвь достижима, и работает на минимальном
стенде из одного 8-битного файла (`tools/bench_min.py`, флаг `--dir` ворот) — 47 с,
без OOM-соседа. Достижимость проверяется живым прогоном (`[PROOF VERIFIED] ...
trusted: 18998 | holes: 0`), а не рассуждением.

**Что НЕ доказано и не заявляется:** что 8-битный OOM объясняется именно #750;
что 4-битный уложится в 180 с на чистой однопроцессной машине (он не уложился — он
умер по памяти); что 18998 `def-axiom` недостижимы — клаузы 8-битного крупнее
12 атомов, а #743 закрывал именно порог `MAX_BOOL_VARS`.

**ИЗМЕРЕНО (итог, прогнан сам кейс):** `python3 tools/canfail.py --only smtlib-proof-partial`
→ `ИТОГ: не-вакуумных 1 | ВАКУУМНЫХ 0 | ГРЯЗНЫХ 0 | ЛОЖНЫХ СРАБАТЫВАНИЙ ХАРНЕССА 0 |
ОШИБОК КЕЙСОВ 0`, `RC=0`, и после отката дерево чистое. Прежний красный CI
(`не-вакуумных 66 | ВАКУУМНЫХ 1`) объяснялся именно этим кейсом.

**ДЕФЕКТ #754 (найден собственной правкой, закрыт там же):** харнесс считает успехом
ЛЮБОЙ `rc != 0`. Поскольку первым шагом команды стал сборщик стенда, недоступный банк
(холодный кэш/нет сети, `rc=2`) обрывал цепочку ДО ворот — кейс зачитывался как
«покраснел», не проверив ничего. Теперь команда fail-closed: стенд не собрался →
`rc=0` + громкий `[SKIP] стенд не собран — кейс НЕ проверен`, то есть кейс объявляется
ВАКУУМНЫМ, а не успешным. ИЗМЕРЕНО на несобираемом стенде: `rc=0` и строка SKIP.

**ИЗМЕРЕНО 2026-12-08 (пик RSS, инструмент `tools/rss_probe.py`; `/usr/bin/time` в системе
ОТСУТСТВУЕТ, поэтому пик снят через `getrusage(RUSAGE_CHILDREN).ru_maxrss`):**

| экземпляр | режим | потолок VM | время | пик RSS | доверенных (1-е правило) |
|:--|:--|--:|--:|--:|:--|
| `add_three.8_bit` | `prove` | — | 61.4 с | **4992 МБ** | 18998 (`def-axiom`) |
| `add_three.8_bit` | `prove` | 8192 МБ | 38.4 с | **2045 МБ** | 19443 (`def-axiom`) |
| `add_three.4_bit` | `prove` | — | **>300 с (таймаут)** | 503 МБ | — |
| `add_three.4_bit` | `prove` | 3072 МБ | 37.1 с | 421 МБ | 5067 (`unit-resolution`) |

ЧЕТЫРЕ ВЫВОДА, КАЖДЫЙ — ИЗ СТРОКИ ТАБЛИЦЫ, А НЕ ИЗ ГОЛОВЫ:

1. **Память НЕ является проблемой 4-битного.** Он дошёл до таймаута 300 с при RSS **503 МБ**.
   Прежняя запись «4-битный упирается в память» — неверна; верна старая догадка про ВРЕМЯ
   (в кейсе стоял лимит 180 с, и он действительно не укладывается).
2. **Потолок памяти семантически НЕ нейтрален.** Тот же 8-битный файл под потолком 8192 МБ
   дал ДРУГОЕ доказательство: `19443` доверенных шага против `18998` и пик 2045 МБ против
   4992 МБ. Поэтому вводить потолок молчаливым дефолтом в воротах НЕЛЬЗЯ: он меняет то, что
   измеряется, и «зелёный» после него — не тот же самый зелёный. Потолок допустим только
   явным флагом и с записью в отчёт.
3. **Пик «здорового» файла — 4992 МБ БЕЗ потолка (воспроизведено дважды) и 2045 МБ под
   потолком.** То есть 2.0–5.0 ГБ — это НЕ шум между прогонами, а разница между двумя
   режимами (см. пункт 2). Для CI-раннера на 7 ГБ 5 ГБ на один файл — реальный риск, и он
   НЕ снят: два файла подряд в одном процессе обхода банка — это худший случай, который
   ИЗМЕРЕН отдельно (см. ниже: банк доказательств не строит и стоит 1 с / единицы МБ).
4. **OOM 10.6 ГБ НЕ воспроизведён в режиме `prove`.** Зонд режима банка (`kernc smtlib`,
   тот, что вызывает `run_bank` с таймаутом 3600 с и БЕЗ потолка) на минимальном каталоге
   отработал за 0.0 с и ничего не решил, поэтому он ничего и не опроверг. **Атрибуция
   остаётся ОТКРЫТОЙ**; гипотеза про «все 2^N подстановок» из #750 — по-прежнему гипотеза.

**ИСПРАВЛЕНИЕ ПРЕЖНЕЙ ЗАПИСИ (важно):** утверждение «4-битный доведён до `trusted: 0`
(#743–#750)» этим замером **не подтверждено**: измеренные значения — 5067 (`unit-resolution`)
и 18998/19443 (`def-axiom`). Либо изменился бинарь, либо прежний замер относился к другому
режиму (`check-proof`), либо это была ошибка. Цитировать `trusted: 0` до перепроверки нельзя.

**ИЗМЕРЕНО 2026-12-08 (продолжение): режим банка OOM НЕ объясняет.**
Гипотеза «два 8-битных файла подряд в одном процессе `kernc smtlib` дают 5+5 ≈ 10.6 ГБ»
проверена напрямую и **опровергнута**: на настоящих копиях (не симлинках — см. #755)
`kernc smtlib` даёт `файлов всего: 2, проверено 2, совпало 2 (100%)` за **1 секунду** при
RSS в единицы мегабайт. Причина проста: режим банка только сверяет `:status` (решениe
быстрое), а тяжёлая часть — ПОСТРОЕНИЕ И ПРОВЕРКА доказательства в `prove` (38–61 с,
2.0–5.0 ГБ). Значит удержание памяти между задачами банка ни при чём, и лечить там нечего.

Остаётся единственный кандидат, который ещё не измерен по-настоящему: **разброс памяти
одного прогона `prove`**. Пик «одного и того же» 8-битного файла уже гуляет 2.0–5.0 ГБ;
прогон, который ушёл в 10.6 ГБ, надо ловить серией (N повторов, пик каждого). Пока серии
нет — **атрибуция #752 ОТКРЫТА**, и «2^N подстановок из #750» остаётся гипотезой.

**УТОЧНЕНИЕ по «разбросу» (2 независимых прогона, не один):** без потолка 8-битный дал
`peak_rss = 4992 МБ` ДВАЖДЫ (61.4 с и 50.6 с) — то есть память при фиксированном пути
ДЕТЕРМИНИРОВАНА, а меняется только время. «2.0–5.0 ГБ разброса» — это разница между
прогоном БЕЗ потолка и прогоном ПОД потолком 8192 МБ (2045 МБ, другое доказательство),
а не шум. Поэтому серия повторов для 8-битного больше не нужна: она подтвердит те же
4992 МБ. Открытым остаётся ровно один вопрос — в КАКОМ состоянии/режиме один прогон ушёл
в 10.6 ГБ; из непроверенного остаётся лишь взаимодействие с параллельной нагрузкой
(в 21:53 рядом шли `zig build` и второй прогон ворот).

**ДЕФЕКТ #755 (найден этим опытом, исправлен):** `kernc smtlib` НЕ видит символических
ссылок: каталог из симлинков даёт `файлов всего: 0` и `rc=0`, то есть «зелено и пусто».
Мой `tools/bench_min.py` создавал именно симлинки — банковская половина ворот в кейсе
смотрела в пустой каталог, а учёт при этом СХОДИЛСЯ (0 == 0). Теперь копия — дефолт,
симлинк — явный `--symlink` с предупреждением в справке.


**ЧЕГО В СИСТЕМЕ НЕТ (проверено):** `heaptrack`, `valgrind`, `perf` — отсутствуют, поэтому
МЕСТО взрыва аллокаций этим замером не найдено, названа только ВЕЛИЧИНА и момент смерти.
`systemd-run --user` работает (cgroups v2), им можно мерить `memory.peak` без своих счётчиков.

**ИЗМЕРЕНО 2026-12-08 (телеметрия фаз, `KERN_PROVE_TIMING=1` в `kernc prove`):**

| экземпляр | Z3: решение+вывод | разбор контракта | **наш `verifyProofKindSmt`** | вывод |
|:--|--:|--:|--:|--:|
| `add_three.8_bit` | **220 мс** | 49 мс | **46 741 мс** | 1 342 318 Б |
| `add_three.4_bit` | **58 мс** | 8 мс | **>120 000 мс (убит по таймауту)** | 425 205 Б |

Три вывода, каждый — из строки таблицы:

1. **Z3 не при чём.** Решение + построение вывода — 58 и 220 мс. Гипотеза «медленный Z3 /
   тяжёлый `get-proof`» опровергнута. (Мой первый фальстарт с этим выводом был из-за
   НЕПЕРЕСОБРАННОГО бинарника: `zig build | tail` даёт код `tail`, а не сборки. Теперь сборка
   проверяется маркером: `strings zig-out/bin/kernc | grep -c KERN_PROVE_TIMING` → 1.)
2. **Всё время в НАШЕМ чекере:** 46.7 с из ~47 с на 8-битной — 99.4 %.
3. **Дело не в объёме, а в ТИПЕ шагов.** У 4-битной шагов МЕНЬШЕ (вывод 425 КБ против 1.34 МБ),
   но она не укладывается в 120 с. Первое непроверенное правило у 4-битной —
   **`unit-resolution` (5067 шт.)**, у 8-битной — **`def-axiom` (18998)**. Значит дорогая ветка —
   проверка `unit-resolution`, а не размер вывода и не число шагов.

**ИЗМЕРЕНО 2026-12-08 (счётчики `unit-resolution`, `KERN_PROVE_TIMING=1`, `add_three.8_bit`):**

```
[T-ur] шагов 15831 | посылок 18909 | литералов 4409 | сравнений с юнитами 4551 |
       сравнений клауз 7402 | комбинаций 0 | худший шаг 76 сравнений |
       expand вызовов 59 556 | узлов скопировано 19 562 591
```

ЭТО ОПРОВЕРГАЕТ ГИПОТЕЗУ О КВАДРАТИЧНЫХ СРАВНЕНИЯХ (мою и заказчика): сравнений
всего ~12 тыс. при 53–69 с работы, худший шаг — 76 сравнений. Дорого стоит другое:
**`expand` вызван 59 556 раз и скопировал 19.5 МЛН узлов** — это и есть наблюдаемые
5 ГБ RSS и десятки секунд. `resolvePremise` не виноват: он хеш-таблица
(`c.stepexpr.get`), а не линейный поиск.

**СЛЕДУЮЩИЙ ШАГ (единственный обоснованный замером):** убрать повторное копирование в
`expand` — кэш по идентичности узла (одни и те же посылки раскрываются многократно) или
быстрый путь «в терме нет сокращений/локальных определений → вернуть как есть».
Инвариант приёмки: `proof_steps == 21916` и `trusted_steps == 18998` на 8-битной
(и `trusted == 5067` на 4-битной) — ни шагом больше, ни шагом меньше.

**ОГРАНИЧЕНИЕ ЗАМЕРА (названо):** для 4-битной счётчики не печатаются, потому что
печать стоит в КОНЦЕ проверки, а 4-битная до конца не доходит (>120 с). Чтобы её
измерить, нужен снимок счётчиков по таймеру/сигналу, а не в конце.






## Parity C ↔ Rust — ЗАКРЫТО 2026-12-08 (#740, #741)

Both notes come from the same external run and both are the *same* lesson the C path has
already learned — the Rust path just has not received it yet:

1. **Float parameters must leave the `CRASH PATH` obligation.** `smootherstep`'s
   `attack: f64` was accused of "division by zero", but `f64 / 0.0` is `inf`/`NaN`, not a
   panic. This is exactly #667 for C (`(double)a / b`), only keyed on Rust type
   annotations (`: f32` / `: f64`). Filtering float-typed parameters out of the *integer*
   crash obligation removes a whole class of Rust UI/graphics noise.
   **Measured:** `packages/cli-rs/crates/tui/src/tabs/pulse.rs::smootherstep` — vacuous
   (all four call sites pass 0.1 … 450.0, and floats do not trap).
2. **`CALLER-CONST` (#683) / `CALLER-DOMAIN` (#684) need the Rust analogue of `static`.**
   In Rust a module-private `fn` (no `pub`) is the exact equivalent of C's `static` inside
   a translation unit, so a parameter that receives only literals at every call site should
   already be narrowed. **Measured:** `packages/cli-rs/crates/tui/src/plugins/diffs/viewer.rs::scroll_page`
   — all four call sites pass `divisor` = 1 or 2, yet `/ divisor` was accused
   ("division by zero"), i.e. the Rust path did not narrow by callers.

Neither was a bug in `opencode`; both were missing rules in KERN. Not sent upstream.

**DONE 2026-12-08.** Both notes implemented and locked with two-sided fixtures:

* **#740 (float / phantom).** The root was not the float filter (#472 worked) but the
  EXTRACTOR: the C-like branch took a MULTIPLICATION line
  `peak * smootherstep(clamp(progress / attack))` for a declaration and created a
  PHANTOM "function `smootherstep`" with a foreign body; its "signature" contains no
  `f64`, so #472 never fired. For `.rs` only `fn` is accepted now.
  **Measured** (`packages/cli-rs/crates/tui/src/tabs/pulse.rs`): 30 "functions", 3 checked,
  1 false `CRASH PATH` → 29 functions, 2 checked, **0 findings**.
  Lock: `tests/fixtures/precision_clean/rust_multiply_call.rs` (exactly 2 functions,
  0 findings) + part 1a-quinquies in `tools/xray_precision_check.py`.
* **#741 (`CALLER-CONST` for a private `fn`).** Three defects inside `_callsite_consts`:
  (a) `pat_def` matched the FIRST mention of the name — usually a CALL `self.scroll_page(...)`;
  (b) Rust parameter names were taken as the "last token", i.e. the TYPE (`i32`);
  (c) calls placed BEFORE the definition were ignored, while inside an `impl` the order is free.
  **Measured** (`plugins/diffs/viewer.rs::scroll_page`, 4 call sites pass `divisor` = 1|2):
  `_callsite_consts -> {'direction': {1,-1}, 'divisor': {1,2}}` and the finding carries
  `[LATENT / CALLER-CONST: direction, divisor]` — policy #616 (latent UB in a private helper
  is not reported as publicly reachable) is honoured.

## What must NOT be claimed

- KERN is not a scanner: it does not find bugs in other people's repositories on
  its own (measured: 0 of 715 functions of foreign repos fall into the subset).
- `[BOUNDS] … length NOT known` is a candidate, not an accusation.
- SKIP / "outside the subset" is never a proof of correctness.
- The ReDoS and non-interference oracles are **measurements with thresholds**, not
  deterministic proofs.
