#!/usr/bin/env bash
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
#
# `make_kerna_dist.sh` — сборка РЕЛИЗНОГО архива Zero-Dependency Appliance (#496).
#
# ЧТО ВНУТРИ (62 МБ, измерено):
#   kerna                     9.8 МБ  — onefile-бинарь (frontend, Python внутри)
#   zig-out/bin/kernc          26 МБ  — статический backend (верификатор/пруф-чекер)
#   .venv/bin/z3               27 МБ  — решатель (нужен для контрпримеров)
#   server.json                       — версия (читается НА ИМПОРТЕ, #494)
#   LICENSE, LICENSE-COMMERCIAL.md    — AGPLv3 + условия B2B
#   README-RUN.txt                    — три строки «как запустить» + доктор
#
# ЧЕСТНО. Архив НЕ содержит «установщика»: клиент распаковывает и запускает
# `./kerna --doctor` — доктор сам скажет, чего не хватает (#494). Молчаливого
# «находок 0» без решателя больше нет.
#
# Использование:  tools/make_kerna_dist.sh [OUTDIR]
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
OUT="${1:-$ROOT/dist-release}"
VER="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$ROOT/server.json")"
NAME="kerna-dist-v${VER}"
STAGE="$OUT/$NAME"

cd "$ROOT"

[ -x "dist/kerna" ] || { echo "[!] нет dist/kerna — сначала: make kerna-build" >&2; exit 3; }
[ -x "zig-out/bin/kernc" ] || { echo "[!] нет zig-out/bin/kernc — сначала: zig build" >&2; exit 3; }
[ -x ".venv/bin/z3" ] || { echo "[!] нет .venv/bin/z3 — решатель обязателен" >&2; exit 3; }
# ДЕФЕКТ #497: клиент получал ИНСТРУМЕНТ БЕЗ КОНТРАКТА О ГРАНИЦАХ. Архив без
# `LIMITS` — это обещание без мелкого шрифта, поэтому теперь это ОТКАЗ сборки.
for f in docs/LIMITS.md docs/LIMITS.ru.md; do
  [ -f "$f" ] || { echo "[!] нет $f — архив без границ применимости запрещён (#497)" >&2; exit 3; }
done

rm -rf "$STAGE"
mkdir -p "$STAGE/zig-out/bin" "$STAGE/.venv/bin"

cp dist/kerna "$STAGE/kerna"
cp zig-out/bin/kernc "$STAGE/zig-out/bin/kernc"
cp .venv/bin/z3 "$STAGE/.venv/bin/z3"

# ДЕФЕКТ #513: ПЕРЕНОСИМОСТЬ АРХИВА ПРОВЕРЯЕТСЯ МАШИННО, А НЕ «на глаз».
# Замер на опубликованном v2.8.2: `kernc` из CI содержал 165 инструкций
# AVX-512 (`zmm`) — на Intel i7-7700 (AVX-512 нет) это SIGILL(132), после чего
# `--diff-equiv` печатал `[TOOL_ERROR]`, а `audit-delta` объявлял «поведение
# НЕ разошлось» с rc=0. Теперь архив с не-базовой ISA не собирается вовсе.
if command -v objdump >/dev/null 2>&1; then
    ZMM=$(objdump -d "$STAGE/zig-out/bin/kernc" 2>/dev/null | grep -cE 'zmm[0-9]+' || true)
    if [ "${ZMM:-0}" -gt 0 ]; then
        echo "[!] kernc собран с AVX-512 ($ZMM инструкций) — такой архив не" >&2
        echo "    запустится на CPU без AVX-512 (#513). Соберите: zig build -Dcpu=baseline" >&2
        exit 3
    fi
    echo "     переносимость: AVX-512 в kernc нет (objdump), байт $(stat -c%s "$STAGE/zig-out/bin/kernc")"
else
    echo "[i] objdump недоступен — проверка ISA НЕ выполнена (названный пропуск, #513)"
fi
cp server.json LICENSE LICENSE-COMMERCIAL.md "$STAGE/"
# #497: ГРАНИЦЫ ЕДУТ ВМЕСТЕ С БИНАРНИКОМ (что доказывается, а что НЕТ).
cp docs/LIMITS.md "$STAGE/LIMITS.md"
cp docs/LIMITS.ru.md "$STAGE/LIMITS.ru.md"

cat > "$STAGE/README-RUN.txt" <<'EOF'
KERN — Zero-Dependency Appliance
================================
1) Распакуйте архив целиком (структура важна: kernc и z3 лежат РЯДОМ с kerna).
2) Проверьте зависимости:      ./kerna --doctor
3) Аудит любой папки:          ./kerna /путь/к/проекту
   Только рентген (JSON):      ./kerna --xray /путь/к/проекту --xray-json
   Доказать контракты в файле: ./kerna /путь/к/файлу.py

4) MCP-СЕРВЕР ДЛЯ Cursor / Claude Desktop / OpenCode (без клона, без Python):
   ./kerna mcp                 — сервер по stdio (JSON-RPC 2.0)
   Конфиг клиента:
     {"mcpServers": {"kern": {"command": "/путь/к/kerna", "args": ["mcp"]}}}
   По умолчанию отвечает ПО-АНГЛИЙСКИ; русский: добавьте "env": {"KERN_LANG": "ru"}.
   В stdout — ТОЛЬКО протокол (диагностика в stderr). Каждый ответ начинается с
   машинного `verdict_code` (proven/refuted/conflict/unknown/timeout/error).

4b) MCP SERVER FOR Cursor / Claude Desktop / OpenCode (same, in English):
   ./kerna mcp                 — headless MCP server over stdio (JSON-RPC 2.0)
   Client config:
     {"mcpServers": {"kern": {"command": "/path/to/kerna", "args": ["mcp"]}}}
   Answers in English by default; Russian: add "env": {"KERN_LANG": "ru"}.
   stdout carries the PROTOCOL ONLY (diagnostics go to stderr); every reply starts
   with a machine-stable `verdict_code` (proven/refuted/conflict/unknown/timeout/error).

ЧТО ЗНАЧИТ КОД ВОЗВРАТА (ИЗМЕРЕНО НА ЭТОМ АРХИВЕ, не «по документации»)
  rc=0   — анализ ВЫПОЛНЕН. Это НЕ «находок 0» и НЕ «код чист»: паспорт
           печатается всегда, находки перечислены в отчёте. ИЗМЕРЕНО:
           папка с 5 находками -> rc=0 (поэтому rc этого бинаря НЕЛЬЗЯ
           использовать как «гейт чистоты»: он всегда 0 при успешном анализе);
  rc=1   — в контрактном пути (файл с `@kern:`): нарушение контракта;
  rc=2   — ДИСТРИБУТИВ НЕПОЛОН или нет решателя (`--doctor`): это НЕ «код чист»;
  rc=3   — неверный вызов/нет такого пути.
  ГОТОВЫЙ ГЕЙТ ДЛЯ CI: `examples/ci/kern-gate.yml` + `action.yml` (в репозитории) —
  GitHub Action блокирует PR ТОЛЬКО на находках, внесённых этим изменением
  (`audit-delta`), и различает «нет находок» / «есть находки» / «дистрибутив
  неполон» кодами 0 / 1 / 2.

ЧТО РАБОТАЕТ ВНУТРИ АРХИВА, А ЧТО НЕТ (ИЗМЕРЕНО, #516)
  ./kerna --delta BASE HEAD   считает поведенческую дельту ТОЛЬКО Z3-слоем
           (`--diff-equiv` вшит в бинарь): на разошедшейся паре печатает
           DIVERGED с контрпримером. ЖИВОЙ слой (реальный вызов кода) и
           сеточная проба в упакованном виде НЕДОСТУПНЫ — они требуют
           отдельного `.py`, которого в архиве нет. Это НАЗВАННЫЙ пропуск
           (бинарь печатает его в stderr), а НЕ «поведение то же».
  ./kerna --delta BASE HEAD --live
           ФЛАГ ПРИНИМАЕТСЯ, но в автономном бинаре он ничего не исполняет:
           бинарь ПРЯМО говорит «--live недоступен» (изоляция `_MEIPASS`) и
           работает Z3-слоем. Это сделано осознанно и по безопасности (чужие
           файлы не исполняются без нужды), и это ВИДНО в отчёте: поле
           `semantic_live_applied` = false. Проверяется правилом R9 в
           `make kerna-check`.

ЛИЦЕНЗИЯ: AGPL-3.0-or-later (LICENSE) либо коммерческая (LICENSE-COMMERCIAL.md).
ГРАНИЦЫ: LIMITS.ru.md / LIMITS.md РЯДОМ (в этом же архиве) — что доказывается,
        а что НЕТ. Прочтите до первого аудита.
EOF

( cd "$STAGE" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS )

TAR="$OUT/$NAME.tar.gz"
tar -czf "$TAR" -C "$OUT" "$NAME"
# УРОВЕНЬ РЕЛИЗА (Шаг 2): сумма САМОГО архива — то, что GitHub Action сверяет
# ДО распаковки. Без неё «проверка целостности» была бы только ВНУТРИ архива,
# то есть уже после того, как недоверенные байты распакованы.
( cd "$OUT" && sha256sum "$NAME.tar.gz" > SHA256SUMS )

echo "[OK] $TAR ($(du -h "$TAR" | cut -f1))"
echo "     состав:"; ( cd "$STAGE" && du -h kerna zig-out/bin/kernc .venv/bin/z3 | sed 's/^/       /' )
echo "     распаковка: tar -xzf $(basename "$TAR") && cd $NAME && ./kerna --doctor"
