// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
// ГЕРМЕТИЧНЫЙ КОНТРОЛЬ ПОЛНОТЫ (#475) для C: настоящие ошибки, пропуск = потеря сигнала.

// ДЕФЕКТ #663 (2026-12-04): константный числитель. Остаток от деления тоже
// проверяется — `%` с нулевым делителем даёт аппаратное исключение.
int const_num_div_c(int a, int b) {
    return 100 / b;
}

int const_num_mod_c(int a, int b) {
    return 100 % b;
}

// ДЕФЕКТ #665, контроль В ОБРАТНУЮ СТОРОНУ: у объявленного `unsigned` диапазон
// [0, UINT_MAX], поэтому `x < 0` — НАСТОЯЩАЯ мёртвая ветвь. Если знаковый
// дефолт «починит» и это, гейт обязан покраснеть (пропуск = потеря сигнала).
int dead_unsigned_lt_zero(unsigned x) {
    if (x < 0) {
        return 1;
    }
    return 0;
}
