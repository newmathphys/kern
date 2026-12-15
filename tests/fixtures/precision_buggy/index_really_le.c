// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНАЯ сторона #693: `<=` ДЕЙСТВИТЕЛЬНО разрешает индекс == длине,
   и запись идёт ВНУТРИ той же конструкции. Защита #693 не должна это глушить.
   Ожидание: 1 находка (`id_le_write`). */
static int id_le_write(int length, unsigned char *buf)
{
    int i;
    for (i = 0; i <= length; ++i)
        buf[i] = 1;
    return i;
}

int id_use(unsigned char *b, int l) { return id_le_write(l, b); }
