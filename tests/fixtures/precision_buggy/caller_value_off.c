// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНЫЕ стороны #685: каждая ПОЛОМКА источника по отдельности обязана
   оставить обвинение. Четыре fail-closed случая:
     1) `cv_leak_noguard`  — вызов БЕЗ охватывающего гарда (bits свободен);
     2) `cv_leak_reassign` — имя ПЕРЕПИСАНО внутри блока: гард не действует;
     3) `cv_leak_macro`    — гард `bits <= CV_LIMIT` (макроконстанта) не разбирается;
     4) `cv_leak_wide`     — одному месту вызова интервала нет (аргумент — формула),
                             значит ОБЪЕДИНЕНИЕ запрещено целиком. */
#define CV_LIMIT 4

static int cv_leak_noguard(int v, int bits)
{
    (void)v;
    return 16 - bits;
}

static int cv_leak_reassign(int v, int bits)
{
    (void)v;
    return 16 - bits;
}

static int cv_leak_macro(int v, int bits)
{
    (void)v;
    return 16 - bits;
}

static int cv_leak_wide(int v, int bits)
{
    (void)v;
    return 16 - bits;
}

int cv_leak_use(int x, int y)
{
    int s = y & 7;                            /* 0..7: сама по себе не переполняется */
    cv_leak_noguard(x >= 0, s);               /* гарда нет: 16 - s переполняется */
    if (s) {
        s = y & 3;                            /* ПЕРЕПИСАНО внутри блока */
        cv_leak_reassign(0, s);
    }
    if (s <= CV_LIMIT) {                      /* макроконстанта: граница неизвестна */
        cv_leak_macro(0, s);
    }
    if (s) {
        if (s <= 4) {
            cv_leak_wide(0, s * 2);            /* формула: интервала нет */
        }
    }
    return 0;
}
