// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ЧИСТАЯ сторона #685 (CALLER-VALUE): значения приходят из ГАРДОВ и КОНСТАНТ
   охватывающих блоков, а не только из типа. Зеркало `stb_image.h`,
   `stbi__bit_reverse` (ИЗМЕРЕНО 2026-12-07: находка `16 - bits` исчезает).
   `cv_bits` вызывается ДВАЖДЫ: изнутри `if (s)`+`if (s <= 4)` и литералом 16.
   Объединение интервалов [1,2^31-1] ∪ [16,16] снимает переполнение `16 - bits`. */
static int cv_bits(int v, int bits)
{
    (void)v;
    return 16 - bits;
}

static int cv_mul(int v, int k)
{
    return v * k;
}

int cv_use(int vendor)
{
    int i, s, r = 0;
    static const int list[4] = {1, 2, 3, 4};
    for (i = 0; i < 4; ++i) {
        s = list[i];
        if (s) {
            if (s <= 4) {
                r += cv_bits(i, s);          /* bits ∈ [1,4]: переполнения нет */
            }
        }
    }
    r += cv_bits(vendor, 16);                /* bits = 16: переполнения нет */
    return r;
}

int cv_use_mul(unsigned char b)
{
    /* константа места вызова: k = 4 -> v * 4 в [0,1020] при v ∈ [0,255] */
    return cv_mul(b, 4);
}
