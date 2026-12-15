// #740 (anomalyco/opencode, packages/cli-rs/crates/tui/src/tabs/pulse.rs):
// C-подобная ветка экстрактора принимала строку-УМНОЖЕНИЕ за объявление:
//     peak * smootherstep(clamp(progress / attack))
// -> фантомная «функция smootherstep» с чужим телом и ложный
//    [CRASH PATH] «деление на ноль: attack == 0».
// В Rust объявления бывают ТОЛЬКО через `fn`. Этот файл обязан дать:
//   * ровно две функции (decay и smootherstep),
//   * ноль находок (деление float на 0.0 — это inf, а не паника: #472).
fn smootherstep(x: f64) -> f64 {
    x * x * (3.0 - 2.0 * x)
}

fn decay(progress: f64, attack: f64, peak: f64) -> f64 {
    if progress < attack {
        peak * smootherstep(progress / attack)
    } else {
        peak - peak * smootherstep((progress - attack) / (1.0 - attack))
    }
}
