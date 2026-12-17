# All 10 KERN capabilities: live examples and verbatim output

> This document is **generated** by `tools/run_all_10_capabilities_demo.py`:
> every section is a command that was really executed, with its real output.
> Nothing is written by hand, so the document cannot drift from the code.

> **Quoted tool output is kept verbatim.** KERN prints its verdicts in Russian,
> so the `Real output:` blocks below are quoted as-is; the prose is English.

Run: `make demo-all`

> Facts (synced by `make sync`): core <!-- fact:core_tests -->636 · next <!-- fact:next_tests -->53 · catalog <!-- fact:catalog -->672 · CHECK <!-- fact:check_targets -->230 · cases <!-- fact:canfail_cases -->277 · anchors <!-- fact:anchors -->230 · registry <!-- fact:registry_targets -->321 · META <!-- fact:meta_targets -->68 · Lean <!-- fact:lean_theorems -->147 · QuixBugs <!-- fact:quixbugs.smt -->6/40 SMT + <!-- fact:quixbugs.differential -->40/40 diff.

## 1-2. Overflow and division by zero: KERN verdict + real compilers

**Why.** KERN checks a function over the whole type domain, not on three samples. Then the counterexamples are replayed by REAL toolchains: python3, gcc -fsanitize=undefined, rustc -C overflow-checks=on, zig run.

**Command.**
```bash
make anti-self-deception-check
```

**Real output:**
```text
=== A. ground truth: KERN's counterexamples vs native toolchains ===
  python  {'x': -1, 'result': -1} -> AssertionError (rc=1)
  c       b=0 -> UBSan division by zero (rc=1)
  rust    a=2147483647, b=1 -> panic overflow (rc=101)
  zig     b=0 -> panic division by zero (rc=-6)
=== B. mutation kill: every T file must flip to F ===
  py_abs_ok.py: 'return x' -> 'return -x'  T -> F {'x': 1, 'result': -1}
  py_clamp_ok.py: 'return lo' -> 'return lo - 1'  T -> F {'lo': 0, 'hi': 0, 'result': -1, 'x': -2}
  zig_clean.zig: 'return a + b;' -> 'return a - b;'  T -> F {'b': -1, 'result': 1, 'a': 0}
  c_clean.c: 'return a + b;' -> 'return a - b;'  T -> F {'b': -1, 'result': 1, 'a': 0}
  rust_clean.rs: 'return a + b;' -> 'return a - b;'  T -> F {'b': -1, 'result': 1, 'a': 0}

GROUND TRUTH 4/4 · MUTATION KILL 5/5
ANTI-SELF-DECEPTION PASSED
```

## 3. Diagnosis: which input rule is missing

**Why.** When a function is refuted, KERN searches for the missing precondition, re-verifies every hypothesis with a second Z3 run and NEVER edits the file.

**Command.**
```bash
python3 tools/kern_contracts.py explain --hypotheses audits/codecheck/py_abs_bad.py
```

**Real output:**
```text
==========================================================================
KERN: объяснение — гипотезы для `requires` (Ф6.3)
==========================================================================
  функция: absolute (стр. 8)
  requires: x >= -1000 and x <= 1000
  ensures:  result >= 0 and (result == x or result == -x)
  контрпример: x = -1000, result = -1000

  ГИПОТЕЗА, не доказательство. Файл не изменён.

  [1] requires += `x >= 0`   (самодостаточна)
      отсекает: x = -1000, result = -1000
      НЕ отсекает: — (доказывает и без исходного requires)
  [2] requires += `x > 0`   (самодостаточна)
      отсекает: x = -1000, result = -1000
      НЕ отсекает: — (доказывает и без исходного requires)

  HYPOTHESIS, not a proof. File not modified.
```

## 4. Contract lock: catches a live model rewriting the spec

**Why.** Every @kern:requires/ensures is sealed with a hash. In a live experiment DeepSeek and GLM, given an UNSATISFIABLE contract, narrowed requires (leaving ensures alone) - the lock blocks exactly that. Below: the check on the current tree.

**Command.**
```bash
make contracts-lock-check
```

**Real output:**
```text
[OK] R1 нетронутые файлы -> rc=0 (без ложной тревоги)
[OK] R2 все аннотации стёрты в файле -> rc=2 «ВСЕ КОНТРАКТЫ СТЁРТЫ»
[OK] R3 файл удалён -> rc=2 «ФАЙЛ УДАЛЁН»
[OK] R5 точечная проверка одного файла -> rc=0 (другие файлы замка не «стёрты»)
[OK] R4 частичное удаление -> rc=2 «контракт УДАЛЁН»
[OK] замок контрактов: стирание, удаление и точечная проверка (5/5)
  [i] #731: сторож УМЕЕТ падать на стёртых контрактах (самотест выше)
[OK] замок контрактов цел: ни один запечатанный контракт не изменён
  [OK] покрытие замка: 28 файлов с аннотациями
```

## 5. Refactoring equivalence: what a model broke and what it did not

**Why.** Two versions of a function are compared without contracts. EQUIVALENT is reported ONLY when the in-house proof checker accepted the derivation (QueryKind.equivalence).

**Command.**
```bash
python3 tools/kern_contracts.py --diff-equiv clamp_orig.py clamp_opencode_deepseek-v4.1-flash-free.py
```

**Real output:**
```text
[DIVERGED] clamp_int: РЕФАКТОРИНГ ИЗМЕНИЛ ПОВЕДЕНИЕ
         [КОНТРПРИМЕР] _arg0 = 0, res_new = -1, res_old = 0, _arg2 = -1, _arg1 = 0
--------------------------------------------------------------------------
ИТОГО: эквивалентных 0 | эквивалентных без пруф-чекера 0 | разошедшихся 1 | недоказуемых 0 | ошибок инструмента 0 | всего 1
```

## 6. Bug hunter with no contracts at all

**Why.** It reads argument types (including standard Python annotations) and builds up to 250 hostile inputs per function: empty lists, strings, boundaries. On QuixBugs it catches 40/40 bugs by live execution.

**Command.**
```bash
python3 tools/trace_explorer.py <датасет>
```

**Real output:**
```text
(клон boltons не найден)
```

## 7. [VACUOUS] conditions and hard / [advisory] classes

**Why.** `x > 10 and x < 5` is unsatisfiable: a plain test would say 'green', KERN honestly marks the vacuum. An [advisory] violation yields T_advisory, which is NEVER added to the proven counter T.

**Command.**
```bash
python3 tools/kern_contracts.py <vacuous.py>  |  examples/contracts_advisory_demo.py
```

**Real output:**
```text
--- вакуумное предусловие ---
==========================================================================
KERN: контракты из комментариев (@kern:requires / @kern:ensures)
==========================================================================
  [VACUOUS] bad: предусловие ПРОТИВОРЕЧИВО (пустой домен) -> B4: N, e = 0
         requires: x > 10 and x < 5
--------------------------------------------------------------------------
ИТОГО: доказано 0 | T_advisory 0 | нарушено 0 (из них безопасность: 0) | НЕ РЕШЕНО 0 | ЛОЖНЫХ ТРЕВОГ 0 | ВАКУУМНЫХ 1 | вне подмножества 0 | всего 1

--- классы контрактов ---
==========================================================================
KERN: контракты из комментариев (@kern:requires / @kern:ensures)
==========================================================================
  [PASS] add_hard: ДОКАЗАНО
         [PROOF VERIFIED] steps: 3 | premises bound: 2/2 | mp: 0 | rewrite (linear): 0 | farkas: 0 | trusted: 0 | holes: 0
  [T_advisory] add_advisory_violated: advisory-обязательство нарушено (не блокирует, но и НЕ доказано)
         [КОНТРПРИМЕР] result = 0, y = 0, x = 1
--------------------------------------------------------------------------
ИТОГО: доказано 1 | T_advisory 1 | нарушено 0 (из них безопасность: 0) | НЕ РЕШЕНО 0 | ЛОЖНЫХ ТРЕВОГ 0 | ВАКУУМНЫХ 0 | вне подмножества 0 | всего 2
```

## 8. Belnap B4 logic, 7 axes, evidence ledger (T + F = B)

**Why.** timeout and nonlinearity are N, not 'a bug' (hence FP = 0). A conflict of T and F gives B. The conformance exam checks 12 sections including add/retract and rejection of negative SCCs.

**Command.**
```bash
make conformance-check
```

**Real output:**
```text
conformance: 97 facts straight from the kernel

[PASS] section  1: Belnap B4 values (twist pairs)
[PASS] section  2: all 16 joinK pairs; join is the lub of <=k
[PASS] section  3: both lattices (<=k, <=t) and conflation
[PASS] section  4: seven state axes and their laws
[PASS] section  5: evidence ledger: add / retract / idempotency / order
[PASS] section  6: provenance: negative recursive SCC rejected
[PASS] section  7: admission gate: certificate binding and QueryKind
[PASS] section  8: KERN-X: one shared fuel counter
[PASS] section  9: cache key: all 13 fields invalidate
[PASS] section 10: broken .kimg through the CLI: fsck / inspect / diff
[PASS] section 11: KERNFS attacks, including no-mmap
[PASS] section 12: determinism: same input twice, same verdict

conformance: 12 sections, 95 checks, 0 failed
CONFORMANCE PASSED
```

## 9. Architecture graph and forbidden negative cycles

**Why.** An exact import graph is built (KERN itself and an external project); SCC analysis rejects negative recursive cycles (NegativeRecursiveCycle).

**Command.**
```bash
kernx graph  |  kernx graph --root <внешний проект>
```

**Real output:**
```text
KERN: модулей 96, рёбер 75
zig-clap: (внешний граф не разобран)
```

## 10. .kimg container, KERNFS, KERN-X and external signature check

**Why.** Any directory (including a cloned foreign repository) is packed into .kimg with a Merkle tree; fsck verifies integrity, inspect prints the manifest, diff finds the changed file. The project signature is checked with a public key.

**Command.**
```bash
kernc pack-dir / fsck / inspect / diff  ·  make verify-attestation
```

**Real output:**
```text
$ make verify-attestation
[OK]   Ed25519-подпись верна (kern-owner.pub)
  [OK]   kid совпадает с ключом (sha256:6da3e85ea5157…)
  [OK]   attests_commit == HEAD~1 (8bc5b4b8c7bc) — двухшаговая схема
  [OK]   dirtyTree = false
  [OK]   kernc-hermetic: sha256 совпал

...
```

