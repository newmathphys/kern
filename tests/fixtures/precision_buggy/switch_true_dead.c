// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНАЯ сторона #692: защита от склейки `case` НЕ должна глушить ИСТИННУЮ
   мёртвую ветвь. Здесь блоки ПОСЛЕДОВАТЕЛЬНЫ (никакого switch): после
   `if (x != 5) return 0;` значение `x` равно 5, поэтому `x > 1000000`
   недостижимо — обвинение обязано остаться. */
static int sc_seq_dead(int x)
{
    if (x != 5)
        return 0;
    if (x > 1000000)
        return 2;
    return 1;
}

int sc_seq_use(int x) { return sc_seq_dead(x); }
