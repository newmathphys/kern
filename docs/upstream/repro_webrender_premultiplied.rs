use std::collections::HashSet;
use std::hash::{Hash, Hasher};

// Точная копия определений из servo/webrender webrender_api/src/color.rs
#[derive(Clone, Copy, Debug, PartialEq, PartialOrd)]
pub struct PremultipliedColorF { pub r: f32, pub g: f32, pub b: f32, pub a: f32 }
impl Eq for PremultipliedColorF {}
impl Hash for PremultipliedColorF {
    fn hash<H: Hasher>(&self, state: &mut H) {
        self.r.to_bits().hash(state);
        self.g.to_bits().hash(state);
        self.b.to_bits().hash(state);
        self.a.to_bits().hash(state);
    }
}
fn main() {
    let pos = PremultipliedColorF { r: 0.0, g: 0.0, b: 0.0, a: 1.0 };
    let neg = PremultipliedColorF { r: -0.0, g: 0.0, b: 0.0, a: 1.0 };
    println!("eq(pos,neg)        = {}", pos == neg);
    let mut s = HashSet::new();
    s.insert(pos);
    println!("contains(neg)      = {}", s.contains(&neg));
    let nan = PremultipliedColorF { r: f32::NAN, g: 0.0, b: 0.0, a: 1.0 };
    println!("eq(nan,nan)        = {}   // Eq требует рефлексивности", nan == nan);
    println!("bits(pos.r)={:#010x} bits(neg.r)={:#010x}", pos.r.to_bits(), neg.r.to_bits());
}
