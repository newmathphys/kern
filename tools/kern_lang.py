#!/usr/bin/env python3
# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
"""`kern_lang` — ЕДИНСТВЕННЫЙ источник ЯЗЫКА ВЫВОДА (RU по умолчанию).

ЗАЧЕМ ОТДЕЛЬНЫЙ МОДУЛЬ. До этого язык был ЗАШИТ в 230 `print`-сайтов
`kern_contracts.py` и в 6 фраз ядра, а MCP-сервер (`examples/kern_mcp_server.py`)
ещё и ПАРСИЛ русские маркеры. Любая правка «на месте» рисковала тремя вещами
сразу: 606 тестами ядра, 228 якорями can-fail и разбором вывода в MCP.
Поэтому решение о языке принимается РОВНО В ОДНОМ МЕСТЕ, а код спрашивает
`t(ru, en)`.

ИНВАРИАНТ (почему дефолт — русский). `ru` — ДЕФОЛТ ВСЕГДА: тесты и can-fail
якоря завязаны на русские маркеры (`[КОНТРПРИМЕР]`, `ДОКАЗАНО`). EN включается
ТОЛЬКО явно — флагом `--lang en` или `KERN_LANG=en`, и его ставит себе
MCP-сервер (там англоязычная аудитория), а не обычный CLI.

МАШИННЫЙ КАНАЛ НЕ ПЕРЕВОДИТСЯ. `KERN-EQ2 : T/F/B/N` и `e : N` — уже ASCII,
поэтому `--lang` никогда не влияет на решения потребителей; текст — отдельно.
"""

from __future__ import annotations

import os

ENV = "KERN_LANG"
_DEFAULT = "ru"
_LANG: str | None = None


def _norm(value: object) -> str:
    """`en`, `EN`, `English` -> 'en'; всё остальное -> 'ru' (безопасный дефолт)."""
    return "en" if str(value or "").strip().lower().startswith("en") else "ru"


def set_lang(value: object) -> str:
    """Зафиксировать язык (и экспортировать его детям: процесс наследует ENV)."""
    global _LANG
    _LANG = _norm(value)
    os.environ[ENV] = _LANG
    return _LANG


def lang() -> str:
    """Текущий язык: ENV `KERN_LANG`, иначе 'ru'."""
    global _LANG
    if _LANG is None:
        _LANG = _norm(os.environ.get(ENV, _DEFAULT))
    return _LANG


def is_en() -> bool:
    return lang() == "en"


def t(ru: str, en: str) -> str:
    """Строка на текущем языке. ЕДИНСТВЕННЫЙ способ печатать вердикты."""
    return en if is_en() else ru


def take_flag(argv: list[str]) -> list[str]:
    """Выдернуть `--lang VALUE` / `--lang=VALUE` из argv (для диспетчеров).

    Нужно там, где аргументы разбирает НЕ argparse, а сам диспетчер: `kerna`
    выбирает режим по `argv[0]`, и `--lang en` перед путём иначе сбил бы выбор.
    """
    out: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--lang" and i + 1 < len(argv):
            set_lang(argv[i + 1])
            i += 2
            continue
        if a.startswith("--lang="):
            set_lang(a.split("=", 1)[1])
            i += 1
            continue
        out.append(a)
        i += 1
    return out
