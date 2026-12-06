// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНЫЕ стороны #683: каждый случай обязан ОСТАВАТЬСЯ находкой.
   Подавление запрещено, когда: вызов передаёт 0; функция не `static`;
   адрес функции взят (колбэк); вызовов в единице трансляции нет. */
static int cc_zero_helper(int x, int d) { return x / d; }
int cc_public(int x, int d) { return x / d; }
static int cc_addr_helper(int x, int d) { return x / d; }
static int cc_no_callers(int x, int d) { return x / d; }
static int (*cc_cb)(int, int) = cc_addr_helper;

int cc_zero_arg(int a)
{
   return cc_zero_helper(a, 5) + cc_zero_helper(a, 0);
}
