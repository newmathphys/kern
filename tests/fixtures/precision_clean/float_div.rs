// БЛИЗНЕЦ «ЧИСТО» к правилу div0 (#771): ВЕЩЕСТВЕННОЕ деление на ноль — НЕ паника.
// ИЗМЕРЕНО на `image-rs/image` (`height as f32 / new_height as f32`) и
// `linebender/kurbo` (`self % rhs` при `Self = f32/f64`): оба случая давали
// ЛОЖНОЕ «возможно деление на ноль».
// В IEEE-754 `x / 0.0` = ±inf, `x % 0.0` = NaN — паники нет.
// Python-ветка НЕ затронута: там `1.0 / 0.0` — настоящий ZeroDivisionError.
pub fn aspect_ratio(width: f64, height: f64) -> f64 {
    width / height
}

pub fn ratio_f32(width: f32, height: f32) -> f32 {
    width / height
}

pub fn remainder_float(value: f64, modulus: f64) -> f64 {
    value % modulus
}

// Делитель — целое, но ПРИВЕДЕНО к вещественному прямо в выражении:
// именно так писал image (`height as f32 / new_height as f32`).
pub fn scaled_ratio(height: u32, new_height: u32) -> f32 {
    (height as f32) / (new_height as f32)
}
