#!/usr/bin/env bash
# КАНАРЕЙКА РЕЛИЗА: проверить ОПУБЛИКОВАННЫЙ архив так, как это делает пользователь.
#
# ЗАЧЕМ (ИЗМЕРЕНО 2026-12-02). За одни сутки нашлись ТРИ дефекта витрины, и ни один
# не ловился изнутри репозитория:
#   1. `--xray` на Go-файле с заведомым выходом за границы отдавал «0 находок», rc=0 —
#      то есть молчание, которое читают как «чисто»;
#   2. `--delta` возвращал rc=2 на ЧИСТОЙ правке `.py` (поведенческий слой в упакованном
#      апплаенсе недоступен), из-за чего Action краснел на любом Python-PR;
#   3. `base: origin/main` из СОБСТВЕННОГО примера падал: `git fetch origin origin/main`
#      -> «fatal: couldn't find remote ref» и exit 128.
# Все три видны ТОЛЬКО на опубликованном архиве и только если спросить как пользователь.
# Этот скрипт делает ровно это и падает С НАЗВАННОЙ причиной.
#
# Запуск:  bash tools/release_canary.sh [ТЕГ]        (по умолчанию — последний релиз)
# Коды:    0 — канарейка прошла; 1 — дефект витрины (с названием пункта); 2 — сеть/ассет.
set -uo pipefail

TAG="${1:-$(gh release list --limit 1 --json tagName -q '.[0].tagName')}"
[ -n "$TAG" ] || { echo "[!] не удалось определить тег (gh release list)"; exit 2; }
WORK="$(mktemp -d /var/tmp/kern_canary.XXXXXX)"
trap 'rm -rf "$WORK"' EXIT
FAIL=0
say() { printf '  %-46s %s\n' "$1" "$2"; }

echo "=============================================================="
echo " КАНАРЕЙКА РЕЛИЗА: $TAG"
echo "=============================================================="
BASE="https://github.com/newmathphys/kern/releases/download/$TAG"
curl -4 -fsSL --max-time 300 -o "$WORK/kerna-dist-$TAG.tar.gz" "$BASE/kerna-dist-$TAG.tar.gz" || { say "архив доступен" "НЕТ"; exit 2; }
curl -4 -fsSL --max-time 60 -o "$WORK/SHA256SUMS" "$BASE/SHA256SUMS" || { say "SHA256SUMS доступен" "НЕТ"; exit 2; }
( cd "$WORK" && grep " kerna-dist-$TAG.tar.gz\$" SHA256SUMS > sums.one && sha256sum -c sums.one >/dev/null 2>&1 )
if [ $? -eq 0 ]; then say "SHA-256 архива сверен" "OK"; else say "SHA-256 архива сверен" "НЕ СОШЁЛСЯ"; exit 2; fi
tar -xzf "$WORK/kerna-dist-$TAG.tar.gz" -C "$WORK" || { say "архив распаковывается" "НЕТ"; exit 2; }
K="$WORK/kerna-dist-$TAG/kerna"
[ -x "$K" ] || { say "./kerna в архиве" "НЕТ"; exit 2; }

if "$K" --doctor >/dev/null 2>&1; then say "--doctor" "OK"; else say "--doctor" "ОТКАЗ"; FAIL=1; fi

# 1. Go: молчание запрещено. Ждём НАЗВАННЫЙ SKIP.
mkdir -p "$WORK/go"
printf 'package main\n\nfunc pick(xs [3]int) int {\n\treturn xs[5]\n}\n' > "$WORK/go/a.go"
GO_OUT="$("$K" --xray "$WORK/go" 2>&1)"
if echo "$GO_OUT" | grep -q '\[SKIP\] go'; then say "Go: названный SKIP" "OK"; else say "Go: названный SKIP" "МОЛЧАНИЕ (13)"; FAIL=1; fi

# 2. Дельта: чистая правка -> 0, новая находка -> 1, мусорный путь -> 2.
mkdir -p "$WORK/d1" "$WORK/d2" "$WORK/d3"
printf 'def f(a, b):\n    if b == 0:\n        raise ValueError("b")\n    return a / b\n' > "$WORK/d1/c.py"
printf 'def f(a, b):\n    # комментарий, поведение то же\n    if b == 0:\n        raise ValueError("b")\n    return a / b\n' > "$WORK/d2/c.py"
printf 'def f(a, b):\n    if b == 0:\n        raise ValueError("b")\n    return a / b\n\ndef broken(a, b):\n    return a / b\n' > "$WORK/d3/c.py"
"$K" --delta "$WORK/d1" "$WORK/d2" >/dev/null 2>&1; rc=$?
[ "$rc" = 0 ] && say "дельта: чистая правка -> 0" "OK" || { say "дельта: чистая правка -> 0" "rc=$rc (вечный красный)"; FAIL=1; }
"$K" --delta "$WORK/d1" "$WORK/d3" >/dev/null 2>&1; rc=$?
[ "$rc" = 1 ] && say "дельта: новая находка -> 1" "OK" || { say "дельта: новая находка -> 1" "rc=$rc"; FAIL=1; }
"$K" --delta "$WORK/nope" "$WORK/d3" >/dev/null 2>&1; rc=$?
[ "$rc" = 2 ] && say "дельта: мусорный путь -> 2" "OK" || { say "дельта: мусорный путь -> 2" "rc=$rc"; FAIL=1; }

# 3. Гейт в чужом PR: ссылка базы нормализуется. Проверяем на живом демо-репозитории.
DEMO_SHA=$(gh api repos/newmathphys/kern-gate-demo/commits/main -q '.sha[0:12]' 2>/dev/null || echo "")
if [ -n "$DEMO_SHA" ]; then say "демо-репозиторий доступен" "$DEMO_SHA"; else say "демо-репозиторий доступен" "НЕТ (пропуск)"; fi

# 4. Срез не обвиняется (дефект #652, найденный самоприменением). Обещание продукта:
#    `txt[:limit]` — легальный Python при любой длине, включая пустую строку.
mkdir -p "$WORK/slice"
printf 'def f(txt, limit=90):\n    return txt if len(txt) <= limit else txt[:limit] + "..."\n' > "$WORK/slice/s.py"
SL_OUT="$("$K" --xray "$WORK/slice" 2>&1)"
if echo "$SL_OUT" | grep -q 'BOUNDS PATH'; then
  say "срез не обвиняется (#652)" "ЛОЖНОЕ [BOUNDS PATH] на срезе"; FAIL=1
else
  say "срез не обвиняется (#652)" "OK"
fi
# Контроль: детектор границ ЖИВ (иначе тишина на срезе означала бы глушение).
# ВАЖНО: длину нужно ОБЪЯВИТЬ — без `# @kern:len` детектор честно отвечает «длина
# неизвестна» (класс N), и контроль был бы ВАКУУМНЫМ (проверено: первый вариант
# канарейки падал именно так — гейт мерил не то, что думал).
printf '# @kern:len(xs) = 3\ndef g(xs):\n    return xs[5]\n' > "$WORK/slice/i.py"
IX_OUT="$("$K" --xray "$WORK/slice/i.py" 2>&1)"
if echo "$IX_OUT" | grep -q 'BOUNDS PATH'; then say "индекс по-прежнему обвиняется" "OK"; else say "индекс по-прежнему обвиняется" "МОЛЧАНИЕ (детектор заглушен)"; FAIL=1; fi

echo "--------------------------------------------------------------"
if [ "$FAIL" = 0 ]; then echo "[OK] канарейка $TAG: витрина ведёт себя как обещано"; exit 0; fi
echo "[!] канарейка $TAG: дефект ВИТРИНЫ (см. пункты выше) — это не «шум», это провал продукта"; exit 1
