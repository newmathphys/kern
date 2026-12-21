// БЛИЗНЕЦ «ЧИСТО» к правилу отрицательного индекса (#771): РАННИЙ ВЫХОД — гард.
// ИЗМЕРЕНО на `linebender/kurbo` (`BezPath::get_seg`):
//     if ix == 0 || ix >= self.0.len() { return None; }
//     let last = self.0[ix - 1];
// `ix == 0` до индексации НЕ ДОХОДИТ, поэтому `ix - 1 < 0` невозможно.
// Гейт обязан молчать; оживление механизма ранних выходов (#681) доказано здесь.
pub fn prev_of(xs: &[i32], ix: usize) -> Option<i32> {
    if ix == 0 || ix >= xs.len() {
        return None;
    }
    Some(xs[ix - 1])
}

// C-стиль: та же гарантия, но обычной скобочной формой и `||` с непереводимым
// правым операндом — звучимо берётся только переводимый дизъюнкт.
pub fn prev_cstyle(xs: *const i32, len: usize, ix: usize) -> i32 {
    if (ix == 0 || ix >= len) {
        return -1;
    }
    unsafe { *xs.add(ix - 1) }
}
