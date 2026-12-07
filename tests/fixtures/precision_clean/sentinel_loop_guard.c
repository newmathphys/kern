// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ЧИСТАЯ сторона #687: ЦИКЛ-СТРАЖ (`sentinel`-обход), зеркало
   `google/brotli`, `BrotliOptimizeHuffmanCountsForRle` (ИЗМЕРЕНО 2026-12-06):
       for (i = 0; i <= length; ++i)
         if (i == length || counts[i] != symbol)
   `counts[length]` НЕ читается никогда — short-circuit. Обвинения быть не должно. */
int sentinel_walk(long length, unsigned int *counts, unsigned int symbol)
{
   long i;
   int found = 0;
   for (i = 0; i <= length; ++i) {
      if (i == length || counts[i] != symbol) {
         found++;
      }
   }
   return found;
}
