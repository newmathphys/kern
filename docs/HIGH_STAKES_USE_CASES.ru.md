# KERN на нагруженной арифметике: три точечные проверки

Что это за документ: три **точечные** проверки контрактного верификатора KERN на арифметике,
которая двигает деньги, определяет размер памяти или разбирает недоверенный ввод. В каждом случае
названы настоящий репозиторий и коммит, показан проверенный код, контракт и **дословный** вывод KERN.

Это **не** сканирование репозитория. KERN проверяет *контракты*, а в чужих репозиториях их нет —
автоматический обход даёт таблицу нулей, что измерено в `audits/README.md` (0 из 715 функций в
подмножестве). Поэтому каждый случай ниже извлекает **математическое ядро** и прямо говорит, что
взято из оригинала, а что переписано под поддерживаемое подмножество.

> English original: [`HIGH_STAKES_USE_CASES.md`](HIGH_STAKES_USE_CASES.md).

| Случай | Репозиторий | Коммит | Что проверялось |
|:--|:--|:--|:--|
| 1 | [`saber-hq/stable-swap`](https://github.com/saber-hq/stable-swap) | `39d5d4e0e844a009c83d37a3ce63d219fdba0bff` | `StableSwap::compute_amp_factor`, ветвь ramp-up |
| 2 | [`DaveGamble/cJSON`](https://github.com/DaveGamble/cJSON) | `6d9f2443ab071f86e5d9b43025a40929ec41c46c` | поцифровая логика `parse_hex4` |
| 3 | деньги в целых центах (узор из `TheAlgorithms/Python` `financial/`) | — | арифметика налога и деления счёта |

Сырые артефакты (дословные логи, проверенные исходники, транскрипты компиляторов):
`docs/evidence/high_stakes/`.

---

## Случай 1 — DeFi / AMM (Rust): рампа усиления

`compute_amp_factor` возвращает текущий коэффициент усиления, пока AMM разгоняется между двумя
значениями. Это параметр, задающий кривую цены, поэтому неверное значение сдвигает цену пула.
Оригинальная арифметика:

```rust
let amp_delta = (amp_range as u128).checked_mul(time_delta.to_u128()?)?…
self.initial_amp_factor.checked_add(amp_delta)
```

Две вещи в оригинале вне подмножества KERN: вызовы `checked_*` и расширение до `u128`. Поэтому
**та же арифметика** записана обычным `i64`, чтобы увидеть, держится ли инвариант без расширения:

```rust
// @kern:requires initial_amp >= 0 and target_amp >= initial_amp
// @kern:requires time_range > 0 and time_delta >= 0 and time_delta <= time_range
// @kern:ensures result >= initial_amp and result <= target_amp
pub fn amp_ramp_up_safe(initial_amp: i64, target_amp: i64, time_delta: i64, time_range: i64) -> i64 {
    return initial_amp + (target_amp - initial_amp) * time_delta / time_range;
}
```

Дословный вывод KERN (`docs/evidence/high_stakes/kern_rust_amm_amp.log`):

```text
  [BV] amp_ramp_up_safe (стр. 10): теория битовых векторов (_ BitVec 64, знаковый)
  [FAIL] amp_ramp_up_safe: КОНТРАКТ НАРУШЕН
         KERN-EQ2 : F
         ВЕРДИКТ  : ОПРОВЕРГНУТО (найден контрпример / sat, Белнап F)
         [КОНТРПРИМЕР] time_delta = #x1c00000000000001, initial_amp = #x1c00000000100000,
                       target_amp = #x6400000000100002, time_range = #x4000000000000000,
                       result = #x1c000000000fffff
ИТОГО: доказано 0 | T_advisory 0 | нарушено 2 (из них безопасность: 0) | НЕ РЕШЕНО 0 |
       ЛОЖНЫХ ТРЕВОГ 0 | ВАКУУМНЫХ 0 | вне подмножества 0 | всего 2
```

**Ground truth.** В свидетеле все предусловия выполняются, а настоящий компилятор отвергает
операцию (`docs/evidence/high_stakes/ground_truth_rust.log`):

```text
preconditions: initial>=0 true target>=initial true range>0 true delta>=0 true delta<=range true
thread 'main' panicked: attempt to multiply with overflow          (rc=101)

--- control: the same code with small values ---
result = 550
contract result >= initial_amp : held                                  (rc=0)
```

**Что это значит — и чего не значит.** Контрпример относится к **наивной записи на `i64`**, а не к
коду Saber: апстрим расширяет до `u128` до умножения, и именно это спасает. Честное чтение такое:
*KERN нашёл со свидетелем, почему расширение до `u128` в `compute_amp_factor` несущее* — уберите
его, и инвариант `result >= initial_amp` ломается. Это не отчёт об уязвимости в
`saber-hq/stable-swap`.

Режим `--auto` (без аннотаций) по тому же файлу ничего не сообщает, потому что в файле есть
контракты: контрактный путь имеет приоритет.

---

## Случай 2 — Парсер (C): шестнадцатеричная цифра в cJSON

`parse_hex4` декодирует `\uXXXX`. В оригинале цикл по четырём символам; цикл вне подмножества
экстрактора, поцифровая арифметика — нет. Контракт формулирует свойство, от которого зависит
парсер: **шестнадцатеричная цифра обязана отображаться в 0..15** — иначе молча получается
испорченная кодовая точка.

```c
// @kern:requires c >= 48 and c <= 102
// @kern:ensures result >= 0 and result <= 15
int hex_digit(int c) {
    if (c >= 48 && c <= 57) return c - 48;
    if (c >= 65 && c <= 70) return c - 65 + 10;
    if (c >= 97 && c <= 102) return c - 97 + 10;
    return 0;
}
```

Дословный вывод KERN (`docs/evidence/high_stakes/kern_c_hex_nibble.log`):

```text
  [PASS] hex_digit: ДОКАЗАНО
         [PROOF VERIFIED] steps: 227 | premises bound: 3/15 | mp: 17 |
         rewrite (linear): 39 | farkas: 15 | trusted: 7 | holes: 0
  [FAIL] hex_digit_unguarded: КОНТРАКТ НАРУШЕН
         [КОНТРПРИМЕР] c = 103, result = 55
         [RUNTIME CONFIRMED] контрпример перепроверен конкретным вычислителем тела
                             (модель совпала с исходником)
ИТОГО: доказано 1 | T_advisory 0 | нарушено 1 (из них безопасность: 0) | НЕ РЕШЕНО 0 |
       ЛОЖНЫХ ТРЕВОГ 0 | ВАКУУМНЫХ 0 | вне подмножества 0 | всего 2
```

То есть защищённая форма **доказана на всех 2^32 входах области контракта** (`trusted: 7` шагов
перепроверены нативным пруф-чекером, `holes: 0`), а форма, проваливающаяся в `c - 48`,
**опровергнута конкретным входом**.

**Ground truth.** `gcc -O0`, с точным свидетелем KERN
(`docs/evidence/high_stakes/ground_truth_c.log`):

```text
cJSON hex_digit_unguarded(c=103 = 'g') -> result = 55
contract result <= 15 : VIOLATED                                        (rc=1)
```

`c = 103` — символ `g`. Ветвь fall-through возвращает `103 - 48 = 55`, а это не полубайт:
вызывающий сдвинул бы его в кодовую точку и получил символ, которого во входе не было. Защищённая
форма возвращает `0`, и контракт держится.

**Честная область.** Цикл по четырём символам и вызывающий, собирающий `(h << 4) + digit`, **не**
проверялись — циклы вне подмножества экстрактора. Доказано только поцифровое обязательство; шаг
сборки этим случаем не покрыт.

---

## Случай 3 — деньги в целых центах (Python)

Модуль `financial/` в TheAlgorithms/Python держит деньги в `float`. Деньги во float — отдельный
класс дефектов, поэтому здесь взяты **те же стандартные узоры** (`price_plus_tax`, прогрессивная
скидка, pro-rata деление) в **целых центах**, где арифметика точна и проверяема. Это
смоделированный случай, а не извлечение — и он так и помечен.

```python
# @kern:requires base >= 0
# @kern:ensures result >= 0 and result <= base
def tax_15_percent(base: int) -> int:
    return base * 15 // 100

# @kern:requires total >= 0 and people >= 0
# @kern:ensures result >= 0
def split_bill_unguarded(total: int, people: int) -> int:
    return total // people

# @kern:requires total >= 0 and people > 0
# @kern:ensures result >= 0
def split_bill_guarded(total: int, people: int) -> int:
    return total // people
```

Дословный вывод KERN (`docs/evidence/high_stakes/kern_py_money.log`):

```text
  [PASS] tax_15_percent: ДОКАЗАНО
         [PROOF VERIFIED] steps: 41 | premises bound: 3/4 | mp: 8 |
         rewrite (linear): 9 | farkas: 0 | trusted: 4 | holes: 0
  [FAIL] split_bill_unguarded: ВОЗМОЖНО ДЕЛЕНИЕ НА НОЛЬ (делитель: people)
         [КОНТРПРИМЕР] total = 0, people = 0
  [PASS] split_bill_guarded: ДОКАЗАНО
         [PROOF VERIFIED] steps: 54 | premises bound: 4/5 | mp: 9 |
         rewrite (linear): 6 | farkas: 0 | trusted: 3 | holes: 0
ИТОГО: доказано 2 | T_advisory 0 | нарушено 1 (из них безопасность: 1) | НЕ РЕШЕНО 0 |
       ЛОЖНЫХ ТРЕВОГ 0 | ВАКУУМНЫХ 0 | вне подмножества 0 | всего 3
```

**Ground truth.** Свидетель исполнен в живом интерпретаторе:

```text
>>> split_bill_unguarded(0, 0)
ZeroDivisionError: division by zero
```

Обратите внимание на классификацию контрпримера: незащищённое деление помечено как
**`безопасность: 1`** (обязательство безопасности), а не как нарушение бизнес-логики — инструмент
различает «деньги посчитаны неверно» и «процесс умер».



---

## Сводка

| Случай | Функция | Контракт | Вердикт | Свидетель | Подтверждено |
|:--|:--|:--|:--|:--|:--|
| 1 | `amp_ramp_up_safe` (форма i64) | `result >= initial_amp` | **ОПРОВЕРГНУТО** | `time_delta=#x1c00000000000001 …` | `rustc -C overflow-checks=on` → паника, rc=101 |
| 2 | `hex_digit` | `0 <= result <= 15` | **ДОКАЗАНО** (227 шагов, дыр 0) | — | — |
| 2 | `hex_digit_unguarded` | `0 <= result <= 15` | **ОПРОВЕРГНУТО** | `c = 103` → `55` | `gcc -O0` → VIOLATED, rc=1 |
| 3 | `tax_15_percent` | `0 <= result <= base` | **ДОКАЗАНО** (41 шаг, дыр 0) | — | — |
| 3 | `split_bill_unguarded` | `result >= 0` | **ОПРОВЕРГНУТО** (безопасность) | `people = 0` | живой `python3` → ZeroDivisionError |
| 3 | `split_bill_guarded` | `result >= 0` | **ДОКАЗАНО** (54 шага, дыр 0) | — | — |

Три обязательства доказаны, три опровергнуты конкретным свидетелем, и **каждое опровержение
воспроизведено настоящим компилятором или интерпретатором**. Ложных обвинений получено не было.

## Честные границы

- **Это математические ядра, а не целые файлы.** Вызовы `checked_*` и расширение `u128` в Rust,
  цикл `for` по четырём символам в C и float в Python — всё это вне подмножества экстрактора и
  сказано об этом выше.
- **Контрпример — утверждение о модели, а не о проекте.** Для случая 1 опровергнутая модель наша
  (переписывание в обычный `i64`); код апстрима с `u128` ни в чём не обвиняется. Для случая 2
  извлечённая поцифровая логика — оригинальная арифметика, и свидетель воспроизведён `gcc`.
- **Случай 3 смоделирован**, а не извлечён: настоящий модуль использует float, а деньги во float —
  сам по себе класс дефектов.
- **Параметры `unsigned int` не принимаются C-экстрактором** (дефект #312): первая версия случая 2
  была пропущена с `SKIP — параметр c: 'unsigned int c'`, и сигнатура изменена на `int` для
  проверки. Это ограничение покрытия, записанное, а не спрятанное.
- **Нелинейная арифметика пропускается**, а не приближается: первая версия случая 3 использовала
  `base * rate` (умножение на переменную), и KERN ответил `SKIP — нелинейное умножение`. Вместо
  этого используется литеральная ставка.
