# Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
# РЕГРЕССИЯ #652: СРЕЗ НЕЛЬЗЯ ПРОВЕРЯТЬ ОБЯЗАТЕЛЬСТВОМ ИНДЕКСА.
# Найдено самоприменением: `--xray tools/live_replay.py` обвинял
# `txt[:limit]` (#BOUNDS PATH, контрпример `limit = -1`), хотя срез в Python
# не бросает никогда. Контроль рядом: обычный ИНДЕКС обвиняться ОБЯЗАН —
# иначе «починка» просто заглушила бы детектор границ.

# @kern:len(data) = 8
def slice_head(data, limit):
    return data[:limit]         # срез: находки быть НЕ ДОЛЖНО ни при каком limit


# @kern:len(data) = 8
def index_at(data, i):
    return data[i]              # контроль: индекс БЕЗ гарда -> [BOUNDS PATH]
