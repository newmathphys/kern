// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
//! ШАГ 2: ПОТОКОВЫЙ `lowerSexpToDag` — превращает текст SMT-вывода в `NodeId`
//! БЕЗ материализации Sexp-дерева (не вызывает `parseSexp`).
//!
//! ПОЧЕМУ БЕЗ РЕКУРСИИ И БЕЗ ДЕРЕВА: на глубоких доказательствах Z3 рекурсивный
//! спуск упирается в стек потока, а Sexp-дерево возвращает ту самую память, ради
//! экономии которой всё делается. Здесь: `( )`-токены + явный стек фреймов +
//! ПЛОСКИЙ стек аргументов; на каждом `)` сразу `pool.intern(...)`.
//!
//! ЗАТЕНЕНИЕ `let` (звучимость): у каждой привязки пишется undo-запись с ПРЕЖНИМ
//! значением; на закрытии блока `let` записи откатываются в обратном порядке.
//! Без этого `(let (($x a)) (and $x (let (($x b)) $x)))` дало бы `(and a a)`
//! вместо `(and a b)` — тихая ошибка, а не отказ.
//!
//! ГРАНИЦА МОДУЛЯ: только ЛОУЭРИНГ и замер. `proof_check.zig` не тронут.

const std = @import("std");
const dag = @import("dag_pool.zig");

pub const NodeId = dag.NodeId;
pub const DagPool = dag.DagPool;
pub const Tag = dag.Tag;

/// Один токен: скобка или СРЕЗ атома (0 аллокаций строк).
pub const Tok = union(enum) { open, close, atom: []const u8 };

pub const Tokenizer = struct {
    src: []const u8,
    i: usize = 0,

    pub fn init(src: []const u8) Tokenizer {
        return .{ .src = src };
    }

    pub fn next(self: *Tokenizer) ?Tok {
        const s = self.src;
        while (self.i < s.len) {
            const c = s[self.i];
            if (c == ' ' or c == '\t' or c == '\n' or c == '\r') {
                self.i += 1;
                continue;
            }
            if (c == ';') { // комментарий до конца строки
                while (self.i < s.len and s[self.i] != '\n') self.i += 1;
                continue;
            }
            break;
        }
        if (self.i >= s.len) return null;
        const c = s[self.i];
        if (c == '(') {
            self.i += 1;
            return .open;
        }
        if (c == ')') {
            self.i += 1;
            return .close;
        }
        if (c == '"') { // строковый литерал целиком — один атом
            const start = self.i;
            self.i += 1;
            while (self.i < s.len) {
                if (s[self.i] == '\\') {
                    self.i += 2;
                    continue;
                }
                if (s[self.i] == '"') {
                    self.i += 1;
                    break;
                }
                self.i += 1;
            }
            return .{ .atom = s[start..self.i] };
        }
        const start = self.i;
        while (self.i < s.len) {
            const ch = s[self.i];
            if (ch == ' ' or ch == '\t' or ch == '\n' or ch == '\r' or
                ch == '(' or ch == ')' or ch == ';') break;
            self.i += 1;
        }
        return .{ .atom = s[start..self.i] };
    }
};

/// Имя оператора -> тег. Всё неизвестное становится `.other` (имя сохраняется
/// как первый аргумент — узел-атом), поэтому НИЧЕГО не теряется молча.
pub fn tagOf(name: []const u8) Tag {
    const tab = [_]struct { n: []const u8, t: Tag }{
        .{ .n = "and", .t = .and_ },   .{ .n = "or", .t = .or_ },
        .{ .n = "xor", .t = .xor_ },   .{ .n = "=", .t = .eq },
        .{ .n = "ite", .t = .ite },    .{ .n = "not", .t = .not },
        .{ .n = "bvnot", .t = .bvnot }, .{ .n = "bvand", .t = .bvand },
        .{ .n = "bvor", .t = .bvor },  .{ .n = "bvxor", .t = .bvxor },
    };
    inline for (tab) |e| {
        if (std.mem.eql(u8, name, e.n)) return e.t;
    }
    return .other;
}

const Kind = enum {
    list, // (op a b ...) -> intern(tag, args)
    let_, // (let ((x e) ...) body) -> body
    bindings, // ((x e) (y f) ...)
    binding, // (x e) -> привязка
};

const Frame = struct {
    kind: Kind = .list,
    /// Граница аргументов ЭТОГО фрейма в общем плоском стеке.
    args_start: usize,
    /// Имя оператора (первый атом списка); не добавляется в args.
    head_name: ?[]const u8 = null,
    /// Граница undo-лога на момент входа (для `.let_`).
    undo_start: usize = 0,
};

const Undo = struct { name: []const u8, prev: ?NodeId };

pub const Lowerer = struct {
    pool: *DagPool,
    args: std.array_list.Managed(NodeId),
    stack: std.array_list.Managed(Frame),
    abbrev: std.StringHashMap(NodeId),
    undo: std.array_list.Managed(Undo),
    /// Диагностика (для отчёта Шага 2), не влияет на семантику.
    pub var atoms_seen: usize = 0;
    pub var bindings_seen: usize = 0;
    pub var lets_seen: usize = 0;
    pub var depth_max: usize = 0;

    pub fn init(alloc: std.mem.Allocator, pool: *DagPool) Lowerer {
        return .{
            .pool = pool,
            .args = std.array_list.Managed(NodeId).init(alloc),
            .stack = std.array_list.Managed(Frame).init(alloc),
            .abbrev = std.StringHashMap(NodeId).init(alloc),
            .undo = std.array_list.Managed(Undo).init(alloc),
        };
    }

    pub fn deinit(self: *Lowerer) void {
        self.args.deinit();
        self.stack.deinit();
        self.abbrev.deinit();
        self.undo.deinit();
    }

    /// Лоуэринг всего текста (свободная последовательность S-выражений верхнего
    /// уровня). Возвращает NodeId последнего выражения верхнего уровня.
    pub fn lowerAll(self: *Lowerer, text: []const u8) !?NodeId {
        var tk = Tokenizer.init(text);
        var last: ?NodeId = null;
        while (tk.next()) |t| {
            switch (t) {
                .open => try self.pushFrame(),
                .close => {
                    if (try self.closeFrame()) |id| {
                        // Результат вложенного списка — аргумент РОДИТЕЛЯ (без этого
                        // вложенные термы терялись: args родителя оставался пустым).
                        if (self.stack.items.len != 0) try self.args.append(id) else last = id;
                    }
                },
                .atom => |name| try self.atomTok(name),
            }
            if (self.stack.items.len > depth_max) depth_max = self.stack.items.len;
        }
        if (self.stack.items.len != 0) return error.UnbalancedParens;
        return last;
    }

    fn pushFrame(self: *Lowerer) !void {
        var kind: Kind = .list;
        if (self.stack.items.len != 0) {
            const parent = self.stack.items[self.stack.items.len - 1];
            // `(let ((...)) body)`: первый дочерний список после головы `let` — список привязок.
            if (parent.kind == .let_) {
                const has_only_head = self.args.items.len == parent.args_start;
                if (has_only_head) kind = .bindings;
            } else if (parent.kind == .bindings) {
                kind = .binding;
            }
        }
        try self.stack.append(.{ .kind = kind, .args_start = self.args.items.len, .undo_start = self.undo.items.len });
    }

    fn atomTok(self: *Lowerer, name: []const u8) !void {
        atoms_seen += 1;
        const top = &self.stack.items[self.stack.items.len - 1];
        // Первый атом списка — имя оператора, в args НЕ идёт.
        if (top.head_name == null and self.args.items.len == top.args_start) {
            top.head_name = name;
            if (std.mem.eql(u8, name, "let")) {
                top.kind = .let_;
                top.undo_start = self.undo.items.len;
                lets_seen += 1;
            }
            return;
        }
        try self.args.append(try self.valueOfAtom(name));
    }

    /// `$xNNNN`/связанное имя -> NodeId из abbrev; иначе атом по имени.
    fn valueOfAtom(self: *Lowerer, name: []const u8) !NodeId {
        if (self.abbrev.get(name)) |id| return id;
        return self.pool.atomByName(name);
    }

    fn closeFrame(self: *Lowerer) !?NodeId {
        if (self.stack.items.len == 0) return error.UnbalancedParens;
        const f = self.stack.pop().?;
        const args = self.args.items[f.args_start..];
        defer self.args.shrinkRetainingCapacity(f.args_start);

        switch (f.kind) {
            .binding => {
                const name = f.head_name orelse return error.MalformedBinding;
                if (args.len == 0) return error.MalformedBinding;
                const val = args[args.len - 1];
                const prev = self.abbrev.get(name);
                try self.undo.append(.{ .name = name, .prev = prev });
                try self.abbrev.put(name, val);
                bindings_seen += 1;
                return val;
            },
            .bindings => {
                // Каждая привязка уже зарегистрирована в порядке появления,
                // поэтому более поздние привязки видят более ранние.
                if (args.len == 0) return null;
                return args[args.len - 1];
            },
            .let_ => {
                const result: ?NodeId = if (args.len != 0) args[args.len - 1] else null;
                // ОТКАТ ЗАТЕНЕНИЯ: восстанавливаем прежние значения в обратном порядке.
                while (self.undo.items.len > f.undo_start) {
                    const u = self.undo.pop().?;
                    if (u.prev) |p| {
                        try self.abbrev.put(u.name, p);
                    } else {
                        _ = self.abbrev.remove(u.name);
                    }
                }
                return result;
            },
            .list => {
                const head = f.head_name orelse {
                    if (args.len == 0) return try self.pool.intern(.other, &.{});
                    // Голова не атом (список в позиции оператора) — сохраняем как есть.
                    return try self.pool.intern(.other, args);
                };
                const tag = tagOf(head);
                if (tag == .not) {
                    if (args.len != 1) return try self.pool.intern(.other, args);
                    return try self.pool.neg(args[0]);
                }
                if (tag == .other) {
                    // Имя оператора сохраняется как первый узел-атом: ничего не теряем.
                    const head_id = try self.pool.atomByName(head);
                    var tmp = std.array_list.Managed(NodeId).init(self.pool.alloc);
                    defer tmp.deinit();
                    try tmp.append(head_id);
                    try tmp.appendSlice(args);
                    return try self.pool.intern(.other, tmp.items);
                }
                return try self.pool.intern(tag, args);
            },
        }
    }
};

// ===========================================================================
//  ТЕСТЫ ШАГА 2 (входят в `zig build test`)
// ===========================================================================

const testing = std.testing;

/// Срез атома в тексте по образцу (образцы в тестах уникальны).
fn at(text: []const u8, needle: []const u8) []const u8 {
    const i = std.mem.indexOf(u8, text, needle) orelse @panic("образец не найден");
    return text[i .. i + needle.len];
}

/// Лоуэринг текста в свежий пул: текст — он же `pool.text` (имена — срезы в него).
fn lowerText(p: *DagPool, l: *Lowerer, text: []const u8) !NodeId {
    p.text = text;
    return (try l.lowerAll(text)).?;
}

test "LOWER: затенение let даёт (and p1 q2), а НЕ (and p1 p1)" {
    const text = "(let (($x p1)) (and $x (let (($x q2)) $x)))";
    var p = DagPool.init(testing.allocator);
    defer p.deinit();
    var l = Lowerer.init(testing.allocator, &p);
    defer l.deinit();

    const got = try lowerText(&p, &l, text);
    const p1 = try p.atomByName(at(text, "p1"));
    const q2 = try p.atomByName(at(text, "q2"));

    const want = try p.intern(.and_, &.{ p1, q2 });
    const shadowed = try p.intern(.and_, &.{ p1, p1 }); // как было бы БЕЗ undo-лога
    try testing.expectEqual(want, got);
    try testing.expect(got != shadowed);
}

test "LOWER: AC-равенство через let — (let (($x (or p1 q2))) (or r3 $x)) == (or p1 q2 r3)" {
    const text = "(let (($x (or p1 q2))) (or r3 $x))";
    var p = DagPool.init(testing.allocator);
    defer p.deinit();
    var l = Lowerer.init(testing.allocator, &p);
    defer l.deinit();

    const got = try lowerText(&p, &l, text);
    const a = try p.atomByName(at(text, "p1"));
    const b = try p.atomByName(at(text, "q2"));
    const c = try p.atomByName(at(text, "r3"));
    try testing.expectEqual(try p.intern(.or_, &.{ a, b, c }), got);
}

test "LOWER: соседние let с ОДНИМ именем не смешиваются" {
    const text = "(and (let (($y p1)) $y) (let (($y q2)) $y))";
    var p = DagPool.init(testing.allocator);
    defer p.deinit();
    var l = Lowerer.init(testing.allocator, &p);
    defer l.deinit();

    const got = try lowerText(&p, &l, text);
    const a = try p.atomByName(at(text, "p1"));
    const b = try p.atomByName(at(text, "q2"));
    try testing.expectEqual(try p.intern(.and_, &.{ a, b }), got);
}

test "LOWER: неизвестный оператор не теряется (сохраняется имя)" {
    const text = "(=> p1 q2)";
    var p = DagPool.init(testing.allocator);
    defer p.deinit();
    var l = Lowerer.init(testing.allocator, &p);
    defer l.deinit();

    const x = try lowerText(&p, &l, text);
    try testing.expectEqual(@as(usize, 3), p.argSlice(x).len);
    // первый аргумент .other — узел-атом с именем "=>"
    try testing.expectEqualStrings("=>", p.nameOf(p.argSlice(x)[0]));
}

// ЗАМЕР ШАГА 2. Пропускается, если не задан `KERN_DAG_MEASURE=<путь>`;
// в обычном `zig build test` (Debug) цифры ничего не значат — гонять
// надо `zig test -OReleaseSafe`.
test "LOWER: замер на файле доказательства (KERN_DAG_MEASURE)" {
    const path = @import("compat").envVar("KERN_DAG_MEASURE") orelse return;

    const text = try @import("compat").readFileAlloc(testing.allocator, path, 256 * 1024 * 1024);
    defer testing.allocator.free(text);

    var p = DagPool.init(testing.allocator);
    defer p.deinit();
    p.text = text;
    var l = Lowerer.init(testing.allocator, &p);
    defer l.deinit();

    const rss_before = vmHwmKb();
    var timer = @import("compat").Timer.start();
    const root = try l.lowerAll(text);
    const elapsed_ns: u64 = timer.read();
    const rss_after = vmHwmKb();

    const nodes = p.len();
    const args = p.args.items.len;
    // память пула: узлы + плоский пул аргументов + ключи дедупа (в арене keys)
    const pool_bytes = nodes * @sizeOf(dag.Node) + args * @sizeOf(NodeId) + p.key_bytes;
    std.debug.print(
        "[DAG-MEASURE] файл {d} Б | уникальных NodeId {d} | аргументов {d} | let {d} | привязок {d} | глубина {d}\n" ++
            "[DAG-MEASURE] время {d} мс | пик RSS до {d} МБ, после {d} МБ | память пула ~{d} КБ | корень {any}\n",
        .{
            text.len,        nodes,                args,              Lowerer.lets_seen,
            Lowerer.bindings_seen, Lowerer.depth_max, elapsed_ns / 1_000_000,
            rss_before / 1024,     rss_after / 1024,      pool_bytes / 1024, root,
        },
    );
    try testing.expect(root != null);
    // Защита от регресса: пул НЕ должен разворачивать граф в дерево.
    try testing.expect(nodes < 4_000_000);
}

/// Пик RSS процесса (`VmHWM`) в КБ; 0, если /proc недоступен.
/// `readFileAlloc` здесь НЕ годится: у файлов в /proc размер 0.
pub fn vmHwmKb() usize {
    var buf: [8192]u8 = undefined;
    const io = @import("compat").io();
    const f = std.Io.Dir.openFileAbsolute(io, "/proc/self/status", .{}) catch return 0;
    defer f.close(io);
    var total: usize = 0;
    while (total < buf.len) {
        const n = f.readStreaming(io, &.{buf[total..]}) catch break;
        if (n == 0) break;
        total += n;
    }
    var it = std.mem.tokenizeScalar(u8, buf[0..total], '\n');
    while (it.next()) |line| {
        if (!std.mem.startsWith(u8, line, "VmHWM:")) continue;
        var it2 = std.mem.tokenizeAny(u8, line[6..], " \t");
        const v = it2.next() orelse return 0;
        return std.fmt.parseInt(usize, v, 10) catch 0;
    }
    return 0;
}
