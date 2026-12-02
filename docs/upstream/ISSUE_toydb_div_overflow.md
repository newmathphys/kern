# ISSUE — `toydb`: `MIN / -1` and `MIN % -1` panic the engine, while `+ - * ^` return a clean error

**Target:** `erikgrinaker/toydb`, `src/sql/types/value.rs` — `checked_div` (204–217), `checked_rem` (264–277)
**Reached from:** `src/sql/types/expression.rs:164` (`Divide`) and `:184` (`Remainder`)
**Slice:** `master` as of 2026-12-02 (shallow clone, grepped locally)
**Status:** drafted, NOT sent. Sending is a human action.

## What is wrong

Five of the six arithmetic operators guard integer overflow with `checked_*`:

```rust
checked_add  -> lhs.checked_add(*rhs)  => None => errinput!("integer overflow")   // line 189
checked_mul  -> lhs.checked_mul(*rhs)  => None => errinput!("integer overflow")   // line 222
checked_pow  -> lhs.checked_pow(rhs)   => None => errinput!("integer overflow")   // line 246
checked_sub  -> lhs.checked_sub(*rhs)  => None => errinput!("integer overflow")   // line 284
```

`checked_div` and `checked_rem` do not. Both guard the **zero divisor** and then use raw `/` and `%`:

```rust
( Integer(_), Integer(0) ) => return errinput!("can't divide by zero"),   // line 208 / 268
( Integer(lhs), Integer(rhs) ) => Integer(lhs / rhs),                     // line 209  <-- raw `/`
( Integer(lhs), Integer(rhs) ) => Integer(lhs % rhs),                     // line 269  <-- raw `%`
```

In Rust, `i64::MIN / -1` and `i64::MIN % -1` are **unconditional** overflow checks: they panic in release
builds too (`attempt to divide with overflow` / `attempt to calculate the remainder with overflow`). So a
plain `SELECT` panics instead of returning a SQL error.

`i64::MIN` is reachable by ordinary SQL, through a guarded path:

```sql
SELECT (-9223372036854775807 - 1) / -1;   -- checked_sub yields i64::MIN, then `/` panics
SELECT (-9223372036854775807 - 1) % -1;   -- same for the remainder
```

## Reproducer (compiler, not KERN)

The two upstream function bodies copied verbatim (`errinput!` replaced by `Err`), compiled with
`rustc -O`, so the panic is the release-mode behaviour:

```
MIN reachable via checked_sub: -9223372036854775808      <- no overflow error on the way in
MIN / -1 -> PANIC      attempt to divide with overflow
MIN % -1 -> PANIC      attempt to calculate the remainder with overflow
MIN - 1  -> returned a clean error, no panic             <- the guarded sibling
1 / 0    -> returned a clean error, no panic             <- the zero guard works
```

Source: `docs/upstream/repro_toydb_div_overflow.rs`.

## Honest scope

* The panic is demonstrated on the upstream function **bodies** compiled standalone, not by running a
  `toydb` server. The SQL statements above follow from `expression.rs:164` / `:184` (the router sends
  `/` and `%` straight to these two functions) and from `checked_sub` returning `Some(i64::MIN)` for
  `-9223372036854775807 - 1`.
* There is **no `catch_unwind` anywhere in `src/`** (grepped), so nothing turns this panic into a SQL
  error. Whether the server survives the unwinding depends on the session wrapper; the statement itself
  never returns a result or an error.

## Suggested fix

Mirror the siblings:

```rust
(Integer(lhs), Integer(rhs)) => match lhs.checked_div(*rhs) {
    Some(i) => Integer(i),
    None => return errinput!("integer overflow"),
},
```

and the same for `checked_rem` with `checked_rem`. Rust offers both on `i64`, and they return `None`
exactly for `MIN / -1` (and, for `rem`, the same pair).

While here, two smaller inconsistencies worth a decision (not part of the fix above):

* `(Float(_), Integer(0))` and `(Integer(_), Float(0.0))` return `inf` / `NaN` silently, while
  `(Integer, Integer(0))` errors. Comment at `expression.rs:162` says the float behaviour is deliberate
  for arithmetic, so this may be intended — it just differs between the integer and float arms of the
  same operator.
* `checked_rem` uses the remainder (sign of the dividend), matching Postgres — that is documented and
  looks correct.

## How this was found

By reading the file while hunting the `Eq`/`Hash` split in the same module (see the separate report
`ISSUE_toydb_value_hash.md`). KERN's arithmetic law checks divisions against a declared divisor domain and
has no rule "every operator on `i64` must be checked" — so this was not a detector hit.
