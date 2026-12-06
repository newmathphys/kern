// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ЧИСТАЯ сторона #682: та же многострочная сигнатура, но с гардом.
   Видимость функции не должна превращаться в обвинение защищённого кода. */
int
multiline_guarded(int a,
                  int b)
{
   if (b == 0) return 0;
   return a / b;
}
