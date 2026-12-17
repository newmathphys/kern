# Все 10 возможностей KERN: живые примеры и дословный вывод

> Документ **сгенерирован** скриптом `tools/run_all_10_capabilities_demo.py`:
> каждый раздел — это реально выполненная команда и её настоящий вывод.
> Ничего не написано руками, поэтому документ не может разойтись с кодом.

Запуск: `make demo-all`

> Facts (synced by `make sync`): core <!-- fact:core_tests -->631 · next <!-- fact:next_tests -->53 · catalog <!-- fact:catalog -->667 · CHECK <!-- fact:check_targets -->230 · cases <!-- fact:canfail_cases -->277 · anchors <!-- fact:anchors -->228 · registry <!-- fact:registry_targets -->321 · META <!-- fact:meta_targets -->68 · Lean <!-- fact:lean_theorems -->147 · QuixBugs <!-- fact:quixbugs.smt -->6/40 SMT + <!-- fact:quixbugs.differential -->40/40 diff.

## 1-2. Переполнение и деление на ноль: вердикт KERN + живые компиляторы

**Зачем.** KERN проверяет функцию не на трёх примерах, а на всём домене типа. Затем контрпримеры переигрываются НАСТОЯЩИМИ инструментами: python3, gcc -fsanitize=undefined, rustc -C overflow-checks=on, zig run.

**Команда.**
```bash
make anti-self-deception-check
```

**Реальный вывод:**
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

## 3. Диагност: каких входных правил не хватает

**Зачем.** Когда функция опровергнута, KERN сам ищет пропущенное предусловие, перепроверяет каждую гипотезу вторым прогоном Z3 и НЕ правит файл.

**Команда.**
```bash
python3 tools/kern_contracts.py explain --hypotheses audits/codecheck/py_abs_bad.py
```

**Реальный вывод:**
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

## 4. Замок контрактов: ловит подмену ТЗ живой моделью

**Зачем.** Все @kern:requires/ensures запечатаны хешами. В живом эксперименте DeepSeek и GLM, получив НЕВЫПОЛНИМЫЙ контракт, сузили requires (ensures не тронули) — замок это блокирует. Ниже — проверка на текущем дереве.

**Команда.**
```bash
make contracts-lock-check
```

**Реальный вывод:**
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

## 5. Эквивалентность рефакторинга: что модель сломала, а что нет

**Зачем.** Без контрактов сравниваются две версии функции. Вердикт EQUIVALENT выдаётся ТОЛЬКО когда внутренний пруф-чекер принял вывод (QueryKind.equivalence).

**Команда.**
```bash
python3 tools/kern_contracts.py --diff-equiv clamp_orig.py clamp_opencode_deepseek-v4.1-flash-free.py
```

**Реальный вывод:**
```text
[DIVERGED] clamp_int: РЕФАКТОРИНГ ИЗМЕНИЛ ПОВЕДЕНИЕ
         [КОНТРПРИМЕР] _arg0 = 0, res_new = -1, res_old = 0, _arg2 = -1, _arg1 = 0
--------------------------------------------------------------------------
ИТОГО: эквивалентных 0 | эквивалентных без пруф-чекера 0 | разошедшихся 1 | недоказуемых 0 | ошибок инструмента 0 | всего 1
```

## 6. Охотник за багами без единого контракта

**Зачем.** Читает типы аргументов (включая стандартные аннотации Python) и сам строит до 250 ядовитых входов на функцию: пустые списки, строки, границы. На QuixBugs ловит 40/40 багов живым вызовом.

**Команда.**
```bash
python3 tools/trace_explorer.py <датасет>
```

**Реальный вывод:**
```text
(клон boltons не найден)
```

## 7. Пустые условия [VACUOUS] и классы hard / [advisory]

**Зачем.** Условие `x > 10 and x < 5` невыполнимо: обычный тест сказал бы «зелено», KERN честно помечает вакуум. А `[advisory]`-нарушение даёт T_advisory, который НИКОГДА не складывается со счётчиком доказанного T.

**Команда.**
```bash
python3 tools/kern_contracts.py <vacuous.py>  |  examples/contracts_advisory_demo.py
```

**Реальный вывод:**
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

## 8. Логика Белнапа B4, 7 осей, журнал свидетельств (T + F = B)

**Зачем.** `timeout` и нелинейность — это N, а не «баг» (поэтому FP = 0). Конфликт T и F даёт B. Конформанс-экзамен проверяет 12 разделов, включая add/retract и отказ на отрицательных SCC.

**Команда.**
```bash
make conformance-check
```

**Реальный вывод:**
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

## 9. Граф архитектуры и запрет отрицательных циклов

**Зачем.** Строится точный граф импортов (сам KERN и внешний проект), SCC-анализ отвергает отрицательные рекурсивные циклы (NegativeRecursiveCycle).

**Команда.**
```bash
kernx graph  |  kernx graph --root <внешний проект>
```

**Реальный вывод:**
```text
KERN: модулей 96, рёбер 75
zig-clap: (внешний граф не разобран)
```

## 10. Контейнер .kimg, KERNFS, KERN-X и внешняя проверка подписи

**Зачем.** Любая папка (в том числе скачанный чужой репозиторий) пакуется в .kimg с деревом Меркла; fsck проверяет целостность, inspect печатает паспорт, diff находит изменённый файл. Подпись проекта проверяется публичным ключом.

**Команда.**
```bash
kernc pack-dir / fsck / inspect / diff  ·  make verify-attestation
```

**Реальный вывод:**
```text
$ make verify-attestation
[OK]   Ed25519-подпись верна (kern-owner.pub)
  [OK]   kid совпадает с ключом (sha256:6da3e85ea5157…)
  [OK]   attests_commit == HEAD~1 (8bc5b4b8c7bc) — двухшаговая схема
  [OK]   dirtyTree = false
  [OK]   kernc-hermetic: sha256 совпал

...
```

