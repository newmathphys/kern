// Reproducer for erikgrinaker/toydb `src/sql/types/value.rs`:
// `checked_div` (line 204) and `checked_rem` (line 264) guard only a ZERO divisor
// and then use raw `/` and `%`, while `checked_add` / `checked_mul` / `checked_sub`
// / `checked_pow` all use `checked_*` and report "integer overflow".
//
// Compile & run:  rustc -O repro_toydb_div_overflow.rs -o repro && ./repro
//
// The bodies below are copied verbatim from upstream, with `errinput!(...)`
// replaced by `Err(())` (upstream maps it to a user error).

#[derive(Clone, Copy, Debug)]
pub enum Value {
  Integer(i64),
  Float(f64),
}

type Result<T> = std::result::Result<T, Error>;
#[derive(Debug)]
pub struct Error;

impl Value {
  // upstream line 204
  pub fn checked_div(&self, other: &Self) -> Result<Self> {
    use Value::*;
    Ok(match (self, other) {
      (Integer(_), Integer(0)) => return Err(Error),
      (Integer(lhs), Integer(rhs)) => Integer(lhs / rhs), // <-- raw `/`
      (Integer(lhs), Float(rhs)) => Float(*lhs as f64 / rhs),
      (Float(lhs), Integer(rhs)) => Float(lhs / *rhs as f64),
      (Float(lhs), Float(rhs)) => Float(lhs / rhs),
      _ => return Err(Error),
    })
  }

  // upstream line 264
  pub fn checked_rem(&self, other: &Self) -> Result<Self> {
    use Value::*;
    Ok(match (self, other) {
      (Integer(_), Integer(0)) => return Err(Error),
      (Integer(lhs), Integer(rhs)) => Integer(lhs % rhs), // <-- raw `%`
      (Integer(lhs), Float(rhs)) => Float(*lhs as f64 % rhs),
      (Float(lhs), Integer(rhs)) => Float(lhs % *rhs as f64),
      (Float(lhs), Float(rhs)) => Float(lhs % rhs),
      _ => return Err(Error),
    })
  }

  // upstream line 283 - the guarded sibling, for contrast
  pub fn checked_sub(&self, other: &Self) -> Result<Self> {
    use Value::*;
    Ok(match (self, other) {
      (Integer(lhs), Integer(rhs)) => match lhs.checked_sub(*rhs) {
        Some(i) => Integer(i),
        None => return Err(Error), // "integer overflow"
      },
      _ => return Err(Error),
    })
  }
}

fn main() {
  // Reaching i64::MIN through the guarded path proves the value is reachable by
  // plain SQL: `SELECT -9223372036854775807 - 1` succeeds (no overflow error).
  let min = match Value::Integer(-9223372036854775807).checked_sub(&Value::Integer(1)) {
    Ok(Value::Integer(v)) => {
      println!("MIN reachable via checked_sub: {}", v);
      v
    }
    other => {
      println!("unexpected: {other:?}");
      return;
    }
  };

  for (name, r) in [
    ("MIN / -1", std::panic::catch_unwind(|| Value::Integer(min).checked_div(&Value::Integer(-1)).is_ok())),
    ("MIN % -1", std::panic::catch_unwind(|| Value::Integer(min).checked_rem(&Value::Integer(-1)).is_ok())),
    // contrast: the guarded operators return a clean error instead of panicking
    ("MIN - 1", std::panic::catch_unwind(|| Value::Integer(min).checked_sub(&Value::Integer(1)).is_ok())),
    ("1 / 0",  std::panic::catch_unwind(|| Value::Integer(1).checked_div(&Value::Integer(0)).is_ok())),
  ] {
    match r {
      Ok(clean_error) => println!("{name:>9} -> returned (ok flag: {clean_error}), no panic"),
      Err(_) => println!("{name:>9} -> PANIC"),
    }
  }
}
