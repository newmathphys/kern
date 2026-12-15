// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ЧИСТАЯ сторона #684 (CALLER-DOMAIN): параметр объявлен `int`, но ВСЕ вызовы
   передают `uint8_t` (0..255), в том числе через тернарник. Зеркало `stb_image.h`,
   `stbi__compute_y` (ИЗМЕРЕНО 2026-12-06: 13 из 17 находок были этого класса).
   `r * 77` в объявленном домене i32 «переполняется», в настоящем [0,255] — нет. */
static int cd_y8(int r) { return r * 77; }

int cd_use_a(unsigned char v) { return cd_y8(v); }
int cd_use_b(unsigned char v, int f) { return cd_y8(f ? v : 100); }
