# Реальные дефекты, найденные в реальных проектах (до фикса / после фикса)

> English version: [`REAL_BUGS_FOUND.md`](REAL_BUGS_FOUND.md) — the same registry in English.


> Смежное: [`AI_AGENT_EXAM.md`](AI_AGENT_EXAM.md) — пять дефектов в **самом KERN** (#731–#735), найденных на живых моделях. Это дефекты прибора, а не баги апстрима; они внесены туда с замером до/после.
> Каждый случай ниже — **настоящий коммит в настоящем репозитории**. Для каждого:
> точный код до фикса, что говорит KERN, контрпример и **живой прогон настоящего
> кода**, доказывающий, что дефект не бумажный. Команды воспроизводимы, артефакты
> лежат в `docs/evidence/real_history/`.

## Случай A — `boltons` коммит `5eb6cc0` («resolve negative Bits indices»)

Настоящий гард в `boltons/mathutils.py`, извлечён дословно для обеих ревизий:

```python
# BEFORE (5eb6cc0^)                 # AFTER (5eb6cc0)
def idx_ok(k, n):                   def idx_ok(k, n):
    if k >= n: return 0                 if k < 0: k = k + n
    return 1                            if k < 0 or k >= n: return 0
                                        return 1
```

**KERN (контракта в исходнике нет вообще):**

```
$ python3 tools/kern_contracts.py --diff-equiv idx_before.py idx_after.py
  [DIVERGED] idx_ok: РЕФАКТОРИНГ ИЗМЕНИЛ ПОВЕДЕНИЕ
     [КОНТРПРИМЕР] k = -1, n = 0, res_old = 1, res_new = 0
```

**Живое доказательство (настоящий Python, извлечённая логика):**

```
before(-1, 0) = 1   <- ПРИНИМАЕТ недопустимый индекс (баг)
after(-1, 0)  = 0   <- отвергает (фикс)
before(-6, 5) = 1   <- тоже принимает индекс -6 при длине 5
after(-6, 5)  = 0
```

То есть KERN обнаружил смысловое изменение, которое внёс настоящий фикс библиотеки, и
контрпример исполняем: гард до фикса принимал индекс, которого не существует.

## Случай B — `boltons` коммит `c1c25da` («Fix off-by-one in Bits length check»)

```diff
-        if val > 2 ** len_:
+        if val >= 2 ** len_:
```

**Живое доказательство:**

```
before(val=4, len_=2) = ACCEPT   <- 4 не влезает в 2 бита (баг)
after (val=4, len_=2) = REJECT   <- фикс отвергает
```

Реальное следствие, как сказано в самом сообщении коммита: `Bits(4, 2)` давало
3-битное значение `'100'`, объявляя длину 2, и молча ломало инвариант
`len`/`__getitem__`.

**KERN этот случай проверить НЕ может — и это записано, а не спрятано (#307):** гард
содержит `2 ** len_`, степень с **переменным** показателем, а это вне
поддерживаемого подмножества. `--diff-equiv` отвечает «нет одноимённых функций в
подмножестве». Это граница покрытия инструмента, и она записана в журнале.

## Случай C — QuixBugs `gcd` (настоящий баг в каноническом датасете)

```python
# buggy                          # dataset reference (fixed)
def gcd(a, b):                   def gcd(a, b):
    if b == 0: return a              if b == 0: return a
    return gcd(a % b, b)             return gcd(b, a % b)
```

**Живое доказательство:**

```
gcd_buggy(1, 2) -> RecursionError   <- реальный краш до фикса
gcd_fixed(1, 2) = 1
```

**KERN:** `tools/trace_explorer.py` помечает эту задачу как `DIVERGED` с крашем в
тестируемой функции, а после подстановки исправленного тела из датасета та же задача
становится `EXPLORED` (расхождения нет) — так и получается результат 40/40
(`docs/evidence/quixbugs_full.log`).

## Случай D — `tigerbeetle/tigerbeetle` @ `68958eb7`: настоящий дефект ПОРЯДКА в тесте (`#529`/T4c)

Найден 2026-11-08 слепым экзаменом по всему корпусу (942 файла, точность 35/35 = 1.00)
и оставлен после построчного разбора. Этот случай отличается от A–C: это не краш в
поставляемом коде и не исторический баг — это живой дефект порядка в тестовом файле
апстрима на закреплённом коммите.

`src/clients/python/tests/test_conformance.py`:

```python
6168    transfers_1 = client.lookup_transfers([transfer_2_id])
6169    transfer_lookup_1 = transfers_1[0]              # <- USE
6170    assert len(transfers_1) == 1                    # <- GUARD for the line above
```

`lookup_transfers` возвращает то, что ответил сервер. При **пустом** ответе строка 6169
бросает `IndexError: list index out of range`, а утверждение, которое объяснило бы
ситуацию («ожидается ровно один перевод»), **не выполняется никогда**. Отказ выглядит
как ошибка индекса в самой обвязке, а не как утверждение авторов.

**KERN (контракта и аннотаций в исходнике нет):**

```
$ python3 tools/kern_contracts.py --xray <tigerbeetle>/src
  src/clients/python/tests/test_conformance.py: [BOUNDS PATH]
    test_two_phase_transfer_creates_posts_voids_and_expires_two_phase_transfers:
    `transfers_1[0]` (строка 6169) — возможен выход за границы
```

**Патч (2 строки, готов в апстрим):**

```diff
--- a/src/clients/python/tests/test_conformance.py
+++ b/src/clients/python/tests/test_conformance.py
@@ -6168,8 +6168,8 @@ def test_two_phase_transfer_creates_posts_voids_and_expires_two_phase_transfers(
      transfers_1 = client.lookup_transfers([transfer_2_id])
-    transfer_lookup_1 = transfers_1[0]
      assert len(transfers_1) == 1
+    transfer_lookup_1 = transfers_1[0]
      assert transfers_1[0].id == transfer_2_id
```

После патча тот же вход (`[]`) даёт `AssertionError` с количеством, а не `IndexError`.
Квитанция: `docs/evidence/blind_p1_2026-11-07.log`, раздел `T4c`.

**Честная формулировка:** это дефект ДИАГНОСТИКИ теста, а не поставляемого сервера:
набор тестов всё равно падает при неверном ответе, но с сообщением, которое скрывает
причину. Записано здесь потому, что весь смысл слепого экзамена — судить чужой код по
его тексту, а не по его репутации.

## Случай E — `isamert/scheme.rs` @ `238b817b7f`: `derive(PartialOrd)` на дроби (`#4`)

`src/utils/fraction.rs`:

```rust
#[derive(Debug, PartialOrd, PartialEq, Clone, Copy)]
pub struct Fraction { pub n: i64, pub d: i64 }
```

Производный `PartialOrd` сравнивает `n`, а затем `d` — порядок **полей**, а не
**чисел**. `Fraction { n: 1, d: 3 } > Fraction { n: 1, d: 2 }` по полям, тогда как
`1/3 < 1/2`.

Достижимо из пользовательского ввода: `src/lexer.rs:36` сравнивает два
`Token::Fraction` через `partial_cmp`, а `src/parser.rs:32` передаёт сравнение
S-выражений в `Token::partial_cmp`. Поэтому `(< 1/3 1/2)` вычисляется в `#f` там, где
Scheme требует `#t`.

Квитанция: `rustc -O` на изолированном типе печатает `Greater`; `fractions.Fraction`
говорит `1/3 < 1/2`. Апстрим: [#4](https://github.com/isamert/scheme.rs/issues/4).

**Честная формулировка:** крейт не собирается на текущем стабильном rustc (162 ошибки,
например «trailing semicolon in macro used in expression position»), поэтому сам
интерпретатор запустить не удалось; отчёт говорит это прямо и опирается на путь вызова
выше плюс изолированный репродьюсер.

## Случай F — `kiesraad/abacus` @ `58c5f124b1`: переполнение `u64` в публичной `Fraction` (`#4393`)

`backend/apportionment/src/fraction.rs` реализует `Add`/`Ord`/`Eq` на «сырых»
произведениях `u64` без сокращения через `gcd`. Мейнтейнер отмечает, что их релизный
профиль ставит `overflow-checks = true`, поэтому арифметический дефект проявляется там
как **паника в релизе**, а не как молчаливое заворачивание; числа ниже получены сборкой
с выключенными проверками — именно это даёт клон без такой настройки профиля:

```rust
Fraction::new(1, 5_000_000_000) + Fraction::new(1, 5_000_000_000)
// -> 10000000000 / 6553255926290448384   (expected 1/2500000000)
```

`25e18 − 2^64 = 6_553_255_926_290_448_384`: одно заворачивание. `Ord` ломается
**асимметрично**, без всякого предварительного переполнения —
`Fraction::new(5_000_000_000, 1).cmp(&Fraction::new(10^19, 5_000_000_000))` возвращает
`Less`, тогда как `5e9 > 2e9`.

Апстрим: [#4393](https://github.com/kiesraad/abacus/issues/4393) — **закрыто
мейнтейнером как дубликат их собственной задачи #3179**, с благодарностью за отчёт.
То есть дефект подтверждён, но это независимое переоткрытие, а не новая находка: он был
найден с нуля, без знания их бэклога.

**Честная формулировка:** отчёт **превентивный**. `Fraction` пока не создаётся в
активных путях распределения мест (`list_averages` / `max_remainder` объявлены, но не
заполняются), поэтому ни один результат выборов сегодня не затронут. Утверждение — про
контракт публичного API, и ничего больше.

## Случай G — `mahmoud/boltons` @ `d31d821d56c8`: неверный тип исключения (`#800`)

`IndexedSet().pop()` без аргумента обходит внутренний список и выпускает наружу
`IndexError: pop from empty list`, тогда как `MutableSet.pop()` обещает `KeyError`.
Вызывающий код, написанный как `except KeyError`, молча промахивается.

Апстрим: [#800](https://github.com/mahmoud/boltons/issues/800) — исправлено
независимым участником (см. таблицу исходов).


## Случай H — `ad-si/Woxi` @ `c42f615822`: `Rational` выводит `Ord` (BigInt, `#2704`)

`crates/woxi-reduce/src/exact.rs:12`:

```rust
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Rational {
  pub numerator: BigInt,
  pub denominator: BigInt,
}
```

Тот же класс, что и в случае E, но здесь `BigInt` снимает любое объяснение через
переполнение — единственная причина это сам derive. Достижимость доказана **снятием
трейтов и ответом rustc**, а не грепом:

```
$ cargo check --workspace --tests        # `PartialOrd, Ord` stripped from the derive
error[E0277]: the trait bound `Rational: Ord` is not satisfied
  --> crates/woxi-reduce/src/affine.rs:36:3   | pub constant: Rational,
  --> crates/woxi-reduce/src/affine.rs:37:3   | pub coefficients: BTreeMap<Variable, Rational>,
error[E0599] --> crates/woxi-reduce/src/presburger.rs:353:16
```

То есть `AffineTerm` (линейная форма) выводит `Ord`, который делегирует
лексикографическому сравнению, а группировка остатков Пресбургера ведёт ключ по
`(BigInt, BTreeMap<Variable, Rational>)`.

**Честная формулировка:** `PartialEq` выведен так же, а `new()` сокращает, поэтому
`Eq`/`Ord` согласованы и инварианты `BTreeMap` соблюдены — ни неверного ответа, ни
паники не наблюдалось. Утверждение только в том, что там, где важен числовой порядок
коэффициентов, возвращается порядок полей.

Апстрим: [#2704](https://github.com/ad-si/Woxi/issues/2704) — **закрыт самим автором
и исправлен в `dd05bc2`** (см. таблицу исходов).

## Случай I — `boa-dev/boa` @ клон эпохи `502206e50e`: `Eq`/`Hash` расходятся на `-0.0` (`#5678`)

`core/engine/src/value/hash.rs` реализует `PartialEq` для публичного `JsValue` через
`SameValueZero` (то есть `+0.0 == -0.0`) плюс `impl Eq`, а `Hash` реализует через
хэширование `f64::to_bits()` — где два нуля различаются (`0x0000…` против `0x8000…`).
Поэтому вставка ключа и последующий поиск по нему не совпадают.

Подтверждено на `boa_engine v0.22.0` модульным тестом в `core/engine/src/value/tests.rs`:

```rust
let a = JsValue::new(0.0_f64);
let b = JsValue::new(-0.0_f64);
let mut set = HashSet::new();
set.insert(a.clone());
assert_eq!(a, b);                                      // passes
assert!(set.contains(&b), "Eq/Hash contract broken");  // FAILS
```

```text
thread 'value::tests::kern_eq_hash_minus_zero' panicked: Eq/Hash contract broken
test result: FAILED. 0 passed; 1 failed
```

Тот же раскол существует между вариантами: `Integer32(0)` хэшируется как `0.0f64`, а
`Float64(-0.0)` как `0x8000…`, и при этом они сравниваются равными.

**Честная формулировка:** это *не* утверждение про NaN — `tag_f64` в
`value/inner/nan_boxed.rs` канонизирует любой NaN при создании, поэтому полезные
нагрузки NaN внутри `JsValue` различаться не могут. Утекает только знак нуля.
Реализации трейтов — публичный API опубликованного крейта (`boa_engine`), что и делает
отчёт отправляемым, хотя сам движок пока не ведёт ни одну карту по `JsValue`.

Апстрим: [#5678](https://github.com/boa-dev/boa/issues/5678). Класс теперь детектируется
статически `law_hunter.py --rust` как **eq-hash-mismatch** (подтип A: `to_bits()` в

## Случай J — `swc-project/swc` @ `49c4bb202b`: `Number` выводит `Eq`, но кодирует знак нуля в `Hash` (`#12815`)

`crates/swc_css_ast/src/value.rs`:

```rust
#[ast_node("Number")]
pub struct Number { pub span: Span, pub value: f64, pub raw: Option<Atom> }
implement Eq for Number {}

#[allow(clippy::derived_hash_with_manual_eq)]
impl Hash for Number {
    fn hash<H: Hasher>(&self, state: &mut H) {
        fn integer_decode(val: f64) -> (u64, i16, i8) {
            let bits: u64 = f64::to_bits(val);
            let sign: i8 = if bits >> 63 == 0 { 1 } else { -1 };
            /* ... mantissa, exponent ... */
            (mantissa, exponent, sign)
        }
        self.span.hash(state);
        integer_decode(self.value).hash(state);
    }
}
```

`0.0` декодируется в `(0, 0, +1)`, `-0.0` — в `(0, 0, -1)`: равные значения, разные
хэши. Поле `raw` не хэшируется вовсе, поэтому `None` контракт не спасает, а
минификаторы синтезируют числа с `raw: None` и `DUMMY_SP`.

Подтверждено через `cargo test -p swc_css_ast`:

```text
thread 'value::kern_eq_hash_test::number_eq_hash_minus_zero' panicked at
crates/swc_css_ast/src/value.rs:611:9: Eq/Hash contract broken on -0.0
test result: FAILED. 0 passed; 1 failed
```

**Честная формулировка:** `swc_ecma_ast::Number` документирует противоположное
(правильное) поведение — его `PartialEq` различает `+0` и `-0` — то есть JS-сторона
того же репозитория это уже обрабатывает; не обрабатывает только CSS-крейт. Отчёт так и
говорит, и именно это делает его аргументом о согласованности, а не вопросом вкуса.

Апстрим: [#12815](https://github.com/swc-project/swc/issues/12815) — **закрыто
мейнтейнером как «не планируется», со ссылкой на `AGENTS.md`**. Их `AGENTS.md`
направляет баги, найденные статическим анализом, в отдельный трекер
(`swc-project/swc-ai-issues`) и прямо говорит не заводить их в `swc-project/swc`;
отчёт был воспроизведён `cargo test -p swc_css_ast`, но заведён не в тот трекер.
Записано здесь как «воспроизведено, но не принято», а не как принятый фикс.

## Случай K — `surrealdb/surrealdb` (28k ★): `Value` объявляет `Eq`, `Geometry` хэширует биты (`#7715`)

`Value` выводит `Hash` и `PartialEq` и объявляет `impl Eq for Value {}`
(`surrealdb/types/src/value/mod.rs:87`, `:140`). Вариант `Geometry` разрешает эти два
derive в разные реализации: `derive(Hash)` вызывает написанный вручную
`impl hash::Hash for Geometry`, который хэширует `p.x().to_bits()`, а
`derive(PartialEq)` вызывает производный `PartialEq for Geometry`, который сравнивает
`geo_types::Point<f64>` численно. Поэтому `Point(0.0, 0.0)` равен
`Point(-0.0, -0.0)` и хэшируется иначе.

Подтверждено живьём через `cargo test -p surrealdb-types`:

```text
thread 'value::kern_test::kern_geometry_eq_hash' panicked at value/mod.rs:1727:
Eq/Hash contract broken on Geometry(-0.0)
test result: FAILED. 0 passed; 1 failed
```

Отчёт отмечает, что `Number::hash` в том же крейте уже решает это через
`Canonical::of(*self)`, то есть дисциплина существует, а `Geometry` её обходит.
Апстрим: [#7715](https://github.com/surrealdb/surrealdb/issues/7715).

## Случай L — `vectordotdev/vector` (19k ★): `MetricRef` как ключ `IndexMap` (`#27277`)

`src/sinks/prometheus/exporter.rs` держит метрики в
`IndexMap<MetricRef, (Metric, MetricMetadata)>` (`:239`) и ищет их через
`metrics.entry(MetricRef::from_metric(&normalized))` (`:630`). `MetricRef` реализует
`PartialEq` численно по `bounds: Option<Vec<f64>>` и объявляет `impl Eq`, а `Hash`
подаёт каждую границу как `bound.to_bits()`. Поэтому граница гистограммы, пришедшая
сначала как `-0.0`, а потом как `0.0`, даёт две записи, и экспортёр печатает одно и то
же семейство метрик в `/metrics` дважды.

Подтверждено живьём через
`cargo test --lib --no-default-features --features sinks-prometheus`:

```text
thread '...metric_ref_eq_hash_minus_zero' panicked at exporter.rs:1986:
Eq/Hash contract broken on -0.0 bound
test result: FAILED. 0 passed; 1 failed; 580 filtered out
```

Апстрим: [#27277](https://github.com/vectordotdev/vector/issues/27277).

## Случай M — `lancedb/lance`: `HilbertUDF` хэширует биты bbox (`#11344`)

хэше при числовом `eq`).


`rust/lance-geo/src/rtree/sort/hilbert_sort.rs` сравнивает `bbox.minx()`/`miny()`/
`maxx()`/`maxy()` численно в `PartialEq`, объявляет `impl Eq` и хэширует те же
координаты как `to_bits()`. `HilbertUDF` — это `ScalarUDFImpl`, а DataFusion требует
`Eq + Hash` для пользовательских функций, потому что планировщик хранит их в
структурах на хэшах (CSE, дедупликация проекций).

Подтверждено живьём через `cargo test -p lance-geo --lib hilbert_udf_eq_hash_minus_zero`:

```text
thread 'rtree::sort::hilbert_sort::kern_eq_hash_test::hilbert_udf_eq_hash_minus_zero'
panicked at hilbert_sort.rs:349: Eq/Hash contract broken on -0.0 bbox
test result: FAILED. 0 passed; 1 failed; 97 filtered out
```

Апстрим: [#11344](https://github.com/lance-format/lance/issues/11344) — помечено
мейнтейнерами `bug`, исправление влито (`#11345`).

## Случай N — `databendlabs/databend` (9.5k ★): `DataValue` хэширует float по битам (`#21155`)

`DataValue` выводит `PartialEq`, объявляет `impl Eq for DataValue {}` и реализует
`Hash` вручную через `DataValue::Float64(v) => v.to_bits().hash(state)`. Поэтому
`Float64(0.0)` и `Float64(-0.0)` сравниваются равными и хэшируются по-разному, что
ломает любую группировку на хэшах (ключи GROUP BY, множества DISTINCT, hash join).

Подтверждено в раннере GitHub Actions (на локальной машине нет `clang`):

```text
thread 'data_value::kern_eq_hash_test::kern_eq_hash_minus_zero' panicked at
src/query/datavalues/src/data_value.rs:74:9: Eq/Hash contract broken on -0.0
test result: FAILED. 0 passed; 1 failed
```

Крейт по-прежнему в живом графе сборки — `src/query/expression` и
`storages/common/table_meta` зависят от `databend-common-datavalues`.
Апстрим: [#21155](https://github.com/databendlabs/databend/issues/21155) —
**разобрано в тот же день и назначено инженеру** (исполнитель `@SkyFan2002`), что стало
первым внешним принятием отчёта из этого аудита.

## Случай O — `gleam-lang/gleam` (19k ★): `LiteralFloatValue` хэширует биты, сравнивает числа (`#6524`)

`LiteralFloatValue` оборачивает `f64`, выводит `PartialEq`, объявляет `impl Eq` и
хэширует `self.0.to_bits()`. Его собственный doc-комментарий объясняет, почему `Eq`
корректен (NaN отсекается на входе, поэтому рефлексивность держится), — но это
рассуждение не покрывает пару `Eq`/`Hash`: `0.0 == -0.0` истинно, а `to_bits()` даёт
`0x0000…` и `0x8000…`. `LiteralFloatValue::parse("-0.0")` публичен и фильтрует только
NaN, поэтому значение достижимо.

Подтверждено живьём через `cargo test -p gleam-core --lib kern_eq_hash_minus_zero`:

```text
thread 'parse::kern_eq_hash_test::kern_eq_hash_minus_zero' panicked at
compiler-core/src/parse.rs:5653:9: Eq/Hash contract broken on -0.0
test result: FAILED. 0 passed; 1 failed; 3671 filtered out
```

Апстрим: [#6524](https://github.com/gleam-lang/gleam/issues/6524) — закрыто: отчёт
показывал расхождение на уровне трейтов без сквозного, видимого пользователю пути; этот
пробел стал правилом для новых отчётов.

## Случай P — `zellij-org/zellij` (23k ★): `RunPlugin` хэширует поля, которые `eq` игнорирует (`#5969`)

`RunPlugin` выводит `Hash` по всем четырём полям и объявляет `impl Eq`, а написанный
вручную `PartialEq` сравнивает только `location` и `configuration`. Линт, который поймал
бы это (`clippy::derive_hash_xor_eq`), **явно заглушён**:

```rust
#[allow(clippy::derive_hash_xor_eq)]
#[derive(Debug, Serialize, Deserialize, Clone, Hash, Default)]
pub struct RunPlugin { _allow_exec_host_cmd: bool, location: ..., configuration: ..., initial_cwd: Option<PathBuf> }

impl PartialEq for RunPlugin {
    fn eq(&self, other: &Self) -> bool {
        (&self.location, &self.configuration) == (&other.location, &other.configuration)
    }
}
```

То есть два плагина, различающиеся только `initial_cwd`, сравниваются равными и
хэшируются по-разному. Подтверждено живьём через
`cargo test -p zellij-utils --lib run_plugin_eq_hash_cwd`:

```text
thread 'input::layout::kern_eq_hash_test::run_plugin_eq_hash_cwd' panicked at
zellij-utils/src/input/layout.rs:2226:9: Eq/Hash contract broken on initial_cwd
test result: FAILED. 0 passed; 1 failed; 1205 filtered out
```

Апстрим: [#5969](https://github.com/zellij-org/zellij/issues/5969).

## Случай Q — `bevyengine/bevy` (37k ★): `GizmoLineStyle` расщепляет кэш GPU-конвейеров (`#26635`)

`GizmoLineStyle` выводит `PartialEq`, объявляет `impl Eq` и хэширует вариант `Dashed`
через `gap_scale.to_bits()` / `line_scale.to_bits()`. `0.0` и `-0.0` сравниваются
равными и хэшируются по-разному.

Тип является полем `LineGizmoPipelineKey`, а это `Specializer::Key` кэша
`SpecializedRenderPipelines` в обоих путях рендера:
`crates/bevy_gizmos_render/src/pipeline_2d.rs:99` и `pipeline_3d.rs:123`. Поэтому две
гизмо, различающиеся только знаком нуля, специализируют два рендер-конвейера для
визуально одинаковой линии.

Подтверждено живьём на `rustc 1.100.0` через
`cargo test -p bevy_gizmos --lib --no-default-features`:

```text
thread 'config::kern_eq_hash_test::gizmo_line_style_eq_hash_minus_zero' panicked at
crates/bevy_gizmos/src/config.rs:326:9: Eq/Hash contract broken on -0.0
test result: FAILED. 0 passed; 1 failed
```

Второстепенное: `gap_scale`/`line_scale` — это `f32`, а `impl Eq` объявлен, поэтому
`NaN` в масштабе ломает рефлексивность.

Апстрим: [#26635](https://github.com/bevyengine/bevy/issues/26635) — PR с фиксом
[#26727](https://github.com/bevyengine/bevy/pull/26727), **одобрен мейнтейнером**
(`mergeable=MERGEABLE`, 25 проверок pass, 11 skipped); описание было переписано вручную
после их запроса по AI-политике, и это само по себе часть записи.


## Случай R — `dimforge/kiss3d` (1.8k ★): хэш по битам против числового eq в дедупликации меша (`#419`)

`HashableVec3` существует, чтобы быть ключом `HashMap` («uses bit representation of f32
values for hashing»), но его `PartialEq` сравнивает `Vec3` численно, поэтому `0.0` и
`-0.0` равны и хэшируются по-разному. Ключ используется в
`split_index_buffer_and_recover_topology` (`src/procedural/utils.rs:177`), чей
doc-комментарий обещает «the same id to each identical vertex».

Подтверждено живьём через `cargo test --lib hashable_vec3_eq_hash_minus_zero`:

```text
thread 'procedural::utils::kern_eq_hash_test::hashable_vec3_eq_hash_minus_zero' panicked at
src/procedural/utils.rs:277:9: Eq/Hash contract broken on -0.0 (left: None, right: Some(1))
```

Апстрим: [#419](https://github.com/dimforge/kiss3d/issues/419).

## Случай S — `dagster-io/dagster` (~12k ★): закэшированная проба часового пояса замораживает сезонный ответ (`#34468`)

Первый трофей ветки `lru-effects`. `has_nonzero_minute_offset(tz_str)` обёрнута в
`@functools.cache`, но читает `datetime.datetime.now()`, поэтому её ответ заморожен на
всё время жизни `dagster-daemon`. Для `Australia/Lord_Howe` (+10:30 зимой, +11:00 летом)
ответ False в январе и True в июле, а флаг управляет `use_timezone_minute_resolution`
для почасовых расписаний.

Живое воспроизведение (то же тело, инъектируемые часы):

```text
Australia/Lord_Howe:
  fresh:  January=False  July=True   -> answer changes: True
  cached: January=False  July=False  -> stale: True
America/New_York:
  fresh:  January=False  July=False  -> answer changes: False
```

Второй дефект: `datetime.now()` читает настенные часы демона, а не дату вычисляемого
тика, поэтому даже кэш с ключом по дате неверен для бэкфиллов и будущих тиков.

Апстрим: [#34468](https://github.com/dagster-io/dagster/issues/34468). Фикс на ревью:
[#34469](https://github.com/dagster-io/dagster/pull/34469) берёт смещение на 1 января
и 1 июля, ровно как предложено здесь, и добавляет тест итератора cron.

## Случай T — `typst/typst` (~38k ★): `Scalar` и `ProcessColor` хэшируются не так, как сравниваются (`#9103`)

`Scalar` — числовая основа `Abs`, `Em`, `Angle` и `Ratio`:

```rust
impl Eq for Scalar {}
impl PartialEq for Scalar { fn eq(&self, other: &Self) -> bool { self.0 == other.0 } }
impl Hash for Scalar { fn hash<H: Hasher>(&self, state: &mut H) { self.0.to_bits().hash(state); } }
```

Подтверждено живьём через `cargo test -p typst-utils --lib` на настоящем крейте,
только публичный API (`Scalar::new(0.0)` против `Scalar::new(-0.0)`):

```text
thread 'scalar::eq_hash_test::scalar_eq_hash_minus_zero' panicked at
crates/typst-utils/src/scalar.rs:302:9:
assertion `left == right` failed: Eq/Hash contract broken on -0.0
  left: None
 right: Some(1)
```

Тот же отчёт покрывает `ProcessColor`, где хуже: `PartialEq` сравнивает
`to_vec4_u8()` (округление до 8 бит), а `Hash` хэширует неокруглённые биты `to_vec4()`,
поэтому любые два цвета, различающиеся меньше чем на `1/255`, сравниваются равными и
хэшируются по-разному — достижимо обычным `color.mix(...)`, без всякого `-0.0`.

Апстрим: [#9103](https://github.com/typst/typst/issues/9103) — закрыто мейнтейнером как
«задумано»: живой `cargo test` воспроизвёл расхождение на уровне трейтов, но намеренная
семантика дефектом не является.

## Внешнее принятие

Отчёты этой серии, которые подхватили мейнтейнеры:

| Отчёт | Реакция |
|---|---|
| [dagster#34468](https://github.com/dagster-io/dagster/issues/34468) | взят участником, который сделает пробу зависящей только от зоны — фикс, предложенный в отчёте |
| [boa#5678](https://github.com/boa-dev/boa/issues/5678) | взят участником, который канонизирует ноль и добавит регрессионные тесты `HashSet`/`HashMap` |
| [lance#11344](https://github.com/lance-format/lance/issues/11344) | помечен мейнтейнерами как `bug` |
| [databend#21155](https://github.com/databendlabs/databend/issues/21155) | назначен инженеру |

## Случай U — `zed-industries/zed` (~60k ★): `Pixels`, `RenderGlyphParams`, `DocumentColor` (`#67334`)

Три типа реализуют `Eq` с числовым `PartialEq` и `Hash` через `to_bits()`: `Pixels`
(`crates/gpui/src/geometry.rs`), `RenderGlyphParams` (`crates/gpui/src/text_system.rs`,
ключ `raster_bounds: RwLock<FxHashMap<RenderGlyphParams, Bounds<DevicePixels>>>`) и
`DocumentColor` (`crates/project/src/project.rs`, четыре канала `lsp::Color`).

Подтверждено живьём в настоящем рабочем пространстве через
`cargo test -p gpui --test eq_hash_probe` на `d31d1074a07b`:

```text
thread 'pixels_and_glyph_params_eq_hash_minus_zero' panicked at
crates/gpui/tests/eq_hash_probe.rs:13:5: Eq/Hash contract broken on -0.0
  left: None
 right: Some(1)
```

Дополнительная находка: `Pixels` также реализует `Ord` через `f32::total_cmp`, который
таки различает `-0.0` и `0.0`, поэтому производный `PartialEq` расходится и с порядком
самого типа.

Апстрим: [#67334](https://github.com/zed-industries/zed/issues/67334) — исправлено
влитым PR мейнтейнера (`#67346`).


## Случай V — `gluesql` (3.1k ★, SQL-движок): `Key::cmp` обходит `OrderedFloat` (`#2096`)

Первый трофей класса `eq-ord-mismatch`. `Key` оборачивает float в `OrderedFloat`, чтобы
они могли быть `Eq + Ord + Hash`, и его `PartialEq` выведен (то есть `-0.0 == 0.0`), но
написанный вручную `Ord` вызывает `l.total_cmp(&r.0)`, что через `Deref` разрешается в
`f64::total_cmp`. Поэтому равные ключи уходят в разные ветки дерева.

Подтверждено живьём через `cargo test -p gluesql-core --lib eq_ord_probe` на `main`:

```text
thread 'data::key::eq_ord_probe::key_eq_and_ord_agree_on_signed_zero' panicked at
core/src/data/key.rs:909:9: lookup by an equal key must hit
  left: None
 right: Some(1)
```

`BTreeMap<Key, _>` — это и есть движок хранения в памяти, поэтому `FLOAT` `PRIMARY KEY`
принимает и `-0.0`, и `0.0`, а поиск по равному значению не находит сохранённую строку.
Апстрим-задача #1409 (миграция на `OrderedFloat`) всё ещё открыта, то есть до завершения
не хватает одной строки.

Апстрим: [#2096](https://github.com/gluesql/gluesql/issues/2096).

## Случай W — `Dicklesworthstone/fast_vector_similarity` (430 ★): `normalized_mutual_information` падает на `NaN` (`#2`)

`src/lib.rs:303-306` вычисляют экстремумы входа через `partial_cmp(...).unwrap()`.
`f64::NAN` — допустимое значение типа параметра, и `partial_cmp` возвращает `None`
именно тогда, поэтому любой вызывающий, в чьих данных есть `NaN` (импорт CSV,
результаты других вычислений с плавающей точкой), получает аварию вместо числа.

```rust
let x = Array1::from(vec![1.0_f64, f64::NAN, 2.0]);
let y = Array1::from(vec![1.0_f64, 2.0, 3.0]);
normalized_mutual_information(&x, &y);
// thread 'main' panicked at src/lib.rs:303:62: called `Option::unwrap()` on a `None` value
```

**Почему это не задумано:** три других места в ТОМ ЖЕ файле (`:16`, `:111`, `:417`) уже
используют `unwrap_or(std::cmp::Ordering::Equal)`. Значит автор уже выбрал безопасную
форму в другом месте, и предложенный фикс просто применяет её к оставшимся четырём
строкам.

Воспроизведено локально: `cargo run --release`, коммит `5048c1a`, x86_64 Linux.

**Исправлено в апстриме:** задача закрыта как выполненная, и гард применён ко всему
файлу, а не только к упомянутой функции — хелпер `has_non_finite` теперь стоит перед
семью точками входа (`lib.rs:95, 192, 228, 302, 329, 366`) и возвращает `f64::NAN`
вместо аварии. Апстрим:
[#2](https://github.com/Dicklesworthstone/fast_vector_similarity/issues/2).

## Случай X — `ghdl/ghdl` (~2.9k ★): `is_option` падает на пустом аргументе (`#3521`)

`src/main.rs:254` вызывает `arg.chars().nth(0).unwrap()`, тогда как его собственный
docstring говорит, что функция возвращает true, когда аргумент «начинается с `-`».
Пустая строка — допустимый `&str` и возможный аргумент командной строки, а
`"".chars().nth(0)` равно `None`, поэтому вызов завершается аварией вместо `false`.
Docstring и `str::starts_with` согласованы между собой; отличается только реализация.

Воспроизведено компиляцией функции как написано и вызовом с пустой строкой:
`thread 'main' panicked at ghdl_iso.rs:3:24: called Option::unwrap() on a None value`.

Достижимо из `for arg in &args[1..] { if is_option(&arg) {` (`:610`), где `args`
приходит из `env::args()` (`:986`) через `expand_args` (`:945`) без фильтра пустых
строк. Наблюдалось на коммите `39bd390226`.

Апстрим: [#3521](https://github.com/ghdl/ghdl/issues/3521).

## Случай Y — `plotters-rs/plotters` (`0.3.7`, HEAD `c63248e0cf7c`): `Quartiles::new` падает на `NaN` (`#749`)

`plotters/src/data/quartiles.rs:46-48`:

```rust
pub fn new<T: Into<f64> + Copy + PartialOrd>(s: &[T]) -> Self {
    let mut s = s.to_owned();
    s.sort_unstable_by(|a, b| a.partial_cmp(b).unwrap());   // NaN => None => panic
```

`Quartiles` реэкспортируется прелюдом (`plotters/src/lib.rs:894`), поэтому паника
достижима из кода пользователя: один `NaN` в данных заставляет `partial_cmp` вернуть
`None`, а `unwrap()` убивает процесс вызывающего. `NaN` — законный `f64` и встречается в
реальных данных (пропущенные измерения, `0.0 / 0.0`, десериализованный `null`), а
doc-комментарий к `new` не называет предусловия про NaN.

Физически подтверждено компиляцией того же замыкания отдельно (`rustc`, без обвязки и
без KERN во время запуска):

```text
thread 'main' panicked at nan_panic.rs:4:48: called `Option::unwrap()` on a `None` value
exit code 101
```

**Честная формулировка:** это класс *данных*, а не *параметра*. Для контраста — находка
`astroML` той же ночи: там `z0 = 0` лежит вне области определения параметра (это масштаб
распределения, и единственный вызывающий строит `xmin = 0.1 * z0`), поэтому `CONFIRMED`
был понижен до `DEGENERATE_INPUT` и отчёт **не** отправлялся. Здесь же библиотека
потребляет произвольные измеренные данные, и законное значение её роняет — тот же класс
`nan-sort`, что дал фикс в `fast_vector_similarity` (случай W).

Найдено статически `rust_laws_extra` (`partial_cmp(..).unwrap()` по float в публичном
Rust API), затем прочитано вручную. Два дефекта этого детектора найдены тем же проходом
и исправлены в `33e428cc`: попадание внутри `#[cfg(test)] mod tests` и попадание,
подписанное чужим именем функции (`solve_monotonic_for_y` для строки, живущей в
`CubicBez::extrema`).

Апстрим: [#749](https://github.com/plotters-rs/plotters/issues/749) — задача; PR
[#750](https://github.com/plotters-rs/plotters/pull/750) реализует фикс в одну строку
плюс регрессионный тест, с замером до/после на самом крейте
(`cargo test -p plotters --lib data::quartiles`).


## Исходы в апстриме

Последнее проверенное состояние отчётов выше:

| Исход | Отчёт | Детали |
|---|---|---|
| **Pull request открыт** | `iio` | 12 мест выделения памяти в 11 декодерах плюс писатель ASC/PNM берут `w * h * ...` в 32-битном `int`; мейнтейнер ответил, что вольёт чистый патч, и [#24](https://github.com/mnhrdt/iio/pull/24) — этот патч: один хелпер и 13 мест вызова |
| **Исправлено** | `woxi` | автор сам закрыл отчёт про лексикографический `Ord` и исправил его в `dd05bc2` |
| **Исправлено** | `zed` | PR, влитый мейнтейнером, реализует канонизацию знака нуля для трёх типов из отчёта |
| **Одобрено, ждёт мержа** | `bevy` | [#26727](https://github.com/bevyengine/bevy/pull/26727) реализует канонизацию знака нуля для `GizmoLineStyle`; мейнтейнер одобрил (`mergeable=MERGEABLE`, 25 проверок pass, 11 skipped) после того, как описание переписали вручную, как требует их AI-политика |
| На ревью | `dagster` | PR участника заменяет пробу по настенным часам фиксированными зимней и летней датами, как предложено |
| PR открыт | `boltons` | PR независимого участника бросает `KeyError` из `IndexedSet.pop()` |
| PR открыт | `lance` | автоматический фиксер открыл PR, нормализующий знак нуля в хэшах Гильберта |
| Подтверждено (баг) | `lance` | помечено мейнтейнерами `bug` |
| Разобрано | `databend`, `boa` | назначено инженеру / взято участником |
| Подтверждено (дубликат) | `abacus` | закрыто мейнтейнером как дубликат их собственной задачи |
| Закрыто (политика) | `swc` | находки статического анализа направляются в отдельный репозиторий их `AGENTS.md` |
| Закрыто (нет пути) | `gleam` | отчёт показывал расхождение на уровне трейтов без сквозного, видимого пользователю пути; этот пробел теперь правило для новых отчётов |
| Закрыто (задумано) | `typst` | мейнтейнер ответил, что поведение намеренное; живой `cargo test` воспроизвёл расщепление трейтов, но намеренная семантика дефектом не является |
| PR открыт | `plotters` | [#750](https://github.com/plotters-rs/plotters/pull/750) (задача [#749](https://github.com/plotters-rs/plotters/issues/749)) — `Quartiles::new` больше не падает на `NaN`; добавлен регрессионный тест, до/после измерено `cargo test` |

## Сводка

| Случай | Репозиторий / коммит | Вердикт KERN | Живое доказательство |
|---|---|---|---|
| A | `boltons` `5eb6cc0` | **DIVERGED** + свидетель `k = -1, n = 0` | гард до фикса принимает недопустимый индекс |
| B | `boltons` `c1c25da` | **не проверяемо** (#307, переменный показатель) | `Bits(4, 2)` принималось до фикса |
| C | QuixBugs `gcd` | **DIVERGED** (краш) | `RecursionError` на `gcd(1, 2)` |
| D | `tigerbeetle` `68958eb7` | **BOUNDS PATH** (индекс раньше своего гарда) | `[]` → `IndexError` вместо `assert` авторов |
| E | `isamert/scheme.rs` `238b817b7f` | **DIVERGED** (порядок, не значение) | `1/3 > 1/2` от `derive(PartialOrd)`; `#4` |
| F | `kiesraad/abacus` `58c5f124b1` | **DIVERGED** в `--release` (превентивно) | `1/5e9 + 1/5e9` → `10000000000/6553255926290448384`; `#4393` (дубль #3179, подтверждено) |
| G | `boltons` `d31d821d56c8` | **CONTRACT** (неверный класс исключения) | `IndexedSet().pop()` → `IndexError`, не `KeyError`; `#800` |
| J | `swc-project/swc` `49c4bb202b` (31k ★) | **EQ/HASH SPLIT** на `-0.0` | `(0,0,+1)` против `(0,0,-1)` в `integer_decode`; `cargo test -p swc_css_ast`; `#12815` (закрыто: развод по AGENTS.md) |
| V | `gluesql` `main` (3.1k ★) | **EQ/ORD SPLIT** в `BTreeMap` первичного ключа | `cargo test -p gluesql-core` → FAILED; `#2096` |
| U | `zed` `d31d1074a07b` (~60k ★) | **EQ/HASH SPLIT** в `Pixels`, кэше глифов, `DocumentColor` | `cargo test -p gpui --test` → FAILED; `#67334` |
| T | `typst` `main` (~38k ★) | **EQ/HASH SPLIT** на `Scalar` + `ProcessColor` | `cargo test -p typst-utils --lib` → FAILED; `#9103` |
| S | `dagster` `master` (~12k ★) | **CACHED CLOCK** в cron почасового расписания | живое воспроизведение; `#34468` |
| R | `kiss3d` `03727cd296` (1.8k ★) | **EQ/HASH SPLIT** в дедупликации вершин меша | `cargo test --lib` → FAILED; `#419` |
| Q | `bevy` `8c3f96155d` (37k ★) | **EQ/HASH SPLIT** в ключе GPU-конвейера | `cargo test -p bevy_gizmos` → FAILED; `#26635` |
| P | `zellij` `62cfa6c36d` (23k ★) | **EQ/HASH SPLIT** по игнорируемым полям | `cargo test -p zellij-utils` → FAILED; `#5969` |
| O | `gleam` `05fb252bf8` (19k ★) | **EQ/HASH SPLIT** на `LiteralFloatValue(-0.0)` | `cargo test -p gleam-core` → FAILED; `#6524` |
| N | `databend` `77137bc2ad` (9.5k ★) | **EQ/HASH SPLIT** на `Float64(-0.0)` | `cargo test -p databend-common-datavalues` → FAILED (облако); `#21155` |
| M | `lance` `e03f5e2f9d` | **EQ/HASH SPLIT** на bbox `-0.0` | `cargo test -p lance-geo` → FAILED; `#11344` |
| L | `vector` (19k ★) | **EQ/HASH SPLIT** в ключе `IndexMap` | границы `MetricRef`: `cargo test` → FAILED; `#27277` |
| K | `surrealdb` (28k ★) | **EQ/HASH SPLIT** на `Value::Geometry` | `cargo test -p surrealdb-types` → FAILED; `#7715` |
| I | `boa-dev/boa` (5.8k ★) | **EQ/HASH SPLIT** на `-0.0` | `JsValue::new(0.0) == JsValue::new(-0.0)`, `HashSet::contains` → `false`; `cargo test -p boa_engine`; `#5678` |
| H | `ad-si/Woxi` `c42f615822` | **ORD derives** (доказано rustc) | `Rational{numerator: BigInt, …}` лексикографически; `E0277` в `affine.rs:36,37`, `E0599` в `presburger.rs:353`; `#2704` |
| Y | `plotters` `c63248e0cf7c` (0.3.7) | **NAN-SORT** в публичном API прелюда | `Quartiles::new(&[1.0, f64::NAN, 2.0])` — отдельный прогон `rustc`: `Option::unwrap()` на `None`, rc=101; `#749` |

Честная формулировка: три из четырёх детектируются KERN, один лежит вне подмножества и
назван таковым. Ни один из них не является новой CVE — это **настоящие** дефекты
(исторические в A–C, живые в D), и ценность упражнения в том, что KERN находит их по
одному только коду.

