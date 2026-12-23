#!/usr/bin/env bash
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
#
# KERN CI: ЕДИНЫЙ КОНТУР ПРОВЕРКИ. Один скрипт — весь обязательный набор.
#
# ЗАЧЕМ: за одну сессию найдено 21 дефект, из них 11 «молчаливо сломанных
# проверок» (#18, #23, #25, #26, #30, #32, #33, #34, #35, #36, #37). Всё это
# обнаружилось ТОЛЬКО потому, что контур гоняли вручную. Без автоматизации
# те же поломки вернутся при первом же рефакторинге.
#
# Запуск:  ./tools/ci.sh            (весь контур)
#          ./tools/ci.sh --fast     (без Lean и canfail — быстрая проверка)
#          ./tools/ci.sh --list     (показать стадии)
#
# Код возврата: 0 — всё зелёное; 1 — есть провал (см. сводку).
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
cd "$ROOT"

# Тулейн: Zig 0.17 + venv (z3, python-обёртки).
#
# 🔴 ДЕФЕКТ #75 (найден по логу CI, раны #48-#51): путь к Zig был ЗАШИТ под
# локальную раскладку ($HOME/opt/zig-x86_64-linux-0.17.0). На GitHub Actions
# `mlugg/setup-zig` кладёт бинарник в PATH, а не в ~/opt, поэтому каждый прогон
# падал на шаге 7 с «[!] нет Zig по пути /home/runner/opt/... — задайте ZIG_DIR=».
#
# Теперь порядок поиска: ZIG_DIR -> zig из PATH -> локальная раскладка.
# ДЕФЕКТ #634 (нашёл чистый клон + GitHub Actions): контур ЖЁСТКО рассчитывал на
# `$ROOT/.venv`, которого в свежем клоне и в CI НЕТ (там z3 ставится глобально
# через `pip install -r requirements.txt`). Итог: `--json` и все SMT-шаги
# возвращали пустоту, а гейты краснели с «решитель Z3 недоступен». Теперь путь
# к .venv добавляется ТОЛЬКО если он существует, а интерпретатор выбирается явно.
if [ -n "${PYTHON:-}" ] && "$PYTHON" -c 'import z3' >/dev/null 2>&1; then
  :                                   # PYTHON задан снаружи и умеет z3
elif [ -x "$ROOT/.venv/bin/python" ]; then
  # ДЕФЕКТ #644 (нашёл НЕМОЙ stage() после #643): путь к .venv содержит ПРОБЕЛ
  # («Рабочий стол»), а Makefile подставляет $(PYTHON) БЕЗ кавычек ->
  # `make: /home/.../Рабочий: Нет такого файла` -> Ошибка 127.
  # Решение: PYTHON = имя `python3`, а путь даёт PATH (он уже содержит .venv/bin).
  export PYTHON="python3"
else
  PYTHON="$(command -v python3 || true)"
  export PYTHON
fi
if [ -x "$ROOT/.venv/bin/python" ]; then
  _VPATH="$ROOT/.venv/bin:"
else
  _VPATH=""
fi
# Ранняя проверка: без z3 контур бессмысленен — пусть падает НАЗВАННО, а не молча.
if ! "$PYTHON" -c 'import z3' >/dev/null 2>&1; then
  echo "[!] #634: z3 недоступен для $PYTHON — поставьте его (pip install -r requirements.txt)" >&2
  echo "    или создайте .venv (uv pip install -r requirements.txt)." >&2
  exit 2
fi
if [ -n "${ZIG_DIR:-}" ]; then
  export PATH="$ZIG_DIR:${_VPATH}$HOME/.elan/bin:$PATH"
elif command -v zig >/dev/null 2>&1; then
  # GitHub Actions и любой CI: zig уже в PATH.
  # ⚠️ ZIG_DIR ОБЯЗАН идти ПЕРВЫМ и здесь: `make venv` кладёт в .venv/bin
  # собственную копию Zig 0.13, и без явного приоритета она перехватывает
  # 0.17 -> сборка падает на `no field named 'root_module'` (проверено
  # локальным прогоном ci.sh: 6 провалов из 6).
  ZIG_DIR="$(dirname "$(command -v zig)")"
  export PATH="$ZIG_DIR:${_VPATH}$HOME/.elan/bin:$PATH"
elif [ -x "$HOME/opt/zig-x86_64-linux-0.17.0/zig" ]; then
  ZIG_DIR="$HOME/opt/zig-x86_64-linux-0.17.0"
  export PATH="$ZIG_DIR:${_VPATH}$HOME/.elan/bin:$PATH"
else
  echo "[!] zig не найден: ни ZIG_DIR, ни в PATH, ни в ~/opt." >&2
  echo "    Установите Zig 0.17.0 или задайте ZIG_DIR=/путь/к/zig" >&2
  exit 2
fi

# Контроль версии: 0.13 и 0.17 несовместимы (в 0.17 `addExecutable` требует
# `root_module`, в 0.13 — `root_source_file`). Лучше упасть здесь с понятным
# сообщением, чем получить 6 невнятных провалов ниже.
ZIG_VER="$("$ZIG_DIR/zig" version 2>/dev/null || echo '?')"
case "$ZIG_VER" in
  0.17*) : ;;
  *) echo "[!] найден Zig $ZIG_VER, а проекту нужен 0.17.x (ZIG_DIR=$ZIG_DIR)" >&2
     echo "    Задайте ZIG_DIR=/путь/к/zig-0.17" >&2
     exit 2 ;;
esac

export KERN_FAST="${KERN_FAST:-1}"
FAILED=()
PASSED=()
START=$(date +%s)

stage() { # $1 = имя, $2... = команда
  local name="$1"; shift
  local t0; t0=$(date +%s)
  printf '\n\033[1m=== %s ===\033[0m\n' "$name"
  # ДЕФЕКТ #643 (РЕВЬЮ, верно): при провале вывод команды ТЕРЯЛСЯ — и локально, и в
  # GitHub Actions оставалось только «[ПРОВАЛ]», без причины. Теперь вывод пишется в
  # лог, и при rc != 0 печатается его хвост с точной строкой ошибки.
  local log; log="$(mktemp)"
  if "$@" >"$log" 2>&1; then
    tail -n 5 "$log"
    rm -f "$log"
    local dt=$(( $(date +%s) - t0 ))
    printf '\033[32m[OK]\033[0m %s (%d с)\n' "$name" "$dt"
    PASSED+=("$name")
  else
    local rc=$?
    local dt=$(( $(date +%s) - t0 ))
    printf '\033[31m[ПРОВАЛ]\033[0m %s (%d с, rc=%d)\n' "$name" "$dt" "$rc"
    printf '\033[33m--- причина (tail -40) ---\033[0m\n'
    tail -n 40 "$log"
    printf '\033[33m--- конец причины ---\033[0m\n'
    # ДЕФЕКТ #664: НАБЛЮДАЕМОСТЬ ОБЛАКА БЕЗ ТОКЕНА. В GitHub Actions логи джобы
    # недоступны анонимно, но аннотации — доступны: публичный
    # `/repos/<owner>/<repo>/check-runs/<job_id>/annotations` отдаёт строки,
    # напечатанные как `::error ...::`. Без этого приходилось гадать, какой этап
    # упал в CI (ровно так и потерялся смысл красного `1f799491`).
    if [ "${GITHUB_ACTIONS:-}" = "true" ]; then
      local tail1; tail1="$(tail -n 3 "$log" | tr '\n' ' ' | cut -c1-900)"
      echo "::error title=KERN_STAGE_FAIL::$name (rc=$rc) :: $tail1"
    fi
    rm -f "$log"
    FAILED+=("$name")
  fi
}

FAST=0
for a in "$@"; do
  case "$a" in
    --fast) FAST=1 ;;
    --list) printf 'стадии: build test test-next test-align test-pool test-fault lean canfail mutate\n'; exit 0 ;;
  esac
done

if [ ! -x "$ZIG_DIR/zig" ]; then
  echo "[!] нет Zig по пути $ZIG_DIR/zig — задайте ZIG_DIR=" >&2
  exit 2
fi

# --- 1. Инструментальная проверка самого CI ---------------------------------
stage "инструменты (zig/python/z3)" bash -c 'zig version && python3 --version >/dev/null && (z3 --version || echo "[i] z3 нет в PATH")'

# --- 1b. РЕЕСТР ЦЕЛЕЙ + ПРЕДОХРАНИТЕЛЬ (K5) ----------------------------------
# Падает, если появилась неклассифицированная цель: новая проверка не может
# появиться «молча», не решив, как её проверять.
stage "реестр целей (K5)" python3 tools/registry.py
# ДЕФЕКТ #556 (ИЗМЕРЕНО): страж чисел (#224) жил ТОЛЬКО в полном контуре, поэтому
# `ci-fast` и облачный `verify` его не запускали — и на сайте/в README накопилось
# 66 устаревших чисел (201 вместо 202 CHECK, 244 вместо 247 кейсов, 1597 вместо
# 1600 сайтов мутации). Гейт, который не запускается, — не гейт. Стадия стоит
# ~0.3 с, поэтому она в БЫСТРОМ контуре.
stage "числа витрины == факты (#556, быстрый контур)" python3 tools/check_metrics_consistency.py

# ДЕФЕКТ #673 (нашёл чистый контур 2026-12-05, FULL_RC=1): проверка пакета
# переноса стояла ПОСЛЕ стадий build/test, а те ПЕРЕСОБИРАЮТ фикстуры
# (`tests/fixtures/*.kimg`, `audits/*.kimg`) — они входят в индекс пакета, и
# хеши законно расходились. Проверка «пакет == дерево» имеет смысл только ДО
# сборки: там дерево ещё равно закоммиченному. Перенесено сюда.
stage "паспорт переноса соответствует дереву (#38)" make transfer-check
stage "контракт проекта соответствует дереву (#38)" make contract-check

# --- 1c. PREFLIGHT: БЫСТРЫЕ ГЕЙТЫ ВИТРИНЫ — ДО СБОРКИ И ДО ЧАСОВОЙ СТАДИИ ------
# ЗАЧЕМ (ИЗМЕРЕНО 2026-12-18, 116 стадий = 3656 с): canfail занимает ~2940 с
# (80 %), а все остальные 115 стадий — ~700 с. Гейты этого блока читают ТОЛЬКО
# файлы (0.1–3 с каждый), но стояли ПОСЛЕ canfail — и устаревший на минуту
# документ обнаруживался на 55-й минуте прогона. ИЗМЕРЕНО на практике: за один
# день так потеряно три полных часа (каталог тестов, свидетельства, TRANSFER).
# Теперь они первые: расхождение витрины с деревом видно за ~15 с, а не за час.
# ВАЖНО: canfail после них НЕ пропускается ни на документационных коммитах —
# в харнессе есть кейсы, которые проверяют именно документы и числа.
stage "каталог тестов синхронен с кодом" python3 tools/gen_test_catalog.py --check
stage "числа витрины == факты (#224)" python3 tools/check_metrics_consistency.py
stage "мета-тест стража чисел (#239)" python3 tools/check_metrics_consistency.py --selftest
stage "якоря чисел == факты (#240)" python3 tools/sync_state.py --check
stage "sync selftest (#240)" python3 tools/sync_state.py --selftest
stage "EN/RU паритет фактов (#241)" make docs-parity
stage "журнал дефектов: RU == EN (#335)" make journal-parity-check
stage "карта документации полна (#402/#403/#404)" make docs-map-check
stage "ссылки в README ведут в существующие файлы" make readme-link-check
stage "утренний дайджест: формат артефакта" python3 tools/morning_digest.py --selftest

# --- 1d. СБОРКА ДО ГЕЙТОВ, КОТОРЫМ НУЖЕН БИНАРЬ (дефект облака, 2026-12-23) ---
# ИЗМЕРЕНО на GitHub Actions (run 51296133469, ХОЛОДНЫЙ раннер): `hunt-gates`,
# `charter-check` и `en-surface-check` стояли ВЫШЕ `zig build` и падали ТОЛЬКО
# потому, что `zig-out/` ещё не существовало:
#   * charter-check -> «нет оракула ядра (kern-conformance) — модель сверять нечем»
#     и 8 законов «нет вердикта — закон без проверяющего»;
#   * hunt-gates    -> «python div0 -> CONFIRMED» и «#773 rust xray: публичная -> -»;
#   * en-surface    -> «--lang en печатает кириллицу 27» — это НЕ про перевод:
#     без `kernc` вывод печатал старый python-путь, целиком кириллический.
# Локально дефект НЕ воспроизводился: в дереве лежал `zig-out` от прошлой сборки,
# и гейты «проходили» по чужим артефактам (проверено: `mv zig-out` — те же 3 гейта
# падают ровно тем же текстом). Порядок исправлен: бинарь собирается ДО того, как
# его спрашивают. `transfer-check`/`contract-check` остаются ВЫШЕ сборки
# намеренно (см. #673: сборка пересобирает *.kimg и ломает индекс пакета).
stage "build" zig build
# ДЕФЕКТ #665: `docs/playground/kernc.wasm` — ОБЯЗАТЕЛЬНЫЙ артефакт страницы, но в
# CI он не собирался, и `playground-check` молча пропускал сверку (`if SRC.exists()`).
# Значит, рассинхрон `src/wasm_api.zig` <-> песочница в облаке НЕ проверялся вовсе.
# Сборка занимает ~1–2 с, зато сверка байтов становится обязательной везде.
stage "wasm ядра (обязателен для песочницы)" zig build wasm

stage "ворота ночного контура живы (#38)" make hunt-gates
stage "индекс доказательств соответствует дереву (#38)" make evidence-index-check
stage "матрица совместимости соответствует окружению (#38)" make matrix-check
stage "llms.txt генерируется из facts.json (#311)" make llms-check
stage "снимок состояния собран из facts+реестра+журнала (шаг C)" make status-check
stage "законы устава доказаны и сверены с ядром (шаг E)" make charter-check
stage "временные пути изолированы, замок цел (шаг N2)" make temp-isolation-check
# #769: ХРАПОВИК кириллицы на ПУБЛИЧНЫХ EN-поверхностях (маркетплейс, сайт,
# README). Дословный вывод CLI маскируется — переводить его нельзя.
stage "EN-витрина: проза без кириллицы, дословный вывод помечен" make en-surface-check

# (Сборка перенесена ВЫШЕ — блок 1d: гейты hunt-gates/charter-check/en-surface
#  спрашивают бинарь, поэтому `zig build` идёт до них, а не после.)

# --- 2b. ВЕРСИИ: один проект — одна версия (дефект #97/#239) ----------------
# Гейт `make version-check` существовал, но НЕ был подключён к CI: `kernx`
# печатал v2.4.0 при теге v2.5.0, и зелёный CI этого не замечал.
stage "версии согласованы (kernc/kernx/C-ABI/README)" bash tools/version_check.sh

# --- 2c. ЗАМОК КОНТРАКТОВ (дефект #382) -------------------------------------
# Уникальная ценность KERN — «агент не подменил спецификацию». Гейт
# `contracts-lock-check` СУЩЕСТВОВАЛ, но жил только в полном контуре
# (`ci.sh` без --fast), а GitHub CI запускает `ci.sh --fast` — то есть замок
# НЕ был enforced. ИЗМЕРЕНО: 2 файла с настоящими аннотациями были добавлены
# без пломбы, и CI оставался зелёным. Замок проверяется за ~0.7 с, поэтому
# он обязан быть в БЫСТРОМ пути.
stage "замок контрактов (агент не подменил ТЗ)" make contracts-lock-check

# --- 3. Тесты ядра ----------------------------------------------------------
stage "test (ядро, полный)" bash -c 'out=$(zig test --dep compat -Mroot=src/test_root.zig -Mcompat=src/compat.zig 2>&1); echo "$out" | tail -3; echo "$out" | grep -q "0 failed" || echo "$out" | grep -q "All .* tests passed"'

# --- 4. KERN-Next -----------------------------------------------------------
stage "test-next" zig build test-next

# v2.9: ЗАМОК ЗВУЧНОСТИ И КОНТРАКТА. Оба прогоняются на СОБРАННОМ бинаре.
# proof-tamper: 40 подделок реального вывода Z3 -> ни одна не проходит (40 -> 0).
stage "подделки доказательств (40 -> 0)" make proof-tamper
# json-contract: --json пригоден для машин (валидный JSON, schema_version,
# rc, unproven с sid/rule/why) — и на зелёном пути, и на подделке.
stage "контракт --json (CI/MCP)" make json-contract

# --- 4a2. НАТИВНАЯ 4-ЗНАЧНАЯ ЛОГИКА B4 В CLI (33-я стадия, окно №2) --------
# ЗАЧЕМ СТАДИЯ. `kernc belnap` выводит ТОЛЬКО нативные функции ядра
# (`src/core/eq2.zig`: joinK/meetK/andT/orT/notB), а ожидания считает
# НЕЗАВИСИМАЯ модель пар свидетельств (pos, neg), написанная в скрипте с нуля.
# Гейт покрывает все 68 клеток (4 операции x 16 пар + 4 `not`), `--bits`
# (код p|(n<<1)) и шесть отказов на мусорном входе. Невакуумность —
# двусторонняя: `KERN_CANFAIL_MUTATE=1` портит одну клетку (гейт обязан
# покраснеть), а canfail-кейс `belnap-check` ломает само ядро (andT -> orT).
stage "нативная B4: kernc belnap == модель пар свидетельств (#726)" make belnap-check

# --- 4a3. ПОЛНЫЙ КОРПУС 70/70 ПОД БРОНЁЙ (34-я стадия, окно №5) -------------
# Семь блоков полигона гоняются по-настоящему (KERN + независимый оракул),
# а EN/RU витрины сверяются БАЙТ-В-БАЙТ (режим --check ничего не пишет).
# ИЗМЕРЕНО: ~96 с на полный прогон 70 карточек.
stage "полный корпус 70/70 + байтовая сверка витрин (#729)" make full-spectrum-check

# --- 4a4. НАТИВНОЕ ЯДРО НЕСОВМЕСТНОСТИ НА ФАЙЛЕ (35-я стадия) ---------------
# `kernc unsat-core <file.smt2>`: движок `verifier/unsat_core.zig` наконец
# применяется к ЛЮБОМУ входу (раньше — только жёстко зашитая демонстрация в
# `kernc audit`). Проверяется: шум не в ядре, снятие любого элемента -> SAT.
stage "нативное ядро несовместности: kernc unsat-core <file>" make unsat-core-check

# --- 4a5. РЕМОНТ СДВИНУТОГО ГАРДА ГРАНИЦЫ (36-я стадия, окно №7) ------------
# `--heal` теперь правит `i > len(b)` -> `i >= len(b)` ТОЛЬКО там, где это
# выводится из пары «гард <-> доступ» (никаких выдуманных `return 0`).
stage "авто-ремонт гарда границы: --heal (индекс)" make heal-index-check

# --- 4a6. ДЕТЕКЦИЯ РАЗЫМЕНОВАНИЯ None (37-я стадия, окно №9) -----------------
# Закрывает измеренную слепоту: `--xray` кодировал None сентинелом-Int и считал
# `None + 1` валидным. Теперь есть `--xray-none` с SMT-путём и Live Replay.
stage "разыменование None: --xray-none + Live Replay" make xray-none-check

# --- 4a7. LIVE REPLAY ПО МОДЕЛИ Z3 (38-я стадия, окно №16) ------------------
stage "Live Replay по модели Z3: край из контрпримера" make live-replay-check
stage "LAW: тихие баги публичного API (derive-ord, eq-hash)" make law-hunter-check
stage "ALLOC: свидетели переполнения размеров (z3-alloc, C11 LP64)" make api-hunt-check

# --- 4b. MCP-сервер: протокол И Белнап-конфликт (#455) ---------------------
# ИЗМЕРЕНО: этот гейт был КРАСНЫМ на HEAD (пример-сервер схлопывал
# `JOIN_K(1,1)` в `T`, а ветка `state == "B"` была мёртвым кодом), но
# `mcp-selftest` НЕ вызывался из ci.sh вообще — дефект выжил при зелёном
# контуре. Теперь стадия в общем (в т.ч. быстром) контуре.
stage "MCP-сервер: протокол + Белнап B (#455)" make mcp-selftest

# --- 4b-бис. То, чего в контуре НЕ БЫЛО, а ночной прогон уже находил ---------
# ИЗМЕРЕНО 2026-12-07: `xray_precision_check.py` и `mcp_audit_check.sh`
# существовали и были зелёными, но НЕ вызывались ни из ci.sh, ни из ночного
# контура — то есть дефект прибора (#475 точность, #730/#734 аудит схемы) мог
# вернуться и никто бы не заметил. Врезано в общий контур, а не в отдельный
# workflow: ночной прогон в репозитории уже есть (`nightly-full-contour`), и
# второй параллельный цикл только размывал бы ответственность.
stage "точность --xray: защищённый код молчит, ошибки найдены (#475)" python3 tools/xray_precision_check.py
stage "аудит MCP-схемы: отравленный тул / 0 разобранных = НЕ ПРОВЕРЕНА (#730/#734)" bash tools/mcp_audit_check.sh

# --- 4c. WebAssembly-ядро + паритет раздаваемого модуля (#462) ------------
# ИЗМЕРЕНО: `wasm-check` существовал, но НЕ вызывался из ci.sh, а файл
# `docs/kernc.wasm` (то, что раздаёт сайт) не сверялся с кодом вообще:
# 86 953 Б против 104 557 Б у текущей сборки.
stage "WebAssembly: сборка + паритет сайта (#462)" make wasm-check

# --- 5. Эшелоны -------------------------------------------------------------
stage "эшелон 1 (выравнивание)" zig build test-align
stage "эшелон 3 (пул потоков)" zig build test-pool
stage "инъекция сбоев (SIGBUS)" zig build test-fault

# --- 6. Демонстратор атак (обязан вернуть 0 в норме) ------------------------
stage "attack (нет уязвимости)" bash -c './zig-out/bin/kern-attack >/dev/null 2>&1'

# --- 6b. ВЕРСИИ / ПАСПОРТ / РЕЛИЗНЫЕ АССЕТЫ (быстрые, офлайн) ---------------
# ДЕФЕКТ #653 (нашёл САМ себя, проверяя лог `--fast`): эти три гейта были вставлены
# в секцию 8, которая целиком лежит внутри `if [ "$FAST" = "0" ]`. То есть в
# `ci.sh --fast` (а GitHub CI запускает именно `--fast`) они НЕ ИСПОЛНЯЛИСЬ, хотя
# гейт сиротства считал их подключёнными по тексту `ci.sh` — ровно та слепота,
# которую мы вычищали в #633. Теперь они в безусловной части конвейера.
stage "версия: 14 поверхностей согласованы (#93/#641)" make version-check
stage "scorecard: паспорт == реестр" make scorecard-check
# #652: офлайн-контракт «тег без релиза / релиз без ассетов» — без сети, поэтому
# не создаёт курицы и яйца при bump (релиза текущей версии ещё физически нет).
stage "релиз-ассеты: тег без релиза — дыра (#652)" make release-assets-check
# #656: подпись бинарника на странице песочницы: байты страницы == сборка, манифест ==
# байты. Без этого страница могла бы исполнять СТАРЫЙ wasm и подписываться новым SHA.
stage "песочница: подпись == байты (#656)" make playground-check
# #668: очная дуэль 12 раундов (unittest/gcc/py_compile/json.load против KERN).
stage "очная дуэль: 12 раундов (#668)" make head-to-head-check
stage "кортежи + 4 макро-закона: AST-проекция (#705)" make tuple-macros-check

# --- 7. Формальные доказательства -------------------------------------------
if [ "$FAST" = "0" ]; then
  # ДЕФЕКТ #49: было `./formal/check.sh 2>&1 | tail -3` — RC брался от `tail`,
  # поэтому ПРОВАЛ check.sh (например, найденный `sorry`) НЕ ронял стадию.
  # Именно так `sorry` в formal/KernAllMath.lean дожил до коммита f418c87,
  # а CI оставался зелёным. Теперь RC берётся от самого check.sh.
  stage "Lean 4 (0 errors, 0 sorry)" bash -c 'out=$(./formal/check.sh 2>&1); rc=$?; echo "$out" | tail -3; exit $rc'
fi

# --- 7b. РЕГРЕССИИ «PROVEN»: 41 двусторонний контроль (число из прогона) ---
  stage "регрессии PROVEN: 41 двусторонний контроль (вкл. политику апстрима)" make proven-regressions-check
# --- 7b1. БЮДЖЕТ DAG-ДВИЖКА (#345): СТОП обязан быть названным ---------------
# Зависание на тяжёлом выводе (#345) лечится лимитом ШАГОВ (`KERN_DAG_MAX_STEPS`)
# и страховкой по ВРЕМЕНИ (`KERN_DAG_MAX_MS`). Гейт требует ТРЁХ исходов: стоп
# ровно в лимите, доказательство БЕЗ лимита и срабатывание страховки. Без
# третьего лимит по времени был бы декоративным, без второго — резал бы нужное.
# Невакуумность доказана canfail-кейсом `dag-budget-check` (`>=` -> `>`).
  stage "DAG #345: бюджет проверки останавливает и называет отказ" make dag-budget-check
# --- 7b2. САБОТАЖ НЕ УЕХАЛ В КОММИТ (#627/#628) -------------------------
  stage "xray: детектор C-границ не слеп (#632)" make xray-check
  stage "CHANGELOG описывает релиз" make changelog-check
  stage "карта возможностей == реестр" make capability-map-check
  stage "pre-commit шлюз двусторонен" make hook-check
  stage "полигон 5: Белнап B не схлопнут" make kernx-polygon5-check
  stage "action.yml контракт" make action-check
  stage "нет новых неподключённых проверок (#633)" make orphan-gates-check
  stage "саботаж canfail не закоммичен (двусторонний гейт)" python3 tools/sabotage_guard.py
  stage "гейт саботажа СПОСОБЕН падать" python3 tools/sabotage_guard.py --selftest

# --- 7c. САМОПРОВЕРКА ЗАКОНОВ: законы `@kern:` в tools/ обязаны доказываться ---
  stage "законы KERN на собственных функциях (доказано 4, нарушено 0)" make tools-laws-check
# --- 7d. АППЛАЕНС: `kerna-check` был СИРОТОЙ (дефект #755) -------------------
# Гейт помечен CHECK в реестре, но контур его НЕ вызывал: он собирает НАСТОЯЩИЙ
# PyInstaller-бинарь и проверяет 11 инвариантов (паритет с dev, доктор, `--delta`,
# SARIF, KERN.md). Именно поэтому его устаревший baseline (ждал 5 находок при 36)
# и красный R7 жили незамеченными — «ворота без сирот» (#633) этого не видели,
# потому что цель формально существует.
  stage "апплаенс kerna ведёт себя как dev (#494)" make -s kerna-check
# --- 8. CAN-FAIL: доказательство, что проверки СПОСОБНЫ упасть ---------------
if [ "$FAST" = "0" ]; then
  # ⚠️ ПРЕДОХРАНИТЕЛЬ ПЕРЕД харнессом: дерево обязано быть чистым.
  # Урок (дефекты #38/#46/#48/#52): если предыдущий прогон ПРЕРВАТЬ, файл
  # остаётся с диверсией, и дальше всё ломается — вплоть до ложных падений
  # тестов и порчи коммитов. Проверяем ДО, а не только ПОСЛЕ.
  stage "дерево чистое ПЕРЕД харнессом" bash -c '
    d=$(git status --porcelain | grep -v "kern.intoto.jsonl" || true)
    if [ -n "$d" ]; then
      echo "[!] дерево ГРЯЗНОЕ до запуска canfail — сначала закоммитьте:"; echo "$d" | head -10
      exit 1
    fi'
  stage "canfail --selftest (мета)" python3 tools/canfail.py --selftest
  # #765 (ИЗМЕРЕНО 2026-12-18): последовательный прогон 278 кейсов занимал
  # 2717–2940 с — это 80 % всего контура (116 стадий = 3656 с). В облаке
  # (`ci.yml:75`) давно стоит `--jobs 4`, локальный контур оставался в один
  # поток. Шардирование #679 даёт каждому воркерy СВОЙ worktree, поэтому
  # вердикты не меняются — меняется только время. 8 ядер, свободно ~9 ГБ RAM,
  # `/tmp` (tmpfs) 15 ГБ, кэш Zig ~0.9 ГБ на worktree → 4 воркера укладываются
  # с запасом. `CANFAIL_JOBS` позволяет поднять/снизить без правки файла.
  stage "canfail (полный контур, ${CANFAIL_JOBS:-4} воркера)" bash -c '
    log=$(mktemp "${TMPDIR:-/tmp}/kern-canfail-out-XXXXXX")
    trap "rm -f \"$log\"" EXIT
    python3 tools/canfail.py --jobs "${CANFAIL_JOBS:-4}" >"$log" 2>&1
    rc=$?
    python3 tools/canfail_summary.py "$log"
    if [ $rc -ne 0 ]; then tail -40 "$log"; fi
    exit $rc'

  # --- 8c. ДОКУМЕНТАЦИЯ ПОСЛЕ ХАРНЕССА: ПОВТОРНЫЙ КОНТРОЛЬ ВИТРИНЫ ----------
  # Все файловые гейты витрины (`каталог тестов`, `числа`, `sync`, `docs-parity`,
  # `journal-parity`, `docs-map`, `readme-link`, `дайджест`, `hunt-gates`,
  # `evidence-index`, `matrix`, `llms`, `status`, `charter`, `scorecard`,
  # `capability-map`) ПЕРЕНЕСЕНЫ в preflight (секция 1c) — до сборки и до
  # часовой стадии. Здесь остаются только те, которым нужен СОБРАННЫЙ бинарник
  # или которые проверяют СЛЕДЫ харнесса:
  #   * `evidence-freshness` — пересъёмка живым прогоном (нужен kernc);
  #   * `temp-isolation-check` — ВТОРОЙ прогон намеренно: он ловит каталоги,
  #     брошенные прерванными кейсами canfail (именно так найден
  #     `/tmp/stress_1m.kimg` от кейса `stress-thresh`); первый прогон в
  #     preflight проверяет унаследованный мусор ДО старта;
  #   * гейты Испытаний 1/3 и семантик — они гоняют живые компиляторы/решатель.
  stage "свидетельства не отстали от дерева (#333, шаг F3)" make evidence-freshness
  stage "временные пути изолированы ПОСЛЕ харнесса (шаг N2)" make temp-isolation-check
  stage "сквозная цепочка: находка -> падение -> SARIF -> блокировка (#38)" make hero-path-check
  stage "семантика значений языка — объект и таблица полна (шаг I)" make lang-semantics-check
  stage "детектор флейки: цель с двумя вердиктами = B(1,1) (шаг F2)" make flake-check
  stage "семантика деления совпадает с языком (#317)" make arith-semantics-check
  stage "машинные типы C: вердикт на каждый целый тип (#312/#321)" make c-types-check
  stage "гарды деления в Python учтены (#327)" make div-guards-check
  # ИСПЫТАНИЕ 1 (охота на класс #349): перевод сверяется с ЖИВЫМИ компиляторами
  # (gcc/rustc/node) на матрице выражений, а floor-ловушка обязана не пройти.
  stage "звучимость перевода против живых компиляторов (Испытание 1)" make translator-diff-check
  # ИСПЫТАНИЕ 3: мутации тел ВЫЖИВАЮТ за спиной `pytest`, но обязаны быть УБИТЫ
  # `kern` с контрпримером (слепое пятно обычных тестов и его закрытие).
  stage "мутации за спиной pytest убиты kern (Испытание 3)" make pytest-blind-check
  # ИСПЫТАНИЕ 1 (охота на ЧУЖОМ коде): `if` без скобок в ASI-стиле не «глотает»
  # остаток тела — иначе ложный DEAD BRANCH на достижимой ветви (#467).
  # ДЕФЕКТ #662 (2026-12-04, нашёл разбор лога ночного контура): название стадии
  # было в ДВОЙНЫХ кавычках, а внутри стояли обратные — bash честно пытался
  # выполнить `if` как команду, печатал «syntax error: unexpected end of file»,
  # и в лог уходило `[ASI:  без скобок]` — слово `if` ИСЧЕЗАЛО. Одинарные
  # кавычки запрещают подстановку: название печатается ровно как написано.
  stage 'ASI: `if` без скобок не глотает тело (#467)' make xray-asi-check
  # МЕТА: сами гейты Испытаний 1/3 способны ПОКРАСНЕТЬ (иначе они декоративны).
  stage "мета: неверное ожидание валит гейт перевода (Испытание 1)" make translator-diff-selftest
  stage "мета: ослабленный контракт валит pytest-blind (Испытание 3)" make pytest-blind-selftest
  stage "аудит числовых утверждений в документации (шаг B)" make claims-audit
  stage "адаптеры деления против эталона Zig (#317)" make arith-zig-ref-check
  stage "нет ИИ-шаблонов (#241)" make ai-traces-check

  # --- Дефект #222/#223: ЛИЦЕНЗИЯ И СЧЁТЧИК ТЕОРЕМ --------------------------
  stage "лицензия согласована (#222)" python3 tools/check_license_consistency.py
  stage "счётчик теорем Lean 4 (#223)" python3 tools/check_lean_counter.py
  stage "экосистема MCP + диапазон реестра (#221)" bash tools/ecosystem_check.sh

  # --- 0K.2: аттестат проверяется ВНЕШНИМ ключом (ключ в репо, без $HOME) ---
  # До 0K.2 подпись проверялась ключом из $HOME, то есть только на
  # машине владельца; снаружи «attestation ✓» было непроверяемо.
  # ИЗМЕРЕНО 2026-12-01 (Issue #68): `attests_commit == HEAD|HEAD~1` — свойство
  # РЕЛИЗНЫХ ворот. В ночном контуре после печати аттестата появляются новые
  # коммиты, и гейт краснел не по делу. Пропуск НАЗВАН и включается только
  # переменной: подпись, kid и дайджест проверяются в ОБОИХ режимах.
  if [ "${KERN_ATTEST_ALLOW_STALE:-0}" = "1" ]; then
    stage "аттестат внешним ключом (0K.2; свежесть коммита — релизное свойство)" \
      python3 tools/verify_attestation.py --no-commit-freshness
  else
    stage "аттестат внешним ключом (0K.2)" python3 tools/verify_attestation.py
  fi
  # 0K.4: секреты в отслеживаемых файлах (ключи провайдеров, PEM).
  stage "нет секретов в дереве (0K.4)" python3 tools/secrets_check.py
  # 0K.6/0K.7/0K.8: воспроизводимость вердикта и тулчейна.
  stage "детерминизм вердикта (0K.6)" python3 tools/determinism_check.py
  stage "CHANGELOG == версия (0K.8)" python3 tools/changelog_check.py
  stage "пин Lean/Mathlib (0K.7)" python3 tools/lean_pin_check.py
  # 0K.9: документы доверия + отпечаток ключа совпадает с файлом.
  stage "документы доверия (0K.9)" python3 tools/trust_docs_check.py
  # 0J: библиография как данные (5 диверсий + сверка с кодом).
  stage "библиография == код (0J)" python3 tools/citations_check.py --selftest
  stage "ссылки и статусы (0J)" python3 tools/citations_check.py
  # Ф1: семь осей, QueryKind и замок контрактов на весь репозиторий.
  stage "семь осей + QueryKind (Ф1)" make axes-check
  stage "замок контрактов: покрытие (Ф1)" make contracts-lock-check
  stage "классы контрактов hard/advisory (Ф6.1)" make advisory-check
  stage "read-only гипотезы requires (Ф6.3)" make explain-hypotheses-check
  stage "обкатка гипотез на корпусе (Vector 3)" make hypotheses-corpus-check
  # Ф2: журнал свидетельств и графы происхождения.
  stage "ledger + provenance (Ф2)" make ledger-check
  stage "граф G_src: kernx == витрина (Ф2)" make graph-check
  # Ф3: KIMG-флаги, no-mmap, 13-польный ключ, квоты KERN-X.
  stage "хранилище: KIMG/KERNFS/кэш/KERN-X (Ф3)" make storage-check
  stage "CLI fsck/inspect/diff на фикстурах (Ф3.2)" make kimg-cli-check
  # Ф4: каждый DIVERGED из лога обязан воспроизвестись (SKIP без датасета).
  stage "QuixBugs: повторный прогон DIVERGED (Ф4)" make quixbugs-replay
  # Phase 4B: corpus gate FP = 0 (no false accusations on correct code).
  stage "code-checking corpus FP=0 (Phase 4B)" make codecheck
  stage "анти-самообман: живые компиляторы + мутации" make anti-self-deception-check
  stage "conformance exam: 12 requirements (Phase 5)" make conformance-check

  # --- Дефект #232: ГЕЙТ ЕСТЬ, НО CI ЕГО НЕ ЗАПУСКАЛ ------------------------
  # `make scorecard-check` существовал и сверял опубликованный
  # `docs/evidence/scorecard.json` с пересчётом (137 теорем, 126 CHECK, 8/8
  # MCP). Но в этом контуре стадии не было — и устаревший паспорт (125 теорем,
  # 125 CHECK) спокойно жил на сайте. Гейт, которого нет в CI, равен его
  # отсутствию: сверка выполняется только там, где её нельзя забыть.
  stage "несколько @kern:ensures — КОНЪЮНКЦИЯ, а не последняя (#B1)" make multi-ensures-check
  stage "kerna mcp: 9/9 инструментов + все флаги экстрактора (#B4)" make mcp-all-tools-check
  stage "паспорт Trust Scorecard == факты (#232)" bash tools/scorecard_check.sh
  stage "SVG: геометрия подписей" python3 tools/svg_check.py
  stage "SVG: карта потока доказательства" python3 tools/svg_check.py docs/kern-proof-flow.svg
  # ДЕФЕКТ #244: витрина показывает граф импортов и метки модулей. Если
  # JSON отстанет от src/, страница начнёт врать про связи. Гейт сверяет
  # граф с пересборкой и проверяет, что страница ссылается на данные.
  stage "витрина: граф == src/ (#244)" make showcase-check

  # --- 9. АТТЕСТАЦИОННЫЙ МАНИФЕСТ (10 строк, каждая — реальный прогон) ------
  # ДЕФЕКТ #56: манифест искал шаблон «All N tests passed» (синтаксис 0.13),
  # а в 0.17 тест-раннер печатает «N passed; M skipped; K failed» — при живых
  # свидетельствах строка Target Systems показывала ЛОЖНЫЙ FAIL. Исправлено;
  # теперь манифест в CI и его падение = красный CI.
  stage "аттестационный манифест (10 строк)" bash -c '
    out=$(./tools/audit_manifest.sh 2>&1); rc=$?
    echo "$out" | grep -aE ": (PASS|FAIL|NOT RUN)"
    echo "$out" | tail -2
    exit $rc'

  # --- 8b. НЕТ СЛЕДОВ ХАРНЕССА (дефекты #38/#46/#48) ----------------------
  # Харнесс ломает файлы и обязан их откатывать. Если он оставит след,
  # `git add -A` закоммитит ДИВЕРСИЮ. Так уже было трижды:
  #   #38 — диверсия в z3_bridge.zig ушла в коммит 8c1e540;
  #   #46 — удаление TRACEABILITY_MATRIX.md ушло в 92bf484;
  #   #48 — `theorem CANFAIL_PROBE : True := by sorry` ушёл в f418c87
  #         (и CI был зелёным, потому что стадия Lean глушила RC — #49).
  stage "нет следов харнесса в дереве" bash -c '
    bad=0
    # ⚠️ `kern.intoto.jsonl` — ГЕНЕРИРУЕМЫЙ SLSA-аттестат (содержит хэши
    # бинарников), поэтому он законно меняется при любой пересборке.
    # Проверяем остальные файлы: харнесс не должен оставлять следов.
    dirt=$(git status --porcelain | grep -v "kern.intoto.jsonl" || true)
    if [ -n "$dirt" ]; then
      echo "[!] дерево ГРЯЗНОЕ после харнесса:"; echo "$dirt" | head -10; bad=1
    fi
    # Сканируем ТОЛЬКО отслеживаемые git файлы и исключаем тех, где маркеры
    # встречаются ЗАКОННО: сам харнесс, этот скрипт и документация (в ней
    # маркер цитируется при описании дефектов #38/#46/#48/#52).
    # ⚠️ Первая версия сканировала рабочий каталог целиком и ловила
    # ЛОЖНЫЕ срабатывания на untracked `tools/__pycache__/*.pyc`.
    # ИЗМЕРЕНО 2026-12-01: этот скан шире, чем SCANNED в tools/sabotage_guard.py, и не
    # знал его исключений — краснел на самом детекторе (в нём живут литералы
    # маркеров) и на Makefile (маркер цитируется в комментарии к цели). Теперь
    # список исключений ТОТ ЖЕ, что в стенде, и каждое названо.
    scan=$(git ls-files | grep -vE "^(tools/canfail\.py|tools/ci\.sh|tools/sabotage_guard\.py|Makefile)$" | grep -vE "\.md$")
    if echo "$scan" | xargs -r grep -ln "CANFAIL_PROBE" 2>/dev/null | grep -q .; then
      echo "[!] найден след харнесса CANFAIL_PROBE:"
      echo "$scan" | xargs -r grep -ln "CANFAIL_PROBE" 2>/dev/null
      bad=1
    fi
    # ДЕФЕКТ #52 (критичный): маркер диверсии «ЛОМАЕМ» остался в
    # tools/mutate_zig.py и был ЗАКОММИЧЕН (3915e76) — мутационное
    # тестирование стало всегда возвращать «выжил» (score 0%).
    if echo "$scan" | xargs -r grep -ln "ЛОМАЕМ" 2>/dev/null | grep -q .; then
      echo "[!] найден МАРКЕР ДИВЕРСИИ «ЛОМАЕМ» в отслеживаемых файлах:"
      echo "$scan" | xargs -r grep -ln "ЛОМАЕМ" 2>/dev/null
      bad=1
    fi
    exit $bad
  '
fi

# --- СВОДКА -----------------------------------------------------------------
TOTAL=$(( $(date +%s) - START ))
echo
echo "============================================================"
printf 'СВОДКА CI: зелёных %d, провалов %d, всего %d с\n' "${#PASSED[@]}" "${#FAILED[@]}" "$TOTAL"
if [ "${#FAILED[@]}" -gt 0 ]; then
  printf 'ПРОВАЛЕНО: %s\n' "${FAILED[*]}"
  echo "============================================================"
  exit 1
fi
echo "ВСЁ ЗЕЛЁНОЕ"
echo "============================================================"
exit 0
