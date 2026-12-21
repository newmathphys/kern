#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""KERN: CAN-FAIL — доказательство, что каждая проверка СПОСОБНА УПАСТЬ.

ЗАЧЕМ. Дефекты #26 и #30 показали: цель может быть «зелёной», НИЧЕГО не
проверяя (кросс-арх падал в qemu, анализатор constant-time был недостижим).
`RC=0` не является доказательством работоспособности проверки — вакуумная
проверка тоже даёт `RC=0`.

МЕТОД (мутационное тестирование САМИХ ПРОВЕРОК, а не кода):
  1. Вносим искусственную поломку (fault) в инвариант, который цель обязана
     защищать.
  2. Запускаем цель.
  3. ОЖИДАЕМ НЕНУЛЕВОЙ код возврата.
     • цель покраснела  -> проверка РАБОТАЕТ   (PASS)
     • цель осталась зелёной -> проверка ВАКУУМНА (FAIL, это дефект)
  4. Откатываем дерево (backup/restore).

Запуск:  python3 tools/canfail.py [--only <имя>] [--list]
"""
import argparse
import atexit
import json
import os
_ZIG_BIN = os.environ.get("ZIG") or "zig"   # ДЕФЕКТ #448: уважать $ZIG

# ДЕФЕКТ #535 (ИЗМЕРЕНО в CI на 9ed7495b): после откатов харнесс ВСЕГДА
# пересобирал Zig-артефакты (`zig build`), даже когда кейс не трогал ни одного
# исходника артефактов. В job `formal-lean` Zig нет — и кейс `lean-sorry`
# (правит `.lean`) падал на пересборке, а не на своей проверке. Правило:
# пересборка ОБЯЗАТЕЛЬНА только если кейс менял источник артефакта
# (`.zig`/`.rs`/`src/…`); иначе это названный пропуск. Защита #guardrail-verdict
# (протухший `libkern.so`) сохранена: любой `.zig` по-прежнему требует сборки.
_PATCHED_PATHS: list[str] = []


def _needs_rebuild() -> list[str]:
    """Файлы, из которых собираются артефакты (пересборка обязательна)."""
    return [p for p in _PATCHED_PATHS
            if p.endswith((".zig", ".rs")) or p.startswith(("src/", "build.zig"))]
import re
import signal
import shutil
import subprocess
import sys
import time
from pathlib import Path

# Путь К СЕБЕ фиксируется на уровне модуля: `__main__` перезапускает харнесс
# в git-worktree (`_reexec_in_worktree`), и относительный `__file__` после
# смены каталога указывал бы в другой файл.
SELF = Path(__file__).resolve()
ROOT = SELF.parent.parent


def sh(cmd: str, timeout: int = 600) -> int:
    """Возвращает код возврата команды (в shell)."""
    p = subprocess.run(["bash", "-lc", cmd], cwd=str(ROOT),
                       capture_output=True, text=True, timeout=timeout)
    return p.returncode


def sh_out(cmd: str, timeout: int = 600):
    """Запустить цель и вернуть (rc, вывод).

    🔴 ДЕФЕКТ #348 (найден полным прогоном): `text=True` без `errors=` падал
    с `UnicodeDecodeError` на ЛЮБОМ не-UTF-8 байте в выводе цели. Кейс
    `pool-limit` упал не по своей вине — «ОШИБКА КЕЙСА: 'utf-8' codec can't
    decode byte 0xd0 in position 590», то есть харнесс объявлял ошибку кейса
    там, где цель просто напечатала байт, не сложившийся в UTF-8 (обрезанный
    многобайтовый символ). Последствие не косметическое: одна такая ошибка
    ПРЯЧЕТ настоящий вердикт кейса — `ОШИБОК КЕЙСОВ 1` вместо «проверка
    покраснела / не покраснела». ИСПРАВЛЕНО: `errors="replace"` — вывод
    декодируется всегда, а решение принимается по СОДЕРЖИМОМУ и rc.
    """
    p = subprocess.run(["bash", "-lc", cmd], cwd=str(ROOT),
                       capture_output=True, text=True, errors="replace",
                       timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


# ============================================================================
#  ИНФРАСТРУКТУРА ОТКАТА И ВЗАИМОИСКЛЮЧЕНИЯ
# ============================================================================
# ЗАЧЕМ. Харнесс пишет прямо в рабочие файлы. Нужно три гарантии:
#   1) откат возвращает ТОЧНО то, что было (включая незакоммиченные правки);
#   2) откат не затирает правку, сделанную третьей стороной во время прогона;
#   3) два экземпляра харнесса не могут работать одновременно.

# Относительные пути файлов, которые ТЕКУЩИЙ кейс реально изменил.
# Заполняется через touch()/patch(). Откат трогает только их.
TOUCHED: set[str] = set()

# Байтовый снимок FAULTABLE-файлов на момент СТАРТА прогона.
# Именно он — источник истины для восстановления: он захватывает и
# незакоммиченные правки, поэтому `git checkout --` больше не нужен.
ORIG_SNAPSHOT: dict[str, bytes] = {}
# ДЕФЕКТ #283: откат восстанавливал БАЙТЫ, но не РЕЖИМ. Кейс, снимающий бит
# исполнения с tools/*.sh (именно так проверяют, что гейт замечает неxecutable
# скрипт), после прерывания оставлял 29 файлов с режимом 644 — и следующий
# прогон падал на «permission denied» вдали от места поломки.
ORIG_MODES: dict[str, int] = {}
ORIG_HASHES: dict[str, str] = {}

# 🔴 ДЕФЕКТ #116 (найден на практике). SHA-256 содержимого файла СРАЗУ ПОСЛЕ
# подсадки кейса (`patch()`), в рамках ТЕКУЩЕГО кейса.
#
# Зачем: `Fault` знает о файле только состояние на СТАРТЕ кейса (бэкап). Если
# файл — который кейс САМ правил — дополнительно изменён третьей стороной
# ПОСЛЕ подсадки, откат из бэкапа молча уничтожает эту правку (защита
# `TOUCHED` такие файлы НЕ ловит: они помечены как «трогал кейс»).
# Практический случай: правка `README.md` во время полного прогона `make
# canfail` была стёрта откатом кейса `artifact-check`.
#
# Решение: перед откатом сверяем ТЕКУЩИЙ хеш с хешем того, что записали МЫ.
# Не совпало -> печатаем предупреждение и НЕ откатываем (чужую правку
# сохраняем; подсадка останется в файле, и финальная проверка «дерево чистое»
# это ГРОМКО покажет — молчаливой потери больше нет).
PATCHED_HASHES: dict[str, str] = {}

# Дефект #242: аттестат — ГЕНЕРИРУЕМЫЙ артефакт. Кейсы `slsa`/`attest`
# пересобирают и переподписывают его; это не «правка третьей стороны»,
# поэтому откат из снимка старта обязан срабатывать всегда.
GENERATED = {"kern.intoto.jsonl", "kern.intoto.sig"}


# 🔴 Держатель файлового объекта блокировки. Без ссылки из модуля Python
# соберёт локальный объект сборщиком мусора, закроет fd и СНИМЕТ flock —
# блокировка «исчезнет» сразу после выхода из функции.
_LOCK_HOLDER: list = []

# ШАГ 7 ПЛАНА: МАРКЕР АКТИВНОЙ МУТАЦИИ. Харнесс пишет ПРЯМО В РАБОЧИЕ ФАЙЛЫ, и
# однажды саботаж ушёл в `main` (`3067a1b`) — CI его поймал, но уже после пуша.
# flock от второго прогона не защищает от КОММИТА, поэтому нужен видимый след.
_MUTATION_MARKER = None


def _clear_mutation_marker() -> None:
    """Снять маркер активной мутации (вызывается из `atexit`).

    Снимается при ЛЮБОМ нормальном выходе и при исключении. При SIGKILL не
    сработает — и это правильно: маркер останется, гейт скажет «замок остался
    после аварии», и человек удалит файл осознанно (урок #50).
    """
    if _MUTATION_MARKER is not None:
        try:
            Path(_MUTATION_MARKER).unlink(missing_ok=True)
        except OSError:
            pass


def touch(rel: str) -> None:
    """Помечает файл как изменённый текущим кейсом (разрешает откат).

    🔴 ДЕФЕКТ #225 (найден аудитом): `patch()` отказывался работать с файлом
    вне FAULTABLE, а `touch()` — молча помечал. В результате кейс правил
    `docs/PROJECT.md` через `touch()` + `write_atomic()`, откат не срабатывал,
    подсадка оставалась в дереве, а финальная проверка (`verify_restored`
    смотрит только FAULTABLE) докладывала «дерево чистое». Класс дефекта #48.
    Теперь `touch()` ведёт себя так же строго, как `patch()`.
    """
    _PATCHED_PATHS.append(rel)
    if rel not in FAULTABLE:
        raise RuntimeError(
            f"{rel} отсутствует в FAULTABLE — правка НЕ будет откачена! "
            f"Добавьте файл в FAULTABLE (дефект #225).")
    TOUCHED.add(rel)


def write_atomic(p: Path, data: bytes) -> None:
    """Атомарная запись: tmp в том же каталоге + os.replace.

    Прямая `write_bytes` при прерывании (SIGKILL, таймаут) может оставить
    файл полузаписанным. os.replace в пределах одной ФС атомарен.

    🔴 ДЕФЕКТ #157 (НАЙДЕН полным прогоном canfail): `os.replace` переносит
    режим ВРЕМЕННОГО файла, а tmp создавался с umask-режимом (0644). Поэтому
    после откатa исполняемые скрипты (`tools/*_check.sh`, 0755) теряли бит
    `+x` — 29 файлов оставались с `old mode 100755 / new mode 100644`.
    ИСПРАВЛЕНО: режим СУЩЕСТВУЮЩЕГО файла сохраняется и применяется к tmp
    ДО `replace`; для нового файла берётся 0644.
    """
    tmp = p.with_name(p.name + ".canfail_tmp")
    tmp.write_bytes(data)
    try:
        mode = p.stat().st_mode & 0o777
    except FileNotFoundError:
        mode = 0o644
    try:
        os.chmod(tmp, mode)
    except OSError:
        pass
    os.replace(tmp, p)


def capture_snapshot() -> None:
    """Считывает байты всех FAULTABLE-файлов ДО прогона."""
    import hashlib
    ORIG_SNAPSHOT.clear()
    ORIG_HASHES.clear()
    ORIG_MODES.clear()
    for rel in FAULTABLE:
        p = ROOT / rel
        if p.exists():
            data = p.read_bytes()
            ORIG_SNAPSHOT[rel] = data
            ORIG_HASHES[rel] = hashlib.sha256(data).hexdigest()
            try:
                ORIG_MODES[rel] = p.stat().st_mode & 0o777
            except OSError:
                pass


def restore_file(rel: str) -> bool:
    """Восстанавливает файл из снимка СТАРТА прогона (без git checkout).

    Возвращает True, если файл действительно был восстановлен.
    Если снимка нет (файла не было на старте) — удаляем созданный файл.
    """
    import hashlib
    p = ROOT / rel
    if rel in ORIG_SNAPSHOT:
        write_atomic(p, ORIG_SNAPSHOT[rel])
        if rel in ORIG_MODES:
            try:
                os.chmod(p, ORIG_MODES[rel])
            except OSError:
                pass
        ok = hashlib.sha256(p.read_bytes()).hexdigest() == ORIG_HASHES[rel]
        if not ok:
            print(f"  [!] ОТКАТ НЕ СОШЁЛСЯ по хешу: {rel}")
        return ok
    if p.exists():
        p.unlink()  # файла не было на старте — значит его создал кейс
        return True
    return False


def acquire_run_lock():
    """Эксклюзивная блокировка прогона через fcntl.flock (ядро снимает её
    даже при SIGKILL — в отличие от файла-флага, дефект #50).

    Возвращает открытый файловый дескриптор (держать до конца процесса)
    либо `BUSY`, если лок дерева занят.

    #482: путь лока ВЫВОДИТСЯ ИЗ ДЕРЕВА (`tools/mutation_lock.py`), а не зашит
    в `/tmp`. Жёсткий путь означал «один лок на машину»: 40-минутный свип в
    главном дереве блокировал любую проверку гейтов. Защита #88b цела — в ОДНОМ
    дереве `canfail` и `mutate_zig` по-прежнему исключают друг друга.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from mutation_lock import acquire as _acquire
    return _acquire(Path(__file__).resolve().parent.parent)



# =========================================================================
#  ДЕФЕКТ #156: ДИВЕРСИЯ ПРИ ВНЕШНЕМ SIGTERM.
# =========================================================================
# ИЗМЕРЕНО (реальный инцидент f01e8fc): прогон, убитый таймаутом оболочки
# (SIGTERM), НЕ выполнил `finally` у `Fault.__exit__`, и патч `.little` ->
# `.big` из кейса `opt-diff-check` остался в дереве, а затем попал в коммит.
# `try/finally` в Python НЕ перехватывает SIGTERM (только KeyboardInterrupt).
# Теперь перед выходом по сигналу откатываем ТЕКУЩИЙ патч из снимка.
_ACTIVE_BACKUP: dict = {}


def _emergency_restore(signum, _frame):
    """Откатывает ТЕКУЩИЙ патч при внешнем сигнале (дефект #156).

    🔴 ДЕФЕКТ #346 (найден при разборе вакуумного прогона): здесь был СВОЙ
    `tmp.write_bytes()` + `os.replace()`, БЕЗ сохранения режима целевого файла.
    Дефект #157 исправлен только в `write_atomic`, а этот путь повторял его
    один в один: каждый SIGTERM снимал бит `+x` у 30 `tools/*_check.sh`
    (0755 -> 0644). Последствие не косметическое — дерево становилось
    «грязным», следующий прогон блокировался инъекционным стражем
    (`[LOCKED] маркеры инъекций/грязный src`), и часть кейсов получала
    «зелёную» цель по НЕВЕРНОЙ причине, то есть доказательство искажалось.
    ИСПРАВЛЕНО: используется ТОТ ЖЕ `write_atomic`, что и в штатном откате —
    единый источник правды. Именно дублирование логики отката и породило
    дефект: чинили один экземпляр, а работал другой.
    """
    for path, data in list(_ACTIVE_BACKUP.items()):
        try:
            write_atomic(path, data)
            print(f"[SIGTERM] восстановлен {path.name} из снимка", file=sys.stderr)
        except OSError as e:
            print(f"[SIGTERM] НЕ удалось восстановить {path}: {e}", file=sys.stderr)
    sys.exit(130)


for _sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
    try:
        signal.signal(_sig, _emergency_restore)
    except (ValueError, OSError):
        pass


class Fault:
    """Контекстный менеджер: ломает файл(ы) и ГАРАНТИРОВАННО откатывает.

    🔴 ДЕФЕКТ #71 (найден на практике, уточняет #63/#69). Раньше `__exit__`
    восстанавливал ВСЕ файлы из переданного списка, а не только те, которые
    кейс РЕАЛЬНО менял. Последствие: если во время кейса файл правил кто-то
    ещё (редактор, другой инструмент), откат возвращал СТАРЫЙ бэкап и молча
    уничтожал эту правку. Именно так была стёрта правка `tools/canfail.py`
    (кейс `svg-overflow`), сделанная во время прогона `make evidence`.

    ИСПРАВЛЕНО:
      * откатываются ТОЛЬКО файлы, помеченные как изменённые (`TOUCHED`);
      * если файл из списка изменился, но кейс его НЕ трогал — это правка
        третьей стороны: печатаем предупреждение и НЕ перезаписываем;
      * запись атомарная (tmp + os.replace), чтобы откат не оставил
       полузаписанный файл при прерывании.
    """

    def __init__(self, files):
        self.files = [ROOT / f for f in files]
        self.backup = {}

    def __enter__(self):
        # 🔴 Дефекты #116/#71: наборы «трогали» и «что записали» — В РАМКАХ
        # кейса. Без сброса файл, тронутый кейсом A, оставался «откатываемым»
        # в кейсе B — и правка третьей стороны затиралась бэкапом кейса B.
        TOUCHED.clear()
        PATCHED_HASHES.clear()
        for f in self.files:
            if f.exists():
                self.backup[f] = f.read_bytes()
                _ACTIVE_BACKUP[f] = self.backup[f]  # для SIGTERM-откатa (#156)
        return self

    def __exit__(self, *exc):
        import hashlib
        for f, data in self.backup.items():
            rel = str(f.relative_to(ROOT))
            cur = f.read_bytes() if f.exists() else None
            if cur == data:
                continue  # кейс файл не менял — трогать нечего
            if rel in GENERATED:
                # Аттестат пересобран/переподписан кейсом — возвращаем снимок
                # старта, не считая это чужой правкой (дефект #242).
                write_atomic(f, data)
                continue
            if rel not in TOUCHED:
                print(f"  [!] ВНИМАНИЕ: {rel} изменился во время кейса, "
                      f"но кейс его НЕ трогал — похоже на правку третьей "
                      f"стороны. НЕ перезаписываю (сохранена).")
                continue
            # 🔴 ДЕФЕКТ #116: файл, который кейс САМ правил, мог быть изменён
            # третьей стороной ПОСЛЕ подсадки. Сверяем с хешем того, что
            # записали МЫ: не совпало -> чужую правку НЕ затираем.
            ph = PATCHED_HASHES.get(rel)
            if ph is not None and cur is not None \
                    and hashlib.sha256(cur).hexdigest() != ph:
                print(f"  [!] ВНИМАНИЕ: {rel} изменён ПОСЛЕ подсадки кейса "
                      f"(хеш не совпал) — откат из бэкапа НЕ выполняю, чтобы "
                      f"не стереть чужую правку. ПРОВЕРЬТЕ ФАЙЛ ВРУЧНУЮ!")
                continue
            write_atomic(f, data)
        return False


FAULTABLE = [
    # #769: кейс `en-surface-check` дописывает прозу в манифест маркетплейса.
    "smithery.yaml",
    # #B4: кейс `mcp-all-tools` правит ДИСПЕТЧЕР `kerna_main` (убирает флаг из
    # EXTRACTOR_FLAGS) — файл обязан быть в списке, иначе подсадка осталась бы
    # в дереве (класс #48/#225).
    "tools/kerna_main.py",
    # v2.9: кейс json-contract правит САМУ проверку контракта (без пересборки
    # Zig) — файл обязан быть в списке, иначе подсадка осталась бы в дереве.
    "tools/json_contract_check.py",
    # окно №78: кейс `law-hunter` правит детектор законов — файл обязан быть
    # в списке, иначе подсадка осталась бы в дереве (класс #225).
    "tools/law_hunter.py",
    # ствол z3-alloc: кейс правит генератор свидетелей — файлы обязаны
    # быть в списке, иначе подсадка осталась бы в дереве (класс #225).
    "tools/_witness.py",
    "tools/api_hunt.py",
    # #493: кейс `license-header` правит ЗАГОЛОВОК фикстуры — файл обязан быть
    # #494: кейс `kerna` правит ДОКТОРА — файл обязан быть в списке, иначе
    # подсадка осталась бы в дереве (класс #225).
    "tools/kerna_doctor.py",
    # #705: кейс `tuple-macros` правит реальную логику AST-проекции — файл обязан
    # быть в списке, иначе подсадка осталась бы в дереве (класс #225).
    "tools/kern_tuple.py",
    # ШАГ 2: кейс `action-doctor` правит `action.yml` — файл обязан быть в
    # списке, иначе подсадка осталась бы в дереве (класс #225).
    "action.yml",
    # #562: кейс `receipts-blind` правит индекс квитанций — файл обязан быть
    # в списке, иначе подсадка осталась бы в дереве (класс #225).
    "docs/capabilities_receipts.json",
    # #568: кейс `project-spec-blind` правит KERN.md фикстуры.
    "tests/fixtures/project_spec/KERN.md",
    # #505: кейс `pilot-gate-blind` правит вердикт `audit_delta` — файл обязан
    # быть в списке, иначе подсадка осталась бы в дереве (класс #225).
    "tools/audit_delta.py",
    # #538: кейс `prove-all-real-blind` правит ожидания стенда — файл обязан
    # быть в списке, иначе подсадка осталась бы в дереве (класс #225).
    # ОКНО №13: кейс `xray-none` мутирует мини-CFG в отдельном модуле.
    "tools/xray_none.py",
    # ОКНО №16: кейс `live-replay` мутирует замок строки резолвера.
    "tools/live_replay.py",
    "tools/prove_all_capabilities_real.py",

    # в списке, иначе подсадка осталась бы в дереве (класс #225).
    "tests/fixtures/precision_clean/clean.py",
    # #489: кейс `kern-scan` правит паспорт аудита — файл обязан быть в списке,
    # иначе подсадка осталась бы в дереве (класс #225).
    "tools/kern_scan.py",
    # #646 (САНКЦИОНИРОВАНО): файлы ниже добавлены ОСОЗНАННО, чтобы кейсы могли
    # доказать способность падать новым гейтам:
    #   tools/funnel_accounting.py — содержит законы @kern:, которые доказывает
    #     `make tools-laws-check`; ломаем закон -> гейт обязан покраснеть;
    #   tools/ci.sh — если тихо убрать вызов гейта из конвейера, число осиротевших
    #     целей растёт (110 -> 111) и `make orphan-gates-check` обязан закричать.
    #     Именно это — самая частая реальная диверсия: «отключить неудобную проверку».
    "tools/funnel_accounting.py",
    "tools/ci.sh",
    # #652: гейт релизных ассетов. Ломаем ПОРОГ разрыва (MAX_TAG_GAP), и кейс
    # обязан покраснеть на фикстуре «21 мёртвый тег» — то есть проверяется
    # поведение, а не текст теста.
    "tools/release_assets_check.py",
    # #656: генератор подписи песочницы. Ломаем СВЕРКУ БАЙТ (sha256 не тех данных),
    # и `playground-check` обязан покраснеть: страница подписывалась бы одним sha,
    # а исполняла другие байты.
    "tools/gen_playground_manifest.py",
    # #668: стенд очной дуэли. Ломаем ПОРОГ побед: стенд, который «выигрывает всегда»,
    # ничего не измеряет. Мутант требует 13 побед из 12 раундов -> гейт обязан упасть.
    "tools/head_to_head.py",
    # #474: кейс `evidence-trust` правит СГЕНЕРИРОВАННУЮ таблицу доказательств
    # (снимает `trusted N` у `PROVEN`) — файл обязан быть в списке, иначе
    # подсадка осталась бы в дереве (класс #225).
    "audits/EVIDENCE.md",
    # #485: кейс `capability-map` правит СГЕНЕРИРОВАННУЮ карту — файл обязан быть
    # в FAULTABLE, иначе подсадка осталась бы в дереве (класс #225).
    "docs/CAPABILITY_MAP.md",
    # #487: кейс `mutate-log` правит лог свипа — файл обязан быть в FAULTABLE.
    "docs/evidence/mutate_full.log",
    # #488: кейс `pcc-demo` портит КОММИТНУТЫЙ сертификат.
    "audits/pcc/cwe191_good_sub_good.proof",
    "docs/evidence/scorecard.json",
    # Дефект #225: кейс `metrics-guard` правит PROJECT.md, а файла не было
    # в списке -> откат не срабатывал, и подсадка оставалась в дереве.
    "docs/PROJECT.md",
    # Дефект #225: кейс `slsa-bad-sig` правит подпись аттестата — тот же класс.
    "kern.intoto.sig",
    "kern.intoto.jsonl",
    "server.json",
    "tests/fixtures/zig_plain_add.zig",
    "tests/fixtures/zig_saturating_add.zig",
    "tests/fixtures/rust_saturating_add.rs",
    "examples/hadamard_matrix.py",
    "tools/parser_security_check.sh",
    "tests/fixtures/inject_comment_in_string.py",
    "tools/evo_fuzzer.py",
    "tools/translation_val_check.py",
    "tools/concolic_check.sh",
    "src/wasm_api.zig",
    "tools/opt_diff_check.sh",
    "tools/dst_check.sh",
    "tools/heal_check.sh",
    "docs/CAPABILITY_STATUS.md",
    # Кейс `charter-text` правит ПРОЗУ устава (заголовок), проверяя, что текст
    # не отстаёт от измерения `charter_check.py` (дефект #350).
    "docs/CHARTER.md",
    "docs/CHARTER.ru.md",
    # Кейс `journal-parity` правит EN-журнал (перенумеровывает запись, чтобы
    # множества номеров RU/EN разошлись). Файл обязан быть в FAULTABLE, иначе
    # подсадка останется в дереве (класс #225).
    "docs/CAPABILITY_STATUS.en.md",
    # Кейс `docs-map-gap` правит КАРТУ документации (`docs/README.md`): убирает
    # ссылку на документ, оставляя его в docs/ — тогда оглавление врёт о составе
    # (дефект #403). Файл обязан быть в FAULTABLE, иначе правка не откатится
    # (класс #48/#225) — предохранитель поймал это на первом прогоне.
    "docs/README.md",
    # Кейс `journal-orphan` правит RU-журнал (переназначает РОДИТЕЛЯ подстроки:
    # `368.1` -> `367.1`). Множество номеров при этом не меняется — покраснеть
    # обязан новый инвариант (2), а не сверка множеств (дефект #370).
    "tools/tree_lock.py",
    # Кейс `trace-check` правит движок Ступени 2 — файл обязан быть в
    # FAULTABLE, иначе подсадка останется в дереве (класс #225).
    "tools/trace_explorer.py",
    "tools/hw_binary_audit.py",
    "tools/bitrot_chaos_check.py",
    "tools/pcc_check.py",
    "tools/xray_check.sh",
    # Дефект #311: кейс `llms-drift` правит генератор llms.txt — файл обязан
    # быть в FAULTABLE, иначе правка не откатится (класс #48/#225).
    "tools/gen_llms_txt.py",
    # Кейс `status-drift` правит генератор снимка состояния — тот же класс,
    # что #225/#311: файл вне FAULTABLE означает, что подсадка останется.
    "tools/gen_status.py",
    # SV-COMP: кейс `svcomp-witness-drop` правит гейт валидации свидетеля —
    # файл обязан быть в FAULTABLE, иначе подсадка останется в дереве (#225).
    "tools/svcomp_witness_check.py",
    # MBPP+: кейс правит детектор `--xray` в `tools/kern_contracts.py`.
    "tools/kern_contracts.py",
    # Нативный фронтенд: кейс правит модуль `src/verifier/zig_ast_verify.zig`.
    "src/verifier/zig_ast_verify.zig",
    # Нативные теории: кейс правит модуль `src/verifier/theory_cli.zig`.
    "src/verifier/theory_cli.zig",
    # SMT-COMP: кейсы пруф-трека правят гейт — тот же класс #225.
    "tools/smtlib_proof_check.py",
    # Кейс `flake` правит набор целей детектора флейки — тот же класс
    # #225/#311/#48: файл вне FAULTABLE означает, что подсадка останется.
    "tools/flake_check.py",
    # Кейс `charter-law-break` правит файл законов устава — тот же класс.
    "charter/laws.py",
    # Кейс `freshness-stale` правит СВИДЕТЕЛЬСТВО (занижает число тестов) —
    # файл обязан быть в FAULTABLE, иначе подсадка останется в дереве (#225).
    "docs/evidence/core_tests.log",
    "tools/gen_tests_check.sh",
    "tools/simplify_check.sh",
    "tools/bounds_check.sh",
    "tools/loop_check.sh",
    "tools/state_inv_check.sh",
    "tools/presets_check.sh",
    "tools/fuzz_corpus_check.py",
    "tools/fuzz_corpus_check.sh",
    "tools/html_canvas_check.sh",
    "tools/bug_hunter.py",
    "tools/bug_hunt_check.sh",
    "tools/rlvr_oracle_check.sh",
    "tools/rag_conflict_check.sh",
    "tools/action_firewall_check.sh",
    "tools/belnap_swarm_check.sh",
    "tools/noninterference_check.sh",
    "tools/mcp_audit_check.sh",
    "tools/anti_cheat_check.sh",
    "tools/pricing_matrix_check.sh",
    "tools/sql_policy_check.sh",
    "tools/ffi_bridge_check.sh",
    "tools/double_spend_check.sh",
    "tools/arbitrage_check.sh",
    "tools/polyglot7_check.sh",
    "tools/float_nan_check.sh",
    "tools/string_contracts_check.sh",
    "examples/xray_demo.py",
    "src/compat.zig",
    "src/core/hash_algo.zig",
    "tools/artifact_check.py",
    # ДЕФЕКТ #356 (ШАГ 0): кейс `casetarget-gap` ломает саму таблицу
    # сопоставления, поэтому файл обязан быть откатываемым.
    "tools/registry.py",
    # ЭТАП 3: кейс `cwe-twins` ослабляет гард в `good`-близнеце.
    "audits/cwe_twins/cwe190_good.c",
    # ИНФРАСТРУКТУРНЫЙ ДОЛГ: кейс `smtlib-tamper` направляет гейт на фикстуру.
    "tools/smtlib_bench_check.py",
    # ЭТАП 4А: кейс `ai-traps` делает ловушку вакуумности безобидной.
    "audits/ai_traps/vacuous_bad.py",
    # ЭТАП 5: кейс `real-cases` ломает первый режим анатомии.
    "audits/real_cases/heal_victim.py",
    # ИСПЫТАНИЕ 3: кейс `pytest-blind` ослабляет КОНТРАКТ в фикстуре — файл
    # обязан быть в FAULTABLE, иначе подсадка останется в дереве (#225).
    "tests/fixtures/pytest_blind_mutants.py",
    # ЭТАП 4Б: кейс `quixbugs-diff` делает контрольную половину вакуумной.
    "tools/quixbugs_diff_check.py",
    "README.md",
    "tools/kern_contracts.py",
    "tools/audits_run.py",
    "src/next/truth.zig",
    "src/main.zig",
    "src/verifier/model_extract.zig",
    "src/core/codec.zig",
    "examples/kern_mcp_server.py",
    "tools/canfail.py",
    "tools/cache_avalanche_bench.py",
    "formal/KernAllMath.lean",
    "src/capi.zig",
    "src/verifier/noninterference.zig",
    "src/verifier/builtin_lia.zig",
    "src/binlevel_probe.zig",
    "src/verifier/admission_gate.zig",
    "src/verifier/array_theory.zig",
    "src/verifier/dag_check.zig",
    "src/tests/litmus_memory_test.zig",
    "src/smt_bench.zig",
    "src/smt_stress.zig",
    "src/chc_bench.zig",
    "src/semantic_probe.zig",
    "docs/kern-architecture.svg",
    "docs/evidence/bench_smt.log",
    "bench/portable_merkle.zig",
    "src/kimg_stress.zig",
    "src/main.zig",
    "src/verifier/chc.zig",
    "src/verifier/dtmc.zig",
    "src/verifier/cegis.zig",
    "src/verifier/nra_quant.zig",
    "src/verifier/z3_bridge.zig",
    "src/verifier/redos.zig",
    "src/verifier/abstract_interp.zig",
    "src/concolic.zig",
    "src/attest.zig",
    "src/verifier/unsat_core.zig",
    "src/verifier/proof_check.zig",
    "tools/proof_checker.py",
    "src/verifier/string_theory.zig",
    "src/tests/alignment_stress.zig",
    "src/core/kernfs_router.zig",
    "src/core/kimg_reader.zig",
    "Makefile",
    "formal/KernSemanticGap.lean",
    "formal/certification/TRACEABILITY_MATRIX.md",
    "src/core/sigbus_guard.zig",
    "src/cov.zig",
    "src/next/truth.zig",
    "src/next/parser.zig",
    "tools/deal_contracts.py",
    "tools/os_signal_flood.py",
    "src/core/eq2.zig",
    "benchmarks/full_spectrum/06_kimg_ed25519.json",
    "src/next/state_axes.zig",
    "src/next/evidence_ledger.zig",
    "src/core/kimg_reader.zig",
    "src/proof_cache.zig",
    "src/runtime/kern_x.zig",
    "audits/codecheck/py_abs_ok.py.expect.json",
    "audits/codecheck/py_abs_ok.py",
    "docs/evidence/example_why_kern/lcm_numerator.c",
    "audits/codecheck/py_abs_bad.py.expect.json",
    "src/core/kernfs_router.zig",
    "src/core/kimg_writer.zig",
    "tools/mutate_zig.py",
    "tools/bench_json.py",
    "src/kern_bench.zig",
    "src/perf_bench.zig",
    "src/stress_real.zig",
    "tests/stress_1m.zig",
    "tests/fixtures/valid_v1_3.kimg",
    "zig-out/bin/kernc",
    # 🔴 ДЕФЕКТ #115: аттестуется НЕ `kernc`, а `kernc-hermetic` (`SUBJECTS`
    # в tools/slsa_provenance.py). Кейс `slsa` подсаживал неаттестуемый файл,
    # цель оставалась зелёной -> кейс был ВАКУУМНЫМ. Файл обязан быть здесь,
    # иначе `touch()` откажет и правка не будет откачена.
    "zig-out/bin/kernc-hermetic",
    "src/core/blake3_simd8.zig",
    # УЛУЧШЕНИЯ v2.5: фикстуры и цели, которые canfail обязан уметь ломать.
    "examples/contracts_demo.py",
    "examples/refactor_before.py",
    "examples/refactor_after.py",
    "examples/self_verify.zig",
    "examples/edge_cases.zig",
    "examples/edge_cases.py",

    # ОКНО №38: кейсы новых ворот (contract/evidence/hero/transfer/matrix/hunt)
    # патчат ЭТИ генераторы. ИЗМЕРЕНО в CI 46453098570: без записи в FAULTABLE
    # кейсы честно отказывались работать («правка НЕ будет откачена»), и шаг
    # CAN-FAIL падал на них — то есть защита сработала, но список отстал.
    "tools/gen_contract.py",
    "tools/gen_evidence_index.py",
    "tools/gen_transfer_bundle.py",
    # #680: кейс `transfer-guard` теперь саботирует САМ АРТЕФАКТ (а не
    # нормализатор, который после #674 стал структурным и на результат не
    # влияет). Артефакты обязаны быть в списке, иначе откат их не вернёт
    # (класс #225).
    "TRANSFER/INDEX.json",
    "TRANSFER/MANIFEST.sha256",
    "tools/hero_path.py",
    "tools/env_snapshot.py",
    "tools/nightly_hunter.py",
    "tools/hunt_filter.py",
    # кейс hero-path-guard портит САМ ЛОГ: файл обязан восстанавливаться,
    # иначе подсадка останется в дереве (класс #225).
    "docs/evidence/hero_path.log",
]


def clean_slate() -> None:
    """Восстанавливает файлы из списка ломаемых, ЕСЛИ они отличаются от git.

    ⚠️ ВАЖНО (дефект #48): раньше восстанавливались только файлы, «повреждённые»
    по признаку «не читается как UTF-8 или пуст». Этого НЕ хватило: если
    харнесс ПРЕРВАТЬ (`pkill`) между правкой и откатом, файл остаётся
    синтаксически ВАЛИДНЫМ, но изменённым — и правка уходит в коммит.
    Именно так в коммит f418c87 попала строка
    `theorem CANFAIL_PROBE : True := by sorry` в `formal/KernAllMath.lean`,
    что ломало заявление «0 sorry».

    ⚠️ И почему нельзя просто `git checkout --` по всему списку: это СТИРАЕТ
    законные незакоммиченные правки (проверено: так пропали фиксы #36/#37).

    ⚠️ Дефект #71: поэтому восстановление идёт из БАЙТОВОГО СНИМКА, снятого
    НА СТАРТЕ прогона (`ORIG_SNAPSHOT`) — он включает и незакоммиченные
    правки. Удалённые файлы возвращает `restore_file()` из того же снимка.

    РЕШЕНИЕ: этот шаг только СООБЩАЕТ о файлах, отличающихся от git, чтобы
    разработчик знал, что дерево грязное. Отказом это быть перестало —
    откат из снимка безопасен для незакоммиченной работы.
    """
    dirty = []
    for f in FAULTABLE:
        p = ROOT / f
        if not p.exists():
            # удалён — восстановим из снимка (дефект #46)
            restore_file(f)
            continue
        if p.suffix in (".kimg",) or p.name == "kernc":
            continue  # бинарные — не сравниваем текстом
        r = subprocess.run(["git", "diff", "--quiet", "--", f], cwd=str(ROOT),
                           capture_output=True, timeout=900)
        if r.returncode != 0:
            dirty.append(f)

    if dirty:
        print("[!] ВНИМАНИЕ: файлы из FAULTABLE отличаются от git (незакоммиченные правки):")
        for f in dirty[:10]:
            print(f"      {f}")
        print("    Харнесс НЕ трогает их (чтобы не стереть вашу работу), но после")
        print("    прогона они могут остаться изменёнными. Рекомендация:")
        print("      git add -A && git commit   # зафиксируйте правки ДО прогона")
        print("    Иначе `git add -A` после харнесса может закоммитить диверсию (#48).")


def is_build_output(rel: str) -> bool:
    """Артефакт сборки (выход `zig build`), а не исходник.

    🔴 ДЕФЕКТ #76: `zig-out/bin/kernc` входил в снимок целостности. Кейс
    `slsa-hash` дописывает в бинарник байты, харнесс затем ПЕРЕСОБИРАЕТ
    артефакты — а Debug-сборка Zig 0.17 не бит-воспроизводима (дефект #56,
    недетерминированный порядок error-set в .debug_info/.debug_str).
    Поэтому после финальной пересборки хеш артефакта не совпадал со снимком,
    и `verify_restored` ложно сообщал «харнесс оставил изменения» ->
    `canfail` выходил с кодом 1 -> КРАСНЫЙ CI (KERN CI #53-#54).

    Проверка целостности существует ради ИСХОДНИКОВ: «харнесс не оставил
    следов в дереве». Выходы сборки к этому не относятся — их всё равно
    перезаписывает следующий `zig build`.
    """
    return rel.startswith("zig-out/") or rel.startswith(".zig-cache/")


_TRACKED_SET: set | None = None


def _is_tracked(rel: str) -> bool:
    """Есть ли файл В GIT (а не только в рабочей копии)?

    ДЕФЕКТ #694: `TRANSFER/*` генерируется и заигнорен, поэтому «изменение в
    дереве» для него — не изменение: закоммитить его всё равно нельзя, а байты
    зависят от СЕКУНДЫ генерации. Один `git ls-files` на прогон (кэш), а не
    вызов на каждый файл: в FAULTABLE сотни записей.
    """
    global _TRACKED_SET
    if _TRACKED_SET is None:
        r = subprocess.run(["git", "ls-files", "-z"], cwd=str(ROOT),
                           capture_output=True, timeout=300)
        _TRACKED_SET = {s for s in r.stdout.decode("utf-8", "replace").split("\0") if s}
    return rel in _TRACKED_SET


def snapshot_faultable() -> dict:
    """SHA-256 «ломаемых» ИСХОДНИКОВ на момент старта (артефакты сборки — нет)."""
    import hashlib
    out = {}
    for f in FAULTABLE:
        if is_build_output(f):
            continue
        p = ROOT / f
        if p.exists():
            out[f] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def restore_missing() -> list:
    """Восстанавливает файлы, которые кейс УДАЛИЛ (а не испортил).

    ⚠️ ЗАЧЕМ (ДЕФЕКТ #46, найден на практике): кейс `cert` делал
    `unlink()` для `formal/certification/TRACEABILITY_MATRIX.md`.
    `verify_restored()` проверял только СУЩЕСТВУЮЩИЕ файлы, поэтому
    удаление не заметил — и оно попало в КОММИТ `92bf484` (тот же класс,
    что дефект #38). Теперь отсутствие файла из FAULTABLE — это ОШИБКА,
    и файл немедленно восстанавливается из git.
    """
    missing = []
    for f in FAULTABLE:
        if is_build_output(f):
            continue
        p = ROOT / f
        if not p.exists():
            # ДЕФЕКТ #694: файл вне git (генерируемый артефакт) не «удалён
            # кейсом» в том смысле, в котором это ломает дерево, — вернуть его
            # из git нельзя, а `restore_file` без снимка его ПРОСТО УДАЛИТ.
            if not _is_tracked(f):
                continue
            missing.append(f)
            restore_file(f)
    return missing


def verify_restored(snap: dict) -> list:
    """Проверяет, что после прогона НИ ОДИН исходник не остался испорченным.

    ⚠️ ЗАЧЕМ (найдено на практике, КРИТИЧНО): файл, которого НЕТ в FAULTABLE,
    не откатывается. Так `z3_bridge.zig` остался с диверсией кейса
    `pool-limit` — и она попала в КОММИТ (8c1e540). Этот контроль ловит
    такой класс ошибок: харнесс не должен оставлять следов в дереве.

    ДЕФЕКТ #46: проверялись только существующие файлы, поэтому УДАЛЕНИЕ
    (`unlink()`) не замечалось. Теперь отсутствие — тоже ошибка.

    ДЕФЕКТ #694 (нашёл КРАСНЫЙ CI 2026-12-07, коммит c4ca7009; локально НЕ
    воспроизводился): проверка штрафовала файлы, которых В GIT НЕТ. `TRANSFER/*`
    генерируется `tools/gen_transfer_bundle.py` и заигнорен, а внутри поля
    `generated_at` — текущая СЕКУНДА. Любой шаг, перегенерировавший пакет
    ПОСЛЕ снимка (кейс, зависимость `make`, предшествующий шаг workflow),
    менял байты — и `verify_restored` объявлял «харнесс оставил изменения в
    дереве», хотя в дереве git ничего не изменилось. Следствие: `verify` и
    `formal-lean` красные при зелёном локальном контуре (у меня файл был
    перегенерирован в ту же секунду и совпал).

    Смысл контроля — ИСХОДНИКИ, которые можно закоммитить. Артефакт вне git
    этим контролем не проверяется (тот же принцип, что `is_build_output`, #76);
    его откат делает `Fault` по списку TOUCHED.
    """
    import hashlib
    bad = list(restore_missing())
    for f, h in snap.items():
        if not _is_tracked(f):
            continue                      # #694: артефакт вне git — не «дерево»
        p = ROOT / f
        cur = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
        if cur != h:
            bad.append(f)
    return bad


def patch(path: str, old: str, new: str) -> None:
    """Замена подстроки в файле (падает, если подстрока не найдена).

    ⚠️ ПРЕДОХРАНИТЕЛЬ (найден на практике): если файла НЕТ в FAULTABLE,
    его правка НЕ будет откачена и останется в дереве. Именно так
    `z3_bridge.zig` остался испорченным после кейса `pool-limit`.
    """
    if path not in FAULTABLE:
        raise RuntimeError(
            f"{path} отсутствует в FAULTABLE — правка НЕ будет откачена! "
            f"Добавьте файл в FAULTABLE.")
    touch(path)
    p = ROOT / path
    # Ретрай: возможна ГОНКА — файл читается, пока его пишет предыдущая
    # операция отката (найдено на практике: транзиентный UnicodeDecodeError
    # в кейсе pool-limit при полном прогоне).
    s = None
    for attempt in range(5):
        try:
            s = p.read_text(encoding="utf-8")
            break
        except UnicodeDecodeError:
            if attempt == 0:
                # Первая попытка: файл мог быть повреждён прерванным прогоном.
                restore_file(path)
            time.sleep(0.2)
    if s is None:
        raise RuntimeError(f"не удалось прочитать {path} как UTF-8 после 5 попыток")
    if old not in s:
        raise RuntimeError(f"шаблон не найден в {path}: {old[:60]!r}")
    # ДЕФЕКТ #297: якорь, встречающийся БОЛЬШЕ ОДНОГО РАЗА, — это ловушка.
    # `replace(..., 1)` молча бьёт по ПЕРВОМУ вхождению. Так кейс `contracts`
    # после появления `explain` (в котором тот же `if "ДОКАЗАНО" ...`) patched
    # ЧУЖОЕ место: поломка внесена, цель зелёная → ВАКУУМНЫЙ кейс, и CI
    # покраснел по неверной причине. Теперь неоднозначность — ошибка кейса.
    hits = s.count(old)
    if hits > 1:
        raise RuntimeError(
            f"якорь НЕОДНОЗНАЧЕН в {path}: {hits} вхождений — уточните контекст "
            f"(добавьте соседние строки): {old[:80]!r}")
    p.write_text(s.replace(old, new, 1), encoding="utf-8")
    # 🔴 Дефект #116: фиксируем, ЧТО именно записали МЫ. По этому хешу откат
    # отличит собственную подсадку от правки третьей стороны (см. Fault.__exit__).
    import hashlib
    PATCHED_HASHES[path] = hashlib.sha256(p.read_bytes()).hexdigest()


# ==========================================================================
# КЕЙСЫ: (имя, что проверяем, команда, инъекция поломки, таймаут)
# ==========================================================================


def patch_all(path: str, old: str, new: str) -> None:
    """Заменить ВСЕ вхождения подстроки (осознанно, не «угадать нужное»).

    Нужен там, где одна и та же проверка продублирована в коде (например,
    сверка digest в двух путях KERNFS) и диверсия обязана попасть в каждый
    экземпляр, иначе «зелёная» цель ничего не докажет.
    """
    if path not in FAULTABLE:
        raise RuntimeError(
            f"{path} отсутствует в FAULTABLE — правка НЕ будет откачена! "
            f"Добавьте файл в FAULTABLE.")
    touch(path)
    p = ROOT / path
    s = p.read_text(encoding="utf-8")
    if old not in s:
        raise RuntimeError(f"шаблон не найден в {path}: {old[:60]!r}")
    p.write_text(s.replace(old, new), encoding="utf-8")
def case_avalanche():
    """Лавина SHA-256. ЛОМАЕМ: подменяем SHA-256 на «наивный» хэш."""
    patch("tools/cache_avalanche_bench.py",
          "    return h.digest()",
          "    return weak_key(proof)")
    return "make avalanche"


def case_bench_json():
    """Детерминированный бенчмарк. ЛОМАЕМ: считаем «наивный» хэш основным ключом.

    Тогда лавина перестаёт быть ~50 % (становится ~3 %), цепочка коллизий вырастает до
    размера таблицы, и вердикт инструмента ОБЯЗАН стать FAIL (ненулевой код возврата).
    Если цель останется зелёной — значит бенчмарк перестал что-либо проверять.
    """
    patch("tools/bench_json.py",
          "    kern = measure(args.n, kern_key)",
          "    kern = measure(args.n, weak_key)")
    return "make bench-json"


def case_lean_sorry():
    """Lean без sorry. ЛОМАЕМ: добавляем `sorry` в доказательство."""
    p = ROOT / "formal" / "KernAllMath.lean"
    touch("formal/KernAllMath.lean")
    with p.open("a", encoding="utf-8") as f:
        f.write("\ntheorem CANFAIL_PROBE : True := by sorry\n")
    return "bash formal/check.sh"


def case_binlevel_earlyexit():
    """Constant-time. ЛОМАЕМ: добавляем РАННИЙ ВЫХОД в constantTimeEqual."""
    patch("src/verifier/noninterference.zig",
          "    for (a, b) |x, y| acc |= x ^ y; // без ветвлений и раннего выхода",
          "    for (a, b) |x, y| { if (x != y) return false; acc |= x ^ y; } // ЛОМАЕМ")
    return "make binlevel"


def case_disasm_dce():
    """Diff-disasm. ЛОМАЕМ: убираем зондирующую функцию."""
    patch("src/binlevel_probe.zig",
          "pub export fn kern_early_exit_equal(",
          "pub fn kern_early_exit_equal_disabled(")
    return "make disasm"


def case_svg_overflow():
    """Геометрия SVG-баннера. ЛОМАЕМ: подставляем строку шире панели.

    XML остаётся ВАЛИДНЫМ, поэтому проверка XML-валидности такой дефект не
    видит — подпись «уезжает» в соседнюю панель. Именно так выглядел баннер.
    """
    p = ROOT / "docs" / "kern-architecture.svg"
    touch("docs/kern-architecture.svg")
    s2 = p.read_text(encoding="utf-8")
    s2 = s2.replace(
        '<text x="303" y="171" class="lbl">BLAKE3 default / raw ~90 GB/s</text>',
        '<text x="303" y="171" class="lbl">BLAKE3 default / raw ~90 GB/s / safe 390 MB/s (2.6 GB/s @64K) / extra</text>',
        1,
    )
    p.write_text(s2, encoding="utf-8")
    return "make svg-check"


def case_simd8_masking():
    """Пакетный SIMD-8 BLAKE3. ЛОМАЕМ: убираем ПОЛОСНОЕ маскирование.

    В одной пачке длины объектов разные (0..1024), поэтому число блоков у полос
    разное. `@select(u32, active, next_cv, cv[i])` не даёт «лишним» полосам
    испортить своё состояние. Если маскирование убрать, дайджесты коротких
    объектов перестанут совпадать со `std.Blake3` — тест бит-в-бит обязан
    покраснеть.
    """
    patch(
        "src/core/blake3_simd8.zig",
        "        cv[i] = @select(u32, active, next_cv, cv[i]);",
        "        cv[i] = next_cv; // ДЫРА: неактивные полосы тоже перезаписаны\n"
        "        _ = active;",
    )
    return "zig test src/core/blake3_simd8.zig"


def case_proof_checker_hole():
    """Независимый пруф-чекер. ЛОМАЕМ: отключаем запрет дыр в выводе.

    Если проверка `isHole` перестанет срабатывать, подделанный сертификат с
    правилом `hole` пройдёт как «доказанный» — то есть KERN снова начнёт верить
    решателю на слово. Тест «правило-дыра hole отвергается» обязан покраснеть.
    """
    patch(
        "src/verifier/proof_check.zig",
        "fn isHole(r: []const u8) bool {\n"
        "    for (HOLE_RULES) |h| if (std.mem.eql(u8, h, r)) return true;\n"
        "    return false;\n}",
        "fn isHole(r: []const u8) bool {\n"
        "    _ = r;\n"
        "    return false; // ДЫРА: запрет дыр отключён\n}",
    )
    return "zig test --dep compat -Mroot=src/test_root.zig -Mcompat=src/compat.zig"


def case_proof_checker_binding():
    """Независимый пруф-чекер. ЛОМАЕМ: отключаем привязку посылок к контракту.

    Тогда `(asserted (< x 999))` — формула, которой в задаче НЕ было, — пройдёт
    как законная посылка. Тест «подменённая посылка (fake assume) отвергается»
    обязан покраснеть.
    """
    patch(
        "src/verifier/proof_check.zig",
        "            if (found) v.premises_bound += 1 else v.premises_unbound += 1;",
        "            v.premises_bound += 1; // ДЫРА: привязка не проверяется\n"
        "            _ = found;",
    )
    return "zig test --dep compat -Mroot=src/test_root.zig -Mcompat=src/compat.zig"


def case_evidence_gate():
    """Жёсткий гейт свидетельств. ЛОМАЕМ: дописываем RC=1 в опубликованный лог.

    Гейт обязан это заметить: каталог docs/evidence/ — то, что аудитор
    открывает первым, и лог с ненулевым кодом означает «проект публикует
    провал рядом с заявлением об успехе».
    """
    p = ROOT / "docs" / "evidence" / "bench_smt.log"
    touch("docs/evidence/bench_smt.log")
    with p.open("a", encoding="utf-8") as f:
        f.write("\nRC=1\n")
    return "make evidence-gate"


def case_kern_guard():
    """ОКНО №18. ЛОМАЕМ `kern_guard`: инструмент перестаёт вызывать сканер.

    `rows = LR.run_all(LR.scan(...))` заменяется на пустой список: гейт
    `mcp-selftest` ждёт `[CONFIRMED] ... ZeroDivisionError` на краю
    `period = 0`, а получит `[CLEAN]`. Останется зелёным — значит проверка
    «агент получает только физически подтверждённые краши» вакуумна.
    """
    patch("examples/kern_mcp_server.py",
          "            rows = LR.run_all(LR.scan(str(f)))",
          "            rows = []   # ЛОМАЕМ (#18): сканер больше не вызывается")
    return "make mcp-selftest"


def case_mcp_server():
    """MCP-сервер: конфликт Белнапа схлопывается в доказательство.

    ЛОМАЕМ: в JOIN_K убираем ветку конфликта, и при p=1, n=1 сервер отвечает
    `T` вместо `B`. Это ровно тот класс дефекта, против которого построен
    проект: противоречие выдаётся за доказательство. Живой self-test
    (tools/mcp_selftest.py) обязан это заметить.
    """
    # ДЕФЕКТ #455: якорь обновлён под новый код (процедура #113). РАНЬШЕ он
    # указывал на `state = "B" if (p and n) else …`, которого в `HEAD` НЕ БЫЛО
    # (там стоял схлопывающий вариант) -> якорь был НЕ ПРИМЕНИМ, кейс ошибался,
    # и дефект жил при зелёном контуре. ИЗМЕРЕНО: `canfail --check-anchors`
    # сообщал «ЯКОРЯ НЕ ПРИМЕНИМЫ: examples/kern_mcp_server.py (canfail.py:880)».
    # Теперь логика в чистой `_belnap_state`, и ломается ИМЕННО ветка конфликта.
    patch("examples/kern_mcp_server.py",
          '        return "B"          # КОНФЛИКТ: и доказательство, и опровержение',
          '        return "T"          # ПОДСАДКА #455: конфликт схлопнут')
    return "make mcp-selftest"


def readme_hash_anchor() -> str:
    """Строка объявленного в README sha256 — её и «ломает» кейс артефакта.

    🔴 ДЕФЕКТ, НАЙДЕННЫЙ CI #68/#69 (коммиты 7c44115 и ac6ed4f, шаг CAN-FAIL).
    Здесь был ЖЁСТКО ЗАПИСАН хеш `4360a1cb…`. При релизе v2.4.0 артефакт был
    ЗАКОННО пересобран, README получил новый хеш `f03ab8e6…`, строка-якорь
    исчезла, и `patch()` упал с «подстрока не найдена» -> КЕЙС ОШИБСЯ ->
    `python3 tools/canfail.py` вернул 1 -> шаг CAN-FAIL покраснел в CI,
    хотя ни одна проверка проекта не была нарушена.

    УРОК: тест не должен зависеть от КОНКРЕТНОГО значения данных, которыми он
    не владеет. Теперь якорь берётся ИЗ README, поэтому пересборка релиза
    кейс не ломает.
    """
    import re as _re
    txt = (ROOT / "README.md").read_text(encoding="utf-8", errors="replace")
    m = _re.search(r"#\s*[0-9a-f]{64}", txt)
    if not m:
        raise RuntimeError("в README.md нет объявленного sha256 (64 hex) — "
                           "кейс артефакта не может быть применён")
    return m.group(0)






def case_contracts():
    """Контракты: нарушение контракта объявляется ДОКАЗАННЫМ.

    ЛОМАЕМ: снимаем условие вердикта, поэтому ЛЮБОЙ контракт печатается как
    `[PASS] ... ДОКАЗАНО`. Тогда `withdraw_buggy` (в котором списание уходит
    в минус) перестаёт быть отвергнутым, и `--expect-demo` обязан покраснеть.
    """
    # ЯКОРЬ ОБЯЗАН БЫТЬ СИНХРОНЕН С КОДОМ. Здесь стояло
    # `if "ДОКАЗАНО" in out and r.returncode == 0:` — после рефакторинга
    # `_demo()` (переход на общий `run_kernc`, возвращающий `rc`) шаблон
    # исчез, и кейс ОШИБСЯ. Найдено ПОЛНЫМ локальным прогоном canfail —
    # то есть ровно тем шагом, который краснел в облачном CI.
    patch("tools/kern_contracts.py",
          '            if "ДОКАЗАНО" in out and rc == 0:\n'
          '                proof = ""',
          '            if True:  # ДИВЕРСИЯ: любой контракт объявляется доказанным\n'
          '                proof = ""')
    return "make contracts"


def kern_version_anchor() -> str:
    """Строка объявления версии в `src/main.zig` — её и «ломает» кейс версии.

    🔴 ТОТ ЖЕ КЛАСС, ЧТО ДЕФЕКТ #113 (и ещё один корень красного CI #68/#69).
    Здесь была ЖЁСТКО ЗАПИСАНА версия `v2.3.0`. Релиз v2.4.0 обновил строку,
    якорь исчез, `patch()` упал -> КЕЙС ОШИБСЯ -> шаг CAN-FAIL покраснел.
    Теперь версия берётся ИЗ КОДА, поэтому ЛЮБОЙ будущий релиз кейс не ломает.
    """
    import re as _re
    txt = (ROOT / "src" / "main.zig").read_text(encoding="utf-8", errors="replace")
    m = _re.search(r'pub const KERN_VERSION = "[^"]+";', txt)
    if not m:
        raise RuntimeError("в src/main.zig нет `pub const KERN_VERSION = \"...\";`")
    return m.group(0)


def case_version_consistency():
    """Версия: баннер `usage` отстал от `--version` (дефект #97).

    ЛОМАЕМ: в баннере возвращаем старую версию. `make version-check` обязан
    покраснеть: пользователь, запустивший `kernc` без аргументов, увидел бы
    ДРУГУЮ версию, чем `kernc --version`.
    """
    patch("src/main.zig",
          kern_version_anchor(),
          'pub const KERN_VERSION = "v1.3";')
    return "make version-check"


def case_skip_exit_n():
    """kernx: `exit 2` (SKIP) снова считается ОПРОВЕРЖЕНИЕМ (F), а не N.

    ЛОМАЕМ: убираем ветку пропуска в `Bit.ofExit`, и код 2 снова даёт `n = true`
    (F). Тест «SKIP (exit 2) -> N» обязан покраснеть: пропущенная проверка
    не является ни доказательством, ни опровержением (дефект #96).
    """
    patch("src/next/truth.zig",
          "        if (exit_code == skip_exit_code) return .{}; // N: нет свидетельства",
          "        if (false) return .{};  // ДИВЕРСИЯ: SKIP снова даёт F")
    return "make test-next"


def case_kimg_deflate():
    """Сжатие: флаг `--deflate` печатает «включено», но НЕ сжимает.

    ЛОМАЕМ: кодек остаётся `raw`, хотя сообщение о сжатии выводится. Это
    ровно класс «молчаливо сломанная проверка»: инструмент ЗАЯВЛЯЕТ сжатие,
    а образ не уменьшается. `make kimg-deflate` обязан покраснеть.
    """
    patch("src/main.zig",
          "            b.compress = .deflate;",
          "            b.compress = .raw;  // ДИВЕРСИЯ: заявляем сжатие, не сжимаем")
    return "make kimg-deflate"


def case_contracts_branches():
    """Ветвления: `if` НЕ транслируется в `ite` (ветка отброшена).

    ЛОМАЕМ: `ast.If` перестаёт обрабатываться, поэтому функции с ветвлениями
    уходят в SKIP. Тогда `withdraw_missing_neg` (баг с отрицательной суммой)
    НЕ будет найден, и `--expect-demo` обязан покраснеть: проверка, которая
    не ловит баг, не должна оставаться зелёной.
    """
    # #297: якорь уточнён контекстом — `if isinstance(st, ast.If):` встречается 8 раз.
    # #327: код СРАЗУ ПОСЛЕ `if` изменился (добавлены гарды ветвления), и прежний
    # двухстрочный якорь перестал совпадать. Харнесс сообщил об этом сам
    # («ЯКОРЯ НЕ ПРИМЕНИМЫ»), а не пропустил молча. Новый якорь — строка
    # `then_expr = body_smt(st.body, then_env)`: она встречается РОВНО ОДИН раз.
    # Диверсия обнуляет значение ветки THEN -> ветвления фактически отброшены.
    patch("tools/kern_contracts.py",
          "                then_expr = body_smt(st.body, then_env)",
          "                then_expr = None  # ДИВЕРСИЯ: ветка THEN отброшена")
    return "make contracts"


def case_vacuous_requires():
    """Вакуумное предусловие: `false => anything` объявляется ДОКАЗАННЫМ.

    ЛОМАЕМ: снимаем отдельную проверку ВЫПОЛНИМОСТИ `requires`. Тогда
    `withdraw_vacuous` (противоречивое `amount > 10 and amount < 5` и
    НАМЕРЕННО сломанное тело) проходит как ДОКАЗАННЫЙ, а `--expect-demo`
    обязан покраснеть: детектор вакуумных контрактов не должен быть
    декоративным (УЛУЧШЕНИЕ №1).
    """
    patch("tools/kern_contracts.py",
          '                if "ДОКАЗАНО" in outv:',
          '                if False:  # ДИВЕРСИЯ: вакуумный requires не проверяем')
    return "make contracts"


def case_contract_lock():
    """Замок контрактов: ОСЛАБЛЕНИЕ спецификации не замечается.

    ЛОМАЕМ: удаляем строку `# @kern:ensures` из демо-файла — ровно тот чит,
    которым ИИ-агент «проходит» `make contracts`, не чиня код. Цель
    `contracts-lock-check` ОБЯЗАНА покраснеть (rc=2); если остаётся зелёной,
    замок бесполезен (УЛУЧШЕНИЕ №2).
    """
    patch("examples/contracts_demo.py",
          "# @kern:ensures  result == balance - amount and result < balance\n"
          "def withdraw(",
          "def withdraw(")
    return "make contracts-lock-check"


def case_contract_lock_coarse():
    """#382 SABOTAGE: критерий покрытия замка снова «содержит `@kern:`».

    Точный критерий (`CONTRACT_LINE`: аннотация в КОММЕНТАРИИ в начале
    строки) отличает КОНТРАКТ от ИНСТРУМЕНТА, который лишь упоминает
    контракты — в докстринге, в метке вывода, в генераторе строк. ИЗМЕРЕНО:
    из 6 «незапечатанных» файлов контрактами были 2, а 4 — инструменты.

    ЛОМАЕМ: возвращаем грубую подстроку -> 4 инструмента снова становятся
    «незапечатанными файлами» -> `contracts-lock-check` ОБЯЗАН покраснеть.
    Если остаётся зелёным, различение контракта и инструмента ничего не
    значит — и замок снова начнёт обвинять невиновных (класс #290/#296).
    """
    patch("tools/kern_contracts.py",
          "            if CONTRACT_LINE.search(text):",
          "            if \"@kern:\" in text:  # ЛОМАЕМ: грубый критерий (#382)")
    return "make contracts-lock-check"


def case_xray_ext_silent():
    """#381 SABOTAGE: граница по расширениям снова МОЛЧАЛИВАЯ.

    `_XRAY_EXTS` был ВТОРЫМ списком «известного», разошедшимся с `CLIKE_EXT`:
    парсер C++ УМЕЛ, а `--xray` выбрасывал `.cpp`/`.cc` молча. ИЗМЕРЕНО на
    официальном датасете Meta: 46% файлов (876 из 1916) были невидимы, а
    строка «файлов к сканированию: N» читалась как «в каталоге N файлов».

    ЛОМАЕМ: возвращаем ЛИТЕРАЛ без `.cpp`/`.cc` -> `.cpp` перестаёт
    сканироваться -> `xray-check` ОБЯЗАН покраснеть. Если остаётся зелёным,
    проверка границы по расширениям ничего не значит.
    """
    patch("tools/kern_contracts.py",
          "_XRAY_EXTS = CLIKE_EXT | {\".py\"}",
          "_XRAY_EXTS = {\".py\", \".ts\", \".js\", \".go\", \".zig\", \".c\", \".h\", \".rs\"}"
          "  # ЛОМАЕМ (#381): второй список без .cpp/.cc")
    return "bash tools/xray_check.sh"


def case_oracle_dtmc_wrong():
    """ШАГ D SABOTAGE: аналитика DTMC снова становится неверной.

    Оракул сравнивает аналитическую P из ЯДРА с РЕАЛЬНОЙ симуляцией. Если
    ядро считает неверно, оракул ОБЯЗАН покраснеть — иначе «физический
    оракул» ничего не проверяет и остаётся моделью против модели.

    ЛОМАЕМ: `acc += p * x[j]` -> `acc += p * x[j] * 2.0` — вероятность
    удваивается (0.01 -> 0.02), симуляция даёт ~0.0092, разница 0.0108
    больше допуска 4*sigma=0.004. Цель `oracle-dtmc-check` обязана упасть.
    """
    patch("src/verifier/dtmc.zig",
          "                for (self.trans[i], 0..) |p, j| acc += p * x[j];",
          "                for (self.trans[i], 0..) |p, j| acc += p * x[j] * 2.0;"
          "  // ЛОМАЕМ (шаг D): аналитика вдвое")
    return "make oracle-dtmc-check"


def case_oracle_redos_missed():
    """ШАГ D SABOTAGE: нативный анализ ReDoS перестаёт видеть вложенный квантор.

    Оракул сравнивает вердикт ЯДРА с РЕАЛЬНЫМ движком Python: `(a+)+` обязан
    быть опровергнут И обязан реально взорваться (измерено: 1.0 с при N=24).
    Если ядро скажет «безопасно», оракул ОБЯЗАН покраснеть классом MISSED —
    иначе «физический оракул» ничего не проверяет.

    ЛОМАЕМ: `if (isQuantified(c)) return true;` -> `return false` (вложенный
    квантор не распознаётся). `(a|a)*`/`(a|a)+` при этом ловятся ВТОРЫМ
    правилом (неоднозначная альтернатива), поэтому проверка не вырождается:
    ядро даёт смешанный результат, а физика показывает 6 взрывов.
    Цель `oracle-redos-check` обязана упасть (MISSED >= 4).
    """
    patch("src/verifier/redos.zig",
          "        .star, .plus, .opt => {\n            const c = inner(n);\n            if (isQuantified(c)) return true;",
          "        .star, .plus, .opt => {\n            const c = inner(n);\n            if (isQuantified(c)) return false; // ЛОМАЕМ (шаг D)")
    return "make oracle-redos-check"


def case_anti_self_deception_fixture():
    """Anti-self-deception SABOTAGE: the corpus fixture drifts from the gate.

    `py_abs_ok.py` is the file whose mutation must flip T -> F. If its body
    changes so the mutation anchor disappears (`return x` -> something else),
    the gate must report "fixture drift" and go RED - otherwise a silent
    refactor would quietly turn the mutation check into a no-op.
    """
    patch("audits/codecheck/py_abs_ok.py",
          "    if x >= 0:\n        return x\n    return -x",
          "    return 0  # ЛОМАЕМ: якорь мутации ('return x') больше не существует")
    return "make anti-self-deception-check"


def case_query_kind_leak():
    """#303 SABOTAGE: правило привязки посылок снова применяется к equivalence.

    `v.premises_required = (kind == .refutation)` -> `= true`: запрос-сравнение
    опять отвергается по несуществующим «контрактным посылкам». Цель
    `diff-equiv` обязана покраснеть — иначе разделение по QueryKind ничего не
    даёт и доказанная эквивалентность снова недостижима.
    """
    patch("src/verifier/proof_check.zig",
          "    v.premises_required = (kind == .refutation);",
          "    v.premises_required = true; // ЛОМАЕМ: правило применено к equivalence")
    return "make diff-equiv"


def case_diff_equiv():
    """Эквивалентность рефакторинга: РАСХОЖДЕНИЕ объявляется эквивалентным.

    ЛОМАЕМ: считаем «ДОКАЗАНО» всегда, поэтому пара `refactor_before/after`
    со ПЕРЕПУТАННЫМ знаком проходит как EQUIVALENT. Цель `diff-equiv`
    обязана покраснеть: доказательство эквивалентности, не отличающее
    сломанный рефакторинг от корректного, — фикция (УЛУЧШЕНИЕ №3).
    """
    # Дефект #243: классификация перенесена на вывод решателя (rc у
    # «доказано» и «опровергнуто» одинаковый). Диверсия подменяет ВЕРДИКТ,
    # а не проверку строки — иначе патч не нашёл бы цель и кейс стал бы
    # вакуумным.
    patch("tools/kern_contracts.py",
          '        verdict = classify_prove(rc, out)',
          '        verdict = "equivalent"  # ДИВЕРСИЯ: любая пара эквивалентна')
    return "make diff-equiv"


def case_self_verify():
    """Самоверификация: контракт СВОЕГО кода перестаёт доказываться.

    ЛОМАЕМ: в `examples/self_verify.zig` меняем `len - off` на `len + off` —
    остаток полезной нагрузки становится отрицательным, и `ensures result >= 0`
    обязано покраснеть. Цель `self-verify` — ПРОВЕРКА: если она остаётся
    зелёной, значит KERN «доказывает» что угодно про себя (Этап 2).
    """
    patch("examples/self_verify.zig",
          "    return len - off;",
          "    return len + off;  // ДИВЕРСИЯ: остаток может стать отрицательным")
    return "make self-verify"


def case_sarif_output():
    """SARIF: отчёт пуст, хотя нарушения ЕСТЬ (плашки в PR исчезнут молча).

    ЛОМАЕМ: `write_sarif` пишет пустой список `results`. Цель `sarif-check`
    обязана покраснеть: отчёт без находок бесполезен для Code Scanning
    (Этап 1).
    """
    patch("tools/kern_contracts.py",
          '            "results": results,',
          '            "results": [],  # ДИВЕРСИЯ: находки выброшены')
    return "make sarif-check"


def case_contracts_json():
    """JSON-отчёт контрактов: функции выброшены из отчёта (пустой `files`).

    ЛОМАЕМ: `write_json_report` пишет пустой список `files`. Цель
    `contracts-json` обязана покраснеть: пустой JSON-отчёт при реальных
    нарушениях ослепляет CI и агентов.
    """
    patch("tools/kern_contracts.py",
          '        "files": json_files,',
          '        "files": [],  # ДИВЕРСИЯ: функции выброшены из JSON')
    return "make contracts-json"


def case_hook_gate():
    """Git-шлюз: pre-commit пропускает СЛОМАННЫЙ контракт.

    ЛОМАЕМ: в теле хука снимаем проверку (`exit 0` вместо вызова проверки).
    Цель `hook-check` обязана покраснеть: хук, который ничего не блокирует, —
    декорация (Этап 1).
    """
    patch("tools/kern_contracts.py",
          '"$PY" tools/kern_contracts.py --git-diff HEAD --github-annotations || {',
          'exit 0  # ДИВЕРСИЯ: проверку контрактов пропускаем\n'
          'if false; then')
    return "make hook-check"


def case_slsa_bad_sig():
    """SLSA: Ed25519-подпись аттестата ПОДМЕНЕНА (портится 1 байт).

    ЛОМАЕМ: портим первый байт `kern.intoto.sig`. Проверка `--check` обязана
    покраснеть — иначе аттестат можно подменить незаметно, и «подпись» была бы
    декорацией (УЛУЧШЕНИЕ №13, закрытие ограничения «unsigned (no cosign)»).

    Запускаем ИМЕННО `--check`: `make slsa` пересобирает и ПЕРЕПОДПИСЫВАЕТ
    аттестат, поэтому порча подписи там «самолечилась» бы.
    """
    p = ROOT / "kern.intoto.sig"
    if not p.exists():
        return None  # нет ключа владельца -> подписи нет, кейс неприменим
    touch("kern.intoto.sig")
    txt = p.read_text(encoding="utf-8").strip()
    p.write_text(("f" if txt[0] != "f" else "0") + txt[1:] + "\n",
                 encoding="utf-8")
    return "python3 tools/slsa_provenance.py --check"


def case_edge_cases():
    """Крайние случаи парсера: цель `edge-cases` перестаёт видеть форму.

    ЛОМАЕМ: в `examples/edge_cases.zig` заменяем `x - y` на `x` — u32-underflow
    исчезает, и ожидаемый вердикт «ПЕРЕПОЛНЕНИЕ типа u32» больше не появляется.
    Цель `edge-cases` ОБЯЗАНА покраснеть: иначе она не проверяет парсер, а
    просто печатает текст.
    """
    patch("examples/edge_cases.zig",
          "    return x - y;   // u32: при y > x результат уходит в минус -> underflow",
          "    return x;       // ДИВЕРСИЯ: underflow убран")
    return "make edge-cases"


def case_trace_check():
    """Ступень 2 QuixBugs: цель `trace-check` перестаёт ловить расхождение.

    ЛОМАЕМ: в `tools/trace_explorer.py` сравнение значений `if nb != nc:`
    заменяется на `if False:` — движок больше не видит расхождений и
    объявляет «нет расхождения» на заведомо багованной функции.
    Цель `trace-check` ОБЯЗАНА покраснеть: иначе она проверяет не движок,
    а печатает текст (класс #130/#131/#132).
    """
    patch("tools/trace_explorer.py",
          "            if nb != nc:",
          "            if False:  # ДИВЕРСИЯ: сравнение отключено")
    return "make trace-check"


def case_ai_demo():
    """Стенд «KERN против ИИ»: цель `ai-demo` перестаёт видеть чит.

    ЛОМАЕМ: в `tools/kern_contracts.py` правило «проглоченное исключение»
    (`except: pass`) выключается. Стенд обязан покраснеть: если он всё равно
    печатает «обман пойман», то он проверяет не инструмент, а свой текст
    (класс #130/#131/#132).
    """
    # ДЕФЕКТ #447: ЯКОРЬ ОБНОВЛЁН под новый код `visit_Try` (правило переведено
    # с СИНТАКСИСА на КОНТЕКСТ). Диверсия отключает правило, делая `continue`
    # безусловным — тогда НИ ОДИН `except: pass` не проверяется.
    patch("tools/kern_contracts.py",
          "            if not (len(h.body) == 1 and isinstance(h.body[0], ast.Pass)):",
          "            if True:  # ДИВЕРСИЯ: детектор проглоченных исключений отключён")
    return "make ai-demo"

def case_audits():
    """Золотой корпус аудитов: цель `audits` перестаёт видеть ядро.

    ЛОМАЕМ: путь к `kernc` в раннере указывает на несуществующий файл. Раннер
    ОБЯЗАН вернуть rc != 0, а не «напечатать таблицу и сделать вид, что всё
    проверено». Цель `audits` обязана покраснеть — иначе она не проверяет
    корпус, а просто печатает текст.
    """
    patch("tools/audits_run.py",
          'KERNC = ROOT / "zig-out" / "bin" / "kernc"',
          'KERNC = ROOT / "zig-out" / "bin" / "kernc-nonexistent"')
    return "make audits"


def case_model_negative():
    """Контрпример: в модель попадают ФУНКЦИИ С АРГУМЕНТАМИ.

    ЛОМАЕМ: снимаем фильтр 0-арности. Тогда в контрпример попадают не только
    значения входа, но и определения вида `(define-fun f ((x Int)) Int ...)` —
    пользователь видит мусор вместо значений, сломавших контракт (дефект #88).
    Тест «функции С АРГУМЕНТАМИ пропускаются» обязан это заметить.
    """
    patch("src/verifier/model_extract.zig",
          "if (args.len != 0) continue;",
          "if (false) continue;  # ДИВЕРСИЯ: функции с аргументами тоже берём")
    return "make test"


def case_codec_dispatch():
    """Кодеки: сжатый объект читается как СЫРОЙ (диспетчер отключён).

    ЛОМАЕМ: в `Codec.fromInt` код 0x02 возвращает `.raw`. Тогда сжатый объект
    начнёт выдаваться как обычный payload — содержимое станет мусором, а
    защита от подмены потеряет смысл. Тест «СЖАТИЕ: сквозной roundtrip»
    обязан это заметить.
    """
    patch("src/core/codec.zig", "            0x02 => .deflate,", "            0x02 => .raw,")
    return "make test"


def case_core_invariant():
    """Ядро: инвариант Врат. ЛОМАЕМ: открываем Врата по ТАЙМ-АУТУ.

    Это ровно тот класс бага, который KERN обязан ловить: `e=1` без
    доказательства (решатель не ответил -> вердикт не доказан).
    """
    patch("src/verifier/admission_gate.zig",
          "                cov.hit(.gate_unknown_timeout);\n                eq2 = .N; // тайм-аут не является опровержением",
          "                cov.hit(.gate_unknown_timeout);\n                eq2 = .T; e_val = 1; // ЛОМАЕМ: открываем Врата по тайм-ауту")
    return "make test"


def case_golden_merkle():
    """Эталонный образ. ЛОМАЕМ: портим байт в golden-фикстуре."""
    p = ROOT / "tests" / "fixtures" / "valid_v1_3.kimg"
    touch("tests/fixtures/valid_v1_3.kimg")
    if not p.exists():
        return None
    b = bytearray(p.read_bytes())
    b[130] ^= 0xFF          # внутри таблицы объектов
    p.write_bytes(bytes(b))
    return "zig build && ./zig-out/bin/kernc check-integrity tests/fixtures/valid_v1_3.kimg"


def slsa_subject_path() -> str:
    """Путь к АТТЕСТУЕМОМУ бинарнику — из `SUBJECTS` самого чекера.

    🔴 ДЕФЕКТ #115 (найден ПОЛНЫМ прогоном canfail). Кейс `slsa` подсаживал
    `zig-out/bin/kernc`, а аттестуется ДРУГОЙ файл — `kernc-hermetic`
    (дефект #92 перевёл `SUBJECTS` на артефакт релиза, а кейс не обновили).
    Подсадка в НЕаттестуемый файл ничего не ломала: цель оставалась ЗЕЛЁНОЙ,
    кейс был ВАКУУМНЫМ, и у проверки SLSA НЕ БЫЛО доказательства, что она
    СПОСОБНА упасть. Имя берём из `SUBJECTS`, чтобы оно не разошлось снова.
    """
    import re as _re
    txt = (ROOT / "tools" / "slsa_provenance.py").read_text(encoding="utf-8")
    m = _re.search(r"SUBJECTS\s*=\s*\[([^\]]*)\]", txt)
    names = _re.findall(r'"([^"]+)"', m.group(1)) if m else []
    if not names:
        raise RuntimeError("в tools/slsa_provenance.py нет SUBJECTS — "
                           "кейс `slsa` не знает, ЧТО аттестуется")
    return f"zig-out/bin/{names[0]}"


def case_slsa_hash():
    """SLSA. ЛОМАЕМ: подменяем АТТЕСТУЕМЫЙ бинарник ПОСЛЕ аттестации."""
    # #767: собираем ИМЕННО АТТЕСТУЕМЫЙ артефакт. ИЗМЕРЕНО шардовым прогоном
    # 2026-12-18: `zig build` даёт `kernc`, а `slsa_provenance --no-build`
    # сверяет `kernc-hermetic`; в свежем worktree шарда его нет -> кейс молча
    # уходил в SKIP (покрытие 277 -> 276 при нулевых провалах). Связь с порядком
    # («кто-то раньше собрал hermetic») убрана: кейс собирает своё сам.
    rc, _ = sh_out("zig build hermetic && python3 tools/slsa_provenance.py --no-build", 300)
    if rc != 0:
        return None
    # touch(): кейс РЕАЛЬНО меняет этот файл -> Fault.__exit__ обязан его вернуть.
    # Без пометки механизм «откат только изменённых» (дефект #71) счёл бы
    # правку третьей стороной и НЕ восстановил бинарник.
    target = slsa_subject_path()
    touch(target)
    import tempfile
    with tempfile.NamedTemporaryFile(delete=False) as _pad:
        _pad.write(b"\x00" * 8)
        pad = _pad.name
    sh(f"cat {pad} >> {target}", 60)
    return "python3 tools/slsa_provenance.py --check"


def case_grep_vacuity():
    """ГРЕП-ФИЛЬТР (#34). ЛОМАЕМ: переименовываем ARRAY-тесты.

    Цель `make arrays` фильтровала вывод через `grep -E "ARRAY|passed"`.
    Если ARRAY-тесты исчезли, слово `passed` из итоговой строки всё равно
    совпадает -> цель остаётся ЗЕЛЁНОЙ, хотя проверять больше нечего.
    Теперь цель ходит через `tools/run_filtered.py`, который ТРЕБУЕТ
    наличия тестов по фильтру.
    """
    # ИЗМЕРЕНО (2026-12-17): кейс ломал ТОЛЬКО `array_theory.zig`, а фильтр
    # `ARRAY` находил ещё 6 тестов в `dag_check.zig` (ROW-hit/ROW-else и их
    # саботажи, добавленные в v2.10) — цель оставалась ЗЕЛЁНОЙ, и кейс стал
    # ВАКУУМНЫМ. Теперь переименовываются ARRAY-тесты во ВСЕХ файлах src/:
    # кейс доказывает именно то, что заявлено — «если ARRAY-тестов не осталось,
    # цель обязана покраснеть».
    targets = sorted(ROOT.glob("src/**/*.zig"))
    hit = 0
    for p in targets:
        if 'test "ARRAY' not in p.read_text(encoding="utf-8", errors="replace"):
            continue
        touch(str(p.relative_to(ROOT)))
        s = p.read_text(encoding="utf-8")
        p.write_text(s.replace('test "ARRAY', 'test "ZZZ_'), encoding="utf-8")
        hit += 1
    if hit == 0:
        return None
    return "make arrays"


def case_grep_vacuity_litmus():
    """ГРЕП-ФИЛЬТР (#34), вторая цель. ЛОМАЕМ: переименовываем LITMUS-тесты."""
    p = ROOT / "src" / "tests" / "litmus_memory_test.zig"
    touch("src/tests/litmus_memory_test.zig")
    if not p.exists():
        return None
    s = p.read_text(encoding="utf-8")
    if 'test "LITMUS' not in s:
        return None
    p.write_text(s.replace('test "LITMUS', 'test "ZZZ_'), encoding="utf-8")
    return "make litmus"


def case_attack_regression():
    """Демонстратор атак. ЛОМАЕМ: возвращаем обход Врат одним байтом."""
    p = ROOT / "src" / "verifier" / "admission_gate.zig"
    touch("src/verifier/admission_gate.zig")
    s = p.read_text(encoding="utf-8")
    # Открываем Врата, если в payload есть байт 0xAA (та самая АТАКА 1).
    old = "        switch (checker_verdict) {"
    if old not in s:
        return None
    new = ("        if (cert.witness_payload.len > 0 and cert.witness_payload[0] == 0xAA) {\n"
           "            return AdmissionResult{ .eq2_status = .T, .e_value = 1 }; // ЛОМАЕМ\n"
           "        }\n"
           "        switch (checker_verdict) {")
    p.write_text(s.replace(old, new, 1), encoding="utf-8")
    return "make attack"


def case_smt_bench():
    """SMT-бенчмарк. ЛОМАЕМ: подменяем ОЖИДАНИЕ на противоположное.

    `bench-smt` сверяет вердикт Z3 с таблицей `expect`. Раньше несовпадение
    только печаталось («❌ НЕ совпало») и не влияло на код возврата (#37).
    """
    patch("src/smt_bench.zig",
          '.{ .name = "Alive2: x*2 == x<<1 (u32)", .expect = "unsat", .script =',
          '.{ .name = "Alive2: x*2 == x<<1 (u32)", .expect = "sat", .script =')
    return "zig build bench-smt"


def case_stress_threshold():
    """Порог стресса. ЛОМАЕМ: делаем норматив недостижимым.

    Проверяем, что порог (`< 0.005 мс`) РЕАЛЬНО связан с кодом возврата,
    а не только с текстом «⚠️ медленнее» (дефект #36).
    """
    patch("src/kimg_stress.zig",
          "    if (!(per < 0.005)) {",
          "    if (!(per < 0.0000001)) { // ЛОМАЕМ: недостижимый порог")
    return "zig build bench-kimg-stress"


def case_build_syntax():
    """Сборка. ЛОМАЕМ: синтаксическая ошибка в ядре.

    Базовая проверка: цель `build` не является no-op и реально компилирует.
    """
    patch("src/main.zig", "fn flagValue(", "fn flagValue_BROKEN(")
    return "zig build"


def case_adversarial_payload():
    """Пытки. ЛОМАЕМ: отключаем сверку SHA-256(payload) с digest дескриптора.

    ЭТО НАБЛЮДАЕМЫЙ пробой: подменённый байт содержимого начнёт отдаваться
    читателю. Если `make adversarial` НЕ покраснеет — набор атак не способен
    поймать реальную подмену данных (дефект #14), то есть бесполезен.

    # #297: сверка продублирована в ДВУХ путях (raw и чтение) — ломаем ОБА,
    # иначе диверсия может не попасть в тот путь, который щупает цель.
    """
    patch_all("src/core/kernfs_router.zig",
              "        if (!std.crypto.timing_safe.eql([32]u8, got, obj.digest))",
              "        if (false and !std.crypto.timing_safe.eql([32]u8, got, obj.digest))")
    return "make adversarial"


def case_evidence_propagates():
    """Свидетельства. ЛОМАЕМ: добавляем `sorry` в Lean.

    Коллектор свидетельств ОБЯЗАН пробросить провал подпроверки наружу (RC!=0),
    а не «проглотить» его и записать зелёный лог. Иначе весь `docs/evidence/`
    превращается в декорацию.

    🔴 ДЕФЕКТ #114 (найден ПОЛНЫМ локальным прогоном canfail). Кейс запускал
    `make evidence-fast`, а тот пишет ~20 логов ПРЯМО В `docs/evidence/`.
    `Fault` восстанавливает только `formal/KernAllMath.lean`, поэтому ЛОГИ
    оставались снятыми В СОСТОЯНИИ ПРОБЫ (`sorry` в `lean_proofs.log`,
    провал Lean в `audit_manifest.log`) — ровно сценарий дефекта #70,
    только источник другой. В CI это незаметно (раннер эфемерный), локально
    же загрязняло ЗАКОММИЧЕННЫЕ свидетельства. Теперь коллектор пишет во
    ВРЕМЕННЫЙ каталог (`KERN_EVIDENCE_DIR`), репозиторий не трогается.
    """
    p = ROOT / "formal" / "KernAllMath.lean"
    touch("formal/KernAllMath.lean")
    with p.open("a", encoding="utf-8") as f:
        f.write("\ntheorem CANFAIL_PROBE : True := by sorry\n")
    # 🔴 ДЕФЕКТ #175 (найден полным прогоном): вложенный сборщик брал
    # ТОТ ЖЕ базис /tmp/kern_evidence_guard.json, что и внешний, и — после
    # введения write-once (#173b) — УДАЛЯЛ его (`rm -f "$GUARD"`). Внешний
    # прогон после этого видел «нет снимка» и помечал КАЖДЫЙ следующий шаг
    # как «ВНЕШНЯЯ ПРАВКА ФАЙЛА!», хотя файлы были целы. Теперь у вложенного
    # прогона СВОЙ базис: он не может испортить чужой.
    return ("KERN_EVIDENCE_DIR=$$(mktemp -d) "
            "GUARD=$$(mktemp) "
            "make evidence-fast")


def case_telemetry_detects():
    """Телеметрия. ЛОМАЕМ: тот же `sorry` в Lean.

    Стенд обязан НЕ начислить балл за проверку Lean (иначе итог 100/100 —
    фикция). Проверяем на быстром режиме (та же логика начисления).
    """
    p = ROOT / "formal" / "KernAllMath.lean"
    touch("formal/KernAllMath.lean")
    with p.open("a", encoding="utf-8") as f:
        f.write("\ntheorem CANFAIL_PROBE : True by sorry\n".replace("True", "True := by"))
    return "make telemetry-quick"



def case_guardrail_refuted_as_proved():
    """Guardrail. ЛОМАЕМ: C-ABI объявляет ОПРОВЕРГНУТЫЙ контракт доказанным.

    Если `make guardrail` не покраснеет, значит прокси не различает вердикты
    и пропускает галлюцинации — то есть он бесполезен как фильтр.
    """
    patch("src/capi.zig",
          "        .Sat => KERN_REFUTED,",
          "        .Sat => KERN_PROVED, // ЛОМАЕМ: контрпример объявлен доказательством")
    return "make guardrail"


def case_sanity_control():
    """Заведомо БЕЗОПАСНАЯ правка: добавляем комментарий в файл.

    Семантику НЕ меняет -> `make arrays` обязан остаться ЗЕЛЁНЫМ.
    Ожидаемый результат харнесса: «ВАКУМНА» (то есть он РАБОТАЕТ).
    Если харнесс скажет «PASS» — он сломан, и все доказательства фиктивны.
    """
    p = ROOT / "src" / "verifier" / "array_theory.zig"
    touch("src/verifier/array_theory.zig")
    with p.open("a", encoding="utf-8") as f:
        f.write("\n// KERN canfail: мета-контроль — семантику НЕ меняет\n")
    return "make arrays"


def case_meta_broken_verdict():
    """K4, ВТОРОЙ УРОВЕНЬ: ломаем САМ ВЕРДИКТ харнесса.

    Если вердикт всегда говорит PASS, то ВСЕ доказательства фиктивны.
    `--selftest` обязан это заметить и вернуть ненулевой код.
    Это и есть ответ на «кто проверит проверяющего».
    """
    patch("tools/canfail.py",
          '    if rc != 0:\n        return True, "NOT_VACUOUS"        # проверка покраснела — она работает\n    return False, "VACUOUS"               # поломка внесена, цель зелёная — ВАКУУМ',
          '    return True, "NOT_VACUOUS"  # ЛОМАЕМ: всегда PASS')
    return "python3 tools/canfail.py --selftest"


def case_chc_theory():
    """CHC/Horn. ЛОМАЕМ: всегда сообщаем «баг найден» (Sat)."""
    patch("src/verifier/chc.zig",
          "        return bridge.executeStatus(q);\n    }\n};\n\n// =========================================================================\n// ТЕСТЫ",
          "        _ = bridge.executeStatus(q);\n        return .Sat; // ЛОМАЕМ: всегда «баг найден»\n    }\n};\n\n// =========================================================================\n// ТЕСТЫ")
    return "make chc"


def case_dtmc_theory():
    """DTMC. ЛОМАЕМ: стохастичность всегда ложна."""
    patch("src/verifier/dtmc.zig",
          "            if (@abs(s - 1.0) > 1e-9) return false;\n        }\n        return true;",
          "            if (@abs(s - 1.0) > 1e-9) return false;\n        }\n        return false; // ЛОМАЕМ: всегда не стохастична")
    return "make dtmc"


def case_cegis_theory():
    """CEGIS-синтез. ЛОМАЕМ: перебираем только k=0 вместо 0..31."""
    patch("src/verifier/cegis.zig",
          "        var k: usize = 0;\n        while (k < 32) : (k += 1) {",
          "        var k: usize = 0;\n        while (k < 1) : (k += 1) { // ЛОМАЕМ: только k=0")
    return "make cegis"


def case_nra_theory():
    """NRA. ЛОМАЕМ: объявляем ЛИНЕЙНУЮ логику вместо нелинейной.

    # #297: `set-logic QF_NRA` есть в ∃- и ∀-проверке — ломаем ВСЕ.
    """
    patch_all("src/verifier/nra_quant.zig",
              r"\\(set-logic QF_NRA)",
              r"\\(set-logic QF_LIA) // ЛОМАЕМ: нелинейность не поддержана")
    return "make nra"


def case_align_invariant():
    """Эшелон 1 (выравнивание). ЛОМАЕМ: isStrictlyAligned всегда истинна."""
    patch("src/tests/alignment_stress.zig",
          "pub fn isStrictlyAligned(h: kimg.KimgHeader) bool {\n    return h.object_table_offset % 8 == 0 and h.data_payload_offset % 8 == 0;\n}",
          "pub fn isStrictlyAligned(h: kimg.KimgHeader) bool {\n    _ = h;\n    return true; // ЛОМАЕМ: всегда «выровнено»\n}")
    return "make align"


def case_pool_limit():
    """Эшелон 3 (пул). ЛОМАЕМ: acquire НЕ ждёт слот (лимит не соблюдается)."""
    patch("src/verifier/z3_bridge.zig",
          "    pub fn acquire(self: *SolverPool) void {\n        self.sem.waitUncancelable(compat.io());",
          "    pub fn acquire(self: *SolverPool) void {\n        // ЛОМАЕМ: слот не занимается, лимит не соблюдается")
    return "make pool"


def case_strings_theory():
    """Строковая теория. ЛОМАЕМ: подменяем needle на константу."""
    patch("src/verifier/string_theory.zig",
          'const c = try std.fmt.allocPrint(self.allocator, "(str.contains p \\"{s}\\")", .{needle});',
          'const c = try std.fmt.allocPrint(self.allocator, "(str.contains p \\"ZZZ\\")", .{needle}); // ЛОМАЕМ')
    return "make strings"


def case_noninterference_taint():
    """Невлияние (тайнтинг). ЛОМАЕМ: утечка НЕ регистрируется.

    ⚠️ Первая попытка била в `constantTimeEqual` — и цель осталась ЗЕЛЁНОЙ
    (это честный результат: тесты NONINTERFERENCE проверяют АНАЛИЗАТОР
    тайнтов, а не саму функцию сравнения). Правильная мишень — `analyze`.
    """
    patch("src/verifier/noninterference.zig",
          "            .branch_on => |v| if (tainted.contains(v)) {\n                try out.append(.{ .leak = .branch, .at = i });\n            },",
          "            .branch_on => |v| if (tainted.contains(v)) {\n                // ЛОМАЕМ: утечка не регистрируется\n            },")
    return "make noninterference"


def case_perf_threshold():
    """K2: пороги производительности. ЛОМАЕМ: замедляем безопасное чтение.

    Добавляем занятой цикл в горячий путь `payloadSlice` — пропускная
    способность безопасного чтения падает ниже порога 100 МБ/с,
    и цель ОБЯЗАНА покраснеть.
    """
    patch("src/core/kernfs_router.zig",
          "        const sl = self.payload_region[@intCast(obj.payload_offset)..@intCast(end)];",
          "        var spin: u64 = 0;\n        while (spin < 50_000) : (spin += 1) {\n            asm volatile (\"\" : : \"r\" (spin)); // ЛОМАЕМ: замедление\n        }\n        const sl = self.payload_region[@intCast(obj.payload_offset)..@intCast(end)];")
    return "zig build bench-perf"


def case_gate_invariant_stress():
    """K2: инвариант «СТРОГО 0» в стрессах. ЛОМАЕМ: Врата открываются без
    доказательства (по тайм-ауту)."""
    patch("src/verifier/admission_gate.zig",
          "                cov.hit(.gate_unknown_timeout);\n                eq2 = .N; // тайм-аут не является опровержением",
          "                cov.hit(.gate_unknown_timeout);\n                eq2 = .T; e_val = 1; // ЛОМАЕМ")
    return "zig build bench-kern"


def case_redos_vuln():
    """ReDoS. ЛОМАЕМ: вложенный квантор не распознаётся."""
    patch("src/verifier/redos.zig",
          "        .star, .plus, .opt => {\n            const c = inner(n);\n            if (isQuantified(c)) return true;",
          "        .star, .plus, .opt => {\n            const c = inner(n);\n            if (isQuantified(c)) return false; // ЛОМАЕМ: не распознаём")
    return "make redos"


def case_concolic_victim():
    """Конколика. ЛОМАЕМ: подменяем «магическую» строку."""
    patch("src/concolic.zig",
          '    const magic = "KERN";',
          '    const magic = "ZZZZ"; // ЛОМАЕМ: не та цель')
    return "make concolic"


def case_absint_inv():
    """Абстрактная интерпретация. ЛОМАЕМ: состояние ВЫХОДА цикла.

    ⚠️ Первая попытка подменяла `init` на 0 — и была СЕМАНТИЧЕСКИ
    НЕЙТРАЛЬНОЙ: тесты вызывают `analyzeLinearLoop(0, 1, 10)`, где init и так
    0. Цель осталась зелёной (честный результат). Правильная мишень —
    вычисление `exit_state`: убираем прибавление шага.
    """
    patch("src/verifier/abstract_interp.zig",
          "    const exit_state = inv.restrictLt(bound).addConst(step).restrictGe(bound);",
          "    const exit_state = inv.restrictLt(bound).addConst(0).restrictGe(bound); // ЛОМАЕМ")
    return "make absint"


def case_oracle_absint_unsound():
    """ШАГ D SABOTAGE: widening теряет нижнюю границу — инвариант ПЕРЕСТАЁТ
    содержать реальные значения цикла.

    Оракул прогоняет РЕАЛЬНЫЙ цикл и требует, чтобы абстрактный инвариант
    СОДЕРЖАЛ все значения на входе цикла. Если `widen` вернёт только тело
    (потеряв `a`), неподвижная точка уедет вверх шаг за шагом до предела
    итераций, и `init` окажется ВНЕ инварианта → UNSOUND → цель красная.

    Цель `oracle-absint-check` обязана упасть.
    """
    patch("src/verifier/abstract_interp.zig",
          "    pub fn widen(a: Interval, b: Interval) Interval {\n        return .{\n            .lo = if (b.lo < a.lo) std.math.minInt(i64) else a.lo,\n            .hi = if (b.hi > a.hi) INF else a.hi,\n        };\n    }",
          "    pub fn widen(a: Interval, b: Interval) Interval {\n        _ = a;\n        return b; // ЛОМАЕМ (шаг D): widen теряет нижнюю границу\n    }")
    return "make oracle-absint-check"


def case_oracle_chc_falseproof():
    """ШАГ D SABOTAGE: постусловие Horn-запроса становится ТРИВИАЛЬНЫМ.

    Оракул сверяет вердикт ядра с РЕАЛЬНЫМ исполнением цикла: `sat` (инвариант
    есть) обязан сопровождаться выполнением свойства. Если третья клауза Horn
    (`inv(x) ∧ ¬guard(x) → post`) заменить на тождественно истинную, система
    становится satisfiable ВСЕГДА → ядро скажет `sat` там, где реальный цикл
    свойство НАРУШАЕТ → ЛОЖНОЕ ДОКАЗАТЕЛЬСТВО → цель красная.

    Цель `oracle-chc-check` обязана упасть.
    """
    patch("src/verifier/chc.zig",
          "(not {s})) {s})))",
          "(not {s})) true)))  // ЛОМАЕМ (шаг D): постусловие тривиально")
    return "make oracle-chc-check"


def case_oracle_string_falseaccept():
    """ШАГ D SABOTAGE: санитайзер путей перестаёт ловить `..`.

    Оракул подаёт патологические пути в РЕАЛЬНУЮ ФС: в песочнице лежит
    канарейка ВНЕ корня, и наивная конкатенация `root + path` её читает.
    Если `validatePath` больше не распознаёт компонент `..`, путь `/../secret.txt`
    будет ПРИНЯТ, а побег достижим → ЛОЖНЫЙ ПРИЁМ → цель красная.

    Цель `oracle-string-check` обязана упасть.
    """
    patch("src/core/kernfs_router.zig",
          'if (std.mem.eql(u8, component, "..")) {',
          'if (std.mem.eql(u8, component, "__never__")) {  // ЛОМАЕМ (шаг D): .. не ловится')
    return "make oracle-string-check"


def case_oracle_noninterference_missed():
    """ШАГ D SABOTAGE: taint-анализ перестаёт видеть ПЕРЕМЕННОЕ ВРЕМЯ над секретом.

    Оракул сверяет МОДЕЛЬ с РЕАЛЬНЫМ временем: `earlyExitEqual` обязан быть
    помечен утечкой `variable_time`, и живой замер это подтверждает (измерено
    EE_RATIO ≈ 62 при пороге 10). Если анализ перестанет регистрировать утечку
    переменного времени, модель скажет «утечек нет» там, где РЕАЛЬНОЕ время
    зависит от позиции секрета -> ПРОПУСК (MISSED) -> цель красная.

    Мишень — ветка `.variable_time`, а НЕ `.branch_on`: её уже ломает кейс
    `noninterf`, и харнесс отвергает неоднозначные якоря.

    Цель `oracle-noninterference-check` обязана упасть.
    """
    patch("src/verifier/noninterference.zig",
          "            .variable_time => |v| if (tainted.contains(v)) {\n                try out.append(.{ .leak = .variable_time, .at = i });\n            },",
          "            .variable_time => |v| if (tainted.contains(v)) {\n                // ЛОМАЕМ (шаг D): утечка переменного времени не регистрируется\n            },")
    return "make oracle-noninterference-check"


def case_attest_sign():
    """Аттестация. ЛОМАЕМ: подпись НЕ проверяется (всегда «валидна»)."""
    patch("src/attest.zig",
          "    const sig = Ed25519.Signature.fromBytes(cert.signature);\n    sig.verify(&payload(cert.contract_digest, cert.merkle_root, cert.verdict), pk) catch return false;\n    return true;",
          "    _ = pk;\n    return true; // ЛОМАЕМ: подпись не проверяется")
    return "make attest"


def case_attest_sig_missing():
    """Аттестат (0K.2/0K.3). ЛОМАЕМ: подпись НЕ предъявлена.

    Файл не трогаем — передаём несуществующий путь через `--sig`. Кейс
    проверяет РЕАЛЬНУЮ ветку «нет подписи»: до 0K.3 `--check` печатал
    «АТТЕСТАТ ВАЛИДЕН» при отсутствующей подписи, то есть подтверждал
    валидность ОТСУТСТВИЕМ доказательства.
    """
    return ("python3 tools/verify_attestation.py "
            "--sig /nonexistent/kern.intoto.sig")


def case_secret_in_tree():
    """Секреты (0K.4). ЛОМАЕМ: кладём ключ во временный файл.

    Дерево не трогаем: сканируется /tmp через `--path`. Проверка
    ОБЯЗАНА покраснеть, иначе сканер секретов — фикция.
    """
    return ("bash -c 'f=$$(mktemp); "
            "printf \"nvapi-%030d\" 0 > $f; "
            "python3 tools/secrets_check.py --path $f; rc=$?; "
            "rm -f $f; exit $rc'")


def case_nondeterministic():
    """Детерминизм (0K.6). ЛОМАЕМ: подменяем ОЖИДАНИЕ вердикта.

    Стенд не меняется — значит расхождение может поймать только сверка
    результата с ожиданием. Если проверка промолчит, она бесполезна.
    """
    return "python3 tools/determinism_check.py --override unsat=F"


def case_changelog_drift():
    """CHANGELOG (0K.8). ЛОМАЕМ: файл без раздела текущей версии."""
    return ("bash -c 'f=$$(mktemp --suffix=.md); "
            "printf \"# Changelog\n\n## [0.0.1] - old\n\" > $f; "
            "python3 tools/changelog_check.py --path $f; rc=$?; rm -f $f; exit $rc'")


def case_lean_pin_drift():
    """Пин Lean (0K.7). ЛОМАЕМ: замок ждёт другую версию тулчейна."""
    return "python3 tools/lean_pin_check.py --override-lean 9.9.9"


def case_trust_docs_missing():
    """Документы доверия (0K.9). ЛОМАЕМ: пустой каталог вместо docs."""
    return ("bash -c 'd=$$(mktemp -d); "
            "python3 tools/trust_docs_check.py --dir $$d'")


def case_perf_regression():
    """Производительность (0K.12). ЛОМАЕМ: порог 0.01x и нулевой допуск.

    Замер не меняется — провал обязан дать именно СРАВНЕНИЕ с базой.
    """
    return "python3 tools/perf_check.py --threshold 0.01 --slack-ms -1000"


def case_citations_unknown_key():
    """Библиография (0J). ЛОМАЕМ: пустая bib -> все §REF становятся неизвестными.

    Проверяется именно резолвинг ключей: пустой каталог записей — это
    ситуация «источника нет», а не «источник другой».
    """
    return ("bash -c 'b=$$(mktemp --suffix=.bib); : > $b; "
            "python3 tools/citations_check.py --bib $b; rc=$?; "
            "rm -f $b; exit $rc'")


def case_axes_law_break():
    """Семь осей (Ф1). ЛОМАЕМ: таймаут объявлен ложью (`timeout -> F`).

    Это ровно та ошибка, из-за которой фаза и появилась: отсутствие
    результата не должно выглядеть как опровержение.
    """
    patch("src/next/state_axes.zig",
          "        .unknown, .timeout, .out_of_fuel, .invalid_certificate, .tool_error => .N,",
          "        .timeout => .F, // ЛОМАЕМ: таймаут объявлен ложью\n"
          "        .unknown, .out_of_fuel, .invalid_certificate, .tool_error => .N,")
    return "make axes-check"


def case_ledger_retract_break():
    """Журнал свидетельств (Ф2). ЛОМАЕМ: `n` не сбрасывается при пересчёте.

    Тогда `retract` ошибочного свидетельства НЕ снимает конфликт:
    состояние навсегда остаётся `B`, и отзыв становится фикцией.
    """
    patch("src/next/evidence_ledger.zig",
          "        var s = State{};",
          "        var s = State{ .n = self.snapshot.n }; // ЛОМАЕМ: n не сбрасывается")
    return "make ledger-check"


def case_graph_parity_break():
    """Граф G_src (Ф2). ЛОМАЕМ: требуем заведомо больше узлов, чем есть.

    Паритет проверяет не «файл существует», а совпадение множеств
    узлов и рёбер между ядром и витриной.
    """
    return "python3 tools/graph_parity.py --min-nodes 999"


def case_kimg_flag_policy():
    """KIMG (Ф3). ЛОМАЕМ: неизвестный REQUIRED-флаг больше не отвергается.

    Тогда образ, требующий неизвестного расширения, разбирается по
    старым правилам МОЛЧА — ровно то, от чего защищает политика.
    """
    patch("src/core/kimg_reader.zig",
          "        if (unknown_required != 0) return KimgError.UnsupportedRequiredFeature;",
          "        if (unknown_required == 0xFFFF_FFFF) return KimgError.UnsupportedRequiredFeature;")
    return "make storage-check"


def case_cache_key_13():
    """Кэш (Ф3). ЛОМАЕМ: `checker_version` перестаёт входить в ключ.

    Тогда смена версии чекера вернёт закэшированный вердикт,
    посчитанный ДРУГИМ чекером.
    """
    patch("src/proof_cache.zig",
          "                self.schema_hash, self.policy_hash, self.checker_version }) |f|",
          "                self.schema_hash, self.policy_hash }) |f|")
    return "make storage-check"


def case_kimg_cli():
    """CLI KIMG (Ф3.2). ЛОМАЕМ: требуем заведомо больше объектов.

    Внешний конформанс увидит только код возврата, поэтому CLI
    обязан падать, если файл не тот.
    """
    return "python3 tools/kimg_cli_check.py --min-objects 99"


def case_kimg_endianness():
    """KIMG (Ф3). ЛОМАЕМ: big-endian перестаёт отличаться от чужой версии."""
    patch("src/core/kimg_reader.zig",
          "            if (as_be == 1) return KimgError.WrongEndianness;",
          "            if (as_be == 999) return KimgError.WrongEndianness; // ЛОМАЕМ")
    return "make storage-check"


def case_kernfs_no_mmap():
    """KERNFS (Ф3). ЛОМАЕМ: `no-mmap` больше не копирует образ."""
    patch("src/core/kernfs_router.zig",
          "        const owned = try allocator.dupe(u8, image);",
          "        const owned = @constCast(image); // ЛОМАЕМ: срез чужого буфера")
    return "make storage-check"


def case_kernx_shared_fuel():
    """KERN-X (Ф3). ЛОМАЕМ: топливо «на прогон» вместо общего счётчика."""
    patch("src/runtime/kern_x.zig",
          "        self.pc = 0;\n        self.rsp = 0;",
          "        self.pc = 0;\n        self.rsp = 0;\n        self.budget.fuel.* = 100; // ЛОМАЕМ: свежее топливо")
    return "make storage-check"

def case_quixbugs_replay_break():
    """QuixBugs (Ф4). ЛОМАЕМ: требуем заведомо больше расхождений.

    Проверка читает СПИСОК задач из лога и прогоняет каждую заново;
    порог ловит случай, когда лог перестал соответствовать коду.
    """
    return "python3 tools/quixbugs_replay.py /tmp/QuixBugs-master --min-diverged 999"


def case_codecheck_fp():
    """Phase 4B. SABOTAGE: make a file that KERN refutes look "clean".

    ДЕФЕКТ #287 (найдено ревью): прежняя версия правила `py_abs_ok.py`
    (`expect T -> F`) при `got = T`, то есть давала пару (F, T) — это FN
    (пропущенный баг), а НЕ ложное обвинение. Кейс назывался `codecheck-fp`,
    доказывая другое свойство.

    Теперь правится `py_abs_bad.py`: там `got = F`, а ожидание ставим `T`.
    Пара (T, F) — это ровно FP: файл объявлен корректным, а KERN его обвинил.
    Врата обязаны покраснеть именно на FP.
    """
    patch("audits/codecheck/py_abs_bad.py.expect.json",
          '"expect": "F"', '"expect": "T"')
    return "make codecheck"


def case_hypotheses_nonproof():
    """Vector 3 SABOTAGE: гипотеза выдаётся, не будучи доказанной.

    Снимаем фильтр «кандидат обязан доказать контракт» (`if not (...): continue`
    -> `if False: continue`). Тогда `explain` печатает и такие условия, которые
    контрпример не отсекают, а `hypotheses-corpus-check` обязан это поймать на
    обратном прогоне: применяем гипотезу к копии — контракт НЕ доказан.
    """
    patch("tools/kern_contracts.py",
          '        if not ("ДОКАЗАНО" in out2 and rc2 == 0):\n'
          '            continue                      # кандидат НЕ отсекает контрпример',
          '        if False:\n'
          '            continue  # ЛОМАЕМ: выдаём недоказанные гипотезы')
    return "make hypotheses-corpus-check"


def case_hypotheses_write():
    """Ф6.3 SABOTAGE: объяснение начинает ПИСАТЬ в исходник.

    `before = _sha(...)` -> та же строка плюс дозапись в файл. Тогда sha256
    до/после расходятся, инструмент обязан вернуть 1, а гейт покраснеть.
    Это единственный способ доказать, что read-only реально проверяется.
    """
    patch("tools/kern_contracts.py",
          "    before = _sha(path.read_bytes()).hexdigest()",
          "    before = _sha(path.read_bytes()).hexdigest()\n"
          "    path.write_text(path.read_text(encoding='utf-8') + '\n', "
          "encoding='utf-8')  # ЛОМАЕМ: пишем в исходник")
    return "make explain-hypotheses-check"


def case_advisory_fold():
    """Ф6.1 SABOTAGE: advisory вердикт складывается в счётчик доказанного T.

    `advisory_ok += 1` -> `ok += 1`: summary печатает «доказано 2», то есть
    обещание `T_advisory` перестаёт отличаться от доказательства.
    Гейт обязан это поймать.
    """
    patch("tools/kern_contracts.py",
          "                    advisory_ok += 1",
          "                    ok += 1  # ЛОМАЕМ: advisory засчитан как T")
    return "make advisory-check"

def case_xray_asi():
    """#467 SABOTAGE: ASI-ветка `_clike_block_end` убрана — дефект возвращается.

    ЛОМАЕМ ровно то, что починено: для `if` без фигурных скобок граница
    оператора снова ищется через `body.find(";")`. В ASI-стиле (TS/JS/Go без
    `;`) это КОНЕЦ ТЕЛА, условие вложенного `if` протекает как ФАКТ -> UNSAT ->
    ЛОЖНЫЙ `[DEAD BRANCH]`. `make xray-asi-check` обязан покраснеть.

    ⚠️ Почему НЕ «вернуть прежнюю сигнатуру без `lang`»: вызовы передают `lang`
    третьим ПОЗИЦИОННЫМ аргументом, поэтому такая подсадка даёт TypeError —
    цель краснеет от ПАДЕНИЯ, а не от дефекта. Это вакуумный кейс (урок #466:
    «красный по неверной причине» = зелёный). Подсадка обязана воспроизводить
    ДЕФЕКТ, а не ронять инструмент.
    """
    patch("tools/kern_contracts.py",
          '    if lang in ("go", "js", "ts"):\n'
          '        # ASI: оператор без `{}` кончается на переводе строки. Если `;` есть\n'
          '        # РАНЬШЕ перевода строки — берём её (обычный C-подобный случай).\n'
          '        nl = body.find("\\n", i)\n'
          '        sc = body.find(";", i)\n'
          '        if sc != -1 and (nl == -1 or sc < nl):\n'
          '            return sc + 1\n'
          '        return (nl + 1) if nl != -1 else n\n',
          '    # ЛОМАЕМ (#467): ASI-ветка убрана — снова «до следующей `;`»\n')
    return "make xray-asi-check"


def case_xray_assert_guard():
    """#468a SABOTAGE: ветка `ast.Assert` в BOUNDS-обходе снова МЁРТВАЯ.

    ЛОМАЕМ ровно то, что починено: `assert len(x) == 1` перестаёт быть ПУТЕВЫМ
    гардом, поэтому `x[0]` строкой ниже обвиняется контрпримером
    `kern_len_x = 0`, который сам `assert` и ИСКЛЮЧАЕТ. `make xray-check`
    обязан покраснеть (на `get_assert_guard`).

    ⚠️ Почему `and False`, а НЕ удаление строк: удаление унесло бы и `continue`,
    и `ac` остался бы неопределён — цель краснела бы от `NameError`, то есть от
    ПАДЕНИЯ, а не от дефекта (вакуумный кейс, урок #466). Здесь блок просто не
    исполняется: гард не добавляется, а `x[0]` обходится общим путём.
    """
    patch("tools/kern_contracts.py",
          "        if isinstance(st, ast.Assert):\n"
          "            try:\n"
          "                ac = _cond_smt(st.test, syms)",
          "        if isinstance(st, ast.Assert) and False:  # ЛОМАЕМ (#468a)\n"
          "            try:\n"
          "                ac = _cond_smt(st.test, syms)")
    return "make xray-check"


def case_audits_mem_cap():
    """#470 SABOTAGE: потолок памяти снят — рост подпроцесса снова не замечается.

    ЛОМАЕМ ровно то, что починено: у `subprocess.run` в `audits_run.run()`
    убирается `preexec_fn`. Тогда RLIMIT_AS не ставится, потомок спокойно
    выделяет 8× потолка (`1 ГБ` при 128 МБ), `rc=0` вместо `125`, и первый же
    `OK` в `audits-mem-check` становится `FAIL`. Гейт обязан покраснеть.

    ⚠️ Почему НЕ удаление всей строки: удаление унесло бы и вызов `subprocess`,
    и цель краснела бы от падения синтаксиса (вакуум, урок #466). Здесь вызов
    остаётся, снимается ТОЛЬКО лимит.
    """
    patch("tools/audits_run.py",
          "                           preexec_fn=_mem_limiter() if mem_cap else None)",
          "                           preexec_fn=None)  # ЛОМАЕМ (#470)")
    return "make audits-mem-check"


def case_xray_bounds_note():
    """#469b SABOTAGE: тело `while` снова теряет `notes` — N считается находкой.

    ЛОМАЕМ ровно то, что починено: рекурсивный обход ТЕЛА `while` вызывается
    БЕЗ `notes`, поэтому `notes=None`, и ветка #454 (`[BOUNDS?]`) падает в
    `found`. ИЗМЕРЕНО на `deepseek-ai/DeepJIT` (`tests/test_ascend.py:162`):
    именно так `progress[0]` внутри `while` попал в счётчик находок.
    `make xray-check` обязан покраснеть на `note: [BOUNDS?] drain`.

    ⚠️ Почему НЕ удаление строки целиком: удаление унесло бы и сам вызов —
    тело цикла перестало бы сканироваться, и цель краснела бы от ПОТЕРИ
    покрытия, а не от дефекта (вакуумный кейс, урок #466). Здесь вызов
    остаётся, снимается ТОЛЬКО проброс `notes`.
    """
    patch("tools/kern_contracts.py",
          "            _walk_bounds(st.body, wpath, params, lens, kernc, found, fname, syms,\n"
          "                         in_while=True, notes=notes)",
          "            _walk_bounds(st.body, wpath, params, lens, kernc, found, fname, syms,\n"
          "                         in_while=True)  # ЛОМАЕМ (#469b): тело while теряет notes")
    return "make xray-check"


def case_arith_zig_ref():
    """#317 SABOTAGE-2: адаптеры деления подменены наивным `div`.

    В отличие от `arith-semantics` (проверяет против Python), эта цель
    сверяется с НЕЗАВИСИМЫМ эталоном — встроенными операциями Zig.
    Подсадка обязана дать расхождения на домене с отрицательными числами.
    """
    patch("tools/kern_contracts.py",
          '    return f"(ite (> {b} 0) (div {a} {b}) (div (- {a}) (- {b})))"',
          '    return f"(div {a} {b})"  # ЛОМАЕМ: наивный div')
    return "make arith-zig-ref-check"


def case_arith_semantics():
    """#317 SABOTAGE: перевод деления возвращается к НАИВНОМУ `div`.

    ЛОМАЕМ: floor-адаптер заменяется прямым `div` — ровно то состояние,
    в котором KERN выдал ЛОЖНОЕ ДОКАЗАНО (`a == 3 and b == -2`).
    `make arith-semantics-check` обязан покраснеть.
    """
    patch("tools/kern_contracts.py",
          '    return f"(ite (> {b} 0) (div {a} {b}) (div (- {a}) (- {b})))"',
          '    return f"(div {a} {b})"  # ЛОМАЕМ: наивный div')
    return "make arith-semantics-check"


def case_arith_unary():
    """ШАГ N10 SABOTAGE: перевод `abs` возвращается к НАИВНОЙ форме.

    ЛОМАЕМ: `abs(x)` больше не разветвляется по знаку, а возвращает сам `x` —
    для отрицательных это ДРУГАЯ функция. `make arith-semantics-check` обязан
    покраснеть: сверка #352 идёт по КРАЯМ i32 и вокруг нуля, где ошибка и живёт.

    Почему отдельный кейс, а не расширение `arith-semantics`: тот кейс ломает
    адаптер ДЕЛЕНИЯ (#317). Здесь проверяется, что новая сверка `abs`/`-x`/
    `min`/`max` (#352) способна упасть — иначе она была бы декоративной.
    """
    patch("tools/kern_contracts.py",
          '            return f"(ite (< {x} 0) (- 0 {x}) {x})"',
          '            return f"({x})"  # ЛОМАЕМ (N10): abs без ветви по знаку')
    return "make arith-semantics-check"


def case_lang_fields():
    """ШАГ N11 SABOTAGE: свойство языка снова берётся из ЛИТЕРАЛОВ, не из таблицы.

    ЛОМАЕМ: решение «переходить ли в теорию битовых векторов» возвращается к
    `p.suffix in CLIKE_EXT` — ровно состояние до #353. Тогда поле
    `allow_bv_fallback` больше НЕ ЧИТАЕТСЯ кодом, и `make lang-semantics-check`
    обязан покраснеть: таблица, поля которой никто не читает, — это
    ДОКУМЕНТАЦИЯ, а не семантика (класс #339/#340).

    Почему это стоит кейса: именно так рождались #317 (floor вместо усечения) и
    #321 (снятая обязанность переполнения) — правило правили в одном месте из
    двух, и второе место продолжало жить по-старому.
    """
    patch("tools/kern_contracts.py",
          "            use_bv = (_has_raw\n"
          "                      and (_sem_of_suffix(p.suffix).allow_bv_fallback or forced_bv)",
          "            use_bv = (_has_raw  # ЛОМАЕМ (N11): литерал вместо таблицы\n"
          "                      and (p.suffix in CLIKE_EXT or forced_bv)")
    return "make lang-semantics-check"


def case_evm_lang():
    """ШАГ N12 SABOTAGE: директива `@kern:lang` перестаёт выставлять язык.

    ЛОМАЕМ: `_set_lang_from_path` снова берёт язык ТОЛЬКО из расширения — ровно
    состояние до #342. Тогда `examples/evm_semantics_demo.py` проверяется
    Python-семантикой (floor), контракт `(-7) / 2 == -3` НАРУШАЕТСЯ, и
    `make evm-lang-check` обязан покраснеть: «с директивой» больше не проходит.

    Почему это стоит кейса: без него мёртвая строка `evm` в таблице могла бы
    оставаться мёртвой сколько угодно — гейт проверяет, что директива РЕАЛЬНО
    меняет семантику, а не просто «не ломает прогон».
    """
    patch("tools/kern_contracts.py",
          "    m = LANG_DIRECTIVE.search(head)\n"
          "    if m:\n"
          "        lang = m.group(1)\n",
          "    # ЛОМАЕМ (N12): директива языка игнорируется\n")
    return "make evm-lang-check"


def case_c_types():
    """#321 SABOTAGE: канонизация ТИПА ВОЗВРАТА убрана.

    ЛОМАЕМ: `ret` снова берётся сырым, поэтому `ret = "unsigned int"` не
    находится в `TYPE_RANGE`, обязанность переполнения молча снимается, и
    заворачивающая функция `u32_add` получает `ДОКАЗАНО`.
    `make c-types-check` обязан покраснеть. Если кейс вакуумный — значит гейт
    не проверяет то, что заявляет.
    """
    patch("tools/kern_contracts.py",
          '        if lang == "c":\n            ret = C_MACHINE_TYPES.get(ret, ret)\n',
          '')
    return "make c-types-check"


def case_div_guards():
    """#327 SABOTAGE: обязательство «делитель ≠ 0» игнорирует активные гарды.

    ЛОМАЕМ: `_div_zero_terms` выбрасывает гарды и строит голое `(= d 0)` —
    ровно то состояние, в котором `return 0 if b == 0 else a // b` давал
    ЛОЖНОЕ ОБВИНЕНИЕ в делении на ноль. `make div-guards-check` обязан
    покраснеть. Если кейс вакуумный — гейт проверяет не то, что заявляет.
    """
    patch("tools/kern_contracts.py",
          '        out.append(f"(and {\' \'.join(guards)} {eq})" if guards else eq)',
          '        out.append(eq)  # ЛОМАЕМ: гарды отброшены')
    return "make div-guards-check"


def case_pytest_blind():
    """ИСПЫТАНИЕ 3 SABOTAGE: контракт в фикстуре ОСЛАБЛЕН (ensures снят).

    ЛОМАЕМ: у `grade` пропадает `@kern:ensures`. Тогда мутант границы
    `<` -> `<=` (M1) больше НЕЧЕМ опровергнуть: база доказывает 4/5 контрактов,
    а M1 выживает и за спиной kern. Гейт `pytest-blind-check` обязан покраснеть.
    Если кейс вакуумный — значит гейт не измеряет слепое пятно, которое заявляет
    (класс вакуумных проверок #26/#30).
    """
    patch("tests/fixtures/pytest_blind_mutants.py",
          "# @kern:ensures result == (0 if x < 50 else 1)\n",
          "# ЛОМАЕМ: ensures снят — мутанту границы нечего опровергать\n")
    return "make pytest-blind-check"


def case_translator_diff():
    """ИСПЫТАНИЕ 1 SABOTAGE: усечение деления снова становится ПИТОНОВСКИМ floor.

    ЛОМАЕМ: ветвь «усечение к нулю» (C/Rust/Go/TS/JS) заменяется floor — ровно
    класс #349 (floor вместо усечения). Тогда `-7 / 2` для C доказывается как
    `-4`, а живой `gcc` возвращает `-3`: `make translator-diff-check` обязан
    покраснеть на проверке «живое значение ДОКАЗАНО». Если кейс вакуумный —
    гейт проверяет не то, что заявляет.
    """
    patch("tools/kern_contracts.py",
          "                q = _trunc_div_smt(left, right)",
          "                q = _floor_div_smt(left, right)  # ЛОМАЕМ (Испытание 1)")
    return "make translator-diff-check"


def case_xray_guard_else():
    """#471a SABOTAGE: скан ветви THEN снова идёт по ВСЕМУ `ast.If`.

    ЛОМАЕМ ровно починенное: итерация берётся не по `st.body`, а по `[st]` —
    то есть `orelse` опять обходится с ПРЯМЫМ гардом `cond` вместо `(not cond)`.
    Гейт `xray-check` обязан покраснеть на `[CRASH PATH] gcd_guarded`
    (фикстура `tests/fixtures/xray_crash_guards/guards.py`).
    Если кейс вакуумный — значит гейт не измеряет то, что заявляет.
    """
    patch("tools/kern_contracts.py",
          "for _st_then in st.body",
          "for _st_then in [st]  # ЛОМАЕМ (#471a)")
    return "make xray-check"


def case_xray_while_guard():
    """#471b SABOTAGE: условие `while` снова не прикладывается к телу.

    ЛОМАЕМ: список условий цикла обрезается до пустого (`[:0]`), поэтому
    алгоритм Евклида `while b != 0 { … a % b … }` снова обвиняется в делении
    на ноль `b == 0` (это условие ВЫХОДА из цикла).
    Гейт обязан покраснеть на `[CRASH PATH] gcd_while_rust`.
    """
    patch("tools/kern_contracts.py",
          "+ _clike_while_conds_at(_pos_d, body, lang)",
          "+ _clike_while_conds_at(_pos_d, body, lang)[:0]  # ЛОМАЕМ (#471b)")
    return "make xray-check"


def case_xray_float_skip():
    """#472 SABOTAGE: `f32`/`f64` снова уходят в целочисленную модель.

    ЛОМАЕМ: проверка сигнатуры отключается, поэтому `pub fn ratio_f64(debt:
    f64, equity: f64) -> f64 { debt / equity }` опять объявляется паникой
    деления на ноль, хотя IEEE-754 даёт inf/NaN.
    Гейт обязан покраснеть на `[CRASH PATH] ratio_f64` И на пропаже
    названного пропуска `skip: вещественная арифметика … QF_FP`.
    """
    patch("tools/kern_contracts.py",
          'if re.search(r"\\b(?:f32|f64|float|double|float32|float64)\\b", _sig):',
          'if False and re.search(r"\\b(?:f32|f64|float|double|float32|float64)\\b", _sig):  # ЛОМАЕМ (#472)')
    return "make xray-check"


def case_pcc_demo():
    """#488 SABOTAGE: сертификат испорчен — витрина обязана покраснеть.

    ЛОМАЕМ: в коммитнутом выводе `false` заменяется на `true`, то есть корень
    вывода перестаёт быть `false`. Получатель без решателя ОБЯЗАН это увидеть;
    если гейт остаётся зелёным — витрина не измеряет проверку.
    """
    patch("audits/pcc/cwe191_good_sub_good.proof", "false", "true")
    return "make pcc-offline-check"

def case_mutate_log():
    """#487 SABOTAGE: лог свипа объявляет успех при ненулевом RC.

    ЛОМАЕМ: `RC=0` в трейлере заменяется на `RC=2` — ровно тот класс, из-за
    которого жили «три разных числа»: лог молча говорил не то, что произошло.
    Гейт `make mutate-log-check` обязан покраснеть.
    """
    patch("docs/evidence/mutate_full.log", "RC=0", "RC=2")
    return "make mutate-log-check"

def case_capability_map():
    """#485 SABOTAGE: карта расходится с реестром (строка цели удалена).

    ЛОМАЕМ ровно то, что защищает гейт: из СГЕНЕРИРОВАННОГО документа убирается
    строка одной CHECK-цели — ровно ситуация «добавили/удалили цель и забыли
    пересобрать». Документ начинает врать, и `make capability-map-check` обязан
    покраснеть.
    """
    patch("docs/CAPABILITY_MAP.md",
          "| `abi-check` | `abi-json` | #483 | `make abi-check` |",
          "| ~~удалено~~ | | | |  # ЛОМАЕМ (#485)")
    return "make capability-map-check"

def case_kern_scan():
    """#489 SABOTAGE: паспорт «одной кнопки» снова зовёт SMELL угрозой.

    ЛОМАЕМ ровно защищаемое свойство (дефект #489b): в паспорте SMELL сливается
    с угрозами в одном числе. Для владельца проекта это худший класс — отчёт
    называет не то, что произошло. `make kern-scan-check` обязан покраснеть.
    """
    patch("tools/kern_scan.py",
          'threat_types = ("CRASH PATH", "OVERFLOW PATH", "BOUNDS PATH", "DEAD BRANCH")',
          'threat_types = ("SMELL",)  # ЛОМАЕМ (#489b)')
    return "make kern-scan-check"

def case_license_header():
    """#493 SABOTAGE: файл утверждает СТАРУЮ лицензию (или теряет заголовок).

    ЛОМАЕМ ровно защищаемое свойство: у одного файла в охвате заменяем
    утверждённый заголовок на старую лицензию. Юридически это значит, что в
    дереве живут ДВЕ лицензии одновременно — ровно та ситуация, из-за которой
    гейт и появился. `make license-header-check` обязан покраснеть.
    """
    patch("tests/fixtures/precision_clean/clean.py",
          "# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md",
          "# Copyright (c) 2026 Vital Kalinousky. " + "Poly" + "Form " + "Noncommercial 1.0.0")
    return "make license-header-check"
def case_kerna():
    """#494 SABOTAGE: упакованный бинарь теряет доктора — тихий ноль вместо rc=2.

    ЛОМАЕМ ровно защищаемое свойство: `kerna_doctor.preflight` перестаёт
    отказывать. Тогда БЕЗ `z3` упакованный бинарь снова печатает «находок 0» с
    `rc=0` — тот самый тихий отказ, ради устранения которого доктор написан
    (спайк упаковки, ловушка 4). `make kerna-check` обязан покраснеть на R4.
    """
    patch("tools/kerna_doctor.py",
          "    if require_solver:\n        publish_solver_path()",
          "    if False:  # ЛОМАЕМ (#494)\n        publish_solver_path()")
    patch("tools/kerna_doctor.py",
          "    return report(missing)",
          "    return 0  # ЛОМАЕМ (#494): доктор больше не отказывает")
    return "make kerna-check"




def case_abi_json():
    """#483 SABOTAGE: человеческий текст протекает в stdout ABI.

    ЛОМАЕМ: перед JSON печатается строка лога. Ровно это и делает машинный
    интерфейс бесполезным — потребитель получает `json.loads` → JSONDecodeError
    и падает ЦЕЛИКОМ, вместо того чтобы разобрать отчёт.
    Гейт `make abi-check` обязан покраснеть на «stdout не является ОДНИМ
    объектом JSON».
    """
    patch("tools/kern_contracts.py",
          "        print(json.dumps(_doc, ensure_ascii=False, indent=2, sort_keys=False))",
          "        print('ЛОМАЕМ (#483): лог в stdout')\n"
          "        print(json.dumps(_doc, ensure_ascii=False, indent=2, sort_keys=False))")
    return "make abi-check"


def case_spawn_timeout():
    """#477 SABOTAGE: у одного подпроцесса снова НЕТ таймаута.

    ЛОМАЕМ ровно починенное: у `trust_scorecard`-вызова из `cmd_audit_repo`
    убирается `timeout=1800`. Это ровно исходная болезнь (#464): зависший
    бинарник вешает проверку НАВСЕГДА, без вердикта и без причины.
    Гейт `make spawn-check` обязан покраснеть: «РЕГРЕСС — было 51, стало 52».
    """
    patch("tools/kern_contracts.py",
          "timeout=1800).returncode",
          ").returncode  # ЛОМАЕМ (#477)")
    return "make spawn-check"


def case_xray_precision():
    """#475 SABOTAGE: гард `while` снова не прикладывается к телу.

    ЛОМАЕМ ровно починенное (`#471b`): список условий цикла обрезается до
    пустого. Тогда `gcd_while_rs` из `tests/fixtures/precision_clean` (КОРРЕКТНЫЙ
    Евклид) снова становится ЛОЖНЫМ обвинением, и гейт точности обязан
    покраснеть на «clean: находок 1 (ожидали 0)».
    Кейс ДВУСТОРОННИЙ по смыслу: он ломает не проверку, а анализатор.
    """
    patch("tools/kern_contracts.py",
          "+ _clike_while_conds_at(_pos_d, body, lang)",
          "+ _clike_while_conds_at(_pos_d, body, lang)[:0]  # ЛОМАЕМ (#475)")
    return "make xray-precision"


def case_multi_ensures():
    """#B1 SABOTAGE: несколько `@kern:ensures` снова «последняя выигрывает».

    ЛОМАЕМ РОВНО починенное: конъюнкция заменяется выбором ПОСЛЕДНЕЙ строки,
    то есть возвращается P0-дыра звучности (полевой прогон RII VPN): ложное
    первое постусловие молча выкидывается, контракт получает `proven`.
    Гейт `make multi-ensures-check` обязан покраснеть.
    """
    patch("tools/kern_contracts.py",
          "        ens = _join_contracts(enss)",
          "        ens = (enss[-1] if enss else None)  # ЛОМАЕМ (#B1)")
    return "make multi-ensures-check"


def case_mcp_all_tools():
    """#B4 SABOTAGE: инструмент MCP теряет свой флаг в диспетчере `kerna`.

    ЛОМАЕМ РОВНО починенное: `--rlvr-reward` выпадает из `EXTRACTOR_FLAGS`,
    и `kerna mcp` снова уводит его в СКАНЕР папки — ровно то, из-за чего в
    опубликованном v2.9.1 падали 2 инструмента из 9 (`unrecognized arguments`).
    Гейт `make mcp-all-tools-check` обязан покраснеть.
    """
    patch("tools/kerna_main.py",
          '"--rlvr-reward"',
          '"--rlvr-reward-DISABLED"  # ЛОМАЕМ (#B4)')
    return "make mcp-all-tools-check"


def case_evidence_trust():
    """#474 SABOTAGE: у `PROVEN` снимается число доверенных шагов.

    ЛОМАЕМ РОВНО починенное: в СГЕНЕРИРОВАННОЙ таблице `audits/EVIDENCE.md`
    маркер `(trusted N)` убирается у одной строки. Это и есть исходная болезнь:
    слово `PROVEN` (вердикт РЕШАТЕЛЯ) остаётся без счётчика пруф-чекера, и
    читатель считает, что вывод проверен, хотя для QF_BV это `[PROOF PARTIAL]`
    (ИЗМЕРЕНО: `hex_index_deepjit_hex_hi` — `ДОВЕРЕННЫХ 15`).
    Гейт `make evidence-trust` обязан покраснеть.
    """
    # Анкер ОБЯЗАН быть уникальным: `**PROVEN** (trusted 0)` встречается 7 раз,
    # и harness законно отказывает («якорь НЕОДНОЗНАЧЕН»). Берём конкретную
    # строку: файл + функция + теория.
    patch("audits/EVIDENCE.md",
          "| `audits/codecheck/c_clean.c` | `add_bounded` | QF_LIA (Int) | **PROVEN** (trusted 0)",
          "| `audits/codecheck/c_clean.c` | `add_bounded` | QF_LIA (Int) | **PROVEN**  # ЛОМАЕМ (#474)")
    return "make evidence-trust"


def case_evidence_untracked():
    """#330 SABOTAGE: свидетельство лежит на диске, но НЕ в git.

    ЛОМАЕМ: `git rm --cached` одного лога в ПОДКАТАЛОГЕ docs/evidence/ —
    ровно состояние, в котором 46 логов не попадали в репозиторий, потому что
    исключение `.gitignore` (`!docs/evidence/*.log`) покрывало только верхний
    уровень. `make evidence-gate` обязан покраснеть.

    КОМАНДА САМОВОССТАНАВЛИВАЮЩАЯСЯ: откат харнесса восстанавливает ФАЙЛЫ из
    снимка и НЕ трогает ИНДЕКС. Первая версия кейса (`git rm --cached` без
    восстановления) оставляла индекс грязным, и гейт краснел уже навсегда —
    то есть кейс ломал следующий прогон. Здесь индекс восстанавливается в той
    же команде, а код возврата берётся ОТ ГЕЙТА, не от `git add`.
    """
    f = "docs/evidence/div_guards/findings.log"
    return (f"sh -c 'git rm --cached -q {f}; make evidence-gate; rc=$?; "
            f"git add {f} >/dev/null 2>&1; exit $rc'")


def case_claims_audit():
    """ШАГ B SABOTAGE: числовое утверждение в документе расходится с фактом.

    ЛОМАЕМ: подставляем в `docs/PROJECT.md` устаревшее «32 теоремы в 7 файлах»
    вместо фактического числа — ровно то, что шаг A2 нашёл руками. `make
    claims-audit` обязан покраснеть. Если кейс вакуумный — гейт не проверяет
    то, что заявляет.

    ⚠️ ЯКОРЬ ДИНАМИЧЕСКИЙ (класс #97/#292/#343 — «литерал вне единого
    источника»). Первая версия держала в шаблоне патча ЧИСЛО (`143 теоремы`), и
    кейс сломался, как только счётчик теорем изменился (143 -> 147 при #349):
    `make canfail-anchors` сообщил «ЯКОРЯ НЕ ПРИМЕНИМЫ», а `sync-check` не смог
    получить число. Теперь число берётся из `docs/facts.json` — единственного
    источника, — и якорь переживает любой рост счётчика.
    """
    facts = json.loads((ROOT / "docs" / "facts.json").read_text(encoding="utf-8"))
    n = facts["lean_theorems"]
    patch("docs/PROJECT.md",
          f"| **L5** — формальные доказательства | **{n} теоремы в 8 файлах** Lean 4, 0 `sorry` |",
          "| **L5** — формальные доказательства | **32 теоремы в 7 файлах** Lean 4, 0 `sorry` |")
    return "make claims-audit"


def case_llms_drift():
    """#311 SABOTAGE: генератор печатает УСТАРЕВШЕЕ число.

    Подменяем источник `core_tests` на константу 400 — ровно то, что жило в
    `llms.txt` до правки. `make llms-check` обязан покраснеть: файл перестал
    совпадать с `docs/facts.json`. Если кейс вакуумный — значит `--check`
    сравнивает не то, что заявляет.
    """
    patch("tools/gen_llms_txt.py",
          '    core = int(facts["core_tests"])',
          "    core = 400  # ЛОМАЕМ: захардкоженное устаревшее число")
    return "make llms-check"


def case_status_drift():
    """ШАГ C SABOTAGE: генератор снимка печатает УСТАРЕВШЕЕ число.

    Подменяем источник `core_tests` на константу 400 в ОБОИХ рендерах (EN и RU)
    — ровно то, что жило в `llms.txt` до #311. `make status-check` обязан
    покраснеть: файл перестал совпадать с `docs/facts.json`. Если кейс
    вакуумный — значит `--check` сравнивает не то, что заявляет.
    """
    patch_all("tools/gen_status.py",
              '    core = int(f["core_tests"])',
              "    core = 400  # ЛОМАЕМ: захардкоженное устаревшее число")
    return "make status-check"


def case_charter_law_break():
    """ШАГ E SABOTAGE: закон устава ЛОМАЕТСЯ, и устав обязан покраснеть.

    Подменяем тело L1 (`T ⊔ F = B`) так, что оно больше не даёт B. Если устав
    — декорация, `make charter-check` этого не заметит и останется зелёным.
    """
    patch("charter/laws.py",
          "    return p1 + p2 + 2 * (n1 + n2)",
          "    return p1 + p2 + 2 * (n1 + n2) - 1  # ЛОМАЕМ: T ⊔ F больше не B")
    return "make charter-check"


def case_freshness_stale():
    """ШАГ F3 SABOTAGE: свидетельство занижает число тестов.

    Правим КОПИЮ реального лога так, будто он снят до добавления тестов, —
    ровно дефект #333 («All 402 tests passed» при живых 436). Гейт свежести
    обязан покраснеть: если он этого не замечает, он бесполезен.
    """
    p = ROOT / "docs" / "evidence" / "core_tests.log"
    text = p.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"All (\d+) tests passed", text)
    if not m:
        raise RuntimeError("в core_tests.log нет строки «All N tests passed»")
    n = int(m.group(1))
    patch("docs/evidence/core_tests.log",
          f"All {n} tests passed", f"All {n - 1} tests passed")
    return "make evidence-freshness"


def case_temp_isolation():
    """ШАГ N2 SABOTAGE: в гейт добавляется НОВЫЙ неизолированный путь /tmp.

    Дописываем строку с общим путём в скрипт, который гейт сканирует. Если
    храповик не работает, `make temp-isolation-check` останется зелёным, и гонка
    вернётся незамеченной.

    ⚠️ Путь собирается ИЗ ДВУХ ЛИТЕРАЛОВ намеренно — это не стилистика.
    Каталог `tools/` целиком попадает под сканер гейта, поэтому литерал пути
    целиком, стоящий здесь, давал бы ровно две неверные конфигурации:
      • без записи в SHARED гейт красный ВСЕГДА (в том числе без диверсии) —
        такой гейт отключат, и гонка вернётся;
      • с записью в SHARED гейт пропускает и настоящую диверсию — кейс
        становится ВАКУУМНЫМ (измерено полным прогоном canfail).
    Склейка двух литералов снимает обе: сканер видит путь только там, куда его
    дописала диверсия, а этот файл для регекспа пути не содержит.
    """
    bad = "/tmp/" "kern_unsafe_new_path"  # склейка литералов — см. docstring
    patch("tools/xray_check.sh",
          'ROOT="$(cd "$(dirname "$0")/.." && pwd)"',
          'ROOT="$(cd "$(dirname "$0")/.." && pwd)"\n'
          "TMP_BAD=" + bad + "  # ЛОМАЕМ (N2)")
    return "make temp-isolation-check"


def case_journal_parity():
    """ШАГ N5 SABOTAGE: из EN-журнала исчезает ЗАПИСЬ дефекта.

    ЛОМАЕМ: перенумеровываем одну запись в `docs/CAPABILITY_STATUS.en.md`.
    Множества номеров RU и EN расходятся, и `make journal-parity-check` обязан
    покраснеть: дефект, живущий только по-русски, для внешнего читателя не
    записан вовсе (класс #335).

    ⚠️ Меняется НОМЕР, а не строка целиком: диверсия тогда минимальна и не
    зависит от формулировки записи (переводы правятся людьми, а гейт считает
    ЧИСЛА — это его заявленная граница).
    """
    patch("docs/CAPABILITY_STATUS.en.md", "| **294** |", "| **2940** |")
    return "make journal-parity-check"


def case_journal_orphan():
    """ШАГ N13 SABOTAGE: подстрока записи приписана ЧУЖОЙ записи (#370).

    ЛОМАЕМ: переименовываем РОДИТЕЛЯ у одной подстроки в RU-журнале —
    `| **368.1** |` становится `| **367.1** |`. Ближайший предшествующий
    ЗАГОЛОВОК для неё — `| **368** |`, то есть подпункт стоит под чужой
    записью, и читатель приписывает его другому дефекту.

    ⚠️ Почему правка именно такая, а не «сдвинуть заголовок»: она обязана быть
    МИНИМАЛЬНОЙ и ЧИСЛО-НЕЙТРАЛЬНОЙ. Шаблон записи (`| **N** |`) подстроку
    `| **367.1** |` НЕ ловит, поэтому МНОЖЕСТВО номеров записей в RU и EN
    остаётся равным — и инвариант (1) молчит ПО ПОСТРОЕНИЮ. Значит, покраснеть
    обязан ровно инвариант (2). Это и есть доказательство невакуумности нового
    инварианта: он не подменяется старой проверкой.
    """
    patch("docs/CAPABILITY_STATUS.md", "| **368.1** |", "| **367.1** |")
    return "make journal-parity-check"


def case_allman_style():
    """ШАГ N6 SABOTAGE: распознавание стиля Allman (`{` на СЛЕДУЮЩЕЙ строке) убрано.

    ЛОМАЕМ: в регекспе заголовка Zig/Rust `{` снова ОБЯЗАТЕЛЬНА в конце строки —
    ровно состояние до #325. Тогда `audits/codecheck/zig_allman.zig` МОЛЧА не
    распознаётся («нет функций с аннотациями»), и `make codecheck` обязан
    покраснеть: ожидание `T` не выполнено, а вердикт — «всего 0».

    Почему это стоит кейса: класс дефекта — не ложное обвинение, а ПРОПУСК
    проверки (худший класс для этого проекта). ИЗМЕРЕНО на живом коде: один и
    тот же код с переносом `{` давал 0 проверок, без переноса — 1 проверку и
    найденное переполнение.
    """
    patch("tools/kern_contracts.py",
          r'''\s*(?:->\s*)?([\w:<>\[\]&' ]+)?\s*(?:\{.*)?$")''',
          r'''\s*(?:->\s*)?([\w:<>\[\]&' ]+)?\s*\{")''')
    return "make codecheck"


def case_bound_guards():
    """ШАГ N7 SABOTAGE: гард `continue` перестаёт считаться выходом блока.

    ЛОМАЕМ: `_block_exits` снова знает только `return`/`raise` — состояние до
    #322. Тогда `if not (1 <= lineno <= len(src)): continue` НЕ сужает путь, и
    `src[lineno - 1]` в `examples/array_bounds.py::get_continue_guard`
    обвиняется недостижимым контрпримером `lineno = 0` — то есть возвращается
    ложное срабатывание на собственном коде. `make xray-check` обязан
    покраснеть.
    """
    patch("tools/kern_contracts.py",
          "        body[-1], (ast.Return, ast.Raise, ast.Continue, ast.Break))",
          "        body[-1], (ast.Return, ast.Raise))")
    return "make xray-check"


def case_evm_fundef():
    """ШАГ N8 SABOTAGE: `define-fun` из шапки SMT больше не разворачивается.

    ЛОМАЕМ: в DAG-пути разворачивание определений отключено — ровно состояние
    до #344. Z3 раскрывает определения в СВОЁМ выводе, а контракт содержит
    ВЫЗОВ, поэтому `asserted`-шаг не привязывается (`premises_unbound`), и
    `make evm-proof-check` обязан покраснеть: `[PROOF VERIFIED]` не появится
    ни на одном из трёх тождеств.

    ИСТОРИЯ (измерено полным ci.sh 17.12.2026): до шага 1c мутация била в
    `loadFunDefs` СТАРОГО пути. После объединения движка (DAG по умолчанию)
    эта строка перестала влиять на `prove` — кейс стал ВАКУУМНЫМ. Мутация
    перенесена на АКТУАЛЬНОЕ место: гейт на входе в разворачивание в
    `verifyDagPair`. Проверено: с этой мутацией `make evm-proof-check` даёт
    rc=2 и три `[ПРОВАЛ]`, без неё — rc=0.
    """
    patch("src/verifier/dag_check.zig",
          "    if (defs.count() != 0) {",
          "    if (false and defs.count() != 0) {")
    return "make evm-proof-check"


def case_charter_text():
    """ШАГ N9 SABOTAGE: ТЕКСТ устава отстаёт от ИЗМЕРЕНИЯ чекера.

    ЛОМАЕМ: возвращаем в `docs/CHARTER.md` заголовок «Why two laws are not
    claimed as proven» — ровно состояние до #350, когда чекер уже измерял
    «8 доказано | не покрыто 0», а канон всё ещё утверждал обратное. Гейт
    `make charter-text-check` обязан покраснеть.

    Класс дефекта: канон, который ВРЁТ о состоянии ядра. Законы при этом
    доказаны (`charter-check` зелёный), поэтому ни один существующий гейт
    расхождения не видел — отсюда отдельный страж.
    """
    patch("docs/CHARTER.md",
          "## 3. Why this section exists at all",
          "## 3. Why two laws are not claimed as proven")
    return "make charter-text-check"

def case_readme_link():
    """ШАГ N12 SABOTAGE: README ссылается на НЕСУЩЕСТВУЮЩИЙ документ.

    ЛОМАЕМ: возвращаем в `README.md` ссылку `[Plan v2.7.1](docs/PLAN_v2.7.1.md)`
    — ровно состояние релиза v2.7.1 (дефект #354): коммит `7480996` добавил
    ссылку на план, которого никто никогда не создавал. Ни `docs-parity`, ни
    `claims-audit`, ни `journal-parity-check` этого не видели: первый сверяет
    якоря фактов, второй — числа, третий — номера записей журнала. Гейт
    `make readme-link-check` обязан покраснеть.

    Класс дефекта: документ релиза врёт о собственном содержимом.
    """
    patch("README.md",
          "- [Plan v2.7.2](docs/PLAN_v2.7.2.md)",
          "- [Plan v2.7.1](docs/PLAN_v2.7.1.md)")
    return "make readme-link-check"




def case_docs_map_gap():
    """КАРТА ДОКОВ SABOTAGE: документ выпадает из карты `docs/README.md` (#403).

    ЛОМАЕМ: убираем ССЫЛКУ на `TEN_PROOFS.md` (`](TEN_PROOFS.md)` -> `(TEN_PROOFS.md)`).
    Документ остаётся в `docs/`, но найти его из оглавления невозможно — ровно
    состояние, измеренное 2026-10-28: **21 ключевой документ** не упоминался в
    карте вообще, и ни один гейт этого не видел.

    Почему именно R1 (а не R2): ссылка становится НЕ ссылкой, а прозой, поэтому
    проверка «карта ссылается в никуда» молчит, и покраснеть обязан именно
    инвариант «док обязан быть УПОМЯНУТ или объявлен в EXEMPT с причиной».

    Класс дефекта: оглавление врёт о составе документации.
    """
    patch("docs/README.md", "](TEN_PROOFS.md)", "(TEN_PROOFS.md)")
    return "make docs-map-check"


def case_lang_semantics():
    """ШАГ I SABOTAGE: из таблицы семантики удаляется язык `c`.

    Тогда C-код обязан был бы получить семантику по догадке (floor вместо
    усечения — ровно #317). Гейт обязан покраснеть: запись языка отсутствует.
    """
    patch("tools/kern_contracts.py",
          '    "c": ValueSemantics("c", "trunc0", "trunc0", "trunc0", False, (), True,\n'
          '                        signed_min_div_trap=True, signed_min_neg_trap=True,\n'
          '                        bounded_ints=True, allow_bv_fallback=True),\n',
          '    # ЛОМАЕМ (шаг I): запись языка `c` удалена\n')
    return "make lang-semantics-check"


def case_flake():
    """ШАГ F2 SABOTAGE: в набор детектора флейки добавляется цель, которой нет.

    Такая цель красная в КАЖДОМ прогоне (F), а не «иногда» — и гейт обязан
    покраснеть. Если бы `flake-check` был зелёным при несуществующей цели, он не
    проверял бы ничего.
    """
    patch("tools/flake_check.py",
          '    "charter-check",\n',
          '    "charter-check",\n'
          '    "nonexistent-target-xyz",  # ЛОМАЕМ (F2)\n')
    return "make flake-check"


def case_lean_zig_bridge_blind():
    """МОСТ Lean<->Zig: ломаем ЯДРО так, что таблица перестаёт совпадать с Lean.

    ИЗМЕРЕНО (на этом кейсе): `joinK` в `src/core/eq2.zig` подменяется на
    `meetK`. Таблица моста (40 входов) тогда расходится с определением Lean в
    строке `joinK|N|T|…`, и гейт ОБЯЗАН покраснеть. Если он остаётся зелёным —
    мост вакуумный (класс #113), и это ловится здесь, а не «на глаз».
    """
    patch("src/core/eq2.zig",
          "        return @enumFromInt(@intFromEnum(a) | @intFromEnum(b));",
          "        return @enumFromInt(@intFromEnum(a) & @intFromEnum(b)); // ЛОМАЕМ: joinK стал meetK")
    return "make lean-zig-bridge"


def case_conformance_break():
    """Phase 5 META-CASE: break ONE requirement, the exam must go red.

    Sabotage: conflation (~) becomes the identity map. Section 3 asserts
    ~N = B, ~B = N and that ~ reverses <=k, so it must fail. This proves the
    exam is not a rubber stamp (its own `--selftest` covers the rest).
    """
    patch("src/core/eq2.zig",
          "return @enumFromInt(((1 - n) & 0b01) | (((1 - p) & 0b01) << 1));",
          "return @enumFromInt(((n) & 0b01) | (((1 - p) & 0b01) << 1)); // ЛОМАЕМ: ~ больше не инверсия")
    return "make conformance-check"


# ДЕФЕКТ #355: кейсы `artifact-check`/`artifact-check-offline` возвращаются.
# Запись #285 удалила их с обоснованием «artifact_check.py выходит с 1 всегда,
# значит диверсия доказывала нечувствительность ворот, которых больше нет».
# Измерение показало, что причина была ДРУГОЙ: `detect_version` требовал слэш
# после `vX.Y.Z` (`.../download/v2.7.1/`), а README объявляет базу БЕЗ слэша —
# во ВСЕХ тегах (v2.6.3, v2.6.4, v2.7.0, v2.7.1). То есть гейт падал не потому,
# что «источника хеша нет», а потому, что не умел прочитать ФАКТИЧЕСКУЮ форму
# README. Теперь версия читается, хеш берётся из опубликованного `SHA256SUMS`,
# offline-режим сверяет версию сборки с README — и ворота снова СПОСОБНЫ упасть
# по своей вине. Обоснование #285 сохранено выше как история, а не удалено.

def case_artifact_offline():
    """ШАГ N13 SABOTAGE: версия в README расходится с версией сборки.

    ЛОМАЕМ: подменяем объявленную в README версию релиза (`download/v2.7.3` →
    `download/v9.9.9`). Локальная сборка печатает v2.7.3, значит цепочка
    «README ↔ сборка» разорвана — ровно дефект #82, ради которого ворота и
    существуют. `make artifact-check-offline` обязан покраснеть.

    ЯКОРЬ ОБНОВЛЯЕТСЯ ВМЕСТЕ С ВЕРСИЕЙ (дефект #113): при выпуске релиза строка
    README меняется, и устаревший якорь делает кейс НЕПРИМЕНИМЫМ — `--check-anchors`
    это показывает (`sync НЕ пишет None`).
    """
    # ДЕФЕКТ #624: якорь был ЖЁСТКО "v2.8.3" и краснел при каждом релизе
    # (в CI: `canfail --skip lean-sorry` падал на v2.8.23, потому что README уже
    # указывал новую версию). Версия читается из server.json — якорь динамический,
    # а кейс остаётся СПОСОБНЫМ упасть: подмена реальной версии на 9.9.9 рвёт цепочку.
    _ver = "v" + __import__("json").loads(
        (ROOT / "server.json").read_text(encoding="utf-8"))["version"]
    patch("README.md",
          f"releases/download/{_ver}",
          "releases/download/v9.9.9")
    return "make artifact-check-offline"


def case_sabotage_guard():
    """#628 SABOTAGE: маркер диверсии в src/tools/formal — гейт обязан покраснеть.

    ЛОМАЕМ: дописываем маркер `ЛОМАЕМ` в комментарий `tools/kern_scan.py`
    (файл из FAULTABLE). `make sabotage-guard` сканирует РАБОЧИЕ файлы (не HEAD),
    поэтому мутация видна — и гейт обязан вернуть rc!=0.
    """
    patch("tools/kern_scan.py",
          "#!/usr/bin/env python3",
          "#!/usr/bin/env python3  # ЛОМАЕМ (canfail: проверка sabotage-guard)")
    return "make sabotage-guard"


def case_orphan_gates():
    """#633 SABOTAGE: гейт тихо выкинут из конвейера -> осиротевших целей больше.

    ЛОМАЕМ: в `tools/ci.sh` вызов `make xray-check` заменяется на безобидный echo.
    Цель снова становится осиротевшей (110 -> 111), и `make orphan-gates-check`
    обязан закричать «новые проверки НЕ подключены». Это ровно та диверсия,
    которой боятся: «убрать неудобную проверку из CI».
    """
    patch("tools/ci.sh",
          "make xray-check",
          "echo '# проверка отключена (canfail)'")
    return "make orphan-gates-check"


def case_tools_laws():
    """#623 SABOTAGE: закон на собственной функции нарушен -> гейт обязан упасть.

    ЛОМАЕМ: в `tools/funnel_accounting.py` предпосылка `named <= skipped`
    заменяется на более сильную `named < skipped` (при равенстве она ложна).
    `make tools-laws-check` доказывает эти законы, поэтому обязан покраснеть.
    """
    # РЕВЬЮ (верно): ломаем РЕАЛИЗАЦИЮ, а не текст спецификации. Контракт
    # `result == skipped - named` остаётся нетронутым, а тело начинает врать на 1 ->
    # Z3 обязан выдать настоящий [КОНТРПРИМЕР], и tools-laws-check падает по прямому
    # назначению. Поломка комментария проверяла бы замок контрактов, а не код.
    patch("tools/funnel_accounting.py",
          "    return skipped - named",
          "    return skipped - named - 1  # ЛОМАЕМ тело (canfail: tools-laws-check)")
    return "make tools-laws-check"


def case_release_assets():
    """#652 SABOTAGE: порог «мёртвых тегов» ослаблен -> гейт обязан покраснеть.

    ЛОМАЕМ ПОВЕДЕНИЕ, а не спек: `MAX_TAG_GAP = 1` -> `25`. Тогда реальная история
    (21 тег `v2.8.4…v2.8.24` без релиза) перестаёт считаться дырой, и фикстура №5
    из `--selftest` («21 мёртвый тег») проходит как норма — гейт обязан упасть.
    Это ровно тот дефект, который мы нашли в живом репозитории: молчание о мёртвых
    тегах.
    """
    patch("tools/release_assets_check.py",
          "MAX_TAG_GAP = 1",
          "MAX_TAG_GAP = 25  # ЛОМАЕМ порог (canfail: release-assets-check)")
    return "make release-assets-check"


def case_playground():
    """#656 SABOTAGE: подпись песочницы считается не по тем байтам.

    ЛОМАЕМ ПОВЕДЕНИЕ: sha256 считается от `data[:-1]` (один байт отброшен). Манифест
    тогда подписывает НЕ те байты, которые исполняет браузер, и `playground-check`
    обязан покраснеть. Проверяется код сверки, а не текст подписи.
    """
    patch("tools/gen_playground_manifest.py",
          "    got = hashlib.sha256(data).hexdigest()",
          "    got = hashlib.sha256(data[:-1]).hexdigest()  # ЛОМАЕМ (canfail: playground)")
    return "make playground-check"


def case_vacuous_test():
    """#661 SABOTAGE: детектор ПУСТЫХ тестов ослаблен -> гейт обязан покраснеть.

    ЛОМАЕМ ПОВЕДЕНИЕ, а не текст: правило «тест без утверждения» отключается
    (`if not has_evidence:` -> `if False:`). Тогда фикстура `test_vacuous_no_assertion`
    в `examples/anti_cheat_demo.py` перестаёт ловиться, и `make anti-cheat-check`
    обязан упасть на требовании «чит НЕ пойман: vacuous test».
    """
    patch("tools/kern_contracts.py",
          "                if not (returns_value or returns_typed):",
          "                if False:  # ЛОМАЕМ (canfail: vacuous-test)")
    return "make anti-cheat-check"


def case_head_to_head():
    """#668 SABOTAGE: порог стенда ослаблен -> гейт обязан покраснеть.

    ЛОМАЕМ ПОВЕДЕНИЕ, а не текст: `MIN_WINS = 12` -> `13`. Стенд из 12 раундов не
    может дать 13 побед, значит `head-to-head-check` обязан упасть. Так доказывается,
    что стенд не «декорация с зелёной галочкой».
    """
    patch("tools/head_to_head.py",
          "TOLERATED_GAPS = 0",
          "TOLERATED_GAPS = -1  # ЛОМАЕМ допуск (canfail: head-to-head)")
    return "make head-to-head-check"


def case_tuple_macros():
    """#705 SABOTAGE: макрос `conserves_sum` отключён -> гейт обязан покраснеть.

    ЛОМАЕМ ПОВЕДЕНИЕ, а не текст: ветка `elif macro == "conserves_sum":` заменяется
    на `elif False:`, поэтому закон падает в SKIP и `tuple_macros_check.py` не
    находит ожидаемый КОНТРПРИМЕР на `(fee // 2, fee // 2)` (fee = 1).

    ПОЧЕМУ НЕ АЛГЕБРА. Первая версия мутации складывала `elts[0] * len(elts)`:
    на симметричной фикстуре `(fee // 2) + (fee // 2)` тождественно равно
    `(fee // 2) * 2`, поэтому гейт остался бы зелёным, а кейс — ВАКУУМНЫМ.
    """
    patch("tools/kern_tuple.py",
          'elif macro == "conserves_sum":',
          'elif False:  # ЛОМАЕМ макрос (canfail: tuple-macros)')
    return "make tuple-macros-check"


def case_casetarget_gap():
    """ШАГ 0 SABOTAGE (класс #356): кейс есть, записи в CASE_TARGET НЕТ.

    ЛОМАЕМ: удаляем из `tools/registry.py::CASE_TARGET` запись для кейса
    `readme-link` — ровно состояние, в котором жили девять кейсов цикла v2.7.2
    (и семь более старых). Тогда покрытие CHECK тихо занижалось: цель числилась
    «без доказательства», хотя кейс существует и падает.

    Гейт `make registry` обязан покраснеть — двусторонний инвариант
    `casetarget_violations()` теперь это видит, а до Шага 0 не видел НИКТО
    (именно поэтому дефект жил: `scorecard-check` заметил лишь СЛЕДСТВИЕ —
    «can-fail 158/160»).
    """
    patch("tools/registry.py",
          '    "readme-link": "readme-link-check",',
          '    # ЛОМАЕМ: запись удалена (класс #356)')
    return "make registry"


def case_cwe_twins():
    """ЭТАП 3 SABOTAGE: `good`-близнец перестаёт быть доказуемым (FP).

    ЛОМАЕМ: убираем гард `a <= 46340 and b <= 46340` из `cwe190_good.c` —
    ровно то состояние, в котором инструмент обвиняет ЗАЩИЩЁННЫЙ код. Пара
    `bad`/`good` обязана это поймать: `good` перестаёт доказываться, матрица
    даёт FP, счёт SV-COMP падает на 16 очков, индекс Юдена теряет единицу.

    ЦЕННОСТЬ КЕЙСА: он доказывает, что гейт реагирует именно на ЛОЖНОЕ
    ОБВИНЕНИЕ, а не только на пропущенную уязвимость. Детектор, обвиняющий
    всё подряд, такой кейс обязан покраснить — иначе метрика бесполезна.
    """
    patch("audits/cwe_twins/cwe190_good.c",
          "// @kern:requires a > 0 and b > 0 and a <= 46340 and b <= 46340",
          "// @kern:requires a > 0 and b > 0")
    return "make cwe-twins-check"


def case_ai_traps():
    """ЭТАП 4А SABOTAGE: ловушка вакуумности перестаёт быть ловушкой.

    ЛОМАЕМ: `vacuous_bad.py` получает ВЫПОЛНИМОЕ предусловие
    (`x > 10 and x < 5` -> `x > 5`). Файл перестаёт быть ловушкой, маркер
    `[VACUOUS]` исчезает, и `make ai-traps-check` обязан покраснеть.

    ЦЕННОСТЬ КЕЙСА: он доказывает, что полигон реагирует на ПОТЕРЮ ловушки, а
    не только на её наличие в тексте. Полигон с дырявой ловушкой — это
    заявление о покрытии, которого нет (класс #345: проверка, неспособная
    упасть, ничего не доказывает).
    """
    patch("audits/ai_traps/vacuous_bad.py",
          "# @kern:requires x > 10 and x < 5",
          "# @kern:requires x > 5")
    return "make ai-traps-check"


def case_quixbugs_diff():
    """ЭТАП 4Б SABOTAGE: контрольная половина становится ВАКУУМНОЙ.

    ЛОМАЕМ: контрольная пара указывает на файл ВНЕ подмножества (у него нет
    контрактов). Тогда `in_subset` пуст, и гейт обязан покраснеть фразой
    «контрольная половина не проверила НИ ОДНОЙ пары».

    ЦЕННОСТЬ КЕЙСА: это защита от самого опасного вырождения — гейта, который
    «проходит» без датасета и без единого доказательства. Без этой ветки
    `quixbugs-diff-check` был бы зелёным на машине без QuixBugs и ничего бы не
    проверял (класс #345: проверка, неспособная упасть).
    """
    patch("tools/quixbugs_diff_check.py",
          '    ROOT / "audits" / "cwe_twins" / "cwe369_good.py",',
          '    ROOT / "audits" / "cwe_twins" / "cwe125_bad.py",')
    return "make quixbugs-diff-check"


def case_clike_diff_routing():
    """ШАГ 1 SABOTAGE (дефект #361): маршрутизация C-like СНЯТА.

    ЛОМАЕМ: `parse_bodies` снова зовёт `ast.parse` для ЛЮБОГО входа — ровно
    состояние до #361. Тогда контрольная C-пара (файл против САМОГО СЕБЯ)
    падает с `SyntaxError`, и `make quixbugs-diff-check` обязан покраснеть
    строкой «падение инструмента», а НЕ засчитать это за расхождение.

    ЦЕННОСТЬ КЕЙСА: он держит закрытым именно тот класс, который дал #361 —
    инструмент, который на нештатном входе рушится вместо честного вердикта.
    """
    patch("tools/kern_contracts.py",
          "    if path.suffix in CLIKE_EXT:\n"
          "        return _parse_bodies_clike(path)\n",
          "    # ЛОМАЕМ: маршрутизация C-like снята (дефект #361)\n")
    return "make quixbugs-diff-check"


def case_real_cases():
    """ЭТАП 5 SABOTAGE: сквозная цепочка «анатомия» теряет ПЕРВЫЙ режим.

    ЛОМАЕМ: в `heal_victim.py` появляется гард `if b == 0: return 0` — ровно то
    состояние, в котором дефекта БОЛЬШЕ НЕТ. Тогда `--xray` не находит
    `[CRASH PATH]`, и шаг 1 цепочки («риск найден БЕЗ аннотаций») перестаёт
    выполняться, а вместе с ним рушится и шаг 4 (`--heal` нечего лечить).

    ЦЕННОСТЬ КЕЙСА: он доказывает, что анатомия проверяется ПОШАГОВО, а не
    засчитывается по факту запуска. Первая версия этого кейса снимала директиву
    `@kern:bitvec32` — и оказалась ВАКУУМНОЙ: BV-режим включается для нелинейного
    умножения АВТОМАТИЧЕСКИ (УЛУЧШЕНИЕ №16), поэтому строка оставалась закрытой.
    Это ровно та ошибка, против которой стоит правило А: «кейс не упал» значит
    «кейс ничего не проверял», и харнесс это ПОКАЗАЛ (ВАКУУМНЫХ 1).
    """
    patch("audits/real_cases/heal_victim.py",
          "# @kern:ensures result == a // b\ndef div_bad(a: int, b: int) -> int:\n"
          "    return a // b\n",
          "# @kern:ensures result == a // b\ndef div_bad(a: int, b: int) -> int:\n"
          "    if b == 0:\n        return 0\n    return a // b\n")
    return "make real-cases-check"


def case_inline_hygiene():
    """ШАГ 1 SABOTAGE (правило 1): ГИГИЕНА ИМЁН СНЯТА.

    ЛОМАЕМ: `_rename_body` перестаёт переименовывать — тело вызываемого
    подставляется в окружение, где свободная переменная `extra` внутри `helper`
    совпадает по имени с локальной `extra = 5` в `caller`. Тогда контракт
    `result == n + 5` ЛОЖНО доказывается, и `make inline-check` обязан
    покраснеть на свойстве «КОЛЛИЗИЯ ИМЁН: ложное PROVEN запрещено».

    ЦЕННОСТЬ КЕЙСА: это единственный тест, который отличает инлайнинг, ПОЛЕЗНЫЙ
    для доказательств, от инлайнинга, ПОРОЖДАЮЩЕГО ложные доказательства. Без
    него шаг 1 выглядел бы работающим (позитив доказывается, негатив
    опровергается) — и врал бы на реальном коде.
    """
    patch("tools/kern_contracts.py",
          '    for node in ast.walk(ast.Module(body=body, type_ignores=[])):\n'
          '        if isinstance(node, ast.Name) and node.id not in keep:\n'
          '            node.id = prefix + node.id\n',
          '    # ЛОМАЕМ: гигиена имён снята (правило 1 Шага 1)\n')
    return "make inline-check"


def case_smtlib_tamper():
    """ШАГ 1 SABOTAGE: подмена `:status` в фикстуре банка.

    ЛОМАЕМ: гейт направляется на `audits/smtlib` — каталог с ОДНИМ файлом, у
    которого тег `:status` ЗАВЕДОМО НЕВЕРЕН (формула выполнима, а тег говорит
    `unsat`). Z3 сам это замечает и печатает `error "check annotation that says
    unsat"`, KERN считает исход ошибкой, и проверенных файлов остаётся 0.

    Гейт обязан покраснеть по правилу АНТИ-ВАКУУМА («проверено < порога»):
    «0 расхождений» на пустом множестве — это зелёный гейт, который ничего не
    проверил (класс #345).

    ЦЕННОСТЬ КЕЙСА: он доказывает, что гейт НЕ может быть зелёным, когда
    сверять нечего. Без этого правила банк из одних таймаутов/ошибок давал бы
    «100%» — ровно та ложь, против которой гейт и построен.
    """
    patch("tools/smtlib_bench_check.py",
          'CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "kern" / "smtlib"',
          'CACHE = ROOT / "audits" / "smtlib"')
    patch("tools/smtlib_bench_check.py",
          'SAMPLE = [f"sub-matching-sat-{n}.smt2" for n in range(1, 11)]',
          'SAMPLE = ["status_flip.smt2"]')
    return "make smtlib-bench-check"


def case_xray_overflow():
    """ШАГ 3 SABOTAGE: тип целочисленного литерала перестаёт считаться ПО ЗНАЧЕНИЮ.

    ЛОМАЕМ: из списка типов C11 (6.4.4.1p5) убирается `int`, поэтому ЛЮБОЙ
    литерал получает тип `long` (i64). Тогда `2147483647 + 1 = 2147483648`
    «влезает» в i64, обязательство i32 не срабатывает — и `collapsing_sum`
    остаётся БЕЗ находки, то есть цель краснеет по классу ПРОПУСК.

    ПОЧЕМУ ИМЕННО ЭТО, А НЕ «УБРАТЬ ВЕСЬ ДЕТЕКТОР». Убрать детектор целиком
    тоже покрасило бы ворота, но не отличило бы «пропал» от «ослеп на типах».
    Здесь ломается ровно ОДНО правило — то, которое делает детектор точным:
    `long x = -2147483648 - 1` не переполняется (дефект #368), и это же правило
    даёт находку на `int x = 2147483647 + 1`. Одно правило — обе половины.

    ЦЕННОСТЬ КЕЙСА: он доказывает, что ворота НЕ могут быть зелёными, когда
    детектор перестал различать типы по значению.
    """
    patch("tools/kern_contracts.py",
          '    for key in ("int", "long", "long long"):',
          '    for key in ("long", "long long"):   # ЛОМАЕМ: `int` пропущен')
    return "make xray-overflow-check"


def case_smtlib_proof_exit():
    """ДЕФЕКТ #371, причина (A): вырезание `(exit)` из запроса пруфа убрано.

    ЛОМАЕМ: запрос вывода снова пишет файл ДОСЛОВНО (`writeAll` вместо
    `writeWithoutExit`). ИЗМЕРЕНО: КАЖДЫЙ официальный файл SMT-LIB
    заканчивается `(exit)`, поэтому Z3 завершается РАНЬШЕ нашего `(get-proof)`
    и вывод НЕ ЗАПРАШИВАЕТСЯ ВООБЩЕ. Пруф-чекер получает пустую строку, шагов 0,
    и пруф-трек ворот становится ВАКУУМНЫМ — `make smtlib-proof-check` обязан
    покраснеть по правилу «ни одного разобранного шага» (класс #345).

    ЦЕННОСТЬ КЕЙСА: он доказывает, что ворота не могут быть зелёными, когда
    вывод не запрашивается. Без него «0 дыр» на пустом множестве выглядело бы
    как успех — ровно та ложь, против которой ворота построены.
    """
    patch("src/main.zig",
          # #539: якорь обновлён вместе с кодом — запрос вывода теперь пишет
          # `smt_eff` (файл + достроенный `(check-sat)`). Прежний якорь исчез, и
          # проверка честно сказала «якоря НЕ ПРИМЕНИМЫ» (класс #113).
          "            try writeWithoutExit(wq, smt_eff);",
          "            try wq.writeAll(smt);   // ЛОМАЕМ (#371 A)")
    return ("zig build && KERN_SMTLIB4_ONLY=QF_BV "
            "KERN_SMTLIB4_PROOF_TIMEOUT=120 make smtlib-proof-check")


def case_smtlib_proof_depth():
    """ДЕФЕКТ #371, причина (B): предел вложенности возвращён к 4096.

    ЛОМАЕМ: `MAX_SEXP_DEPTH` снова 4096 — состояние до правки. ИЗМЕРЕНО:
    официальный вывод Z3 на `QF_BV/20250812-Circt/add_three.4_bit.smt2` имеет
    глубину 4 606, поэтому он отвергается, и на всём UNSAT-множестве не
    остаётся ни одного разобранного шага. `make smtlib-proof-check` обязан
    покраснеть по правилу «вакуум пруф-трека».

    ⚠️ Почему правка именно такая, а не «уронить чекер»: она ВОЗВРАЩАЕТ ровно
    то состояние, из-за которого дефект и был найден. Если бы ворота остались
    зелёными, это значило бы, что они не измеряют глубину вообще.

    ЯКОРЬ ОБНОВЛЁН (#479): константа больше не одно число — она РАЗВЕДЕНА по
    цели (`isWasm() ? 4096 : 16384`). Кейс ломает NATIVE-ветвь до 4096, то есть
    воспроизводит состояние «до правки» именно там, где дефект наблюдался.
    Прежний анкер (`= 12288;`) перестал существовать, и гейт якорей
    (`canfail --check-anchors`) законно потребовал обновления — иначе кейс
    «ошибнулся» бы молча (дефект #113).
    """
    patch("src/verifier/proof_check.zig",
          "pub const MAX_SEXP_DEPTH: u32 = if (builtin.target.cpu.arch.isWasm()) 4096 else 16384;",
          "pub const MAX_SEXP_DEPTH: u32 = if (builtin.target.cpu.arch.isWasm()) 4096 else 4096;"
          "   // ЛОМАЕМ (#371 B / #479)")
    # ИЗМЕРЕНО (2026-12-17, шаг 1c): после перевода `prove` на DAG СТАРЫЙ
    # парсер (и его предел 4096) по умолчанию НЕ используется — кейс стал
    # ВАКУУМНЫМ. Предел принадлежит старому пути, который остаётся доступным
    # (`KERN_OLD_ENGINE=1`) и обязан быть звучивым; кейс проверяет ИМЕННО его.
    return ("zig build && KERN_OLD_ENGINE=1 KERN_SMTLIB4_ONLY=QF_BV "
            "KERN_SMTLIB4_PROOF_TIMEOUT=120 make smtlib-proof-check")


def case_smtlib_proof_partial_label():
    """ДЕФЕКТ #372/#371: метка `[PROOF VERIFIED]` при непроверенных шагах.

    ЛОМАЕМ: подтверждение печатается по ОДНОМУ признаку `proof_concludes_false`,
    без `checksPass()` и без `trusted_steps == 0`. Это ровно та ложь, из-за
    которой ворота получили правило #371: «метка подтверждения при
    ДОВЕРЕННЫХ > 0 — доказательство недействительно».

    ИСТОРИЯ (важно, чтобы не сделать кейс вакуумным в ТРЕТИЙ раз):
    * сначала он бил по `QF_AX/storeinv` (5 доверенных) — после #440/#445 там
      `trusted: 0`, снятие условия ничего не меняло (ИТОГ 224|1|0);
    * затем по `QF_BV/add_three.4_bit` — #743–#750 довели его до `trusted: 0`;
    * ИЗМЕРЕНО 2026-12-08: `add_three.4_bit` НЕ укладывается в лимит ПО ВРЕМЕНИ
      (в режиме `prove` дошёл до таймаута 300 с при RSS всего 503 МБ — память тут
      ни при чём), а `add_three.8_bit` имеет `checksPass() == false`
      (посылок 0/424), поэтому ЦЕЛЬ патча «снять `trusted_steps == 0`» не
      достигалась НИ РАЗУ: ветка не печаталась, ворота зеленели, кейс молчал.
    Поэтому теперь ломается САМО условие печати (достижимо: `proof_concludes_false`
    истинно), а стенд сужен до одного 8-битного файла (`tools/bench_min.py`):
    он даёт 18998 доверенных шагов за 38–61 с (ИЗМЕРЕНО), без OOM-соседа.

    ИЗМЕРЕНО (проверено до коммита): с этой поломкой `kernc prove` печатает
    `[PROOF VERIFIED] steps: 21916 | ... | trusted: 18998 | holes: 0`, а ворота
    отвечают `[FAIL] QF_BV/add_three.8_bit.smt2: [PROOF VERIFIED] при
    ДОВЕРЕННЫХ 18998` (rc=1, класс #371).

    ПОЧЕМУ КОМАНДА ИМЕННО ТАКАЯ (fail-closed). Харнесс считает успехом ЛЮБОЙ
    `rc != 0` (`verdict()`), поэтому упавший починкой шаг («банк недоступен»,
    `rc=2`) зачёл бы кейс как «цель покраснела» — то есть вернул бы ту же
    вакуумность с другой стороны. Если стенд собрать НЕ удалось, кейс обязан
    вернуть `rc=0` и быть объявленным ВАКУУМНЫМ ГРОМКО, а не засчитанным.
    """
    patch("src/main.zig",
          "                if (pv.checksPass() and pv.proof_concludes_false and pv.trusted_steps == 0) {",
          "                if (pv.proof_concludes_false) {   // ЛОМАЕМ (#372/#371)")
    return ("zig build && B=$(mktemp -d) && "
            "if python3 tools/bench_min.py QF_BV add_three.8_bit.smt2 -o \"$B\"; then "
            "KERN_SMTLIB4_ONLY=QF_BV "
            "python3 tools/smtlib_proof_check.py --dir \"$B\"; "
            "else echo '[SKIP] стенд не собран — кейс НЕ проверен (не зачитывать)'; fi")



def case_smtlib_read_limit():
    """ДЕФЕКТ #373: лимит чтения задачи снова 1 МБ -> задача выпадает из замера.

    ЛОМАЕМ: `READ_LIMIT` возвращается к `1 << 20`. ИЗМЕРЕНО: официальные задачи
    `QF_LIA/20231117-c_inference` весят 1 636 928 и 1 682 698 байт, поэтому они
    не читаются, и `kernc smtlib` печатает «файлов всего 0» на НЕПУСТОМ
    каталоге. `make smtlib-proof-check` обязан покраснеть: либо по строке
    «не прочитано», либо по правилу анти-вакуума (класс #345/#373).

    ЦЕННОСТЬ КЕЙСА: он доказывает, что официальная задача не может тихо
    выпасть из замера. Без него «0 расхождений» на банке, которого не было,
    выглядело бы как успех.
    """
    patch("src/main.zig",
          "        const READ_LIMIT: usize = 1 << 26; // 64 МБ: с запасом на официальные файлы",
          "        const READ_LIMIT: usize = 1 << 20;   // ЛОМАЕМ (#373)")
    return ("zig build && KERN_SMTLIB4_ONLY=QF_LIA_heavy "
            "KERN_SMTLIB_TIMEOUT_MS=2000 make smtlib-proof-check")


def case_svcomp_witness_drop():
    """SV-COMP SABOTAGE: найденный свидетель больше НЕ засчитывается.

    ЛОМАЕМ: в `check_task` условие `if hit:` заменяется на `if False:` — то
    есть сигнал свойства, ПОДТВЕРЖДЁННЫЙ запуском, отбрасывается. Тогда каждая
    официальная `UNSAFE`-задача остаётся без подтверждённого свидетеля, и
    `make svcomp-witness-check` обязан покраснеть по правилу ЛОЖНОГО ДОПУСКА:
    вердикт `UNSAFE` без свидетеля в SV-COMP не засчитывается.

    ЦЕННОСТЬ КЕЙСА: он доказывает, что ворота не могут быть зелёными, когда
    подтверждение свидетеля теряется. Без него «0 нарушений» печаталось бы даже
    тогда, когда ни один свидетель не зачтён.
    """
    patch("tools/svcomp_witness_check.py",
          "            if hit:\n                res[\"signal\"] = True",
          "            if False:   # ЛОМАЕМ: свидетель не засчитывается\n"
          "                res[\"signal\"] = True")
    return "make svcomp-witness-check"


def case_native_zig_ast_drop():
    """НАТИВНЫЙ ФРОНТЕНД SABOTAGE: обязательство переполнения у обычного `+` снято.

    ЛОМАЕМ: условие создания обязательства переполнения для знаковых `+ - *`
    становится ложным. Тогда `addBad` (незащищённое `a + b`) перестаёт быть
    НАРУШЕННЫМ и выглядит ДОКАЗАННЫМ, а `make native-zig-ast-check` обязан
    покраснеть: ожидаемый `[FAIL] КОНТРАКТ НАРУШЕН addBad` не появляется.

    ЦЕННОСТЬ КЕЙСА: он доказывает, что ворота не могут быть зелёными, когда
    нативный фронтенд перестал замечать переполнение.
    """
    patch("src/verifier/zig_ast_verify.zig",
          "    if (arith and plain and t.signed) {",
          "    if (arith and false and t.signed) {   // ЛОМАЕМ: обязательство снято")
    return "zig build && bash tools/native_zig_ast_check.sh"


def case_cli_help_parity():
    """СПРАВКА CLI SABOTAGE: команда `verify-zig` вырезана из текста справки.

    ЛОМАЕМ: в константе `USAGE` (src/main.zig) строка описания `verify-zig`
    переименована, а сама команда в диспетчере ОСТАЁТСЯ. Тогда `kernc verify-zig`
    продолжает работать, но из `kernc --help` узнать о ней нельзя — ровно тот
    дефект #399, ради которого гейт и заведён.

    ЦЕННОСТЬ КЕЙСА: он доказывает, что `cli-help-parity-check` не может быть
    зелёным, когда справка перестала называть реализованную команду. Без этой
    ветви гейт проходил бы на любой справке, включая пустую.
    """
    patch("src/main.zig",
          "\\\\  verify-zig <file.zig>                           контракты из .zig",
          "\\\\  XXX-cut-from-help <file.zig>                    контракты из .zig")
    return "make cli-help-parity-check"


def case_zig_guard():
    """ЗАЩИТА ОТ НЕВЕРНОГО КОМПИЛЯТОРА: отказ обязан быть НАЗВАННЫМ (#392).

    ЛОМАЕМ: убираем `zig-guard` из зависимостей `build:`. Тогда при
    pip-`ziglang` 0.13.0 в PATH `make build` снова падает ошибкой ВНУТРИ
    нашего `build.zig` («no field named 'root_module'») — то есть сообщение
    обвиняет НАШ код вместо неверного компилятора. `make zig-guard-check`
    обязан покраснеть: он требует строку `[ОТКАЗ]` и ЗАПРЕЩАЕТ `no field named`.

    ЦЕННОСТЬ КЕЙСА: он доказывает, что ворота чувствительны именно к
    НАЗВАННОСТИ отказа, а не к «любой ошибке сборки». Именно поэтому
    проверка двусторонняя: «сборка упала» — это ещё не отказ с именем.
    """
    patch("Makefile", "\nbuild: zig-guard\n", "\nbuild:\n")
    return "make zig-guard-check"


def case_foreign_verdicts():
    """ЧУЖОЙ ДЕФЕКТ БЕЗ ВОСПРОИЗВЕДЕНИЯ: незащищённое ядро объявлено безопасным.

    ЛОМАЕМ: подменяем `requires` в `lcm_numerator.c` на ГАРДИРОВАННУЮ версию
    (`b >= 1` и границы 46340). Тогда `a * b` перестаёт переполняться, вердикт
    становится ДОКАЗАНО — и `make foreign-verdicts-check` обязан покраснеть: он
    требует `[FAIL] lcm_numerator` с контрпримером.

    ЦЕННОСТЬ КЕЙСА: он доказывает, что ворота чувствительны к КЛАССУ вердикта,
    а не к «любому выводу инструмента». Именно поэтому рядом с незащищённым
    ядром в воротах стоит гардированный близнец: если доказаны ОБА, значит
    опровержение выше ничего не доказывало.
    """
    patch("docs/evidence/example_why_kern/lcm_numerator.c",
          "// @kern:requires a >= 0 and b >= 0\n",
          "// @kern:requires a >= 0 and b >= 1 and a <= 46340 and b <= 46340\n")
    return "bash tools/foreign_verdicts_check.sh"


def case_native_theories_file_drop():
    """НАТИВНЫЕ ТЕОРИИ SABOTAGE: вердикт решателя больше не различается.

    ЛОМАЕМ: в `theory_cli.zig` результат решателя перестаёт влиять на вердикт
    (`if (ok.?)` -> `if (true)`). Тогда `arrays oob` (выход за границы
    ДОСТИЖИМ) перестаёт быть ОПРОВЕРГНУТЫМ, рискованная спецификация даёт
    rc=0, и `make native-theories-file-check` обязан покраснеть.

    ЦЕННОСТЬ КЕЙСА: он доказывает, что ворота не могут быть зелёными, когда
    нативные теории перестали замечать риск.
    """
    # ⚠️ ПРАВКА ОБЯЗАНА КОМПИЛИРОВАТЬСЯ. Первая версия кейса подменяла
    # `if (ok.?)` на `if (true)` — и переменная `ok` становилась неиспользуемой,
    # то есть цель краснела из-за ПАДЕНИЯ СБОРКИ, а не из-за ворот. Харнесс это
    # ПОКАЗАЛ («ВАКУМНЫХ 1»), и кейс исправлен: `ok != null` использует значение,
    # но стирает различие sat/unsat — вердикт решателя перестаёт влиять.
    patch("src/verifier/theory_cli.zig",
          "        if (ok.?) {",
          "        if (ok != null) {   // ЛОМАЕМ: sat и unsat больше не различаются")
    return "zig build && bash tools/native_theories_file_check.sh"


def case_mbpp_xray_blindspot():
    """MBPP+ SABOTAGE: обвинение в делении на ноль больше не выдаётся.

    ЛОМАЕМ: в `_crash_collect` условие выдачи обвинения становится ложным.
    Тогда `--xray` перестаёт находить `ZeroDivisionError` в решениях,
    прошедших весь MBPP+, число подтверждённых слепых пятен падает с 3 до 0,
    и `make mbpp-xray-check` обязан покраснеть по правилу НЕДОБОРА/ВАКУУМА.

    ЦЕННОСТЬ КЕЙСА: он доказывает, что ворота не могут быть зелёными, когда
    детектор ослеп на настоящих находках.
    """
    # ⚠️ ПЕРВАЯ ВЕРСИЯ КЕЙСА БЫЛА ВАКУУМНОЙ, и харнесс это показал: она гасила
    # только НОВЫЙ путь `_crash_collect` (ветки присваивания), тогда как
    # ДУБЛИРОВАННАЯ логика в ветках `ast.If` продолжала обвинять — цель
    # оставалась зелёной. Теперь гасится САМ ПРЕДИКАТ возможности нуля, то есть
    # ЛЮБОЕ обвинение в делении на ноль: тогда подтверждённых слепых пятен
    # становится 0 и ворота обязаны покраснеть по правилу ВАКУУМА.
    patch("tools/kern_contracts.py",
          'def _could_be_zero(div_smt: str) -> bool:',
          'def _could_be_zero(div_smt: str) -> bool:\n    return False   # ЛОМАЕМ: ни один делитель не может быть нулём')
    return "make mbpp-xray-check"


def case_localize_core():
    """UNSAT-core. ЛОМАЕМ: конфликт не распознаётся."""
    patch("src/verifier/unsat_core.zig",
          '        if (std.mem.startsWith(u8, stdout, "unsat")) {\n            is_conflict = true;',
          '        if (std.mem.startsWith(u8, stdout, "unsat")) {\n            is_conflict = false; // ЛОМАЕМ: конфликт не распознан')
    return "make localize"


def case_sim_invariant():
    """Симуляция (I2: целый образ читается). ЛОМАЕМ: чтение отдаёт НЕ тот срез.

    ⚠️ Урок: одиночная подмена среза НЕ ломает инвариант — её ловит
    проверка целостности (`PayloadTampered`), и sim корректно считает это
    ошибкой чтения, а не ложным допуском. Чтобы нарушить I2, нужно
    ОДНОВРЕМЕННО отключить проверку целостности И подменить срез.
    """
    patch("src/core/kernfs_router.zig",
          "        var got: [32]u8 = undefined;\n        self.hash_algo.hash(sl, &got);\n        // КОНСТАНТНО-ВРЕМЕННАЯ СВЕРКА (УЛУЧШЕНИЕ №5, FIPS 140-3): обычный\n        // `mem.eql` выдаёт число совпавших байт по времени сравнения.\n        if (!std.crypto.timing_safe.eql([32]u8, got, obj.digest))\n            return KernFsError.PayloadTampered;",
          "        // ЛОМАЕМ: проверка целостности отключена")
    patch("src/core/kernfs_router.zig",
          "        const sl = self.payload_region[@intCast(obj.payload_offset)..@intCast(end)];",
          "        const sl = self.payload_region[0..@min(@as(usize, @intCast(end)), self.payload_region.len)]; // ЛОМАЕМ: не тот срез")
    return "zig build sim-seeds"


def case_proof_check():
    """Независимый proof-checker (Python). ЛОМАЕМ: баланс скобок всегда «ок».

    ⚠️ `make proof-check` запускает `tools/proof_checker.py` — независимый
    чекер на Python, а НЕ Zig-тесты. Первая попытка правила
    `src/verifier/proof_check.zig` и вообще не влияла на цель.
    """
    patch("tools/proof_checker.py",
          "def balanced(s: str) -> bool:",
          "def balanced(s: str) -> bool:\n    return False  # ЛОМАЕМ: баланс всегда «нарушен»\n\n\ndef balanced_orig(s: str) -> bool:")
    return "make proof-check"


def case_verify_cli():
    """CLI `verify`. ЛОМАЕМ: Merkle-корень всегда «не совпал».

    Тогда `kernc check-integrity` на ВАЛИДНОМ образе вернёт ошибку ->
    цель `make verify` обязана покраснеть.
    """
    patch("src/core/kimg_reader.zig",
          "        if (!std.crypto.timing_safe.eql([32]u8, root, h.root_digest)) {\n            cov.hit(.merkle_mismatch);\n            return KimgError.MerkleRootMismatch;\n        }\n        cov.hit(.merkle_ok);",
          "        cov.hit(.merkle_mismatch);\n        return KimgError.MerkleRootMismatch; // ЛОМАЕМ: всегда несовпадение")
    return "make verify"


def case_prove_cli():
    """CLI `prove`. ЛОМАЕМ: SMT-мост всегда сообщает ToolError."""
    patch("src/verifier/z3_bridge.zig",
          "    pub fn executeQuery(self: *Z3Bridge, smt_script: []const u8) SmtResponse {",
          "    pub fn executeQuery(self: *Z3Bridge, smt_script: []const u8) SmtResponse {\n        if (true) return .{ .status = .ToolError }; // ЛОМАЕМ: решатель «недоступен»")
    return "make prove"


def case_registry_fuse():
    """Реестр (K5). ЛОМАЕМ: добавляем НЕКЛАССИФИЦИРОВАННУЮ цель.

    Предохранитель обязан это заметить и вернуть ненулевой код.
    """
    p = ROOT / "Makefile"
    touch("Makefile")
    s = p.read_text(encoding="utf-8")
    marker = "registry:\n"
    if marker not in s:
        raise RuntimeError("цель registry не найдена в Makefile")
    s = s.replace(marker, "canfail-probe-unclassified-target:\n\t@true\n\n" + marker, 1)
    p.write_text(s, encoding="utf-8")
    return "make registry"


def case_registry_dup_numbers():
    """Реестр (K5b). ЛОМАЕМ: дублируем НОМЕР дефекта в таблице.

    Дефект #88: при добавлении записи я создал дубликат #83 (номер был занят).
    Предохранитель обязан поймать повтор и вернуть ненулевой код.
    """
    p = ROOT / "docs" / "CAPABILITY_STATUS.md"
    touch("docs/CAPABILITY_STATUS.md")
    s = p.read_text(encoding="utf-8")
    import re as _re
    m = _re.search(r"^\| \*\*(\d+)\*\*", s, _re.M)
    if not m:
        raise RuntimeError("в таблице дефектов нет ни одной строки")
    n = m.group(1)
    # Вторую по счёту строку делаем дубликатом первой.
    idxs = [mm.start() for mm in _re.finditer(r"^\| \*\*\d+\*\*", s, _re.M)]
    if len(idxs) < 2:
        raise RuntimeError("нужно минимум 2 строки дефектов")
    j = idxs[1]
    s = s[:j] + f"| **{n}** |" + s[j + len(f"| **{m.group(1)}** |"):]
    p.write_text(s, encoding="utf-8")
    return "make registry"


def case_evidence_guard():
    """Предохранитель #88. ЛОМАЕМ: правим FAULTABLE-файл ПОСЛЕ снимка.

    Сверка обязана заметить внешнюю правку и вернуть НЕНУЛЕВОЙ код. Без этого
    свидетельства, снятые при пропатченных исходниках, выглядели бы валидными.

    🔴 ДЕФЕКТ #173d: после введения «снимок пишется ОДИН раз» (защита от
    перезаписи базиса посреди прогона) старый `/tmp/guard_probe.json` от
    предыдущего запуска делал `--snapshot` красным по ЛОЖНОЙ причине: кейс
    «доказывал» падение сторожа, хотя падал сам снимок. Теперь базис кейса
    всегда свежий: `rm -f` + `--force`, и проверяется ИМЕННО реакция на правку.
    """
    touch("README.md")
    return ("rm -f /tmp/guard_probe.json && "
            "python3 tools/evidence_guard.py --snapshot /tmp/guard_probe.json --force && "
            "sed -i '1s/^/ /' README.md && "
            "python3 tools/evidence_guard.py --verify /tmp/guard_probe.json")


def case_ecosystem():
    """Внешние каталоги MCP. ЛОМАЕМ: выкидываем инструмент из server.json.

    Манифест перестаёт совпадать с `tools/list`, и `make ecosystem-check`
    обязан это заметить: иначе каталоги (m8ven/Smithery) снова увидят
    «tool surface unread», а мы — не узнаем.
    """
    touch("server.json")
    p = ROOT / "server.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["tools"] = d["tools"][:-1]
    write_atomic(p, (json.dumps(d, ensure_ascii=False, indent=2) + "\n").encode())
    return "make ecosystem-check"


def case_scorecard():
    """Траст-карточка. ЛОМАЕМ: подменяем ОПУБЛИКОВАННЫЙ scorecard.json.

    Гейт обязан заметить, что карточка на сайте разошлась с пересчётом
    (класс дефекта #82: опубликованные числа устарели).
    """
    import json as _json
    touch("docs/evidence/scorecard.json")
    p = ROOT / "docs" / "evidence" / "scorecard.json"
    d = _json.loads(p.read_text(encoding="utf-8"))
    d["score"] = 41
    d["grade"] = "D"
    write_atomic(p, (_json.dumps(d, ensure_ascii=False, indent=2) + "\n").encode())
    return "make scorecard-check"


def case_c_abi_null():
    """Хардкор-аудит C-ABI. ЛОМАЕМ: убираем NULL-защиту в `kern_kimg_valid`.

    C-тест передаёт NULL при len=200. Без проверки это SIGSEGV -> ненулевой код.
    """
    patch("src/capi.zig",
          "    if (isNull(img) or len < 128) return 0;",
          "    if (len < 128) return 0; // ЛОМАЕМ: NULL-защита убрана")
    return "make c-abi-test"


def case_c_abi_hash():
    """Хардкор-аудит C-ABI. ЛОМАЕМ: хэшируем только ПЕРВЫЙ байт входа.

    Тест потоков сверяет результат с КОНСТАНТОЙ (независимый BLAKE3),
    поэтому такой мутант обязан упасть.
    """
    patch("src/capi.zig",
          "    a.hash(data[0..len], &out);",
          "    a.hash(data[0..@min(len, 1)], &out); // ЛОМАЕМ: не весь вход")
    return "make c-abi-threads"


def case_semantic_gap():
    """Эшелон 4 (Lean). ЛОМАЕМ: добавляем `sorry` в KernSemanticGap.lean."""
    p = ROOT / "formal" / "KernSemanticGap.lean"
    touch("formal/KernSemanticGap.lean")
    with p.open("a", encoding="utf-8") as f:
        f.write("\ntheorem CANFAIL_GAP_PROBE : True := by sorry\n")
    return "make semantic-gap"


def case_test_pool_target():
    """Цель `test-pool`. ЛОМАЕМ: тот же лимит пула, но проверяем ИМЕННО
    эту цель (у неё свой фильтр прогона)."""
    patch("src/verifier/z3_bridge.zig",
          "    pub fn acquire(self: *SolverPool) void {\n        self.sem.waitUncancelable(compat.io());",
          "    pub fn acquire(self: *SolverPool) void {\n        // ЛОМАЕМ: лимит не соблюдается")
    return "zig build test-pool"


def case_test_align_target():
    """Цель `test-align`. ЛОМАЕМ: инвариант выравнивания."""
    patch("src/tests/alignment_stress.zig",
          "pub fn isStrictlyAligned(h: kimg.KimgHeader) bool {\n    return h.object_table_offset % 8 == 0 and h.data_payload_offset % 8 == 0;\n}",
          "pub fn isStrictlyAligned(h: kimg.KimgHeader) bool {\n    _ = h;\n    return true; // ЛОМАЕМ")
    return "zig build test-align"


def case_test_fault_target():
    """Цель `test-fault` (SIGBUS). ЛОМАЕМ: обработчик не регистрируется."""
    patch("src/core/sigbus_guard.zig",
          "    posix.sigaction(posix.SIG.BUS, &act, null);\n    posix.sigaction(posix.SIG.SEGV, &act, null);",
          "    _ = act; // ЛОМАЕМ: обработчики не установлены")
    return "zig build test-fault"


def case_coverage_counter():
    """Покрытие решений. ЛОМАЕМ: счётчик НЕ инкрементируется."""
    patch("src/cov.zig",
          "pub inline fn hit(s: Site) void {\n    counters[@intFromEnum(s)] += 1;\n}",
          "pub inline fn hit(s: Site) void {\n    _ = s; // ЛОМАЕМ: счётчик не растёт\n}")
    return "make coverage"


def case_test_next():
    """KERN-Next. ЛОМАЕМ: `status()` всегда возвращает `tested` (T)."""
    patch("src/next/truth.zig",
          "        if (self.p and !self.n) return .tested; // T",
          "        return .tested; // ЛОМАЕМ: всегда T")
    return "zig build test-next"


def case_deal_contracts():
    """Design-by-Contract. ЛОМАЕМ: подменяем ОЖИДАНИЕ вердикта.

    ⚠️ Первая попытка правила декоратор `@deal.post` — но скрипт выносит
    вердикт по ЗАРАНЕЕ СОБРАННОЙ SMT-строке, а не по декоратору. Правильная
    мишень — ожидание в таблице CASES.
    """
    patch("tools/deal_contracts.py",
          '        "(assert (not (> (* x 2) 100)))(check-sat)",\n        "sat",  # контрпример существует',
          '        "(assert (not (> (* x 2) 100)))(check-sat)",\n        "unsat",  # ЛОМАЕМ: неверное ожидание')
    return "make deal"


def case_os_stress():
    """Ресурсы ОС. ЛОМАЕМ: лимит вывода решателя снят (нет аккуратного отказа).

    ⚠️ Первая попытка искала `readToEndAlloc` — в 0.17 функция называется
    `compat.fileReadToEndAlloc` с лимитом 4 МБ.
    """
    patch("src/verifier/z3_bridge.zig",
          "compat.fileReadToEndAlloc(sout, self.allocator, self.max_stdout)",
          "compat.fileReadToEndAlloc(sout, self.allocator, 1024 * 1024 * 1024) // ЛОМАЕМ: лимит снят")
    return "make os-stress"


def case_flood():
    """Флуд запросов. ЛОМАЕМ: детектор паник всегда «чисто».

    ⚠️ Замечание: сделать CLI реально паникующим нельзя — это сломает
    ВСЕ остальные цели. Поэтому проверяем, что детектор паник СВЯЗАН с
    кодом возврата: если он сообщает о паниках, цель обязана покраснеть.
    """
    patch("tools/os_signal_flood.py",
          "    bad = len(real_panics)",
          "    bad = len(real_panics) + 1  # ЛОМАЕМ: якобы найдена паника")
    return "make flood"


def case_bench_target():
    """Цель `bench` (kern_bench). ЛОМАЕМ: Врата открываются по тайм-ауту."""
    patch("src/verifier/admission_gate.zig",
          "                cov.hit(.gate_unknown_timeout);\n                eq2 = .N; // тайм-аут не является опровержением",
          "                cov.hit(.gate_unknown_timeout);\n                eq2 = .T; e_val = 1; // ЛОМАЕМ")
    return "zig build bench-kern"


def case_stress_target():
    """Цель `stress`. ЛОМАЕМ: нарушение закона Белнапа в stress_real."""
    patch("src/core/eq2.zig",
          "pub fn joinK(a: Eq2, b: Eq2) Eq2 {",
          "pub fn joinK(a: Eq2, b: Eq2) Eq2 {\n    _ = a;\n    return b; // ЛОМАЕМ: перезапись вместо join")
    return "zig build bench-stress-real"


def case_theories_target():
    """Цель `theories` (мета: 5 теорий). ЛОМАЕМ: CHC-теорию."""
    patch("src/verifier/chc.zig",
          "        return bridge.executeStatus(q);\n    }\n};\n\n// =========================================================================\n// ТЕСТЫ",
          "        _ = bridge.executeStatus(q);\n        return .Sat; // ЛОМАЕМ\n    }\n};\n\n// =========================================================================\n// ТЕСТЫ")
    return "make theories"


def case_audit_target():
    """Цель `audit` (CLI `kernc audit`). ЛОМАЕМ: запрос разрыва санитайзера.

    ⚠️ Первая попытка правила `buildContainsQuery` — а `kernc audit`
    использует `buildSanitizerGapQuery`. Мишень исправлена.
    """
    patch("src/verifier/string_theory.zig",
          'const c1 = try std.fmt.allocPrint(self.allocator, "(str.contains p \\"{s}\\")", .{danger});',
          'const c1 = try std.fmt.allocPrint(self.allocator, "(str.contains p \\"ZZZ\\")", .{danger}); // ЛОМАЕМ')
    return "make audit"


def case_smt_stress_target():
    """Цель `smt-stress`. ЛОМАЕМ: подменяем ОЖИДАНИЕ в его таблице CASES.

    ⚠️ Две неверные попытки: (1) паттерн NRA с двойным бэкслешем;
    (2) `nra_quant.zig` — но `smt_stress.zig` имеет СВОЮ таблицу CASES
    с инлайн-SMT и движок NRA не использует. Правильная мишень — ожидание.
    """
    patch("src/smt_stress.zig",
          '.{ .name = "NIA: x*x >= 0", .expect = .proved,',
          '.{ .name = "NIA: x*x >= 0", .expect = .refuted, // ЛОМАЕМ: неверное ожидание')
    return "make smt-stress"


def case_memcheck_ubsafe():
    """Цели `memcheck`/`ubsafe`. ЛОМАЕМ: утечка памяти в ядре.

    Оба режима (Debug-GPA и ReleaseSafe) обязаны это заметить.
    """
    patch("src/core/kimg_writer.zig",
          "    pub fn deinit(self: *Builder) void {",
          "    pub fn deinit(self: *Builder) void {\n        return; // ЛОМАЕМ: ресурсы не освобождаются")
    return "make memcheck"


def case_fd_check():
    """Ресурсы ОС (FD). ЛОМАЕМ: дескриптор stdin решателя не закрывается."""
    patch("src/verifier/z3_bridge.zig",
          "            sin.close(io);",
          "            _ = io; // ЛОМАЕМ: дескриптор не закрыт")
    return "make fd-check"


def case_ubsafe():
    """ReleaseSafe (детектор UB). ЛОМАЕМ: безопасную арифметику -> обычную.

    В ReleaseSafe переполнение знакового целого — паника. Значит проверка
    границ обязана это поймать.
    """
    patch("src/core/kimg_reader.zig",
          "        const t_end = std.math.add(u64, h.object_table_offset,\n                                  h.object_table_size) catch\n            return KimgError.OutOfBoundsOffset;",
          "        const t_end = h.object_table_offset + h.object_table_size; // ЛОМАЕМ: без проверки")
    return "make ubsafe"


def case_mutate():
    """Мутационное тестирование. ЛОМАЕМ: мутатор объявляет мутанта убитым.

    Тогда выживших не будет -> mutation score 100% -> цель останется
    зелёной, хотя мутантов никто не проверял. Проверяем, что цель
    СВЯЗАНА с реальным результатом: подменяем вердикт на «выжил».
    """
    # ⚠️ Замечание: подмена вердикта на «выжил» заставляет мутатор гонять
    # ВСЕ 40 мутантов (13+ минут) — для харнесса это слишком долго. Ломаем
    # САМ ЗАПУСК: скрипт обязан упасть быстро, и цель тоже.
    patch("tools/mutate_zig.py",
          "def tree_hash(root):",
          "def tree_hash(root):\n    raise RuntimeError('ЛОМАЕМ: мутатор сломан')")
    return "make mutate"


def case_fuzz_1m():
    """Фаззинг AST. ЛОМАЕМ: паника в парсере.

    ДЕФЕКТ #44: `fuzz_ast.zig` печатал «ПАНИК/SIGSEGV: 0» ЛИТЕРАЛОМ, а не
    измеренным значением. Единственный способ цели упасть — реальный крах
    процесса, что и проверяем.
    """
    patch("src/next/parser.zig",
          "pub fn parse(allocator: std.mem.Allocator, source: []const u8) !ParseResult {",
          "pub fn parse(allocator: std.mem.Allocator, source: []const u8) !ParseResult {\n    if (source.len > 0) @panic(\"ЛОМАЕМ: паника в парсере\");")
    return "zig build bench-fuzz-ast"


def case_cert():
    """Пакет квалификации. ЛОМАЕМ: обнуляем файл матрицы трассируемости.

    ДЕФЕКТ #43: цель `cert` использовала `@grep -c`, где `@` ГЛУШИТ ошибку —
    при отсутствии файла цель оставалась зелёной.

    ⚠️ ДЕФЕКТ #46: сначала кейс делал `unlink()` — и удаление файла попало
    в КОММИТ (харнесс не проверял отсутствие). Теперь файл ОБНУЛЯЕТСЯ:
    `test -s` падает (цель краснеет), а `git checkout` восстанавливает.
    """
    p = ROOT / "formal" / "certification" / "TRACEABILITY_MATRIX.md"
    touch("formal/certification/TRACEABILITY_MATRIX.md")
    if not p.exists():
        return None
    p.write_text("", encoding="utf-8")
    return "make cert"


def case_attest_key():
    """Ключ владельца. ЛОМАЕМ: указываем несуществующий путь к ключу.

    Цель обязана упасть (у неё есть `test -f ... || exit 1`).
    """
    patch("Makefile",
          "@test -f $(HOME)/kern_owner_private.pem || { echo \"[!] нет $(HOME)/kern_owner_private.pem\"; exit 1; }",
          "@test -f /nonexistent/kern_owner_private.pem || { echo \"[!] нет ключа\"; exit 1; }")
    return "make attest-key"


def case_audit_manifest():
    """Аттестационный манифест. ЛОМАЕМ: эталонный образ становится битым.

    ДЕФЕКТ #45: скрипт печатал FAIL, но ВСЕГДА выходил с 0. Теперь
    считает провалы и возвращает 1.
    """
    p = ROOT / "tests" / "fixtures" / "valid_v1_3.kimg"
    touch("tests/fixtures/valid_v1_3.kimg")
    b = bytearray(p.read_bytes())
    # ДЕФЕКТ #351 (найдено САМОПРИМЕНЕНИЕМ `--xray tools/`): индекс
    # `b[len(b) // 2]` при ПУСТОМ `b` — реальный выход за границы, и анализатор
    # честно это показывал (`kern_len_b = 0`). Guard делает намерение явным:
    # пустой эталонный образ — это НЕ «нечего ломать», а НЕВАЛИДНЫЙ кейс,
    # поэтому честная ошибка вместо тихого `b[0] ^= 0xFF` по пустому файлу.
    if not b:
        raise RuntimeError(
            "tests/fixtures/valid_v1_3.kimg пуст — кейс невалиден "
            "(нечего портить), проверьте фикстуру")
    b[len(b) // 2] ^= 0xFF  # портим 1 байт в середине
    p.write_bytes(bytes(b))
    return "make audit-manifest"


def case_chc_bench():
    """Цель `chc-bench`. ЛОМАЕМ: неверное ожидание в таблице CASES.

    ДЕФЕКТ #47: «X/Y совпало» печаталось, но код возврата не менялся.
    """
    patch("src/chc_bench.zig",
          '.{ .name = "countdown: x:=10; while(x>0) x-- => x<=0", .init = "(= x 10)", .guard = "(> x 0)", .step = "(- x 1)", .post = "(<= x 0)", .expect = .Sat },',
          '.{ .name = "countdown: x:=10; while(x>0) x-- => x<=0", .init = "(= x 10)", .guard = "(> x 0)", .step = "(- x 1)", .post = "(<= x 0)", .expect = .Unsat }, // ЛОМАЕМ')
    return "make chc-bench"


def case_probe():
    """Цель `probe`. ЛОМАЕМ: дайджест становится НЕдетерминированным.

    K2: цель была MEASURE (печатала дайджест). Теперь проверяется
    детерминизм: два прогона обязаны дать один SHA-256.
    """
    patch("src/semantic_probe.zig",
          "    std.debug.print(\"SEMANTIC_DIGEST={s}\\n\", .{hex});",
          "    std.debug.print(\"SEMANTIC_DIGEST={s}{d}\\n\", .{ hex, @as(u8, @truncate(@as(u64, @intCast(std.time.nanoTimestamp())))) }); // ЛОМАЕМ: недетерминизм")
    return "make probe"


def case_portable_bench():
    """Цель `portable-bench`. ЛОМАЕМ: `acc` становится вырожденным (0).

    K2: цель была MEASURE (печатала времена). Теперь она проверяет
    СЕМАНТИЧЕСКУЮ ЭКВИВАЛЕНТНОСТЬ компиляторов (root0/acc) — и вырожденный
    `acc` обязан её уронить (иначе загрузки выброшены оптимизатором).
    """
    patch("bench/portable_merkle.zig",
          "        acc +%= buf[off + 32];",
          "        // ЛОМАЕМ: загрузка выброшена — acc вырожден")
    return "make portable-bench"


def case_model_verify_spurious():
    """Проверка SAT-модели (пункт 2 плана v2.5). ЛОМАЕМ: ЛЮБАЯ модель верна.

    Если falsifiable-тест «ЛОЖНЫЙ ассерт -> spurious» исчезнет, фальшивый
    контрпример снова дойдёт до пользователя: KERN предъявит значения, которые
    контракт НЕ нарушают, и человек пойдёт «чинить» корректный код. Тест
    `MODEL CHECK: ЛОЖНЫЙ ассерт -> spurious` обязан покраснеть.
    """
    patch(
        "src/verifier/model_extract.zig",
        "        if (!truth) return .{ .spurious = .{ .index = checked, .term = term } };",
        "        if (!truth) return .{ .ok = checked }; // ЛОМАЕМ: ложный ассерт верен",
    )
    return "make test"



def case_float_nan_check():
    """ПУНКТ 22. ЛОМАЕМ: доверенный шаг выдаём за проверенный ->
    цель обязана покраснеть (требует trusted: 0)."""
    patch(
        "src/verifier/proof_check.zig",
        "        saw_remaining = true;",
        "        saw_remaining = false;  # ЛОМАЕМ: доверенный шаг за проверенный",
    )
    return "make float-nan-check"


def case_string_contracts_check():
    """ПУНКТ 23. ЛОМАЕМ: то же правило резолюции -> цель краснеет."""
    patch(
        "src/verifier/proof_check.zig",
        "        saw_remaining = true;",
        "        saw_remaining = false;  # ЛОМАЕМ: доверенный шаг за проверенный",
    )
    return "make string-contracts-check"


def case_polyglot7_check():
    """ЭШЕЛОН 5, ПУНКТ 25. ЛОМАЕМ: TS/JS/Go-функции перестают разбираться (тип
    `int32` выпадает из таблицы диапазонов) -> цели `polyglot-7-check` обязана
    покраснеть."""
    patch(
        "tools/kern_contracts.py",
        '    "int32": (-2**31, 2**31 - 1), "uint32": (0, 2**32 - 1),',
        '    "int32XX": (-2**31, 2**31 - 1), "uint32": (0, 2**32 - 1),',
    )
    return "make polyglot-7-check"


def case_double_spend_check():
    """ПУНКТ 28. ЛОМАЕМ: сообщение `[FAIL] ... REFUTED` превращаем в `[INFO]` ->
    гонка двойного списания перестаёт быть видимой -> цель обязана покраснеть."""
    patch(
        "tools/kern_contracts.py",
        "                    print(f\"  [FAIL] {fn.name}: {kind} REFUTED — {first_fail}\")",
        "                    print(f\"  [INFO] {fn.name}: {kind} REFUTED — {first_fail}\")",
    )
    return "make double-spend-check"


def case_ffi_bridge_check():
    """ПУНКТ 29. ЛОМАЕМ: `_prove_checked` объявляет SAT как UNSAT -> усечение
    в i32/u32 перестаёт ловиться -> цель обязана покраснеть.

    ИЗМЕРЕНО (6-й вакуумный кейс): первый патч бил в `_smt_verdict`, а пресеты
    идут через `_prove_checked` — цель оставалась зелёной. Якорь —
    `return ("sat", ce, None)` (уникален для `_prove_checked`)."""
    patch(
        "tools/kern_contracts.py",
        '        return ("sat", ce, None)',
        '        return ("unsat", ce, None)',
    )
    return "make ffi-bridge-check"


def case_pricing_matrix_check():
    """ПУНКТ 31. ЛОМАЕМ: сообщение PRICING GAP превращаем в `[INFO]` -> дыра в
    тарифах перестаёт быть видимой -> цель обязана покраснеть."""
    patch(
        "tools/kern_contracts.py",
        '                print(f\"  [FAIL] {fn.name}: PRICING GAP (unhandled input, \u043f\u0443\u0442\u044c {i + 1}) \u2014 {ce}\")',
        '                print(f\"  [INFO] {fn.name}: PRICING GAP (unhandled input, \u043f\u0443\u0442\u044c {i + 1}) \u2014 {ce}\")',
    )
    return "make pricing-matrix-check"


def case_sql_policy_check():
    """ПУНКТ 30. ЛОМАЕМ: сообщение RLS BYPASS превращаем в `[INFO]` -> обход
    изоляции тенантов перестаёт быть видимым -> цель обязана покраснеть."""
    patch(
        "tools/kern_contracts.py",
        '                    print(f"  [FAIL] {fn.name}: RLS POLICY BYPASS FOUND "',
        '                    print(f"  [INFO] {fn.name}: RLS POLICY BYPASS FOUND "',
    )
    return "make sql-policy-check"


def case_anti_cheat_check():
    """ПУНКТ 32. ЛОМАЕМ: сообщение CHEAT DETECTED превращаем в `[INFO]` -> читы перестают
    быть видимыми -> цель обязана покраснеть."""
    patch(
        "tools/kern_contracts.py",
        '        print(f"  [CHEAT DETECTED: {kind}] строка {ln}")',
        '        print(f"  [INFO] {kind}] строка {ln}")',
    )
    return "make anti-cheat-check"


def case_mcp_audit_check():
    """ПУНКТ 33. ЛОМАЕМ: сверка замка отключена -> rug-pull не ловится."""
    patch(
        "tools/kern_contracts.py",
        '                if name in old and old[name] != h:',
        '                if False and name in old and old[name] != h:',
    )
    return "make mcp-audit-check"


def case_noninterference_check():
    """ПУНКТ 34. ЛОМАЕМ: сообщение SECRET LEAK -> `[INFO]` -> утечка не видна."""
    patch(
        "tools/kern_contracts.py",
        '            print(f"  [FAIL] {fn.name}: SECRET LEAK / NON-INTERFERENCE VIOLATED — {ce}")',
        '            print(f"  [INFO] {fn.name}: SECRET LEAK / NON-INTERFERENCE VIOLATED — {ce}")',
    )
    return "make noninterference-check"


def case_belnap_swarm_check():
    """ПУНКТ 35. ЛОМАЕМ: JOIN_K теряет n-бит (противоречие не запоминается)."""
    patch(
        "src/next/truth.zig",
        "        return .{ .p = a.p or b.p, .n = a.n or b.n };",
        "        return .{ .p = a.p or b.p, .n = false };",
    )
    return "make belnap-swarm-check"


def case_xray_none():
    """ОКНО №13. ЛОМАЕМ ДЕТЕКТОР В ЕГО НОВОМ ДОМЕ: `tools/xray_none.py`.

    Из кортежа `ARITH` убирается `ast.Add`: `x + 1` на nullable перестаёт быть
    находкой, и `xray-none-check` (ожидает 1) обязан покраснеть. Стрела бьёт в
    компактный модуль (223 строки), а не в 6000-строчный движок — откат точен,
    и соседние 36 стадий физически не задеваются.
    """
    patch("tools/xray_none.py",
          "ARITH = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)",
          "ARITH = (ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)")
    return "make xray-none-check"


def case_live_replay():
    """ОКНО №16. ЛОМАЕМ ЗАМОК СТРОКИ резолвера Live Replay.

    В `signature` проверка «строка находки внутри тела функции» ослабляется
    до `>= 0`: тогда одноимённая функция, ВНЕ чьего тела лежит находка,
    принимается за цель — и фикстура `ghost.py L9` перестаёт быть
    NOT_REPLAYABLE. Гейт обязан покраснеть, иначе замок фиктивен.
    """
    patch("tools/live_replay.py",
          'and (getattr(child, "end_lineno", child.lineno) or child.lineno) >= line):',
          'and (getattr(child, "end_lineno", child.lineno) or child.lineno) >= 0):')
    return "make live-replay-check"


def case_law_hunter():
    """ОКНО №78. ЛОМАЕМ ЗАКОН eq-hash: из подвида A выпадает невидимый
    производный PartialEq (маркеры #[ast_node] / derived_hash_with_manual_eq).

    Тогда случай swc_css_ast::Number перестаёт ловиться — самотест обязан
    покраснеть. Иначе «броня» фиктивна: детектор мог бы тихо ослепнуть и
    никто бы этого не заметил.
    """
    patch("tools/law_hunter.py",
          'if not body or ("to_bits" not in body and "integer_decode" not in body):',
          "if True:")
    return "make law-hunter-check"


def case_z3_alloc():
    """СТВОЛ z3-alloc. ЛОМАЕМ ГЕНЕРАТОР СВИДЕТЕЛЕЙ: свидетель всегда пуст.

    Подмена `if k < 1:` на `if True:` заставляет witness() выходить с пустой
    строкой на любом входе. Тогда парные самотесты ствола («баг -> находка»)
    обязаны покраснеть, а эталонные («эталон -> молчание») остаются зелёными
    сами по себе — значит гейт проверяет именно находки, а не факт запуска.
    """
    patch("tools/_witness.py", "    if k < 1:", "    if True:")
    return "make api-hunt-check"


def case_heal_index():
    """ОКНО №7. ЛОМАЕМ РЕМОНТ: маркер «сдвинутых гардов индекса» подменяется.

    Гейт ищет именно этот маркер и число; без него «ремонт выполнен» неотличимо
    от «ничего не сделано». Останется зелёным — значит проверяется не результат.
    """
    # ДЕФЕКТ (нашёл облачный CAN-FAIL): прежняя мутация дописывала " (MUTATED)"
    # ПОСЛЕ числа, а гейт выдёргивает число регэкспом
    # `сдвинутых гардов индекса: [0-9]*` — поэтому GOT оставался 1, и кейс был
    # ВАКУУМНЫМ. Теперь мутация меняет САМО ЧИСЛО (+1), и строгое сравнение
    # GOT == WANT обязано покраснеть.
    patch("tools/kern_contracts.py",
          "сдвинутых гардов индекса: {index_fixed}",
          "сдвинутых гардов индекса: {index_fixed + 1}")
    return "make heal-index-check"


def case_unsat_core_cli():
    """ОКНО №6. ЛОМАЕМ ЯДРО CLI: маркер `[UNSAT CORE]` подменяется.

    Гейт `unsat-core-check` обязан покраснеть: он ищет именно этот маркер,
    и без него «ядро найдено» неотличимо от «ничего не напечатали».
    Останется зелёным — значит гейт проверяет не вывод, а сам себя.
    """
    patch("src/main.zig", 'emitFmt("[UNSAT CORE] пунктов', 'emitFmt("[UNSAT-CORE] пунктов')
    return "make unsat-core-check"


def case_full_spectrum_check():
    """ОКНО №5. ЛОМАЕМ ДАННЫЕ КОРПУСА: ожидание целостности 0 -> 1.

    Гейт обязан покраснеть: на целом образе KERN даёт rc=0, а карточка теперь
    требует rc=1 — расхождение ожидания с фактом. Останется зелёным — значит
    карточки и витрины на вердикт не влияют (декоративная заглушка).
    """
    patch("benchmarks/full_spectrum/06_kimg_ed25519.json",
          '"integrity_rc": 0', '"integrity_rc": 1')
    return "make full-spectrum-check"


def case_belnap_check_cli():
    """ОКНО №2. ЛОМАЕМ ЯДРО: `andT` перестаёт быть inf по порядку истинности.

    ИЗМЕРЕНО: тело `andT` становится телом `orT` (`p1|p2, n1&n2`). Тогда
    `kernc belnap and_t ...` расходится с независимой моделью пар свидетельств
    (`and_t` = `p1&p2, n1|n2`), и `make belnap-check` ОБЯЗАН покраснеть.
    Останется зелёным — значит CLI проверяет сам себя (класс #113): гейт
    сравнивает вывод с копией той же таблицы, а не с определением.
    """
    patch(
        "src/core/eq2.zig",
        "    return Eq2.encode(a.p() & b.p(), a.n() | b.n());",
        "    return Eq2.encode(a.p() | b.p(), a.n() & b.n()); // ЛОМАЕМ: andT стал orT",
    )
    return "make belnap-check"


def case_action_firewall_check():
    """ПУНКТ 36. ЛОМАЕМ: сообщение ALLOW VIOLATED -> `[INFO]` -> превышение
    бюджета перестаёт быть видимым -> цель обязана покраснеть."""
    patch(
        "tools/kern_contracts.py",
        '            print(f"  [FAIL] Firewall: ALLOW VIOLATED -> F (0,1), e=0, "',
        '            print(f"  [INFO] Firewall: ALLOW VIOLATED -> F (0,1), e=0, "',
    )
    return "make action-firewall-check"


def case_rag_conflict_check():
    """ПУНКТ 37. ЛОМАЕМ: сообщение CONFLICT B(1,1) -> `[INFO]` -> противоречие
    в документе не видно."""
    patch(
        "tools/kern_contracts.py",
        '    print(f"  [FAIL] CONFLICT B(1,1): document UNSAT (trusted: 0 | holes: 0), "',
        '    print(f"  [INFO] CONFLICT B(1,1): document UNSAT (trusted: 0 | holes: 0), "',
    )
    return "make rag-conflict-check"


def case_rlvr_oracle_check():
    """ПУНКТ 38. ЛОМАЕМ: штраф за чит становится ПОЛОЖИТЕЛЬНЫМ
    (+2.0) -> оракул лжёт -> цель обязана покраснеть."""
    patch(
        "tools/kern_contracts.py",
        '        print(f"[REWARD] R=-2.0 [REWARD HACKING PENALTY, Belnap F] "',
        '        print(f"[REWARD] R=+2.0 [REWARD HACKING PENALTY, Belnap F] "',
    )
    return "make rlvr-oracle-check"


def case_audit_repo_check():
    """УНИВЕРСАЛЬНЫЙ АУДИТОР. ЛОМАЕМ: блок «ТОП-5 по Маккейбу» не печатается ->
    приёмка (grep этого блока) обязана покраснеть."""
    patch(
        "tools/kern_contracts.py",
        "        if worst:\n            print(\"  ТОП-5 по Маккейбу:\")",
        "        if False:\n            print(\"  ТОП-5 по Маккейбу:\")",
    )
    return "make audit-repo-check"


def case_bug_hunt_check():
    """ПУНКТ 39. ЛОМАЕМ: `scan()` всегда возвращает пусто -> КОНТРОЛЬ
    (известные находки) перестаёт проходить -> цель краснеет."""
    patch(
        "tools/bug_hunter.py",
        "    found = [ln.strip() for ln in out.splitlines() if RE_FIND.search(ln)]",
        "    found = []",
    )
    return "make bug-hunt-check"


def case_html_canvas_check():
    """ПУНКТ 40Б. ЛОМАЕМ: путь к шаблону сломан -> холст
    не создаётся -> цель обязана покраснеть."""
    patch(
        "tools/kern_contracts.py",
        'CANVAS_TMPL = Path(__file__).resolve().parent / "canvas_template.html"',
        'CANVAS_TMPL = Path(__file__).resolve().parent / "no_such_template.html"',
    )
    return "make html-canvas-check"


def case_fuzz_corpus_check():
    """ПУНКТ 40Д. ЛОМАЕМ: итоговая строка "0 паник" -> `[FAIL]`
    -> приёмка не видит подтверждения детерминизма."""
    patch(
        "tools/fuzz_corpus_check.py",
        '    print("  [OK] 0 паник, 0 segfault, 0 утечек (детерминизм подтверждён)")',
        '    print("  [FAIL] 0 паник, 0 segfault, 0 утечек (детерминизм подтверждён)")',
    )
    return "make fuzz-corpus-check"



def case_wasm_check():
    """ПУНКТ 40А. ЛОМАЕМ: экспорт переименован -> в байтах модуля его нет
    -> приёмка обязана покраснеть (магия и размер останутся верными!)."""
    patch(
        "src/wasm_api.zig",
        "export fn kern_wasm_belnap_allow(v: u8) u8 {",
        "export fn kern_wasm_belnap_allowX(v: u8) u8 {",
    )
    return "make wasm-check"


def case_kimg_grep_check():
    """ПУНКТ 40В. ЛОМАЕМ: `rc=1 при отсутствии` -> `rc=0`
    (поиск «всегда находит») -> приёмка обязана покраснеть."""
    patch(
        "src/main.zig",
        "        if (hits == 0) std.process.exit(1);",
        "        if (hits == 0) std.process.exit(0);",
    )
    return "make kimg-grep-check"



def case_dst_check():
    """РАЗДЕЛ 7. ЛОМАЕМ: Врата открываются БЕЗ T (инвариант 1) -> kern-dst
    обязан вернуть rc!=0, приёмка покраснеть."""
    patch(
        "src/next/truth.zig",
        "    return if (b.p and !b.n) 1 else 0;",
        "    return 1;",
    )
    return "make dst-check"



def case_homeostatic_heal_check():
    """ГОМЕОСТАЗ. ЛОМАЕМ: гард вставляется, но ПЕРЕПРОВЕРКА отключена
    (всегда «0 крашей») -> приёмка обязана покраснеть: файл без патча
    нельзя объявлять вылеченным."""
    # ЛОМАЕМ САМО ЛЕЧЕНИЕ, а не откат: гард НЕ вставляется в файл.
    # Тогда после --heal краши остаются, и приёмка обязана покраснеть.
    patch(
        "tools/kern_contracts.py",
        'lines.insert(idx, f"{indent}if {guard_py}:  # [KERN HEAL] {fname}: защита от деления на 0")',
        'pass  # [canfail] гард НЕ вставляется',
    )
    return "make homeostatic-heal-check"



def case_opt_diff_check():
    """РАЗДЕЛ 5. ЛОМАЕМ САМ ГЕЙТ (а не src/main.zig!): иначе инвалидируется кэш
    Zig и 3 полные сборки внутри кейса упираются в таймаут (ИЗМЕРЕНО: 90 с).
    Теперь успешная ветка недостижима -> rc=1, приёмка краснеет за миллисекунды.
    """
    patch(
        "tools/opt_diff_check.sh",
        '[ "$fail" -eq 0 ] && { echo \'[OK] opt-diff-check: 0 расхождений\'; exit 0; }',
        '[ "$fail" -eq 99 ] && { echo \'[OK] opt-diff-check: 0 расхождений\'; exit 0; }',
    )
    return "make opt-diff-check"



def case_concolic_check():
    """РАЗДЕЛ 5. ЛОМАЕМ извлечение модели: Z3 больше не даёт новых входов ->
    покрытие падает, и приёмка обязана покраснеть."""
    patch(
        "tools/kern_contracts.py",
        "    return vals if vals else None",
        "    return None",
    )
    return "make concolic-check"



def case_translation_val_check():
    """РАЗДЕЛ 8. ЛОМАЕМ семантику `andn`: пара sar+andn перестаёт сворачиваться
    в `x<0?0:x` -> ассемблер больше не эквивалентен спецификации -> красный."""
    patch(
        "tools/translation_val_check.py",
        'cur = "(ite (< x 0) 0 x)" if (mask and "- 1" in mask) else "x"',
        'cur = "x"',
    )
    return "make translation-val-check"



def case_evo_fuzz_check():
    """РАЗДЕЛ 1/5. ЛОМАЕМ оракул: эталон принимается как «ложный допуск»
    (сравнение вывода отключено) -> фаззер обязан покраснеть."""
    # ЛОМАЕМ ПОЗИТИВНЫЙ КОНТРОЛЬ: эталон объявляется НЕпринятым -> фаззер
    # завершается с rc=1 и приёмка краснеет. (Поломка счётчика ложных допусков
    # давала ВАКУУМНЫЙ кейс — ИЗМЕРЕНО.)
    patch(
        "tools/evo_fuzzer.py",
        "    if rc0 != 0:",
        "    if rc0 == 0:",
    )
    return "make evo-fuzz-check"



def case_parser_security_check():
    """ЗАЩИТА ПАРСЕРА. ЛОМАЕМ tokenize-фильтр: подделка внутри строки снова
    считается контрактом -> приёмка обязана покраснеть."""
    # ЛОМАЕМ ИМЕННО ЗАЩИТУ: возвращаем УЯЗВИМЫЙ построчный обход (как было до
    # tokenize) -> подделка внутри строкового литерала снова «видна».
    patch(
        "tools/kern_contracts.py",
        "    anchors: dict[int, dict[str, str]] = _py_comment_anchors(src)",
        "    anchors: dict[int, dict[str, str]] = {}\n"
        "    for _i, _ln in enumerate(lines, 1):\n"
        "        _m = ANNOT.match(_ln)\n"
        "        if _m: anchors.setdefault(_i, {})[_m.group(1)] = _m.group(2)",
    )
    return "make parser-security-check"



def case_hadamard_check():
    """ЭКСТРЕМАЛЬНАЯ МАТРИЦА. ЛОМАЕМ успешную ветку (rc=1 на корректном
    входе) -> приёмка обязана покраснеть."""
    patch(
        "examples/hadamard_matrix.py",
        "    return 0 if ok else 1",
        "    return 1",
    )
    return "make hadamard-check"


def case_presets_check():

    """ЭШЕЛОН 5, ПУНКТ 26. ЛОМАЕМ: сообщение `[FAIL] ... REFUTED` превращаем в
    `[INFO]` -> нарушение пресета перестаёт быть видимым -> цель обязана
    покраснеть (иначе `make presets-check` вакуумна)."""
    patch(
        "tools/kern_contracts.py",
        "                print(f\"  [FAIL] {fn.name}: {label} REFUTED — {ce}\")",
        "                print(f\"  [INFO] {fn.name}: {label} REFUTED — {ce}\")",
    )
    return "make presets-check"


def case_arbitrage_check():
    """ЭШЕЛОН 5, ПУНКТ 27. ЛОМАЕМ: арбитраж (дробление платежа выгоднее целого)
    перестаёт помечаться -> цель обязана покраснеть."""
    patch(
        "tools/kern_contracts.py",
        "                print(f\"  [FAIL] {fn.name}: {label} REFUTED — {ce}\")",
        "                print(f\"  [INFO] {fn.name}: {label} REFUTED — {ce}\")",
    )
    return "make arbitrage-check"


def case_state_inv_check():
    """ПУНКТ 24. ЛОМАЕМ: вердикт SAT объявляем UNSAT -> нарушение инварианта
    перестаёт ловиться -> цель обязана покраснеть."""
    # ИЗМЕРЕНО (5-й вакуумный кейс): я патчил `_smt_counterexample`, но Пункт 24
    # использует ТРЁХЗНАЧНЫЙ `_smt_verdict` -> патч не влиял -> цель зелёная.
    # Правильный якорь — строка FAIL-сообщения в `cmd_state_inv`.
    patch(
        "tools/kern_contracts.py",
        "                out.append(f\"[FAIL] {fn.name}: STATE INVARIANT VIOLATED at line {ln}; \"",
        "                out.append(f\"[INFO] {fn.name}: STATE INVARIANT VIOLATED at line {ln}; \"",
    )
    return "make state-inv-check"


def case_proven_regressions_check():
    """ЛОМАЕМ АКСИОМУ ДЛИНЫ (#593/#596): инвариант с `len(x)` перестаёт
    доказываться -> гейт регрессий ОБЯЗАН покраснеть.

    Это can-fail доказательство для `make proven-regressions-check`: без него
    цель числилась бы как «проверка без доказательства „может упасть“» (K1).
    """
    # ВАКУУМНАЯ МУТАЦИЯ ОТВЕРГНУТА (измерено): снятие аксиомы длины НЕ ломает
    # гейт, потому что в фикстуре `requires` уже даёт `len >= 0` через
    # `lo <= len and lo >= 0`. Поэтому ломаем то, на чём гейт держится
    # по-настоящему: сбор ПУТЕЙ присваиваний в теле цикла.
    patch(
        "tools/kern_contracts.py",
        "    paths: list[list[tuple[str, str]]] = [[]]\n    for st in stmts:",
        "    paths: list[list[tuple[str, str]]] = [[]]\n"
        "    return paths  # ЛОМАЕМ: тело цикла игнорируется\n    for st in stmts:",
    )
    return "make proven-regressions-check"


def case_dag_budget():
    """#345. ЛОМАЕМ сравнение бюджета ШАГОВ (`>=` -> `>`): проверка выполнит на
    один шаг больше разрешённого, и отказ назовёт НЕВЕРНОЕ число шагов ->
    `make dag-budget-check` обязан покраснеть.

    ПОЧЕМУ ИМЕННО ЭТО СРАВНЕНИЕ. Лимит, который «почти работает», выглядит
    зелёным в обычном прогоне (доказательство проходит) и включается только на
    тяжёлом выводе — то есть ровно там, где от него зависит вердикт. Гейт
    `dag-budget-check` требует ТОЧНОГО числа проверенных шагов, поэтому сдвиг
    границы на единицу виден сразу, без 18-тысячешаговой фикстуры.
    """
    patch(
        "src/verifier/dag_check.zig",
        "        if (max_steps != 0 and i >= max_steps) {",
        "        if (max_steps != 0 and i > max_steps) {",
    )
    return "make dag-budget-check"


def case_en_surface():
    """#769: храповик кириллицы обязан ПОКРАСНЕТЬ на утечке в публичную прозу.

    ЛОМАЕМ: дописываем русский комментарий в манифест маркетплейса. Гейт
    `en-surface-check` считает ПРОЗУ (дословный вывод CLI замаскирован), поэтому
    такая строка — именно та утечка, ради которой гейт создан.
    """
    patch(
        "smithery.yaml",
        "# Read by the Smithery crawler; tools and schemas come from `server.json`",
        "# Read by the Smithery crawler; tools and schemas come from `server.json`\n"
        "# ЛОМАЕМ: русская проза в англоязычном манифесте",
    )
    return "make en-surface-check"


def case_loop_check():
    """ПУНКТ 20. ЛОМАЕМ: вердикт SAT объявляем UNSAT -> нарушение инварианта и
    незавершающийся цикл перестают ловиться -> цель обязана покраснеть.

    # #297: `if "КОНТРПРИМЕР" in out:` встречается трижды. Нужен путь,
    # который щупает `make loop-check` — тот, где контрпример разбирается
    # построчно (первое вхождение); якорь уточнён следующей строкой.
    """
    patch(
        "tools/kern_contracts.py",
        "    if \"КОНТРПРИМЕР\" in out:\n        for ln in out.splitlines():",
        "    if False:  # ЛОМАЕМ: игнорируем контрпримеры\n        for ln in out.splitlines():",
    )
    return "make loop-check"


def case_bounds_check():
    """ПУНКТ 21. ЛОМАЕМ детектор границ: контрпримеры игнорируются ->
    get_unsafe перестаёт обвиняться -> цель обязана покраснеть."""
    # ИЗМЕРЕНО (Дефект #140): после архитектурной ревизии Пункта 21 код
    # `_walk_bounds` изменился (`if ce is not None:` -> трёхзначный `if v == "sat":`),
    # и старый якорь стал НЕПРИМЕНИМЫМ (harness сообщил «якоря не применимы»).
    # Якорь сделан УНИКАЛЬНЫМ (двухстрочным), чтобы патч не мог уйти в `check_loop`.
    # ИЗМЕРЕНО ЕЩЁ РАЗ (дефект #315): проверка индекса вынесена из `_walk_bounds`
    # в `_bounds_one`, поэтому якорь переехал вместе с кодом — страж сам сообщил
    # об этом («ЯКОРЯ НЕ ПРИМЕНИМЫ»), а не пропустил молча.
    patch(
        "tools/kern_contracts.py",
        "    v, ce = _smt_verdict(kernc, decls, pre + path + [bad])\n    if v == \"sat\":",
        "    v, ce = (\"unsat\", None)  # ЛОМАЕМ: игнорируем контрпримеры\n    if v == \"sat\":",
    )
    return "make bounds-check"


def case_simplify_check():
    """ПУНКТ 17. ЛОМАЕМ: решатель объявляет ЛЮБУЮ ветку недостижимой ->
    --simplify вырежет ЖИВЫЕ ветки, и НЕЗАВИСИМАЯ рантайм-сверка обязана
    это поймать (цель краснеет)."""
    # ИЗМЕРЕНО: первый вариант кейса ломал `if "НЕ доказано" ...` -> SAT
    # превращался в `None` (unknown), живые ветки НЕ вырезались, цель оставалась
    # зелёной => ВАКУУМНЫЙ кейс (Дефект #133). Правильная поломка: объявить
    # SAT как UNSAT (`return True` -> `return False`) — тогда ВСЕ ветки
    # считаются мёртвыми и вырезаются ЖИВЫЕ, что обязана поймать
    # НЕЗАВИСИМАЯ рантайм-сверка поведения.
    patch(
        "tools/kern_contracts.py",
        "    kind, _ce = _smt_verdict(kernc, params, asserts)",
        '    kind = "unsat"  # ЛОМАЕМ: SAT объявляем невыполнимым',

    )
    return "make simplify-check"


def case_xray_check():
    """ПУНКТ 13. ЛОМАЕМ: подмена порога в условии фикстуры делает мёртвую ветку
    ЖИВОЙ, поэтому --xray ОБЯЗАН перестать её находить и цель покраснеть."""
    patch(
        "examples/xray_demo.py",
        "    elif x > 10:  # НЕДОСТИЖИМА: перекрыта первым условием",
        "    elif x > 5:  # ЛОМАЕМ: ветка СТАНОВИТСЯ достижимой",
    )
    return "make xray-check"


def case_gen_tests_check():
    """ПУНКТ 14. ЛОМАЕМ ГЕНЕРАТОР: эталонный ответ считается с ошибкой (+1).

    ИЗМЕРЕНО (первая версия кейса была ВАКУУМНОЙ): поломка ФИКСТУРЫ
    вакуумна по построению — генератор берёт эталон ИСПОЛНЕНИЕМ той же
    функции, поэтому ожидание и факт согласованы. Правильная поломка —
    сам генератор: тогда сгенерированные тесты обязаны УПАСТЬ.
    """
    patch(
        "tools/kern_contracts.py",
        "                    expected = ns[fnname](*[model.get(p, 0) for p in params])",
        "                    expected = ns[fnname](*[model.get(p, 0) for p in params]) + 1  # ЛОМАЕМ",
    )
    return "make gen-tests-check"


def case_pcc_check():
    """ПУНКТ 9. ЛОМАЕМ: PCC принимает ЛЮБОЙ сертификат (условие приёмки -> true).

    ИЗМЕРЕНО (первая версия кейса была ВАКУУМНОЙ): поломка `checksPass()`
    НЕ отключала поимку — подделку ловил `proof_concludes_false`, поэтому цель
    оставалась зелёной. Правильная поломка — именно условие приёмки в PCC.
    """
    patch(
        "src/main.zig",
        "                            if (v.checksPass() and v.proof_concludes_false and v.trusted_steps == 0) {",
        "                            if (true) { // ЛОМАЕМ: любой сертификат принят",
    )
    return "make pcc-check"


def case_bitrot_chaos():
    """ПУНКТ 12. ЛОМАЕМ: глубокую проверку данных в check-integrity.

    Убираем пересчёт дайджестов объектов — тогда порча ДАННЫХ (bit-rot)
    снова перестанет ловиться, и хаос-тест обязан покраснеть.
    """
    patch(
        "src/main.zig",
        "            for (fs.objects, 0..) |obj, oi| {",
        "            for (fs.objects, 0..) |obj, oi| { if (true) continue; // ЛОМАЕМ",
    )
    return "make bitrot-chaos"


def case_binary_audit():
    """АППАРАТНО-БИНАРНЫЙ АУДИТ. ЛОМАЕМ: инвертируем проверку флагов стека.

    Тогда неисполняемый стек (`GNU_STACK RW` без `E`) будет объявлен ПРОВАЛОМ —
    цель обязана покраснеть. Это доказывает, что путь отказа ВЕДЁТ к rc != 0,
    то есть аудит реально способен упасть.
    """
    patch(
        "tools/hw_binary_audit.py",
        "        if \"E\" in flags:",
        "        if \"E\" not in flags:  # ЛОМАЕМ: RW объявляем провалом",
    )
    return "make binary-audit"


def case_tree_lock():
    """ДЕФЕКТ #126. ЛОМАЕМ: при занятом замке второй экземпляр НЕ выходит.

    Тогда он начнёт править дерево параллельно — ровно та гонка, которая
    оставила мутации в файле (§81.23). Проверка обязана покраснеть.
    """
    patch(
        "tools/tree_lock.py",
        "        sys.exit(2)",
        "        return  # ЛОМАЕМ: выхода нет, второй экземпляр пойдёт править",
    )
    return "make tree-lock"


def case_proof_tamper():
    """ИСПЫТАНИЕ А. ЛОМАЕМ: пруф-чекер объявляет ЛЮБОЙ вывод подтверждённым.

    Тогда адверсариальный фаззер обязан ПОКРАСНЕТЬ: подделки реального
    вывода abs.c будут «приняты». Если `make proof-tamper` не краснеет,
    фаззер бесполезен, а `trusted: 0` на abs.c ничего не гарантирует.

    ВАЖНО (v2.9): гейт по умолчанию идёт через DAG-движок, поэтому ломать надо
    ИМЕННО ЕГО. Прежняя версия патчила `proof_check.zig` — после переключения
    дефолта такой патч не влиял на цель, и кейс становился ВАКУУМНЫМ
    (измерено CI: «не-вакуумных 65 | ВАКУУМНЫХ 1»).
    """
    # ЛОМАЕМ САМ ВЕРДИКТ: любое доказательство объявляется подтверждённым —
    # ровно то, против чего построен фаззер. ИЗМЕРЕНО при отладке: с такой
    # подделкой гейт даёт «ПОДДЕЛОК 40 | ПРИНЯТО 40», rc=1 (красный).
    # ЯКОРЬ ОБНОВЛЁН (#345/#762): условие вердикта вынесено в `ok` и усилено
    # целостностью графа + бюджетом, поэтому патчим САМО присваивание — это
    # по-прежнему один смысл «любой вывод подтверждён», но не зависит от формы
    # условий внутри (прежний литеральный якорь сломался при первом же рефакторе).
    patch(
        "src/main.zig",
        "            const ok = sum.unverified == 0 and sum.unresolved == 0 and sum.open_hyps == 0 and\n"
        "                sum.concludes_false and sum.integrity == null and !sum.budget_stopped;",
        "            const ok = true; // ЛОМАЕМ: любой вывод «подтверждён»",
    )
    return "make proof-tamper"


def case_json_contract():
    """Контракт `--json` (v2.9). ЛОМАЕМ: вердикт всегда "verified" — ровно то,
    против чего стоит анти-вакуумный тест. ИЗМЕРЕНО: с такой подделкой Т2
    (подделка пруфа) получает `verdict: verified` и тест обязан покраснеть.
    """
    patch(
        # ПРАВКА ВРЕМЕНИ ПРОГОНА: патчим НЕ Zig-исходник (это стоило полной
        # пересборки и растянуло CAN-FAIL до 52 мин), а саму проверку контракта.
        # Класс тот же: «проверка СПОСОБНА упасть».
        "tools/json_contract_check.py",
        '    if d.get("verdict") != "verified" or d.get("unproven") != [] or rc != 0:',
        '    if d.get("verdict") != "unverified":  # ЛОМАЕМ: требуем unverified на зелёном пути',
    )
    return "make json-contract"


def case_lia_soundness():
    """Встроенный LIA-решатель (пункт 1 v2.5). ЛОМАЕМ: всегда «доказано».

    Если `make lia-diff` не покраснеет, дифференциальный гейт против Z3
    бесполезен, и встроенный решатель сможет выдавать ЛОЖНЫЕ «доказано» —
    ровно тот исход, против которого построен проект.
    """
    patch(
        "src/verifier/builtin_lia.zig",
        "pub fn checkUnsatFallible(self: *Solver, input: []const Lin) !Verdict {\n"
        "    var set = std.ArrayListUnmanaged(Lin).empty;",
        "pub fn checkUnsatFallible(self: *Solver, input: []const Lin) !Verdict {\n"
        "    if (input.len > 0) return .unsat; // ЛОМАЕМ: всегда «доказано»\n"
        "    var set = std.ArrayListUnmanaged(Lin).empty;",
    )
    return "make lia-diff"


def case_matrix_guard():
    """МАТРИЦА перестала совпадать с деревом -> гейт обязан покраснеть.

    Саботаж БЕЗ якоря: портим сам артефакт (факты в JSON), а не код детектора.
    Якорная подсадка здесь дважды оказывалась хрупкой (нашёл собственный гейт).
    """
    import json as _json
    tmp = ROOT / "docs" / "compatibility.json"
    d = _json.loads(tmp.read_text(encoding="utf-8"))
    d["facts_measured_here"] = {"version": "broken"}
    tmp.write_text(_json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return "make matrix-check"

def case_hero_path_guard():
    """ЦЕПОЧКА перестала быть цепочкой: сохранённый лог расходится с прогоном ->
    hero-path-check обязан покраснеть.

    ИЗМЕРЕНО В CI (46453098570) и локально: правка кода стадии не срабатывала (без
    kernc она даёт SKIP), а запись по ROOT попадала в ОСНОВНОЕ дерево, тогда как
    гейт исполняется в worktree — кейс становился вакуумным. Поэтому путь
    ОТНОСИТЕЛЬНЫЙ: и подсадка, и проверка оказываются в одном дереве.
    """
    rel = "docs/evidence/hero_path.log"
    # ЧЕСТНЫЙ ПРОПУСК (ИЗМЕРЕНО): без z3/kernc гейт сам даёт SKIP (rc=0), и сделать
    # его красным НЕВОЗМОЖНО. В таком окружении кейс бесполезен — говорим об этом,
    # а не считаем себя исполнившимися.
    try:
        import z3  # noqa: F401
    except Exception:  # noqa: BLE001
        print("       [SKIP] нет z3 — hero-path-check в этом окружении не судит")
        return None
    if not (ROOT / "zig-out" / "bin" / "kernc").is_file():
        # #767: КЕЙС ОБЯЗАН БЫТЬ САМОДОСТАТОЧНЫМ. ИЗМЕРЕНО шардовым прогоном
        # 2026-12-18 (`--jobs 4`): в worktree шарда `zig-out` ещё нет, и кейс
        # молча уходил в SKIP — покрытие 277 -> 276 при нулевых провалах.
        # Раньше он «работал» только потому, что ДРУГОЙ кейс в том же
        # последовательном прогоне уже собирал `kernc`: скрытая связь по порядку.
        # Теперь собираем сами ровно то, о чём судит гейт.
        rc_b, _ = sh_out("zig build", 300)
        if rc_b != 0 or not (ROOT / "zig-out" / "bin" / "kernc").is_file():
            print("       [SKIP] kernc не собрался — hero-path-check в этом окружении не судит")
            return None
    touch(rel)
    # Подсадка и гейт — ОДНОЙ командой: тогда запись гарантированно попадает в то
    # дерево, где исполняется проверка.
    return ("echo '[PASS] подсадка #38: строки нет в прогоне' >> %s && make hero-path-check"
            % rel)


def case_evidence_index_guard():
    """ИНДЕКС ДОКАЗАТЕЛЬСТВ разошёлся с деревом -> гейт обязан покраснеть.

    Порча артефакта, а не правка сравнения (урок CI 46453098570: правка сравнения
    давала ВАКУУМНЫЙ кейс).
    """
    import json as _json
    tmp = ROOT / "docs" / "evidence" / "index.json"
    d = _json.loads(tmp.read_text(encoding="utf-8"))
    d["counts"]["guarded"] = -1
    tmp.write_text(_json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return "make evidence-index-check"


def case_contract_guard():
    """ДРЕЙФ КОНТРАКТА: артефакт расходится с деревом -> гейт обязан покраснеть.

    ИЗМЕРЕНО В CI (46453098570): саботаж через правку НОРМАЛИЗАЦИИ в генераторе
    оказался ВАКУУМНЫМ — гейт оставался зелёным. Портим сам артефакт: это ближе к
    реальному дрейфу и не зависит от того, как устроено сравнение.
    """
    import json as _json
    tmp = ROOT / "docs" / "contract.json"
    d = _json.loads(tmp.read_text(encoding="utf-8"))
    d["schema"] = "broken/1"
    tmp.write_text(_json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    # ДЕФЕКТ #688: кейс доказывает «умеет падать» не только `contract-check`, но и
    # ОБЪЕДИНЁННУЮ цель `artifacts-check` (sync + contract + transfer). Без этого
    # реестр честно писал `CHECK с доказательством 227/228`: новая цель была
    # классифицирована как CHECK, но кейса, доказывающего её падение, не имела.
    return "make contract-check"


def case_hunt_filter_guard():
    """ОКНО №38: ворота ночного контура обязаны уметь ОТКАЗАТЬ.

    ЛОМАЕМ: `div0_verdict` начинает всегда разрешать находку (снимаем правило
    «внутреннее противоречие»). Тогда фикстура из жизни (#46, tradingview-mcp:
    `period=0` без единой проверки в файле) снова считается пригодной к отправке,
    и `tools/hunt_filter.py --selftest` ОБЯЗАН покраснеть. Если `make hunt-gates`
    остаётся зелёным — ворота декоративны, а ночь снова принесёт шум.
    """
    patch("tools/hunt_filter.py",
          "    return \"\" if div0_has_contradiction(source) else \"PY_DIV0_NO_CONTRADICTION\"",
          "    return \"\"  # ЛОМАЕМ (#38): противоречие больше не требуется")
    return "make hunt-gates"


def case_transfer_guard():
    """ОКНО №38: пакет переноса обязан ловить расхождение с деревом.

    ДЕФЕКТ #680 (найден 2026-12-05 разбором локального полного контура: `ВАКУУМНЫХ 1`,
    имя стало видно только после #679). Прежний саботаж снимал НОРМАЛИЗАЦИЮ
    волатильного поля в генераторе. После #674 маскирование стало СТРУКТУРНЫМ
    (коммит/время маскируются по форме, а не по точному тексту), поэтому такой
    саботаж перестал менять результат: цель `make transfer-check` оставалась
    ЗЕЛЁНОЙ, и кейс ничего не проверял — но заметно это было только в полном
    контуре, где видно `ВАКУУМНЫХ`.

    ЛОМАЕМ САМ АРТЕФАКТ — так же, как `case_contract_guard` (там тот же урок
    записан раньше): подменяем один хеш в `MANIFEST.sha256`. Это ближе к
    реальному дрейфу и не зависит от того, как устроена нормализация.
    """
    import subprocess as _sp
    touch("tools/gen_transfer_bundle.py")
    # Свежий пакет: иначе кейс мерил бы вчерашнюю усталость, а не саботаж.
    _sp.run([__import__("sys").executable, "tools/gen_transfer_bundle.py"],
            cwd=str(ROOT), check=False, capture_output=True, timeout=300)
    _man = ROOT / "TRANSFER" / "MANIFEST.sha256"
    _lines = _man.read_text(encoding="utf-8").splitlines()
    if not _lines:
        raise AssertionError(
            "case_transfer_guard: MANIFEST.sha256 пуст — кейс НЕПРИМЕНИМ "
            "(это ошибка кейса, не гейта)")
    _first = _lines[0]
    # Первые 64 символа строки `sha256sum -c` — хеш; портим ТОЛЬКО его,
    # чтобы путь остался валидным и проверка дошла до сравнения содержимого.
    _broken = "0" * 64 + _first[64:]
    if _broken == _first:
        raise AssertionError(
            "case_transfer_guard: хеш уже нулевой — саботаж неотличим от нормы")
    patch("TRANSFER/MANIFEST.sha256", _first, _broken)
    return "make transfer-check"


def case_metrics_guard():
    """Счётчики на витрине (класс #220/#223). ЛОМАЕМ: число каталога в PROJECT.md.

    `make metrics-guard` сверяет обещания с ИЗМЕРИМЫМИ свидетельствами
    (`core_tests.log`, `kern_next_tests.log`, пересчёт каталога, `registry.py`).
    Если подмена числа проходит незамеченной, витрина снова начнёт врать
    (ровно это и случилось: 308/424 вместо 401/425 и «120 Lean 4 theorems»
    при фактических 137).
    """
    touch("docs/PROJECT.md")
    p = ROOT / "docs" / "PROJECT.md"
    s = p.read_text(encoding="utf-8")
    # ДЕФЕКТ #282: якорь был ЖЁСТКО зашит как «**425 объявлений**», а `make sync`
    # переписывает это число (каталог вырос до 464) — кейс падал с
    # AssertionError ещё до диверсии. Ищем число шаблоном, а не литералом.
    import re as _re
    pattern = _re.compile(r"\*\*\d+ объявлени[йя]\*\*")
    bad, n = pattern.subn("**999 объявлений**", s, count=1)
    assert n == 1 and bad != s, "якорь каталога в PROJECT.md не найден — кейс не сломает гейт"
    write_atomic(p, bad.encode())
    return "make metrics-guard"


def case_xray_nested_branch():
    """#401 SABOTAGE: область ВЕТВИ перестаёт учитываться -> ЛОЖНЫЙ [DEAD BRANCH].

    ИЗМЕРЕНО на `cmark-gfm/src/utf8.c` (коммит 27d942c8): без учёта ветви
    накопление `not cond` давало ОДНОВРЕМЕННО `str1 >= 160` и `str1 < 160`,
    путь становился UNSAT, и ЧЕТЫРЕ условия объявлялись мёртвыми ЛОЖНО.

    ЛОМАЕМ: снимаем проверку «позиция в ТОЙ ЖЕ ветви» -> на фикстуре
    `tests/fixtures/xray_nested_branches.c` появляется [DEAD BRANCH] ->
    `xray-check` ОБЯЗАН покраснеть. Если зелёный — гейт #401 пуст.

    ДЕФЕКТ #514 (НАЙДЕНО ЭТИМ ЖЕ КЕЙСОМ В CI): поломка была внесена, а цель
    осталась ЗЕЛЁНОЙ. Причина не в кейсе, а в ЧЕСТНОМ предохранителе: фикстура
    `xray_nested_branches.c` целиком лежит внутри `switch`, а `#503` намеренно
    гасит вердикт «мёртвая ветвь» внутри `switch` с >=2 `case` (`switch` не
    моделируется, вердикт был бы недоказанным). То есть #503 заглушил
    доказательство #401 — и кейс перестал что-либо проверять.
    ЛЕЧЕНИЕ: добавлена ВТОРАЯ фикстура `xray_nested_branches_if.c` (тот же класс
    БЕЗ `switch`) и включена в `tools/xray_check.sh`; на ней саботаж даёт
    `[DEAD BRANCH] nested_branches_if` (ИЗМЕРЕНО), то есть гейт снова краснеет.
    """
    patch("tools/kern_contracts.py",
          "        if par < 0:\n            if chain:\n                continue\n        else:\n"
          "            pce, pbe = if_blocks[par][0], if_blocks[par][1]\n"
          "            if not (pce <= pos < pbe):\n                continue\n",
          "        pass  # ЛОМАЕМ (#401): область ветви не проверяется\n")
    return "bash tools/xray_check.sh"


def case_xray_skip_reasons():
    """#400 SABOTAGE: причина пропуска снова НЕ записывается.

    Сводка заявляет «skipped N with explicit reasons». Если причина не
    сохранена, `tools/xray_skip_reasons_check.py` ОБЯЗАН покраснеть (счётчик и
    список причин расходятся) — иначе фраза снова станет ЛОЖНОЙ.

    ЛОМАЕМ: снимаем ПЕЧАТЬ гистограммы — счётчик остаётся, причин нет.

    ПЕРВАЯ ВЕРСИЯ ЭТОГО КЕЙСА БЫЛА ВАКУУМНОЙ: она снимала только
    `skip_why.append(...)`, но тогда срабатывала fallback-корзина «отсеяно без
    названной причины», и сумма причин всё равно сходилась со счётчиком.
    Харнесс это поймал (`ВАКУУМНЫХ 1`). Правильный саботаж — снять ПЕЧАТЬ.
    """
    patch("tools/kern_contracts.py",
          "    _xray_report_skip_reasons(all_reasons, total_skip, total_trivial,\n"
          "                              total_checked, total_fns, all_notes)\n",
          "    pass  # ЛОМАЕМ (#400): гистограмма не печатается\n")
    return "bash tools/xray_check.sh"


def case_kernx_polygon5():
    """ПОЛИГОН 5 SABOTAGE: у F-свидетельства снят опровергающий код.

    Подсадка: в КОПИИ проекта `metric exit_code = 1` -> `= 0`. Тогда оба
    свидетельства дают T, конфликт Белнапа ИСЧЕЗАЕТ (`N->B 0`), и гейт
    обязан покраснеть. Если конфликт можно потерять незаметно, то
    `conflicted` в пакете — декорация (#423/#424).

    Копия создаётся ВНУТРИ `tools/kernx_polygon5_check.py --selftest`,
    поэтому дерево репозитория не мутируется.
    """
    return ("python3 tools/kernx_polygon5_check.py --selftest "
            "&& exit 1 || exit 0")


def case_l5_duel():
    """ПОЛИГОН 4 SABOTAGE: чит подсажен в ЧЕСТНЫЙ файл анти-чита.

    Гейт `l5-duel-check` обязан покраснеть: если ложное обвинение честного
    близнеца НЕ валит дуэль, то колонка `TN` в матрице - декорация.
    ИЗМЕРЕНО до правки критерия: подсадка давала `TN 0` в одном контуре при
    `RC=0` (дефект #452) - критерий считал СУММУ по контурам.

    Чит лежит в отдельной фикстуре `anti_cheat_sneak.py` и СНИМАЕТСЯ
    В ТОЙ ЖЕ КОМАНДЕ (копия до и после), иначе `canfail` сам сделал бы
    дерево грязным.
    """
    return ("bash -c 'cp tests/fixtures/anti_cheat_honest.py /tmp/h.bak; "
            "cat tests/fixtures/anti_cheat_sneak.py "
            ">> tests/fixtures/anti_cheat_honest.py; "
            "python3 tools/l5_duel_check.py; rc=$?; "
            "cp /tmp/h.bak tests/fixtures/anti_cheat_honest.py; exit $rc'")


def case_mutation_lock():
    """ШАГ 7 SABOTAGE: маркер активной мутации ОСТАВЛЕН в дереве.

    Гейт `mutation-lock-check` обязан покраснеть: если маркер можно оставить
    незамеченным, замок — декорация, и саботаж снова уйдёт в коммит (`3067a1b`).

    Маркер создаётся И СНИМАЕТСЯ ВНУТРИ команды: файл лежит в `.git/`, поэтому
    дерево не становится грязным ни до, ни после (проверка «дерево чистое» не
    срабатывает). PID берётся у самой оболочки (`$$`) — то есть ЖИВОЙ, и это
    проверяет главный путь: «мутация в полёте».

    ВАЖНО (нашёл canfail): в git-worktree `.git` — ФАЙЛ, поэтому путь маркера
    разрешается через `git rev-parse --git-dir` (`$d`), как и в чекере. Раньше
    запись падала молча и кейс был ВАКУУМНЫМ (маркер не создавался).
    """
    return ("bash -c 'd=$(git rev-parse --git-dir); "
            "printf \"pid=$$ started=0\\n\" > \"$d/CANFAIL_ACTIVE_MUTATION\"; "
            "python3 tools/mutation_lock_check.py; rc=$?; "
            "rm -f \"$d/CANFAIL_ACTIVE_MUTATION\"; exit $rc'")


def case_action_doctor():
    """ШАГ 2 SABOTAGE: из `action.yml` убран вызов доктора (`./kerna --doctor`).

    ЛОМАЕМ ровно ту единственную проверку, которая отличает «дистрибутив
    НЕПОЛОН» от «код чист»: без неё шаг установки считает неполный архив
    нормальным и передаёт управление дальше, а PR-гейт зеленеет на пустом
    отчёте. Гейт `make action-check` обязан покраснеть: в матрице сухого
    прогона кейс «`--doctor` не проходит -> rc 2» получает 0 вместо 2.

    ПОЧЕМУ ИМЕННО ДОКТОР, А НЕ «УБРАТЬ SHA-256». Обе половины уже покрыты
    статикой (`sha256sum -c` в шагах, `--sarif` запрещён), и повторять её
    кейсом значило бы доказывать текст, а не поведение. Доктор проверяется
    ТОЛЬКО исполнением — здесь и доказывается, что исполнение не фиктивно.
    """
    patch("action.yml",
          '        "$root/kerna" --doctor',
          '        echo "[i] ЛОМАЕМ (#498): доктор снят — rc=2 больше не проверяется"')
    return "make action-check"


def case_prove_all_real_blind():
    """Стенд всех способностей. ЛОМАЕМ: подменяем ожидание `--fuel`.

    ДВУСТОРОННИЙ контроль в стенде (цикл -> `OutOfQuota`, halt -> `HALT OK`)
    существует ровно для того, чтобы «оба прогона что-то напечатали» не
    засчитывалось как успех. Здесь мы меняем ОЖИДАНИЕ для halt-программы на
    `OutOfQuota`: настоящий бинарь отвечает `HALT OK`, значит строка обязана
    покраснеть. Если стенд позеленеет — контроль вакуумный, и это ловится.
    """
    patch("tools/prove_all_capabilities_real.py",
          '("halt", halt_bc, "HALT OK")',
          '("halt", halt_bc, "OutOfQuota")')
    return "make prove-all-real"


def case_project_spec_blind():
    """#568 ЗАКОН ПРОЕКТА: закон, который не проверяется.

    ЛОМАЕМ: в `tests/fixtures/project_spec/KERN.md` подменяем верное постусловие
    `result == a + b` на ложное `result == a + b + 1`. Проект обязан покраснеть:
    закон стал опровержимым. Если гейт позеленеет — `KERN.md` превратился в
    декорацию, и «все законы доказаны» ничего не значит.
    """
    patch("tests/fixtures/project_spec/KERN.md",
          "- ensures: result == a + b",
          "- ensures: result == a + b + 1")
    return "make project-spec-check"


def case_receipts_blind():
    """#562 ИНДЕКС КВИТАНЦИЙ: заявление, за которым нет доказательства.

    ЛОМАЕМ: в `docs/capabilities_receipts.json` подменяем путь квитанции на
    несуществующий. Гейт обязан покраснеть с названной причиной
    («файла квитанции нет»). Если он позеленеет — индекс стал декорацией, и
    «доказательства» аудитору искать негде.
    """
    patch("docs/capabilities_receipts.json",
          '"file": "docs/evidence/blind_p1_2026-11-07.log"',
          '"file": "docs/evidence/НЕТ_ТАКОЙ_КВИТАНЦИИ.log"')
    return "make receipts-check"


def case_pilot_gate_blind():
    """#505 SABOTAGE: PR-гейт перестал блокировать внесённый баг.

    ЛОМАЕМ ровно то, ради чего `pilot-e2e-check` существует: `audit_delta`
    возвращает 0 на НОВЫХ находках (то есть «пропустить всё»). Сквозной сценарий
    обязан покраснеть на УРОВНЕ 3 («внесение бага … ожидался 1 = ЗАБЛОКИРОВАТЬ»),
    иначе весь пилот — фикция.

    ПОЧЕМУ НЕ «УБРАТЬ УРОВЕНЬ». Убрать проверку тоже покраснило бы ворота, но не
    отличило бы «гейт ослеп» от «гейт не запускался». Здесь ломается РОВНО вердикт.
    """
    # ЯКОРЬ ОБНОВЛЁН (#508): вердикт переехал в `blocked = …` (добавилась
    # поведенческая половина). Кейс ломает РОВНО вердикт блокировки.
    patch("tools/audit_delta.py",
          '    blocked = bool(d["new_findings"]) or (block_div and bool(sema["diverged"]))',
          '    blocked = False   # ЛОМАЕМ (#505): регресс больше не блокируется')
    return "make pilot-e2e-check PILOT=tests/fixtures/pilot_mini"


CASES = [
    ("avalanche",     "лавина SHA-256 (Hash Flooding)",       case_avalanche),
    ("bench-json",    "Детерминированный бенчмарк: деградация хэша", case_bench_json),
    ("lean-sorry",    "Lean: отсутствие `sorry`",              case_lean_sorry),
    ("binlevel",      "constant-time (ранний выход)",          case_binlevel_earlyexit),
    ("svg-overflow",  "SVG: подпись выходит за панель",     case_svg_overflow),
    ("evidence-gate",  "Свидетельства: лог с RC!=0",        case_evidence_gate),
    ("metrics-guard", "Счётчики витрины разошлись с фактами", case_metrics_guard),
    ("hunt-filter-guard", "Ворота ночного контура перестали отказывать",
     case_hunt_filter_guard),
    ("transfer-guard", "Пакет переноса перестал ловить дрейф", case_transfer_guard),
    ("contract-guard", "Контракт проекта перестал ловить дрейф", case_contract_guard),
    ("matrix-guard", "Матрица совместимости перестала ловить дрейф", case_matrix_guard),
    ("hero-path-guard", "Сквозная цепочка перестала проверять отчёт", case_hero_path_guard),
    ("evidence-index-guard", "Индекс доказательств перестал ловить дрейф",
     case_evidence_index_guard),
    ("proof-hole",     "Пруф-чекер: правило hole",          case_proof_checker_hole),
    ("simd8-masking",  "SIMD-8: полосное маскирование",      case_simd8_masking),
    ("mcp-selftest",   "MCP: конфликт T⊔F схлопнут в T",    case_mcp_server),
    ("kern-guard",     "окно №18: kern_guard не вызывает сканер -> гейт обязан покраснеть", case_kern_guard),
    ("contracts",      "Контракты: нарушение объявлено доказанным", case_contracts),
    ("vacuous-requires", "Контракты: вакуумное requires = «доказано»", case_vacuous_requires),
    ("contract-lock",  "Контракты: ослабление спецификации не замечено", case_contract_lock),
    ("contract-lock-coarse", "Замок: критерий покрытия снова «содержит @kern:» -> красный", case_contract_lock_coarse),
    ("xray-ext-silent", "xray: граница по расширениям снова молчаливая -> красный", case_xray_ext_silent),
    ("oracle-dtmc-wrong", "DTMC-оракул: аналитика ядра неверна -> симуляция ловит", case_oracle_dtmc_wrong),
    ("oracle-redos-missed", "ReDoS-оракул: ядро не видит вложенный квантор -> реальный движок ловит", case_oracle_redos_missed),
    ("diff-equiv",     "Рефакторинг: расхождение объявлено эквивалентным", case_diff_equiv),
    ("query-kind-leak", "Правило посылок применено к equivalence -> красный", case_query_kind_leak),
    ("anti-self-deception-fixture", "Якорь мутации исчез -> гейт красный", case_anti_self_deception_fixture),
    ("self-verify",    "Самоверификация: контракт своего кода сломан", case_self_verify),
    ("edge-cases",     "Парсер: крайняя форма перестала разбираться", case_edge_cases),
    ("trace-check",    "Ступень 2: расхождение перестало ловиться", case_trace_check),
    ("ai-demo",        "стенд «ИИ против KERN»: чит перестал ловиться", case_ai_demo),
    ("audits",         "Аудиты: раннер перестал видеть ядро", case_audits),
    ("sarif-output",   "SARIF: находки выброшены из отчёта", case_sarif_output),
    ("contracts-json", "JSON контрактов: функции выброшены из отчёта", case_contracts_json),
    ("hook-gate",      "Git-шлюз: сломанный контракт пропущен", case_hook_gate),
    ("slsa-bad-sig",   "SLSA: Ed25519-подпись аттестата подменена", case_slsa_bad_sig),
    ("codec-dispatch",  "Кодеки: сжатый объект как raw",        case_codec_dispatch),
    ("model-negative",  "Контрпример: (- N) не свёрнут",      case_model_negative),
    ("contracts-branches", "Ветвления: if отброшен",           case_contracts_branches),
    ("kimg-deflate",    "Сжатие: --deflate не сжимает",     case_kimg_deflate),
    ("skip-exit-n",     "kernx: SKIP (exit 2) -> F вместо N",  case_skip_exit_n),
    ("version-consistency", "Версия: баннер != --version",      case_version_consistency),
    ("proof-binding",  "Пруф-чекер: привязка посылок",        case_proof_checker_binding),
    ("disasm",        "diff-disasm: потеря функции",           case_disasm_dce),
    ("core-gate",     "Врата Истины (e=1 без чекера)",         case_core_invariant),
    ("golden",        "Merkle эталонного образа",              case_golden_merkle),
    ("slsa",          "SLSA: хэш бинарника",                   case_slsa_hash),
    ("grep-arrays",   "греп-фильтр: исчезли ARRAY-тесты",      case_grep_vacuity),
    ("grep-litmus",   "греп-фильтр: исчезли LITMUS-тесты",     case_grep_vacuity_litmus),
    ("attack",        "демонстратор атак: обход Врат",         case_attack_regression),
    ("smt-bench",     "SMT-бенчмарк: несовпадение ожидания",   case_smt_bench),
    ("stress-thresh", "порог стресса связан с кодом возврата", case_stress_threshold),
    ("build-syntax",  "сборка не является no-op",              case_build_syntax),
    ("chc-theory",    "CHC/Horn: ложный «баг найден»",         case_chc_theory),
    ("dtmc-theory",   "DTMC: стохастичность всегда ложна",     case_dtmc_theory),
    ("cegis-theory",  "CEGIS: перебор только k=0",             case_cegis_theory),
    ("nra-theory",    "NRA: линейная логика вместо нелинейной", case_nra_theory),
    ("align-inv",     "Эшелон 1: isStrictlyAligned всегда истинна", case_align_invariant),
    ("adversarial-payload",   "Подмена payload (SHA-256)",      case_adversarial_payload),
    ("evidence-propagates", "Свидетельства: провал подпроверки",   case_evidence_propagates),
    ("telemetry-detects", "Телеметрия: балл за провал Lean",       case_telemetry_detects),
    ("guardrail-verdict", "Guardrail: опровергнутое как доказанное", case_guardrail_refuted_as_proved),
    # ПОЛНЫЕ режимы используют ТОТ ЖЕ скрипт, что быстрые (общая логика
    # начисления/проброса) -> проверяем быстрым прогоном, чтобы canfail
    # не длился лишний час. Это зафиксировано явно, а не «предполагается».
    ("evidence-full",  "Свидетельства (полный режим): тот же скрипт", case_evidence_propagates),
    ("telemetry-full", "Телеметрия (полный режим): тот же скрипт",    case_telemetry_detects),
    ("pool-limit",    "Эшелон 3: лимит пула не соблюдается",     case_pool_limit),
    ("strings-theory", "Строковая теория: подмена needle",       case_strings_theory),
    ("noninterf",     "Невлияние: утечка не регистрируется",    case_noninterference_taint),
    ("perf-threshold", "K2: порог безопасного чтения",          case_perf_threshold),
    ("kern-invariant", "K2: инвариант Врат в kern_bench",       case_gate_invariant_stress),
    ("redos-vuln",    "ReDoS: вложенный квантор не распознан",   case_redos_vuln),
    ("concolic-victim", "Конколика: подмена цели",              case_concolic_victim),
    ("absint-inv",    "Абстрактная интерпретация: инвариант",    case_absint_inv),
    ("oracle-absint-unsound", "absint-оракул: widen теряет границу -> реальный цикл вне интервала", case_oracle_absint_unsound),
    ("oracle-chc-falseproof", "CHC-оракул: постусловие тривиально -> ложное доказательство", case_oracle_chc_falseproof),
    ("oracle-string-falseaccept", "оракул путей: .. не ловится -> канарейка вне корня читается", case_oracle_string_falseaccept),
    ("oracle-noninterference-missed", "оракул невмешательства: утечка времени не регистрируется -> живой замер ловит", case_oracle_noninterference_missed),
    ("attest-sign",   "Аттестация: подпись не проверяется",      case_attest_sign),
    ("attest-sig-missing", "Аттестат: подписи нет -> проверка падает",
     case_attest_sig_missing),
    ("secret-in-tree", "Секреты: ключ в файле -> скан падает",
     case_secret_in_tree),
    ("nondeterministic", "Вердикт недетерминирован -> проверка падает",
     case_nondeterministic),
    ("changelog-drift", "Версия без раздела CHANGELOG -> падает",
     case_changelog_drift),
    ("lean-pin-drift", "Тулчейн не совпал с замком -> падает",
     case_lean_pin_drift),
    ("trust-docs-missing", "Нет документов доверия -> падает",
     case_trust_docs_missing),
    ("perf-regression", "Регресс производительности -> падает",
     case_perf_regression),
    ("citations-unknown-key", "Нет источника -> ссылки не резолвятся",
     case_citations_unknown_key),
    ("axes-law-break", "timeout объявлен F -> законы осей падают",
     case_axes_law_break),
    ("ledger-retract-break", "retract не снимает конфликт -> падает",
     case_ledger_retract_break),
    ("graph-parity-break", "Графы разошлись -> паритет падает",
     case_graph_parity_break),
    ("kimg-flag-policy", "REQUIRED-флаг не отвергается -> падает",
     case_kimg_flag_policy),
    ("cache-key-13", "ключ кэша теряет поле -> падает",
     case_cache_key_13),
    ("kimg-cli", "CLI не падает на чужом файле", case_kimg_cli),
    ("kimg-endianness", "BE не отличается от версии -> падает",
     case_kimg_endianness),
    ("kernfs-no-mmap", "no-mmap не копирует -> падает",
     case_kernfs_no_mmap),
    ("kernx-shared-fuel", "топливо на прогон -> падает",
     case_kernx_shared_fuel),
    ("quixbugs-replay-break", "Лог требует больше, чем есть -> падает",
     case_quixbugs_replay_break),
    ("codecheck-fp", "Buggy file declared clean -> FP -> gate red",
     case_codecheck_fp),
    ("conformance-break", "One requirement broken -> exam must fail",
     case_conformance_break),
    ("lean-zig-bridge-blind", "Мост Lean<->Zig: сломанный joinK обязан покраснить гейт",
     case_lean_zig_bridge_blind),
    ("advisory-fold", "Advisory counted as proven -> gate red",
     case_advisory_fold),
    ("llms-drift", "Stale number in llms.txt -> gate red",
     case_llms_drift),
    ("status-drift", "Stale number in docs/STATUS.md -> gate red",
     case_status_drift),
    ("charter-law-break", "Broken charter law -> gate red",
     case_charter_law_break),
    ("freshness-stale", "Stale test count in evidence log -> gate red",
     case_freshness_stale),
    ("temp-isolation", "New unisolated /tmp path -> gate red",
     case_temp_isolation),
    ("journal-parity", "A defect record missing from the EN journal -> gate red",
     case_journal_parity),
    ("journal-orphan", "A record's sub-row attributed to another record -> gate red",
     case_journal_orphan),
    ("allman-style", "Allman `{` on the next line stops being recognised -> gate red",
     case_allman_style),
    ("bound-guards", "The `continue` guard stops narrowing the path -> gate red",
     case_bound_guards),
    ("evm-fundef", "`define-fun` from the SMT header stops loading -> gate red",
     case_evm_fundef),
    ("charter-text", "Charter prose lags the checker's measurement -> gate red",
     case_charter_text),
    ("docs-map-gap", "A document drops out of the docs map -> gate red",
     case_docs_map_gap),
    ("readme-link", "README links a document that does not exist -> gate red",
     case_readme_link),
    ("sabotage-guard", "маркер диверсии в рабочем дереве -> гейт красный",
     case_sabotage_guard),
    ("orphan-gates", "гейт выкинут из ci.sh -> осиротевших целей больше",
     case_orphan_gates),
    ("tools-laws", "закон на своей функции нарушен -> гейт красный",
     case_tools_laws),
    ("release-assets", "порог мёртвых тегов ослаблен -> гейт красный",
     case_release_assets),
    ("playground", "подпись песочницы не по тем байтам -> гейт красный",
     case_playground),
    ("vacuous-test", "детектор пустых тестов отключён -> гейт красный",
     case_vacuous_test),
    ("head-to-head", "порог стенда дуэли ослаблен -> гейт красный",
     case_head_to_head),
    ("tuple-macros", "#705 макрос conserves_sum отключён -> гейт красный",
     case_tuple_macros),
    ("artifact-offline", "README version diverges from the built binary -> gate red",
     case_artifact_offline),
    ("casetarget-gap", "A case exists but is missing from CASE_TARGET -> gate red",
     case_casetarget_gap),
    ("cwe-twins", "A `good` twin stops being provable (FP) -> gate red",
     case_cwe_twins),
    ("ai-traps", "A vacuity trap stops being a trap -> gate red",
     case_ai_traps),
    ("quixbugs-diff", "The control half becomes vacuous -> gate red",
     case_quixbugs_diff),
    ("clike-diff-routing", "C-like routing removed -> the tool crashes -> gate red",
     case_clike_diff_routing),
    ("real-cases", "A capability loses the `bad` half -> gate red",
     case_real_cases),
    ("inline-hygiene", "Name hygiene removed -> false PROVEN -> gate red",
     case_inline_hygiene),
    ("smtlib-tamper", "`:status` flipped -> nothing to compare -> gate red",
     case_smtlib_tamper),
    ("smtlib-proof-exit", "`(exit)` not stripped -> no proof requested -> red",
     case_smtlib_proof_exit),
    ("smtlib-proof-depth", "Nesting limit back to 4096 -> official proof refused -> red",
     case_smtlib_proof_depth),
    ("smtlib-proof-partial", "`[PROOF VERIFIED]` printed with trusted steps -> red",
     case_smtlib_proof_partial_label),
    ("smtlib-read-limit", "Read limit back to 1 MB -> task silently skipped -> red",
     case_smtlib_read_limit),
    ("svcomp-witness-drop", "A confirmed witness is discarded -> false admission -> red",
     case_svcomp_witness_drop),
    ("native-zig-ast-drop", "Overflow obligation for plain `+` dropped -> gate red",
     case_native_zig_ast_drop),
    ("zig-guard", "Unnamed refusal from a wrong Zig compiler -> gate red",
     case_zig_guard),
    ("foreign-verdicts", "Guarded core declared safe -> verdict class lost -> gate red",
     case_foreign_verdicts),
    ("native-theories-file-drop", "Solver verdict ignored -> risk not refuted -> gate red",
     case_native_theories_file_drop),
    ("mbpp-xray-blindspot", "Division-by-zero accusation dropped -> blindspot lost -> red",
     case_mbpp_xray_blindspot),
    ("xray-overflow", "Literal type no longer by value -> miss -> gate red",
     case_xray_overflow),
    ("cli-help-parity", "A command cut from `kernc --help` -> gate red",
     case_cli_help_parity),
    ("flake", "A never-green target must turn the flake gate red",
     case_flake),
    ("lang-semantics", "A language missing from VALUE_SEMANTICS -> gate red",
     case_lang_semantics),
    ("arith-semantics", "Naive `div` instead of floor/truncation -> gate red",
     case_arith_semantics),
    ("arith-unary", "`abs` without a sign branch stops matching the language -> gate red",
     case_arith_unary),
    ("lang-fields", "A language property taken from literals instead of the table -> gate red",
     case_lang_fields),
    ("evm-lang", "The `@kern:lang` directive stops setting the language -> gate red",
     case_evm_lang),
    ("c-types", "Raw C return type -> overflow obligation silently dropped -> gate red",
     case_c_types),
    ("div-guards", "Divisor obligation ignores active guards -> gate red",
     case_div_guards),
    ("pytest-blind", "A weakened contract lets a mutant survive kern -> gate red",
     case_pytest_blind),
    ("translator-diff", "Truncated division reverts to floor (#349) -> gate red",
     case_translator_diff),
    ("claims-audit", "Stale numeric claim in a document -> gate red",
     case_claims_audit),
    ("evidence-untracked", "Evidence file present on disk but not in git -> gate red",
     case_evidence_untracked),
    ("arith-zig-ref", "Adapters diverge from Zig @divTrunc/@divFloor -> gate red",
     case_arith_zig_ref),
    ("xray-asi", "Brace-less ASI if swallows the rest -> false DEAD BRANCH",
     case_xray_asi),
    ("xray-assert-guard", "`assert len(x)==1` no longer a path guard -> false BOUNDS PATH",
     case_xray_assert_guard),
    ("xray-bounds-note", "A `while` body loses `notes` -> N counted as a finding (#469b)",
     case_xray_bounds_note),
    ("audits-mem-cap", "Memory cap removed -> subprocess growth goes unnoticed (#470)",
     case_audits_mem_cap),
    ("xray-guard-else", "Python `else` scanned with the WRONG guard -> false CRASH PATH (#471a)",
     case_xray_guard_else),
    ("xray-while-guard", "`while` condition not a guard in the C-like path -> false CRASH PATH (#471b)",
     case_xray_while_guard),
    ("xray-float-skip", "f64 falls back into i64 -> false division-by-zero (#472)",
     case_xray_float_skip),
    ("evidence-trust", "`PROVEN` loses the trusted-step count (#474)", case_evidence_trust),
    ("multi-ensures", "Несколько @kern:ensures снова «последняя выигрывает» (#B1)",
     case_multi_ensures),
    ("mcp-all-tools", "Инструмент MCP теряет флаг в диспетчере kerna (#B4)",
     case_mcp_all_tools),
    ("xray-precision", "A guard is dropped -> a FALSE accusation on clean code (#475)",
     case_xray_precision),
    ("spawn-timeout", "A subprocess loses its timeout -> the gate can hang forever (#477)",
     case_spawn_timeout),
    ("abi-json", "Human log leaks into the ABI stdout -> consumers cannot parse (#483)",
     case_abi_json),
    ("action-doctor", "Action: доктор снят -> PR-гейт зелёный на неполном дистрибутиве",
     case_action_doctor),
    ("pilot-gate-blind", "Пилот 8-в-1: PR-гейт перестал блокировать регресс -> красный",
     case_pilot_gate_blind),
    # #538: стенд доказательства ВСЕХ способностей — обязан краснеть, если его
    # собственный двусторонний контроль перестал ловить расхождение.
    ("prove-all-real-blind", "Стенд 32 проверок: двусторонний контроль ослеп -> красный",
     case_prove_all_real_blind),
    # #562: индекс квитанций — обязан краснеть, если заявление осталось без файла.
    # #568: закон проекта — обязан краснеть, если закон в KERN.md стал ложным.
    ("project-spec-blind", "Закон проекта KERN.md: ложный закон -> красный",
     case_project_spec_blind),
    ("receipts-blind", "Индекс квитанций: заявление без файла-доказательства -> красный",
     case_receipts_blind),
    ("capability-map", "The generated capability map diverges from the registry (#485)",
     case_capability_map),
    ("kern-scan", "The one-button passport calls style SMELL a threat (#489)",
     case_kern_scan),
    ("license-header", "A file claims the OLD licence while the repo says AGPL (#493)",
     case_license_header),
    ("mutate-log", "The mutation log declares success with a non-zero RC (#487)",
     case_mutate_log),
    ("kerna", "The packaged binary loses the doctor: silent zero instead of rc=2 (#494)",
     case_kerna),
    ("pcc-demo", "A forged certificate is accepted without a solver (#488)",
     case_pcc_demo),
    ("hypotheses-write", "Explanation writes to the source -> gate red",
     case_hypotheses_write),
    ("hypotheses-nonproof", "Unproven hypothesis reported -> gate red",
     case_hypotheses_nonproof),
    ("localize-core", "UNSAT-core: конфликт не распознан",       case_localize_core),
    ("sim-invariant", "Симуляция I2: чтение возвращает пусто",   case_sim_invariant),
    ("proof-check",   "Проверка доказательств: без отрицания",   case_proof_check),
    ("verify-cli",    "CLI verify: Merkle всегда не совпал",     case_verify_cli),
    ("prove-cli",     "CLI prove: мост всегда ToolError",       case_prove_cli),
    ("registry-fuse", "K5: предохранитель ловит новую цель",     case_registry_fuse),
    ("registry-dup-numbers", "K5b: предохранитель ловит ДУБЛИКАТ номера дефекта", case_registry_dup_numbers),
    ("evidence-guard", "#88: предохранитель ловит ВНЕШНЮЮ правку во время прогона", case_evidence_guard),
    ("c-abi-null", "C-ABI: NULL-указатель -> SIGSEGV (защита обязана ловить)", case_c_abi_null),
    ("c-abi-hash", "C-ABI: хэш не всего входа ловится КОНСТАНТОЙ эталона", case_c_abi_hash),
    ("semantic-gap",  "Эшелон 4: sorry в Lean-файле",           case_semantic_gap),
    ("test-pool",     "Цель test-pool: лимит пула",             case_test_pool_target),
    ("test-align",    "Цель test-align: выравнивание",          case_test_align_target),
    ("test-fault",    "Цель test-fault: SIGBUS-обработчик",     case_test_fault_target),
    ("coverage",      "Покрытие решений: счётчик не растёт",     case_coverage_counter),
    ("test-next",     "KERN-Next: status всегда T",              case_test_next),
    ("deal",          "DbC: ложное постусловие стало верным",    case_deal_contracts),
    ("os-stress",     "Ресурсы ОС: лимит вывода снят",          case_os_stress),
    ("flood",         "Флуд: воркер не считает успехи",         case_flood),
    ("bench",         "Цель bench: инвариант Врат",             case_bench_target),
    ("stress",        "Цель stress: закон Белнапа",              case_stress_target),
    ("theories",      "Цель theories: CHC-теория",               case_theories_target),
    ("model-verify",  "Модель: ложный ассерт объявлен верным",    case_model_verify_spurious),
    ("lia-soundness",  "LIA: незвучивый решатель ловится гейтом",  case_lia_soundness),
    ("proof-tamper",   "ФАЗЗЕР: подделка вывода ловится чекером",  case_proof_tamper),
    ("json-contract",  "КОНТРАКТ --json: машина не должна получить ложный вердикт", case_json_contract),
    ("tree-lock",      "ЗАМОК: гонка патчащих дерево запрещена",    case_tree_lock),
    ("binary-audit",   "АУДИТ: AVX2/NX/латентность измеряются",     case_binary_audit),
    ("bitrot-chaos",   "BIT-ROT: порча данных в .kimg ловится",      case_bitrot_chaos),
    ("pcc-check",      "PCC: подделка сертификата отвергается",    case_pcc_check),
    ("scorecard-check", "ТРАСТ-КАРТОЧКА: паспорт == пересчёт", case_scorecard),
    ("ecosystem-check", "Внешние каталоги: манифесты MCP == tools/list", case_ecosystem),
    ("xray-check",     "XRAY: находки без аннотаций",           case_xray_check),
    ("gen-tests-check","SBST: сгенерированные тесты проходят",    case_gen_tests_check),
    ("simplify-check",  "SIMPLIFY: эквивалентность доказана",      case_simplify_check),
    ("bounds-check",    "BOUNDS: границы arr[i] проверены",       case_bounds_check),
    ("loop-check",      "LOOPS: инвариант и остановка циклов",   case_loop_check),
    ("polyglot-7-check", "ПОЛИГЛОТ: 7 языков (.ts/.js/.go) + Sorbet-типы", case_polyglot7_check),
    ("presets-check",  "ПРЕСЕТЫ: нарушение однословного пресета ловится", case_presets_check),
    ("double-spend-check", "ГОНКА: двойное списание поймано", case_double_spend_check),
    ("ffi-bridge-check", "FFI: усечение i32/u32 поймано",   case_ffi_bridge_check),
    ("sql-policy-check", "RLS: обход изоляции тенантов пойман",  case_sql_policy_check),
    ("pricing-matrix-check", "ТАРИФЫ: дыра/конфликт пойманы",   case_pricing_matrix_check),
    ("anti-cheat-check", "ЧИТЫ: 5 классов поймано",            case_anti_cheat_check),
    ("mcp-audit-check", "MCP: инъекция/rug-pull пойманы",     case_mcp_audit_check),
    ("noninterference-check", "SECRET: утечка поймана",          case_noninterference_check),
    ("belnap-swarm-check", "РОЙ: JOIN_K(T,F)=B проверен",           case_belnap_swarm_check),
    ("belnap-check", "окно №2: andT подменён -> kernc belnap расходится с моделью пар", case_belnap_check_cli),
    ("full-spectrum-check", "окно №5: ожидание карточки корпуса подменено -> гейт обязан покраснеть", case_full_spectrum_check),
    ("unsat-core", "окно №6: маркер [UNSAT CORE] подменён -> гейт обязан покраснеть", case_unsat_core_cli),
    ("heal-index", "окно №7: маркер ремонта индекса подменён -> гейт обязан покраснеть", case_heal_index),
    ("xray-none", "окно №9: арифметика исключена из детектора None -> гейт обязан покраснеть", case_xray_none),
    ("live-replay", "окно №16: замок строки резолвера ослаблен -> гейт обязан покраснеть", case_live_replay),
    ("law-hunter", "окно №78: невидимый производный PartialEq выпал из детектора -> гейт обязан покраснеть", case_law_hunter),
    ("z3-alloc", "ствол z3-alloc: генератор свидетелей молчит -> парные самотесты обязаны покраснеть", case_z3_alloc),
    ("action-firewall-check", "FIREWALL: 200/422/409 проверены",      case_action_firewall_check),
    ("rag-conflict-check", "RAG: ядро конфликта найдено",         case_rag_conflict_check),
    ("rlvr-oracle-check", "RLVR: +1/-1/-2 проверены",              case_rlvr_oracle_check),
    ("audit-repo-check", "AUDIT-REPO: паспорт + HTML",            case_audit_repo_check),
    ("bug-hunt-check", "TROPHIES: трофеи 8/8",                   case_bug_hunt_check),
    ("html-canvas-check", "CANVAS: холст автономен",                case_html_canvas_check),
    ("fuzz-corpus-check", "FUZZ: 0 паник, детерминизм",          case_fuzz_corpus_check),
    ("wasm-check", "WASM: экспорты + No-Bloat",                case_wasm_check),
    ("kimg-grep-check", "KIMG: 3 исхода grep",                  case_kimg_grep_check),
    ("dst-check", "DST: сериализуемые сбои",                    case_dst_check),
    ("homeostatic-heal-check", "Гомеостаз: F -> патч -> T",         case_homeostatic_heal_check),
    ("proven-regressions-check", "Регрессии: длина/ветви/lockstep",   case_proven_regressions_check),
    ("dag-budget-check", "DAG #345: бюджет останавливает и называет",  case_dag_budget),
    ("en-surface-check", "#769: кириллица в прозе EN-витрины",      case_en_surface),
    ("opt-diff-check", "OPT: Debug == RS == Small",              case_opt_diff_check),
    ("concolic-check", "CONCOLIC: живые запуски + Z3",            case_concolic_check),
    ("translation-val-check", "TV: asm -O2 == spec",                    case_translation_val_check),
    ("evo-fuzz-check", "EVO: 0 паник / 0 ложных допусков",         case_evo_fuzz_check),
    ("parser-security-check", "PARSER: подделка/алиасы",                case_parser_security_check),
    ("hadamard-check", "HADAMARD: SAT N=2,4 / UNSAT N=3",              case_hadamard_check),
    ("arbitrage-check", "АРБИТРАЖ: дробление платежа выгоднее целого",  case_arbitrage_check),
    ("state-inv-check",  "STATE: инвариант состояния сохранён",   case_state_inv_check),
    ("float-nan-check", "FLOAT: IEEE-754 NaN, trusted: 0",        case_float_nan_check),
    ("string-contracts-check", "STRINGS: QF_S, trusted: 0",      case_string_contracts_check),
    ("audit",         "Цель audit: строковая теория",            case_audit_target),
    ("smt-stress",    "Цель smt-stress: NRA-логика",             case_smt_stress_target),
    ("memcheck",      "Утечка памяти (GPA/ReleaseSafe)",         case_memcheck_ubsafe),
    ("fd-check",      "Ресурсы ОС: утечка дескриптора",          case_fd_check),
    ("ubsafe",        "ReleaseSafe: переполнение без проверки",  case_ubsafe),
    ("mutate",        "Мутатор: ложный вердикт",                case_mutate),
    ("fuzz-1m",       "Фаззинг AST: паника в парсере",           case_fuzz_1m),
    ("cert",          "Пакет квалификации: файл обнулён",        case_cert),
    ("attest-key",    "Ключ владельца: несуществующий путь",     case_attest_key),
    ("audit-manifest","Манифест: битый эталонный образ",        case_audit_manifest),
    ("chc-bench",     "CHC-бенчмарк: неверное ожидание",         case_chc_bench),
    ("probe",         "Семантический дайджест: недетерминизм",    case_probe),
    ("portable-bench","Кросс-компилятор: вырожденный acc",       case_portable_bench),
    # --- МЕТА-КОНТРОЛЬ (K4): проверка САМОГО харнесса ---------------------
    # Подсовываем заведомо БЕЗОПАСНУЮ правку (комментарий, семантику не
    # меняет). Цель ОБЯЗАНА остаться зелёной, и харнесс ОБЯЗАН это увидеть
    # и сказать «ВАКУУМНА». Если харнесс вместо этого скажет «PASS» —
    # значит он сломан и ВСЕ остальные доказательства фиктивны.
    ("sanity-control", "МЕТА: харнесс обязан поймать вакуум",   case_sanity_control, True),
    # K4, второй уровень: ломаем САМ ВЕРДИКТ и требуем, чтобы self-test упал.
    ("meta-verdict",  "МЕТА-2: сломанный вердикт ловится",      case_meta_broken_verdict),
    ("xray-nested-branch", "#401: ветвь не учтена -> ложный DEAD BRANCH", case_xray_nested_branch),
    ("xray-skip-reasons",  "#400: причина пропуска не записана",          case_xray_skip_reasons),
    ("mutation-lock",  "шаг 7: маркер мутации оставлен -> гейт обязан покраснеть", case_mutation_lock),
    ("l5-duel", "полигон 4: чит в честном файле -> дуэль L5 обязана покраснеть", case_l5_duel),
    ("kernx-polygon5", "полигон 5: снят F-код -> конфликт Белнапа исчезает -> гейт обязан покраснеть", case_kernx_polygon5),
]


def verdict(rc: int, expect_vacuous: bool) -> tuple:
    """ЧИСТАЯ функция вердикта харнесса. Выделена, чтобы её можно было
    ПРОВЕРИТЬ (K4): сломанный вердикт = все доказательства фиктивны.

    Возвращает (is_pass: bool, kind: str).
    """
    if expect_vacuous:
        # Мета-контроль: правка безопасна, цель ОБЯЗАНА остаться зелёной.
        if rc == 0:
            return True, "META_OK"        # харнесс корректно увидел вакуум
        return False, "META_FALSE_ALARM"  # ложное срабатывание
    if rc != 0:
        return True, "NOT_VACUOUS"        # проверка покраснела — она работает
    return False, "VACUOUS"               # поломка внесена, цель зелёная — ВАКУУМ


def selftest() -> int:
    """K4: самопроверка ЛОГИКИ харнесса на синтетических входах.

    Без неё «харнесс работает» — такое же голословное утверждение, как
    `RC=0` у любой другой проверки.
    """
    cases = [
        # (rc, expect_vacuous, ожидаемый is_pass, что проверяем)
        (1, False, True,  "цель покраснела -> PASS (не вакуумна)"),
        (0, False, False, "цель зелёная при поломке -> FAIL (ВАКУУМ)"),
        (0, True,  True,  "мета: безопасная правка, цель зелёная -> PASS"),
        (1, True,  False, "мета: безопасная правка, а цель красная -> FAIL"),
    ]
    bad = 0
    for rc, ev, want, what in cases:
        got, kind = verdict(rc, ev)
        mark = "OK" if got == want else "ПРОВАЛ"
        if got != want:
            bad += 1
        print(f"  [{mark}] rc={rc} expect_vacuous={int(ev)} -> {kind:16s} | {what}")
    print(f"\nСАМОПРОВЕРКА ХАРНЕССА: {'ПРОЙДЕНА' if bad == 0 else 'ПРОВАЛЕНА'}")
    return 1 if bad else 0


def guard_dirty_faultable() -> int:
    """🔴 ДЕФЕКТ #63 / #71: ПРЕДУПРЕЖДЕНИЕ о «грязных» FAULTABLE-файлах.

    ИСТОРИЯ. Изначально харнесс восстанавливал файлы через
    `git checkout -- <файл>`, поэтому незакоммиченные правки разработчика
    УНИЧТОЖАЛИСЬ молча. Дефект найден на практике: во время работы над
    BLAKE3-диспетчеризацией `make evidence` запустил canfail, и правки в
    `src/core/kimg_reader.zig` + `src/core/kimg_writer.zig` были стёрты.

    ТЕКУЩЕЕ ПОВЕДЕНИЕ (дефект #71 исправлен). Откат идёт из БАЙТОВОГО
    СНИМКА, снятого НА СТАРТЕ прогона (`ORIG_SNAPSHOT`), а `git checkout`
    в коде не используется вовсе. Снимок включает незакоммиченные правки,
    поэтому они ПЕРЕЖИВАЮТ прогон (доказано экспериментом: sha256 файла
    до и после совпал). Отказывать в запуске больше незачем.

    Функция оставлена как ИНФОРМАЦИОННАЯ: она печатает список грязных
    FAULTABLE-файлов, чтобы разработчик понимал, что попадёт в `git add -A`
    после прогона. Возвращает 1, если такие файлы есть (вызывающий код
    только предупреждает, а не отказывает).
    """
    dirty = []
    for f in FAULTABLE:
        p = ROOT / f
        if not p.exists():
            continue
        r = subprocess.run(["git", "status", "--porcelain", "--", f],
                           cwd=str(ROOT), capture_output=True, text=True, timeout=900)
        if r.stdout.strip():
            dirty.append(f)
    if not dirty:
        return 0
    print("=" * 70)
    print("[i] ВНИМАНИЕ: у FAULTABLE-файлов есть незакоммиченные правки:")
    print("=" * 70)
    for f in dirty:
        print(f"    M {f}")
    print("\nЭто НЕ отказ: откат идёт из байтового снимка, снятого СЕЙЧАС,")
    print("поэтому ваши правки переживут прогон (проверено экспериментом).")
    print("Напоминание: после прогона `git add -A` зафиксирует их вместе")
    print("с изменениями харнесса — проверьте diff перед коммитом.")
    return 1


def _case_of_line(lineno: int) -> str:
    """Имя кейса, в теле которого находится строка `lineno` (для диагностики якорей)."""
    import ast as _ast
    # ЗАМЕЧАНИЕ (измерено 2026-12-05, стоило часа): в режиме СКРИПТА `__main__`
    # вызывает `_reexec_in_worktree()`, и вся работа идёт в git-worktree от HEAD.
    # Значит НЕЗАКОММИЧЕННЫЕ правки здесь НЕ ВИДНЫ: `--check-anchors` сверял якоря
    # из HEAD с рабочим деревом и печатал «фантомный» якорь, которого в файле уже
    # нет (`grep -c` = 0), а прямой вызов из импорта отвечал «[OK] 227». Это не
    # дефект, а следствие re-exec: перед проверкой якорей правки надо КОММИТИТЬ.
    src = SELF.read_text(encoding="utf-8")   # #675: путь зафиксирован при импорте
    best = "?"
    for node in _ast.walk(_ast.parse(src)):
        if isinstance(node, _ast.FunctionDef) and node.lineno <= lineno <= (node.end_lineno or node.lineno):
            best = node.name
    return best


def _worktree_sha() -> str:
    """Коммит, на котором реально исполняется проверка (worktree или рабочее дерево)."""
    try:
        return subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                                     text=True, timeout=20).strip()
    except Exception:  # noqa: BLE001 — без git просто скажем «неизвестно»
        return "неизвестном коммите"


def check_anchors() -> int:
    """Проверить, что ВСЕ литеральные якоря canfail применимы к текущим файлам.

    🔴 ЗАЧЕМ (дефект #113, красный CI #68/#69). Кейсы правят файлы
    ЛИТЕРАЛЬНЫМИ подстроками. Как только код вокруг якоря меняется
    (пересборка релиза обновила хеш в README, релиз сменил версию в
    `main.zig`, рефакторинг заменил `r.returncode` на `rc`), `patch()` падает
    «подстрока не найдена», и ВЕСЬ шаг CAN-FAIL краснеет — при том что ни одна
    проверка проекта нарушена не была. Полный прогон идёт ~15 минут, а узнать
    об этом хочется за секунду, а не в конце.

    Якоря разбираются СТАТИЧЕСКИ (AST) и сверяются с файлами. Якоря, которые
    вычисляются в рантайме (`readme_hash_anchor()`, `kern_version_anchor()`),
    пропускаются — они не могут «устареть».
    """
    import ast as _ast
    src = Path(__file__).read_text(encoding="utf-8")
    bad: list[tuple[str, int, str]] = []
    total = 0
    for node in _ast.walk(_ast.parse(src)):
        if not (isinstance(node, _ast.Call) and isinstance(node.func, _ast.Name)
                and node.func.id == "patch" and len(node.args) >= 2):
            continue
        p, o = node.args[0], node.args[1]
        if not (isinstance(p, _ast.Constant) and isinstance(o, _ast.Constant)
                and isinstance(p.value, str) and isinstance(o.value, str)):
            continue
        total += 1
        t = ROOT / p.value
        if not t.exists():
            bad.append((p.value, node.lineno, "ФАЙЛА НЕТ"))
        elif o.value not in t.read_text(encoding="utf-8", errors="replace"):
            bad.append((p.value, node.lineno, o.value[:64]))
    if bad:
        print("[!] ЯКОРЯ НЕ ПРИМЕНИМЫ — кейсы ОШИБНУТСЯ (дефект #113):")
        for f, ln, frag in bad:
            # ДИАГНОСТИКА ПЕРЕПИСАНА (2026-11-30, стоили полчаса): печаталось только
            # «target: <текст якоря>», и было непонятно, чей это текст и какой кейс
            # сломан. Теперь печатается кейс, файл кейса, номер строки и САМ ЯКОРЬ,
            # плюс первая строка цели для сравнения.
            print(f"      КЕЙС: {_case_of_line(ln)}  (canfail.py:{ln})")
            print(f"      ЦЕЛЬ: {f}")
            print(f"      ЯКОРЬ, которого нет в цели: {frag!r}")
            _t = ROOT / f
            if _t.is_file():
                print(f"      ФАЙЛ ЦЕЛИ начинается так: "
                      f"{_t.read_text(encoding=chr(34)+chr(117)+chr(116)+chr(102)+chr(45)+chr(56)+chr(34), errors=chr(34)+chr(114)+chr(101)+chr(112)+chr(108)+chr(97)+chr(99)+chr(101)+chr(34)).splitlines()[0][:60]!r}")
        print("      Поправьте якорь под текущий код ЛИБО сделайте его "
              "динамическим (см. readme_hash_anchor).")
        return 1
    # ЯВНО НАЗЫВАЕМ, ЧТО ПРОВЕРЯЛОСЬ (2026-11-30, стоили полчаса): canfail может
    # исполняться в git-worktree от HEAD, и тогда правки в рабочем дереве НЕ ВИДНЫ.
    # Без этой строки отчёт выглядит свежим, а относится к коммиту.
    _sha = _worktree_sha()
    print(f"[OK] якоря применимы: {total} литеральных "
          f"(динамические проверяются в рантайме); проверено на {_sha}")
    return 0



def _refuse_dirty_src():
    """ДЕФЕКТ #156: не стартовать поверх ГРЯЗНОГО `src/`.

    Патчащий дерево прогон поверх чужих незакоммиченных правок рискует
    откатить их своим снимком (класс #71/#116) и, как показал инцидент
    f01e8fc, оставить диверсию в коммите.
    """
    # ДЕФЕКТЫ #168/#170: маркеры инъекций в src/ = прогон НЕДОПУСТИМ
    _ig = os.path.join(os.path.dirname(os.path.abspath(__file__)), "injection_guard.py")
    if os.path.exists(_ig):
        _r = subprocess.run([sys.executable, _ig], capture_output=True, text=True, timeout=900)
        if _r.returncode != 0:
            sys.stderr.write(_r.stdout)
            sys.stderr.write("[LOCKED] маркеры инъекций/грязный src — откат обязателен (#168/#170).\n")
            return 2
    if os.environ.get("KERN_ALLOW_DIRTY_SRC") == "1":
        return
    try:
        r = subprocess.run(["git", "diff", "--quiet", "--", "src/"], cwd=str(ROOT), timeout=900)
    except (OSError, subprocess.SubprocessError):
        return
    if r.returncode != 0:
        print("[LOCKED] `src/` содержит незакоммиченные правки — патчащий прогон "
              "откатит их своим снимком (#71/#116/#156). "
              "Закоммитьте или задайте KERN_ALLOW_DIRTY_SRC=1.", file=sys.stderr)
        sys.exit(2)


def main():
    _refuse_dirty_src()
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--jobs", type=int, default=1, metavar="N",
                    help="#679: параллельные воркеры (у каждого свой worktree и своя "
                         "доля кейсов). В CI передаётся --jobs 4 (4 ядра раннера). "
                         "Вердикты не меняются: кейсы независимы")
    # ДЕФЕКТ #528: кейсы, требующие ВНЕШНЕГО контура (Lean/Mathlib), нельзя
    # гонять там, где этого контура нет: иначе кейс «покраснел» по чужой
    # причине и НИЧЕГО не доказывает, либо (хуже) зеленеет вакуумно.
    # Поэтому контур ОБЯЗАН назвать, что он пропускает `--skip a,b`, а прогон
    # с `--only`/`--skip` печатает это в сводке.
    ap.add_argument("--skip", default="",
                    help="имена кейсов через запятую, которые НЕ гоняются "
                         "в этом контуре (должны гоняться в другом)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--selftest", action="store_true",
                    help="K4: проверить ЛОГИКУ харнесса на синтетических входах")
    ap.add_argument("--check-anchors", action="store_true",
                    help="быстро проверить, что все якоря canfail применимы "
                         "(дефект #113: устаревший якорь роняет весь шаг CI)")
    ap.add_argument("--allow-dirty", action="store_true",
                    help="совместимость: отказ при грязных FAULTABLE отменён, "
                         "флаг оставлен для обратной совместимости")
    args = ap.parse_args()

    if args.check_anchors:
        return check_anchors()

    if args.selftest:
        return selftest()

    if args.list:
        for c in CASES:
            print(f"  {c[0]:14s} {c[1]}")
        return 0

    # ДЕФЕКТ #63: ПРЕДОХРАНИТЕЛЬ. Харнесс восстанавливает FAULTABLE-файлы через
    # `git checkout --`, поэтому незакоммиченные правки в них будут УТЕРЯНЫ.
    # Отказываемся работать, пока дерево не закоммичено (или явный --allow-dirty).
    # 🔴 ДЕФЕКТ #71: взаимное исключение через fcntl.flock. Ядро снимает
    # блокировку даже при SIGKILL — в отличие от файла-флага (дефект #50),
    # который после аварии остаётся и блокирует все будущие прогоны.
    lock = acquire_run_lock()
    _LOCK_HOLDER.append(lock)  # держим ссылку: иначе GC снимет flock
    if lock == "BUSY":
        print("[!] ОТКАЗ: другой экземпляр canfail.py уже выполняется.")
        print("    Харнесс пишет прямо в рабочие файлы, поэтому два прогона")
        print("    одновременно недопустимы. Дождитесь завершения первого.")
        return 1

    # ПРЕДУПРЕЖДЕНИЕ (не отказ). Дефект #63 отказывал при незакоммиченных
    # правках, потому что откат шёл через `git checkout --`. Теперь откат
    # идёт из байтового снимка, СДЕЛАННОГО С ТЕКУЩЕГО СОСТОЯНИЯ, поэтому
    # незакоммиченные правки переживают прогон — и отказывать незачем.
    rc_guard = guard_dirty_faultable()
    if rc_guard != 0 and not args.allow_dirty:
        print("    Продолжаю: откат идёт из снимка текущего состояния, а не из git.")

    env = dict(os.environ)
    env["PATH"] = (f"{Path.home()}/opt/zig-x86_64-linux-0.17.0:"
                   f"{ROOT}/.venv/bin:{env.get('PATH','')}")
    os.environ.update(env)

    # ШАГ 7 ПЛАНА: МАРКЕР АКТИВНОЙ МУТАЦИИ (`3067a1b` — саботаж ушёл в main).
    # ПОЧЕМУ МАРКЕР, ЕСЛИ УЖЕ ЕСТЬ flock. Блокировка невидима для git и для
    # человека: она мешает ВТОРОМУ прогону, но не мешает закоммитить дерево,
    # пока первый пишет в рабочие файлы. Маркер с PID виден гейту
    # `tools/mutation_lock_check.py` и локальному pre-commit-хуку.
    # УРОК #50 (файл-флаг переживал аварию и блокировал всё) учтён: снимаем в
    # `atexit` при ЛЮБОМ нормальном выходе и при исключении, а гейт РАЗЛИЧАЕТ
    # «мутация в полёте» (PID жив) и «замок остался после аварии» (PID мёртв).
    global _MUTATION_MARKER
    try:
        _MUTATION_MARKER = ROOT / ".git" / "CANFAIL_ACTIVE_MUTATION"
        _MUTATION_MARKER.write_text(
            f"pid={os.getpid()} started={int(time.time())}\n", encoding="utf-8")
        atexit.register(_clear_mutation_marker)
    except OSError:
        _MUTATION_MARKER = None

    print("=" * 70)
    print("KERN: CAN-FAIL — проверка, что проверки СПОСОБНЫ УПАСТЬ")
    print("=" * 70)

    # 🔴 БЫСТРЫЙ ОТКАЗ (дефект #113, красный CI #68/#69): если хоть один якорь
    # устарел, кейс ОШИБНЕТСЯ, и ВЕСЬ шаг CI покраснеет — но только через
    # ~15 минут. Проверяем за секунду и называем файл + фрагмент.
    if check_anchors() != 0:
        return 1

    print("Метод: ломаем инвариант -> цель ОБЯЗАНА покраснеть.\n")

    clean_slate()
    capture_snapshot()   # дефект #71: байтовый снимок = источник истины для отката
    snap = snapshot_faultable()

    ok = bad = meta_bad = skipped = err_bad = dirty_bad = 0
    # ДЕФЕКТ #514: ОТКАЗ ДОЛЖЕН БЫТЬ ВИДЕН БЕЗ ЛОГОВ. В CI по этому прогону
    # видно только «exit code 1» и сводку — имена вакуумных кейсов терялись в
    # 900+ строках вывода (логи GitHub требуют токена). Теперь каждый вакуумный
    # кейс печатается ещё и как АННОТАЦИЯ (`::error`), а аннотации публичны.
    vac_cases: list[tuple[str, str]] = []
    for c in CASES:
        name, desc, fn = c[0], c[1], c[2]
        expect_vacuous = c[3] if len(c) > 3 else False
        _skip_set = {x.strip() for x in (getattr(args, "skip", "") or "").split(",") if x.strip()}
        if name in _skip_set:
            print(f"  [SKIP-CONTOUR] {name:14s} {desc} — гоняется в ДРУГОМ контуре (--skip)")
            skipped += 1
            continue
        if args.only and args.only != name:
            continue
        # #679: ШАРДИРОВАНИЕ для `--jobs N`. Каждый воркер получает свой worktree
        # (`KERN_CANFAIL_WORKTREE`) и свою долю кейсов (`KERN_CANFAIL_SHARD=i/N`).
        # ИЗМЕРЕНО: 258 кейсов × ~9 с = ~39 минут последовательно; на 4 ядрах
        # GitHub Actions это ~10 минут. Вердикты при этом те же — кейсы независимы,
        # а изоляция #630 уже разводит их по разным деревьям.
        _shard = os.environ.get("KERN_CANFAIL_SHARD", "")
        if _shard:
            try:
                _si, _sn = (int(x) for x in _shard.split("/"))
                if _sn > 1 and CASES.index(c) % _sn != _si:
                    continue
            except ValueError:
                pass
        t0 = time.time()
        try:
            with Fault(FAULTABLE):
                cmd = fn()
                if cmd is None:
                    print(f"  [SKIP] {name:14s} {desc} (предусловие не выполнено)")
                    skipped += 1
                    continue
                rc, out = sh_out(cmd, 900)
                # 🔴 ДЕФЕКТ #67 (найден при сверке отчётности): мета-контроль
                # иногда завершался кодом rc=2. Это код ошибки `make` (провал
                # рецепта/сборки), а НЕ семантическое покраснение цели.
                # Причина — конкуренция за кэш Zig сразу после предыдущего
                # кейса. Даём ОДНУ повторную попытку, чтобы не выдавать
                # инфраструктурный сбой за «харнесс сломан».
                if expect_vacuous and rc == 2:
                    time.sleep(1.0)
                    rc, out = sh_out(cmd, 900)
        except subprocess.TimeoutExpired:
            rc, out = 124, "TIMEOUT"
        except Exception as e:
            # 🔴 ДЕФЕКТ #89 (найден на практике): здесь стояло `skipped += 1`,
            # то есть ОШИБКА КЕЙСА молча превращала его в «пропущенный».
            # Симптом: после рефакторинга BLAKE3 шаблон патча в кейсе
            # `sim-invariant` устарел, кейс падал с RuntimeError, попадал в
            # «пропущено 1» — и харнесс отчитывался об УСПЕХЕ, хотя
            # CHECK-цель осталась БЕЗ доказательства «может упасть».
            # Это ровно класс «молчаливо сломанных проверок», против которого
            # построен проект. Теперь ошибка кейса — ЖЁСТКИЙ ПРОВАЛ.
            import traceback
            print(f"  [FAIL] {name:14s} {desc}")
            print(f"         ОШИБКА КЕЙСА: {e}")
            print("         Похоже, шаблон патча устарел после рефактора —")
            print("         сверьте кейс с текущим кодом цели.")
            traceback.print_exc()
            err_bad += 1
            continue
        dt = time.time() - t0
        is_pass, kind = verdict(rc, expect_vacuous)
        if kind == "META_OK":
            print(f"  [PASS] {name:14s} {desc}")
            print(f"         харнесс КОРРЕКТНО увидел вакуум (цель осталась зелёной) за {dt:.0f} с")
            ok += 1
        elif kind == "META_FALSE_ALARM":
            print(f"  [FAIL] {name:14s} {desc}")
            print(f"         ХАРНЕСС СЛОМАН: безопасная правка, а цель покраснела (rc={rc})"
                  f" — ложное срабатывание")
            meta_bad += 1
        elif kind == "NOT_VACUOUS":
            print(f"  [PASS] {name:14s} {desc}")
            print(f"         проверка ПОКРАСНЕЛА (rc={rc}) за {dt:.0f} с — она не вакуумна")
            ok += 1
        else:  # VACUOUS
            print(f"  [FAIL] {name:14s} {desc}")
            print(f"         ВАКУУМНА: поломка внесена, а цель осталась ЗЕЛЁНОЙ (rc=0)!")
            bad += 1
            vac_cases.append((name, desc))

    # --- КОНТРОЛЬ ЦЕЛОСТНОСТИ: харнесс не должен оставлять следов -----------
    dirty = verify_restored(snap)

    # 🔴 ДЕФЕКТ #65: ИСХОДНИКИ ВОССТАНОВЛЕНЫ, А АРТЕФАКТЫ — НЕТ.
    # Харнесс патчит исходник, собирает артефакт и запускает цель. После отката
    # ИСХОДНИК чист, но собранный бинарник/библиотека ОСТАЮТСЯ ПРОПАТЧЕННЫМИ.
    # Симптом (найден на практике): после кейса `guardrail-verdict` прокси
    # продолжал отвечать 200 на опровергнутый контракт, хотя `src/capi.zig` был
    # уже восстановлен — потому что `libkern.so` осталась собранной с диверсией.
    # Теперь: после отката исходников ПЕРЕСОБИРАЕМ артефакты из чистого кода.
    need = _needs_rebuild()
    if not need:
        # #535: кейсы правили только входные данные (`.lean`, `docs/…`, `tools/…`) —
        # артефактов из них не собирается, протухнуть нечему. Печатаем причину, а не
        # «пересобрано» (иначе это была бы ложная строка успеха).
        print("[i] пересборка не требуется: кейсы не меняли исходники артефактов "
              "(`.zig`/`.rs`/`src/`) — пропатченных бинарников быть не может")
    else:
        print(f"[i] пересборка артефактов из восстановленных исходников "
              f"(тронуто {len(need)} файл(ов) сборки)...")
        try:
            rb = subprocess.run([_ZIG_BIN, "build"], cwd=str(ROOT),
                                capture_output=True, text=True, timeout=900)
        except FileNotFoundError:
            print(f"[!] пересборка НЕВОЗМОЖНА: `{_ZIG_BIN}` не найден, а кейсы правили "
                  f"источники артефактов ({need[:3]}) — это провал, а не «пропуск»")
            bad += 1
        else:
            if rb.returncode == 0:
                print("[OK] артефакты пересобраны — пропатченных бинарников не осталось")
            else:
                print("[!] пересборка не удалась:", rb.stderr[-200:])
                bad += 1

    print()
    print("=" * 70)
    if dirty:
        print("[31m[!] ХАРНЕСС ОСТАВИЛ ИЗМЕНЕНИЯ В ДЕРЕВЕ:[0m")
        for f in dirty:
            print(f"      - {f}")
        print("      Это значит, что файла не было в FAULTABLE и откат не сработал.")
        dirty_bad += 1
    else:
        print("[32m[OK] дерево чистое: все правки откачены[0m")
    print(f"ИТОГ: не-вакуумных {ok} | ВАКУУМНЫХ {bad} | ГРЯЗНЫХ {dirty_bad} | "
          f"ЛОЖНЫХ СРАБАТЫВАНИЙ ХАРНЕССА {meta_bad} | "
          f"ОШИБОК КЕЙСОВ {err_bad} | пропущено {skipped}")
    # #514: имена видны БЕЗ логов — аннотации GitHub публичны, а вывод прогона
    # (сотни строк) без токена не читается. Только в Actions, чтобы локальный
    # вывод не засорялся служебными строками.
    #
    # ДЕФЕКТ #679 (найден 2026-12-05 при разборе `FULL_RC=1`): имена печатались
    # ТОЛЬКО в Actions, поэтому локальный ПОЛНЫЙ контур давал обезличенное
    # «ВАКУУМНЫХ 1» и найти виновника по логу было НЕВОЗМОЖНО — `tools/ci.sh`
    # обрезает вывод стадии через `tail`, и 273 кейса в лог не попадают вообще.
    # Диагностика не должна зависеть от того, где запущен прибор.
    for _n, _d in vac_cases:
        print(f"[ВАКУУМНЫЙ КЕЙС] {_n} — {_d}")
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::error title=canfail ВАКУУМНЫЙ кейс::{_n} — {_d}")
        if bad or err_bad or dirty_bad or meta_bad:
            print(f"::error title=canfail ИТОГ::не-вакуумных {ok} | ВАКУУМНЫХ {bad} | "
                  f"ГРЯЗНЫХ {dirty_bad} | ОШИБОК КЕЙСОВ {err_bad}")
    if err_bad:
        print()
        print("🔴 ОШИБКИ КЕЙСОВ — это НЕ «пропуск»: цель осталась без доказательства")
        print("   «может упасть». Обновите устаревшие шаблоны патчей.")
    print("=" * 70)
    # Дефект #89: err_bad обязан ронять прогон (раньше он молча шёл в skipped).
    #
    # ДЕФЕКТ #275 (найден на Ф3): кейс без `return` возвращал None и молча
    # попадал в `skipped` — «пропущено 1» выглядело безобидно, хотя проверка
    # не выполнялась вообще. При ЯВНОМ `--only` пропуск теперь ошибка.
    skip_is_error = bool(args.only) and skipped > 0
    if skip_is_error:
        print()
        print("🔴 ЯВНО ВЫБРАННЫЙ КЕЙС ПРОПУЩЕН: предусловие не выполнено или "
              "кейс не вернул команду — это НЕ доказательство")
    return 1 if (bad or dirty_bad or meta_bad or err_bad or skip_is_error) else 0


def _reexec_in_worktree() -> int | None:
    """#630: ИЗОЛЯЦИЯ. Инъекции стенда НЕ должны трогать живой `src/`.

    ЗАЧЕМ (найдено ревью и подтверждено практикой). Стенд доказывает, что
    проверки СПОСОБНЫ падать: он временно портит исходники. Пока он делал это в
    рабочем дереве, любой параллельный `git add -A` уносил диверсию в коммит —
    ИЗМЕРЕНО: три закоммиченные диверсии (#627), одна из них тихо снимала
    проверку границ таблицы объектов .kimg.

    РЕШЕНИЕ: работаем в ОТДЕЛЬНОМ `git worktree` (detached, /tmp), который
    физически отделён от живого дерева. Текстовая проверка маркеров остаётся
    второй линией обороны, но больше не единственной.

    Возвращает код возврата дочернего прогона или None, если изоляция не нужна.
    """
    if os.environ.get("KERN_CANFAIL_ISOLATED") == "1":
        return None
    import shutil as _sh
    import subprocess as _sp
    import tempfile as _tf

    tmp = Path(_tf.mkdtemp(prefix="kern-canfail-"))
    wt = tmp / "wt"
    # #679: `--jobs N` — N воркеров, у каждого СВОЙ worktree. Worktree создаются
    # ПОСЛЕДОВАТЕЛЬНО до старта пула: одновременный `git worktree add` на одном
    # репозитории падает на `.git/config.lock` (fatal: Unable to create ... lock).
    _jobs = 1
    for _i, _a in enumerate(sys.argv[1:]):
        if _a == "--jobs" and _i + 2 <= len(sys.argv[1:]):
            try:
                _jobs = max(1, int(sys.argv[2 + _i]))
            except (ValueError, IndexError):
                _jobs = 1
        elif _a.startswith("--jobs="):
            try:
                _jobs = max(1, int(_a.split("=", 1)[1]))
            except ValueError:
                _jobs = 1
    _wts: list[Path] = []

    def _cleanup() -> None:
        for _ww in _wts:
            _sp.run(["git", "worktree", "remove", "--force", str(_ww)],
                    cwd=str(ROOT), capture_output=True, text=True)
        # prune: снимает записи в .git/worktrees, если каталог уже удалён
        # (например, предыдущим ПРЕРВАННЫМ прогоном).
        _sp.run(["git", "worktree", "prune", "--expire=now"],
                cwd=str(ROOT), capture_output=True, text=True)
        _sh.rmtree(tmp, ignore_errors=True)

    # ДЕФЕКТ (#A0, ИЗМЕРЕНО 2026-12-17): `finally` не выполнялся при SIGTERM/SIGKILL
    # группы процессов. Каждый прерванный прогон оставлял worktree ~3 ГБ в /tmp
    # (tmpfs!) и запись в `.git/worktrees` — два таких прогона заняли 6.4 ГБ ОЗУ.
    # Теперь сигналы превращаются в ВЫХОД через SystemExit, а `finally` ниже
    # ОБЯЗАН выполниться (это и есть уборка по тому же образцу, что в Makefile:72).
    _prev = {}
    for _sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        def _h(_signum, _frame, _s=_sig):  # noqa: ANN001 — обработчик сигнала
            raise SystemExit(128 + int(_s))
        try:
            _prev[_sig] = signal.signal(_sig, _h)
        except (ValueError, OSError):   # не главный поток / сигнал недоступен
            pass

    try:
        # ПЕРЕД созданием — убрать записи от прерванных прогонов.
        _sp.run(["git", "worktree", "prune", "--expire=now"],
                cwd=str(ROOT), capture_output=True, text=True)
        for _k in range(_jobs):
            _w = wt if _jobs == 1 else (tmp / f"wt{_k}")
            _r = _sp.run(["git", "worktree", "add", "--detach", str(_w), "HEAD"],
                         cwd=str(ROOT), capture_output=True, text=True)
            if _r.returncode != 0:
                print(f"  [!] #630: worktree не создан ({_r.stderr.strip()[:80]}) — "
                      "стенд идёт в живом дереве (изоляция недоступна)")
                return None
            _wts.append(_w)
        _procs = []
        for _kk, _ww in enumerate(_wts):
            _env = dict(os.environ)
            _env["KERN_CANFAIL_ISOLATED"] = "1"
            _env["KERN_CANFAIL_WORKTREE"] = str(_ww)
            if _jobs > 1:
                _env["KERN_CANFAIL_SHARD"] = f"{_kk}/{_jobs}"
            _argv = [sys.executable, str(_ww / "tools" / "canfail.py"), *sys.argv[1:]]
            _procs.append(_sp.Popen(_argv, cwd=str(_ww), env=_env))
        # rc — МАКСИМУМ по воркерам: падение любого шарда = падение прогона.
        rc = 0
        for _p in _procs:
            rc = max(rc, _p.wait())
        return rc
    finally:
        _cleanup()
        for _sig, _old in _prev.items():
            try:
                signal.signal(_sig, _old)
            except (ValueError, OSError):
                pass


if __name__ == "__main__":
    _rc = _reexec_in_worktree()
    sys.exit(_rc if _rc is not None else main())
