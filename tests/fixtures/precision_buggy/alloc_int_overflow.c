// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНАЯ сторона #678: рост размера с ОПЕРАНДОМ int.
   `n * 4` переполняет 2^31-1 при n > 536870911 - настоящая недооценка
   размера (CWE-190). Детектор ОБЯЗАН обвинить. */
int *alloc_ints(int n) {
    int *p = malloc(n * 4);
    return p;
}
