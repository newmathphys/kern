// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНАЯ сторона #695: выход БЕЗУСЛОВНЫЙ (последний оператор блока на
   глубине 0), поэтому следующая проверка действительно недостижима —
   обвинение обязано остаться. Ожидание: 1 находка (`nx_seq_dead`). */
static int nx_seq_dead(int length)
{
    if (length != 13) {
        return 0;
    }
    if (length > 1000000)
        return 2;
    return 1;
}

int nx_use2(int l) { return nx_seq_dead(l); }
