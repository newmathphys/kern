// Reproducer for erikgrinaker/toydb `src/sql/types/value.rs`:
// `Value` declares `Eq`, compares `Integer(a)` with `Float(b)` numerically,
// but `Hash` starts with `core::mem::discriminant(self)`.
//
// Compile & run:  rustc -O repro_toydb_value.rs -o repro && ./repro
//
// The shape below is copied from upstream (lines 92-129): the cross-type arm
// `*a as f64 == *b` and the leading `discriminant(self).hash(hasher)`.

use std::collections::HashMap;
use std::hash::{Hash, Hasher};

#[derive(Clone, Debug)]
pub enum Value {
  Null,
  Boolean(bool),
  Integer(i64),
  Float(f64),
  String(String),
}

impl PartialEq for Value {
  fn eq(&self, other: &Self) -> bool {
    match (self, other) {
      (Self::Boolean(a), Self::Boolean(b)) => a == b,
      (Self::Integer(a), Self::Integer(b)) => a == b,
      (Self::Integer(a), Self::Float(b)) => *a as f64 == *b, // cross-type equality
      (Self::Float(a), Self::Integer(b)) => *a == *b as f64, // cross-type equality
      (Self::Float(a), Self::Float(b)) => a == b || a.is_nan() && b.is_nan(),
      (Self::String(a), Self::String(b)) => a == b,
      (Self::Null, Self::Null) => true,
      (_, _) => false,
    }
  }
}

impl Eq for Value {}

impl Hash for Value {
  fn hash<H: Hasher>(&self, hasher: &mut H) {
    core::mem::discriminant(self).hash(hasher); // <-- the type is hashed first
    match self {
      Self::Null => {}
      Self::Boolean(v) => v.hash(hasher),
      Self::Integer(v) => v.hash(hasher),
      Self::Float(v) => {
        let mut v = *v;
        if (v.is_nan() || v == 0.0) && v.is_sign_negative() {
          v = -v;
        }
        v.to_bits().hash(hasher)
      }
      Self::String(v) => v.hash(hasher),
    }
  }
}

fn main() {
  let i = Value::Integer(1);
  let f = Value::Float(1.0);

  println!("eq(Integer(1), Float(1.0)) = {}", i == f);

  // The join path: `HashMap<Value, Vec<Row>>` built from the right source,
  // probed with `self.right.get(&left[column])` (src/sql/execution/join.rs:118,166).
  let mut right: HashMap<Value, Vec<&str>> = HashMap::new();
  right.insert(f.clone(), vec!["right row"]);
  println!("right.len()                 = {}", right.len());
  println!("get(Integer(1)) == Some     = {}", right.get(&i).is_some());
  println!("get(Float(1.0)) == Some     = {}", right.get(&f).is_some());

  // Same rows, but the build side stores Integer — now the probe with Float misses.
  let mut right2: HashMap<Value, Vec<&str>> = HashMap::new();
  right2.insert(i.clone(), vec!["right row"]);
  println!("get(Float(1.0)) after Integer build = {}", right2.get(&f).is_some());
}
