// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ЧИСТАЯ сторона #678: размер аллокации в size_t.
   `length + 1` считается в 64-битном беззнаковом: заворот требует
   length = SIZE_MAX - недостижимый вход, а не арифметика.
   ИЗМЕРЕНО 2026-12-05 (`orangeduck/mpc`, `mpc_input_new_nstring`): до правки
   приходило ложное `размер в malloc() может переполнить 32-битный int`. */
void *copy_blob(const char *string, size_t length) {
    char *copy = malloc(length + 1);
    return copy;
}
