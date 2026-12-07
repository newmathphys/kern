// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНЫЕ стороны #684: домен НЕ сужается, и обвинение обязано остаться.
   Четыре fail-closed случая: не static; адрес взят; вызовов нет; вызов передаёт
   ШИРОКИЙ тип (`int`), то есть домен не уже объявленного. */
int cd_public(int r) { return r * 77; }
static int cd_addr(int r) { return r * 77; }
static int cd_nocall(int r) { return r * 77; }
static int cd_wide(int r) { return r * 77; }
static int (*cd_cb)(int) = cd_addr;

int cd_use_wide(int plain) { return cd_wide(plain); }
