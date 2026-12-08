#!/usr/bin/env bash
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later
#
# НОЧНОЙ ДЕМОН БЕЗ CRON.
#
# ЗАЧЕМ. На этой машине нет ни `crontab`, ни демона cron (проверено: `crontab:
# command not found`, systemd inactive). Поэтому цикл держит сам себя: спит до
# заданного часа, запускает `tools/nightly.sh`, пишет лог, повторяет ежедневно.
#
# Запуск на ночь (переживает закрытие терминала):
#   setsid nohup tools/nightly_daemon.sh >/dev/null 2>&1 &
# Остановить:
#   pkill -f nightly_daemon.sh
# Лог:
#   tail -f /var/tmp/kern-nightly.log
# Отчёт за сегодня:
#   cat /var/tmp/kern-nightly/reports/$(date +%Y-%m-%d).md
#
# ПРОВЕРКА БЕЗ ОЖИДАНИЯ НОЧИ: KERN_NIGHTLY_EVERY=120 tools/nightly_daemon.sh
# (в этом режиме цикл повторяется каждые N секунд — для смоука).

set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

HOUR="${KERN_NIGHTLY_HOUR:-2}"          # во сколько начинать (час, 0-23)
ARGS="${KERN_NIGHTLY_ARGS:-}"           # аргументы для nightly.sh (напр. --fast)
# Изолированный лог (см. #739): два демона не должны писать в один файл.
LOG="${KERN_NIGHTLY_LOG:-$(mktemp "${TMPDIR:-/tmp}/kern-nightly-daemon.XXXXXX.log")}"
EVERY="${KERN_NIGHTLY_EVERY:-0}"        # >0: интервал в секундах (тестовый режим)
mkdir -p "$(dirname "$LOG")"

say() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }

say "ночной демон запущен (pid $$): час=$HOUR, аргументы='$ARGS', лог=$LOG"
if [ "$EVERY" -gt 0 ]; then
  say "ТЕСТОВЫЙ РЕЖИМ: цикл каждые ${EVERY}с"
fi

while :; do
  if [ "$EVERY" -gt 0 ]; then
    wait_for="$EVERY"
  else
    now=$(date +%s)
    target=$(date -d "today $(printf '%02d' "$HOUR"):00" +%s 2>/dev/null || true)
    if [ -z "${target:-}" ] || [ "$target" -le "$now" ]; then
      target=$(date -d "tomorrow $(printf '%02d' "$HOUR"):00" +%s)
    fi
    wait_for=$((target - now))
  fi
  say "следующий прогон через $((wait_for / 3600))ч $((wait_for % 3600 / 60))м"
  sleep "$wait_for"
  say "старт цикла $ARGS"
  # shellcheck disable=SC2086
  ./tools/nightly.sh $ARGS >>"$LOG" 2>&1
  rc=$?
  say "цикл завершён: rc=$rc (путь отчёта печатает nightly.sh выше)"
  sleep 60
done
