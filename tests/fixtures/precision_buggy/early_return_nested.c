// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНАЯ сторона #681: выход ВЛОЖЕН в чужой `if`, поэтому гарантии нет.
   При `x == 0` до выхода дело не доходит и `b` может быть нулём -
   обвинение ОБЯЗАНО остаться. Заглушив это, правка #681 покраснит гейт. */
int nested_guard(int a, int b, int x)
{
   if (x) { if (b == 0) return 1; }
   return a <= 32767 / b;
}
