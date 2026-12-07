// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ЧИСТАЯ сторона #728: произведение ДВУХ ПЕРЕМЕННЫХ вычислено в 64 битах.
   Зеркало карточки 3 живого экзамена: перенос `count * stride <= cap` из Python
   в C. Здесь переполнения нет — обвинения быть НЕ должно. */
#include <stdint.h>

int cm_size64(int32_t count, int32_t stride, int32_t cap)
{
    int64_t product = (int64_t)count * (int64_t)stride;
    return product <= (int64_t)cap;
}
