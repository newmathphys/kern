# KERN — the gallery of trophies and proofs

Built automatically by `make trophy-bank` → `tools/trophy_proof_bank.py`. Log: `docs/evidence/trophy_proof_bank.log`, machine-readable: `docs/evidence/trophy_proof_bank.json`. Russian original: [`ГАЛЕРЕЯ_ТРОФЕЕВ_И_ДОКАЗАТЕЛЬСТВ.md`](ГАЛЕРЕЯ_ТРОФЕЕВ_И_ДОКАЗАТЕЛЬСТВ.md).

**Cases: 94** · LIVE 59 · REFUTED 4 · PARTIAL 29 · BOUNDARY 2 · SKIPPED 0 · ABSENT 0

**How to read the statuses** (this is what separates a gallery from advertising):

| Status | Meaning |
|:--|:--|
| LIVE | the external judge was really executed (gcc/ASan, UBSan, kerna, Z3, sqlite3, node) |
| REFUTED | KERN found a violation and produced a counterexample with numbers |
| PARTIAL | a verdict exists but it is **not** `trusted: 0`: no full certificate |
| BOUNDARY | the loop is outside the subset, but the REASON IS NAMED (e.g. `break`) |
| SKIPPED | no `@kern:invariant` — the check did not run |
| ABSENT | the case is not in this slice (no corpus/toolchain) — with a verbatim reason |

## The cases

| # | Echelon | Case | KERN verdict | Judge verdict | Status |
|--:|:--|:--|:--|:--|:--|
| 01 | 1 · memory and arithmetic | prime_sieve.c: `i <= MAX_SIZE` при malloc(MAX_SIZE) | контрпример: i = MAX_SIZE (индекс == размер) | ASan: ==1389995==ERROR: AddressSanitizer: heap-buffer-overflow | LIVE |
| 02 | 1 · memory and arithmetic | prime_sieve.c с законом `i < MAX_SIZE` | ДОКАЗАНО: выхода за границу нет | ASan: падения нет | LIVE |
| 03 | 1 · memory and arithmetic | catalan.c: вызов при n = 0 (скрытое предусловие n >= 1) | закон `n >= 1` не записан -> подсказка о предусловии | UBSan: падения нет | LIVE |
| 04 | 1 · memory and arithmetic | binary_search.c: `(l+r)/2` внутри закона 0<=l<=r | контрпример: l = r = 1073741824 | UBSan: runtime error: signed integer overflow: 1073741824 + 1073741824 cannot be re | LIVE |
| 05 | 1 · memory and arithmetic | binary_search.c: `l+(r-l)/2` при том же законе | ДОКАЗАНО в границах закона | UBSan: чисто | LIVE |
| 06 | 1 · memory and arithmetic | XXH_rotl64: сдвиг при r = 0 (домен 1..63 не записан) | закон домена отсутствует -> подсказка | UBSan: runtime error: shift exponent 64 is too large for 64-bit type 'long un | LIVE |
| 07 | 1 · memory and arithmetic | Rust: binomial_coefficient `n - k` при k > n | вызов вне предусловия | rustc: thread 'main' (1390145) panicked at /tmp/trophy_1zobvglq/t_25257839.rs | LIVE |
| 08 | 1 · memory and arithmetic | Rust: fast_factorial `% p` при p == 0 | вызов вне предусловия | rustc: thread 'main' (1390179) panicked at /tmp/trophy_1zobvglq/t_17983168.rs | LIVE |
| 09 | 1 · memory and arithmetic | Rust: modular_exponential при modulus == 0 | вызов вне предусловия | rustc: thread 'main' (1390214) panicked at /tmp/trophy_1zobvglq/t_67787657.rs | LIVE |
| 10 | 1 · memory and arithmetic | Rust: sha3 pad101 `-m` при isize::MIN | вызов вне предусловия | rustc: thread 'main' (1390250) panicked at /tmp/trophy_1zobvglq/t_12131921.rs | LIVE |
| 11 | 2 · behavioural delta | QuixBugs::bitcount | [DIVERGED] args=(1,) | buggy 0 \| correct 1 | LIVE |
| 12 | 2 · behavioural delta | QuixBugs::gcd | [DIVERGED] args=(6, 4) | buggy None \| correct 2 | LIVE |
| 13 | 2 · behavioural delta | QuixBugs::to_base | [DIVERGED] args=(0, 2) | buggy  \| correct 0 | LIVE |
| 14 | 2 · behavioural delta | QuixBugs::wrap | [DIVERGED] args=(5, 1, 3) | buggy 1 \| correct 3 | LIVE |
| 15 | 2 · behavioural delta | QuixBugs::find_first_in_sorted | [DIVERGED] args=([1, 2, 2, 3], 2) | buggy 2 \| correct 1 | LIVE |
| 16 | 2 · behavioural delta | QuixBugs::get_factors | [DIVERGED] args=(1,) | buggy [] \| correct [1] | LIVE |
| 17 | 2 · behavioural delta | QuixBugs::next_palindrome | [DIVERGED] args=(11,) | buggy 11 \| correct 22 | LIVE |
| 18 | 2 · behavioural delta | QuixBugs::rpn_eval | [DIVERGED] args=(['2', '3', '^'],) | buggy 5 \| correct 8 | LIVE |
| 19 | 2 · behavioural delta | QuixBugs::is_valid_parenthesization | [DIVERGED] args=(')(',) | buggy True \| correct False | LIVE |
| 20 | 2 · behavioural delta | QuixBugs::bucketsort | [DIVERGED] args=([4, 1, 3],) | buggy [1, 3, 4, 0] \| correct [1, 3, 4] | LIVE |
| 21 | 3 · full certificates | abs_kern_abs.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 22 | 3 · full certificates | abs_kern_absBroken.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 23 | 3 · full certificates | align_alignBackwardBuggy.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 24 | 3 · full certificates | align_alignBackwardEqMod.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 25 | 3 · full certificates | сертификат: align_alignForwardAdd.smt2 | ДОКАЗАНО | [PROOF VERIFIED] steps: 34 \| premises bound: 3/3 \| mp: 7 \| rewrite (linear): 10 \| farkas: 1 \| trust | LIVE |
| 26 | 3 · full certificates | alignment_bitvec_alignmentAgrees.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 27 | 3 · full certificates | alignment_bitvec_alignmentAgreesBuggy.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 28 | 3 · full certificates | binary_search_mid_buggy.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 29 | 3 · full certificates | binary_search_mid_safe.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 30 | 3 · full certificates | binary_search_safe_mid_safe_int.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 31 | 3 · full certificates | bv_overflow_mul_bv.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 32 | 3 · full certificates | сертификат: c_clean_add_bounded.smt2 | ДОКАЗАНО | [PROOF VERIFIED] steps: 3 \| premises bound: 2/2 \| mp: 0 \| rewrite (linear): 0 \| farkas: 0 \| trusted | LIVE |
| 33 | 3 · full certificates | c_unguarded_ratio.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 34 | 3 · full certificates | ceil_div_bad_ceil_div.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 35 | 3 · full certificates | ceil_div_good_ceil_div.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 36 | 3 · full certificates | cwe190_bad_mul_bad.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 37 | 3 · full certificates | cwe190_good_mul_good.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 38 | 3 · full certificates | cwe191_bad_sub_bad.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 39 | 3 · full certificates | сертификат: cwe191_good_sub_good.smt2 | ДОКАЗАНО | [PROOF VERIFIED] steps: 22 \| premises bound: 3/3 \| mp: 7 \| rewrite (linear): 6 \| farkas: 0 \| truste | LIVE |
| 40 | 3 · full certificates | cwe680_bad_buffer_size.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 41 | 3 · full certificates | cwe680_good_buffer_size.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 42 | 3 · full certificates | cwe682_bad_rem_bad.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 43 | 3 · full certificates | cwe682_good_rem_good.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 44 | 3 · full certificates | div_ceil_divCeil.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 45 | 3 · full certificates | div_ceil_divCeilBuggy.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 46 | 3 · full certificates | grid_columns_gridColumns.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 47 | 3 · full certificates | grid_columns_gridColumnsBuggy.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 48 | 3 · full certificates | hex_index_deepjit_hex_hi.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 49 | 3 · full certificates | hex_index_deepjit_hex_lo.smt2 (частично) | ВЕРДИКТ  : ДОКАЗАНО (допущено) | нет trusted: 0 | PARTIAL |
| 50 | 3 · full certificates | kernel_align_deepjit_align_unguarded.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 51 | 3 · full certificates | midpoint_midpointMutated.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 52 | 3 · full certificates | ring_slot_array_slot_isolation_buggy.smt2 (частично) | ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F) | нет trusted: 0 | PARTIAL |
| 53 | 3 · full certificates | сертификат: ring_slot_array_slot_isolation_good.smt2 | ДОКАЗАНО | [PROOF VERIFIED] steps: 16 \| premises bound: 3/3 \| mp: 5 \| rewrite (linear): 4 \| farkas: 0 \| truste | LIVE |
| 54 | 3 · full certificates | сертификат: ring_slot_array_write_hit.smt2 | ДОКАЗАНО | [PROOF VERIFIED] steps: 6 \| premises bound: 2/2 \| mp: 1 \| rewrite (linear): 1 \| farkas: 0 \| trusted | LIVE |
| 55 | 3 · full certificates | сертификат: rust_allman_add32Allman.smt2 | ДОКАЗАНО | [PROOF VERIFIED] steps: 20 \| premises bound: 3/3 \| mp: 5 \| rewrite (linear): 5 \| farkas: 0 \| truste | LIVE |
| 56 | 3 · full certificates | сертификат: rust_clean_add_bounded.smt2 | ДОКАЗАНО | [PROOF VERIFIED] steps: 3 \| premises bound: 2/2 \| mp: 0 \| rewrite (linear): 0 \| farkas: 0 \| trusted | LIVE |
| 57 | 3 · full certificates | сертификат: rust_overflow_add32.smt2 | ДОКАЗАНО | [PROOF VERIFIED] steps: 20 \| premises bound: 3/3 \| mp: 5 \| rewrite (linear): 5 \| farkas: 0 \| truste | LIVE |
| 58 | 3 · full certificates | сертификат: saturating_add_saturatingAddBuggy.smt2 | ДОКАЗАНО | [PROOF VERIFIED] steps: 19 \| premises bound: 3/3 \| mp: 5 \| rewrite (linear): 5 \| farkas: 0 \| truste | LIVE |
| 59 | 3 · full certificates | сертификат: zig_allman_addAllman.smt2 | ДОКАЗАНО | [PROOF VERIFIED] steps: 3 \| premises bound: 2/2 \| mp: 0 \| rewrite (linear): 0 \| farkas: 0 \| trusted | LIVE |
| 60 | 3 · full certificates | сертификат: zig_clean_add.smt2 | ДОКАЗАНО | [PROOF VERIFIED] steps: 3 \| premises bound: 2/2 \| mp: 0 \| rewrite (linear): 0 \| farkas: 0 \| trusted | LIVE |
| 61 | 3 · full certificates | сертификат: ieee754_nan.smt2 | ДОКАЗАНО | [PROOF VERIFIED] steps: 121 \| premises bound: 3/4 \| mp: 11 \| rewrite (linear): 33 \| farkas: 1 \| tru | LIVE |
| 62 | 4 · native Zig | verify-zig: div_ceil.zig | [PASS] ДОКАЗАНО divCeil \| обязательств 4 \| обязательства безопасности  | [FAIL] КОНТРАКТ НАРУШЕН divCeilBuggy \| обязательств 3 \| overflow: пере | LIVE |
| 63 | 4 · native Zig | verify-zig: contracts_demo.zig | [PASS] ДОКАЗАНО withdraw \| обязательств 1 \| обязательства безопасности | ИТОГ: доказано 3 \| нарушено 0 \| пропущено 0 | LIVE |
| 64 | 4 · native Zig | verify-zig: edge_cases.zig | [PASS] ДОКАЗАНО doubleViaConst \| обязательств 1 \| обязательства безопа | ИТОГ: доказано 3 \| нарушено 0 \| пропущено 3 | LIVE |
| 65 | 4 · native Zig | verify-zig: self_verify.zig | [PASS] ДОКАЗАНО remaining \| обязательств 1 \| обязательства безопасност | ИТОГ: доказано 3 \| нарушено 0 \| пропущено 0 | LIVE |
| 66 | 4 · native Zig | verify-zig: alignment_bitvec.zig | — | ИТОГ: доказано 0 \| нарушено 0 \| пропущено 2 | LIVE |
| 67 | 4 · native Zig | verify-zig: binary_search.zig | [PASS] ДОКАЗАНО mid_safe \| обязательств 4 \| обязательства безопасности | [FAIL] КОНТРАКТ НАРУШЕН mid_buggy \| обязательств 3 \| overflow: перепол | LIVE |
| 68 | 4 · native Zig | verify-zig: binary_search_safe.zig | [PASS] ДОКАЗАНО mid_safe_int \| обязательств 4 \| обязательства безопасн | ИТОГ: доказано 1 \| нарушено 0 \| пропущено 0 | LIVE |
| 69 | 4 · native Zig | verify-zig: zig_allman.zig | — | ИТОГ: доказано 0 \| нарушено 0 \| пропущено 0 | LIVE |
| 70 | 5 · Hoare loops | циклы: binexp_ok.py | [PASS] bin_pow: PROVEN (invariant & termination verified) | Z3 (--loops) | LIVE |
| 71 | 5 · Hoare loops | циклы: collatz_open.py | [FAIL] collatz_len: NON-TERMINATING LOOP (вариант не убывает); контрпр | Z3 (--loops) | REFUTED |
| 72 | 5 · Hoare loops | циклы: digits_ok.py | [PASS] sum_of_digits: PROVEN (invariant & termination verified) | Z3 (--loops) | LIVE |
| 73 | 5 · Hoare loops | циклы: loops_len_bad.py | [FAIL] bump: LOOP INVARIANT VIOLATED at init; контрпример: [КОНТРПРИМЕ | Z3 (--loops) | REFUTED |
| 74 | 5 · Hoare loops | циклы: loops_len_ok.py | [PASS] scan: PROVEN (invariant & termination verified) | Z3 (--loops) | LIVE |
| 75 | 5 · Hoare loops | циклы: nested_annot_bad.py | [FAIL] two_level_bad: LOOP INVARIANT VIOLATED (не сохраняется); контрп | Z3 (--loops) | REFUTED |
| 76 | 5 · Hoare loops | циклы: nested_annot_ok.py | [PASS] two_level_ok: PROVEN (invariant & termination verified) | Z3 (--loops) | LIVE |
| 77 | 5 · Hoare loops | циклы: nested_contract.py | [SKIP] count_primes: вложенный цикл меняет переменные контракта ['coun | Z3 (--loops) | BOUNDARY |
| 78 | 5 · Hoare loops | циклы: loop_eq_old.py vs loop_eq_ok.py | ИТОГО: эквивалентных 1 \| эквивалентных без пруф-чекера 0 \| разошедшихс | --diff-equiv | LIVE |
| 79 | 5 · Hoare loops | циклы: loop_eq_old.py vs loop_eq_bad.py | ИТОГО: эквивалентных 0 \| эквивалентных без пруф-чекера 0 \| разошедшихс | --diff-equiv | REFUTED |
| 80 | 5 · Hoare loops | цикл с `break`: причина названа | [SKIP] number_of_digits: цикл вне подмножества (`break` в теле цикла ( | --loops: граница названа | BOUNDARY |
| 81 | 8 · the KERN.md project law | KERN.md: доказано | [T] ДОКАЗАНО: bank.py :: withdraw — steps: 46 \| premises bound: 3/3 \|  | kerna rc=1 | LIVE |
| 82 | 8 · the KERN.md project law | KERN.md: конфликт Белнапа | [B] КОНФЛИКТ: тесты зелёные, закон нарушен: bank.py :: fee — тесты про | kerna rc=1 | LIVE |
| 83 | 8 · the KERN.md project law | KERN.md: функция вне закона | [N] НЕ ОПИСАНА В KERN.md: bank.py :: backdoor_transfer | kerna rc=1 | LIVE |
| 84 | 2 · behavioural delta | гейт поведенческой эквивалентности (--diff-equiv) | гейт `make diff-equiv` = 0 | ИТОГО: эквивалентных 0 \| эквивалентных без пруф-чекера 0 \| разошедшихс | LIVE |
| 85 | 6 · physical oracles | ReDoS-оракул (живой секундомер) | гейт `make oracle-redos-check` = 0 | [OK] физический оракул ReDoS: 6 уязвимых подтверждены РЕАЛЬНЫМ движком | LIVE |
| 86 | 6 · physical oracles | Non-Interference (constant-time) | гейт `make oracle-noninterference-check` = 0 | [OK] `nonint S1 B1` -> УТЕЧКА branch | LIVE |
| 87 | 7 · domain exploits | EVM 256-bit границы | гейт `make evm-proof-check` = 0 | [OK] EVM DIV(a, 0) = 0 — trusted=0, holes=0 (trusted: 0 \| holes: 0) | LIVE |
| 88 | 10 · system (.kimg, wasm) | модуль wasm под node | гейт `make wasm-check` = 0 | [OK] zig build wasm -> rc=0 | LIVE |
| 89 | 7 · domain exploits | SQL/RLS: запрос без фильтра владельца | видит чужую строку | sqlite3: ok | LIVE |
| 90 | 9 · anti-cheat / SARIF / MCP | SARIF 2.1.0 из апплаенса | гейт `make sarif-check` = 0 | [OK] SARIF 2.1.0 валиден: 1 находок, 10 правил, координаты (uri + star | LIVE |
| 91 | 9 · anti-cheat / SARIF / MCP | MCP-инструменты (прямые вызовы) | гейт `make mcp-selftest` = 0 | [OK]   initialize  protocol=2024-11-05 server=kern | LIVE |
| 92 | 10 · system (.kimg, wasm) | CLI образов .kimg (команды ФС) | гейт `make kimg-cli-check` = 0 | [OK] fsck(unknown-optional): rc=0 | LIVE |
| 93 | 10 · system (.kimg, wasm) | образ .kimg: pack + L0 check-integrity | pack rc=0 | [OK] Целостность: заголовок + Merkle-корень совпали. Эпоха: 1.3, объектов: 2 | LIVE |
| 94 | 10 · system (.kimg, wasm) | побитовая порча образа обнаружена | целостность нарушена | [!] Образ НЕВАЛИДЕН: PayloadOutOfBounds | LIVE |

## What this slice does NOT include (and why)

* The Go corpus is not cloned and `go` is absent from `PATH` — no Go cases are claimed. 
* Rust cases are not from a corpus clone but from 8-line functions compiled by `rustc` ON THIS MACHINE (overflow checks on): that is a measurement of the compiler, not a reading of the code. 
* Behavioural-delta pairs come from the local fixture `tests/fixtures/trophy_quixbugs.py` (10 QuixBugs-inspired pairs), because the QuixBugs corpus is not in this slice. 
* Heavy end-to-end gates (`kerna-check`, `canfail`) are not part of the bank: they run in the full contour `make ci`. 
* `PARTIAL` cases are formulas where the proof checker did NOT confirm every step (`[PROOF PARTIAL]`); they are not presented as certificates. 

_Statuses and echelon names are translated; the KERN verdict and the judge verdict columns are verbatim tool output (receipts), so they stay in the language the tool printed._
