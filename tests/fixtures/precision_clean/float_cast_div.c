// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
// ГЕРМЕТИЧНЫЙ КОНТРОЛЬ (#667): ВЕЩЕСТВЕННОЕ деление на ноль даёт inf/NaN,
// а НЕ аппаратное исключение. Любая находка здесь = ложное обвинение.
// Формы взяты из настоящего кода (`zstd/lib/dictBuilder/cover.c:735`).

double ratio_of(size_t nbDmers, size_t maxDictSize) {
  const double ratio = (double)nbDmers / (double)maxDictSize;
  if (ratio >= 10) {
    return ratio;
  }
  return 0.0;
}

double half_of(double a, double b) {
  return a / (double)b;
}

double third_of(float a, float b) {
  return (float)a / b;
}
