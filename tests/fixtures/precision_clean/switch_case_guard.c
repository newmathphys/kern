// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ЧИСТАЯ сторона #692: `case`-ветки — АЛЬТЕРНАТИВЫ, а не последовательный код.
   Зеркало `stb_image.h`, `stbi__parse_png_file`: `case IHDR` требует
   `c.length != 13 -> return`, а `case IDAT` спрашивает `c.length > 2^30`.
   При склейке веток условие первого попадало в путь второго, и ЖИВАЯ ветвь
   объявлялась мёртвой (ИЗМЕРЕНО 2026-12-07: единственная находка в функции).
   Ожидание: 0 находок. */
struct sc_chunk { unsigned int type; unsigned int length; };

static int sc_parse(struct sc_chunk c)
{
    switch (c.type) {
    case 1:
        if (c.length != 13)
            return 0;
        break;
    case 2:
        if (c.length > (1u << 30))
            return 2;
        break;
    default:
        break;
    }
    return 1;
}

int sc_use(struct sc_chunk c) { return sc_parse(c); }
