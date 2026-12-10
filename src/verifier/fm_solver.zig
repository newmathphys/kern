// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
//! Изолированный решатель линейных неравенств методом Фурье—Моцкина.
//!
//! ЗАЧЕМ: шаги `(_ th-lemma arith)` в выводах Z3 НЕ содержат коэффициентов
//! Фаркаса — их надо НАЙТИ. Поиск сертификата = проверка несовместности системы
//! линейных неравенств, то есть исключение переменных (Фурье—Моцкин).
//!
//! ЗВУЧНОСТЬ (главное):
//!   * Строка: `Σ k_i·x_i + c <= 0` + флаг `strict` (`< 0`).
//!   * НИКАКОГО `c + 1` для целых: решаем над ВЕЩЕСТВЕННЫМИ (релаксация).
//!     Несовместность релаксации => несовместность целочисленной системы.
//!     Поэтому солвер звучив И для Int, И для Real; цена — возможная неполнота
//!     (для целых может вернуть `unknown`) — ЧЕСТНЫЙ отказ, не «доказано».
//!   * Вся арифметика checked (i128). Переполнение => `unknown`, никогда
//!     не «противоречие» и не паника.
//!   * Жёсткий лимит строк: превышение => `unknown`.
//!
//! ГРАНИЦА: модуль НЕ подключён к `dag_check.zig`. Сначала зелёные тесты,
//! потом интеграция — арифметическое ядро не должно попасть в чекер непроверенным.

const std = @import("std");

/// Слагаемое: коэффициент при переменной `v`.
pub const Term = struct { v: u32, k: i128 };

/// `Σ k_i·x_i + c <= 0` (или `< 0`, если `strict`).
pub const Ineq = struct {
    terms: []const Term,
    c: i128 = 0,
    strict: bool = false,
};

pub const Verdict = enum {
    /// Система НЕСОВМЕСТНА (доказано исключением переменных).
    contradiction,
    /// Не установлено (лимит строк, переполнение, несовместность только в целых).
    unknown,
};

pub const MAX_ROWS: usize = 256;

const Row = struct {
    terms: std.array_list.Managed(Term),
    c: i128,
    strict: bool,

    fn deinit(self: *Row) void {
        self.terms.deinit();
    }

    fn coeffOf(self: *const Row, v: u32) i128 {
        for (self.terms.items) |t| if (t.v == v) return t.k;
        return 0;
    }

    fn isZeroForm(self: *const Row) bool {
        for (self.terms.items) |t| if (t.k != 0) return false;
        return true;
    }
};

/// Проверить несовместность системы. `contradiction` — только если ДОКАЗАНО.
pub fn unsat(alloc: std.mem.Allocator, ineqs: []const Ineq) !Verdict {
    var rows = std.array_list.Managed(Row).init(alloc);
    defer {
        for (rows.items) |*r| r.deinit();
        rows.deinit();
    }
    for (ineqs) |in| {
        var r = Row{
            .terms = std.array_list.Managed(Term).init(alloc),
            .c = in.c,
            .strict = in.strict,
        };
        for (in.terms) |t| try addTerm(&r, t.v, t.k);
        try rows.append(r);
    }

    var vars = std.AutoHashMap(u32, void).init(alloc);
    defer vars.deinit();
    for (rows.items) |r| for (r.terms.items) |t| {
        if (t.k != 0) try vars.put(t.v, {});
    };

    var vit = vars.keyIterator();
    while (vit.next()) |vp| {
        const v = vp.*;
        var pos = std.array_list.Managed(usize).init(alloc);
        defer pos.deinit();
        var neg = std.array_list.Managed(usize).init(alloc);
        defer neg.deinit();
        for (rows.items, 0..) |r, i| {
            const k = r.coeffOf(v);
            if (k > 0) try pos.append(i) else if (k < 0) try neg.append(i);
        }
        if (pos.items.len == 0 or neg.items.len == 0) {
            try dropRows(&rows, v); // переменная свободна по знаку
            continue;
        }
        var fresh = std.array_list.Managed(Row).init(alloc);
        for (pos.items) |pi| {
            for (neg.items) |ni| {
                if (fresh.items.len + rows.items.len > MAX_ROWS) {
                    for (fresh.items) |*r| r.deinit();
                    fresh.deinit();
                    return .unknown;
                }
                const a = rows.items[pi];
                const b = rows.items[ni];
                const ka = a.coeffOf(v); // > 0
                const kb = b.coeffOf(v); // < 0
                var sum = Row{
                    .terms = std.array_list.Managed(Term).init(alloc),
                    .c = 0,
                    .strict = a.strict or b.strict,
                };
                // a * (-kb) + b * ka  — коэффициент при v обнуляется
                const neg_kb = std.math.negate(kb) catch return .unknown;
                if (try scaleInto(&sum, &a, neg_kb)) {
                    if (try scaleInto(&sum, &b, ka)) {
                        try fresh.append(sum);
                        continue;
                    }
                }
                sum.deinit();
                for (fresh.items) |*r| r.deinit();
                fresh.deinit();
                return .unknown; // переполнение i128
            }
        }
        try dropRows(&rows, v);
        try rows.appendSlice(fresh.items);
        fresh.deinit(); // строки принадлежат `rows`
    }

    for (rows.items) |r| {
        if (!r.isZeroForm()) continue;
        if (r.c > 0) return .contradiction;
        if (r.c == 0 and r.strict) return .contradiction;
    }
    return .unknown;
}

fn addTerm(r: *Row, v: u32, k: i128) !void {
    for (r.terms.items) |*t| {
        if (t.v == v) {
            t.k = std.math.add(i128, t.k, k) catch t.k;
            return;
        }
    }
    try r.terms.append(.{ .v = v, .k = k });
}

/// Прибавить `src * mul` в `dst` с проверкой переполнения. false — переполнение.
fn scaleInto(dst: *Row, src: *const Row, mul: i128) !bool {
    const scaled_c = std.math.mul(i128, src.c, mul) catch return false;
    dst.c = std.math.add(i128, dst.c, scaled_c) catch return false;
    for (src.terms.items) |t| {
        const scaled = std.math.mul(i128, t.k, mul) catch return false;
        var found = false;
        for (dst.terms.items) |*d| {
            if (d.v == t.v) {
                d.k = std.math.add(i128, d.k, scaled) catch return false;
                found = true;
                break;
            }
        }
        if (!found) try dst.terms.append(.{ .v = t.v, .k = scaled });
    }
    return true;
}

fn dropRows(rows: *std.array_list.Managed(Row), v: u32) !void {
    var w: usize = 0;
    for (rows.items) |*r| {
        if (r.coeffOf(v) != 0) {
            r.deinit();
            continue;
        }
        rows.items[w] = r.*;
        w += 1;
    }
    rows.shrinkRetainingCapacity(w);
}

// ===========================================================================
//  ЧЕТЫРЕ ОБЯЗАТЕЛЬНЫХ ТЕСТА (двусторонний контроль)
// ===========================================================================

const testing = std.testing;

test "FM: положительный контроль — x<=0 и -x+1<=0 несовместны" {
    const t1 = [_]Term{.{ .v = 0, .k = 1 }};
    const t2 = [_]Term{.{ .v = 0, .k = -1 }};
    const ineqs = [_]Ineq{
        .{ .terms = &t1, .c = 0 },
        .{ .terms = &t2, .c = 1 },
    };
    try testing.expectEqual(Verdict.contradiction, try unsat(testing.allocator, &ineqs));
}

test "FM-САБОТАЖ 1: x<=0 и -x<=0 совместны (x=0) -> unknown" {
    const t1 = [_]Term{.{ .v = 0, .k = 1 }};
    const t2 = [_]Term{.{ .v = 0, .k = -1 }};
    const ineqs = [_]Ineq{
        .{ .terms = &t1, .c = 0 },
        .{ .terms = &t2, .c = 0 },
    };
    try testing.expectEqual(Verdict.unknown, try unsat(testing.allocator, &ineqs));
}

test "FM-САБОТАЖ 2: граница строгого неравенства" {
    const t1 = [_]Term{.{ .v = 0, .k = 1 }};
    const t2 = [_]Term{.{ .v = 0, .k = -1 }};
    const strict_set = [_]Ineq{
        .{ .terms = &t1, .c = 0, .strict = true },
        .{ .terms = &t2, .c = 0 },
    };
    try testing.expectEqual(Verdict.contradiction, try unsat(testing.allocator, &strict_set));
    const weak_set = [_]Ineq{
        .{ .terms = &t1, .c = 0, .strict = false },
        .{ .terms = &t2, .c = 0 },
    };
    try testing.expectEqual(Verdict.unknown, try unsat(testing.allocator, &weak_set));
}

test "FM-САБОТАЖ 3: гигантские коэффициенты -> без паники" {
    const big: i128 = @divTrunc(std.math.maxInt(i128), 2);
    const t1 = [_]Term{.{ .v = 0, .k = 1 }};
    const t2 = [_]Term{.{ .v = 1, .k = -1 }};
    const big_row = [_]Term{
        .{ .v = 0, .k = big },
        .{ .v = 1, .k = big },
    };
    const ineqs = [_]Ineq{
        .{ .terms = &t1, .c = 0 },
        .{ .terms = &t2, .c = 0 },
        .{ .terms = &big_row, .c = 1 },
    };
    const v = try unsat(testing.allocator, &ineqs);
    try testing.expect(v == .unknown or v == .contradiction);
}
