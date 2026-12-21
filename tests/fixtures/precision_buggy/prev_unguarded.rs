// БЛИЗНЕЦ «БАГ» к precision_clean/guard_index.rs (#771).
// Тот же сдвиг `ix - 1`, но БЕЗ раннего выхода: `ix == 0` достигает индексации,
// и для `usize` это wrap-around (в debug — паника «attempt to subtract with
// overflow»). Правило обязано ловить это ПО-ПРЕЖНЕМУ: если оживление механизма
// ранних выходов случайно заглушит и незащищённый случай, гейт покраснеет.
pub fn prev_unguarded(xs: &[i32], ix: usize) -> i32 {
    xs[ix - 1]
}
