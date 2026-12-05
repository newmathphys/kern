// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНАЯ сторона #676: то же ВЫРАЖЕНИЕ, но операнды - ЦЕЛЫЕ.
   `a - b` при a = INT_MAX переполняет i32 по-настоящему -
   детектор ОБЯЗАН обвинить. Заглушив это, правка #676 покраснит гейт. */
int sub_overflow_c(int a, int b) {
    return a - b;
}
