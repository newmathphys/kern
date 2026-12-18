// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
//! Hash-Consing пул термов: каждая уникальная подформула существует в памяти РОВНО ОДИН раз.
//!
//! ЗАЧЕМ (измерено на `QF_BV/add_three.8_bit`, 18 676 шагов): вывод Z3 — это DAG
//! (общие подтермы по ссылкам `$xNNNN`), а текущий чекер разворачивает его в ДЕРЕВО
//! (`expand`/`canonStr`) и сравнивает СТРОКАМИ (`sexpEq`/`sexpKey`). Цена: 4 146 МБ
//! RSS и 85–110 с до OOM в ReleaseSafe; под бюджетом — >14 мин.
//!
//! Математическое решение — не разворачивать вообще:
//!   * `intern` нормализует узел в момент СОЗДАНИЯ (AC-сортировка, снятие `not(not x)`,
//!     дедуп аргументов) и возвращает `NodeId: u32`;
//!   * равенство формул становится сравнением двух u32 (O(1) вместо обхода строк);
//!   * имена атомов ссылаются на ИСХОДНЫЙ буфер файла (0 копий строк);
//!   * `abbrev` будет отображать `$xNNNN` -> NodeId, поэтому `expand` не нужен.
//!
//! ГРАНИЦА МОДУЛЯ (честно): здесь только ПРЕДСТАВЛЕНИЕ и канонизация. Проверка шагов
//! (RUP для `def-axiom`, линейный `unit-resolution` по NodeId) — следующий шаг. Модуль
//! НЕ подключён к `proof_check.zig` и ничего там не меняет; включён в `zig build test`.

const std = @import("std");

/// Идентификатор узла. `0` — валидный узел, поэтому «нет узла» — это `?NodeId`.
pub const NodeId = u32;

pub const Tag = enum(u8) {
    atom,
    not,
    and_, // AC
    or_, // AC
    xor_, // AC
    eq, // коммутативно
    ite,
    bvnot,
    bvand, // AC
    bvor, // AC
    bvxor, // AC
    other, // всё прочее: имя + аргументы

    /// АССОЦИАТИВНО-коммутативные: раскрытие вложенных узлов ЗВУЧНО.
    /// `.eq` СЮДА НЕ ВХОДИТ: равенство коммутативно, но НЕ ассоциативно —
    /// `(= (= a b) c)` и `(= a b c)` это РАЗНЫЕ формулы. Раскрытие давало
    /// `eq(0, +(...), and(...))` с тремя аргументами (найдено дампом abs).
    pub fn isAc(self: Tag) bool {
        return switch (self) {
            .and_, .or_, .xor_, .bvand, .bvor, .bvxor => true,
            else => false,
        };
    }

    /// Коммутативные: сортируются, но НЕ раскрываются.
    pub fn isComm(self: Tag) bool {
        return self.isAc() or self == .eq;
    }

    /// Где дедуп аргументов ЗВУЧЕН: `and a a == a`, но `xor a a == false`,
    /// а `(= a a)` — истина, а не `a`. Поэтому дубликаты убираем только здесь.
    fn dedupsArgs(self: Tag) bool {
        return switch (self) {
            .and_, .or_, .bvand, .bvor => true,
            else => false,
        };
    }
};

/// Узел фиксированного размера: имя атома — СРЕЗ в исходном буфере (`text`),
/// аргументы — срез в общем плоском пуле `args`.
pub const Node = struct {
    tag: Tag,
    name_off: u32 = 0,
    name_len: u32 = 0,
    arg_start: u32 = 0,
    arg_len: u32 = 0,
};

pub const DagPool = struct {
    alloc: std.mem.Allocator,
    /// Исходный текст: имена атомов НЕ копируются, только ссылки в него.
    text: []const u8 = "",
    nodes: std.array_list.Managed(Node),
    args: std.array_list.Managed(NodeId),
    /// подпись узла -> NodeId
    index: std.StringHashMap(NodeId),
    /// Память под ключи `index`: живёт столько же, сколько пул.
    keys: std.heap.ArenaAllocator,
    /// РАЗРЯДНОСТИ (ширины) BV-узлов — ПАРАЛЛЕЛЬНО `nodes`, узел не раздувается.
    /// `null` = ширина не вывелась (не BV или неизвестная переменная) — тогда
    /// потребитель честно отказывает, а не угадывает.
    widths: std.array_list.Managed(?u16),
    /// Ширины ОБЪЯВЛЕННЫХ переменных из контракта:
    /// `(declare-const x (_ BitVec N))`. Ключи — срезы `text` (0 копий).
    bv_widths: std.StringHashMap(u16),
    /// Буфер подписи (переиспользуется, наружу не отдаётся).
    sig_buf: std.array_list.Managed(u8),
    atoms: std.StringHashMap(NodeId),
    /// Суммарный объём канонических подписей (уникальных узлов).
    key_bytes: usize = 0,
    /// Прибор: сколько BV-подобных узлов получило ширину (KERN_BV_WIDTHS).
    bv_nodes: usize = 0,
    bv_with_width: usize = 0,
    bv_noshown: usize = 0,

    pub fn init(alloc: std.mem.Allocator) DagPool {
        return .{
            .alloc = alloc,
            .nodes = std.array_list.Managed(Node).init(alloc),
            .args = std.array_list.Managed(NodeId).init(alloc),
            .index = std.StringHashMap(NodeId).init(alloc),
            .keys = std.heap.ArenaAllocator.init(alloc),
            .sig_buf = std.array_list.Managed(u8).init(alloc),
            .atoms = std.StringHashMap(NodeId).init(alloc),
            .widths = std.array_list.Managed(?u16).init(alloc),
            .bv_widths = std.StringHashMap(u16).init(alloc),
        };
    }

    pub fn deinit(self: *DagPool) void {
        self.nodes.deinit();
        self.args.deinit();
        self.index.deinit();
        self.keys.deinit();
        self.sig_buf.deinit();
        self.atoms.deinit();
        self.widths.deinit();
        self.bv_widths.deinit();
    }

    pub fn len(self: *const DagPool) usize {
        return self.nodes.items.len;
    }

    pub fn node(self: *const DagPool, id: NodeId) Node {
        return self.nodes.items[id];
    }

    pub fn argSlice(self: *const DagPool, id: NodeId) []const NodeId {
        const n = self.nodes.items[id];
        return self.args.items[n.arg_start .. n.arg_start + n.arg_len];
    }

    /// ЦЕЛОСТНОСТЬ ГРАФА (#762): ОДИН проход O(n) по узлам и плоскому пулу args.
    ///
    /// ЗАЧЕМ (измерено 2026-12-17). Чекер обязан ОТКАЗАТЬ на любом входе, а не
    /// упасть: в `args` попал `undefined` NodeId (0xAAAAAAAA), и `node()` упал
    /// «index out of bounds: index 2863311530, len 374». Первопричина (срез
    /// `args`, удерживаемый через рекурсию `substDefs`, становился висячим при
    /// реаллокации) исправлена отдельно, но САМ инвариант тоже обязан
    /// проверяться: без него любая будущая ошибка интерна снова даёт панику
    /// вместо названного отказа.
    ///
    /// Возвращает ГОТОВУЮ К ПЕЧАТИ причину или `null`. Fail-closed: нарушение
    /// означает «граф повреждён» (вердикт — отказ), а НЕ «доказано».
    pub fn integrityViolation(self: *const DagPool) ?[]const u8 {
        if (self.widths.items.len != self.nodes.items.len)
            return "dag: повреждённый граф (ширины не совпадают с узлами)";
        for (self.nodes.items) |n| {
            if (@as(u64, n.name_off) + @as(u64, n.name_len) > self.text.len)
                return "dag: повреждённый граф (имя узла вне текста)";
            if (@as(u64, n.arg_start) + @as(u64, n.arg_len) > self.args.items.len)
                return "dag: повреждённый граф (аргументы вне пула)";
        }
        for (self.args.items) |a| {
            if (a >= self.nodes.items.len)
                return "dag: повреждённый граф (ссылка вне диапазона узлов)";
        }
        return null;
    }

    /// Ширина BV-узла; `null` — не вывелась (НЕ угадываем).
    pub fn widthOf(self: *const DagPool, id: NodeId) ?u16 {
        return self.widths.items[id];
    }

    /// Объявить ширину переменной (из `(declare-const x (_ BitVec N))`).
    /// `name` обязан быть срезом `self.text`.
    pub fn declareWidth(self: *DagPool, name: []const u8, w: u16) !void {
        try self.bv_widths.put(name, w);
    }

    pub fn nameOf(self: *const DagPool, id: NodeId) []const u8 {
        const n = self.nodes.items[id];
        return self.text[n.name_off .. n.name_off + n.name_len];
    }

    /// Атом по имени; имя должно быть срезом `self.text` (0 копий).
    pub fn atomByName(self: *DagPool, name: []const u8) !NodeId {
        if (self.atoms.get(name)) |id| return id;
        const off: u32 = @intCast(@intFromPtr(name.ptr) - @intFromPtr(self.text.ptr));
        const id = try self.internRaw(.{ .tag = .atom, .name_off = off, .name_len = @intCast(name.len) }, &.{});
        try self.atoms.put(name, id);
        return id;
    }

    /// Отрицание: `not(not x) == x` — снимается сразу, при создании.
    pub fn neg(self: *DagPool, id: NodeId) !NodeId {
        if (self.nodes.items[id].tag == .not) return self.argSlice(id)[0];
        return self.internRaw(.{ .tag = .not }, &.{id});
    }

    /// Канонический интерн: нормализация -> дедуп -> NodeId.
    pub fn intern(self: *DagPool, tag: Tag, raw_args: []const NodeId) !NodeId {
        if (tag == .not) {
            std.debug.assert(raw_args.len == 1);
            return self.neg(raw_args[0]);
        }

        var tmp = std.array_list.Managed(NodeId).init(self.alloc);
        defer tmp.deinit();
        if (tag.isComm()) {
            const flatten = tag.isAc();
            // Плоскость AC: `or a (or b c)` -> `or a b c`.
            for (raw_args) |a| {
                if (flatten and self.nodes.items[a].tag == tag) {
                    try tmp.appendSlice(self.argSlice(a));
                } else {
                    try tmp.append(a);
                }
            }
            std.mem.sort(NodeId, tmp.items, {}, comptime std.sort.asc(NodeId));
            if (tag.dedupsArgs()) {
                var w: usize = 0;
                for (tmp.items) |a| {
                    if (w == 0 or tmp.items[w - 1] != a) {
                        tmp.items[w] = a;
                        w += 1;
                    }
                }
                tmp.shrinkRetainingCapacity(w);
            }
        } else {
            try tmp.appendSlice(raw_args);
        }

        // `and`/`or` из одного аргумента — это сам аргумент.
        if (tag.dedupsArgs() and tmp.items.len == 1) return tmp.items[0];

        return self.internRaw(.{ .tag = tag }, tmp.items);
    }

    /// ШИРИНА снизу вверх при интерне. `null` = НЕ вывелась — потребитель обязан
    /// отказать (никаких догадок: неверная ширина = неверный бит-бласт).
    fn computeWidth(self: *DagPool, n0: Node, args: []const NodeId) ?u16 {
        const w: ?u16 = blk: {
            switch (n0.tag) {
                .atom => {
                    const nm = self.text[n0.name_off .. n0.name_off + n0.name_len];
                    if (std.mem.startsWith(u8, nm, "#b")) break :blk @as(?u16, @intCast(nm.len - 2));
                    if (std.mem.startsWith(u8, nm, "#x")) break :blk @as(?u16, @intCast((nm.len - 2) * 4));
                    break :blk self.bv_widths.get(nm);
                },
                // Побитовые: ширина первого аргумента, если у ВСЕХ она совпадает.
                .bvnot, .bvand, .bvor, .bvxor => {
                    if (args.len == 0) break :blk null;
                    const w0 = self.widths.items[args[0]] orelse break :blk null;
                    for (args[1..]) |a| {
                        if (self.widths.items[a] == null or self.widths.items[a].? != w0) break :blk null;
                    }
                    break :blk w0;
                },
                .ite => {
                    if (args.len != 3) break :blk null;
                    const a = self.widths.items[args[1]];
                    const b = self.widths.items[args[2]];
                    if (a == null or b == null or a.? != b.?) break :blk null;
                    break :blk a;
                },
                .other => {
                    if (args.len < 2) break :blk null;
                    // у `.other` оператор — ПЕРВЫЙ аргумент (замерено на a8)
                    const op = self.nameOf(args[0]);
                    if (std.mem.eql(u8, op, "concat")) {
                        var sum: u32 = 0;
                        for (args[1..]) |a| {
                            const aw = self.widths.items[a] orelse break :blk null;
                            sum += aw;
                        }
                        if (sum == 0 or sum > 65535) break :blk null;
                        break :blk @as(?u16, @intCast(sum));
                    }
                    if (std.mem.eql(u8, op, "_")) {
                        // (_ bvN W) — литерал
                        if (args.len == 3) {
                            const lit = self.nameOf(args[1]);
                            if (std.mem.startsWith(u8, lit, "bv")) {
                                break :blk std.fmt.parseInt(u16, self.nameOf(args[2]), 10) catch null;
                            }
                        }
                        break :blk null;
                    }
                    // ПРИЛОЖЕНИЕ ИНДЕКСИРОВАННОГО ОПЕРАТОРА (форма ЗАМЕРЕНА):
                    // `((_ extract hi lo) x)` -> узел [fn(_ extract hi lo), x].
                    if (self.nodes.items[args[0]].tag == .other) {
                        const fa = self.argSlice(args[0]);
                        if (fa.len >= 3 and std.mem.eql(u8, self.nameOf(fa[0]), "_")) {
                            const idxop = self.nameOf(fa[1]);
                            if (std.mem.eql(u8, idxop, "extract") and fa.len == 4 and args.len == 2) {
                                const hi = std.fmt.parseInt(u16, self.nameOf(fa[2]), 10) catch break :blk null;
                                const lo = std.fmt.parseInt(u16, self.nameOf(fa[3]), 10) catch break :blk null;
                                if (hi < lo) break :blk null;
                                const xw = self.widths.items[args[1]] orelse break :blk null;
                                if (hi >= xw) break :blk null; // за границей — НЕ угадываем
                                break :blk @as(?u16, hi - lo + 1);
                            }
                            if ((std.mem.eql(u8, idxop, "zero_extend") or std.mem.eql(u8, idxop, "sign_extend")) and
                                fa.len == 3 and args.len == 2)
                            {
                                const k = std.fmt.parseInt(u16, self.nameOf(fa[2]), 10) catch break :blk null;
                                const xw = self.widths.items[args[1]] orelse break :blk null;
                                const total: u32 = @as(u32, xw) + k;
                                if (total == 0 or total > 65535) break :blk null;
                                break :blk @as(?u16, @intCast(total));
                            }
                        }
                    }
                    // арифметика/сдвиги: та же ширина у всех аргументов
                    for ([_][]const u8{ "bvadd", "bvmul", "bvsub", "bvudiv", "bvurem", "bvshl", "bvlshr", "bvashr", "bvsdiv", "bvsrem", "bvsmod" }) |bop| {
                        if (std.mem.eql(u8, op, bop)) {
                            const w0 = self.widths.items[args[1]] orelse break :blk null;
                            for (args[2..]) |a| {
                                if (self.widths.items[a] == null or self.widths.items[a].? != w0) break :blk null;
                            }
                            break :blk w0;
                        }
                    }
                    break :blk null;
                },
                else => break :blk null,
            }
        };
        // прибор: покрытие BV-подобных узлов
        const bv_like = switch (n0.tag) {
            .bvnot, .bvand, .bvor, .bvxor => true,
            .atom => blk: {
                const nm = self.text[n0.name_off .. n0.name_off + n0.name_len];
                break :blk std.mem.startsWith(u8, nm, "#b") or std.mem.startsWith(u8, nm, "#x") or self.bv_widths.contains(nm);
            },
            else => false,
        };
        if (bv_like) {
            self.bv_nodes += 1;
            if (w != null) self.bv_with_width += 1;
        }
        return w;
    }

    fn internRaw(self: *DagPool, n0: Node, args: []const NodeId) !NodeId {
        try self.signature(n0, args);
        if (self.index.get(self.sig_buf.items)) |id| return id;

        var n = n0;
        n.arg_start = @intCast(self.args.items.len);
        n.arg_len = @intCast(args.len);
        try self.args.appendSlice(args);
        const id: NodeId = @intCast(self.nodes.items.len);
        try self.nodes.append(n);
        try self.widths.append(self.computeWidth(n, args));

        const key = try self.keys.allocator().dupe(u8, self.sig_buf.items);
        self.key_bytes += key.len;
        try self.index.put(key, id);
        return id;
    }

    /// Каноническая подпись узла: `tag|имя|arg0,arg1,…`. Единственное место, где
    /// появляются байты; буфер переиспользуется.
    fn signature(self: *DagPool, n0: Node, args: []const NodeId) !void {
        self.sig_buf.clearRetainingCapacity();
        var nb: [24]u8 = undefined;
        try self.sig_buf.appendSlice(try std.fmt.bufPrint(&nb, "{d}|", .{@intFromEnum(n0.tag)}));
        if (n0.name_len != 0) {
            try self.sig_buf.appendSlice(self.text[n0.name_off .. n0.name_off + n0.name_len]);
        }
        try self.sig_buf.append('|');
        for (args, 0..) |a, i| {
            if (i != 0) try self.sig_buf.append(',');
            var ab: [16]u8 = undefined;
            try self.sig_buf.appendSlice(try std.fmt.bufPrint(&ab, "{d}", .{a}));
        }
    }
};

// ===========================================================================
//  ТЕСТЫ (входят в `zig build test`): канонизация не должна деградировать молча
// ===========================================================================

const testing = std.testing;

fn poolOn(text: []const u8) DagPool {
    var p = DagPool.init(testing.allocator);
    p.text = text;
    return p;
}

test "DAG: AC-равенство or(a, or(b,c)) == or(c,b,a) — ОДИН NodeId" {
    const text = "abc";
    var p = poolOn(text);
    defer p.deinit();
    const a = try p.atomByName(text[0..1]);
    const b = try p.atomByName(text[1..2]);
    const c = try p.atomByName(text[2..3]);
    const inner = try p.intern(.or_, &.{ b, c });
    const left = try p.intern(.or_, &.{ a, inner });
    const right = try p.intern(.or_, &.{ c, b, a });
    try testing.expectEqual(left, right);
    const s = p.argSlice(right);
    for (s[1..], 1..) |x, i| try testing.expect(s[i - 1] <= x);
}

test "DAG: not(not(x)) == x — двойное отрицание снимается при создании" {
    const text = "x";
    var p = poolOn(text);
    defer p.deinit();
    const x = try p.atomByName(text);
    try testing.expectEqual(x, try p.neg(try p.neg(x)));
}

test "DAG: атомы интернируются идемпотентно (одно имя — один NodeId)" {
    const text = "abc";
    var p = poolOn(text);
    defer p.deinit();
    const a1 = try p.atomByName(text[0..1]);
    const a2 = try p.atomByName(text[0..1]);
    try testing.expectEqual(a1, a2);
    try testing.expectEqual(@as(usize, 1), p.len());
}

test "DAG: and(a,a) == a (дедуп), но xor(a,a) != a (дедуп там НЕзвучен)" {
    const text = "a";
    var p = poolOn(text);
    defer p.deinit();
    const a = try p.atomByName(text);
    try testing.expectEqual(a, try p.intern(.and_, &.{ a, a }));
    try testing.expect(try p.intern(.xor_, &.{ a, a }) != a);
}

test "DAG: разные термы — разные NodeId (нет ложного склеивания)" {
    const text = "ab";
    var p = poolOn(text);
    defer p.deinit();
    const a = try p.atomByName(text[0..1]);
    const b = try p.atomByName(text[1..2]);
    const and1 = try p.intern(.and_, &.{ a, b });
    const or1 = try p.intern(.or_, &.{ a, b });
    const notA = try p.neg(a);
    try testing.expect(and1 != or1);
    try testing.expect(and1 != notA);
    try testing.expect(or1 != notA);
}

/// Срез имени ВНУТРИ `text` (нужен: ключи и имена атомов — срезы пула).
fn sub_(text: []const u8, needle: []const u8) []const u8 {
    const p = std.mem.indexOf(u8, text, needle).?;
    return text[p .. p + needle.len];
}

test "dag_pool: ШИРИНЫ литералов #b/#x/(_ bvN W)" {
    const text = "#b1010 #xff (_ bv5 8)";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = text;
    const b4 = try pool.atomByName(sub_(text, "#b1010"));
    const hx = try pool.atomByName(sub_(text, "#xff"));
    try testing.expectEqual(@as(?u16, 4), pool.widthOf(b4));
    try testing.expectEqual(@as(?u16, 8), pool.widthOf(hx));
    const lit = try pool.intern(.other, &.{
        try pool.atomByName(sub_(text, "_")),
        try pool.atomByName(sub_(text, "bv5")),
        try pool.atomByName(sub_(text, "8")),
    });
    try testing.expectEqual(@as(?u16, 8), pool.widthOf(lit));
}

test "dag_pool: bvadd — несовпадение ширин ДАЁТ null (саботаж)" {
    const text = "bvadd v8 x16";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = text;
    // ВАЖНО: ширины объявляются ДО интерна атомов (иначе атом уже получил null).
    try pool.declareWidth(sub_(text, "v8"), 8);
    try pool.declareWidth(sub_(text, "x16"), 16);
    const op = try pool.atomByName(sub_(text, "bvadd"));
    const v8 = try pool.atomByName(sub_(text, "v8"));
    const x16 = try pool.atomByName(sub_(text, "x16"));
    try testing.expectEqual(@as(?u16, 8), pool.widthOf(try pool.intern(.other, &.{ op, v8, v8 })));
    // РАЗНЫЕ ширины -> null: потребитель обязан отказать, а не сложить 8+16
    try testing.expectEqual(@as(?u16, null), pool.widthOf(try pool.intern(.other, &.{ op, v8, x16 })));
}

test "dag_pool: concat суммирует; extract ЗА ГРАНИЦЕЙ -> null (саботаж)" {
    const text = "concat _ extract v8 v4 9 8";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = text;
    try pool.declareWidth(sub_(text, "v8"), 8);
    try pool.declareWidth(sub_(text, "v4"), 4);
    const v8 = try pool.atomByName(sub_(text, "v8"));
    const v4 = try pool.atomByName(sub_(text, "v4"));
    try testing.expectEqual(@as(?u16, 12), pool.widthOf(try pool.intern(.other, &.{
        try pool.atomByName(sub_(text, "concat")), v8, v4,
    })));
    // `((_ extract 9 8) v8)` — hi=9 >= 8: ЗА ГРАНИЦЕЙ -> null
    const fn_ = try pool.intern(.other, &.{
        try pool.atomByName(sub_(text, "_")),
        try pool.atomByName(sub_(text, "extract")),
        try pool.atomByName(sub_(text, "9")),
        try pool.atomByName(sub_(text, "8")),
    });
    try testing.expectEqual(@as(?u16, null), pool.widthOf(try pool.intern(.other, &.{ fn_, v8 })));
}
