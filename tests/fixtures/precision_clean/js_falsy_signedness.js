// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a separate license — see LICENSE-COMMERCIAL.md
// ГЕРМЕТИЧНЫЙ КОНТРОЛЬ В ОБРАТНУЮ СТОРОНУ для #665/#666: этот код КОРРЕКТЕН,
// любая находка здесь = ложное обвинение.

// #665: знаковость НЕИЗВЕСТНА (`var`, нетипизированный параметр). До правки
// `(remainder * y) < 0` переводилось в `bvult ... 0`, что ложно при любом
// значении, и ветвь объявлялась мёртвой ПО ПОСТРОЕНИЮ.
function modulo(x, y) {
  var remainder = x % y;
  if ((remainder * y) < 0)
    return remainder + y;
  else
    return remainder;
}

// #666: Int-модель сводит null/undefined/false к одному нулю, поэтому вторая
// ветвь цепочки выглядела мёртвой. В JS это РАЗНЫЕ значения — ветвь жива.
function hash(o) {
  if (o === null)
    return "null";
  else if (o === undefined)
    return "undefined";
  else if (o === false)
    return "false";
  else
    return "other";
}
