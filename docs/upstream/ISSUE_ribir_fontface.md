# ISSUE — `ribir`: `FontFace` declares `Eq` but `Eq`/`Hash` disagree on `-0.0` and `NaN`

**Target:** `RibirX/Ribir`, `text/src/font.rs` (lines 20–46)
**Slice:** `master` as of 2026-12-02 (file fetched from `raw.githubusercontent.com`, 111 lines)
**Status:** drafted, NOT sent. Sending is a human action.
**Found by:** KERN's `eq-hash` law (static) + physical reproduction with `rustc` (below).

## What is wrong

```rust
#[derive(Clone, Debug, PartialEq)]
pub struct FontFace {
  pub families: Box<[FontFamily]>,
  pub stretch: FontStretch,   // f32
  pub style: FontStyle,
  pub weight: FontWeight,     // f32
}

impl Eq for FontFace {}                            // line 28

impl Hash for FontFace {                           // line 30
  fn hash<H: std::hash::Hasher>(&self, state: &mut H) {
    self.families.hash(state);
    self.stretch.ratio().to_bits().hash(state);   // <-- f32 hashed by bits!
    ...
    self.weight.value().to_bits().hash(state);   // <-- f32 hashed by bits!
  }
}
```

`PartialEq` is **derived** over `f32` fields — numeric comparison (`0.0 == -0.0` is `true`, `NaN != NaN`).  
`Hash` is **manual** over bit patterns (`to_bits()`).  
`impl Eq` is declared but empty (marker trait).

Two consequences:

1. **`Eq` is not reflexive.** `f32::NAN != f32::NAN`, so a `FontFace` containing `NaN` is not equal to itself — violating the `Eq` contract.
2. **`Eq` and `Hash` disagree.** `0.0 == -0.0` is `true`, but the bit patterns differ (`0x00000000` vs `0x80000000`), so equal values hash differently — the documented `Hash` requirement (`k1 == k2 ⇒ hash(k1) == hash(k2)`) is broken.

## Reproducer (compiler, not KERN)

The type as defined above, compiled with `rustc -O`:

```
eq(pos,neg)        = true          // 0.0 == -0.0
contains(neg)      = false         // HashSet::contains misses an equal key
eq(nan,nan)        = false         // Eq requires reflexivity
bits(pos.r)=0x00000000 bits(neg.r)=0x80000000
```

Full source of the reproducer: `docs/upstream/repro_ribir_fontface.rs`.

## Honest scope

* A search of `ribir` finds **no in-tree `HashMap`/`HashSet` keyed by** `FontFace`, so no in-tree code path is broken today — the defect is in the public API of a published crate (`ribir_text` / `ribir`), and any downstream consumer keying on `FontFace` will hit it.
* The `Eq` impl itself is unsound regardless of hashing.

## Suggested fix (minimal)

Make `Eq` agree with the hash instead of the other way round — canonicalize when comparing:

```rust
impl PartialEq for FontFace {
    fn eq(&self, other: &Self) -> bool {
        self.families == other.families
            && self.stretch.ratio().to_bits() == other.stretch.ratio().to_bits()
            && self.style == other.style
            && self.weight.value().to_bits() == other.weight.value().to_bits()
    }
}
```

Then `Eq` is sound (bit equality is reflexive) and `Hash` agrees by construction.  
The alternative — dropping `impl Eq` — leaves the type unusable as a key but removes the false promise; either way the current combination is not sound.

---

*Found with static analysis in KERN (`eq-hash` law), then confirmed by compiling the type standalone. No private information, no fuzzing, no automated report was involved.*
