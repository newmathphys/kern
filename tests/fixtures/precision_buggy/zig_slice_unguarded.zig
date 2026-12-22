// БЛИЗНЕЦ «БАГ» к precision_clean/zig_slice_guarded.zig (#774).
// `s.len` — это usize, всегда >= 0, но `s.len - 1` при пустом срезе даёт
// беззнаковый недобор (в Zig `usize` это wrap-around -> индекс уходит в конец).
// Гейт обязан ловить ЭТО (правило границ через `kern_len_s`).
pub fn last_unguarded(s: []const u8) u8 {
    return s[s.len - 1];
}
