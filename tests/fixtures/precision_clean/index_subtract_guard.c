// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ЧИСТАЯ сторона #693: `<=` служит ВЫЧИТАНИЮ, а не границей индекса.
   Точное зеркало `libpng/pngrutil.c`, `png_handle_iTXt` (ИЗМЕРЕНО 2026-12-07:
   единственная находка прогона по 65 функциям была ЭТА, и она ложная):
       for (prefix_length = 0; prefix_length < length && buffer[prefix_length]; …)
       if (prefix_length <= length) uncompressed_length = length - prefix_length;
   Индекс читается ТОЛЬКО под `< length`, а `<=` охраняет вычитание.
   Ожидание: 0 находок. */
static int ix_sub(unsigned char *buffer, int length)
{
    int prefix_length, uncompressed_length = 0;
    for (prefix_length = 0;
         prefix_length < length && buffer[prefix_length] != 0;
         ++prefix_length)
        ;
    if (prefix_length <= length)
        uncompressed_length = length - prefix_length;
    return uncompressed_length;
}

int ix_use(unsigned char *b, int l) { return ix_sub(b, l); }
