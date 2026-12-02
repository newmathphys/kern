# ISSUE — `toydb`: `Value` treats `Integer(1)` and `Float(1.0)` as equal, but hashes them apart — hash joins silently drop rows

**Target:** `erikgrinaker/toydb`, `src/sql/types/value.rs` (PartialEq 92–105, `impl Eq` 107, Hash 109–129), used as a key in `src/sql/execution/join.rs:118`
**Slice:** `master` as of 2026-12-02 (shallow clone, grepped locally)
**Status:** drafted, NOT sent. Sending is a human action.
**Found by:** manual review during a hunt for `Eq`/`Hash` splits (the static `eq-hash` law does **not** cover this shape — see "Why the tool did not see it").

## What is wrong

Three comparison traits on the same type disagree about one pair of values.

```rust
impl PartialEq for Value {                        // line 92
    fn eq(&self, other: &Self) -> bool {
        match (self, other) {
            ...
            (Self::Integer(a), Self::Float(b)) => *a as f64 == *b,   // line 97: cross-type equality
            (Self::Float(a), Self::Integer(b)) => *a == *b as f64,   // line 98
            ...
```

```rust
impl Eq for Value {}                              // line 107

impl Hash for Value {                             // line 109
    fn hash<H: Hasher>(&self, hasher: &mut H) {
        core::mem::discriminant(self).hash(hasher);   // line 111: the VARIANT is hashed first
        ...
```

```rust
impl Ord for Value {                              // line 132
    fn cmp(&self, other: &Self) -> Ordering {
        ...
        (Self::Integer(a), Self::Float(b)) => (*a as f64).total_cmp(b),   // line 140: Equal for 1 vs 1.0
```

So for `Integer(1)` and `Float(1.0)`:

| Trait | Verdict |
|---|---|
| `PartialEq` | **equal** (`1 as f64 == 1.0`) |
| `Ord` | **`Ordering::Equal`** |
| `Hash` | **different** — the discriminants differ, so the first byte written to the hasher differs |

`Hash` requires `k1 == k2 ⇒ hash(k1) == hash(k2)`. It is violated here, and `Ord`/`PartialEq` agree with
each other, which shows the intent (the module comment states it: *"We establish a total order across all
types … `String > Integer/Float > Boolean > Null`"* — `Integer` and `Float` are one group). `Hash` is the
outlier.

## Where it bites: the hash join

`src/sql/execution/join.rs` builds and probes a `HashMap<Value, Vec<Row>>`:

```rust
right: HashMap<Value, Vec<Row>>,                        // line 118
...
right_map.entry(value).or_default().push(row);          // line 145 (build side)
...
if let Some(right) = self.right.get(&left[self.left_column]).cloned() {   // line 166 (probe)
```

There is **no** comparison through `Ord` on a hit, and no linear fallback: a hash miss is a miss.

`src/sql/execution/executor.rs:133` shows how the node is built — `Node::HashJoin { left, left_column,
right, right_column, outer }` — plain column indexes, with **no type coercion** between the two sides.

Consequence: with `a.i INTEGER` and `b.f FLOAT`,

```sql
SELECT * FROM a JOIN b ON a.i = b.f
```

where `a.i = 1` and `b.f = 1.0`, the pair that `PartialEq` calls equal never meets — the row is dropped
from an inner join and NULL-extended in a left join. No error, no warning.

## Reproducer (compiler, not KERN)

The exact `PartialEq`/`Hash` bodies above, compiled with `rustc -O`:

```
eq(Integer(1), Float(1.0)) = true
right.len()                 = 1
get(Integer(1)) == Some     = false     <-- map keyed by Float(1.0)
get(Float(1.0)) == Some     = true
get(Float(1.0)) after Integer build = false   <-- map keyed by Integer(1)
```

Full source: `docs/upstream/repro_toydb_value.rs` (26 lines, compiles standalone).

## Related, separate: cross-type equality loses precision above 2^53

`*a as f64 == *b` also makes `Integer(9007199254740993)` equal to `Float(9007199254740992.0)`, because
`i64 as f64` rounds. That is a second, independent correctness question; it is mentioned here so it is not
mistaken for part of the fix below.

## Suggested fix

Either direction makes the type sound; the first preserves the documented cross-type semantics.

**(a) Keep cross-type equality, fix the hash** — `Integer` and `Float` must share a tag and hash the same
numeric value:

```rust
fn hash<H: Hasher>(&self, hasher: &mut H) {
    match self {
        Self::Null            => 0u8.hash(hasher),
        Self::Boolean(v)      => { 1u8.hash(hasher); v.hash(hasher) }
        Self::Integer(v)      => { 2u8.hash(hasher); (*v as f64).to_bits().hash(hasher) }
        Self::Float(v)        => { 2u8.hash(hasher); v.to_bits().hash(hasher) }
        Self::String(v)       => { 3u8.hash(hasher); v.hash(hasher) }
    }
}
```

(the existing `-0.0`/`-NaN` normalisation must stay applied to both arms)

**(b) Drop cross-type equality** — change lines 97–98 to `false`, and the precision question above
disappears too. This is the stricter reading of SQL typing, at the cost of `SELECT 1 = 1.0` at the value
level.

Either way, a regression test joining an `INTEGER` column with a `FLOAT` column would lock it down — the
existing scripts (`src/sql/testscripts/queries/join_*`) only join on `INTEGER`/`STRING` keys.

## Why the tool did not see it

KERN's `eq-hash` law matches *derived* `PartialEq` over `f32` plus a `Hash` written with `to_bits()`
(the webrender / bevy / zed / lance shape). `toydb` writes `PartialEq` **by hand** and its `Hash` starts
with `discriminant`, so the static rule never fired; this case came from reading the file. Recorded so the
gap is not mistaken for coverage.

---

*Found by reading the source, then confirmed by compiling the two trait bodies standalone. No private
information, no fuzzing, no automated report was involved.*
