// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНАЯ сторона #687: тот же цикл БЕЗ гарда `i == length ||`.
   Здесь `counts[i]` читается и при `i == length` — это НАСТОЯЩИЙ выход за
   границу, обвинение ОБЯЗАНО остаться. */
int no_sentinel_guard(long length, unsigned int *counts, unsigned int symbol)
{
   long i;
   int found = 0;
   for (i = 0; i <= length; ++i) {
      if (counts[i] != symbol) {
         found++;
      }
   }
   return found;
}
