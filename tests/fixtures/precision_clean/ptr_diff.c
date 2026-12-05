// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ЧИСТАЯ сторона #676: арифметика УКАЗАТЕЛЕЙ, а не целых.
   `p + n` - сдвиг указателя на n элементов (C 6.5.6/8), `end - start` -
   разность указателей в одном массиве (6.5.6/9). Переполнения `int` здесь
   нет: детектор ОБЯЗАН молчать.
   ИЗМЕРЕНО 2026-12-05 (`skvadrik/re2c`, `p + n`): до правки приходило
   `[OVERFLOW PATH] ... переполнение типа i32 ... в (p + n)`. */
int *advance(int *p, int n) {
    return p + n;
}

long span_len(const char *start, const char *end) {
    return end - start;
}
