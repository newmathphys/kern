// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНАЯ сторона #681: ПЕРЕНАЗНАЧЕНИЕ между гардом и делением (SSA-ловушка).
   `b = a;` снимает гарантию `b != 0` - обвинение ОБЯЗАНО остаться. */
int reassigned_guard(int a, int b)
{
   if (b == 0) return 1;
   b = a;
   return a <= 32767 / b;
}
