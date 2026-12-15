// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ЧИСТАЯ сторона #683 (CALLER-CONST): делитель `static`-функции получает
   только ненулевые значения -- либо ЛИТЕРАЛОМ, либо ТЕРНАРНИКОМ литералов
   (`stb_truetype:3611`), либо под гардом вызывающего (`if (k > 1)`,
   `stbtt__h_prefilter`). Разбор идёт по функциям, поэтому внутри
   вызываемой такой защиты не видно, и раньше приходило ложное обвинение. */
static int by_const(int x, int d) { return x / d; }
static int by_guard(int x, int d) { return x / d; }

int cc_use_literals(int a, int flag)
{
   return by_const(a, 5) + by_const(a, flag ? 15 : 5) + by_const(a, 10);
}

int cc_use_guard(int a, int k)
{
   if (k > 1)
      return by_guard(a, k);
   return 0;
}
