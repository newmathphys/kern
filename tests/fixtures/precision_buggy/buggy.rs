// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
// ГЕРМЕТИЧНЫЙ КОНТРОЛЬ ПОЛНОТЫ (#475) для C-like: здесь НАСТОЯЩИЕ ошибки.
// Пропуск = потеря сигнала (FN). Гейт требует, чтобы КАЖДОЕ имя ниже нашлось.

fn div_unguarded_rs(a: i64, b: i64) -> i64 {
    a / b
}

fn mod_unguarded_rs(a: i64, b: i64) -> i64 {
    a % b
}

// ДЕФЕКТ #663 (2026-12-04): числитель — КОНСТАНТА. До правки `_RE_CLIKE_DIV`
// такие деления не извлекались вовсе: делитель не попадал в обязательство,
// функция уходила в `trivial`, и молчание читалось как «чисто».
// Самый частый вид в реальном коде: `100 / n`, `total / count`, `size / 2`.
fn const_num_div_rs(a: i64, b: i64) -> i64 {
    100 / b
}

fn const_num_mod_rs(a: i64, b: i64) -> i64 {
    100 % b
}
