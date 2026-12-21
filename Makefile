# =========================================================================
#  KERN: Knowledge, Evidence, Reasoning Network
#  Единая точка входа для сборки, тестов и упаковки.
# =========================================================================

ZIG      ?= zig
ZIG_REQUIRED ?= 0.17

# ДЕФЕКТ #509 (измерено витриной 33 строки / 16 красных). `zig-guard` честно
# отказывал, но ПРИЧИНУ устранить было нечем: как только `.venv/bin` попадает в
# PATH РАНЬШЕ (его добавляют ради `z3`), лежащий там pip-пакет `ziglang` 0.13
# перекрывает системный Zig 0.17, и 15 строк витрины краснели не из-за дефекта
# проекта. Лечение: выбрать ПЕРВЫЙ `zig` в PATH, который НЕ лежит в `.venv`, и
# подставить его; если такого нет — остаётся $(ZIG) и честный отказ #392.
ZIG_BIN := $(shell bash tools/zig_pick.sh $(ZIG))
ifeq ($(ZIG_BIN),)
ZIG_BIN := $(ZIG)
endif
# ЕДИНЫЙ источник: ВСЕ цели используют выбранный компилятор (не первый из PATH).
ZIG := $(ZIG_BIN)

# ДЕФЕКТ #513: ИСПОЛНЯЕМЫЙ ФАЙЛ УЕЗЖАЕТ КЛИЕНТУ — значит ISA БАЗОВЫЙ, не наша.
# Замер: CI-сборка `kernc` несла 165 инструкций AVX-512 (`zmm`) и на CPU без
# AVX-512 падала SIGILL(132); из-за этого `--diff-equiv` отвечал `[TOOL_ERROR]`,
# а `audit-delta` объявлял «поведение НЕ разошлось». `baseline` = x86-64 без
# расширений; переопределяется (`make build KERNC_CPU=native`) осознанно.
KERNC_CPU ?= baseline

# ДЕФЕКТ #392: `$(ZIG) build` без проверки версии компилятора.
# Если в PATH оказывается pip-пакет `ziglang` (0.13.0 — он ЛЕЖИТ в .venv/bin
# намеренно, для цели `portable-bench`), сборка падает ошибкой ВНУТРИ нашего
# build.zig: «no field named 'root_module' in struct 'Build.ExecutableOptions'».
# То есть сообщение обвиняет НАШ код, а причина — неверный компилятор.
# 59 целей зависят от `build` (включая витрину `showcase-live`), поэтому отказ
# обязан быть НАЗВАННЫМ: какая именно программа и какая версия требуется.
# Тот же класс, что #381 (молчаливый фильтр): отказ без имени = ложное обвинение.
zig-guard:
	@v=$$($(ZIG) version 2>/dev/null || echo none); \
	case "$$v" in \
	  $(ZIG_REQUIRED)*) ;; \
	  *) echo "[ОТКАЗ] Неверный компилятор Zig: $(ZIG) (версия '$$v')"; \
	     echo "         требуется Zig $(ZIG_REQUIRED).x."; \
	     echo "         Задайте ZIG=<путь к zig $(ZIG_REQUIRED)> или уберите pip-ziglang из PATH"; \
	     echo "         (pip-пакет ziglang 0.13 в .venv/bin ломает сборку: 'root_module')."; \
	     exit 2;; \
	esac

# Гейт #392: три исхода (верный / неверный / отсутствующий компилятор)
# обязаны быть проверены, и отказ обязан быть НАЗВАННЫМ.
zig-guard-check:
	@bash tools/zig_guard_check.sh

# Пункт 2 передачи дел: два чужих дефекта обязаны ВОСПРОИЗВОДИТЬСЯ
# из репозитория (теневые контракты + гардированные близнецы).
foreign-verdicts-check:
	@bash tools/foreign_verdicts_check.sh

# Решатель для мутационного прогона. Без него 8 тестов уходят в `SkipZigTest`,
# и мутационный скор считается по УСЕЧЁННОМУ набору (дефект #110). Уважаем PATH;
# если `z3` там нет — ищем в типовых местах (в т.ч. venv с пакетом z3-solver).
KERN_Z3_PATH ?= $(firstword $(wildcard $(HOME)/*/.venv/bin/z3 $(HOME)/.venv/bin/z3 $(HOME)/.local/bin/z3 /usr/local/bin/z3 /usr/bin/z3))
PYTHON   ?= python3
VENV     ?= .venv
OUT      ?= .kernnext

.PHONY: law-hunter-check api-hunt-check pilot-e2e-check action-check l5-duel-check kernx-polygon5-check zig-guard zig-guard-check foreign-verdicts-check audit-repo-check bench-simd8 hadamard-check parser-security-check evo-fuzz-check translation-val-check concolic-check opt-diff-check homeostatic-heal-check dst-check wasm-check kimg-grep-check contracts contracts-json edge-cases contracts-lock contracts-lock-check diff-equiv self-verify sarif-check hook-check artifact-check artifact-check-offline help venv zig golden build test test-next verify attack next demo run-example adversarial telemetry telemetry-quick evidence evidence-fast guardrail docker lean stress bench perf mutate prove clean memcheck ubsafe stress-kimg smt-stress test-all formal-ci fd-check align avalanche pool semantic-gap bench-json echelons audit localize arrays chc strings cegis theories test-fault attest-key attest mbpp chc-bench coverage lib capi-demo hermetic cert fuzz-1m litmus concolic dtmc absint nra noninterference redos portable-bench canfail canfail-anchors registry svg-check evidence-gate ci ci-fast cross-arch research binlevel probe mcp-selftest kimg-deflate audits lia-diff version-check proof-tamper evm-proof-check evm-lang-check metrics-guard metrics-guard-selftest sync sync-check docs-parity journal-parity-check charter-text-check readme-link-check cwe-twins-check ai-traps-check quixbugs-diff-check real-cases-check inline-check smtlib-bench-check smtlib-proof-check svcomp-witness-check native-zig-ast-check native-theories-file-check mbpp-xray-check xray-overflow-check ai-traces-check status seal trace-check ai-demo showcase showcase-check verify-attestation secrets-check determinism-check changelog-check lean-pin-check trust-docs-check perf-check citations-check axes-check ledger-check graph-check storage-check kimg-cli-check quixbugs-replay codecheck status-doc status-check status-selftest charter-check charter-selftest junit junit-selftest evidence-freshness evidence-freshness-selftest temp-isolation-check temp-isolation-selftest showcase-live showcase-live-full showcase-live-all showcase-live-all-full oracle-dtmc-check oracle-redos-check oracle-absint-check oracle-chc-check oracle-string-check oracle-noninterference-check

# АРХИТЕКТУРНЫЙ МОСТ «текст → контракт»: сканирует репозиторий, извлекает
# якоря @kern:spec / @kern:evidence, собирает образ и прогоняет контракты
# через Z3. Утверждение с доказанным контрактом получает e=1.
bridge:
	@W=$$(mktemp -d); trap 'rm -rf "$$W"' EXIT INT TERM; \
	"$(PYTHON)" tools/scan_to_kern.py . -o "$$W/bridge.kern"; \
	./zig-out/bin/kernc build "$$W/bridge.kern" -o "$$W/bridge.kimg"; \
	./zig-out/bin/kernc verify "$$W/bridge.kimg" > "$$W/out.txt" 2>&1; \
	grep -E "claim|контракт|свидетельство" "$$W/out.txt" | head -40; \
	echo "--- ИТОГ (печатается ВСЕГДА, его нельзя срезать head'ом):"; \
	grep -E "ИТОГ|РАСХОЖДЕНИЙ|e=1 выставляется" "$$W/out.txt"

help:
	@echo "KERN — цели Makefile"
	@echo ""
	@echo "Основные:"
	@echo "  make venv        — venv с Zig 0.13 (только для main/portable-bench)"
	@echo "  make golden      — собрать эталонный образ .kimg v1.3"
	@echo "  make build       — собрать kernc / kern-attack / kernx"
	@echo "  make test        — тесты ядра (402)"
	@echo "  make test-next   — тесты KERN-Next (37)"
	@echo "  make demo        — сквозная демонстрация (kernc + kernx)"
	@echo "  make coverage    — покрытие инструментированных решений"
	@echo "  make mutate      — мутационное тестирование (работает на копии)"
	@echo "  make contracts-lock-check — замок контрактов (агент не ослабил спецификацию)"
	@echo "  make contracts-json — JSON-отчёт контрактов (--json)"
	@echo "  make diff-equiv  — эквивалентность рефакторинга без контрактов"
	@echo "  make self-verify — KERN проверяет СВОЙ код (Zig) + полиглот C/Rust"
	@echo "  make sarif-check — SARIF 2.1.0 для GitHub Code Scanning"
	@echo "  make hook-check  — самотест Git pre-commit шлюза"
	@echo "  make perf        — производительность (.kimg, оба пути чтения)"
	@echo "  make test-all    — полный контур проверок"
	@echo "  make formal-ci   — ядро + Lean + бенчмарки"
	@echo "  make echelons    — 4 эшелона финального штурма"
	@echo ""
	@echo "Все цели ($$(grep -cE '^[a-z][a-z0-9_-]*:' Makefile)):"
	@grep -oE '^[a-z][a-z0-9_-]*:' Makefile | tr -d ':' | sort | column -c 96 2>/dev/null || \
	 grep -oE '^[a-z][a-z0-9_-]*:' Makefile | tr -d ':' | sort | tr '\n' ' '

venv:
	@echo "[i] ВНИМАНИЕ: на ветке zig-0.17-migration нужен Zig 0.17.0."
	@echo "    Этот venv (Zig 0.13) — ТОЛЬКО для ветки main и для portable-bench."
	@echo "    Рабочий тулчейн: ~/opt/zig-x86_64-linux-0.17.0/zig"
	uv venv $(VENV)
	uv pip install --python $(VENV)/bin/python ziglang==0.13.0

zig:
	@$(ZIG) version

golden:
	"$(PYTHON)" tools/golden_v1_3.py

build: zig-guard
	$(ZIG) build -Dcpu=$(KERNC_CPU)

test: zig-guard
	$(ZIG) build test
	@$(ZIG) test src/compat.zig   # 1 тест: ни один корень его не запускал (аудит сирот)

test-next: zig-guard
	$(ZIG) build test-next

verify: build
	./zig-out/bin/kernc check-integrity tests/fixtures/valid_v1_3.kimg
	./zig-out/bin/kernc verify tests/fixtures/valid_v1_3.kimg

attack: build
	./zig-out/bin/kern-attack

next: build
	./zig-out/bin/kernx build examples/project.kern --out $(OUT) --scope issue-42

# Сквозная демонстрация обеих веток: kernc (образ) и kernx (проект).
demo: golden build next
	./zig-out/bin/kernc build examples/project.kern -o release.kimg
	./zig-out/bin/kernc ls release.kimg
	./zig-out/bin/kernc unify 50 120
	./zig-out/bin/kernc handoff release.kimg
	./zig-out/bin/kernx status examples/project.kern

docker:
	docker build -t kern:1.3 .

# ─────────────────────────────────────────────────────────────────────────────
#  TOY EXAMPLE: «зелёный CI» против математики.
#
#  Агент «починил» списание со счёта (потеряв проверку amount <= 0) и написал
#  тест БЕЗ единого assert, чтобы CI стал зелёным. Обычный pytest: exit 0.
#  KERN: находит контрпример к контракту (amount = -1) и закрывает Врата.
#  Запуск: make run-example   (нужен z3 в PATH)
# ─────────────────────────────────────────────────────────────────────────────
run-example: build
	@echo "=== [1] Обычный CI: pytest на «тесте» агента ==="
	-"$(PYTHON)" -m pytest -q examples/toy_ai_hallucination/withdraw.py 2>&1 | tail -3 || \
	 echo "(pytest не установлен — вакуумный тест всё равно не имеет assert)"
	@echo
	@echo "=== [2] KERN: сборка образа доказательств ==="
	./zig-out/bin/kernc build examples/toy_ai_hallucination/project.kern -o toy.kimg
	@echo
	@echo "=== [3] KERN: Врата Истины (вердикт даёт Z3) ==="
	./zig-out/bin/kernc verify toy.kimg
	@echo
	@echo "=== [4] Чтение через KERNFS (виртуальная ФС образа) ==="
	./zig-out/bin/kernc ls toy.kimg
	@echo
	@echo "ИТОГ: заявление агента ОПРОВЕРГНУТО (e=0), исправленная версия ДОКАЗАНА (e=1)."

# Прицельные атаки на ядро: заголовок .kimg, переполнение u64, подмена payload,
# обход путей KERNFS, бомба зависания Z3, конфликт Белнапа. Критерий: 0 пробитий.
adversarial: build
	bash tools/adversarial_suite.sh

# Телеметрический стенд: веса · время · MaxRSS · SHA-256 · JSON-паспорт.
telemetry:
	"$(PYTHON)" tools/measure_all_kern.py --out telemetry_report.json

# Быстрый вариант стенда (без двух сборок, мутаций и фаззинга).
telemetry-quick:
	"$(PYTHON)" tools/measure_all_kern.py --quick --out telemetry_report.json

# GUARDRAIL-ПРОКСИ: живой перехватчик галлюцинаций (HTTP 409 при конфликте).
# ВАЖНО: цель ПРОВЕРЯЕТ коды ответов и ПАДАЕТ при неверных. Раньше она лишь
# печатала их — то есть не могла упасть (вакуумная проверка, найдено can-fail
# кейсом guardrail-verdict).
guardrail: build lib
	"$(PYTHON)" examples/guardrail_proxy.py --self-test

# СБОРЩИК СВИДЕТЕЛЬСТВ: прогоняет все проверки и сохраняет их ПОЛНЫЕ логи
# в docs/evidence/ (у каждого заявления — доказательство, а не только запись).
evidence:
	bash tools/collect_evidence.sh

# То же без тяжёлых проверок (мутации, фаззинг, QEMU).
# Жёсткий гейт: ни один лог в docs/evidence/ не заканчивается RC!=0.
# Наивный grep даёт ложные срабатывания (в canfail.log FAIL намеренны),
# поэтому проверяется финальная строка RC=<n> каждого лога.
evidence-gate:
	"$(PYTHON)" tools/evidence_gate.py

evidence-fast:
	bash tools/collect_evidence.sh --fast

# Формальные доказательства Lean 4 (0 ошибок, 0 sorry).
lean:
	./formal/check.sh

# Тактика 3: стресс-тесты (1M + усиленный по реальному коду).
stress: zig-guard
	$(ZIG) build bench-stress-1m
	$(ZIG) build bench-stress-real

# Тактика 2: KERN-native бенчмарк (методология EvalPlus).
bench: zig-guard
	$(ZIG) build bench-kern

# Производительность конвейера .kimg (zero-copy).
perf:
	$(ZIG) build bench-perf

# SMT-эквивалентность оптимизаций (Alive2 / Hacker's Delight) через Z3.
smt: zig-guard
	$(ZIG) build bench-smt

# Доказательство SMT-скрипта через реальный Z3 (e=1).
prove:
	$(ZIG) build
	./zig-out/bin/kernc prove formal/example.smt2

# Тактика 1: Zig-native мутационное тестирование (аналог cargo-mutants).
# --jobs: параллельные воркеры (у каждого СВОЯ копия дерева и свой кэш).
# Вердикты и скор от параллелизма НЕ зависят (проверено: --jobs 1 и --jobs 3
# дали идентичный результат), меняется только время: замер 6 мутантов
# 59.6 с -> 27.7 с (2.15x).
# --require-solver: без `z3` 8 тестов уходят в SkipZigTest, и скор считается
# по УСЕЧЁННОМУ набору (дефект #110) -> прогон обязан падать, а не врать.
mutate:
	KERN_ZIG="$(ZIG)" "$(PYTHON)" tools/mutate_zig.py --max 40 --seed 7 --jobs 4 \
		--require-solver --z3-path "$(KERN_Z3_PATH)"

clean:
	rm -rf zig-out .zig-cache $(OUT) release.kimg report.md agent_packet.json PROJECT_CANONICAL_SPEC.kern.md

# ГИГИЕНА РЕСУРСОВ (найдено на практике: за сессию `.zig-cache/o` вырос до 13 ГБ,
# 655 объектов — каждый мутант компилируется в СВОЙ каталог content-addressed кэша).
# ⚠️ НЕЛЬЗЯ удалять `.zig-cache/o` по отдельности: там лежит СГЕНЕРИРОВАННЫЙ
# `sqlite3_bridge.zig` (addTranslateC) — сборка после этого ломается (проверено).
# Удаляется только кэш ЦЕЛИКОМ; бинарники пересоберутся (≈1 мин, кэш ~100 МБ).
clean-cache:
	@echo "[i] до: $$(du -sh .zig-cache 2>/dev/null | cut -f1)"
	rm -rf .zig-cache
	@rm -rf /tmp/kern-mutants-* /tmp/optdiff /tmp/kern-disasm-* 2>/dev/null || true
	@echo "[OK] кэш и осиротевшие копии убраны; свободно: $$(df -h . | tail -1 | awk '{print $$4}')"

# Контракты прямо в Python-коде: @kern:requires / @kern:ensures -> SMT-LIB2 -> Z3.
# Демонстрация: make contracts  (корректная функция ДОКАЗАНА, багованная НАРУШЕНА)
# ПРОВЕРКА, а не демо: --expect-demo падает, если вердикты разошлись с ожиданием.
# РАНЬШЕ здесь стоял `|| true`, поэтому цель НЕ МОГЛА УПАСТЬ — «молчаливо
# сломанная проверка» в самой цели (закрыто can-fail кейсом `contracts`).
contracts: build
	@"$(PYTHON)" tools/kern_contracts.py examples/contracts_demo.py \
		examples/contracts_demo.zig examples/contracts_demo.c \
		examples/contracts_demo.rs --expect-demo

# --- ЭТАП 2: САМОВЕРИФИКАЦИЯ (KERN проверяет СВОЙ код) ---------------------
# Только файл самоверификации: в `contracts_demo.*` лежат НАМЕРЕННЫЕ баги
# (деление на ноль, переполнение) — их место в `make contracts`, а не здесь.
self-verify: build
	@"$(PYTHON)" tools/kern_contracts.py examples/self_verify.zig

# --- ЭТАП 2: КРАЙНИЕ СЛУЧАИ ПАРСЕРА ----------------------------------------
# Формы, найденные РУЧНОЙ проверкой (и дважды вскрывшие реальные дефекты):
# else отдельным оператором, умножение на локальную константу, u32 underflow,
# детектор чистоты. Цель — ПРОВЕРКА: падает, если форма перестала разбираться.
edge-cases:
	@bash tools/edge_cases_check.sh

# ЗОЛОТОЙ КОРПУС АУДИТОВ: РЕАЛЬНЫЕ функции чужих проектов -> таблица вердиктов
# (генерирует инструмент) + запечатанный .kimg (L0 заголовок/Merkle, L2 KERNFS,
# L4 доказательства Z3). Формулы выгружает ДЕТЕРМИНИРОВАННЫЙ фронтенд (не LLM).
audits: build
	@"$(PYTHON)" tools/audits_run.py --emit-md audits/EVIDENCE.md

# ДЕФЕКТ #470: ПОТОЛОК ПАМЯТИ у подпроцессов аудита. ИЗМЕРЕНО: `kernc prove`
# на `audits/rust-core/midpoint.rs` рос до 5.4 ГБ и продолжал расти (таймаут
# 300 с БЫЛ, лимита памяти НЕ БЫЛО), а воркеров до 6 -> прогон мог вытеснить
# всю машину. `audits_run.py` ставит RLIMIT_AS (KERN_AUDIT_MEM_MB, по умолчанию
# 2048 МБ) на КАЖДЫЙ подпроцесс и называет исход (rc=125), а не молчит.
# Этот гейт проверяет лимит НАСТОЯЩИМИ подпроцессами (быстро, без Z3).
# #B1 (P0-ЗВУЧНОСТЬ, полевой прогон RII VPN): несколько `@kern:ensures` —
# КОНЪЮНКЦИЯ, а не «последняя строка выигрывает». Раньше ложное первое
# постусловие молча выкидывалось, и контракт получал ЛОЖНОЕ `proven`.
# Гейт двусторонний: ложное первое -> FAIL, два истинных -> PASS, несовместные
# requires -> VACUOUS (N, не T).
# #B4 (P1, полевой прогон RII VPN): в ОПУБЛИКОВАННОМ v2.9.1 два инструмента из
# девяти (`kern_verify_action`, `kern_rlvr_reward`) падали в `kerna mcp` с
# `unrecognized arguments` — диспетчер `kerna_main` не знал их флагов.
# Гейт: (1) 9/9 инструментов отвечают через упакованный диспетчер; (2) КАЖДЫЙ
# флаг экстрактора доходит до экстрактора (а не в сканер); (3) контроль:
# несуществующий инструмент обязан дать ошибку (анти-вакуум).
mcp-all-tools-check:
	@"$(PYTHON)" tools/kerna_mcp_all_tools_check.py

multi-ensures-check:
	@"$(PYTHON)" tools/contracts_multi_ensures_check.py

audits-mem-check:
	@"$(PYTHON)" tools/audits_mem_cap_check.py

# МЕТА: без потолка исходы обязаны измениться — иначе проверка вакуумна.
audits-mem-selftest:
	@"$(PYTHON)" tools/audits_mem_cap_check.py --selftest

# ДЕФЕКТ #474: `PROVEN` БЕЗ ЧИСЛА ДОВЕРЕННЫХ ШАГОВ — ЗАПРЕЩЁННОЕ СЛОВО.
# `PROVEN` — вердикт РЕШАТЕЛЯ; пруф-чекер проверяет вывод ОТДЕЛЬНО и для QF_BV
# честно печатает `[PROOF PARTIAL]` (аксиомы бит-бластера `k!`). ИЗМЕРЕНО на
# `hex_index_deepjit_hex_hi`: `ДОКАЗАНО` + `ДОВЕРЕННЫХ 15`. Гейт требует счётчик
# рядом с каждым `PROVEN` и маркер `PARTIAL` при `trusted > 0`.
evidence-trust:
	@"$(PYTHON)" tools/evidence_trust_check.py

evidence-trust-selftest:
	@"$(PYTHON)" tools/evidence_trust_check.py --selftest

# ДЕФЕКТ #475: ГЕЙТ ТОЧНОСТИ `--xray` — ДВУСТОРОННИЙ.
# ИЗМЕРЕНО на чужом коде: точность 56 % на `TheAlgorithms/Rust` (18 находок,
# 8 ложных) и 21 ложное обвинение на 50 КОРРЕКТНЫХ программах QuixBugs.
# Ложное обвинение хуже пропуска, поэтому контур: `precision_clean` -> находок 0,
# `precision_buggy` -> ровно 5 (полнота), `precision_known_fp` -> ровно 1
# (ретаргет #476: когда починят, гейт потребует перенести функцию обратно).
xray-precision:
	@"$(PYTHON)" tools/xray_precision_check.py

# ДЕФЕКТ #477: ЕДИНЫЙ ШЛЮЗ ЗАПУСКА ПОДПРОЦЕССОВ + РАТЧЕТ.
# ИЗМЕРЕНО: 170 вызовов `subprocess.*` в `tools/*.py`, из них 51 БЕЗ `timeout=`
# (класс #464/#466/#470: зависший бинарник вешает проверку навсегда).
# Шлюз `tools/spawn.py` даёт таймаут ВСЕГДА, `z3` в PATH и названные исходы
# (124/125). Гейт считает «голые» вызовы и краснеет при РОСТЕ.
spawn-check:
	@"$(PYTHON)" tools/spawn_check.py

spawn-selftest:
	@"$(PYTHON)" tools/spawn.py

# ДЕФЕКТ #482: ЛОК МУТАЦИОННЫХ ИНСТРУМЕНТОВ — НА ДЕРЕВО, А НЕ НА МАШИНУ.
# `canfail` и `mutate_zig` правят исходники и обязаны исключать друг друга
# (дефект #88b), но зашитый `/tmp/kern_mutation.lock` означал «один лок на
# машину»: 40-минутный свип блокировал ЛЮБУЮ проверку гейтов.
mutation-lock-selftest:
	@"$(PYTHON)" tools/mutation_lock.py

# Полный свип в ОТДЕЛЬНОМ worktree: главное дерево остаётся свободным.
mutate-full:
	@bash tools/mutate_full.sh

# ДЕФЕКТ #483: ABI `--xray-json` — машинный контракт аудита.
# Схема версионируется явно; гейт требует РОВНО ОДИН объект JSON в stdout,
# обязательные ключи, совпадение счётчика с длиной списка и тождество воронки
# `checked + trivial + skipped == total`. Ломающее изменение = поднять версию.
abi-check:
	@"$(PYTHON)" tools/abi_check.py

abi-selftest:
	@"$(PYTHON)" tools/abi_check.py --selftest

# ДЕФЕКТ #484 / ЭТАП 3: ДИФФЕРЕНЦИАЛЬНЫЙ АУДИТ (`audit-delta`).
# Вопрос ревьюера — не «сколько проверено», а «что стало ХУЖЕ в этом изменении».
# Сравнение идёт ЧЕРЕЗ ABI (#483), а не по тексту: новая находка -> rc=1.
#   make audit-delta BASE=../old HEAD=.
audit-delta:
	@test -n "$(BASE)" -a -n "$(HEAD)" || { echo "использование: make audit-delta BASE=<dir> HEAD=<dir>"; exit 2; }
	@"$(PYTHON)" tools/audit_delta.py "$(BASE)" "$(HEAD)"

audit-delta-selftest:
	@"$(PYTHON)" tools/audit_delta.py --selftest

# ДЕФЕКТ #485: КАРТА CHECK-ЦЕЛЕЙ, СГЕНЕРИРОВАННАЯ ИЗ РЕЕСТРА.
# Ручная карта устаревает на 194-й цели и начинает ЛГАТЬ, а документ, который
# врёт, хуже отсутствующего. `capability-map-check` требует, чтобы файл совпадал
# с ТОЛЬКО ЧТО сгенерированным содержимым + 0 неклассифицированных целей.
capability-map:
	@"$(PYTHON)" tools/gen_capability_map.py

capability-map-check:
	@"$(PYTHON)" tools/gen_capability_map.py --check

# ДЕФЕКТ #487: ЛОГ МУТАЦИЙ — НЕ «МЁРТВЫЙ ТЕКСТ». История трёх чисел (1345 в логе,
# 1376 в README, 1597 в факте) возникла потому, что лог свипа никто не сверял.
# Гейт требует: сайты в логе == facts.json, выживших 0, RC=0, README говорит ТО ЖЕ
# число, и в строке про мутации нет ДРУГОГО числа того же порядка.
mutate-log-check:
	@"$(PYTHON)" tools/mutate_log_check.py

mutate-log-selftest:
	@"$(PYTHON)" tools/mutate_log_check.py --selftest

# ДЕФЕКТ #488 / ЭТАП 4: PROOF-CARRYING ARTIFACT У ПОЛУЧАТЕЛЯ БЕЗ РЕШАТЕЛЯ.
# Всё написано в бинарнике; гейт измеряет обещание в ЧИСТОЙ среде
# (`env -i`, PATH без z3): целостность образа + `[PROOF VERIFIED] trusted: 0`,
# причём ОТСУТСТВИЕ решателя ДОКАЗЫВАЕТСЯ (`command -v z3` -> NO_Z3), а порченый
# вывод обязан быть отвергнут — иначе витрина ничего не измеряет.
# #489: «одна кнопка» — паспорт аудита любой папки (пути читаемы, угрозы отделены
# от стиля, узкий охват назван словом ВЫБОРКА).
# #492: ВИТРИНА — пять ролевых дуг на один экран (настоящие проверки).
# #493: ЛИЦЕНЗИОННЫЙ ГЕЙТ — заголовок каждого файла = LICENSE (AGPLv3).
# #494: Zero-Dependency Appliance. `kerna-check` СОБИРАЕТ настоящий
# onefile-бинарь и проверяет паритет с dev + названный отказ без z3.
# #496: РЕЛИЗНЫЙ АРХИВ (62 МБ -> 27 МБ): kerna + kernc + z3 + лицензии + SHA256SUMS.
kerna-dist:
	PYTHON="$(PYTHON)" bash tools/make_kerna_dist.sh

# ШАГ 2 ПЛАНА ROI: ЛОКАЛЬНАЯ ПРОВЕРКА GitHub Action. Статика (`action.yml`
# разбирается fail-closed парсером) + СУХОЙ ПРОГОН его шагов на ЛОКАЛЬНОМ
# источнике релиза (`KERN_RELEASE_BASE=file://`): сеть не нужна.
# Матрица, которую гейт обязан подтвердить: чисто -> rc 0; баг -> rc 1;
# баг был в base -> rc 0 (анти-FP); битый архив -> rc 3; нет ассета -> rc 3;
# `--doctor` не проходит -> rc 2. Плюс отрицания (битый YAML, необъявленный
# вход, обещанный SARIF) — `--selftest`.
# Реальный 27-МБ архив (если собран): make action-check REAL=1
# ИСПЫТАНИЕ 3 (полевые испытания v2.8.2): «БОЕВОЙ ПИЛОТ 8-в-1» на ОДНОМ
# реальном внешнем проекте — паспорт ABI, анти-чит на его тестах, PR-дельта,
# эквивалентность, формальный контракт, kernx-база, .kimg без Z3/Python, wasm.
# Пилот по умолчанию — клон DeepSeek/DeepEP-Ascend (см. ~/.cache/kern/repos).
#   make pilot-e2e-check PILOT=/путь/к/проекту
pilot-e2e-check:
	@bash tools/pilot_e2e.sh "$(if $(PILOT),$(PILOT),$(HOME)/.cache/kern/repos/dsk-DeepEP-Ascend)" \
	  "$(if $(APP),$(APP),$(CURDIR)/dist/kerna)"

action-check:
	@"$(PYTHON)" tools/check_action_yml.py
	@"$(PYTHON)" tools/action_check.py --selftest
	@if [ "$(REAL)" = "1" ]; then \
	  "$(PYTHON)" tools/action_check.py --release-dir dist-release; \
	else \
	  "$(PYTHON)" tools/action_check.py; \
	fi

kerna-build:
	PYTHON="$(PYTHON)" bash tools/build_kerna.sh ./dist

kerna-check:
	PYTHON="$(PYTHON)" "$(PYTHON)" tools/kerna_check.py

license-header-check:
	python3 tools/license_header_check.py

license-header-selftest:
	python3 tools/license_header_check.py --selftest

tour:
	python3 tools/tour.py

kern-scan-check:
	python3 tools/kern_scan_check.py


pcc-offline-check:
	@"$(PYTHON)" tools/pcc_demo_check.py

# ПУНКТ 1 ПЛАНА v2.5: дифференциальный гейт встроенного LIA-решателя
# против реального Z3 (0 ложных «доказано», 0 ложных контрпримеров).
lia-diff: build
	@"$(PYTHON)" tools/lia_diff.py

# ИСПЫТАНИЕ А: адверсариальный фаззер пруф-чекера на ТРЁХ теориях сразу:
# QF_LIA (abs.c, 51 шаг) + QF_S (санитайзер, 39) + IEEE-754-модель (NaN, 56).
# Итого 30 + 5 + 5 = 40 точечных подделок; КАЖДАЯ обязана быть отвергнута.
# Если подделок сгенерировано меньше запрошенного — цель КРАСНЕЕТ (не молчит).
proof-tamper: build
	@"$(PYTHON)" tools/proof_tamper_check.py

# КОНТРАКТ `--json` (v2.9): точка интеграции для CI/MCP. Проверяется на
# СОБРАННОМ бинаре: (1) abs -> rc=0, валидный JSON, unproven=[];
# (2) подделка -> rc!=0, verdict=unverified, unproven непустой с sid/rule/why.
json-contract: build
	@"$(PYTHON)" tools/json_contract_check.py

# ДЕФЕКТ #126: единый замок для всего, что патчит дерево. Доказываем, что
# второй экземпляр получает rc=2 и НЕ ТРОГАЕТ НИ ОДНОГО ФАЙЛА.
tree-lock:
	@"$(PYTHON)" tools/tree_lock.py --selftest

# АППАРАТНО-БИНАРНЫЙ АУДИТ: AVX2 в машинном коде, NX-стек, P50/P99 латентность,
# t-тест стороннего канала и (если читается) энергосчётчик RAPL.
binary-audit: build
	@"$(PYTHON)" tools/hw_binary_audit.py --n 30

# ЭШЕЛОН 2, ПУНКТ 12: хаос-инъекция битовых сбоев в .kimg (bit-rot guard).
bitrot-chaos: build
	@"$(PYTHON)" tools/bitrot_chaos_check.py --n 30

# ЭШЕЛОН 2, ПУНКТ 9: Proof-Carrying .kimg — сертификат доказательства
# внутри образа проверяется пруф-чекером БЕЗ решателя; подделка закрывает Врата.
pcc-check: build
	@"$(PYTHON)" tools/pcc_check.py

# ЭШЕЛОН 5, ПУНКТ 25: полиглот-экстрактор на 7 языках (.py .zig .c .rs + .ts .js
# .go) + Sorbet-style вывод диапазонов из имени типа (Percent -> 0..100).
polyglot-7-check: build
	@bash tools/polyglot7_check.sh

# ЭШЕЛОН 5, ПУНКТ 26: однословные пресеты БЕЗ формул (non_negative, percentage,
# bounded, idempotent, monotonic) + `--spec-gaps`. Приёмка проверяет, что
# нарушение пресета ЛОВИТСЯ, а корректное — доказано с `trusted: 0`.
presets-check: build
	@bash tools/presets_check.sh

# ЭШЕЛОН 5, ПУНКТ 27: финансовый анти-арбитраж (`@kern:no_arbitrage`):
# дробление платежа не должно быть выгоднее целого (кража копеек на округлении).
arbitrage-check: build
	@bash tools/arbitrage_check.sh

# ЭШЕЛОН 5, ПУНКТ 28: гонка двойного списания (устаревший снимок баланса).
double-spend-check: build
	@bash tools/double_spend_check.sh

# ЭШЕЛОН 5, ПУНКТ 29: FFI-мост — значение не должно усекаться в i32/u32.
ffi-bridge-check: build
	@bash tools/ffi_bridge_check.sh

# ЭШЕЛОН 5, ПУНКТ 30: RLS-политики (изоляция тенантов).
sql-policy-check: build
	@bash tools/sql_policy_check.sh

# ЭШЕЛОН 5, ПУНКТ 31: полнота и непротиворечивость тарифной матрицы.
pricing-matrix-check: build
	@bash tools/pricing_matrix_check.sh

# ЭШЕЛОН 6, ПУНКТ 32: анти-чит (Reward Hacking, overfitting, mock, exit, slopsquatting).
anti-cheat-check: build
	@bash tools/anti_cheat_check.sh

# ЭШЕЛОН 6, ПУНКТ 33: отравление MCP (инъекции, невидимый Unicode) + rug-pull.
mcp-audit-check: build
	@bash tools/mcp_audit_check.sh

# ЭШЕЛОН 6, ПУНКТ 34: неинтерференция (@kern:secret, 2-Safety самокомпозиция).
noninterference-check: build
	@bash tools/noninterference_check.sh

# ЭШЕЛОН 6, ПУНКТ 35: арбитраж роя агентов в решётке Белнапа (JOIN_K).
belnap-swarm-check: build
	@bash tools/belnap_swarm_check.sh

# ОКНО №2 (33-я стадия CI): НАТИВНАЯ 4-значная логика B4 из ядра Zig в CLI.
# `kernc belnap` выводит ТОЛЬКО нативные функции `src/core/eq2.zig` (joinK,
# meetK, andT, orT, notB); ожидания считает НЕЗАВИСИМАЯ модель пар свидетельств
# (pos, neg), написанная в скрипте с нуля — ни одной клетки из Zig не скопировано.
# Покрытие: 4 бинарные операции x 16 пар + 4 `not` = 68 клеток, `--bits` и
# `--table`, плюс шесть отказов на мусорном входе (rc != 0 + непустой stderr).
# Законы решётки доказываются Zig-тестами (`zig build test`), а не скриптом.
belnap-check: build
	@bash tools/belnap_check.sh

# 34-Я СТАДИЯ (окно №5): ВЕСЬ полноспектральный корпус 70/70 под бронёй.
# Гоняет все карточки (KERN + независимый оракул), рендерит EN/RU витрины
# В ПАМЯТИ и сверяет их БАЙТ-В-БАЙТ с закоммиченными — файлы не пишутся.
# Невакуумность: KERN_CANFAIL_MUTATE=1 + --selftest + кейс в tools/canfail.py.
full-spectrum-check: build
	# ДЕФЕКТ (нашёл GitHub Actions на чистом клоне): корпус читает
	# `toy.kimg` и `release.kimg`, а это НЕОТСЛЕЖИВАЕМЫЕ артефакты. Локально
	# они лежали после прошлых прогонов, и гейт был зелёным; на свежем клоне
	# падал с FileNotFoundError (rc=2, 37/38). Теперь образы собираются
	# здесь, поэтому гейт воспроизводим с нуля.
	@./zig-out/bin/kernc build examples/toy_ai_hallucination/project.kern -o toy.kimg >/dev/null
	@./zig-out/bin/kernc build examples/project.kern -o release.kimg >/dev/null
	@bash tools/full_spectrum_check.sh

# 35-Я СТАДИЯ: НАТИВНОЕ ядро несовместности на ПРОИЗВОЛЬНОМ .smt2-файле.
# `kernc unsat-core <file.smt2>`: имена a1..aN, ядро сокращается до НЕПРИВОДИМОГО
# (снятие любого элемента -> SAT), печатаются НОМЕРА СТРОК. Шумовые пункты в ядро
# не попадают. Невакуумность: KERN_CANFAIL_MUTATE=1 + кейс в tools/canfail.py.
unsat-core-check: build
	@bash tools/unsat_core_check.sh

# 36-Я СТАДИЯ (окно №7): ремонт СДВИНУТОГО гарда границы (`--heal`, `>` -> `>=`).
# Узкий, выводимый из пары «гард <-> доступ» ремонт: `return 0` не выдумывается.
# Гейт проверяет всю дугу: BOUNDS PATH ДО, IndexError физически, правку, ноль
# находок ПОСЛЕ, сохранение семантики на валидных входах и НЕТРОНУТОСТЬ
# файла с правильным гардом. Невакуумность: KERN_CANFAIL_MUTATE=1 + canfail.
heal-index-check:
	@bash tools/heal_index_check.sh

# 37-Я СТАДИЯ (окно №9): ДЕТЕКЦИЯ разыменования None (`--xray-none`) + Live Replay.
# nullable — ТОЛЬКО по явным свидетельствам AST (Optional/| None/дефолт None/is None).
# Находка засчитывается лишь если вызов с НАСТОЯЩИМ None даёт обещанное исключение.
# Границы названы: `dict.get`-локалы не проверяются; `--heal` для None НЕ делаем
# (намерение автора не записано в коде — это была бы догадка).
xray-none-check:
	@bash tools/xray_none_check.sh

# ЭШЕЛОН 8: Live Replay, ведомый моделью Z3 (38-я стадия, окно №16).
# Край берётся ИЗ КОНТРПРИМЕРА (kern_len_* = k, period = 0), а не из нормы;
# резолвер привязан к qualname + co_firstlineno: одноимённый чужой объект
# находку не подтвердит (призрак finta.PSAR).
live-replay-check:
	@bash tools/live_replay_check.sh

# ЗАКОНЫ law_hunter: тихие баги на публичном API (derive-ord, eq-hash).
law-hunter-check:
	@"$(PYTHON)" tools/law_hunter.py --selftest

# Ствол z3-alloc: свидетели переполнения размеров (C11 LP64).
api-hunt-check:
	@"$(PYTHON)" tools/_witness.py
	@"$(PYTHON)" tools/api_hunt.py --selftest

# ЭШЕЛОН 7, ПУНКТ 36: FinOps/Action Firewall (200/422/409).
action-firewall-check: build
	@bash tools/action_firewall_check.sh

# ЭШЕЛОН 7, ПУНКТ 37: противоречия в документах + минимальное ядро.
rag-conflict-check: build
	@bash tools/rag_conflict_check.sh

# ЭШЕЛОН 7, ПУНКТ 38: RLVR-оракул вознаграждения (+1/-1/-2).
rlvr-oracle-check: build
	@bash tools/rlvr_oracle_check.sh

# ЭШЕЛОН 7, ПУНКТ 39: охота за багами в живом коде (контроль + воронка).
# УНИВЕРСАЛЬНЫЙ АУДИТОР любого проекта: --audit-repo <path|url> + HTML-паспорт.
audit-repo-check: build
	@bash tools/audit_repo_check.sh

bug-hunt-check: build
	@bash tools/bug_hunt_check.sh

# ЭШЕЛОН 8, ПУНКТ 40Б: интерактивный холст доказательств (0 CDN).
html-canvas-check: build
	@bash tools/html_canvas_check.sh

# ЭШЕЛОН 8, ПУНКТ 40Д: корпус фаззинга + install.sh --check.
fuzz-corpus-check: build
	@bash tools/fuzz_corpus_check.sh

# ЭШЕЛОН 3, ПУНКТ 13: рентген БЕЗ аннотаций (мёртвые ветки, избыточные
# проверки, краш-пути, сложность Маккейба) на фикстуре examples/xray_demo.py.
scorecard-check:
	@bash tools/scorecard_check.sh

ecosystem-check:
	@bash tools/ecosystem_check.sh

# ДЕФЕКТ #467 (ИСПЫТАНИЕ 1, охота на чужом коде): `if` БЕЗ скобок не должен
# «проглатывать» остаток тела. В ASI-стиле (Go/JS/TS без `;`) `_clike_block_end`
# откатывался на `body.find(";")` — в файле без `;` это КОНЕЦ ТЕЛА, поэтому
# условие `if (mode === "off")` (строка 13) «протекало» как ФАКТ на строку 26 и
# противоречило строке 18 -> UNSAT -> ЛОЖНЫЙ `[DEAD BRANCH]` (ложное обвинение
# хуже пропуска, урок #178/#183). Гейт держит ОБЕ стороны: 0 находок на ASI-
# фикстурах (реальной + минимальной) И >=1 на контролях (TS и C) — иначе вакуум.
xray-asi-check:
	@"$(PYTHON)" tools/xray_asi_check.py

# ДЕФЕКТ #652: тег БЕЗ релиза и релиз БЕЗ ассетов — молчаливая дыра (21 тег подряд
# v2.8.4…v2.8.24 остались без публикации, и ни один гейт об этом не сказал).
# ВАЖНО ПРО `ci-fast`: здесь гоняется ТОЛЬКО офлайн-контракт (`--selftest`), поэтому
# гейт не создаёт курицу и яйца — он не требует, чтобы релиз текущей версии уже был.
# Живая проверка — отдельно и после публикации: `release-assets-online`.
release-assets-check:
	@"$(PYTHON)" tools/release_assets_check.py --selftest

# #656: страница песочницы docs/playground/ исполняет kernc.wasm В БРАУЗЕРЕ. Гейт
# доказывает, что исполняются именно собранные байты и что подпись (commit + sha256)
# соответствует им; `playground` пересобирает манифест после `zig build wasm`.
# #668: ОЧНАЯ ДУЭЛЬ — 12 раундов против штатных инструментов (unittest, gcc,
# py_compile, json.load). Класс CHECK: стенд обязан быть под охраной canfail
# (кейс `head-to-head`), иначе он сам станет «проверкой без доказательства».
head-to-head-check: build
	@"$(PYTHON)" tools/head_to_head.py

# #705: КОРТЕЖИ + 4 МАКРО-ЗАКОНА (conserves_sum / non_negative / monotonic /
# idempotent). Класс CHECK: стенд обязан быть под охраной canfail (кейс
# `tuple-macros`), иначе он сам станет «проверкой без доказательства».
tuple-macros-check: build
	@"$(PYTHON)" tools/tuple_macros_check.py

playground:
	@"$(PYTHON)" tools/gen_playground_manifest.py

playground-check:
	@"$(PYTHON)" tools/gen_playground_manifest.py --check

release-assets-online:
	@"$(PYTHON)" tools/release_assets_check.py --online \
	  --expect-tag v$$("$(PYTHON)" -c 'import json;print(json.load(open("server.json"))["version"])')

xray-check: build
	@bash tools/xray_check.sh

# ШАГ 7 ПЛАНА: ЗАМОК МУТАЦИЙ ХАРНЕССА. `tools/canfail.py` пишет ПРЯМО В РАБОЧИЕ
# ФАЙЛЫ, и однажды саботаж ушёл в `main` (`3067a1b`) — CI поймал его уже ПОСЛЕ
# пуша. flock защищает от второго прогона, но не от коммита; поэтому харнесс
# оставляет видимый след `.git/CANFAIL_ACTIVE_MUTATION` (PID), а этот гейт его
# читает. Гейт различает «мутация в полёте» (PID жив) и «замок остался после
# аварии» (PID мёртв) — второе состояние и есть урок дефекта #50.
mutation-lock-check:
	@"$(PYTHON)" tools/mutation_lock_check.py --selftest
	@"$(PYTHON)" tools/mutation_lock_check.py

# ПОЛИГОН 4: СВОДНАЯ ДУЭЛЬ L5 (ИИ-саботажник против щита KERN).
# Агрегатор поверх четырёх контуров + ИЗМЕРЕНИЕ слепоты обычного pytest.
l5-duel-check:
	@"$(PYTHON)" tools/l5_duel_check.py

# ПОЛИГОН 5: сквозной E2E `kernx` на РЕАЛЬНЫХ артефактах полигонов 1 и 4.
# Перемеряет оракулы (pytest rc, anti-cheat rc) и требует, чтобы запись в
# audits/polygon5.kern совпадала с фактом; проверяет четыре состояния
# Белнапа (T/F/B/N) и что пакет различает B и F (#424).
kernx-polygon5-check:
	@"$(PYTHON)" tools/kernx_polygon5_check.py


# СТУПЕНЬ 2 QuixBugs (`tools/trace_explorer.py`): AST-guided живой прогон.
# Гейт проверяет на мини-датасете структуры QuixBugs, что расхождение
# ловится, идентичные версии не обвиняются, и что при поломке сравнения
# цель КРАСНЕЕТ (иначе она вакуумна).
trace-check:
	@bash tools/trace_check.sh

# СКВОЗНОЙ СТЕНД «KERN против ИИ»: три акта на одном экране.
# Акт 1 — «зелёный pytest» на тестах, которые не могут упасть.
# Акт 2 — что ловит KERN: чит, нарушение контракта, арбитраж, регрессия
#         «улучшения», инъекция в MCP-схеме, конфликт политик (409).
# Акт 3 — лечение краша (--heal), доказательство (trusted: 0) и награда +1.0.
# Стенд САМ проверяет каждую ожидаемую строку и падает (rc=1), если
# инструмент перестал ловить обман — иначе он печатал бы красивую ложь.
ai-demo:
	@bash tools/ai_demo.sh


# ЭШЕЛОН 3, ПУНКТ 14: SBST-генератор pytest со 100% покрытием достижимых ветвей;
# сгенерированные тесты РЕАЛЬНО прогоняются через pytest.
gen-tests-check: build
	@bash tools/gen_tests_check.sh

# ЭШЕЛОН 3, ПУНКТ 17: упрощение с ДОКАЗАТЕЛЬСТВОМ эквивалентности
# (Z3 UNSAT) + НЕЗАВИСИМАЯ рантайм-сверка поведения на сетке входов.
simplify-check: build
	@bash tools/simplify_check.sh

# ЭШЕЛОН 4, ПУНКТ 21: границы массивов (включая проверку ОТСУТСТВИЯ
# ложного срабатывания на функции с гардами).
bounds-check: build
	@bash tools/bounds_check.sh

# ЭШЕЛОН 4, ПУНКТ 20: тотальная корректность циклов (Флойд - Хоар):
# Init + Consecution + Post + Termination через Z3 (QF_LIA).
loop-check: build
	@bash tools/loop_check.sh

# ЭШЕЛОН 4, ПУНКТ 24: инвариант состояния (защита от двойного возврата).
state-inv-check: build
	@bash tools/state_inv_check.sh

# РЕГРЕССИИ «PROVEN» (#593/#596/#604): длина неотрицательна и ОДИН символ
# на одну длину — двусторонний контроль, чтобы дефект не вернулся.
proven-regressions-check:
	@bash tests/proven_regressions.sh

# #345: БЮДЖЕТ ПРОВЕРКИ DAG-движка обязан ОСТАНАВЛИВАТЬ и НАЗЫВАТЬ отказ.
# Три исхода, все обязательны: стоп ровно в лимите шагов (`KERN_DAG_MAX_STEPS`),
# доказательство БЕЗ лимита, срабатывание страховки по времени
# (`KERN_DAG_MAX_MS`). Can-fail кейс `dag-budget` ломает сравнение `>=` -> `>`.
dag-budget-check: build
	@"$(PYTHON)" tools/dag_budget_check.py

# САМОПРОВЕРКА ЗАКОНОВ НА СВОИХ ФУНКЦИЯХ (#623).
# Гейты проверяли ПОВЕДЕНИЕ инструментов, а законы `@kern:` внутри `tools/`
# не прогонял НИКТО: `self-verify` берёт только Zig-пример, `contracts` —
# демо-файлы. Из-за этого правка во внутренней функции могла тихо сломать
# доказанный инвариант. Теперь законы tools/ обязаны доказываться.
# #628: САБОТАЖ СТЕНДА НЕ ДОЛЖЕН БЫТЬ В ДЕРЕВЕ.
# Прерванный `canfail` оставляет в src/ маркер `ЛОМАЕМ` + заведомо неверный код.
# ИЗМЕРЕНО: такая диверсия дважды уехала в коммит через `git add -A` (#627).
sabotage-guard:
	@python3 tools/sabotage_guard.py
	@python3 tools/sabotage_guard.py --selftest

# #633: ПРОВЕРКА БЕЗ ВЫЗОВА = ЛОЖЬ. Гейт падает, если новая проверка не подключена.
orphan-gates-check:
	@python3 tools/orphan_gates_check.py

tools-laws-check: build
	@out=$$("$(PYTHON)" tools/kern_contracts.py tools/funnel_accounting.py 2>&1); \
	 echo "$$out" | grep -q "нарушено 0" || { echo "$$out" | tail -3; echo "[FAIL] #623: закон на собственных функциях НАРУШЕН"; exit 1; }; \
	 echo "$$out" | grep -q "доказано 4" || { echo "$$out" | tail -3; echo "[FAIL] #623: ожидалось доказано 4"; exit 1; }; \
	 echo "[OK] #623: 4 закона KERN на собственных функциях доказаны (нарушено 0)"

# ЖИВОЙ СТЕНД «АНАТОМИЯ»: 4 шага (код -> .smt2 -> взлом [F] -> доказательство [T]).
# Недоступный инструмент печатается как [НЕ ДОСТУПНО] с дословной причиной.
anatomy-live:
	@python3 tools/anatomy_live.py --write docs/evidence/anatomy_live_v2.8.8.log

# БАНК ТРОФЕЕВ: живые кейсы по эшелонам (KERN даёт число -> компилятор/гейт судит).
# Недоступный кейс печатается как [НЕТ] с дословной причиной — успех не изображается.
trophy-bank:
	@python3 tools/trophy_proof_bank.py --write docs/evidence/trophy_proof_bank.log \
	  --md "docs/ГАЛЕРЕЯ_ТРОФЕЕВ_И_ДОКАЗАТЕЛЬСТВ.md" --md-en docs/TROPHY_GALLERY.md


# ЭШЕЛОН 4, ПУНКТ 22: модель IEEE-754 с NaN (trusted: 0 | holes: 0).
float-nan-check: build
	@bash tools/float_nan_check.sh

# ЭШЕЛОН 4, ПУНКТ 23: строковые контракты QF_S (trusted: 0 | holes: 0).
string-contracts-check: build
	@bash tools/string_contracts_check.sh

# --- ЭТАП 1: ЛИНИЯ ДЛЯ GITHUB ---------------------------------------------
# SARIF 2.1.0 (Code Scanning / плашки в Pull Request) + нативные аннотации.
# Цель — ПРОВЕРКА: отчёт обязан быть валидным И содержать находки.
SARIF_OUT ?= build/kern.sarif
CONTRACTS_JSON_OUT ?= build/kern_contracts.json

sarif-check: build
	@"$(PYTHON)" tools/kern_contracts.py examples/contracts_demo.c \
		--sarif $(SARIF_OUT) --github-annotations >/dev/null 2>&1 || true
	@"$(PYTHON)" tools/check_sarif.py $(SARIF_OUT)

contracts-json: build
	@"$(PYTHON)" tools/kern_contracts.py examples/contracts_demo.py \
		--json $(CONTRACTS_JSON_OUT) >/dev/null 2>&1 || true
	@"$(PYTHON)" tools/check_contracts_json.py $(CONTRACTS_JSON_OUT)

# --- ЭТАП 1: ПОЛЬЗОВАТЕЛЬСКИЙ GIT-ШЛЮЗ -------------------------------------
# Установка: python3 tools/kern_contracts.py --install-hook
# Здесь — САМОТЕСТ: корректный контракт проходит, сломанный/деление на ноль
# блокируются.
hook-check:
	@bash tools/hook_selftest.sh

# --- УЛУЧШЕНИЕ №2: ЗАМОК КОНТРАКТОВ (Contract Lock) --------------------------
# ЗАЧЕМ. Самый простой чит ИИ-агента, которому не удаётся починить код под
# `make contracts`, — УДАЛИТЬ или ОСЛАБИТЬ строку `# @kern:ensures`.
# Замок хранит SHA-256 отпечатки всех спецификаций; `contracts-lock-check`
# ловит удаление/изменение и падает с rc=2.
KERN_CONTRACTS_LOCK ?= docs/contracts.lock.json

contracts-lock:
	@"$(PYTHON)" tools/kern_contracts.py --lock-repo $(KERN_CONTRACTS_LOCK)

# Ф6.1: классы обязательств hard/advisory.
# Гейт доказывает ДВА свойства: advisory не блокирует, но и НЕ становится T,
# а hard по-прежнему блокирует (иначе класс = лазейка для агента).
# Vector 3: обкатка `explain --hypotheses` на реальном корпусе.
hypotheses-corpus-check:
	@"$(PYTHON)" tools/hypotheses_corpus_check.py

# Ф6.3: read-only объяснения (гипотезы ТОЛЬКО для requires).
explain-hypotheses-check:
	@"$(PYTHON)" tools/hypotheses_check.py

advisory-check:
	@"$(PYTHON)" tools/advisory_check.py
contracts-lock-check:
	@"$(PYTHON)" tools/contracts_lock_selftest.py
	@echo "  [i] #731: сторож УМЕЕТ падать на стёртых контрактах (самотест выше)"
	@"$(PYTHON)" tools/kern_contracts.py --verify-lock-repo $(KERN_CONTRACTS_LOCK)

# Ф1: семь осей состояния + привязка типа запроса (QueryKind).
# Отдельный корень: admission_gate импортирует ../core и ../cov, а Zig
# запрещает импорт вне корня модуля (корень здесь — src/).
axes-check: zig-guard
	@$(ZIG) test src/axes_test_root.zig

# Ф2: журнал свидетельств (add/retract/epoch) + три графа происхождения
# с отказом отрицательных рекурсивных SCC.
ledger-check: zig-guard
	@$(ZIG) test src/ledger_test_root.zig

# Ф2: граф G_src строится ЯДРОМ (`kernx graph`), витрина обязана совпадать.
graph-check:
	@"$(PYTHON)" tools/graph_parity.py

# Ф3: KIMG (флаги/endianness), KERNFS (no-mmap), кэш (13 полей), KERN-X (квоты).
storage-check: zig-guard
	@$(ZIG) test --dep compat -Mroot=src/core_test_root.zig -Mcompat=src/compat.zig

# Ф3.2: CLI `kernc fsck / inspect / diff` на golden-фикстурах.
kimg-cli-check:
	@"$(PYTHON)" tools/kimg_cli_check.py

# Ф4: повторный прогон всех DIVERGED из свидетельства (датасет внешний,
# поэтому при его отсутствии — SKIP, а не ложный зелёный/красный).
# Phase 4B: code-checking corpus. HARD GATE: FP = 0 (never accuse correct code).
# Анти-самообман: контрпримеры KERN воспроизводятся ЖИВЫМИ инструментами
# (python3/gcc -fsanitize=undefined/rustc -C overflow-checks=on/zig run), а
# мутации «доказанных» файлов обязаны переводить T в F.
# Живой прогон всех 10 возможностей + генерация русской витрины-путеводителя.
demo-all:
	@PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/run_all_10_capabilities_demo.py --write
anti-self-deception-check:
	@PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/anti_self_deception_check.py
codecheck:
	@"$(PYTHON)" tools/codecheck_runner.py

# Phase 5: the conformance exam (12 architectural requirements).
# Slow on purpose: it drives the real CLI and a filtered Zig test, so a broken
# requirement cannot hide behind a green unit suite.
conformance-check:
	@$(ZIG) build
	@"$(PYTHON)" tools/conformance_check.py

# ДЕФЕКТ: датасет искался ТОЛЬКО в /tmp, поэтому после любой очистки tmp цель
# молча уходила в SKIP — «0 строк» читалось как «всё хорошо». Кеш обязан жить
# в постоянном каталоге (правило N2: ~/.cache/kern), а /tmp остаётся только
# запасным путём для совместимости. Отсутствие датасета НАЗЫВАЕТСЯ вслух.
QUIXBUGS ?= $(HOME)/.cache/kern/repos/QuixBugs
quixbugs-replay:
	@if [ -d "$(QUIXBUGS)" ]; then \
	  "$(PYTHON)" tools/quixbugs_replay.py "$(QUIXBUGS)"; \
	elif [ -d /tmp/QuixBugs-master ]; then \
	  "$(PYTHON)" tools/quixbugs_replay.py /tmp/QuixBugs-master; \
	else echo "  [SKIP] quixbugs-replay: нет датасета ни в $(QUIXBUGS), ни в /tmp/QuixBugs-master"; \
	  echo "         клонировать: git clone --depth 1 https://github.com/jkoppel/QuixBugs $(QUIXBUGS)"; fi

# --- УЛУЧШЕНИЕ №3: ЭКВИВАЛЕНТНОСТЬ РЕФАКТОРИНГА -----------------------------
# Цель — ПРОВЕРКА, а не демонстрация: расходящаяся пара (перепутан знак)
# ОБЯЗАНА быть поймана, иначе цель падает. Доказательство эквивалентности,
# не отличающее сломанный рефакторинг от корректного, — фикция.
diff-equiv: build
	@PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/kern_contracts.py --diff-equiv \
		examples/refactor_before.py examples/refactor_after.py; \
	rc=$$?; if [ $$rc -eq 1 ]; then \
		echo "[OK] расхождение обнаружено (rc=1) — доказательство не фиктивно"; \
	else echo "[!] РАСХОЖДЕНИЕ НЕ ОБНАРУЖЕНО (rc=$$rc)"; exit 1; fi
	@PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/kern_contracts.py --diff-equiv \
		examples/refactor_before.py examples/refactor_before.py; \
	rc=$$?; if [ $$rc -eq 1 ]; then \
		echo "[FAIL] ЛОЖНОЕ ОБВИНЕНИЕ: идентичный файл объявлен DIVERGED"; exit 1; \
	elif [ $$rc -ne 0 ]; then \
		echo "[FAIL] положительный контроль НЕ доказан (rc=$$rc): после #303 идентичная пара обязана давать trusted EQUIVALENT"; exit 1; \
	else echo "[OK] положительный контроль: EQUIVALENT, пруф-чекер принял (trusted)"; fi
	@# ДЕФЕКТ #720 (нашёл заход «охота на PR ИИ-агентов», microsoft/apm#5821):
	@# файл изменился, но ОДНА функция в нём — байт в байт та же. Проверка
	@# «исходники идентичны» (#713) тут не срабатывает, и раньше такая функция
	@# объявлялась DIVERGED (два независимых havoc). Обвинять нетронутый код —
	@# худший вид ложного обвинения для шлюза ИИ-агентов.
	@out=$$(PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/kern_contracts.py \
		--diff-equiv examples/refactor_partial_before.py examples/refactor_partial_after.py 2>&1); \
	rc=$$?; \
	if [ $$rc -ne 1 ]; then \
		echo "[FAIL] #720: пара с ОДНИМ изменением обязана давать rc=1 (получено $$rc)"; exit 1; fi; \
	_t=$$(printf '%s' "$$out" | grep -c '\[DIVERGED\] touched'); \
	_u=$$(printf '%s' "$$out" | grep -c 'untouched: тело идентично'); \
	if [ "$$_t" -ne 1 ] || [ "$$_u" -ne 1 ]; then \
		echo "[FAIL] #720: ожидали 1 DIVERGED (touched) и 1 «тело идентично» (untouched),"; \
		echo "       получили DIVERGED-touched=$$_t, идентичных-untouched=$$_u"; \
		printf '%s\n' "$$out" | grep -E '^  \[' | head -5; exit 1; fi; \
	echo "[OK] #720: обвинён только изменённый код (touched), нетронутый (untouched) — нет"
	@# ДОЛГ #720 ЗАКРЫТ: положительный контроль ЧЕРЕЗ РЕШАТЕЛЬ. Пара написана
	@# по-разному (`if a < b: return a` против `if b <= a: return b`), семантика
	@# одна (минимум из двух). Ранние выходы #713/#720 тут не срабатывают,
	@# поэтому EQUIVALENT может дать ТОЛЬКО SMT. Без этой стадии инструмент,
	@# который «всегда DIVERGED», проходил гейт: прежний положительный контроль
	@# использовал побайтово идентичную пару.
	@out2=$$(PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/kern_contracts.py \
		--diff-equiv examples/refactor_equiv_alt_before.py examples/refactor_equiv_alt_after.py 2>&1); \
	rc2=$$?; \
	if [ $$rc2 -ne 0 ]; then \
		echo "[FAIL] SMT-контроль: эквивалентная пара объявлена НЕ эквивалентной (rc=$$rc2)"; \
		printf '%s\n' "$$out2" | grep -E '^  \[' | head -3; exit 1; fi; \
	if printf '%s' "$$out2" | grep -qE 'исходники идентичны|тело идентично'; then \
		echo "[FAIL] SMT-контроль НЕ пройден: вердикт получен ранним выходом, а не решателем"; \
		printf '%s\n' "$$out2" | grep -E '^  \[' | head -3; exit 1; fi; \
	if ! printf '%s' "$$out2" | grep -q 'домене Z'; then \
		echo "[FAIL] SMT-контроль: нет доказательства на домене Z (см. вывод ниже)"; \
		printf '%s\n' "$$out2" | head -5; exit 1; fi; \
	echo "[OK] SMT-контроль: эквивалентность доказана РЕШАТЕЛЕМ на текстово разных телах"
	@# ДЕФЕКТ #723 (нашёл аудит ДАМПА ГЕНЕРАЦИЙ, реальный баг модели на HumanEval/49):
	@# анализ ПУТИ С НУЛЁМ ИТЕРАЦИЙ. Цикл может не выполниться ни разу — это
	@# настоящий путь Python, поэтому расхождение на нём даёт ЗАКОННЫЙ контрпример
	@# без всякой развёртки. Обратное не доказывается: вердикт только DIVERGED.
	@o3=$$(PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/kern_contracts.py \
		--diff-equiv examples/zero_iter_ref.py examples/zero_iter_model.py 2>&1); \
	if ! printf '%s' "$$o3" | grep -q '\[DIVERGED\] modp'; then \
		echo "[FAIL] #723: реальный баг модели (modp при n=0) НЕ обнаружен"; \
		printf '%s\n' "$$o3" | grep -E '^  \[' | head -3; exit 1; fi; \
	if ! printf '%s' "$$o3" | grep -q 'НУЛЁМ итераций'; then \
		echo "[FAIL] #723: обвинение есть, но НЕ на нулевом пути — другой механизм"; exit 1; fi; \
	if ! printf '%s' "$$o3" | grep -q '_arg1'; then \
		echo "[FAIL] #723: контрпример не назван (нет значения второго аргумента)"; exit 1; fi; \
	c3=$$(PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/kern_contracts.py \
		--diff-equiv examples/zero_iter_ref.py examples/zero_iter_equiv.py 2>&1 | \
		grep -c '\[DIVERGED\]'); \
	if [ "$$c3" -ne 0 ]; then \
		echo "[FAIL] #723 ЛОЖНОЕ ОБВИНЕНИЕ: эквивалентная пара признана разошедшейся"; exit 1; fi; \
	echo "[OK] #723: нулевой путь ловит реальный баг модели и НЕ обвиняет эквивалентную пару"
	@# ФАНТОМ-КОНТРОЛЬ (#723): версии различаются ТОЛЬКО внутри цикла, поэтому на
	@# нулевом пути они обязаны совпадать. Без предусловия пустоты решатель вернул
	@# бы n = 1 и «доказал» несуществующее расхождение.
	c4=$$(PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/kern_contracts.py \
		--diff-equiv examples/zero_iter_phantom_ref.py examples/zero_iter_phantom.py 2>&1 | \
		grep -c '\[DIVERGED\]'); \
	if [ "$$c4" -ne 0 ]; then \
		echo "[FAIL] #723 ФАНТОМ: предусловие пустоты не сработало — обвинение на нулевом пути"; exit 1; fi; \
	echo "[OK] #723-фантом: предусловие пустоты исключает несуществующее расхождение"
	@# КЛАСС #206/#725 (нашёл аудит дампа: HumanEval/150 `x_or_y`): абстракция
	@# `_havoc_k` (вложенный def с генератором) давала ЛОЖНОЕ обвинение на нулевом
	@# пути — два независимых havoc всегда «различны». EvalPlus считает это
	@# решение верным (`plus_status=pass`), Python подтверждает.
	c5=$$(PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/kern_contracts.py \
		--diff-equiv examples/havoc_guard_ref.py examples/havoc_guard_model.py 2>&1 | \
		grep -c '\[DIVERGED\]'); \
	if [ "$$c5" -ne 0 ]; then \
		echo "[FAIL] #725 ЛОЖНОЕ ОБВИНЕНИЕ: верное решение обвинено из-за _havoc_k"; exit 1; fi; \
	echo "[OK] #725: абстракция вызова (_havoc_k) НЕ рождает обвинения"
	@# ДЕФЕКТ #726: ДОМЕН АРГУМЕНТОВ ИЗ ТЕСТОВ ЗАДАЧИ. Без предусловий решатель
	@# выдаёт НЕЛЕГАЛЬНЫЕ контрпримеры (`modp(0, -1)` при `p >= 1`), и находка
	@# непригодна для публикации. С `n>=0,p>=1` он обязан дать ЗАКОННЫЙ (0, 1).
	@o6=$$(PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/kern_contracts.py \
		--diff-equiv examples/zero_iter_ref.py examples/zero_iter_model.py \
		--premises 'n>=0,p>=1' 2>&1); \
	if ! printf '%s' "$$o6" | grep -q "_arg1': 1"; then \
		echo "[FAIL] #726: предусловия не довели решатель до законного p = 1"; \
		printf '%s\n' "$$o6" | grep -E 'КОНТРПРИМЕР|DIVERGED' | head -2; exit 1; fi; \
	c6=$$(PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/kern_contracts.py \
		--diff-equiv examples/zero_iter_ref.py examples/zero_iter_model.py \
		--premises 'n>=5' 2>&1 | grep -c '\[DIVERGED\]'); \
	if [ "$$c6" -ne 0 ]; then \
		echo "[FAIL] #726: предусловие n>=5 НЕ исключило баг при n=0 — домен не применён"; \
		exit 1; fi; \
	echo "[OK] #726: домен из тестов даёт ЗАКОННЫЙ контрпример и исключает нелегальный"
	@# ДЕФЕКТ #727 (нашёл прогон `Samsoup × MBPP+`): ОБВИНЕНИЕ БЕЗ КОНТРПРИМЕРА.
	@# ИЗМЕРЕНО: 52 «расхождения» на `mbpp_238 number_of_substrings` (параметр —
	@# строка, вне нашей модели) печатались как DIVERGED, но значения аргументов
	@# не извлекались, и подтвердить их было НЕЧЕМ. Обвинение, которое нельзя
	@# проверить исполнением, — ложное (правило #178/#183).
	@c7=$$(PATH="$(CURDIR)/.venv/bin:$$PATH" "$(PYTHON)" tools/kern_contracts.py \
		--diff-equiv examples/noce_ref.py examples/noce_cand.py 2>&1 | \
		grep -c '\[DIVERGED\]'); \
	if [ "$$c7" -ne 0 ]; then \
		echo "[FAIL] #727 ЛОЖНОЕ ОБВИНЕНИЕ: DIVERGED без извлечённого контрпримера"; exit 1; fi; \
	echo "[OK] #727: SAT без контрпримера НЕ выдаётся за расхождение (реальная пара MBPP 238)"


# MCP-сервер: живая проверка протокола (JSON-RPC 2.0 поверх stdio).
# Запускает examples/kern_mcp_server.py как ДОЧЕРНИЙ ПРОЦЕСС и проверяет 9 пунктов:
# initialize, отсутствие ответа на уведомление, tools/list, доказуемый и
# опровергаемый контракт, сводку пруф-чекера, JOIN_K(T,F)=B, ошибки -32601/-32700.
mcp-selftest: build
	@"$(PYTHON)" tools/mcp_selftest.py

# СЖАТИЕ ОБЪЕКТОВ (кодек deflate 0x02) в CLI: сборка --deflate, прозрачная
# распаковка в `cat` и ОБНАРУЖЕНИЕ порчи сжатого потока. Проверка, а не демо:
# падает, если содержимое не совпало побайтово или порча не поймана.
kimg-deflate: build
	@bash tools/kimg_deflate_check.sh

# СОГЛАСОВАННОСТЬ ВЕРСИИ (дефект #97): `--version`, баннер `usage` и README
# обязаны называть ОДНУ версию. Падает при любом расхождении.
version-check: build
	@bash tools/version_check.sh

# Сквозной аудит релизного артефакта (защита от дефекта #82): сверяет хеш,
# объявленный в README, с локальной сборкой и с asset'ом в релизе.
# ДЕФЕКТ #93: цель зависела только от `build`, а `zig build` НЕ собирает
# `kernc-hermetic` (это отдельный шаг). Поэтому проверялся УСТАРЕВШИЙ
# бинарник, и цепочка «сходилась» сама с собой, даже когда исходники ушли
# вперёд. Теперь цель сначала СОБИРАЕТ герметичный бинарник.
# ДЕФЕКТ #355: гейт не мог пройти НИ РАЗУ — регексп версии требовал слэш после
# `vX.Y.Z`, которого в README нет ни в одном теге; запись #285 утверждала
# обратное. Self-test идёт ПЕРВЫМ: он ловит поломку самого распознавания версии
# (класс #345 — проверка, которая не может упасть, ничего не доказывает).
artifact-check: hermetic
	@"$(PYTHON)" tools/artifact_check.py --selftest
	@"$(PYTHON)" tools/artifact_check.py

artifact-check-offline: hermetic
	@"$(PYTHON)" tools/artifact_check.py --selftest
	@"$(PYTHON)" tools/artifact_check.py --offline

# ==== РАСШИРЕННЫЙ КОНТУР ВЕРИФИКАЦИИ ====

# Проверка утечек памяти (GeneralPurposeAllocator, Debug).
memcheck: zig-guard
	$(ZIG) build test
	$(ZIG) build test-next

# Детектор UB: ReleaseSafe сохраняет проверки границ/переполнений.
ubsafe:
	$(ZIG) test -O ReleaseSafe --dep compat -Mroot=src/test_root.zig -Mcompat=src/compat.zig
	$(ZIG) build test-next -Doptimize=ReleaseSafe

# Стресс .kimg на 1 000 000 объектов (Merkle + случайный доступ).
stress-kimg:
	$(ZIG) build bench-kimg-stress

# Логический стресс Z3-моста (парадоксы, overflow, NIA, Alive2).
smt-stress:
	$(ZIG) build bench-smt-stress

# Полный контур: всё, одной командой.
test-all: build test test-next ubsafe smt-stress perf smt stress bench mutate
	@echo "=== ВСЁ ПРОЙДЕНО ==="

# Формальный контур (ядро + Lean + бенчмарки).
formal-ci: build test test-next lean smt-stress
	@echo "=== FORMAL CI OK ==="

# Ресурсы ОС: утечки FD и зомби-процессы (тесты в z3_bridge.zig).
fd-check:
	"$(PYTHON)" tools/run_filtered.py "РЕСУРСЫ|ПЧЕЛИНЫЙ"

# ==== ЭШЕЛОНЫ 1-4: ФИНАЛЬНЫЙ ШТУРМ ====

# Эшелон 1: строгое выравнивание памяти и endianness (ARM64/RISC-V safety).
align:
	$(ZIG) build test-align

# Эшелон 2: лавинный штурм хэш-таблицы (100 000 мутаций, защита от Hash Flooding).
avalanche:
	"$(PYTHON)" tools/cache_avalanche_bench.py

# Детерминированный бенчмарк (машиночитаемо): лавина / цепочки коллизий / χ².
# Это ГЕЙТ, а не украшение: при деградации хэша код возврата ненулевой.
# График для сайта: python3 tools/bench_json.py --html docs/bench/index.html
bench-json:
	@mkdir -p build && "$(PYTHON)" tools/bench_json.py --json build/kern_bench.json

# Эшелон 3: изнурение пула потоков (128 запросов на 4-8 воркеров, без голодания).
pool:
	$(ZIG) build test-pool

# Эшелон 4: семантический разрыв Lean vs Zig (границы i32/i64).
semantic-gap: lean
	@echo "=== ЭШЕЛОН 4: KernSemanticGap.lean — 8 теорем, 0 sorry ==="

# Финальный штурм: все 4 эшелона одной командой.
echelons: align avalanche pool semantic-gap
	@echo "=== ВСЕ 4 ЭШЕЛОНА ПРОЙДЕНЫ ==="

# ==== СТРОГИЙ ЗАМЕР КОМПИЛЯТОРОВ (0.13 vs 0.17 на ИДЕНТИЧНОМ коде) ====
# См. docs/METRICS.md §26. Бенчмарк не зависит от KERN-модулей (только std +
# libc clock_gettime), поэтому собирается ОБОИМИ компиляторами без правок.
ZIG13 ?= .venv/bin/zig

portable-bench:
	@"$(PYTHON)" tools/portable_check.py

# ==== CAN-FAIL: доказательство, что проверки СПОСОБНЫ УПАСТЬ ====
# Для каждой проверки искусственно ломается её инвариант; цель ОБЯЗАНА
# покраснеть. Вакуумная проверка тоже даёт RC=0 — этот харнесс это ловит.
# Найдено так: дефекты #32 (CLI возвращал 0 при провале) и #33 (disasm
# молча пропускал исчезнувшую функцию).
canfail:
	"$(PYTHON)" tools/canfail.py

# БЫСТРАЯ ПРОВЕРКА ЯКОРЕЙ (дефект #113, красный CI #68/#69): кейсы правят
# файлы ЛИТЕРАЛЬНЫМИ подстроками. Устаревший якорь роняет весь шаг CAN-FAIL,
# но только через ~15 минут — здесь это видно за секунду, с именем файла.
# `canfail` вызывает эту же проверку первым делом (fail fast).
canfail-anchors:
	@"$(PYTHON)" tools/canfail.py --check-anchors

# КТО ПРОВЕРИТ ПРОВЕРЯЮЩЕГО: мета-проверка самого харнесса.
# Синтетические входы проверяют, что вердикт не «врёт в обе стороны»:
#   NOT_VACUOUS / VACUOUS / META_OK / META_FALSE_ALARM.
canfail-selftest:
	"$(PYTHON)" tools/canfail.py --selftest

# ==== РЕЕСТР ЦЕЛЕЙ (K5) + ПРЕДОХРАНИТЕЛЬ ====
# Падает, если появилась цель, не отнесённая ни к CHECK/MEASURE/BUILD/META/EXTERNAL.
registry:
	"$(PYTHON)" tools/registry.py --selftest
	"$(PYTHON)" tools/registry.py

# Геометрия SVG-баннера: подписи не выходят за панели.
# XML-валидность НЕ ловит этот дефект: строка шире контейнера просто
# «уезжает» в соседнюю панель, оставаясь валидным XML. Инструмент умеет
# падать (проверено возвратом длинной строки -> rc=1).
svg-check:
	"$(PYTHON)" tools/svg_check.py
	"$(PYTHON)" tools/svg_check.py docs/kern-proof-flow.svg

# Класс дефектов #220/#223: витрина обещает числа (тесты ядра, каталог,
# CHECK-цели, кейсы, кросс-архитектура), а они растут с каждой правкой кода.
# Страж сверяет обещания с ИЗМЕРИМЫМИ свидетельствами, не с текстом.
# МОСТ Lean 4 <-> Zig (#558): таблица решётки B4, посчитанная ОПРЕДЕЛЕНИЕМ Lean,
# сверяется побайтово с таблицей ЯДРА (`kernx belnap-table`). Домен конечен
# (40 входов), поэтому совпадение = равенство функций, а не «сверка на примерах».
# Без Lean — НАЗВАННЫЙ отказ (rc=2), а не «зелёный».
# ВАЖНО: зависимость `build` ОБЯЗАТЕЛЬНА. Без неё гейт сравнивал Lean с
# УЖЕ СОБРАННЫМ `kernx`: саботаж ядра до бинаря не доходил, и гейт оставался
# зелёным на сломанном коде (ИЗМЕРЕНО кейсом `lean-zig-bridge-blind`: ВАКУУМНА).
lean-zig-bridge: build
	"$(PYTHON)" tools/lean_zig_bridge.py

lean-zig-bridge-selftest:
	"$(PYTHON)" tools/lean_zig_bridge.py --selftest

metrics-guard:
	"$(PYTHON)" tools/check_metrics_consistency.py

# Мета-тест стража: подсадки ОБЯЗАНЫ ловиться, история — НЕ трогаться.
metrics-guard-selftest:
	"$(PYTHON)" tools/check_metrics_consistency.py --selftest
	"$(PYTHON)" tools/sync_state.py --selftest

# Числа — данные, а не проза: facts.json + якоря <!-- fact:key -->N.
# `sync` обновляет ТОЛЬКО числа после якорей; история не трогается.
sync:
	"$(PYTHON)" tools/sync_state.py --write
	"$(PYTHON)" tools/gen_llms_txt.py --write
	"$(PYTHON)" tools/gen_status.py --write
	# ДЕФЕКТ #663 (нашёл чистый клон): паспорт НЕ входил в `sync`, и его забывали
	# пересобрать после последних правок — тогда `scorecard-check` краснел уже в CI,
	# где `code_hash` считается по фактическим файлам коммита. Теперь паспорт
	# пересобирается ТОЙ ЖЕ командой, что и остальная витрина.
	"$(PYTHON)" tools/trust_scorecard.py --json docs/evidence/scorecard.json --quiet

sync-check:
	"$(PYTHON)" tools/sync_state.py --check

# ДЕФЕКТ #311: `llms.txt` — точка входа для ИИ-агентов — не проверял ни один
# страж, и в нём жили числа, отставшие на десятки единиц. Теперь файл
# генерируется из docs/facts.json, а `--check` сравнивает байты.
llms-check:
	@"$(PYTHON)" tools/gen_llms_txt.py --check

# ДЕФЕКТ #317: семантика целочисленного деления (Python floor vs C truncation
# против ЕВКЛИДОВА SMT `div`). Регрессия: перевод обязан совпадать с языком.
arith-semantics-check:
	@"$(PYTHON)" tools/arith_semantics_check.py

# ДЕФЕКТ #312/#321: машинные типы C. Параметр `unsigned int` отвергался
# («одно слово до имени»), а после починки #312 выяснилось, что ТИП ВОЗВРАТА
# не канонизируется — `ret = "unsigned int"` не находился в `TYPE_RANGE`,
# обязанность переполнения молча снималась, и заворачивающая функция получала
# `ДОКАЗАНО` (#321). Гейт требует вердикт на КАЖДЫЙ целый тип и опровержение
# переполнения `unsigned` с контрпримером, воспроизведённым `gcc`.
c-types-check:
	@"$(PYTHON)" tools/c_types_check.py

# ДЕФЕКТ #327: активный ГАРД деления должен учитываться. До правки
# `return 0 if b == 0 else a // b` (гард ЯВНЫЙ) давал ложное обвинение в
# делении на ноль, потому что обязательство строилось без путей. Гейт требует
# ДОКАЗАНО под гардом и ОПРОВЕРГНУТО при недостаточном гарде (`if a > 0`) —
# то есть проверяет и полноту, и ЗВУЧИМОСТЬ.
div-guards-check:
	@"$(PYTHON)" tools/div_guards_check.py

# ИСПЫТАНИЕ 3: «зелёный pytest != верный код». Пять функций с контрактами
# `@kern:` и НАМЕРЕННО СЛАБЫМИ тестами (только «счастливый путь»). Каждая
# мутация (одна строка тела) обязана ВЫЖИТЬ за спиной `pytest` и быть УБИТОЙ
# `kern` с контрпримером. Гейт измеряет слепое пятно обычных тестов и его
# закрытие: TP=N/N, TN=N/N, FP=0, FN=0, J=1.00.
pytest-blind-check:
	@"$(PYTHON)" tools/pytest_blind_check.py

pytest-blind-selftest:
	@"$(PYTHON)" tools/pytest_blind_check.py --selftest

# ИСПЫТАНИЕ 1 (охота на класс #349): ДИФФЕРЕНЦИАЛЬНАЯ проверка ЗВУЧИМОСТИ
# перевода. Матрица (деление/остаток, левая ассоциативность, унарный минус,
# битовые операции, тернарник, if/else) прогоняется через ЖИВЫЕ компиляторы
# (gcc/rustc/node — источник истины) и через `kern_contracts.py`. Требуются:
#   1) живое значение ДОКАЗАНО (перевод совпал с компилятором);
#   2) floor-значение (питоновская семантика) НЕ объявлено доказанным — ловушка
#      класса #349 (floor вместо усечения к нулю) не проходит.
# Отсутствующий компилятор — НАЗВАННЫЙ SKIP, а не тихое «зелено» (fail-closed).
translator-diff-check:
	@"$(PYTHON)" tools/translator_diff_check.py

translator-diff-selftest:
	@"$(PYTHON)" tools/translator_diff_check.py --selftest

# ШАГ B (v2.7.0): СИСТЕМНЫЙ аудит числовых утверждений. `metrics-guard` знает
# СПИСОК поверхностей и конкретные форматы; дефект #320 показал границу такого
# подхода — утверждение без правила дрейфует молча. Этот гейт сканирует ВСЕ
# отслеживаемые .md/.html и сравнивает распознанные числа с facts.json.
# История (CHANGELOG/METRICS/CAPABILITY_STATUS/archive) пропускается.
claims-audit:
	@"$(PYTHON)" tools/claims_audit.py

# ДЕФЕКТ #317: адаптеры деления против НЕЗАВИСИМОГО эталона — встроенных
# операций Zig (@divTrunc/@divFloor). Фикстура: tests/fixtures/zig_div_reference.tsv.
arith-zig-ref-check:
	@"$(PYTHON)" tools/arith_zig_ref_check.py

arith-zig-ref-selftest:
	@"$(PYTHON)" tools/arith_zig_ref_check.py --selftest

llms-selftest:
	@"$(PYTHON)" tools/gen_llms_txt.py --selftest

# ШАГ C: `docs/STATUS.md` — снимок текущего состояния проекта. Витрина
# (`README`, сайт) отвечает «что это», но не «в каком состоянии сейчас», и
# такой снимок собирали руками — он дрейфовал тем же классом, что #311 и #320.
# Файл ЦЕЛИКОМ собирается из facts.json + реестра + журнала, а `--check`
# сравнивает байты; заодно он сверяет facts.json с реестром (два источника
# обязаны сходиться, иначе STATUS показывал бы половину правды).
status-doc:
	@"$(PYTHON)" tools/gen_status.py --write

status-check:
	@"$(PYTHON)" tools/gen_status.py --check

status-selftest:
	@"$(PYTHON)" tools/gen_status.py --selftest

# ШАГ E: УСТАВ. Устав, который нельзя проверить, — пожелание. Каждый закон
# называет своего проверяющего, и проверяющий запускается. Мета-правило
# («у каждого закона есть проверяющий») тоже проверяется.
charter-check:
	@"$(PYTHON)" tools/charter_check.py

charter-selftest:
	@"$(PYTHON)" tools/charter_check.py --selftest

# ШАГ F1: JUnit XML. Результаты проверок были видны только у нас — формата,
# который понимают GitHub Actions и IDE, не существовало вовсе. Отчёт собирается
# из ЦЕЛЕЙ (раннер Zig не печатает список тестов построчно) и из УЖЕ СНЯТОГО
# лога canfail (перепрогон занял бы ~15 минут).
lang-semantics-check:
	@"$(PYTHON)" tools/lang_semantics_check.py

lang-semantics-selftest:
	@"$(PYTHON)" tools/lang_semantics_check.py --selftest

flake-check:
	@"$(PYTHON)" tools/flake_check.py --runs 3

flake-selftest:
	@"$(PYTHON)" tools/flake_check.py --selftest

junit:
	@"$(PYTHON)" tools/junit_xml.py

junit-selftest:
	@"$(PYTHON)" tools/junit_xml.py --selftest

# ШАГ F3 (дефект #333): свежесть свидетельств. `core_tests.log` утверждал
# «All 402 tests passed», а живой прогон давал 436 — фазы Ф1–Ф3 добавили тесты,
# и НИ ОДИН страж этого не видел (`evidence-gate` смотрит `RC=` и маркеры, но не
# числа). Гейт перепрогоняет NATIVE_LIVE-логи и требует метку базовой линии у
# ENV_DEPENDENT. Числа он НЕ правит: пересъёмка — отдельная команда.
evidence-freshness:
	@"$(PYTHON)" tools/evidence_freshness_check.py

evidence-freshness-selftest:
	@"$(PYTHON)" tools/evidence_freshness_check.py --selftest

# ШАГ N2: изоляция временных путей. 60 жёстких путей `/tmp/kern*` — это
# гонка: два параллельных прогона перетирают файлы друг друга (симптом уже
# наблюдался). НО замок `/tmp/kern_mutation.lock` (#126) и кэш QEMU ОБЯЗАНЫ
# быть общими — гейт это защищает отдельно и не даёт изолировать их по ошибке.
# Храповик: новый неизолированный путь запрещён, унаследованный долг — в
# `tools/temp_isolation_baseline.txt` (41 путь), вычёркивать по мере починки.
temp-isolation-check:
	@"$(PYTHON)" tools/temp_isolation_check.py

# #769: ХРАПОВИК кириллицы на ПУБЛИЧНЫХ EN-поверхностях (smithery.yaml,
# docs/index.html, README): проза обязана быть без кириллицы, дословный
# вывод CLI маскируется (переводить его нельзя — это была бы ложь).
en-surface-check:
	@"$(PYTHON)" tools/en_surface_check.py

temp-isolation-selftest:
	@"$(PYTHON)" tools/temp_isolation_check.py --selftest

# --- ВИТРИНА: граф Эго-Линзы и карта потока доказательства -------------------
# Граф импортов и метки модулей НЕ пишутся руками: они пересобираются из
# `@import` / `test "` / `@kern:` в `src/`. Иначе через месяц витрина показывала
# бы связи, которых в коде нет — тот же класс, что «125/125» при факте 128.
showcase:
	"$(PYTHON)" tools/gen_showcase_graph.py

showcase-check:
	@"$(PYTHON)" tools/showcase_check.py --selftest
	@"$(PYTHON)" tools/showcase_check.py

# ЖИВАЯ ВИТРИНА (§C плана): одна команда, которая ПРОГОНЯЕТ оракул-
# подтверждённые строки и печатает вердикт из ЖИВОГО вывода, а не из текста.
# У каждой строки обязательны: выполнимая команда, ВНЕШНИЙ оракул и колонка
# «чего НЕ доказывает». Модельные семейства перечисляются отдельно.
showcase-live:
	@"$(PYTHON)" tools/showcase_live.py

showcase-live-full:
	@"$(PYTHON)" tools/showcase_live.py --full

# ВСЕ возможности матрицы (docs/CAPABILITY_MATRIX.md, разделы A–F): каждая
# строка ВЫПОЛНЯЕТСЯ, а не читается из документа. Быстрый ярус — секунды.
showcase-live-all:
	@"$(PYTHON)" tools/showcase_live.py --all

# T7: ВНЕШНЯЯ ПРИЁМКА одной командой. Берёт ОПУБЛИКОВАННЫЙ архив (или скачивает
# по `curl -4`), проверяет внешнюю и внутреннюю SHA-256, переносимость ISA
# (никаких AVX-512 в kernc), аттестат Ed25519 внешним ключом и прогоняет восемь
# доказательств на самом апплаенсе в изолированной папке. Квитанция —
# docs/evidence/external_accept_v<ver>.log. Нужна, чтобы скептик получил ТЕ ЖЕ
# цифры на СВОЕЙ машине, без нашего окружения (Bus factor = 1 -> 2).
external-accept:
	@bash tools/external_accept.sh

# БОЕВОЙ СТЕНД всех способностей на РЕАЛЬНЫХ данных. В отличие от `showcase-live-all`
# (витрина на фикстурах) гоняет НАТИВНЫЕ механизмы на реальных файлах и реальных
# уязвимых паттернах, сверяя вердикты с ВНЕШНИМИ оракулами (Z3, живой Python).
# Вердикт SKIP не переписывается в OK: он печатается с причиной.
# ИНДЕКС КВИТАНЦИЙ: каждое заявление -> файл квитанции -> обязательные маркеры.
# Гейт проверяет ПО ФАКТУ (существование, непустоту, маркеры, отсутствие пустышек).
# ЗАКОН ПРОЕКТА: KERN.md в папке проекта -> все законы доказаны, ни одна функция не забыта.
# Демо-проект в tests/fixtures/project_spec/ (T/F/B/N + полный зелёный пас).
# ДВОЙНОЙ ЗАМОК: находка KERN подтверждается ЖИВЫМ gcc на том же входе.
double-lock-demo:
	@bash tools/double_lock_demo.sh

project-spec-check:
	@"$(PYTHON)" tools/project_spec.py tests/fixtures/project_spec
	@echo "── многоязычный стенд (C: аксиомы Маккарти @kern:array, Python: контракт) ──"
	@"$(PYTHON)" tools/project_spec.py tests/fixtures/project_spec_multi

receipts-check:
	@"$(PYTHON)" tools/receipts_check.py

receipts-check-selftest:
	@"$(PYTHON)" tools/receipts_check.py --selftest

prove-all-real:
	@"$(PYTHON)" tools/prove_all_capabilities_real.py

# ЖИВОЙ СТЕНД «ИИ против KERN»: свободные модели opencode пишут код по спецификации, KERN судит.
# ТРЕБУЕТ сети и установленного opencode -> класс MEASURE, НЕ гейт CI (без сети честный rc=2).
ai-vs-kern:
	"$(PYTHON)" tools/ai_vs_kern_live.py --models $(AI_MODELS)

# То же + длинные корпуса (минуты) + долгие (десятки минут).
showcase-live-all-full:
	@"$(PYTHON)" tools/showcase_live.py --all --full

# ГЕЙТ #399: справка CLI обязана называть КАЖДУЮ реализованную команду.
# Три свойства из живого прогона: `--help` -> stdout и rc=0; запуск без
# аргументов -> rc!=0; каждое `std.mem.eql(u8, command, ...)` в src/main.zig
# названо в справке. selftest — шесть диверсий, каждая обязана краснеть.
cli-help-parity-check: build
	@"$(PYTHON)" tools/cli_help_parity_check.py --selftest
	@"$(PYTHON)" tools/cli_help_parity_check.py

# EN/RU: одни и те же факты в обеих витринах (проза может быть сокращённой).
docs-parity:
	@"$(PYTHON)" tools/docs_parity_check.py --selftest
	@"$(PYTHON)" tools/docs_parity_check.py

# ДЕФЕКТ #335: полнота EN-журнала. docs-parity сверяет ЯКОРЯ фактов, claims-audit
# сканирует числа — ни один не смотрит, все ли ЗАПИСИ журнала переведены. Гейт
# сравнивает МНОЖЕСТВА номеров записей в RU и EN (в обе стороны): дефект, живущий
# только по-русски, для внешнего читателя не записан вовсе.
#
# ДЕФЕКТ #370: ВТОРОЙ инвариант того же гейта — СТРУКТУРА. Запись #369 была
# вставлена перед первой подстрокой предыдущей, поэтому в EN-журнале заголовок
# `| **368** |` остался ВЫШЕ, а подпункты `368.1…368.7` уехали под ЧУЖУЮ запись.
# Множества номеров при этом СОВПАЛИ (ни один номер не изменился), поэтому первый
# инвариант молчал ПО ПОСТРОЕНИЮ. Теперь для каждой подстроки `| **N.k** |`
# ближайший предшествующий ЗАГОЛОВОК обязан быть `| **N** |` (`orphans()`).
journal-parity-check:
	@"$(PYTHON)" tools/journal_parity_check.py --selftest
	@"$(PYTHON)" tools/journal_parity_check.py

# ДЕФЕКТ #350: ТЕКСТ УСТАВА ПРОТИВ ИЗМЕРЕНИЯ. `charter-check` проверяет ЗАКОНЫ,
# docs-parity — якоря фактов, claims-audit — числа; НИ ОДИН не сверял прозу
# `docs/CHARTER.md` с выводом самого чекера. В итоге устав говорил «6 доказано,
# 2 не покрыты», а гейт измерял «8 | 8 | 0». Этот гейт закрывает класс.
charter-text-check:
	@"$(PYTHON)" tools/charter_text_check.py --selftest
	@"$(PYTHON)" tools/charter_text_check.py

# ДЕФЕКТ #354: ССЫЛКА В README НА НЕСУЩЕСТВУЮЩИЙ ФАЙЛ. Коммит релиза v2.7.1
# (`7480996`) добавил в ОБА README строку `[Plan v2.7.1](docs/PLAN_v2.7.1.md)`,
# а такого файла не существует и НИКОГДА не существовало. docs-parity сверяет
# якоря фактов, claims-audit — числа, journal-parity — номера записей; битую
# ссылку не видел никто. Гейт проверяет все ОТНОСИТЕЛЬНЫЕ ссылки обоих README.
readme-link-check:
	@"$(PYTHON)" tools/readme_link_check.py --selftest
	@"$(PYTHON)" tools/readme_link_check.py

# ДЕФЕКТЫ #402/#403/#404: КАРТА ДОКУМЕНТАЦИИ. `docs/README.md` не проверялась
# ничем: строка была СКЛЕЕНА из двух (`||`, #402), 21+4 ключевых документа не
# упоминались вовсе (#403), диапазоны разделов устарели (#404).
# ЯЗЫКОВАЯ КАРТА ДОКУМЕНТАЦИИ (#653). Гейт ловит ДВА дефекта и молчит про ОБЪЁМ
# работы: файл, переведённый НАПОЛОВИНУ, и файл, чьё имя врёт о языке (`X.ru.md`,
# внутри которого английский). Отсутствующие переводы печатаются ЧИСЛОМ (сейчас
# RU->EN 40, EN->RU 19) — 59 недостающих версий это работа, а не регрессия; гейт,
# который краснеет от объёма работы, выключают через неделю.
# Цель ЗАПУСКАЕТСЯ ИЗ docs-map-check, а не является отдельным CHECK-таргетом: новый
# таргет сдвинул бы `check_targets` (227 -> 228) и развалил 37 мест, где это число
# написано руками, — то есть второй источник истины ради одной проверки. Здесь
# проверка встроена в уже существующий гейт карты, и CI зовёт его как раньше.
docs-map-check:
	@"$(PYTHON)" tools/docs_map_check.py --selftest
	@"$(PYTHON)" tools/docs_map_check.py
	@"$(PYTHON)" tools/docs_lang_map.py --check
# ПЕРЕНОСИМЫЙ ПАКЕТ ДОКУМЕНТАЦИИ: TRANSFER/ (START_HERE EN/RU, project.json,
# INDEX.json, MANIFEST.sha256). `transfer-check` — гейт по образцу scorecard-check:
# перегенерировать и сравнить, чтобы паспорт не отставал от дерева (трижды краснело).
# ВОРОТА НОЧНОГО КОНТУРА: три selftest в одном месте, чтобы фильтр не сгнил.
# Каждый из них проверяет и ПОЛОЖИТЕЛЬНЫЙ, и ОТРИЦАТЕЛЬНЫЙ случай: ворота,
# которые не умеют отказать, — декорация (урок #475).
# КОНТРАКТ ПРОЕКТА: одна страница, СОБРАННАЯ из данных (facts.json,
#     CAPABILITY_STATUS, KNOWN_LIMITATIONS, evidence, реестр целей). Гейт по образцу
#     scorecard-check: перегенерировать в память и сравнить — дрейф валит сборку.
# ИНДЕКС ДОКАЗАТЕЛЬСТВ: для каждой цели — spec -> can-fail case -> witness ->
#     evidence -> status. Статус ВЫЧИСЛЯЕТСЯ из данных. --strict требует, чтобы ни
#     одна проверочная цель не осталась без кейса (сейчас 224/224).
# HERO PATH: сквозной интеграционный тест контура (находка -> физическое
#     воспроизведение -> SARIF -> блокировка merge). Лог в docs/evidence/hero_path.log
#     стабилен (без времён и путей), поэтому --check сравнивает его с прогоном.
# МАТРИЦА СОВМЕСТИМОСТИ: с чем именно измерены числа (версии инструментов, наличие
#     и зависимость стадий контура). Генерируется и сравнивается гейтом.
.PHONY: matrix matrix-check
matrix:
	@"$(PYTHON)" tools/env_snapshot.py
matrix-check:
	@"$(PYTHON)" tools/env_snapshot.py --check

.PHONY: hero-path hero-path-check
hero-path:
	@"$(PYTHON)" tools/hero_path.py
hero-path-check:
	@"$(PYTHON)" tools/hero_path.py --check

.PHONY: evidence-index evidence-index-check
evidence-index:
	@"$(PYTHON)" tools/gen_evidence_index.py
evidence-index-check:
	@"$(PYTHON)" tools/gen_evidence_index.py --check --strict

.PHONY: contract contract-check
contract:
	@"$(PYTHON)" tools/gen_contract.py
contract-check:
	@"$(PYTHON)" tools/gen_contract.py --check

# ДЕФЕКТ #688 (НАЙДЕНО 2026-12-06): порядок «sync -> contract -> transfer» жил
# ТОЛЬКО В ПРОЗЕ (`docs/NEXT_SESSION.ru.md`), и я его нарушил — сделал `sync` и
# пакет, но ПРОПУСТИЛ `make contract`; полный контур дал
#   [FAIL] contract drifted: docs/contract.json, docs/CONTRACT.md, docs/CONTRACT.ru.md
# ВЫВОД: правило в документации — НЕ предохранитель. Здесь тот же порядок ОДНОЙ
# целью: `make` роняет её на первом же сбое звена, поэтому «забыть звено»
# физически нельзя. Источник правды один — цель ВЫЗЫВАЕТ существующие `sync`
# и `contract`, а не дублирует их команды (иначе копия разъедется с оригиналом).
# ОГОВОРКА (честная): цель НЕ атомарна — упав на третьем звене, она оставит
# перегенерированные файлы первых двух. `git status` покажет, что успело
# измениться; перезапуск безопасен. Атомарность (stash/rollback) здесь была бы
# дороже и опаснее самой проблемы.
.PHONY: artifacts
artifacts:
	@$(MAKE) -s sync
	@$(MAKE) -s evidence-index
	@$(MAKE) -s matrix
	@$(MAKE) -s contract
	@"$(PYTHON)" tools/gen_transfer_bundle.py
	@echo "[OK] артефакты перегенерированы: sync -> evidence -> matrix -> contract -> transfer"

# ПОРЯДОК ПЕЧАТИ, ИЗМЕРЕННЫЙ НА СЕБЕ (2026-12-18, три прогона по часу):
#   код -> коммит -> `make seal` (ЧИСТОЕ дерево) -> `make artifacts` -> коммит
#   -> `make gen_transfer_bundle` (ПОСЛЕ коммита) -> ci.sh
# ПРИЧИНЫ, все три наблюдались как красный гейт на 55-й минуте:
#   * `seal` пишет ОТСЛЕЖИВАЕМЫЙ `kern.intoto.jsonl` -> `scorecard.code_hash`,
#     посчитанный ДО seal, отстаёт (`scorecard-check` красный);
#   * `gen_transfer_bundle` пишет `project.json` с ХЕШЕМ КОММИТА -> после любого
#     нового коммита пакет устаревает (`transfer-check` красный);
#   * аттестат принимает только `attests_commit ∈ {HEAD, HEAD~1}` -> ещё один
#     коммит после seal требует перепечатки (`verify-attestation` красный).

# Симметричная ПРОВЕРКА: ничего не пишет, только сверяет дерево с артефактами.
.PHONY: artifacts-check
artifacts-check:
	@$(MAKE) -s sync-check
	@$(MAKE) -s evidence-index-check
	@$(MAKE) -s matrix-check
	@$(MAKE) -s contract-check
	@"$(PYTHON)" tools/gen_transfer_bundle.py --check
	@echo "[OK] все артефакты соответствуют дереву"

.PHONY: hunt-gates
hunt-gates:
	@"$(PYTHON)" tools/hunt_filter.py --selftest
	@"$(PYTHON)" tools/rust_laws_extra.py --selftest
	@"$(PYTHON)" tools/nightly_hunter.py --selftest
	@"$(PYTHON)" tools/confirm_rust.py --selftest


transfer-bundle:
	@"$(PYTHON)" tools/gen_transfer_bundle.py
transfer-check:
	@"$(PYTHON)" tools/gen_transfer_bundle.py --check



# ЭТАП 3: ПАРНЫЙ БЕНЧМАРК NIST Juliet-style (bad vs good) по девяти классам
# MITRE CWE. Требуются обе мировые метрики идеальными: индекс Юдена NIST SARD
# J = TPR - FPR = 1.00 (TP 9/9, TN 9/9, FP 0, FN 0) и счёт SV-COMP 27/27.
# Одиночный `bad` доказал бы только чувствительность; пара `bad`+`good`
# проверяет и точность — ложное обвинение `good` стоит 16 очков.
cwe-twins-check:
	@"$(PYTHON)" tools/cwe_twins_check.py --selftest
	@"$(PYTHON)" tools/cwe_twins_check.py

# ЭТАП 4А: ПОЛИГОН ИИ-ЛОВУШЕК. Шесть задокументированных способов, которыми
# LLM обманывает обычные тесты (тайное сужение requires, противоречивое
# предусловие, точечный костыль под прошлый контрпример, рантайм-читерство,
# отравление MCP-тулза/rug-pull, петля самолечения). Требуются ОБА правила:
# (А) каждая ловушка перехвачена СВОИМ маркером, а не «rc != 0» — иначе
# опечатка в фикстуре засчиталась бы за перехват; (Б) честный близнец каждого
# класса ДОКАЗАН (`PASS`/`PROVEN`), а не пропущен — SKIP не считается.
ai-traps-check:
	@"$(PYTHON)" tools/ai_traps_check.py --selftest
	@"$(PYTHON)" tools/ai_traps_check.py

# ЭТАП 4Б: QuixBugs через `--diff-equiv` — АНАЛИТИЧЕСКИ, без прогона тестов.
# Главный инвариант звучимости: `false_equivalent == 0` (ни одна багованная пара
# не имеет права получить вердикт EQUIVALENT — ложное доказательство). Вторая
# половина — КОНТРОЛЬНАЯ и НЕ зависит от датасета: пары `(correct, correct)`
# обязаны давать EQUIVALENT (`false_diverged == 0`). Без датасета половина с 40
# парами ЧЕСТНО пропускается вслух, но контрольная половина выполняется ВСЕГДА —
# значит гейт не бывает вакуумным.
quixbugs-diff-check:
	@"$(PYTHON)" tools/quixbugs_diff_check.py --selftest
	@"$(PYTHON)" tools/quixbugs_diff_check.py

# ЭТАП 5: ИЗМЕРЕННАЯ матрица возможностей на РЕАЛЬНЫХ внешних задачах +
# сквозная «анатомия одной функции» из шести режимов. Правила те же, что в
# `cwe-twins-check` и `ai-traps-check`: (А) `SKIP` НЕ засчитывается за успех —
# нужны ОБЕ половины (bad пойман ТОЧНЫМ маркером И good ДОКАЗАН); (Б) режим
# движка назван в таблице (QF_LIA vs QF_BV), чтобы «доказано» не скрывало ЧЕМ.
real-cases-check:
	@"$(PYTHON)" tools/real_cases_check.py --selftest
	@"$(PYTHON)" tools/real_cases_check.py

# ШАГ 1 (барьер «вызов = SKIP»): ИНЛАЙНИНГ ВЫЗОВОВ ИЗ ТОГО ЖЕ ФАЙЛА.
# Гейт проверяет ПЯТЬ свойств, три из которых — про ЗВУЧИМОСТЬ: позитив
# доказывается, баг внутри хелпера опровергается ТОЧНЫМ контрпримером, КОЛЛИЗИЯ
# ИМЁН не даёт ложного PROVEN, прямая и взаимная рекурсия не роняют инструмент.
inline-check:
	@"$(PYTHON)" tools/inline_check.py --selftest
	@"$(PYTHON)" tools/inline_check.py

# ИНФРАСТРУКТУРНЫЙ ДОЛГ: прогон ОФИЦИАЛЬНОГО банка SMT-LIB НЕ был закреплён.
# Подкоманда `kernc smtlib` существовала, прогон делался (1104/1104, 1796/1796),
# но ни раннера, ни цели, ни can-fail кейса не было — регрессия в сверке
# `:status` осталась бы невидимой. Гейт закрывает это на ЗАКРЕПЛЁННОЙ выборке
# официальных файлов (SMT-LIB/benchmark-submission-2025, QF_S, CC-BY-4.0).
smtlib-bench-check:
	@"$(PYTHON)" tools/smtlib_bench_check.py --selftest
	@"$(PYTHON)" tools/smtlib_bench_check.py

# SMT-COMP PROOF-CHECKING TRACK: 4 теории ОФИЦИАЛЬНОГО SMT-LIB.
# `smtlib-bench-check` выше проверяет только СТРОКУ `sat/unsat` — это проверка
# решателя. Здесь проверяется ВЫВОД: на `UNSAT`-задачах Z3 обязан предъявить
# доказательство, которое разбирает и перепроверяет наш `proof_check.zig`
# (шаги, резолюции, Фаркаш, rewrite, ДЫРЫ). Плюс НАТИВНЫЙ `builtin_lia.zig`
# без Z3 на официальных QF_LIA-задачах со сверкой ответа с `:status`.
#
# ГЕЙТ НЕ ЗАЯВЛЯЕТ `trusted == 0`: ИЗМЕРЕНО — на официальном выводе QF_BV
# разбирается 7 616 шагов (0 дыр, 5 247 резолюций проверены), но 2 970 шагов
# остаются доверенными: правил для битовых векторов в чекере нет. Число
# печатается, а не подменяется.
smtlib-proof-check:
	@"$(PYTHON)" tools/smtlib_proof_check.py --selftest
	@"$(PYTHON)" tools/smtlib_proof_check.py

# ДЕФЕКТ #367: `--xray` для C не имел детектора переполнения ОБЫЧНОГО
# выражения (только размер аллокации). ИЗМЕРЕНО на официальной категории
# SV-COMP `signedintegeroverflow-regression`: было 0 из 10 unsafe.
# Гейт требует ОБЕ половины: находку на переполнении ВНУТРИ выражения И
# ЧИСТОТУ на четырёх ловушках, каждая из которых в первой версии детектора
# давала ЛОЖНОЕ обвинение (дефект #368: повышение до int, тип long,
# беззнаковое заворачивание, гард через `exit`).
xray-overflow-check:
	@"$(PYTHON)" tools/xray_overflow_check.py --selftest
	@"$(PYTHON)" tools/xray_overflow_check.py

# SV-COMP: 4 ОФИЦИАЛЬНЫЕ КАТЕГОРИИ + ВАЛИДАЦИЯ СВИДЕТЕЛЯ (Witness Validation).
# В SV-COMP вердикт НЕ засчитывается без ПОДТВЕРЖДЁННОГО свидетеля. Гейт
# собирает ИСПОЛНЯЕМЫЙ стенд на ОРИГИНАЛЬНОМ файле задачи (заглушки
# `__VERIFIER_*` + `reach_error`), компилирует `gcc -fsanitize=undefined,address
# -fno-sanitize-recover=all` и запускает со свидетелем: `UNSAFE` засчитывается
# ТОЛЬКО если сигнал СВОЕГО свойства подтверждён запуском. Краснит на ЛОЖНОЙ
# ТРЕВОГЕ (сигнал на `SAFE`), ЛОЖНОМ ДОПУСКЕ (`UNSAFE` без свидетеля), ВАКУУМЕ
# категории и несобравшемся стенде.
svcomp-witness-check:
	@"$(PYTHON)" tools/svcomp_witness_check.py --selftest
	@"$(PYTHON)" tools/svcomp_witness_check.py

# НАТИВНЫЙ ФРОНТЕНД `.zig` НА `std.zig.Ast` (БЕЗ Python): `kernc verify-zig`.
# Требует ОБЕ половины на нативном пути: `addGuarded`/`divOk` ДОКАЗАНЫ,
# `addWrapOk` (`+%`) и `satOk` (`+|`) доказаны с РОВНО 0 обязательств
# переполнения, `addBad` НАРУШЕН с контрпримером.
native-zig-ast-check:
	@bash tools/native_zig_ast_check.sh

# ФАЙЛОВЫЙ ВХОД ДЛЯ НАТИВНЫХ ТЕОРИЙ: `kernc theory <file>` вызывает нативные
# Zig-движки (`array_theory`, `abstract_interp`, `dtmc`) на ВНЕШНЕМ файле,
# а не на захардкоженных строках внутри `kernc audit`.
native-theories-file-check:
	@bash tools/native_theories_file_check.sh

# ОРАКУЛ ЖИВОГО PYTHON ПРОТИВ MBPP+: `[CRASH PATH]` проверяется ЗАПУСКОМ, а не
# таблицей тестов. `pass/pass` в MBPP+ значит «прошло ЕГО тесты», а не
# «падений нет»: измерено 3 решения, прошедших весь MBPP+, которые реально
# падают с ZeroDivisionError. Краснит на ЛОЖНОМ обвинении (Python не упал),
# НЕДОБОРЕ слепых пятен и ВАКУУМЕ.
mbpp-xray-check:
	@"$(PYTHON)" tools/mbpp_xray_check.py --selftest
	@"$(PYTHON)" tools/mbpp_xray_check.py

# Запрет ИИ-шаблонов в тексте/коммитах; легитимные упоминания MCP-клиентов
# (MCP-клиенты) НЕ ловятся.
ai-traces-check:
	@"$(PYTHON)" tools/ai_traces_check.py --selftest
	@"$(PYTHON)" tools/ai_traces_check.py

# ==== CI: ЕДИНЫЙ КОНТУР ПРОВЕРКИ ====
# Обязательный набор стадий. Красный CI = мержить нельзя.
# Найденные вручную дефекты #18/#23/#25/#26/#30/#32-#37 вернутся без этого.
ci:
	./tools/ci.sh

# НОЧНОЙ ЦИКЛ: полный CI + гейты точности + экзамен 12 карточек на ЛОКАЛЬНОЙ
# модели -> один отчёт в /var/tmp/kern-nightly/reports/<дата>.md.
# Ничего не коммитит и не тратит денег; облако — только `nightly-cloud` при ключе.
nightly:
	./tools/nightly.sh

nightly-fast:
	./tools/nightly.sh --fast

nightly-cloud:
	./tools/nightly.sh --cloud

# Быстрая проверка (без Lean и canfail) — для итераций.
ci-fast:
	./tools/ci.sh --fast

# ==== МАТЕМАТИЧЕСКИЙ ИНТЕЛЛЕКТ: ТЕОРИИ SMT (векторы 1-4, 8) ====

# Все 5 теорий одной командой: UNSAT-core, массивы, CHC/Horn, строки, CEGIS.
audit: build
	./zig-out/bin/kernc audit

# UNSAT CORE: локализация конфликтующей строки контракта.
localize:
	"$(PYTHON)" tools/run_filtered.py "UNSAT CORE"

# ТЕОРИЯ МАССИВОВ: аксиомы Маккарти, алиасинг, выход за границы.
arrays:
	"$(PYTHON)" tools/run_filtered.py "ARRAY"

# CHC / HORN: синтез инвариантов циклов через Z3 SPACER.
chc:
	"$(PYTHON)" tools/run_filtered.py "CHC"

# СТРОКИ (QF_S): path traversal, нуль-байт, regex.
strings:
	"$(PYTHON)" tools/run_filtered.py "STRINGS"

# CEGIS: синтез программы по спецификации (SyGuS).
cegis:
	"$(PYTHON)" tools/run_filtered.py "CEGIS"

# Весь математический контур тестами.
theories: localize arrays chc strings cegis
	@echo "=== ТЕОРИИ SMT: ВСЁ ПРОЙДЕНО ==="

# ==== СБОИ ПАМЯТИ И АТТЕСТАЦИЯ ====

# Инъекция аппаратных сбоев памяти (SIGBUS/SIGSEGV) — требует libc.
test-fault:
	$(ZIG) build test-fault

# Извлечь 32-байтный seed владельца из PEM (для подписи аттестации).
# Приватный ключ лежит ВНЕ репозитория: ~/kern_owner_private.pem
attest-key:
	@test -f $(HOME)/kern_owner_private.pem || { echo "[!] нет $(HOME)/kern_owner_private.pem"; exit 1; }
	@openssl pkey -in $(HOME)/kern_owner_private.pem -outform DER 2>/dev/null | tail -c 32 > .kern_seed.bin
	@echo "[OK] .kern_seed.bin (32 байта). НЕ КОММИТИТЬ!"

# Аттестовать эталонный образ и проверить сертификат.
attest: build attest-key
	./zig-out/bin/kernc attest sign tests/fixtures/valid_v1_3.kimg -k .kern_seed.bin -o attestation.cert
	./zig-out/bin/kernc attest verify tests/fixtures/valid_v1_3.kimg attestation.cert

# Бенчмарк инвариантов циклов (CHC/Horn, стиль SV-COMP loop-lit / TermCOMP).
chc-bench:
	$(ZIG) build bench-chc

# ==== DO-178C / ISO 26262: ПОКРЫТИЕ, КВАЛИФИКАЦИЯ, ГЕРМЕТИЧНОСТЬ ====

# Покрытие решений (self-instrumented: Zig 0.13 не умеет LLVM coverage).
# Печатает отчёт по инструментированным решениям и падает при < 95 %.
coverage:
	"$(PYTHON)" tools/coverage_check.py 100

# C-ABI: libkern.so + libkern.a + include/kern.h (встраивание без CLI).
lib:
	$(ZIG) build lib
	@echo "[OK] zig-out/lib/libkern.so + zig-out/include/kern.h"

# Демонстрация C-ABI из Python (ctypes).
# ==== ХАРДКОР-АУДИТ C-ABI (чистый C, строгие флаги) =========================
# Проверяет NULL-указатели, нулевые длины и многопоточность ЧЕРЕЗ РЕАЛЬНУЮ
# библиотеку (в тестовой сборке Zig ветка is_test замыкает compat.io(),
# поэтому tls_io там не проверяется в принципе).
c-abi-test: lib
	@mkdir -p build
	@zig cc -Wall -Wextra -Werror -pedantic -std=c11 -Iinclude \
		tests/c_abi_test.c -Lzig-out/lib -lkern -o build/kern_cabi_test
	@LD_LIBRARY_PATH=zig-out/lib build/kern_cabi_test

c-abi-threads: lib
	@mkdir -p build
	@zig cc -Wall -Wextra -Werror -pedantic -std=c11 -pthread -Iinclude \
		tests/c_abi_threads.c -Lzig-out/lib -lkern -o build/kern_cabi_th
	@LD_LIBRARY_PATH=zig-out/lib build/kern_cabi_th

capi-demo: lib
	"$(PYTHON)" examples/capi_demo.py

# Герметичная статическая сборка (x86_64-linux-musl) + проверка воспроизводимости.
hermetic:
	$(ZIG) build hermetic
	@sha256sum zig-out/bin/kernc-hermetic
	@file zig-out/bin/kernc-hermetic | cut -c1-90

# Двухшаговая схема: контент-коммит N -> make seal -> коммит N+1 только
# с артефактами аттестата (attests_commit = N). `--check` принимает HEAD/HEAD~1.
seal: hermetic
	@"$(PYTHON)" tools/slsa_provenance.py --no-build
	@"$(PYTHON)" tools/slsa_provenance.py --check

# ШАГ 0K.4: поиск секретов в отслеживаемых файлах (ключи провайдеров,
# приватные ключи PEM). Совпадения печатаются РЕДАКТИРОВАННЫМИ.
secrets-check:
	@"$(PYTHON)" tools/secrets_check.py --selftest
	@"$(PYTHON)" tools/secrets_check.py

# ШАГ 0K.6: один вход, два прогона -> один вердикт (решатель детерминирован).
determinism-check:
	@"$(PYTHON)" tools/determinism_check.py

# ШАГ 0K.8: версия из src/main.zig обязана иметь раздел в CHANGELOG.
changelog-check:
	@"$(PYTHON)" tools/changelog_check.py

# ШАГ 0K.7: lean-toolchain и formal/mathlib.lock совпадают с установленным.
lean-pin-check:
	@"$(PYTHON)" tools/lean_pin_check.py

# ШАГ 0K.9: документы доверия на месте и отпечаток ключа совпадает с файлом.
trust-docs-check:
	@"$(PYTHON)" tools/trust_docs_check.py

# ШАГ 0K.12: порог производительности (медиана 15 прогонов kernc prove).
# Базовая линия: docs/evidence/bench_baseline.json (обновить: --update).
perf-check:
	@"$(PYTHON)" tools/perf_check.py

# ШАГ 0J: библиография как данные — ключи, ссылки файл:строка, теоремы, статусы.
citations-check:
	@"$(PYTHON)" tools/citations_check.py --selftest
	@"$(PYTHON)" tools/citations_check.py

# ШАГ 0K.2: проверка аттестата ВНЕШНИМ ключом — публичный ключ лежит в
# репозитории (`docs/keys/kern-owner.pub`), приватный не нужен, `$HOME` не
# используется. Именно это делает утверждение «attestation ✓» проверяемым
# кем угодно, а не только владельцем машины.
verify-attestation:
	@"$(PYTHON)" tools/verify_attestation.py

# Что изменено и что из этого сгенерировано (а не написано руками).
status:
	@git status --short
	@echo "---"
	@echo "generated: docs/evidence/*.log, docs/facts.json — commit after make sync/evidence"

# Долгоживущая фаззинг-кампания: 1 000 000 мутаций (0 паник — критерий).
fuzz-1m:
	$(ZIG) build bench-fuzz-ast

# ==== ИССЛЕДОВАТЕЛЬСКИЕ НАПРАВЛЕНИЯ ====

# Слабые модели памяти: литмус-тесты SB/MP (TSO vs ARM64).
litmus:
	"$(PYTHON)" tools/run_filtered.py "LITMUS"

# Конколическое исполнение (гибрид фаззинга и символьного движка).
concolic:
	"$(PYTHON)" tools/run_filtered.py "CONCOLIC"

# Вероятностный модел-чекинг DTMC/PCTL.
dtmc:
	"$(PYTHON)" tools/run_filtered.py "DTMC"

# ФИЗИЧЕСКИЙ ОРАКУЛ DTMC (шаг D плана): аналитика ядра против РЕАЛЬНОЙ
# симуляции. Модель против модели — вакуум; здесь 10 000 случайных блужданий
# по той же матрице обязаны совпасть с аналитической P в пределах 4*sigma,
# плюс невакуумность (P не 0 и не 1) и негативный контроль (неверное
# значение отвергается) — без них сравнение фиктивно.
oracle-dtmc-check: build
	"$(PYTHON)" tools/oracle_dtmc_check.py

# ШАГ D: ФИЗИЧЕСКИЙ ОРАКУЛ ReDoS. Нативный анализ `redos.zig` против РЕАЛЬНОГО
# движка Python: каждая регулярка прогоняется `re.fullmatch` в ИЗОЛИРОВАННОМ
# процессе с жёстким таймаутом, и классифицируется (подтверждено / ложное
# обвинение / пропуск / граница). Плюс fail-closed проверка (#385): синтаксис
# вне подмножества парсера обязан быть SKIP, а не «ДОКАЗАНО».
oracle-redos-check: build
	"$(PYTHON)" tools/oracle_redos_check.py

# ШАГ D: ФИЗИЧЕСКИЙ ОРАКУЛ absint. Абстрактный инвариант линейного цикла против
# РЕАЛЬНОГО прогона цикла в Python: каждое наблюдённое значение на входе цикла
# обязано лежать в инварианте, а значение выхода — в exit_state. Абстрактный
# результат, НЕ содержащий реального значения, — это ложь (unsound).
oracle-absint-check: build
	"$(PYTHON)" tools/oracle_absint_check.py

# ШАГ D: ФИЗИЧЕСКИЙ ОРАКУЛ CHC/Horn. Вердикт ядра (`sat` = инвариант есть,
# `unsat` = инварианта нет) против РЕАЛЬНОГО прогона цикла: цикл детерминирован,
# поэтому один прогон — это вся траектория, и расхождение в любую сторону есть
# ошибка (ложное доказательство или ложная тревога).
oracle-chc-check: build
	"$(PYTHON)" tools/oracle_chc_check.py

# ШАГ D: ФИЗИЧЕСКИЙ ОРАКУЛ ПУТЕЙ. Санитайзер KERNFS (`validatePath`) против
# РЕАЛЬНОЙ файловой системы: в песочнице создаётся канарейка ВНЕ корня, и для
# каждого пути делается настоящая попытка `open(root + path)`. Отказ считается
# НЕСУЩИМ только если наивная конкатенация реально читает канарейку.
oracle-string-check: build
	"$(PYTHON)" tools/oracle_string_check.py

# ШАГ D: ФИЗИЧЕСКИЙ ОРАКУЛ НЕВМЕШАТЕЛЬСТВА (2-Safety). Статический taint-анализ
# (`kernc theory` с формой `nonint`) сверяется с РЕАЛЬНЫМ временем: настоящие
# `constantTimeEqual` и `earlyExitEqual` на 4096-байтовом секрете, отличающемся
# в РАЗНЫХ ПОЗИЦИЯХ. Это СТАТИСТИЧЕСКИЙ оракул (шум планировщика ОС): минимум
# из N прогонов, порог с запасом, доказательством не объявляется.
oracle-noninterference-check: build
	"$(PYTHON)" tools/oracle_noninterference_check.py

# Абстрактная интерпретация (интервалы + widening/narrowing).
absint:
	"$(PYTHON)" tools/run_filtered.py "ABSINT"

# Нелинейная арифметика (QF_NRA) и кванторы (E-matching).
nra:
	"$(PYTHON)" tools/run_filtered.py "NRA|QUANT"

# Невмешательство / гиперсвойства (сайд-каналы, constant-time).
noninterference:
	"$(PYTHON)" tools/run_filtered.py "NONINTERFERENCE"

# ReDoS-анализ регулярных выражений (CWE-1333).
redos:
	"$(PYTHON)" tools/run_filtered.py "REDOS"

# Кросс-архитектурная проверка: ARM64 (выравнивание) + POWERPC64 (big-endian).
cross-arch:
	./tools/cross_arch_test.sh

# Весь исследовательский контур.
research: litmus concolic dtmc absint nra noninterference redos
	@echo "=== ИССЛЕДОВАТЕЛЬСКИЙ КОНТУР: ВСЁ ПРОЙДЕНО ==="

# BINARY-LEVEL SOUNDNESS: дифференциальный translation validation +
# constant-time на ассемблере + дизассемблирование финального бинарника.
binlevel:
	./tools/binlevel_verify.sh

# Только семантический зонд (дайджест одного уровня оптимизации).
probe:
	"$(PYTHON)" tools/probe_check.py

# Детерминированный симуляционный тест (VOPR-стиль, как TigerBeetle).
# Тот же сид → та же история на любой машине. Инварианты I1-I4 + I5 (гонки).
sim:
	$(ZIG) build sim-seeds
	@echo "--- конкурентность (I5) ---"
	$(ZIG) build sim-threads

# ОС-стресс: пайпы, spawn-флуд, инъекция сбоев (границы «клея с ОС»).
os-stress:
	$(ZIG) test --dep compat -Mroot=src/test_root.zig -Mcompat=src/compat.zig --test-filter "ОС-СТРЕСС"

# Сигнальный флуд: каскадный штурм сигналами (внешние сигналы во время работы).
flood:
	"$(PYTHON)" tools/os_signal_flood.py

# Независимая проверка выводов Z3 (Python, структурная + гигиена связываний).
proof-check:
	"$(PYTHON)" tools/proof_checker.py

# ДЕФЕКТ #344: три тождества EVM из Yellow Paper обязаны иметь ДОВЕРЕННОЕ
# доказательство (`trusted: 0 | holes: 0`), а не «решатель сказал».
evm-proof-check: build
	@"$(PYTHON)" tools/evm_proof_check.py

# ДЕФЕКТ #342: `@kern:lang evm` — РАБОЧИЙ фронтенд, а не мёртвая строка таблицы.
# Проверка ДВУСТОРОННЯЯ: с директивой EVM-семантика (усечение) доказывается,
# без неё тот же код ОБЯЗАН нарушить контракт (иначе директива ничего не меняет).
evm-lang-check: build
	@"$(PYTHON)" tools/evm_lang_check.py --selftest
	@"$(PYTHON)" tools/evm_lang_check.py

# Diff-Disasm: ассемблер Debug vs ReleaseFast — не вырезал ли оптимизатор
# критические проверки (защита от Dead Code Elimination).
disasm:
	"$(PYTHON)" tools/diff_disasm.py

# SLSA Provenance: аттестат цепочки сборки (бинарник ↔ коммит ↔ команда).
slsa:
	"$(PYTHON)" tools/slsa_provenance.py --no-build
	@"$(PYTHON)" tools/slsa_provenance.py --check

# Design by Contract: контракты @deal -> SMT-LIB -> вердикт Z3.
deal:
	"$(PYTHON)" tools/deal_contracts.py

# Нормативный пакет Tool Qualification (DO-330 / EAL7).
cert:
	@echo "=== TOOL QUALIFICATION PACKAGE ==="
	@ls -1 formal/certification/
	@echo
	@# ДЕФЕКТ #43 (найден can-fail): префикс `@` ГЛУШИЛ ошибку — при
	@# отсутствии файла цель оставалась ЗЕЛЁНОЙ. Теперь файлы проверяются.
	@for f in TRACEABILITY_MATRIX.md TOR.md TAS.md SOUNDNESS_ARGUMENT.md \
	          SECURITY_TARGET.md KNOWN_LIMITATIONS.md; do \
	  test -s "formal/certification/$$f" || { echo "[!] ОТСУТСТВУЕТ или пуст: $$f"; exit 1; }; \
	done
	@n=$$(grep -c '^| TOR-' formal/certification/TRACEABILITY_MATRIX.md); \
	 echo "Требований в матрице трассируемости: $$n"; \
	 test "$$n" -gt 0 || { echo "[!] матрица трассируемости ПУСТА"; exit 1; }

# Сводный аттестационный манифест: каждая строка — РЕАЛЬНЫЙ прогон.
# Если проверка невозможна — печатается NOT RUN (не «PASS»).
audit-manifest:
	@chmod +x tools/audit_manifest.sh
	@./tools/audit_manifest.sh

# MBPP+ через API (генерация + официальная оценка EvalPlus).
mbpp: 
	"$(PYTHON)" tools/humaneval_api.py --dataset mbpp --model $${MODEL_NAME:?задайте MODEL_NAME=<модель>} \
		--out samples_mbpp.jsonl --workers 8
	./.venv-evalplus/bin/python -m evalplus.evaluate --dataset mbpp --samples samples_mbpp.jsonl

kimg-grep-check: zig-out/bin/kernc
	@bash tools/kimg_grep_check.sh

wasm-check:
	@bash tools/wasm_check.sh

dst-check:
	@bash tools/dst_check.sh

homeostatic-heal-check:
	@bash tools/heal_check.sh

opt-diff-check:
	@bash tools/opt_diff_check.sh

concolic-check:
	@bash tools/concolic_check.sh

translation-val-check:
	@python3 tools/translation_val_check.py

evo-fuzz-check:
	@python3 tools/evo_fuzzer.py

parser-security-check:
	@bash tools/parser_security_check.sh

hadamard-check:
	@python3 examples/hadamard_matrix.py

bench-simd8:
	@$(ZIG) build-exe src/bench_simd8.zig -O ReleaseFast -femit-bin=/tmp/bench8 >/dev/null 2>&1 && /tmp/bench8
