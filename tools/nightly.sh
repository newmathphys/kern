#!/usr/bin/env bash
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later
#
# НОЧНОЙ ЦИКЛ KERN: утром читается ОДИН файл, а не логи.
#
# ПРИНЦИПЫ (почему именно так, а не «гонять всё подряд»):
#   1. Ничего не коммитит. Отчёт — рабочий документ; мержит человек. Иначе
#      ночной цикл начнёт переписывать историю и артефакты (#722 сорвётся).
#   2. Каждая стадия с ТАЙМАУТОМ: зависшая стадия не съедает ночь целиком.
#   3. Падение стадии НЕ прерывает прогон: утром нужен ПОЛНЫЙ список, а не
#      первая ошибка. Итоговый rc != 0, если хоть что-то упало.
#   4. Облачные модели — только по явному флагу `--cloud` и только при наличии
#      ключа: ночной цикл не должен тратить деньги без разрешения.
#   5. Локальная модель (Ollama) — бесплатно: экзамен 12 карточек без ключей.
#
# Запуск:
#   tools/nightly.sh                 # CI + локальный экзамен
#   tools/nightly.sh --fast          # только быстрые гейты + экзамен
#   tools/nightly.sh --cloud         # + облачный экзамен, если ключ в окружении
#
# Cron (каждую ночь в 02:00):
#   0 2 * * * cd /path/to/kern && tools/nightly.sh >> /var/tmp/kern-nightly.log 2>&1

set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

STAMP="$(date +%Y-%m-%d_%H%M)"
DAY="$(date +%Y-%m-%d)"
# ИЗОЛЯЦИЯ ПУТЕЙ (шаг N2 / F2, дефект #739): фиксированный /tmp/... — это общий
# путь, два одновременных прогона топчут друг друга, и гейт `temp-isolation-check`
# справедливо краснеет. Берём mktemp; отчёт по умолчанию лежит ВНУТРИ прогона.
RUN_DIR="$(mktemp -d "${TMPDIR:-/tmp}/kern-nightly.XXXXXX")"
OUT_DIR="${KERN_NIGHTLY_DIR:-$RUN_DIR}"
mkdir -p "$OUT_DIR"
REPORT="$OUT_DIR/$DAY.md"
FAST=0
CLOUD=0
CI_MODE=0   # --ci: без zig стадии НАЗВАННО пропускаются, отчёт в GITHUB_STEP_SUMMARY
for a in "$@"; do
  case "$a" in
    --fast) FAST=1 ;;
    --cloud) CLOUD=1 ;;
    --ci) CI_MODE=1 ;;
  esac
done

export PATH="$PWD/.venv/bin:$PATH"
# zig-guard: если в PATH 0.13, а проекту нужен 0.17 — подставляем найденный.
if ! zig version 2>/dev/null | grep -q "^0\.17"; then
  for cand in /var/tmp/zig/zig /usr/local/bin/zig /opt/zig/zig; do
    if [ -x "$cand" ] && "$cand" version 2>/dev/null | grep -q "^0\.17"; then
      export ZIG="$cand" ZIG_DIR="$(dirname "$cand")"
      export PATH="$(dirname "$cand"):$PATH"
      break
    fi
  done
fi
PY="$( [ -x .venv/bin/python ] && echo .venv/bin/python || echo python3 )"
STAGE_TIMEOUT="${KERN_NIGHTLY_STAGE_TIMEOUT:-1800}"   # 30 минут на стадию
FAILED=0
ROWS="$RUN_DIR/rows.tsv"
: > "$ROWS"

run() {  # run <имя> <команда...>
  local name="$1"; shift
  local log="$RUN_DIR/$(echo "$name" | tr ' /' '__').log"
  local t0 t1 rc
  t0=$(date +%s)
  timeout "$STAGE_TIMEOUT" "$@" >"$log" 2>&1
  rc=$?
  t1=$(date +%s)
  local dur=$((t1 - t0))
  local mark="OK"
  [ "$rc" -ne 0 ] && { mark="FAIL(rc=$rc)"; FAILED=$((FAILED + 1)); }
  local tail_line
  tail_line=$(grep -avE '^\s*$' "$log" | tail -1 | cut -c1-120)
  printf '%s\t%s\t%ss\t%s\n' "$name" "$mark" "$dur" "$tail_line" >> "$ROWS"
  printf '[%s] %-52s %-12s %ss\n' "$mark" "$name" "$mark" "$dur"
}

ZIG_OK=0
if command -v zig >/dev/null 2>&1 && zig version 2>/dev/null | grep -q '^0\.17'; then ZIG_OK=1; fi
[ "${KERN_ZIG_OK:-}" = "1" ] && ZIG_OK=1

skip() {  # skip <имя> <причина> — пропуск с НАЗВАННОЙ причиной
  printf '%s\t%s\t%s\t%s\n' "$1" "SKIP" "0s" "$2" >> "$ROWS"
  echo "[SKIP] $1 — $2"
}

echo "=== НОЧНОЙ ЦИКЛ KERN $STAMP ==="
echo "zig 0.17: $([ "$ZIG_OK" -eq 1 ] && echo 'есть' || echo 'НЕТ — стадии сборки будут пропущены')"

# ── 1. Гейты ────────────────────────────────────────────────────────────────
if [ "$ZIG_OK" -eq 1 ]; then
  if [ "$FAST" -eq 1 ]; then
    run "быстрый CI (ci-fast)" ./tools/ci.sh --fast
  else
    run "полный CI (31 стадия)" ./tools/ci.sh
  fi
elif [ "$CI_MODE" -eq 1 ]; then
  # В --ci честно НАЗЫВАЕМ пропуск: стадии собирают Zig-ядро и требуют 0.17.
  # Питон-гейты ниже всё равно отработают — ночь не будет красной из-за тулчейна.
  skip "CI (31 стадия)" "нет zig 0.17 в раннере — zig-стадии не гонялись (KERN_ZIG_OK=0)"
else
  run "быстрый CI (ci-fast)" ./tools/ci.sh --fast
fi
run "точность --xray (#475)" "$PY" tools/xray_precision_check.py
run "MCP-протокол + файрвол (#735)" "$PY" tools/mcp_selftest.py
run "замок контрактов (#731)" "$PY" tools/contracts_lock_selftest.py
run "аудит MCP-схемы (#730/#734)" bash tools/mcp_audit_check.sh
run "секреты в дереве" "$PY" tools/secrets_check.py
run "артефакты == дерево (#722)" make artifacts-check

# ── 2. Экзамен 12 карточек на ЛОКАЛЬНОЙ модели (бесплатно, без ключей) ──────
if curl -s --max-time 5 http://127.0.0.1:11434/v1/models >/dev/null 2>&1; then
  LOCAL_MODEL="${KERN_NIGHTLY_MODEL:-qwen2.5-coder:1.5b}"
  KERN_LLM_URL=http://127.0.0.1:11434/v1/chat/completions KERN_LLM_KEY=ollama \
    run "экзамен 12 карточек (локально: $LOCAL_MODEL)" \
      "$PY" tools/exam_cloud.py --models "$LOCAL_MODEL" \
      --out "$RUN_DIR/exam_local.md"
else
  printf '%s\t%s\t%s\t%s\n' "экзамен (локальная модель)" "SKIP" "0s" \
    "Ollama недоступна (127.0.0.1:11434) — карточки не гонялись" >> "$ROWS"
  echo "[SKIP] Ollama недоступна — экзамен не гонялся (это НАЗВАННЫЙ пропуск)"
fi

# ── 3. Облачные модели — только по флагу и только при ключе ────────────────
if [ "$CLOUD" -eq 1 ]; then
  if [ -n "${OPENROUTER_API_KEY:-}" ]; then
    KERN_LLM_SLEEP="${KERN_LLM_SLEEP:-3.5}" run "экзамен (OpenRouter, 4 вендора)" \
      "$PY" tools/exam_vendors.py \
      --models "${KERN_NIGHTLY_OR_MODELS:-meta-llama/llama-3.1-8b-instruct,google/gemma-3-27b-it}" \
      --out "$RUN_DIR/exam_openrouter.md"
  elif [ -n "${NVIDIA_API_KEY:-}" ]; then
    run "экзамен (NVIDIA NIM)" "$PY" tools/exam_cloud.py \
      --models "${KERN_NIGHTLY_NIM_MODEL:-nvidia/nemotron-3-ultra-550b-a55b}" \
      --out "$RUN_DIR/exam_nim.md"
  else
    printf '%s\t%s\t%s\t%s\n' "облачный экзамен" "SKIP" "0s" \
      "нет ключа (OPENROUTER_API_KEY / NVIDIA_API_KEY) — деньги не тратились" >> "$ROWS"
    echo "[SKIP] облачный экзамен: нет ключа"
  fi
fi

# ── 4. Отчёт: один файл, таблица + хвосты логов ────────────────────────────
{
  echo "# Ночной прогон KERN — $DAY"
  echo
  echo "Машина: $(uname -srm) · время запуска: $STAMP · режим: $([ "$FAST" -eq 1 ] && echo fast || echo full)$([ "$CLOUD" -eq 1 ] && echo ' + cloud' || true)"
  echo
  echo "| Стадия | Итог | Время | Последняя строка лога |"
  echo "|:--|:--|--:|:--|"
  while IFS=$'\t' read -r name mark dur tail_line; do
    echo "| $name | **$mark** | $dur | \`${tail_line//|/\\|}\` |"
  done < "$ROWS"
  echo
  if [ -f "$RUN_DIR/exam_local.md" ]; then
    echo "## Локальный экзамен (12 карточек)"
    echo
    sed -n '/^| Модель/,$p' "$RUN_DIR/exam_local.md" | head -40
    echo
  fi
  if [ -f "$RUN_DIR/exam_openrouter.md" ]; then
    echo "## Облачный экзамен (OpenRouter)"
    echo
    sed -n '/^| Модель/,$p' "$RUN_DIR/exam_openrouter.md" | head -40
    echo
  fi
  if [ -f "$RUN_DIR/exam_nim.md" ]; then
    echo "## Облачный экзамен (NVIDIA NIM)"
    echo
    sed -n '/^| Модель/,$p' "$RUN_DIR/exam_nim.md" | head -40
    echo
  fi
  echo "Логи стадий: \`$RUN_DIR/\`"
  echo
  echo "> Отчёт НЕ коммитится автоматически: ночной цикл не переписывает историю."
} > "$REPORT"

echo
echo "=== ИТОГ: $([ "$FAILED" -eq 0 ] && echo 'всё зелёное' || echo "провалов: $FAILED") ==="
echo "Отчёт: $REPORT"
if [ -n "${GITHUB_STEP_SUMMARY:-}" ] && [ -f "$REPORT" ]; then
  { echo "<!-- kern-nightly -->"; cat "$REPORT"; } >> "$GITHUB_STEP_SUMMARY"
fi
[ -n "${KERN_NIGHTLY_SHOW:-}" ] && cat "$REPORT"
exit $([ "$FAILED" -eq 0 ] && echo 0 || echo 1)
