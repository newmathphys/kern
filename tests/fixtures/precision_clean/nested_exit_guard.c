// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ЧИСТАЯ сторона #695: выход ВЛОЖЕН в блок, значит блок выходит НЕ всегда.
   Зеркало `libpng/pngset.c`, `check_location` (ИЗМЕРЕНО 2026-12-07, найдено
   прогоном по 18 файлам libpng): 
       if (num_chunks_in <= 0) { if (num_chunks_in == 0) return; }
       if (num_chunks_in < 0) …          <- ЖИВАЯ ветвь
   Прежний разбор делил блок по `\n` и считал `return` на отдельной строке
   безусловным выходом -> после блока добавлялся предикат `x > 0` -> ложный
   `[DEAD BRANCH]`. Ожидание: 0 находок. */
static int nx_nested_exit(int x, int k)
{
    if (x <= 0) {
        if (x == 0)
            return 0;
    }
    if (x < 0)
        return 1;
    return k;
}

int nx_use(int x) { return nx_nested_exit(x, 5); }
