// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
// ГЕРМЕТИЧНЫЙ КОНТРОЛЬ В ОБРАТНУЮ СТОРОНУ для #670 и #671: этот код КОРРЕКТЕН,
// любая находка здесь = ложное обвинение.

#include <stdint.h>

// #670: условие тернарника отсекает INT_MIN -> унарный минус безопасен.
// Форма из libuv `src/unix/core.c:1518` (uv_translate_sys_error).
int neg_if_nonpositive(int x) {
  return x <= 0 ? x : -x;
}

// #670: защищённое деление в тернарнике (форма `b == 0 ? 0 : a / b`).
int safe_div(int a, int b) {
  return b == 0 ? 0 : a / b;
}

// #671: кольцевой буфер — сброс ПОСЛЕ инкремента (форма из nng
// `src/sp/transport/udp/udp.c`).
typedef struct { uint16_t head; uint16_t size; } ring_t;
void ring_advance(ring_t *r) {
  r->head++;
  if (r->head == r->size) {
    r->head = 0;
  }
}
