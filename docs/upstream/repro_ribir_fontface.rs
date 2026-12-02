// Reproducer for RibirX/Ribir `text/src/font.rs`: `FontFace` declares `Eq`,
// derives `PartialEq` over f32, and implements `Hash` over `to_bits()`.
//
// Compile & run:  rustc -O repro_ribir_fontface.rs -o repro && ./repro
//
// The shape below is the exact combination found in the upstream file
// (lines 20-46): derived PartialEq + `impl Eq for FontFace {}` + manual Hash.

use std::collections::HashSet;
use std::hash::{Hash, Hasher};

#[derive(Clone, Debug, PartialEq)] // derived over f32 -> numeric comparison
pub struct FontFace {
  pub stretch: f32,
  pub weight: f32,
}

impl Eq for FontFace {} // marker: promises reflexivity and Eq/Hash agreement

impl Hash for FontFace {
  fn hash<H: Hasher>(&self, state: &mut H) {
    self.stretch.to_bits().hash(state); // bit pattern, not the numeric value
    self.weight.to_bits().hash(state);
  }
}

fn main() {
  let pos = FontFace { stretch: 0.0, weight: 1.0 };
  let neg = FontFace { stretch: -0.0, weight: 1.0 };
  let nan_a = FontFace { stretch: f32::NAN, weight: 1.0 };
  let nan_b = FontFace { stretch: f32::NAN, weight: 1.0 };

  // 1) Eq and Hash disagree: 0.0 == -0.0, but the bits differ.
  println!("eq(pos,neg)        = {}", pos == neg);
  println!("bits(pos.stretch)=0x{:08x} bits(neg.stretch)=0x{:08x}",
           pos.stretch.to_bits(), neg.stretch.to_bits());

  let mut set: HashSet<FontFace> = HashSet::new();
  set.insert(pos.clone());
  println!("contains(neg)      = {}", set.contains(&neg));

  // 2) `impl Eq` is unsound: reflexivity fails for NaN.
  println!("eq(nan,nan)        = {}", nan_a == nan_b);
}
