# ISSUE — `servo/webrender`: `PremultipliedColorF` declares `Eq` but `Eq`/`Hash` disagree

**Target:** `servo/webrender`, `webrender_api/src/color.rs`
**Slice:** `main` as of 2026-12-02 (file fetched from `raw.githubusercontent.com`)
**Status:** drafted, NOT sent. Sending is a human action.
**Found by:** KERN's `eq-hash` law (static) + physical reproduction with `rustc` (below).

## What is wrong

```rust
#[derive(Clone, Copy, Debug, Deserialize, PartialEq, PartialOrd, Serialize)]
pub struct PremultipliedColorF { pub r: f32, pub g: f32, pub b: f32, pub a: f32 }

impl Eq for PremultipliedColorF {}                                   // line 92

impl Hash for PremultipliedColorF {                                  // line 100
    fn hash<H: Hasher>(&self, state: &mut H) {
        self.r.to_bits().hash(state);
        self.g.to_bits().hash(state);
        self.b.to_bits().hash(state);
        self.a.to_bits().hash(state);
    }
}
```

`PartialEq` is derived over `f32`, so it compares **numerically**, while `Hash` hashes the **bit
patterns**. Two consequences:

1. **`Eq` is not reflexive.** `f32::NAN != f32::NAN`, so a value containing NaN is not equal to
   itself — which is exactly what `impl Eq` promises never to happen.
2. **`Eq` and `Hash` disagree.** `0.0 == -0.0` is `true`, but the bit patterns differ
   (`0x00000000` vs `0x80000000`), so equal values hash differently — the documented `Hash`
   requirement (`k1 == k2 ⇒ hash(k1) == hash(k2)`) is broken.

## Reproducer (compiler, not KERN)

The type as defined above, compiled with `rustc -O`:

```
eq(pos,neg)        = true          // 0.0 == -0.0
contains(neg)      = false         // HashSet::contains misses an equal key
eq(nan,nan)        = false         // Eq requires reflexivity
bits(pos.r)=0x00000000 bits(neg.r)=0x80000000
```

Full source of the reproducer: `docs/upstream/repro_webrender_premultiplied.rs`.

## Honest scope

* A search of `servo/webrender` finds **no** in-tree `HashMap`/`HashSet` keyed by
  `PremultipliedColorF`, so no current code path is broken by the disagreement — the primitives use
  it as GPU block data.
* The defect is in the **public API of a published crate** (`webrender_api`): the two trait impls
  make a promise that any downstream consumer keying on the type will discover, and `impl Eq` is
  false for NaN regardless of hashing.

## Suggested fix (minimal)

Make the comparison agree with the hash instead of the other way round — canonicalise when
comparing:

```rust
impl PartialEq for PremultipliedColorF {
    fn eq(&self, other: &Self) -> bool {
        self.r.to_bits() == other.r.to_bits()
            && self.g.to_bits() == other.g.to_bits()
            && self.b.to_bits() == other.b.to_bits()
            && self.a.to_bits() == other.a.to_bits()
    }
}
```

Then `Eq` is sound (bit equality is reflexive) and `Hash` agrees by construction. The alternative —
dropping `impl Eq` — leaves the type unusable as a key but removes the false promise; either way the
current combination is not sound.

(Fix in the spirit of the same class already fixed by hand in other projects: canonicalise zero at
construction so `-0.0` never exists, or compare bits on both sides.)

---

*Found with static analysis in KERN (`eq-hash` law), then confirmed by compiling the type standalone.
No private information, no fuzzing, no automated report was involved.*
