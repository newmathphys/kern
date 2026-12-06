// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license - see LICENSE-COMMERCIAL.md
/* ОБРАТНАЯ сторона #682: сигнатура на НЕСКОЛЬКИХ строках, БЕЗ гарда.
   До правки такая функция была НЕВИДИМА (матчер шёл построчно), и файл
   выглядел «чистым» — то есть деление на ноль не проверялось вообще.
   ИЗМЕРЕНО на `michaelrsweet/mxml`: 2328 строк парсера давали checked 0 / 1.
   Теперь находка ОБЯЗАНА быть: иначе правка не работает. */
int
multiline_div(int a,
              int b)
{
   return a / b;
}
