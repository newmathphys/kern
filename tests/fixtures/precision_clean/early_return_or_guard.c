// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ЧИСТАЯ сторона #681: ранний выход с ДИЗЪЮНКЦИЕЙ защищает деление.
   Зеркало `nothings/stb`, `stbi__mul2shorts_valid` (ИЗМЕРЕНО 2026-12-05:
   до правки приходило ложное `[CRASH PATH] ... b == 0`, хотя гард стоит
   строкой выше). Обе ветви `||` снимают ноль, поэтому обвинения быть не должно. */
int stb_or_guard(int a, int b)
{
   if (b == 0 || b == -1) return 1;
   return a <= 32767 / b;
}
