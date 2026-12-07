// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНАЯ сторона #728: то же произведение в 32 битах — перекрут через 2^32.
   gcc ПОДТВЕРЖДАЕТ: 65536 * 65536 <= 1000 даёт TRUE, хотя 2^32 > 1000.
   До #728 KERN молчал, потому что `expr_smt` отбрасывал нелинейное `c * s`. */
#include <stdint.h>

int cm_size32(int32_t count, int32_t stride, int32_t cap)
{
    return count * stride <= cap;
}
