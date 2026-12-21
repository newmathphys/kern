#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""KERN: РЕЕСТР ЦЕЛЕЙ (K5) + ПРЕДОХРАНИТЕЛЬ.

ЗАЧЕМ. Цель Makefile может быть:
  CHECK      — проверка: имеет утверждение и ОБЯЗАНА уметь падать
               (требуется can-fail кейс);
  MEASURE    — измерение: только печатает, упасть НЕ МОЖЕТ
               (это не дефект, но и не доказательство);
  BUILD      — сборка артефакта (уровень L0: компилируется);
  META       — служебная (help/clean/venv);
  EXTERNAL   — требует внешней среды (qemu, docker, API-ключ).

ПРЕДОХРАНИТЕЛЬ (K3.3): если в Makefile появилась цель, которой НЕТ в реестре,
скрипт падает с ненулевым кодом. Так новая проверка не сможет появиться
«молча» — её придётся классифицировать, а значит решить, как её проверять.

Запуск:  python3 tools/registry.py            — отчёт + предохранитель
         python3 tools/registry.py --json     — машинно-читаемый отчёт
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# --- КЛАССИФИКАЦИЯ (единственный источник правды) --------------------------
# CHECK требует can-fail кейса. Остальные категории — нет.
CLASS = {
    # --- проверки: есть утверждение -----------------------------------------
    "golden": "CHECK", "build": "CHECK", "test": "CHECK", "test-next": "CHECK",
    # ДЕФЕКТ #288: это НЕ CHECK. `artifact-check*` сверяет релизный артефакт с
    # объявленным в README хешем; объявление существует только в релизе (#250
    # убрал хардкод, который дрейфовал). Ломать его в canfail нечем: без
    # объявления цель выходит с 1 всегда, и «доказательство невакуумности»
    # доказывало бы отсутствие ворот. Класс BUILD — честное имя.
    "artifact-check": "BUILD", "artifact-check-offline": "BUILD",
    "contracts": "CHECK",
    "contracts-json": "CHECK",
    "contracts-lock-check": "CHECK",
    "diff-equiv": "CHECK",
    "self-verify": "CHECK",
    "edge-cases": "CHECK",
    "audits": "CHECK",
    # ДЕФЕКТ #470: потолок RLIMIT_AS у подпроцессов аудита (проверяется
    # настоящими подпроцессами: OOM, смерть по сигналу, не-памятный сбой).
    "audits-mem-check": "CHECK",
    # ДЕФЕКТ #474: `PROVEN` в таблице доказательств обязан нести число
    # доверенных шагов пруф-чекера (иначе две претензии под одним словом).
    "evidence-trust": "CHECK",
    # #B1 (P0-звучность, полевой прогон RII VPN): несколько `@kern:ensures` —
    # КОНЪЮНКЦИЯ, а не «последняя выигрывает».
    "multi-ensures-check": "CHECK",
    # #B4 (P1): 9/9 инструментов `kerna mcp` + все флаги экстрактора в диспетчере.
    "mcp-all-tools-check": "CHECK",
    # ДЕФЕКТ #475: точность `--xray` измеряется машинно (clean=0, buggy=5/5,
    # known_fp=ретаргет). Ложное обвинение хуже пропуска.
    "xray-precision": "CHECK",
    # ДЕФЕКТ #477: ратчет «подпроцесс без таймаута». Единый шлюз — tools/spawn.py
    # (таймаут всегда, z3 в PATH, названные исходы 124/125).
    "spawn-check": "CHECK",
    # ДЕФЕКТ #483: машинный ABI аудита (`--xray-json`): схема, чистый stdout,
    # тождество воронки. Ломающее изменение схемы обязано поднять версию.
    "abi-check": "CHECK",
    # #485: карта CHECK-целей обязана совпадать с реестром (генерируется из него).
    "capability-map-check": "CHECK",
    # #487: лог мутаций сверяется с facts.json и README (машинный владелец).
    "mutate-log-check": "CHECK",
    "kern-scan-check": "CHECK",
    "license-header-check": "CHECK",
    "kerna-check": "CHECK",
    # сборка бинаря — не проверка: своих обязательств не имеет (BUILD).
    "kerna-build": "BUILD",
    # #496: упаковка архива — тоже сборка, своих обязательств нет.
    "kerna-dist": "BUILD",
    "license-header-selftest": "META",
    # #492: витрина = ИЗМЕРЕНИЕ (показ), не проверка: своих обязательств нет.
    "tour": "MEASURE",
    # #488: витрина Этапа 4 — сертификат проверяется БЕЗ решателя у получателя.
    "pcc-offline-check": "CHECK",
    # #485: генератор карты — инструмент сопровождения, не гейт.
    "capability-map": "META",
    # #688: `artifacts` — ГЕНЕРАТОР артефактов (sync -> contract -> transfer),
    # инструмент сопровождения; гейтом является его симметричная проверка.
    "artifacts": "META",
    # #688/#689: `artifacts-check` — АГРЕГАТ (`sync-check` + `contract-check` +
    # пакет `--check`). Класс META, а не CHECK, и это НЕ ослабление: падение
    # агрегата = ИЛИ падений его частей, а КАЖДАЯ часть уже имеет свой кейс
    # (`contract-guard`, `transfer-guard`, а `sync-check` стерегут гейты статуса).
    # ПОЧЕМУ не CHECK: кейс, доказывающий падение агрегата, неизбежно задевает
    # пишущие проверки внутри (`sync-check` пишет и сравнивает), и дерево
    # остаётся ГРЯЗНЫМ (ИЗМЕРЕНО: `ГРЯЗНЫХ 1`, файлы `TRANSFER/INDEX.json`,
    # `MANIFEST.sha256`). То есть кейс мерил бы побочный эффект, а не гейт.
    "artifacts-check": "META",
    # #487: самопроверка стража лога (5 видов поломки на синтетике).
    "mutate-log-selftest": "META",
    "sarif-check": "CHECK",
    "hook-check": "CHECK",
    "mcp-selftest": "CHECK",
    "kimg-deflate": "CHECK",
    "version-check": "CHECK",
    # 0K.2/0K.3: аттестат проверяется внешним ключом из репозитория;
    # кейс `attest-sig-missing` доказывает, что проверка умеет падать.
    "verify-attestation": "CHECK",
    "secrets-check": "CHECK",
    "determinism-check": "CHECK",
    "changelog-check": "CHECK",
    "lean-pin-check": "CHECK",
    "trust-docs-check": "CHECK",
    "perf-check": "CHECK",
    "citations-check": "CHECK",
    "axes-check": "CHECK",
    "ledger-check": "CHECK",
    "graph-check": "CHECK",
    "storage-check": "CHECK",
    "kimg-cli-check": "CHECK",
    "quixbugs-replay": "CHECK",
    "codecheck": "CHECK",
    "anti-self-deception-check": "CHECK",
    "conformance-check": "CHECK",
    "advisory-check": "CHECK",
    "llms-check": "CHECK",
    "status-check": "CHECK",             # шаг C: снимок состояния == facts+реестр+журнал
    "charter-check": "CHECK",            # шаг E: законы устава доказаны + сверены с ядром
    "evidence-freshness": "CHECK",       # шаг F3 (#333): лог не отстал от дерева
    "temp-isolation-check": "CHECK",     # шаг N2: /tmp изолирован, замок не тронут
    "en-surface-check": "CHECK",         # #769: проза EN-поверхностей без кириллицы
    "flake-check": "CHECK",             # F2: цель с разными вердиктами = B(1,1)
    "lang-semantics-check": "CHECK",    # шаг I: таблица семантики полна
    "arith-semantics-check": "CHECK",
    "c-types-check": "CHECK",
    "div-guards-check": "CHECK",
    # ИСПЫТАНИЕ 3: «зелёный pytest != верный код». Каждая мутация тела обязана
    # ВЫЖИТЬ за спиной обычного `pytest` и быть УБИТОЙ `kern` с контрпримером;
    # честные оригиналы обязаны проходить без ложных срабатываний. Проверка
    # ВОЗМОЖНОСТИ (измеряет слепое пятно тестов и его закрытие), поэтому CHECK.
    "pytest-blind-check": "CHECK",     # Испытание 3: выжившие мутанты за спиной pytest
    "pytest-blind-selftest": "META",   # мета: ослабленный гейт обязан краснеть
    # ИСПЫТАНИЕ 1: дифференциальная проверка ЗВУЧИМОСТИ перевода против живых
    # компиляторов (gcc/rustc/node) — проверка ВОЗМОЖНОСТИ (перевод совпадает с
    # компилятором И floor-ловушка класса #349 не проходит), поэтому CHECK.
    "translator-diff-check": "CHECK",
    "translator-diff-selftest": "META",   # мета: неверное ожидание обязано валить гейт
    "claims-audit": "CHECK",
    "arith-zig-ref-check": "CHECK",
    "explain-hypotheses-check": "CHECK",
    "hypotheses-corpus-check": "CHECK",
    "verify": "CHECK", "attack": "CHECK", "lean": "CHECK", "memcheck": "CHECK",
    "ubsafe": "CHECK", "stress-kimg": "CHECK", "smt-stress": "CHECK",
    "align": "CHECK", "avalanche": "CHECK", "bench-json": "CHECK", "pool": "CHECK", "semantic-gap": "CHECK",
    # ИЗМЕРЯЕТ throughput BLAKE3-SIMD-8 (не доказательство): падать «как гейт» не может -> MEASURE
    "bench-simd8": "MEASURE",
    "audit": "CHECK", "localize": "CHECK", "arrays": "CHECK", "chc": "CHECK",
    "strings": "CHECK", "cegis": "CHECK", "theories": "CHECK", "test-fault": "CHECK",
    "attest-key": "CHECK", "attest": "CHECK", "coverage": "CHECK", "fuzz-1m": "CHECK",
    "litmus": "CHECK", "concolic": "CHECK", "dtmc": "CHECK", "absint": "CHECK",
    "nra": "CHECK", "noninterference": "CHECK", "redos": "CHECK", "binlevel": "CHECK",
    "sim": "CHECK", "os-stress": "CHECK", "flood": "CHECK", "proof-check": "CHECK",
    "lia-diff": "CHECK",
    "proof-tamper": "CHECK",
    # v2.9: контракт --json на собранном бинаре (CI/MCP) — это CHECK-цель.
    "json-contract": "CHECK",
    # #558: мост Lean<->Zig проверяется ИСЧЕРПАНИЕМ конечного домена (40 входов);
    # невакуумность — `lean-zig-bridge-selftest` (подмена строки обязана ловиться).
    "lean-zig-bridge": "CHECK",
    # самотест моста — мета-проверка (подмена строки обязана ловиться)
    "lean-zig-bridge-selftest": "META",
    "tree-lock": "CHECK",
    "binary-audit": "CHECK",
    "bitrot-chaos": "CHECK",
    "pcc-check": "CHECK",
    "xray-check": "CHECK",
    "xray-asi-check": "CHECK",  # #467/ASI: brace-less `if` не «проглатывает» тело
    # Шаг 7: замок мутаций харнесса (маркер активной мутации виден гейту).
    "mutation-lock-check": "CHECK",
    "l5-duel-check": "CHECK",
    "kernx-polygon5-check": "CHECK",
    "ecosystem-check": "CHECK",
    "scorecard-check": "CHECK",
    "metrics-guard": "CHECK",
    # окно №38: ворота ночного контура и пакет переноса. hunt-gates и transfer-check
    # ОБЯЗАНЫ уметь падать (их can-fail кейсы ниже); transfer-bundle только собирает
    # пакет — падать ему нечем, поэтому META.
    "hunt-gates": "CHECK",
    "transfer-check": "CHECK",
    "contract": "META",   # только собирает страницу
    "contract-check": "CHECK",  # обязана уметь падать (кейс contract-guard)
    "evidence-index": "META",
    "evidence-index-check": "CHECK",  # кейс evidence-index-guard
    "hero-path": "META",
    "hero-path-check": "CHECK",  # кейс hero-path-guard
    "matrix": "META",
    "matrix-check": "CHECK",  # кейс matrix-guard
    "transfer-bundle": "META",
    # Ступень 2 QuixBugs: AST-guided живой прогон. Утверждение — «расхождение
    # ловится, идентичные версии не обвиняются»; негативный контроль внутри
    # цели доказывает, что она способна упасть.
    "trace-check": "CHECK",
    # Сквозной стенд «KERN против ИИ»: утверждение — «обман, который видит
    # KERN, реально ловится, и исправление доказуемо». Негативный контроль —
    # canfail-кейс ломает детектор, стенд ОБЯЗАН покраснеть.
    "ai-demo": "CHECK",
    "gen-tests-check": "CHECK",
    "simplify-check": "CHECK",
    "bounds-check": "CHECK",
    "loop-check": "CHECK",
    "state-inv-check": "CHECK",
    "orphan-gates-check": "CHECK",    # #633: неподключённые проверки под контролем
    # #652: тег без релиза / релиз без ассетов. Офлайн-контракт — CHECK (в ci-fast),
    # живая проверка — EXTERNAL: она ходит в api.github.com, и её место в
    # пост-релизном шаге, а не в офлайн-конвейере (иначе курица и яйцо при bump).
    "release-assets-check": "CHECK",
    "release-assets-online": "EXTERNAL",
    # #656: подпись бинарника на странице песочницы (байты == сборка == манифест).
    "playground-check": "CHECK",
    "playground": "BUILD",
    # #668: очная дуэль 12 раундов. Класс CHECK — иначе CASE_TARGET/canfail её
    # проигнорируют, и стенд сам окажется «проверкой без доказательства».
    "head-to-head-check": "CHECK",
    # #705: кортежи и 4 макро-закона (AST-проекция компонент). Класс CHECK.
    "tuple-macros-check": "CHECK",

    "sabotage-guard": "CHECK",          # #628: маркеры диверсии canfail не в src/
    "tools-laws-check": "CHECK",        # #623: законы @kern: на своих функциях доказаны
    "proven-regressions-check": "CHECK",
    # #345: бюджет DAG-движка — CHECK (три исхода, невакуумность доказана
    # canfail-кейсом `dag-budget-check`).
    "dag-budget-check": "CHECK",
    "presets-check": "CHECK",
    "arbitrage-check": "CHECK",
    "double-spend-check": "CHECK",
    "ffi-bridge-check": "CHECK",
    "sql-policy-check": "CHECK",
    "pricing-matrix-check": "CHECK",
    "anti-cheat-check": "CHECK",
    "mcp-audit-check": "CHECK",
    "noninterference-check": "CHECK",
    "belnap-swarm-check": "CHECK",
    "belnap-check": "CHECK",          # окно №2: нативная B4 (kernc belnap) == модель пар
    "full-spectrum-check": "CHECK",   # окно №5: корпус 70/70 + байтовая сверка витрин
    "unsat-core-check": "CHECK",      # окно №6: нативное ядро несовместности на файле
    "heal-index-check": "CHECK",      # окно №7: ремонт сдвинутого гарда границы
    "xray-none-check": "CHECK",      # окно №9: детекция разыменования None
    "live-replay-check": "CHECK",    # окно №16: Live Replay по модели Z3
    "law-hunter-check": "CHECK",      # окно №78: тихие баги на публичном API (derive-ord, eq-hash)
    "api-hunt-check": "CHECK",        # ствол z3-alloc: свидетели переполнения размеров
    "action-firewall-check": "CHECK",
    "rag-conflict-check": "CHECK",
    "rlvr-oracle-check": "CHECK",
    "audit-repo-check": "CHECK",
    "bug-hunt-check": "CHECK",
    "html-canvas-check": "CHECK",
    "fuzz-corpus-check": "CHECK",
    "wasm-check": "CHECK",
    "kimg-grep-check": "CHECK",
    "dst-check": "CHECK",
    "homeostatic-heal-check": "CHECK",
    "opt-diff-check": "CHECK",
    "concolic-check": "CHECK",
    "translation-val-check": "CHECK",
    "evo-fuzz-check": "CHECK",
    "parser-security-check": "CHECK",
    "hadamard-check": "CHECK",
    "polyglot-7-check": "CHECK",
    "float-nan-check": "CHECK",
    "string-contracts-check": "CHECK",
    "disasm": "CHECK", "slsa": "CHECK", "deal": "CHECK", "cert": "CHECK",
    "svg-check": "CHECK", "evidence-gate": "CHECK",
    "audit-manifest": "CHECK", "fd-check": "CHECK", "canfail": "CHECK",
    "adversarial": "CHECK", "telemetry": "CHECK", "evidence": "CHECK",
    "telemetry-quick": "CHECK", "evidence-fast": "CHECK",
    "guardrail": "CHECK",
    "run-example": "META",   # демонстрация (не проверка); свой can-fail не нужен
    "contracts-lock": "META",  # ЗАПИСЬ замка (не проверка); проверяет contracts-lock-check
    "canfail-anchors": "META",  # быстрый пре-флайт якорей (дефект #113)
    "canfail-selftest": "META",
    "metrics-guard-selftest": "META",   # мета: проверяет сам страж чисел
    "llms-selftest": "META",            # мета: генератор llms.txt из facts.json (#311)
    "status-doc": "META",                # мета: генератор docs/STATUS.md (шаг C)
    "status-selftest": "META",           # мета: числа STATUS не захардкожены (шаг C)
    "charter-selftest": "META",          # мета: сломанный закон валит устав (шаг E)
    "junit": "META",                     # мета: отчёт в формате чужого CI (шаг F1)
    "junit-selftest": "META",            # мета: XML валиден и падение попадает в отчёт
    "evidence-freshness-selftest": "META",  # мета: устаревшее свидетельство ловится (#333)
    "temp-isolation-selftest": "META",      # мета: общий путь и замок с $$ ловятся (N2)
    "flake-selftest": "META",               # мета: T и B различаются (F2)
    "lang-semantics-selftest": "META",      # мета: пропажа языка ловится (I)
    "arith-zig-ref-selftest": "META",   # мета: сверка адаптеров деления с эталоном Zig (#317)            # мета: генератор llms.txt из facts.json (#311)
    # #470: мета — без потолка памяти исходы обязаны измениться (иначе вакуум).
    "audits-mem-selftest": "META",
    # #474: мета — гейт обязан краснеть на трёх видах поломки и на пустой таблице.
    "evidence-trust-selftest": "META",
    # #477: мета — шлюз проверяется ТРЕМЯ исходами настоящими подпроцессами.
    "spawn-selftest": "META",
    # #483: мета — валидатор ABI обязан отказывать на 6 видах поломки.
    "abi-selftest": "META",
    # #484 / этап 3: дифференциальный аудит (что стало хуже между версиями).
    "audit-delta": "META",
    "audit-delta-selftest": "META",
    # ШАГ 2 ПЛАНА ROI: проверка ОБЪЯВЛЕННОГО ИНТЕРФЕЙСА GitHub Action
    # (action.yml + образец examples/ci/kern-gate.yml). Это CHECK, а не META:
    # ворота доказываются ИСПОЛНЕНИЕМ шагов (сухой прогон на локальном
    # источнике релиза), а can-fail кейс `action-doctor` снимает вызов доктора
    # и требует, чтобы гейт ПОКРАСНЕЛ на «rc=2 вместо 0» — то есть проверено
    # не «файл разобран», а «поведение измерено».
    "action-check": "CHECK",
    # ИСПЫТАНИЕ 3 полевых испытаний v2.8.2: сквозной прогон ВОСЬМИ уровней
    # на реальном внешнем проекте. Проверка ПОВЕДЕНИЯ (каждый уровень печатает
    # rc и факт), способность краснеть доказана самим сценарием: уровень
    # краснеет, если PR-гейт не блокирует внесённый баг или «починка» отклонена.
    # CHECK, а не META: ворота доказываются ИСПОЛНЕНИЕМ восьми уровней, а can-fail
    # кейс `pilot-gate-blind` ослепляет PR-гейт и требует, чтобы уровень 3
    # ПОКРАСНЕЛ (иначе «блокировка регресса» — обещание, а не проверка).
    "pilot-e2e-check": "CHECK",
    # #482: мета — лок НА ДЕРЕВО: одно дерево BUSY (#88b цел), другое свободно.
    "mutation-lock-selftest": "META",
    "sync": "META",                     # синхронизация facts.json + якорей
    "sync-check": "META",               # проверка якорей (CI)
    "docs-parity": "META",              # EN/RU-факты
    # ДЕФЕКТ #335: полнота EN-журнала дефектов. Тот же класс, что docs-parity —
    # проверка ДОКУМЕНТА, а не возможности; сверяет множества номеров записей
    # в RU и EN (в обе стороны), потому что дефект, живущий только по-русски,
    # для внешнего читателя не записан вовсе.
    "journal-parity-check": "META",
    # ДЕФЕКТ #350: текст устава против измерения `charter_check.py`. Тот же класс,
    # что docs-parity/journal-parity — проверка ДОКУМЕНТА, поэтому META.
    "charter-text-check": "META",
    # ДЕФЕКТ #354: README релиза ссылался на `docs/PLAN_v2.7.1.md`, которого
    # никогда не существовало. Проверка ДОКУМЕНТА против файловой системы,
    # поэтому META (тот же класс, что journal-parity и charter-text).
    "readme-link-check": "META",
    # ЭТАП 3: парный бенчмарк NIST Juliet-style (bad vs good) по девяти классам
    # MITRE CWE. Это проверка ВОЗМОЖНОСТИ движков (найти `bad` И не обвинить
    # `good`), поэтому CHECK.
    "cwe-twins-check": "CHECK",
    # ЭТАП 4А: полигон ИИ-ловушек — проверка ВОЗМОЖНОСТИ перехватить шесть
    # классов обмана точным маркером, поэтому CHECK.
    "ai-traps-check": "CHECK",
    # ЭТАП 4Б: инвариант звучимости QuixBugs (`false_equivalent == 0`) плюс
    # контрольная половина (ложный DIVERGED == 0), поэтому CHECK.
    "quixbugs-diff-check": "CHECK",
    # ЭТАП 5: матрица возможностей на реальных задачах + анатомия.
    "real-cases-check": "CHECK",
    # ШАГ 1: инлайнинг вызовов из того же файла — проверка ВОЗМОЖНОСТИ
    # (доказать через вызов И не соврать на коллизии имён), поэтому CHECK.
    "inline-check": "CHECK",
    # ИНФРАСТРУКТУРНЫЙ ДОЛГ: сверка `:status` официального банка SMT-LIB с
    # ответом решателя. Проверка ВОЗМОЖНОСТИ (решатель умеет решать
    # официальные задачи и не врёт о решении), поэтому CHECK.
    "smtlib-bench-check": "CHECK",
    # ДЕФЕКТ #367: `--xray` ловит переполнение ВНУТРИ выражения. Проверка
    # ВОЗМОЖНОСТИ (детектор существует и не даёт ложных обвинений), CHECK.
    "xray-overflow-check": "CHECK",
    # SMT-COMP Proof-Checking Track: 4 теории ОФИЦИАЛЬНОГО SMT-LIB, независимый
    # разбор вывода Z3 нашим `proof_check.zig` + нативный `builtin_lia`.
    # Проверка ВОЗМОЖНОСТИ (решатель не врёт о решении, вывод разбирается,
    # дыр нет), поэтому CHECK.
    "smtlib-proof-check": "CHECK",
    # SV-COMP: 4 ОФИЦИАЛЬНЫЕ КАТЕГОРИИ + ВАЛИДАЦИЯ СВИДЕТЕЛЯ. Проверка
    # ВОЗМОЖНОСТИ (вердикт `UNSAFE` подтверждается ВНЕШНИМ валидатором —
    # компилятором и запуском свидетеля на ОРИГИНАЛЬНОМ файле задачи), CHECK.
    "svcomp-witness-check": "CHECK",
    # НАТИВНЫЙ ФРОНТЕНД `.zig` НА `std.zig.Ast`: проверка ВОЗМОЖНОСТИ ядра
    # разбирать исходники БЕЗ Python и доказывать/опровергать контракты, CHECK.
    "native-zig-ast-check": "CHECK",
    # Пункт 2 передачи дел: воспроизведение вердиктов по чужому коду.
    "foreign-verdicts-check": "CHECK",
    "zig-guard-check": "CHECK",
    "zig-guard": "BUILD",
    # ФАЙЛОВЫЙ ВХОД ДЛЯ НАТИВНЫХ ТЕОРИЙ: проверка ВОЗМОЖНОСТИ (теории массивов,
    # интервалов и цепей Маркова работают на ВНЕШНЕМ файле), CHECK.
    "native-theories-file-check": "CHECK",
    # MBPP+: обвинение `[CRASH PATH]` подтверждается ЖИВЫМ запуском Python.
    # Проверка ВОЗМОЖНОСТИ (детектор находит настоящие ZeroDivisionError,
    # которые пропустил MBPP+), CHECK.
    "mbpp-xray-check": "CHECK",
    # ДЕФЕКТ #344: три тождества EVM обязаны иметь ДОВЕРЕННОЕ доказательство
    # (`trusted: 0 | holes: 0`). Это проверка ВОЗМОЖНОСТИ (пруф-чекер умеет
    # раскрывать `define-fun` и считать константы), поэтому CHECK.
    "evm-proof-check": "CHECK",
    # ДЕФЕКТ #342: `@kern:lang evm` — рабочий фронтенд (директива выставляет
    # язык и меняет семантику деления). Проверка возможности, поэтому CHECK.
    "evm-lang-check": "CHECK",
    "ai-traces-check": "META",          # нет ИИ-шаблонов в тексте/коммитах
    "seal": "BUILD",                    # герметичная сборка + аттестат
    "status": "META",                    # git status + легенда generated/manual
    "showcase": "BUILD",                 # пересборка графа витрины из src/
    "showcase-check": "META",            # граф витрины == src/ (+ --selftest)
    "demo-all": "META",                  # генератор русской витрины (make demo-all)
    "oracle-dtmc-check": "CHECK",     # шаг D: ФИЗИЧЕСКИЙ оракул DTMC (симуляция)
    "oracle-redos-check": "CHECK",    # шаг D: ФИЗИЧЕСКИЙ оракул ReDoS (реальный движок)
    "oracle-absint-check": "CHECK",   # шаг D: ФИЗИЧЕСКИЙ оракул absint (реальный цикл)
    "oracle-chc-check": "CHECK",      # шаг D: ФИЗИЧЕСКИЙ оракул CHC (реальное исполнение)
    "oracle-string-check": "CHECK",   # шаг D: ФИЗИЧЕСКИЙ оракул путей (реальная ФС)
    "oracle-noninterference-check": "CHECK",  # шаг D: ФИЗИЧЕСКИЙ оракул невмешательства (реальное время; СТАТИСТИЧЕСКИЙ)
    "trophy-bank": "META",            # §C: банк трофеев по эшелонам (живые судьи)
    "anatomy-live": "META",           # §C: живой стенд 4 шага (код -> .smt2 -> взлом -> доказательство)
    "showcase-live": "META",             # §C: ЖИВАЯ витрина — ПРОГОНЯЕТ строки, не печатает
    "showcase-live-full": "META",        # §C: то же + длинные корпуса (минуты)
    "showcase-live-all": "META",         # ВСЕ 42 строки матрицы (быстрый ярус)
    "showcase-live-all-full": "META",    # то же + корпуса (минуты) + долгие (десятки минут)
    # T7: внешняя приёмка опубликованного архива. EXTERNAL, а не CHECK: цель
    # требует АРХИВА РЕЛИЗА (локального или скачанного) и потому не может быть
    # доказана «может упасть» внутри репозитория без сети — но её провал
    # (rc=3) виден по имени, и квитанция пишется в docs/evidence/.
    "external-accept": "EXTERNAL",
    # Боевой стенд: измеряет способности на реальных данных (внешние оракулы).
    # #538: было MEASURE — то есть у стенда НЕ БЫЛО невакуумного кейса и он не
    # входил в обязательный контур. Теперь кейс `prove-all-real-blind` доказывает,
    # что саботаж ожиданий стенда красит гейт -> полноценный CHECK.
    "prove-all-real": "CHECK",
    "receipts-check": "CHECK",
    "double-lock-demo": "MEASURE",   # нужен gcc; отказ честный (rc=2)
    "project-spec-check": "CHECK",
    # --selftest самого гейта: проверяет ХАРНЕСС, а не продукт -> META (#3531-класс:
    # это не доказательство о коде, поэтому в знаменатель CHECK не входит).
    "receipts-check-selftest": "META",
    "ai-vs-kern": "MEASURE",   # нужен opencode+сеть; отказ честный (rc=2)
    "cli-help-parity-check": "CHECK",    # #399: справка обязана называть все команды
    "docs-map-check": "CHECK",           # #402/#403/#404: карта доков полна и не склеена
    # --- измерения: упасть НЕ могут -----------------------------------------
    "perf": "CHECK", "bench": "CHECK", "stress": "CHECK", "probe": "CHECK",
    "portable-bench": "CHECK", "smt": "CHECK", "chc-bench": "CHECK",
    "kern": "CHECK",
    # --- сборка -------------------------------------------------------------
    "lib": "BUILD", "hermetic": "BUILD", "next": "BUILD", "demo": "BUILD",
    "bridge": "BUILD", "capi-demo": "BUILD", "docker": "EXTERNAL",
    # --- внешние ------------------------------------------------------------
    "cross-arch": "EXTERNAL", "mbpp": "EXTERNAL",
    # --- мета ---------------------------------------------------------------
    "help": "META", "venv": "META", "zig": "META", "clean": "META", "clean-cache": "META",
    "echelons": "META", "research": "META", "formal-ci": "META", "test-all": "META",
    "mutate": "CHECK", "prove": "CHECK", "ci": "META", "ci-fast": "META", "registry": "CHECK",
    # Ночной цикл: канонический раннер — GitHub Actions (`nightly-full-contour`),
    # эти цели — ручной прогон того же набора на рабочей машине.
    "nightly": "META", "nightly-fast": "META", "nightly-cloud": "META",
    # #482: полный мутационный свип в ОТДЕЛЬНОМ worktree. Это не гейт (он идёт
    # ~40 минут и пишет docs/evidence), а инструмент сопровождения -> META.
    "mutate-full": "META",
    # хардкор-аудит C-ABI: ОБЕ обязаны уметь падать (проверено can-fail кейсами)
    "c-abi-test": "CHECK", "c-abi-threads": "CHECK",
}


# --- СОПОСТАВЛЕНИЕ: can-fail кейс -> цель Makefile -------------------------
# Явная таблица (а не эвристика по подстроке): иначе покрытие считается неверно.
CASE_TARGET = {
    "avalanche": "avalanche",
    "bench-json": "bench-json",
    # УЛУЧШЕНИЯ v2.5: can-fail доказательства для новых целей.
    "vacuous-requires": "contracts",
    "contract-lock": "contracts-lock-check",
    "contract-lock-coarse": "contracts-lock-check",
    "attest-sig-missing": "verify-attestation",
    "secret-in-tree": "secrets-check",
    "nondeterministic": "determinism-check",
    "changelog-drift": "changelog-check",
    "lean-pin-drift": "lean-pin-check",
    "lean-zig-bridge-blind": "lean-zig-bridge",
    "trust-docs-missing": "trust-docs-check",
    "perf-regression": "perf-check",
    "citations-unknown-key": "citations-check",
    "axes-law-break": "axes-check",
    "ledger-retract-break": "ledger-check",
    "graph-parity-break": "graph-check",
    "kimg-flag-policy": "storage-check",
    "cache-key-13": "storage-check",
    "kimg-cli": "kimg-cli-check",
    "kimg-endianness": "storage-check",
    "kernfs-no-mmap": "storage-check",
    "kernx-shared-fuel": "storage-check",
    "quixbugs-replay-break": "quixbugs-replay",
    "codecheck-fp": "codecheck",
    "anti-self-deception-fixture": "anti-self-deception-check",
    "conformance-break": "conformance-check",
    "advisory-fold": "advisory-check",
    "llms-drift": "llms-check",
    "status-drift": "status-check",
    "charter-law-break": "charter-check",
    "freshness-stale": "evidence-freshness",
    "temp-isolation": "temp-isolation-check",
    "en-surface-check": "en-surface-check",
    "flake": "flake-check",
    "lang-semantics": "lang-semantics-check",
    "arith-semantics": "arith-semantics-check",
    "translator-diff": "translator-diff-check",
    "c-types": "c-types-check",
    "div-guards": "div-guards-check",
    "xray-asi": "xray-asi-check",
    "pytest-blind": "pytest-blind-check",
    "claims-audit": "claims-audit",
    "arith-zig-ref": "arith-zig-ref-check",
    "hypotheses-write": "explain-hypotheses-check",
    "hypotheses-nonproof": "hypotheses-corpus-check",
    "diff-equiv": "diff-equiv",
    "query-kind-leak": "diff-equiv",
    "self-verify": "self-verify",
    "edge-cases": "edge-cases",
    "edge-cases": "edge-cases",
    "audits": "audits",
    "audits-mem-cap": "audits-mem-check",
    "xray-guard-else": "xray-check",
    "xray-while-guard": "xray-check",
    "xray-float-skip": "xray-check",
    "evidence-trust": "evidence-trust",
    "multi-ensures": "multi-ensures-check",
    "mcp-all-tools": "mcp-all-tools-check",
    "xray-precision": "xray-precision",
    "spawn-timeout": "spawn-check",
    "abi-json": "abi-check",
    "capability-map": "capability-map-check",
    "mutate-log": "mutate-log-check",
    "kern-scan": "kern-scan-check",
    "license-header": "license-header-check",
    "kerna": "kerna-check",
    "pcc-demo": "pcc-offline-check",
    "sarif-output": "sarif-check",
    "contracts-json": "contracts-json",
    "hook-gate": "hook-check",
    "slsa-bad-sig": "slsa",
    "lean-sorry": "lean",
    "binlevel": "binlevel",
    "svg-overflow": "svg-check",
    "evidence-guard": "evidence-gate",
    "metrics-guard": "metrics-guard",
    "hunt-filter-guard": "hunt-gates",
    "transfer-guard": "transfer-check",
    "contract-guard": "contract-check",
    "evidence-index-guard": "evidence-index-check",
    "hero-path-guard": "hero-path-check",
    "matrix-guard": "matrix-check",
    # хардкор-аудит C-ABI (дефект #103): публичный интерфейс теперь под покрытием
    "c-abi-null": "c-abi-test",
    "c-abi-hash": "c-abi-threads",
    "disasm": "disasm",
    "core-gate": "test",
    "golden": "golden",
    "slsa": "slsa",
    "grep-arrays": "arrays",
    "grep-litmus": "litmus",
    "attack": "attack",
    "smt-bench": "smt",
    "stress-thresh": "stress-kimg",
    "build-syntax": "build",
    "chc-theory": "chc",
    "dtmc-theory": "dtmc",
    "cegis-theory": "cegis",
    "nra-theory": "nra",
    "align-inv": "align",
    "pool-limit": "pool",
    "strings-theory": "strings",
    "noninterf": "noninterference",
    "perf-threshold": "perf",
    # ДЕФЕКТ #356: здесь стояло `"kern"` — значения с таким именем НЕТ ни среди
    # целей Makefile, ни среди шагов `zig build` (в build.zig `"kern"` — имя
    # библиотеки и бенчмарка, а не шага). Кейс `case_gate_invariant_stress`
    # реально запускает `zig build bench-kern`, а это ровно то, что делает цель
    # `make bench`. Инвариант `casetarget_violations()` нашёл это при первом же
    # прогоне — то есть проверка ловит не только «нет записи», но и «запись ведёт
    # в никуда».
    "kern-invariant": "bench",
    "redos-vuln": "redos",
    "concolic-victim": "concolic",
    "absint-inv": "absint",
    "attest-sign": "attest",
    "localize-core": "localize",
    "sim-invariant": "sim",
    "proof-check": "proof-check",
    "lia-soundness": "lia-diff",
    "proof-tamper": "proof-tamper",
    "json-contract": "json-contract",
    "tree-lock": "tree-lock",
    "binary-audit": "binary-audit",
    "bitrot-chaos": "bitrot-chaos",
    "pcc-check": "pcc-check",
    "xray-check": "xray-check",
    "xray-ext-silent": "xray-check",
    "xray-nested-branch": "xray-check",
    "xray-skip-reasons": "xray-check",
    # #468: `assert` как путевой гард (+ аксиома мощности множества) и `try`,
    # который НЕ теряет гарды тела. Гейт тот же (`xray-check`), случай назван.
    "xray-assert-guard": "xray-check",
    # #469b: неопределённость внутри тела `while` — ЗАМЕТКА (N), а не находка.
    "xray-bounds-note": "xray-check",
    "mutation-lock": "mutation-lock-check",
    "l5-duel": "l5-duel-check",
    "kernx-polygon5": "kernx-polygon5-check",
    "oracle-dtmc-wrong": "oracle-dtmc-check",
    "oracle-redos-missed": "oracle-redos-check",
    "oracle-absint-unsound": "oracle-absint-check",
    "oracle-chc-falseproof": "oracle-chc-check",
    "oracle-string-falseaccept": "oracle-string-check",
    "oracle-noninterference-missed": "oracle-noninterference-check",
    "gen-tests-check": "gen-tests-check",
    "simplify-check": "simplify-check",
    "bounds-check": "bounds-check",
    "loop-check": "loop-check",
    "state-inv-check": "state-inv-check",
    "proven-regressions-check": "proven-regressions-check",
    # #345: бюджет DAG-движка — CHECK с доказательством «может упасть»
    # (кейс `dag-budget-check`: `>=` -> `>` сдвигает границу лимита).
    "dag-budget-check": "dag-budget-check",
    "presets-check": "presets-check",
    "arbitrage-check": "arbitrage-check",
    "double-spend-check": "double-spend-check",
    "ffi-bridge-check": "ffi-bridge-check",
    "sql-policy-check": "sql-policy-check",
    "pricing-matrix-check": "pricing-matrix-check",
    "anti-cheat-check": "anti-cheat-check",
    "mcp-audit-check": "mcp-audit-check",
    "noninterference-check": "noninterference-check",
    "belnap-swarm-check": "belnap-swarm-check",
    "belnap-check": "belnap-check",
    "full-spectrum-check": "full-spectrum-check",
    "unsat-core": "unsat-core-check",
    "heal-index": "heal-index-check",
    "xray-none": "xray-none-check",
    "live-replay": "live-replay-check",
    "law-hunter": "law-hunter-check",
    "z3-alloc": "api-hunt-check",
    "kern-guard": "mcp-selftest",
    "action-firewall-check": "action-firewall-check",
    "rag-conflict-check": "rag-conflict-check",
    "rlvr-oracle-check": "rlvr-oracle-check",
    "audit-repo-check": "audit-repo-check",
    "bug-hunt-check": "bug-hunt-check",
    "html-canvas-check": "html-canvas-check",
    "fuzz-corpus-check": "fuzz-corpus-check",
    "wasm-check": "wasm-check",
    "kimg-grep-check": "kimg-grep-check",
    "dst-check": "dst-check",
    "homeostatic-heal-check": "homeostatic-heal-check",
    "opt-diff-check": "opt-diff-check",
    "concolic-check": "concolic-check",
    "translation-val-check": "translation-val-check",
    "evo-fuzz-check": "evo-fuzz-check",
    "parser-security-check": "parser-security-check",
    "hadamard-check": "hadamard-check",
    "polyglot-7-check": "polyglot-7-check",
    "float-nan-check": "float-nan-check",
    "string-contracts-check": "string-contracts-check",
    "verify-cli": "verify",
    "prove-cli": "prove",
    "registry-fuse": "registry",
    "semantic-gap": "semantic-gap",
    "test-pool": "test-pool",
    "test-align": "test-align",
    "test-fault": "test-fault",
    "coverage": "coverage",
    "test-next": "test-next",
    "deal": "deal",
    "os-stress": "os-stress",
    "flood": "flood",
    "bench": "bench",
    "stress": "stress",
    "theories": "theories",
    "audit": "audit",
    "smt-stress": "smt-stress",
    "memcheck": "memcheck",
    "fd-check": "fd-check",
    "ubsafe": "ubsafe",
    "mutate": "mutate",
    "fuzz-1m": "fuzz-1m",
    "cert": "cert",
    "attest-key": "attest-key",
    "audit-manifest": "audit-manifest",
    "chc-bench": "chc-bench",
    "probe": "probe",
    "portable-bench": "portable-bench",
    "adversarial-payload": "adversarial",
    "guardrail-verdict": "guardrail",
    "evidence-full": "evidence",
    "telemetry-full": "telemetry",
    "evidence-propagates": "evidence-fast",
    "telemetry-detects": "telemetry-quick",
    "sanity-control": "canfail",   # мета: проверяет сам харнесс
    "meta-verdict": "canfail",     # мета: ломает вердикт харнесса
    "proof-hole": "core_tests",
    "proof-binding": "core_tests",
    # ДЕФЕКТ #87: здесь стояло "evidence-gate" — кейс указывал на ЧУЖУЮ цель,
    # из-за чего счётчик «покрыто» считал evidence-gate покрытым дважды, а
    # artifact-check оставался без доказательства. Указываем РЕАЛЬНУЮ цель.
    "ecosystem-check": "ecosystem-check",
    "scorecard-check": "scorecard-check",   # внешние каталоги MCP (манифесты == tools/list)
    "contracts": "contracts",
    # Ступень 2 QuixBugs: кейс ломает сравнение в движке — цель обязана упасть.
    "trace-check": "trace-check",
    "ai-demo": "ai-demo",
    "contracts-branches": "contracts",  # ветвления if -> ite
    "kimg-deflate": "kimg-deflate",   # сжатие 0x02 в CLI
    "skip-exit-n": "test-next",       # SKIP exit 2 -> N (боевой фидбек)
    "version-consistency": "version-check", # версия в баннере/--version/README
    "mcp-selftest": "mcp-selftest",
    "model-negative": "core_tests",   # парсер модели: свёртка (- N)
    # ДЕФЕКТ #356: кейсы, добавленные в цикле v2.7.2, НЕ были внесены в эту
    # таблицу, поэтому покрытие считалось по-старому: `evm-lang-check` и
    # `evm-proof-check` (обе CHECK) числились БЕЗ доказательства, хотя кейсы
    # существуют и падают. Гейт `scorecard-check` это поймал: «can-fail 158/160»
    # при 160 CHECK. Таблица — единственный источник сопоставления (эвристика по
    # подстроке запрещена выше), значит новый кейс обязан быть внесён ЗДЕСЬ.
    "evm-lang": "evm-lang-check",
    "evm-fundef": "evm-proof-check",
    "allman-style": "codecheck",
    "arith-unary": "arith-semantics-check",
    "lang-fields": "lang-semantics-check",
    # META-цели (в знаменатель CHECK не входят, но сопоставление фиксируем,
    # чтобы «кейс есть, а связи нет» не повторялось):
    "charter-text": "charter-text-check",
    "readme-link": "readme-link-check",
    # #646: три кейса, доказывающих новые гейты (case-name -> make-target).
    # Без этих строк покрытие снова тихо занижалось бы (класс #356 — Шаг 0).
    "sabotage-guard": "sabotage-guard",
    "orphan-gates": "orphan-gates-check",
    "tools-laws": "tools-laws-check",
    # #652: гейт релизных ассетов (case-name -> make-target).
    "release-assets": "release-assets-check",
    # #656: подпись WASM-песочницы (case-name -> make-target).
    "playground": "playground-check",
    # #661: детектор пустых тестов (R6) под охраной canfail.
    "vacuous-test": "anti-cheat-check",
    # #668: стенд очной дуэли (case-name -> make-target), класс CHECK.
    "head-to-head": "head-to-head-check",
    # #705: кейс ломает реальную логику kern_tuple.py -> цель Makefile (не файл!).
    "tuple-macros": "tuple-macros-check",
    # ШАГ 2: диверсия «доктор снят» ловится сухим прогоном шагов action.yml.
    "action-doctor": "action-check",
    # #505: диверсия «гейт ослеп» ловится сквозным пилотом на мини-фикстуре.
    "pilot-gate-blind": "pilot-e2e-check",
    # #538: стенд всех способностей станет CHECK — кейс обязан быть в CASE_TARGET,
    # иначе покрытие CHECK молча занижено (класс #87/#356).
    "prove-all-real-blind": "prove-all-real",
    "receipts-blind": "receipts-check",
    "project-spec-blind": "project-spec-check",
    "docs-map-gap": "docs-map-check",
    "journal-parity": "journal-parity-check",
    # ДЕФЕКТ #370: инвариант (2) того же гейта — подстрока записи обязана стоять
    # под СВОЕЙ записью. Кейс число-нейтрален, поэтому сверка множеств молчит и
    # покраснеть обязан именно новый инвариант.
    "journal-orphan": "journal-parity-check",
    "artifact-offline": "artifact-check-offline",
    # ДЕФЕКТ #356 (ШАГ 0, системное закрытие класса): семь кейсов существовали и
    # падали, но в таблице их НЕ БЫЛО — и это не ловил никто. Класс #87/#356
    # закрыт двусторонним инвариантом `casetarget_violations()` ниже.
    "bound-guards": "xray-check",
    "codec-dispatch": "test",
    "evidence-gate": "evidence-gate",
    "evidence-untracked": "evidence-gate",
    "model-verify": "test",
    "registry-dup-numbers": "registry",
    # `zig build test` включает тесты `src/core/blake3_simd8.zig` (проверено по
    # `docs/evidence/core_tests.log`: `blake3_simd8.test.SIMD8`), поэтому цель —
    # `test`, а не «сырая команда» без цели.
    "simd8-masking": "test",
    # кейс Шага 0 (класс #356) — сам обязан быть в таблице, иначе инвариант
    # поймает его же: это и есть самоприменение проверки.
    "casetarget-gap": "registry",
    # ЭТАП 3: парный бенчмарк CWE.
    "cwe-twins": "cwe-twins-check",
    # ЭТАП 4А: полигон ИИ-ловушек.
    "ai-traps": "ai-traps-check",
    # ЭТАП 4Б: инварианты QuixBugs.
    "quixbugs-diff": "quixbugs-diff-check",
    # ЭТАП 5: матрица реальных возможностей.
    "real-cases": "real-cases-check",
    # ШАГ 1: пять свойств инлайнинга: кейс называется `inline-hygiene` (ниже).
    # Банк SMT-LIB: кейс называется `smtlib-tamper` (ниже).
    # ИНФРАСТРУКТУРНЫЙ ДОЛГ: кейс, направляющий гейт на подделанный `:status`.
    "smtlib-tamper": "smtlib-bench-check",
    # Пруф-трек: кейс убирает `(exit)`-вырезание — вывод не запрашивается вовсе.
    "smtlib-proof-exit": "smtlib-proof-check",
    # Пруф-трек: кейс возвращает прежний предел вложенности 4096 (#371).
    "smtlib-proof-depth": "smtlib-proof-check",
    # Пруф-трек: кейс возвращает печать `[PROOF VERIFIED]` без требования
    # `trusted == 0` (дефект #372).
    "smtlib-proof-partial": "smtlib-proof-check",
    # Пруф-трек: кейс возвращает лимит чтения 1 МБ — официальная задача тихо
    # выпадает из замера (дефект #373).
    "smtlib-read-limit": "smtlib-proof-check",
    # SV-COMP: кейс убирает зачёт найденного свидетеля — вердикт `UNSAFE`
    # остаётся без подтверждения, ворота обязаны покраснеть (ложный допуск).
    "svcomp-witness-drop": "svcomp-witness-check",
    # Нативный фронтенд: кейс убирает обязательство переполнения у обычного `+`.
    "native-zig-ast-drop": "native-zig-ast-check",
    # #399: кейс вырезает команду из текста справки, оставляя её в диспетчере.
    "cli-help-parity": "cli-help-parity-check",
    "zig-guard": "zig-guard-check",
    "foreign-verdicts": "foreign-verdicts-check",
    # Нативные теории: кейс глушит вердикт решателя -> риск не опровергается.
    "native-theories-file-drop": "native-theories-file-check",
    # MBPP+: кейс глушит обвинение -> слепое пятно теряется, ворота краснеют.
    "mbpp-xray-blindspot": "mbpp-xray-check",
    # Переполнение внутри выражения: кейс ломает определение типа операнда.
    "xray-overflow": "xray-overflow-check",
    # ШАГ 1: кейс, снимающий гигиену имён.
    "inline-hygiene": "inline-check",
    # ШАГ 1 Захода Б: маршрутизация C-like в `--diff-equiv` (дефект #361).
    "clike-diff-routing": "quixbugs-diff-check",
}


# --- ЗНАЧЕНИЯ, КОТОРЫЕ НЕ ЯВЛЯЮТСЯ ЦЕЛЯМИ MAKEFILE ---------------------------
# Нужны, чтобы инвариант «каждое значение обязано существовать» был ПРОВЕРЯЕМ, а
# не отключён. Каждая запись — реальная проверяемая поверхность, и для шагов
# `zig build` существование шага ПРОВЕРЯЕТСЯ по `build.zig` (ниже), поэтому
# список не может сгнить молча.
CASE_TARGET_NON_MAKE = {
    # ключ факта: итог `zig build test` (в Makefile цели с таким именем нет)
    "core_tests": "build-step:test",
    # реальные шаги `zig build` — существование сверяется с build.zig
    "kern": "build-step:kern",
    "test-align": "build-step:test-align",
    "test-pool": "build-step:test-pool",
}

# Кейсы, которые по построению НЕ сопоставляются с целью: они проверяют САМ
# харнесс, а не продукт. Список явный, чтобы «мета» не стала лазейкой.
CASE_TARGET_META = {"sanity-control", "meta-verdict"}


def casetarget_violations() -> list[str]:
    """ДВУСТОРОННИЙ инвариант таблицы `CASE_TARGET` (дефект #356).

    ЗАЧЕМ. `CASE_TARGET` — единственный источник сопоставления «кейс → цель»
    (эвристика по подстроке запрещена выше). Пока её полноту не проверял никто,
    новый кейс мог появиться БЕЗ записи, и покрытие CHECK тихо занижалось:
    ровно так `evm-lang-check`/`evm-proof-check` числились без доказательства
    (измерено `scorecard-check`: «can-fail 158/160» при 160 CHECK).

    ЧТО ПРОВЕРЯЕТСЯ (в обе стороны):
      1. каждый кейс из `CASES` (кроме явных МЕТА) ОБЯЗАН быть ключом таблицы;
      2. каждое значение таблицы ОБЯЗАНО быть целью Makefile ЛИБО записью в
         `CASE_TARGET_NON_MAKE`, причём для `build-step:<step>` шаг обязан
         существовать в `build.zig`.

    Граница названа: инвариант проверяет НАЛИЧИЕ связи, а не её ПРАВИЛЬНОСТЬ
    (что кейс указывает на ту самую цель) — это суждение человека.
    """
    problems: list[str] = []
    cases = canfail_cases()
    targets = makefile_targets()

    for c in sorted(cases):
        if c in CASE_TARGET_META:
            continue
        if c not in CASE_TARGET:
            problems.append(f"кейс `{c}` есть в CASES, но НЕТ в CASE_TARGET "
                            f"(класс #356: покрытие занижено молча)")

    build_zig = (ROOT / "build.zig").read_text(encoding="utf-8")
    for c, tgt in sorted(CASE_TARGET.items()):
        if tgt in targets:
            continue
        if tgt not in CASE_TARGET_NON_MAKE:
            problems.append(f"CASE_TARGET[\"{c}\"] = \"{tgt}\" — такой цели нет "
                            f"ни в Makefile, ни в CASE_TARGET_NON_MAKE")
            continue
        kind = CASE_TARGET_NON_MAKE[tgt]
        if kind.startswith("build-step:"):
            step = kind.split(":", 1)[1]
            if f'b.step("{step}"' in build_zig:
                continue
            # ДЕФЕКТ #356: шаги вида `bench-kern` создаются ДИНАМИЧЕСКИ —
            # `b.step("bench-" ++ it.name, ...)` в цикле по списку бенчмарков.
            # Литерала `b.step("bench-kern"` в файле нет, но шаг РЕАЛЬНО
            # существует. Принимаем префиксную форму, и это не ослабление:
            # проверяется, что цикл-генератор на месте.
            if "-" in step:
                prefix = step.split("-", 1)[0]
                if f'b.step("{prefix}-"' in build_zig:
                    continue
            problems.append(f"CASE_TARGET[\"{c}\"] = \"{tgt}\" объявлен как "
                            f"шаг `zig build {step}`, но его НЕТ в build.zig")
    return problems


def casetarget_selftest() -> int:
    """Мета-тест: инвариант ОБЯЗАН упасть на кейсе без записи (класс #356)."""
    bad = 0
    saved = dict(CASE_TARGET)
    # (1) кейс без записи обязан быть пойман
    victim = next((c for c in sorted(canfail_cases())
                   if c in CASE_TARGET and c not in CASE_TARGET_META), None)
    if victim is None:
        print("[FAIL] selftest: не нашёл ни одного кейса для проверки")
        return 1
    del CASE_TARGET[victim]
    got = casetarget_violations()
    if not any(victim in x for x in got):
        print(f"[FAIL] selftest: кейс `{victim}` без записи НЕ пойман")
        bad += 1
    else:
        print(f"[OK] selftest: кейс `{victim}` без записи ловится")
    CASE_TARGET[victim] = saved[victim]

    # (2) значение, которого нет нигде, обязано быть поймано
    CASE_TARGET["__selftest__"] = "no-such-target-anywhere"
    got = casetarget_violations()
    if not any("no-such-target-anywhere" in x for x in got):
        print("[FAIL] selftest: значение без цели НЕ поймано")
        bad += 1
    else:
        print("[OK] selftest: значение без цели ловится")
    del CASE_TARGET["__selftest__"]

    # (3) согласованная таблица обязана ПРОЙТИ (иначе гейт бесполезен)
    if casetarget_violations():
        print("[FAIL] selftest: восстановленная таблица не проходит")
        bad += 1
    else:
        print("[OK] selftest: восстановленная таблица проходит")
    print(f"[{'OK' if bad == 0 else 'FAIL'}] case-target selftest: ошибок {bad}")
    return 0 if bad == 0 else 1



def makefile_targets() -> set:
    s = (ROOT / "Makefile").read_text(encoding="utf-8")
    return set(re.findall(r"^([a-z][a-z0-9-]*):", s, re.M))


def canfail_cases() -> set:
    """Имена целей, для которых есть can-fail кейс."""
    s = (ROOT / "tools" / "canfail.py").read_text(encoding="utf-8")
    # берём только строки внутри CASES = [...]
    m = re.search(r"CASES = \[(.*?)\n\]", s, re.S)
    if not m:
        return set()
    return set(re.findall(r'\("([a-z0-9-]+)"', m.group(1)))


def main() -> int:
    targets = makefile_targets()
    cases = canfail_cases()

    unknown = sorted(t for t in targets if t not in CLASS)
    checks = sorted(t for t in targets if CLASS.get(t) == "CHECK")
    measures = sorted(t for t in targets if CLASS.get(t) == "MEASURE")
    builds = sorted(t for t in targets if CLASS.get(t) == "BUILD")
    ext = sorted(t for t in targets if CLASS.get(t) == "EXTERNAL")
    meta = sorted(t for t in targets if CLASS.get(t) == "META")

    # Какие ПРОВЕРКИ реально покрыты can-fail — по ЯВНОЙ таблице CASE_TARGET.
    # ⚠️ Пересекаем с `checks`: среди целей есть META (`canfail`), которая не
    # входит в знаменатель, поэтому без пересечения счётчик давал «54/53».
    covered = {CASE_TARGET[c] for c in cases if c in CASE_TARGET} & set(checks)

    if "--json" in sys.argv:
        print(json.dumps({
            "targets": len(targets), "checks": checks, "measures": measures,
            "builds": builds, "external": ext, "meta": meta,
            "unknown": unknown, "canfail_cases": sorted(cases),
            "checks_covered": sorted(covered),
        }, ensure_ascii=False, indent=2))
        return 1 if unknown else 0

    if "--selftest" in sys.argv:
        return casetarget_selftest()

    print("=" * 68)
    print("KERN: РЕЕСТР ЦЕЛЕЙ")
    print("=" * 68)
    print(f"  всего целей:   {len(targets)}")
    print(f"  CHECK:         {len(checks)}   (обязаны уметь падать)")
    print(f"  MEASURE:       {len(measures)}   (упасть НЕ могут — это не доказательство)")
    print(f"  BUILD:         {len(builds)}   (только L0: компилируется)")
    print(f"  EXTERNAL:      {len(ext)}")
    print(f"  META:          {len(meta)}")
    print()
    print(f"  can-fail кейсов: {len(cases)}")
    print(f"  CHECK с доказательством «может упасть»: {len(covered)}/{len(checks)}")
    print()

    missing = sorted(set(checks) - covered)
    if missing:
        print("  ПРОВЕРКИ БЕЗ can-fail (K1, к закрытию):")
        for m in missing:
            print(f"    - {m}")
        print()

    # --- ДВУСТОРОННИЙ ИНВАРИАНТ CASE_TARGET (дефект #356, ШАГ 0) -------------
    ct_problems = casetarget_violations()
    if ct_problems:
        print("  \033[31m[ПРЕДОХРАНИТЕЛЬ] ТАБЛИЦА CASE_TARGET НЕПОЛНА/БИТАЯ:\033[0m")
        for p in ct_problems:
            print(f"    - {p}")
        print("  Кейс без записи = покрытие CHECK занижено МОЛЧА (класс #87/#356).")
        print("  Внесите кейс в tools/registry.py::CASE_TARGET.")
        return 1
    print(f"  \033[32m[OK] CASE_TARGET полна в обе стороны: "
          f"{len(cases)} кейсов, все значения ведут в существующие цели\033[0m")
    print()

    if unknown:
        print("  \033[31m[ПРЕДОХРАНИТЕЛЬ] НЕКЛАССИФИЦИРОВАННЫЕ ЦЕЛИ:\033[0m")
        for u in unknown:
            print(f"    - {u}")
        print("  Классифицируйте их в tools/registry.py (CHECK/MEASURE/BUILD/META/EXTERNAL).")
        return 1

    # --- Реестр дефектов: ДУБЛИКАТЫ НОМЕРОВ ---------------------------------
    # Дефект #88 (найден при добавлении записи): номер #83 оказался занят, и
    # новая строка создала ДУБЛИКАТ — два разных дефекта под одним номером.
    # Ничем не проверялось. Теперь проверяется: номера в таблице
    # `docs/CAPABILITY_STATUS.md` обязаны быть уникальны.
    dup_fail = False
    cap = ROOT / "docs" / "CAPABILITY_STATUS.md"
    if cap.exists():
        nums = re.findall(r"^\| \*\*(\d+)\*\*", cap.read_text(encoding="utf-8"), re.M)
        seen: dict[str, int] = {}
        for n in nums:
            seen[n] = seen.get(n, 0) + 1
        dups = sorted((n for n, c in seen.items() if c > 1), key=int)
        if dups:
            dup_fail = True
            print("  \033[31m[ПРЕДОХРАНИТЕЛЬ] ДУБЛИКАТЫ НОМЕРОВ ДЕФЕКТОВ:\033[0m")
            for n in dups:
                print(f"    - #{n} встречается {seen[n]} раза")
            print("  Перенумеруйте одну из строк (следующий свободный номер).")
        else:
            print(f"  \033[32m[OK] номера дефектов уникальны ({len(nums)} строк)\033[0m")
    if dup_fail:
        return 1

    print("  \033[32m[OK] все цели классифицированы\033[0m")
    return 0


if __name__ == "__main__":
    sys.exit(main())
