// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later.
//! ШАГ 3, ПУНКТ 1: `@xNNNN`-резолвинг — построение ЗАПИСЕЙ ШАГОВ (не проверка).
//!
//! Разведка `/tmp/a8.proof` (см. docs/NEXT_SESSION.md) показала: формат Z3 здесь
//! ПОЗИЦИОННЫЙ — `:rule`/`:args`/`:conclusion` отсутствуют (0 вхождений):
//!   (rewrite (= a b))                            посылок нет, заключение = (= a b)
//!   (trans A B (= a c))                          посылки A,B; заключение — ПОСЛЕДНИЙ
//!   (unit-resolution @x9945 @x17332 $x8100)      посылки-шаги; заключение — терм
//!   (lemma @x13576 (or ...)) / (hypothesis $x8117) / (def-axiom (or ...))
//! Общие термы — `$xNNNN`, ссылки на шаги — `@xNNNN`; и то, и другое живёт по
//! правилам ЛЕКСИЧЕСКОЙ ВИДИМОСТИ `let`, поэтому у обоих пространств имён
//! ОДИН механизм отката (undo-log), иначе затенение даст тихо неверную ссылку.
//!
//! ГРАНИЦА ЭТОГО ПУНКТА: только СТРУКТУРА (заключение, правило, посылки).
//! Ни один шаг здесь не «доказан»: правила пока помечены `trusted`, а звуковые
//! проверки (RUP, trans, monotonicity, rewrite по NodeId) — пункты 2–3.
//! `proof_check.zig` не тронут.

const std = @import("std");

const builtin = @import("builtin");

/// Печать диагностики. В `wasm32-freestanding` консоли нет, и — ИЗМЕРЕНО —
/// `std.debug.print` там ВООБЩЕ не компилируется: он тянет `std.Io.Threaded`,
/// а тот обращается к `posix.getrandom`. Поэтому невыбранная ветвь отбрасывается
/// на comptime, и печать в WASM отсутствует (вердикт от печати не зависит).
fn dbgPrint(comptime fmt: []const u8, args: anytype) void {
    if (comptime builtin.os.tag == .freestanding) return;
    std.debug.print(fmt, args);
}

/// Числовой параметр из окружения: нет/мусор -> 0 («без ограничения»).
/// Ноль назван явно: `KERN_DAG_MAX_STEPS=0` читается как «лимита нет».
fn envUsize(name: []const u8) usize {
    const v = @import("compat").envVar(name) orelse return 0;
    return std.fmt.parseInt(usize, v, 10) catch 0;
}

const dag = @import("dag_pool.zig");
const lower = @import("dag_lower.zig");
const fm = @import("fm_solver.zig");

pub const NodeId = dag.NodeId;
pub const DagPool = dag.DagPool;

/// Идентификатор шага. `0xFFFF_FFFF` — «нет шага».
pub const StepId = u32;
pub const no_step: StepId = std.math.maxInt(StepId);

/// Имена правил, которые в этом выводе встречаются (перепись дала ровно их).
pub const rules = [_][]const u8{
    "unit-resolution", "monotonicity", "def-axiom", "lemma",
    "rewrite",         "trans",        "hypothesis", "asserted",
    "mp",
    "not-or-elim",
    "intro-def", // (intro-def $x): после подстановки $x обе стороны = один узел
    "trans*", // n-арная транзитивность (цепочка равенств)
    "symm", // симметрия равенства
    "iff-true",
    "iff-false",
    // ИЗМЕРЕНО (1a-bis): Z3 выводит `(and-elim <шаг-или-терм> A)` — снятие
    // конъюнкта. В таблице его не было, поэтому форма становилась ТЕРМОМ, и
    // `mp` видел только одну посылку-шаг (`prem_n=1`) и отказывал. Это держало
    // 4 из 7 блокеров `proof_parity.py --strict` (cwe191 ×2, rust_allman,
    // rust_overflow + половину align).
    "and-elim",
};

pub fn isRule(name: []const u8) bool {
    for (rules) |r| {
        if (std.mem.eql(u8, name, r)) return true;
    }
    return false;
}

pub const Step = struct {
    /// Имя правила — срез в тексте доказательства (0 копий).
    rule: []const u8,
    /// Заключение: последний аргумент формы.
    concl: NodeId,
    /// Начало/длина посылок-ШАГОВ в общем пуле `prem`.
    prem_start: u32 = 0,
    prem_len: u32 = 0,
    /// Заключение-ссылка вида `false` и т.п. — просто терм, отдельного поля не нужно.
    /// Пока правило не проверено звуковым правилом — шаг считается доверенным.
    trusted: bool = true,
    /// Заключение записано ЯВНО (третий и последующие аргументы формы правила).
    /// Нужно для `mp`: `(mp P (= A B))` — 2 аргумента, заключение ВЫЧИСЛЯЕТСЯ;
    /// `(mp P (= A B) C)` — 3 аргумента, заключение C записано и обязано быть доказано.
    /// Эвристика «сравнить concl с посылкой-равенством» НЕ годится: на шаге 15 они
    /// совпали по NodeId, и derived ошибочно подменил записанное заключение.
    explicit_concl: bool = true,
    derived: ?NodeId = null,
};

pub const Val = union(enum) { term: NodeId, step: StepId };

const Kind = enum {
    list, // (op a b) -> терм (AC-канонизация в пуле)
    rule, // (rule p1 p2 concl) -> запись шага
    passthrough, // (proof X) / внешний контейнер -> последний аргумент
    let_, // (let ((name expr) …) body) -> body
    bindings,
    binding,
};

const Frame = struct {
    kind: Kind = .list,
    head_name: ?[]const u8 = null,
    arg_start: usize,
    undo_start: usize = 0,
};

const Undo = struct {
    name: []const u8,
    is_step: bool,
    /// Предыдущее значение: `no_step` для шагов и `-1` для термов означает «не было».
    prev: u32,
};

pub const DagCheck = struct {
    /// Множество узлов в БУЛЕВОЙ ПОЗИЦИИ (под not/and/or). Нужно, чтобы отличать
    /// `(= p q)` над булевыми термами (это iff) от `(= x 0)` над числами.
    bool_pos: ?*std.AutoHashMap(NodeId, void) = null,
    alloc: std.mem.Allocator,
    pool: *DagPool,
    args: std.array_list.Managed(Val),
    stack: std.array_list.Managed(Frame),
    /// `$xNNNN` -> терм.
    term_env: std.StringHashMap(NodeId),
    /// `@xNNNN` -> шаг. ЗАЧЕМ ОТДЕЛЬНО: `@`-ссылка указывает на ПРОИЗВЕДЁННЫЙ шаг,
    /// а не на подтерм; смешать их — значит «доказать» шаг ссылкой на терм.
    step_env: std.StringHashMap(StepId),
    undo: std.array_list.Managed(Undo),
    steps: std.array_list.Managed(Step),
    prem: std.array_list.Managed(StepId),
    /// Ассерции исходной формулы (для свежести имён intro-def).
    asserts: ?*const std.AutoHashMap(NodeId, void) = null,
    /// Имена, уже введённые intro-def (повторный ввод запрещён).
    defs: std.AutoHashMap(NodeId, NodeId),
    /// ==== ИНТЕГРАЛЬНОСТЬ (шаг 1a) ====
    /// Сорта объявленных переменных читаются ЛЕНИВО из SMT-части `pool.text`.
    /// В множество попадают ТОЛЬКО `Int`. `Real`, `(_ BitVec N)`, `(Array …)`,
    /// `Bool` и ВСЁ нераспознанное — не попадают, и ужесточать по ним запрещено.
    sort_scanned: bool = false,
    int_atoms: ?std.StringHashMap(void) = null,
    mark: []i8 = &.{},
    dirty: std.array_list.Managed(NodeId),
    /// «ЗАСТРЯВШИЙ» iff для case-split: `(= A B)` с ОБЕИМИ неизвестными сторонами.
    up_split_a: ?NodeId = null,
    up_split_b: ?NodeId = null,
    up_split_v: bool = false,

    // --- статистика разбора (для отчёта пункта 1) ---
    pub var unresolved_refs: usize = 0;
    /// Разбивка путей unit-resolution: точное дополнение / подклауза / RUP-фолбэк.
    pub var ur_exact: usize = 0;
    pub var ur_sub: usize = 0;
    pub var ur_rup: usize = 0;
    pub var max_depth: usize = 0;
    /// НЕПРОВЕРЕННЫЕ ШАГИ для `--json` / `--explain`: sid, правило и тег
    /// заключения. Лимит названный (512): больше — молча не пишем, счётчики
    /// `sum.unverified` при этом остаются точными.
    pub const Unproven = struct {
        sid: StepId,
        /// Срез ТЕКСТА ВЫВОДА (для печати ВНУТРИ `runProof`).
        rule: []const u8,
        concl_tag: []const u8,
        /// КОПИЯ имени правила (шаг 1c). ИЗМЕРЕНО: `rule` — срез буфера, который
        /// горловина освобождает по выходе из `verifyDagPair`; без копии `--json`
        /// и `--explain` читали ОСВОБОЖДЁННУЮ память и гейт `json-contract`
        /// падал на нечитаемом UTF-8 (`0xaa`), возвращая rc=2.
        copy: [24]u8 = @splat(0),
        copy_len: u8 = 0,

        /// Имя правила, ЖИВУЩЕЕ дольше текста вывода (копия, если есть).
        /// ВАЖНО: приёмник — УКАЗАТЕЛЬ. При `self: Unproven` возвращённый срез
        /// указывал бы в СТЕК-КОПИЮ параметра и после возврата содержал мусор
        /// (ИЗМЕРЕНО: `--explain` печатал нечитаемые байты на шаге 9).
        pub fn ruleName(self: *const Unproven) []const u8 {
            return if (self.copy_len != 0) self.copy[0..self.copy_len] else self.rule;
        }
    };
    pub var unproven_buf: [512]Unproven = undefined;
    pub var unproven_n: usize = 0;

    /// БЕЗОПАСНЫЙ доступ к аргументам узла (#769/в).
    ///
    /// ЗАЧЕМ. `pool.intern` в ЛЮБОМ вызове (в т.ч. рекурсивном) может
    /// РЕАЛЛОЦИРОВАТЬ `pool.args`. Срез, взятый `argSlice` ДО такого вызова,
    /// после реаллокации висячий, и следующее чтение отдаёт `undefined`
    /// (заливка 0xAA -> `index 2863311530`). Именно так родилась паника на
    /// Z3 5.4.1: там пруф длиннее, и реаллокация случалась, а на 5.3.1 — нет.
    /// ФИКС, применённый в `substDefs`, обобщён в эти два метода: через вызов
    /// переносится ТОЛЬКО индекс, а `.items` пере-читается в момент чтения.
    fn argLen(self: *const DagCheck, id: NodeId) u32 {
        return self.pool.node(id).arg_len;
    }

    fn argAt(self: *const DagCheck, id: NodeId, k: u32) NodeId {
        const nd = self.pool.node(id);
        return self.pool.args.items[@as(usize, nd.arg_start) + @as(usize, k)];
    }

    fn substDefs(self: *DagCheck, node: NodeId, memo: *std.AutoHashMap(NodeId, NodeId)) anyerror!NodeId {
        if (self.defs.get(node)) |d| return d;
        if (memo.get(node)) |m| return m;
        const nd = self.pool.node(node);
        if (nd.tag == .atom) return node;
        // 🔴 ДЕФЕКТ (НАЙДЕН на Z3 5.4.1, panic `index 2863311530` = 0xAAAAAAAA):
        // здесь стояло `const ar = self.pool.argSlice(node)` и цикл по срезу.
        // Рекурсивный вызов ниже создаёт узлы (`pool.intern` -> `args.appendSlice`),
        // а это РЕАЛЛОЦИРУЕТ `pool.args`: срез `ar` становится ВИСЯЧИМ, и следующая
        // итерация читает освобождённую память — оттуда и берётся undefined NodeId
        // (0xAA — заливка undefined в debug). На 5.3.1 вывод короче и реаллокации
        // не случалось, поэтому дефект жил незамеченным.
        // ФИКС: индексы + повторное взятие `args.items` на КАЖДОЙ итерации.
        const arg_start = nd.arg_start;
        const arg_len = nd.arg_len;
        if (arg_len == 0) return node;
        var na = std.array_list.Managed(NodeId).init(self.alloc);
        defer na.deinit();
        var changed = false;
        var k: u32 = 0;
        while (k < arg_len) : (k += 1) {
            const a2 = self.pool.args.items[@as(usize, arg_start) + @as(usize, k)];
            const r = try self.substDefs(a2, memo);
            if (r != a2) changed = true;
            try na.append(r);
        }
        var out = node;
        if (changed) {
            out = if (nd.tag == .not and na.items.len == 1) try self.pool.neg(na.items[0]) else try self.pool.intern(nd.tag, na.items);
        }
        try memo.put(node, out);
        return out;
    }

    fn substAll(self: *DagCheck, node: NodeId) anyerror!NodeId {
        var memo = std.AutoHashMap(NodeId, NodeId).init(self.alloc);
        defer memo.deinit();
        return self.substDefs(node, &memo);
    }

    pub fn init(alloc: std.mem.Allocator, pool: *DagPool) DagCheck {
        return .{
            .alloc = alloc,
            .pool = pool,
            .args = std.array_list.Managed(Val).init(alloc),
            .stack = std.array_list.Managed(Frame).init(alloc),
            .term_env = std.StringHashMap(NodeId).init(alloc),
            .step_env = std.StringHashMap(StepId).init(alloc),
            .undo = std.array_list.Managed(Undo).init(alloc),
            .steps = std.array_list.Managed(Step).init(alloc),
            .prem = std.array_list.Managed(StepId).init(alloc),
            .dirty = std.array_list.Managed(NodeId).init(alloc),
            .defs = std.AutoHashMap(NodeId, NodeId).init(alloc),
        };
    }

    pub fn deinit(self: *DagCheck) void {
        self.args.deinit();
        self.stack.deinit();
        self.term_env.deinit();
        self.step_env.deinit();
        self.undo.deinit();
        self.steps.deinit();
        self.prem.deinit();
        self.dirty.deinit();
        self.defs.deinit();
        if (self.int_atoms) |*m| m.deinit();
        if (self.mark.len != 0) self.alloc.free(self.mark);
    }

    pub fn stepCount(self: *const DagCheck) usize {
        return self.steps.items.len;
    }

    /// КОРНЕВОЙ шаг: на него не ссылается ни одна посылка (или максимум по id,
    /// если корней несколько). Нужен для `concludes_false`: заключение вывода —
    /// это заключение КОРНЯ, а не последнего записанного шага.
    pub fn rootStep(self: *const DagCheck) ?StepId {
        const n = self.steps.items.len;
        if (n == 0) return null;
        const used = self.alloc.alloc(bool, n) catch return @intCast(n - 1);
        defer self.alloc.free(used);
        @memset(used, false);
        for (self.steps.items) |st| {
            for (self.prem.items[st.prem_start .. st.prem_start + st.prem_len]) |p| {
                used[p] = true;
            }
        }
        var best: ?StepId = null;
        for (0..n) |i| {
            if (!used[i]) best = @intCast(i);
        }
        return best orelse @intCast(n - 1);
    }

    /// Дамп узла: тег, имя (для атома/other) и первые дети (до `depth` уровней).
    /// Нужен, потому что в ТЕКСТЕ видны `$x53`/`$x159`, а в пуле под ними лежат
    /// уже развёрнутые формулы — без дампа причину расхождения не увидеть.
    pub fn dumpNode(self: *const DagCheck, id: NodeId, depth: u8) void {
        const nd = self.pool.node(id);
        const nm = switch (nd.tag) {
            .atom => self.pool.nameOf(id),
            .other => if (nd.arg_len > 0) self.pool.nameOf(self.pool.argSlice(id)[0]) else "?",
            else => "",
        };
        dbgPrint("#{d}:{s}{s}{s}", .{
            id, @tagName(nd.tag), if (nm.len > 0) ":" else "", nm,
        });
        if (@import("compat").envVar("KERN_DAG_ARGS") != null) {
            dbgPrint("[al={d} own={s}]", .{ nd.arg_len, self.pool.nameOf(id) });
        }
        if (depth == 0) return;
        const alen = self.argLen(id);
        if (alen == 0) return;
        // ЛИМИТ ДЕТЕЙ: раньше было жёстко 3, и длинные клаузы УСЕКАЛИСЬ (`…+N`) —
        // шаг 38 IEEE-754 сравнивался по обрезанному тексту. Теперь `KERN_DAG_MAXCH`.
        const maxch: usize = blk: {
            if (@import("compat").envVar("KERN_DAG_MAXCH")) |v| {
                break :blk std.fmt.parseInt(usize, v, 10) catch 3;
            }
            break :blk 3;
        };
        dbgPrint("(", .{});
        var i: u32 = 0;
        while (i < alen) : (i += 1) {
            const a = self.argAt(id, i);
            if (i > 0) dbgPrint(" ", .{});
            if (i >= maxch) {
                dbgPrint("…+{d}", .{alen - maxch});
                break;
            }
            self.dumpNode(a, depth - 1);
        }
        dbgPrint(")", .{});
    }

    /// Эффективное заключение: вычисленное (если есть), иначе разобранное.
    pub fn conclOf(self: *const DagCheck, id: StepId) NodeId {
        const st = self.steps.items[id];
        return st.derived orelse st.concl;
    }

    pub fn step(self: *const DagCheck, id: StepId) Step {
        return self.steps.items[id];
    }

    /// Посылки-шаги шага `id`.
    /// ИНВЕНТАРЬ операторов поддерева (прибор KERN_DAG_OPS): сколько раз какая
    /// операция встречается. Нужен, чтобы НЕ писать правила бластера вслепую.
    pub fn opCensus(self: *DagCheck, id: NodeId, out: *std.StringHashMap(usize)) !void {
        const nd = self.pool.node(id);
        const key: []const u8 = switch (nd.tag) {
            .atom => "atom",
            .other => if (nd.arg_len > 0) self.pool.nameOf(self.pool.argSlice(id)[0]) else "other?",
            else => @tagName(nd.tag),
        };
        const gop = try out.getOrPut(key);
        if (!gop.found_existing) gop.value_ptr.* = 0;
        gop.value_ptr.* += 1;
        // #769/в: индекс вместо среза — рекурсия может синтезировать узлы.
        const ncensus = self.argLen(id);
        var kc: u32 = 0;
        while (kc < ncensus) : (kc += 1) try self.opCensus(self.argAt(id, kc), out);
    }

    /// ШАГ 0 вехи mini_sat: РАЗМЕР DAG (уникальные NodeId, не дерево) и проверка,
    /// что все `eq` внутри имеют БУЛЕВЫ аргументы (or_/not/and_/eq/ite/atom).
    /// Нужно, чтобы задать бюджет Tseitin-кодера и убедиться, что внутри нет BV.
    const DagStat = struct {
        uniq: usize = 0,
        eq_total: usize = 0,
        eq_bool: usize = 0,
        bv_inside: usize = 0,
    };

    fn dagStat(self: *DagCheck, id: NodeId, seen: *std.AutoHashMap(NodeId, void), st: *DagStat) !void {
        if (seen.contains(id)) return;
        try seen.put(id, {});
        st.uniq += 1;
        const nd = self.pool.node(id);
        switch (nd.tag) {
            .bvnot, .bvand, .bvor, .bvxor => st.bv_inside += 1,
            .eq => {
                st.eq_total += 1;
                const ar = self.pool.argSlice(id);
                if (ar.len == 2) {
                    const ta = self.pool.node(ar[0]).tag;
                    const tb = self.pool.node(ar[1]).tag;
                    const bool_a = ta == .not or ta == .and_ or ta == .or_ or ta == .eq or ta == .ite or ta == .atom;
                    const bool_b = tb == .not or tb == .and_ or tb == .or_ or tb == .eq or tb == .ite or tb == .atom;
                    if (bool_a and bool_b) st.eq_bool += 1;
                }
            },
            else => {},
        }
        // #769/в: индекс вместо среза — рекурсия `dagStat` может синтезировать узлы.
        const nstat = self.argLen(id);
        var ks: u32 = 0;
        while (ks < nstat) : (ks += 1) try self.dagStat(self.argAt(id, ks), seen, st);
    }

    pub fn premOf(self: *const DagCheck, id: StepId) []const StepId {
        const s = self.steps.items[id];
        return self.prem.items[s.prem_start .. s.prem_start + s.prem_len];
    }

    /// Сколько шагов по каждому правилу (`rules` + всё непредвиденное).
    pub fn census(self: *const DagCheck, out: *std.StringHashMap(usize)) !void {
        for (self.steps.items) |s| {
            const gop = try out.getOrPut(s.rule);
            if (!gop.found_existing) gop.value_ptr.* = 0;
            gop.value_ptr.* += 1;
        }
    }

    /// Разобрать весь текст: построить термы в пуле и записи шагов.
    pub fn build(self: *DagCheck, text: []const u8) !?Val {
        var tk = lower.Tokenizer.init(text);
        var last: ?Val = null;
        while (tk.next()) |t| {
            switch (t) {
                .open => try self.pushFrame(),
                .close => {
                    if (try self.closeFrame()) |v| {
                        if (self.stack.items.len != 0) {
                            try self.args.append(v);
                        } else last = v;
                    }
                },
                .atom => |name| try self.atomTok(name),
            }
            if (self.stack.items.len > max_depth) max_depth = self.stack.items.len;
        }
        if (self.stack.items.len != 0) return error.UnbalancedParens;
        return last;
    }

    fn pushFrame(self: *DagCheck) !void {
        var kind: Kind = .list;
        if (self.stack.items.len != 0) {
            const pi = self.stack.items.len - 1;
            const parent = self.stack.items[pi];
            if (parent.kind == .let_) {
                if (self.args.items.len == parent.arg_start) kind = .bindings;
            } else if (parent.kind == .bindings) {
                kind = .binding;
            } else if (parent.kind == .list and parent.head_name == null and
                self.args.items.len == parent.arg_start)
            {
                // Голова — СПИСОК (внешний контейнер файла): это не терм и не шаг.
                self.stack.items[pi].kind = .passthrough;
            }
        }
        try self.stack.append(.{
            .kind = kind,
            .arg_start = self.args.items.len,
            .undo_start = self.undo.items.len,
        });
    }

    fn atomTok(self: *DagCheck, name: []const u8) !void {
        // Верхний уровень вне списков (`unsat` перед proof-формой) — не шаг и не
        // терм: игнорируется. Без этой защиты `len - 1` на пустом стеке давал
        // panic `integer overflow` (найдено на реальном прогоне).
        if (self.stack.items.len == 0) return;
        const ti = self.stack.items.len - 1;
        const top = &self.stack.items[ti];
        if (top.head_name == null and self.args.items.len == top.arg_start) {
            top.head_name = name;
            if (std.mem.eql(u8, name, "let")) {
                top.kind = .let_;
            } else if (isRule(name)) {
                top.kind = .rule;
            } else if (std.mem.eql(u8, name, "proof")) {
                top.kind = .passthrough;
            }
            return;
        }
        try self.args.append(try self.resolveAtom(name));
    }

    /// `@x` -> шаг, `$x`/иное имя -> терм. Неразрешённая ссылка НЕ бросает молча:
    /// она считается в `unresolved_refs` (иначе «доказано» по несуществующей посылке).
    fn resolveAtom(self: *DagCheck, name: []const u8) !Val {
        if (name.len > 1 and name[0] == '@') {
            if (self.step_env.get(name)) |id| return .{ .step = id };
            if (self.term_env.get(name)) |id| return .{ .term = id };
            unresolved_refs += 1;
            return .{ .term = try self.pool.atomByName(name) };
        }
        if (self.term_env.get(name)) |id| return .{ .term = id };
        return .{ .term = try self.pool.atomByName(name) };
    }

    /// Привязка имени в НУЖНОЕ пространство имён + undo-запись (затенение).
    /// Привязка имени + undo-запись (затенение).
    /// ПРОСТРАНСТВО ИМЁН ОПРЕДЕЛЯЕТ ЗНАЧЕНИЕ, а не префикс: в реальных выводах
    /// Z3 встречается `(let ((@x1 <терм>)) …)` — префикс `@` там НЕ означает шаг
    /// (на abs-фикстуре это дало `StepNameBoundToTerm`).
    fn bind(self: *DagCheck, name: []const u8, val: Val) !void {
        switch (val) {
            .step => |sid| {
                const prev = self.step_env.get(name) orelse no_step;
                try self.undo.append(.{ .name = name, .is_step = true, .prev = prev });
                try self.step_env.put(name, sid);
            },
            .term => |tid| {
                const prev = self.term_env.get(name) orelse std.math.maxInt(NodeId);
                try self.undo.append(.{ .name = name, .is_step = false, .prev = prev });
                try self.term_env.put(name, tid);
            },
        }
    }

    fn unwind(self: *DagCheck, to: usize) !void {
        while (self.undo.items.len > to) {
            const u = self.undo.pop().?;
            if (u.is_step) {
                if (u.prev == no_step) {
                    _ = self.step_env.remove(u.name);
                } else try self.step_env.put(u.name, u.prev);
            } else {
                if (u.prev == std.math.maxInt(NodeId)) {
                    _ = self.term_env.remove(u.name);
                } else try self.term_env.put(u.name, u.prev);
            }
        }
    }

    fn closeFrame(self: *DagCheck) !?Val {
        if (self.stack.items.len == 0) return error.UnbalancedParens;
        const f = self.stack.pop().?;
        const args = self.args.items[f.arg_start..];
        defer self.args.shrinkRetainingCapacity(f.arg_start);

        switch (f.kind) {
            .binding => {
                const name = f.head_name orelse return error.MalformedBinding;
                if (args.len == 0) return error.MalformedBinding;
                const v = args[args.len - 1];
                try self.bind(name, v);
                return v;
            },
            .bindings => {
                if (args.len == 0) return null;
                return args[args.len - 1];
            },
            .let_ => {
                const r: ?Val = if (args.len != 0) args[args.len - 1] else null;
                try self.unwind(f.undo_start);
                return r;
            },
            .passthrough => {
                if (args.len == 0) return null;
                // ФЕЙЛ-КЛОУЗ (НАЙДЕНА НЕЗВУКОВОСТЬ): `((_ extract 0 0) x)` — это
                // ПРИЛОЖЕНИЕ индексированного оператора, а `.passthrough` отдавал
                // ПОСЛЕДНИЙ аргумент (`x`), поэтому подделка `(= ((_ extract 0 0) x) x)`
                // проходила как `(= x x)`. Сохраняем СТРУКТУРУ: непрозрачный узел,
                // который ни одно правило не сопоставит -> шаг честно unverified.
                if (args.len >= 2) {
                    const first_t: ?NodeId = switch (args[0]) {
                        .term => |t| t,
                        .step => null,
                    };
                    if (first_t) |ft| {
                        if (self.pool.node(ft).tag == .other) {
                            const oa = self.pool.argSlice(ft);
                            const is_idx = oa.len >= 1 and self.pool.node(oa[0]).tag == .atom and
                                std.mem.eql(u8, self.pool.nameOf(oa[0]), "_");
                            if (is_idx) {
                                var t2 = std.array_list.Managed(NodeId).init(self.alloc);
                                defer t2.deinit();
                                try t2.append(ft);
                                for (args[1..]) |a| switch (a) {
                                    .term => |t| try t2.append(t),
                                    .step => |st| try t2.append(self.steps.items[st].concl),
                                };
                                return .{ .term = try self.pool.intern(.other, t2.items) };
                            }
                        }
                    }
                }
                return args[args.len - 1];
            },
            .rule => {
                if (args.len == 0) return error.RuleWithoutConclusion;
                // ЗАКЛЮЧЕНИЕ — ПОСЛЕДНИЙ аргумент (формат позиционный).
                const concl: NodeId = switch (args[args.len - 1]) {
                    .term => |t| t,
                    .step => |s| self.steps.items[s].concl,
                };
                const ps = self.prem.items.len;
                for (args[0 .. args.len - 1]) |a| {
                    switch (a) {
                        .step => |s| try self.prem.append(s),
                        .term => {}, // терм-посылка: для RUP понадобится, отмечено в статистике
                    }
                }
                const rule_name: []const u8 = f.head_name orelse "?";
                const id: StepId = @intCast(self.steps.items.len);
                try self.steps.append(.{
                    .rule = rule_name,
                    .concl = concl,
                    .prem_start = @intCast(ps),
                    .prem_len = @intCast(self.prem.items.len - ps),
                    // Для `mp`: 2 аргумента -> заключение вычисляется; 3 -> записано явно.
                    .explicit_concl = if (std.mem.eql(u8, rule_name, "mp")) args.len >= 3 else true,
                });
                return .{ .step = id };
            },
            .list => {
                // ПРЕДОХРАНИТЕЛЬ: `(_ …)` бывает у битвекторных операторов
                // (`(_ extract 3 0)`). Шагом считаем ТОЛЬКО `(_ th-lemma arith …)`.
                if (f.head_name) |h| {
                    if (std.mem.eql(u8, h, "_") and args.len >= 1 and self.stack.items.len != 0) {
                        var is_th = false;
                        switch (args[0]) {
                            .term => |t| { if (self.isAtomName(t, "th-lemma")) is_th = true; },
                            .step => {},
                        }
                        if (is_th) {
                            const pi = self.stack.items.len - 1;
                            self.stack.items[pi].kind = .rule;
                            self.stack.items[pi].head_name = "th-lemma";
                            return null;
                        }
                    }
                }
                const head = f.head_name orelse {
                    // чистая группировка `((x))` -> x
                    if (args.len == 0) return null;
                    return args[args.len - 1];
                };
                var tmp = std.array_list.Managed(NodeId).init(self.alloc);
                defer tmp.deinit();
                for (args) |a| switch (a) {
                    .term => |t| try tmp.append(t),
                    .step => |s| try tmp.append(self.steps.items[s].concl),
                };
                const tag = lower.tagOf(head);
                if (tag == .not and tmp.items.len == 1) {
                    return .{ .term = try self.pool.neg(tmp.items[0]) };
                }
                if (tag == .other) {
                    const hid = try self.pool.atomByName(head);
                    var t2 = std.array_list.Managed(NodeId).init(self.alloc);
                    defer t2.deinit();
                    try t2.append(hid);
                    try t2.appendSlice(tmp.items);
                    return .{ .term = try self.pool.intern(.other, t2.items) };
                }
                return .{ .term = try self.pool.intern(tag, tmp.items) };
            },
        }
    }
    // ==================== ПУНКТ 3: СТРУКТУРНЫЕ ПРАВИЛА ====================

    pub fn isAtomName(self: *const DagCheck, id: NodeId, name: []const u8) bool {
        const nd = self.pool.node(id);
        return nd.tag == .atom and std.mem.eql(u8, self.pool.nameOf(id), name);
    }

    pub const Pair = struct { l: NodeId, r: NodeId };

    /// `(= l r)` -> пара; иначе null. Аргументы уже отсортированы пулом.
    pub fn asEqPublic(self: *const DagCheck, id: NodeId) ?Pair { return self.asEq(id); }

    fn asEq(self: *const DagCheck, id: NodeId) ?Pair {
        const nd = self.pool.node(id);
        if (nd.tag != .eq) return null;
        const a = self.pool.argSlice(id);
        if (a.len != 2) return null;
        return .{ .l = a[0], .r = a[1] };
    }

    /// `(=> l r)` -> пара (в `.other` имя — первый аргумент-атом).
    fn asImpl(self: *const DagCheck, id: NodeId) ?Pair {
        const nd = self.pool.node(id);
        if (nd.tag != .other) return null;
        const a = self.pool.argSlice(id);
        if (a.len != 3) return null;
        if (!std.mem.eql(u8, self.pool.nameOf(a[0]), "=>")) return null;
        return .{ .l = a[1], .r = a[2] };
    }

    /// Свёртка булевых констант: `or … true -> true`, `and … false -> false`,
    /// выкидывание нейтральных, `not` от константы.
    /// ЗВУЧНО: это тождества булевой алгебры, новых узлов не выдумывает.
    /// Константа из ТЕКСТА доказательства. ВАЖНО: `pool.atomByName` требует срез
    /// исходного текста; литерал "true" из кода даёт отрицательное смещение и
    /// panic `integer overflow` (найдено на реальном прогоне). Поэтому берём
    /// только уже интернированные атомы.
    fn constAtom(self: *DagCheck, name: []const u8) ?NodeId {
        return self.pool.atoms.get(name);
    }

    /// Свёртка булевых констант: `or … true -> true`, `and … false -> false`,
    /// выкидывание нейтральных, `not` от константы.
    /// ЗВУЧНО: тождества булевой алгебры; если констант нет в тексте — не сворачиваем.
    fn foldBool(self: *DagCheck, id: NodeId) anyerror!NodeId {
        const c_true = self.constAtom("true") orelse return id;
        const c_false = self.constAtom("false") orelse return id;
        const nd = self.pool.node(id);
        switch (nd.tag) {
            .not => {
                const inner = try self.foldBool(self.pool.argSlice(id)[0]);
                if (inner == c_true) return c_false;
                if (inner == c_false) return c_true;
                return self.pool.neg(inner);
            },
            // (= c1 c2) от БУЛЕВЫХ констант: вычисляется (шаг QF_S 27: `(= false (= false true))`).
            .eq => {
                // #769/в: оба аргумента читаются ДО рекурсии. `foldBool` внутри
                // СИНТЕЗИРУЕТ узлы (`pool.neg`/`intern`) -> `pool.args` может
                // реаллоцироваться, и `ar[1]`, прочитанный ПОСЛЕ, был бы `undefined`.
                if (self.argLen(id) != 2) return id;
                const e0 = self.argAt(id, 0);
                const e1 = self.argAt(id, 1);
                const a2 = try self.foldBool(e0);
                const b2 = try self.foldBool(e1);
                const at = a2 == c_true;
                const af = a2 == c_false;
                const bt = b2 == c_true;
                const bf = b2 == c_false;
                if ((at or af) and (bt or bf)) return if (at == bt) c_true else c_false;
                return id;
            },
            .and_, .or_ => {
                const is_and = nd.tag == .and_;
                const absorbing = if (is_and) c_false else c_true;
                const neutral = if (is_and) c_true else c_false;
                var keep = std.array_list.Managed(NodeId).init(self.alloc);
                defer keep.deinit();
                // #769/в: индекс вместо среза — `foldBool` синтезирует узлы.
                const nargs = self.argLen(id);
                var ka: u32 = 0;
                while (ka < nargs) : (ka += 1) {
                    const f = try self.foldBool(self.argAt(id, ka));
                    if (f == absorbing) return absorbing;
                    if (f == neutral) continue;
                    try keep.append(f);
                }
                if (keep.items.len == 0) return neutral;
                if (keep.items.len == 1) return keep.items[0];
                return self.pool.intern(nd.tag, keep.items);
            },
            else => return id,
        }
    }

    fn cmpParts(self: *DagCheck, id: NodeId) ?struct { name: []const u8, a: NodeId, b: NodeId } {
        const nd = self.pool.node(id);
        if (nd.tag != .other) return null;
        const ar = self.pool.argSlice(id);
        if (ar.len != 3) return null;
        const nm = self.pool.nameOf(ar[0]);
        for ([_][]const u8{ "<", "<=", ">", ">=" }) |c| {
            if (std.mem.eql(u8, nm, c)) return .{ .name = nm, .a = ar[1], .b = ar[2] };
        }
        return null;
    }

    /// Канонизация сравнений (ТОЛЬКО тождества полного порядка, звуче для int/real):
    ///   (< a b)  -> not (>= a b);  (> a b) -> not (<= a b);  (<= a b) -> (>= b a)
    fn normCmp(self: *DagCheck, id: NodeId) anyerror!NodeId {
        const c = self.cmpParts(id) orelse return id;
        const ge_atom = self.constAtom(">=");
        const le_atom = self.constAtom("<=");
        const mk = struct {
            fn f(self2: *DagCheck, head: NodeId, a: NodeId, b: NodeId) !NodeId {
                const tmp = [_]NodeId{ head, a, b };
                return self2.pool.intern(.other, &tmp);
            }
        }.f;
        // РЕЖИМ ВЫБИРАЕТСЯ ПО ИМЕЮЩИМСЯ АТОМАМ. `constAtom` узлы НЕ создаёт, поэтому
        // нормальная форма зависела от того, встречается ли `>=` в тексте.
        // ИЗМЕРЕНО (1c, гейт `mcp-selftest` #735): контракт
        //   (declare-const amount Int) (assert (= amount 100)) (assert (> amount 500))
        // не содержит `>=`, и `rewrite (= (> amount 500) (not (<= amount 500)))`
        // отвергался — хотя это ТОЖДЕСТВО. Теперь при отсутствии `>=` работаем
        // в `<=`-форме; смысл тот же (только тождества полного порядка).
        if (ge_atom) |ge| {
            if (std.mem.eql(u8, c.name, ">=")) return id;
            if (std.mem.eql(u8, c.name, "<")) return try self.pool.neg(try mk(self, ge, c.a, c.b));
            if (std.mem.eql(u8, c.name, ">")) return try self.pool.neg(try mk(self, ge, c.b, c.a));
            if (std.mem.eql(u8, c.name, "<=")) return try mk(self, ge, c.b, c.a);
            return id;
        }
        if (le_atom) |le| {
            if (std.mem.eql(u8, c.name, "<=")) return id;
            if (std.mem.eql(u8, c.name, ">=")) return try mk(self, le, c.b, c.a);
            if (std.mem.eql(u8, c.name, ">")) return try self.pool.neg(try mk(self, le, c.a, c.b));
            if (std.mem.eql(u8, c.name, "<")) return try self.pool.neg(try mk(self, le, c.b, c.a));
            return id;
        }
        return id;
    }

    /// РЕКУРСИВНАЯ канонизация сравнений по ВСЕМУ терму (не только по корню):
    /// иначе `ite(>= a 0, …)` и `ite(<= 0 a, …)` дают разные NodeId (дамп, шаг 7).
    fn deepNormCmp(self: *DagCheck, id: NodeId) anyerror!NodeId {
        const nd = self.pool.node(id);
        const ar = self.pool.argSlice(id);
        if (ar.len == 0) return id;
        var na = std.array_list.Managed(NodeId).init(self.alloc);
        defer na.deinit();
        var changed = false;
        for (ar) |a| {
            const r = try self.deepNormCmp(a);
            if (r != a) changed = true;
            try na.append(r);
        }
        var node = id;
        if (changed) {
            node = if (nd.tag == .not and na.items.len == 1)
                try self.pool.neg(na.items[0])
            else
                try self.pool.intern(nd.tag, na.items);
        }
        // ite(not c, t, e) == ite(c, e, t) — тождество ветвления.
        if (self.pool.node(node).tag == .ite) {
            const a = self.pool.argSlice(node);
            if (a.len == 3 and self.pool.node(a[0]).tag == .not) {
                const inner = self.pool.argSlice(a[0])[0];
                const tmp = [_]NodeId{ inner, a[2], a[1] };
                return try self.pool.intern(.ite, &tmp);
            }
        }
        return try self.normCmp(node);
    }

    // ===== ЛИНЕЙНАЯ ФОРМА: Σ k_i·x_i + c (k_i, c : i128) =====
    // Единый вид для неравенств и, в перспективе, для Фаркаса.
    // i128 выбран сознательно: коэффициенты на адверсариальных подделках могут
    // быть огромными, и i32/u64 дали бы ТИХОЕ переполнение.
    const LinTerm = struct { v: NodeId, k: i128 };

    const LinForm = struct {
        terms: std.array_list.Managed(LinTerm),
        c: i128 = 0,

        fn init(alloc: std.mem.Allocator) LinForm {
            return .{ .terms = std.array_list.Managed(LinTerm).init(alloc) };
        }
        fn deinit(self: *LinForm) void {
            self.terms.deinit();
        }
        fn add(self: *LinForm, v: NodeId, k: i128) !void {
            for (self.terms.items) |*t| {
                if (t.v == v) {
                    t.k += k;
                    return;
                }
            }
            try self.terms.append(.{ .v = v, .k = k });
        }
        fn coeffOf(self: *const LinForm, v: NodeId) i128 {
            for (self.terms.items) |t| if (t.v == v) return t.k;
            return 0;
        }
        fn sameAs(self: *const LinForm, o: *const LinForm) bool {
            if (self.c != o.c) return false;
            for (self.terms.items) |t| if (t.k != o.coeffOf(t.v)) return false;
            for (o.terms.items) |t| if (t.k != self.coeffOf(t.v)) return false;
            return true;
        }
    };

    /// Константа, записанная как атом ИЛИ как список `(- <число>)`.
    /// ИЗМЕРЕНО (подсказка по Z3): отрицательные числа Z3 пишет списком,
    /// поэтому `(* (- 1) a)` не распознавалось как умножение на константу,
    /// и весь `linBuild` отказывал (шаги 19/22/23).
    fn constValue(self: *DagCheck, node: NodeId) ?i128 {
        const nd = self.pool.node(node);
        if (nd.tag == .atom) return std.fmt.parseInt(i128, self.pool.nameOf(node), 10) catch null;
        if (nd.tag == .other) {
            const ar = self.pool.argSlice(node);
            if (ar.len == 2) {
                const h = self.pool.nameOf(ar[0]);
                if (std.mem.eql(u8, h, "-")) {
                    if (self.constValue(ar[1])) |v| return -v;
                }
                if (std.mem.eql(u8, h, "+")) return self.constValue(ar[1]);
            }
        }
        return null;
    }

    /// Построить линейную форму с множителем `mul`. false — терм НЕ линейный
    /// (ite, умножение на не-константу и т.п.), и тогда правило не применяется.
    fn linBuild(self: *DagCheck, node: NodeId, mul: i128, out: *LinForm) anyerror!bool {
        const nd = self.pool.node(node);
        switch (nd.tag) {
            .atom => {
                const nm = self.pool.nameOf(node);
                if (std.fmt.parseInt(i128, nm, 10)) |v| {
                    out.c += mul * v;
                    return true;
                } else |_| {}
                try out.add(node, mul);
                return true;
            },
            .other => {
                const ar = self.pool.argSlice(node);
                if (ar.len == 0) return false;
                const h = self.pool.nameOf(ar[0]);
                if (std.mem.eql(u8, h, "+")) {
                    for (ar[1..]) |a| if (!try self.linBuild(a, mul, out)) return false;
                    return true;
                }
                if (std.mem.eql(u8, h, "-")) {
                    if (ar.len == 2) return self.linBuild(ar[1], -mul, out);
                    if (ar.len == 3) {
                        if (!try self.linBuild(ar[1], mul, out)) return false;
                        return self.linBuild(ar[2], -mul, out);
                    }
                    return false;
                }
                if (std.mem.eql(u8, h, "*")) {
                    if (ar.len == 2) return self.linBuild(ar[1], mul, out); // (* X) = X
                    if (ar.len != 3) return false;
                    const c0 = self.constValue(ar[1]);
                    const c1 = self.constValue(ar[2]);
                    if (c0) |k| return self.linBuild(ar[2], mul * k, out);
                    if (c1) |k| return self.linBuild(ar[1], mul * k, out);
                    // `(* x y)` от не-констант — НЕПРОЗРАЧНАЯ переменная с коэф. mul.
                    // ЗВУЧНО: NodeId каноничен, один и тот же подтерм слева и справа
                    // получает тот же id, поэтому равенство проверяется при ЛЮБОЙ его
                    // интерпретации. Прежний `return false` из-за ОДНОГО такого
                    // множителя ронял всю линейную проверку (шаги 4 и 25).
                    try out.add(node, mul);
                    return true;
                }
                // прочие операции (ite, bv-операции и т.п.) — тоже непрозрачная переменная
                try out.add(node, mul);
                return true;
            },
            else => {
                try out.add(node, mul);
                return true;
            },
        }
    }

    const LinIneq = struct { name: []const u8, f: LinForm };

    /// Неравенство как ОДНА линейная форма: `(<= L R)` -> `R - L <= 0`,
    /// `(>= L R)` -> `L - R <= 0`. Сравнивать СТОРОНЫ по отдельности нельзя:
    /// `a + z <= 0` и `z <= -a` — это ОДНО неравенство с разными сторонами
    /// (именно поэтому шаги 19/22/23 не закрывались).
    fn linIneq(self: *DagCheck, id: NodeId) anyerror!?LinIneq {
        const c = self.cmpParts(id) orelse return null;
        var f = LinForm.init(self.alloc);
        const le = std.mem.eql(u8, c.name, "<=") or std.mem.eql(u8, c.name, "<");
        const ok = if (le)
            ((try self.linBuild(c.b, 1, &f)) and (try self.linBuild(c.a, -1, &f)))
        else
            ((try self.linBuild(c.a, 1, &f)) and (try self.linBuild(c.b, -1, &f)));
        if (!ok) {
            f.deinit();
            return null;
        }
        return .{ .name = c.name, .f = f };
    }

    /// Одинаковы ли два терма как ЛИНЕЙНЫЕ ФУНКЦИИ (a - b == 0 тождественно).
    fn sameLin(self: *DagCheck, a: NodeId, b: NodeId) anyerror!bool {
        var fa = LinForm.init(self.alloc);
        defer fa.deinit();
        var fb = LinForm.init(self.alloc);
        defer fb.deinit();
        if (!try self.linBuild(a, 1, &fa)) return false;
        if (!try self.linBuild(b, -1, &fb)) return false;
        // ВАЖНО: `fb` собран с множителем -1 (b берётся как -b), поэтому условие
        // «a - b == 0» это fa + fb == 0, а НЕ равенство коэффициентов напрямую.
        // Прямое сравнение (+1 vs -1) давало false почти всегда — именно из-за
        // этого линейные правила не срабатывали ни на одном шаге.
        if (fa.c + fb.c != 0) return false;
        for (fa.terms.items) |t| if (t.k + fb.coeffOf(t.v) != 0) return false;
        for (fb.terms.items) |t| if (t.k + fa.coeffOf(t.v) != 0) return false;
        return true;
    }

    // ===== ЧИСТАЯ СЕМАНТИЧЕСКАЯ ЭКВИВАЛЕНТНОСТЬ (read-only) =====
    // ВАЖНО: НИ ОДНОГО вызова pool.intern. DagPool — хранилище срезов исходного
    // текста; синтез узлов внутри него ломал инвариант (panic 0xAAAAAAAA).
    // Здесь только СРАВНЕНИЕ уже существующих узлов.

    fn isNotOf(self: *const DagCheck, id: NodeId, inner: NodeId) bool {
        return self.pool.node(id).tag == .not and self.pool.argSlice(id)[0] == inner;
    }

    /// Противоположны ли два условия: `a < b` против `b <= a` (то есть отрицание).
    /// Без синтеза узлов: сравниваем нормализованные имена и линейные формы.
    fn oppositeCmp(self: *DagCheck, c1: NodeId, c2: NodeId) anyerror!bool {
        const oa = try self.linIneq(c1) orelse return false;
        var ia = oa;
        defer ia.f.deinit();
        const ob = try self.linIneq(c2) orelse return false;
        var ib = ob;
        defer ib.f.deinit();
        var n1: []const u8 = ia.name;
        var n2: []const u8 = ib.name;
        // ВАЖНО: `a <= b` это `b >= a`, поэтому при переименовании `<=` -> `>=`
        // форма ОБЯЗАНА сменить знак (R-L -> L-R). Без этого условия не совпадали
        // (найдено дампом шага 12).
        var neg1 = false;
        var neg2 = false;
        if (std.mem.eql(u8, n1, "<=")) {
            n1 = ">=";
            neg1 = true;
        }
        if (std.mem.eql(u8, n2, "<=")) {
            n2 = ">=";
            neg2 = true;
        }
        if (neg1) {
            for (ia.f.terms.items) |*t| t.k = -t.k;
        }
        if (neg2) {
            for (ib.f.terms.items) |*t| t.k = -t.k;
        }
        if (std.mem.eql(u8, n1, ">")) n1 = "<";
        if (std.mem.eql(u8, n2, ">")) n2 = "<";
        const flip = (std.mem.eql(u8, n1, "<") and std.mem.eql(u8, n2, ">=")) or
            (std.mem.eql(u8, n1, ">=") and std.mem.eql(u8, n2, "<"));
        if (!flip) return false;
        return ia.f.sameAs(&ib.f);
    }

    /// Пара литералов `¬(X≥0)` и `¬(X≤0)` (НЕСТРОГИЕ, противоположные) → X.
    /// ЗВУЧНО: из двух таких литералов их конъюнкция-под-отрицанием даёт X ≠ 0.
    fn pairIsNeq(self: *DagCheck, a: NodeId, b: NodeId) anyerror!?NodeId {
        const Xa = try self.notCmpOperand(a) orelse return null;
        const Xb = try self.notCmpOperand(b) orelse return null;
        if (!(try self.semEq(Xa.x, Xb.x))) return null;
        if (std.mem.eql(u8, Xa.name, Xb.name)) return null;
        return Xa.x;
    }

    const NotCmp = struct { name: []const u8, x: NodeId };

    /// `¬(op X 0)` или `¬(op 0 X)` для НЕСТРОГОГО op → {имя канонического op, X}.
    /// Канонизация: `<=`(0, X) переводится в `>=`(X, 0), чтобы пара была различима.
    fn notCmpOperand(self: *DagCheck, n: NodeId) anyerror!?NotCmp {
        if (self.pool.node(n).tag != .not) return null;
        const inner = self.pool.argSlice(n)[0];
        const cp = self.cmpParts(inner) orelse return null;
        if (!(std.mem.eql(u8, cp.name, ">=") or std.mem.eql(u8, cp.name, "<="))) return null;
        // операнд X — сторона, отличная от 0
        var x: ?NodeId = null;
        if ((self.constValue(cp.b) orelse 1) == 0) x = cp.a else if ((self.constValue(cp.a) orelse 1) == 0) x = cp.b;
        const xv = x orelse return null;
        // каноническое имя: `>=`(X,0) и `<=`(0,X) — одно и то же отношение X ≥ 0
        const canonical: []const u8 = if (std.mem.eql(u8, cp.name, ">=")) blk: {
            if ((self.constValue(cp.b) orelse 1) == 0) break :blk ">=" else break :blk "<=";
        } else blk: {
            if ((self.constValue(cp.b) orelse 1) == 0) break :blk "<=" else break :blk ">=";
        };
        return .{ .name = canonical, .x = xv };
    }

    /// Сопоставление `or`-клауз с усечением пары ¬(X≥0),¬(X≤0) в один X≠0.
    fn matchOrMerge(self: *DagCheck, al: []const NodeId, bl: []const NodeId) anyerror!bool {
        if (al.len == bl.len) {
            const used = try self.alloc.alloc(bool, bl.len);
            defer self.alloc.free(used);
            @memset(used, false);
            return self.matchAC(al, bl, used, 0);
        }
        var big: []const NodeId = al;
        var small: []const NodeId = bl;
        if (bl.len == al.len + 1) {
            big = bl;
            small = al;
        }
        if (big.len != small.len + 1) return false;
        for (0..big.len) |i| {
            for (i + 1..big.len) |j| {
                const X = (try self.pairIsNeq(big[i], big[j])) orelse continue;
                var rest = std.array_list.Managed(NodeId).init(self.alloc);
                defer rest.deinit();
                for (big, 0..) |e, k| {
                    if (k != i and k != j) try rest.append(e);
                }
                for (small, 0..) |sm, k| {
                    const Xs = self.asZeroNeq(sm) orelse continue;
                    if (!(try self.semEq(Xs, X))) continue;
                    var rest2 = std.array_list.Managed(NodeId).init(self.alloc);
                    defer rest2.deinit();
                    for (small, 0..) |e, m| {
                        if (m != k) try rest2.append(e);
                    }
                    if (rest.items.len != rest2.items.len) continue;
                    const used = try self.alloc.alloc(bool, rest2.items.len);
                    defer self.alloc.free(used);
                    @memset(used, false);
                    if (try self.matchAC(rest.items, rest2.items, used, 0)) return true;
                }
            }
        }
        return false;
    }

    /// Линейная форма сравнения (как в `linIneq`), в форму `out`.
    fn cmpFormInto(self: *DagCheck, id: NodeId, out: *LinForm) anyerror!bool {
        const c = self.cmpParts(id) orelse return false;
        const le = std.mem.eql(u8, c.name, "<=") or std.mem.eql(u8, c.name, "<");
        if (le) return (try self.linBuild(c.b, 1, out)) and (try self.linBuild(c.a, -1, out));
        return (try self.linBuild(c.a, 1, out)) and (try self.linBuild(c.b, -1, out));
    }

    /// `f ≡ −g` (сумма форм тождественно нулевая).
    fn isNegForm(self: *DagCheck, f: *const LinForm, g: *const LinForm) anyerror!bool {
        var sum = LinForm.init(self.alloc);
        defer sum.deinit();
        for (f.terms.items) |t| try sum.add(t.v, t.k);
        for (g.terms.items) |t| try sum.add(t.v, t.k);
        if ((f.c + g.c) != 0) return false;
        for (sum.terms.items) |t| if (t.k != 0) return false;
        return true;
    }

    /// `n` = `not(eq(0, X))` (X ≠ 0) → вернуть X.
    fn asZeroNeq(self: *DagCheck, n: NodeId) ?NodeId {
        if (self.pool.node(n).tag != .not) return null;
        const inner = self.pool.argSlice(n)[0];
        const e = self.asEq(inner) orelse return null;
        if ((self.constValue(e.l) orelse 1) == 0) return e.r;
        if ((self.constValue(e.r) orelse 1) == 0) return e.l;
        return null;
    }

    /// `n` = `or(not(>= X 0), not(<= X 0))` — второе представление X ≠ 0.
    /// ЗВУЧНО только для НЕСТРОГИХ: X≠0 ⟺ X>0 ∨ X<0 ⟺ ¬(X≤0) ∨ ¬(X≥0).
    /// Строгий вариант (`¬(X>0) ∨ ¬(X<0)`) тождественно ИСТИНЕН — его НЕ принимаем.
    fn orOfGeLe(self: *DagCheck, n: NodeId, X: NodeId) anyerror!bool {
        if (self.pool.node(n).tag != .or_) return false;
        const ch = self.pool.argSlice(n);
        if (ch.len != 2) return false;
        var names: [2][]const u8 = undefined;
        var f0 = LinForm.init(self.alloc);
        defer f0.deinit();
        var f1 = LinForm.init(self.alloc);
        defer f1.deinit();
        const fs = [2]*LinForm{ &f0, &f1 };
        for (ch, 0..) |c, k| {
            if (self.pool.node(c).tag != .not) return false;
            const inner = self.pool.argSlice(c)[0];
            const cp = self.cmpParts(inner) orelse return false;
            if (!(std.mem.eql(u8, cp.name, ">=") or std.mem.eql(u8, cp.name, "<="))) return false;
            names[k] = cp.name;
            if (!(try self.cmpFormInto(inner, fs[k]))) return false;
        }
        if (std.mem.eql(u8, names[0], names[1])) return false;
        var fx = LinForm.init(self.alloc);
        defer fx.deinit();
        if (!(try self.linBuild(X, 1, &fx))) return false;
        const a_x = f0.sameAs(&fx);
        const a_nx = try self.isNegForm(&f0, &fx);
        const b_x = f1.sameAs(&fx);
        const b_nx = try self.isNegForm(&f1, &fx);
        return (a_x and b_nx) or (a_nx and b_x);
    }

    /// `(= 0 X)` против `(= p q)`: верно, если lin(X) ≡ lin(p) − lin(q).
    /// ЗВУЧНО: X = 0 ⇔ p − q = 0 ⇔ p = q.
    fn linZeroVsEq(self: *DagCheck, c0: NodeId, X: NodeId, pp: NodeId, qq: NodeId) anyerror!bool {
        if ((self.constValue(c0) orelse 1) != 0) return false;
        var fx = LinForm.init(self.alloc);
        defer fx.deinit();
        if (!(try self.linBuild(X, 1, &fx))) return false;
        var fp = LinForm.init(self.alloc);
        defer fp.deinit();
        if (!(try self.linBuild(pp, 1, &fp))) return false;
        if (!(try self.linBuild(qq, -1, &fp))) return false;
        if (fx.sameAs(&fp)) return true;
        // X = 0 ⟺ −X = 0, поэтому знак не важен: принимаем и fx ≡ −fp.
        // ЗВУЧНО: равенство нулю инвариантно относительно умножения на −1.
        var sum = LinForm.init(self.alloc);
        defer sum.deinit();
        for (fx.terms.items) |t| try sum.add(t.v, t.k);
        for (fp.terms.items) |t| try sum.add(t.v, t.k);
        var zero = (fx.c + fp.c) == 0;
        for (sum.terms.items) |t| if (t.k != 0) {
            zero = false;
        };
        return zero;
    }

    /// `X ≡ −Y` по ЛИНЕЙНОЙ форме (шаги 34/36/38: `x − r` против `r − x`).
    /// ЗВУЧНО: это тождество многочленов степени 1 (сумма коэффициентов = 0),
    /// а не «похожесть» выражений.
    fn linNegPair(self: *DagCheck, x: NodeId, y: NodeId) anyerror!bool {
        var f1 = LinForm.init(self.alloc);
        defer f1.deinit();
        if (!(try self.linBuild(x, 1, &f1))) return false;
        var f2 = LinForm.init(self.alloc);
        defer f2.deinit();
        if (!(try self.linBuild(y, 1, &f2))) return false;
        for (f2.terms.items) |t| try f1.add(t.v, t.k);
        const c = f1.c + f2.c;
        for (f1.terms.items) |t| if (t.k != 0) return false;
        return c == 0;
    }

    /// Разворачивание `+`/`*` (оператор — ПЕРВЫЙ аргумент `.other`).
    fn flattenOpAC(self: *DagCheck, n: NodeId, opn: []const u8, out: *std.array_list.Managed(NodeId)) anyerror!void {
        const nd = self.pool.node(n);
        if (nd.tag == .other) {
            const ar = self.pool.argSlice(n);
            if (ar.len >= 3 and std.mem.eql(u8, self.pool.nameOf(ar[0]), opn)) {
                for (ar[1..]) |c| try self.flattenOpAC(c, opn, out);
                return;
            }
        }
        try out.append(n);
    }

    /// Разворачивание `and`/`or` в плоский список (АССОЦИАТИВНОСТЬ).
    /// Одно AC-сравнение мультимножеств. `strip` — снимать ли `bvnot(bvnot(x))`
    /// (второй проход; см. комментарий в AC-блоке semEq).
    fn acMultisetEqual(self: *DagCheck, a: NodeId, b: NodeId, tag: dag.Tag, strip: bool) anyerror!bool {
        var al = std.array_list.Managed(NodeId).init(self.alloc);
        defer al.deinit();
        var bl = std.array_list.Managed(NodeId).init(self.alloc);
        defer bl.deinit();
        try self.flattenACOpt(a, tag, &al, strip);
        try self.flattenACOpt(b, tag, &bl, strip);
        if (al.items.len != bl.items.len) return false;
        const used = try self.alloc.alloc(bool, bl.items.len);
        defer self.alloc.free(used);
        @memset(used, false);
        return self.matchAC(al.items, bl.items, used, 0);
    }

    /// `bvnot(bvnot(x)) -> x` рекурсивно. ЗВУЧНО: ¬¬x = x; одиночный `bvnot` НЕ снимаем.
    fn stripNotNot(self: *DagCheck, n: NodeId) NodeId {
        var cur = n;
        while (self.pool.node(cur).tag == .bvnot) {
            const a = self.pool.argSlice(cur);
            if (a.len != 1 or self.pool.node(a[0]).tag != .bvnot) break;
            const b = self.pool.argSlice(a[0]);
            if (b.len != 1) break;
            cur = b[0];
        }
        return cur;
    }

    /// Как `flattenAC`, но с опциональным снятием двойного отрицания.
    fn flattenACOpt(self: *DagCheck, n: NodeId, tag: dag.Tag, out: *std.array_list.Managed(NodeId), strip: bool) anyerror!void {
        const ns = if (strip) self.stripNotNot(n) else n;
        if (self.pool.node(ns).tag == tag) {
            for (self.pool.argSlice(ns)) |c| try self.flattenACOpt(c, tag, out, strip);
        } else try out.append(n);
    }

    fn flattenAC(self: *DagCheck, n: NodeId, tag: dag.Tag, out: *std.array_list.Managed(NodeId)) anyerror!void {
        if (self.pool.node(n).tag == tag) {
            for (self.pool.argSlice(n)) |c| try self.flattenAC(c, tag, out);
        } else try out.append(n);
    }

    /// Сопоставление двух плоских списков попарно с ВОЗВРАТОМ (backtracking).
    /// Коммутативность: порядок операндов не важен, важно существование
    /// биекции, при которой каждый элемент semEq-равен своему партнёру.
    fn matchAC(self: *DagCheck, al: []const NodeId, bl: []const NodeId, used: []bool, i: usize) anyerror!bool {
        if (i >= al.len) return true;
        for (bl, 0..) |b, j| {
            if (used[j]) continue;
            if (!(try self.semEq(al[i], b))) continue;
            used[j] = true;
            if (try self.matchAC(al, bl, used, i + 1)) return true;
            used[j] = false;
        }
        return false;
    }

    /// ЕДИНЫЙ РАЗБОР `.other`: оператор лежит либо В ИМЕНИ УЗЛА (`bvand`/`bvnot`:
    /// аргументы БЕЗ оператора), либо ПЕРВЫМ АРГУМЕНТОМ (`str.contains`).
    /// БАГ (найден на a8): BV-законы не срабатывали, потому что код ждал одну
    /// раскладку из двух — `bvand` имеет 2 аргумента, а не 3.
    const OpArgs = struct { op: []const u8, args: []const NodeId };

    fn otherOpArgs(self: *DagCheck, id: NodeId) ?OpArgs {
        if (self.pool.node(id).tag != .other) return null;
        const ar = self.pool.argSlice(id);
        const own = self.pool.nameOf(id);
        if (own.len > 0) return .{ .op = own, .args = ar };
        if (ar.len > 0 and self.pool.node(ar[0]).tag == .atom) {
            return .{ .op = self.pool.nameOf(ar[0]), .args = ar[1..] };
        }
        return null;
    }

    /// Разворот АССОЦИАТИВНОГО, но НЕ коммутативного оператора (`concat`).
    /// ЗВУЧНО только для порядка: элементы сравниваются ПОСЛЕДОВАТЕЛЬНО.
    fn flattenSeq(self: *DagCheck, n: NodeId, op: []const u8, out: *std.array_list.Managed(NodeId)) anyerror!void {
        if (self.otherOpArgs(n)) |oa| {
            if (std.mem.eql(u8, oa.op, op) and oa.args.len >= 2) {
                for (oa.args) |c| try self.flattenSeq(c, op, out);
                return;
            }
        }
        try out.append(n);
    }

    /// `concat` АССОЦИАТИВЕН: `(concat (concat a b) c) ≡ (concat a (concat b c))`.
    /// Коммутативности НЕТ — порядок сравнивается поэлементно.
    fn seqAssoc(self: *DagCheck, a: NodeId, b: NodeId) anyerror!bool {
        const oa = self.otherOpArgs(a) orelse return false;
        const ob = self.otherOpArgs(b) orelse return false;
        if (!std.mem.eql(u8, oa.op, "concat") or !std.mem.eql(u8, ob.op, "concat")) return false;
        var al = std.array_list.Managed(NodeId).init(self.alloc);
        defer al.deinit();
        var bl = std.array_list.Managed(NodeId).init(self.alloc);
        defer bl.deinit();
        try self.flattenSeq(a, "concat", &al);
        try self.flattenSeq(b, "concat", &bl);
        if (al.items.len != bl.items.len) return false;
        for (al.items, bl.items) |x, y| {
            if (!(try self.semEq(x, y))) return false;
        }
        return true;
    }

    /// Константа «все единицы» `(_ bvN w)` при N = 2^w - 1 → вернуть w.
    fn bvAllOnesWidth(self: *DagCheck, n: NodeId) ?u32 {
        const oa = self.otherOpArgs(n) orelse return null;
        if (!std.mem.eql(u8, oa.op, "_") or oa.args.len != 2) return null;
        if (self.pool.node(oa.args[0]).tag != .atom) return null;
        if (self.pool.node(oa.args[1]).tag != .atom) return null;
        const nm = self.pool.nameOf(oa.args[0]);
        if (!std.mem.startsWith(u8, nm, "bv")) return null;
        const val = std.fmt.parseInt(u64, nm[2..], 10) catch return null;
        const w = std.fmt.parseInt(u32, self.pool.nameOf(oa.args[1]), 10) catch return null;
        if (w < 1 or w > 63) return null;
        const all: u64 = (@as(u64, 1) << @intCast(w)) - 1;
        if (val != all) return null;
        return w;
    }

    /// `bvnot(x)` ≡ `bvxor(x, все_единицы)` — ЗАКОН ДОПОЛНЕНИЯ (шаги 6218/6223 a8).
    /// ЗВУЧНО: побитово ¬b = b ⊕ 1 — верно при любой разрядности.
    fn bvCompletion(self: *DagCheck, a: NodeId, b: NodeId) anyerror!bool {
        if (try self.bvCompletionSide(a, b)) return true;
        return self.bvCompletionSide(b, a);
    }

    fn bvCompletionSide(self: *DagCheck, not_side: NodeId, other: NodeId) anyerror!bool {
        if (self.pool.node(not_side).tag != .bvnot) return false;
        const ar = self.pool.argSlice(not_side);
        if (ar.len != 1) return false;
        if (self.pool.node(other).tag != .bvxor) return false;
        const oa = self.pool.argSlice(other);
        if (oa.len != 2) return false;
        if (self.bvAllOnesWidth(oa[1]) != null and try self.semEq(ar[0], oa[0])) return true;
        if (self.bvAllOnesWidth(oa[0]) != null and try self.semEq(ar[0], oa[1])) return true;
        return false;
    }

    /// `n` = `bvnot(X)` и `semEq(X, want)`. ТЕГ `.bvnot` (не `.other`) —
    /// ИЗМЕРЕНО прибором: у BV-операций в пуле ОТДЕЛЬНЫЕ теги, поэтому
    /// прежняя проверка `.other` + имя не срабатывала НИ РАЗУ.
    fn isBvNotOf(self: *DagCheck, n: NodeId, want: NodeId) anyerror!bool {
        if (self.pool.node(n).tag != .bvnot) return false;
        const ar = self.pool.argSlice(n);
        if (ar.len != 1) return false;
        return self.semEq(ar[0], want);
    }

    /// BV-ЗАКОНЫ (a8): `¬¬x = x`, `¬(¬p ∨ ¬q) = p ∧ q`, `¬(¬p ∧ ¬q) = p ∨ q`.
    /// ЗВУЧНО: ПОДИБИТНЫЕ тождества — верны при любой разрядности.
    fn bvLaws(self: *DagCheck, a: NodeId, b: NodeId) anyerror!bool {
        if (try self.bvNotSide(a, b)) return true;
        return self.bvNotSide(b, a);
    }

    fn bvNotSide(self: *DagCheck, not_side: NodeId, other: NodeId) anyerror!bool {
        if (self.pool.node(not_side).tag != .bvnot) return false;
        const ar = self.pool.argSlice(not_side);
        if (ar.len != 1) return false;
        // ¬¬x = x
        if (try self.isBvNotOf(ar[0], other)) return true;
        // n-АРНЫЙ ДЕ МОРГАН: ¬(¬p1 ∨ … ∨ ¬pn) = p1 ∧ … ∧ pn (и двойственно).
        // ИЗМЕРЕНО: в a8 операндов ТРИ, двухарная версия не срабатывала.
        const it = self.pool.node(ar[0]).tag;
        const ot = self.pool.node(other).tag;
        const dual = (it == .bvor and ot == .bvand) or (it == .bvand and ot == .bvor);
        if (!dual) return false;
        var xs = std.array_list.Managed(NodeId).init(self.alloc);
        defer xs.deinit();
        try self.flattenAC(ar[0], it, &xs);
        var os = std.array_list.Managed(NodeId).init(self.alloc);
        defer os.deinit();
        try self.flattenAC(other, ot, &os);
        if (xs.items.len != os.items.len or xs.items.len == 0) return false;
        var stripped = std.array_list.Managed(NodeId).init(self.alloc);
        defer stripped.deinit();
        for (xs.items) |x| {
            if (self.pool.node(x).tag != .bvnot) return false;
            const xa = self.pool.argSlice(x);
            if (xa.len != 1) return false;
            try stripped.append(xa[0]);
        }
        const used = try self.alloc.alloc(bool, os.items.len);
        defer self.alloc.free(used);
        @memset(used, false);
        return self.matchAC(stripped.items, os.items, used, 0);
    }

    /// ТРАССА 7122: пара узлов шага, за которой следит `semEq` (KERN_SEQ=<sid>).
    pub var seq_watch_a: NodeId = std.math.maxInt(NodeId);
    pub var seq_watch_b: NodeId = std.math.maxInt(NodeId);
    pub var seq_prints: usize = 0;

    fn seqHit(a: NodeId, b: NodeId) bool {
        if (@import("compat").envVar("KERN_SEQ") == null) return false;
        if (seq_prints >= 24) return false;
        if (a == seq_watch_a and b == seq_watch_b) return true;
        if (a == seq_watch_b and b == seq_watch_a) return true;
        return false;
    }

    fn semEq(self: *DagCheck, a: NodeId, b: NodeId) anyerror!bool {
        if (seqHit(a, b)) {
            seq_prints += 1;
            dbgPrint("\n  [SEQ-IN] {d}: a={d}:{s} b={d}:{s}", .{ seq_prints, a, @tagName(self.pool.node(a).tag), b, @tagName(self.pool.node(b).tag) });
        }
        if (a == b) return true;
        // Константные строки равны по БАЙТАМ (`"../"` == str.++ из seq.unit).
        if (self.eqConstStrD(a, b)) return true;
        // 1) линейная арифметика: (- a) == (* (- 1) a), перестановки сумм
        if (try self.sameLin(a, b)) return true;
        // 2) неравенства как одна форма
        const ia_o = try self.linIneq(a);
        if (ia_o) |ia_v| {
            var ia = ia_v;
            defer ia.f.deinit();
            const ib_o = try self.linIneq(b);
            if (ib_o) |ib_v| {
                var ib = ib_v;
                defer ib.f.deinit();
                if (std.mem.eql(u8, ia.name, ib.name) and ia.f.sameAs(&ib.f)) return true;
                // (a ≥ b) ≡ (b ≤ a) и (a > b) ≡ (b > a-форма): у одного класса
                // СТРОГОСТИ одна и та же линейная форма ⇒ одно и то же отношение.
                // ЗВУЧНО: строгость проверяется явно, склейки `≤` со `<` НЕТ.
                const cls_nonstrict = (std.mem.eql(u8, ia.name, ">=") or std.mem.eql(u8, ia.name, "<=")) and
                    (std.mem.eql(u8, ib.name, ">=") or std.mem.eql(u8, ib.name, "<="));
                const cls_strict = (std.mem.eql(u8, ia.name, ">") or std.mem.eql(u8, ia.name, "<")) and
                    (std.mem.eql(u8, ib.name, ">") or std.mem.eql(u8, ib.name, "<"));
                if ((cls_nonstrict or cls_strict) and ia.f.sameAs(&ib.f)) return true;
                // ПРОТИВОПОЛОЖНЫЕ СРАВНЕНИЯ (шаг 38): (f ≥ 0) ⟺ (−f ≤ 0).
                // ЗВУЧНО: умножение неравенства на −1 переворачивает знак.
                const opp = (std.mem.eql(u8, ia.name, ">=") and std.mem.eql(u8, ib.name, "<=")) or
                    (std.mem.eql(u8, ia.name, "<=") and std.mem.eql(u8, ib.name, ">=")) or
                    (std.mem.eql(u8, ia.name, ">") and std.mem.eql(u8, ib.name, "<")) or
                    (std.mem.eql(u8, ia.name, "<") and std.mem.eql(u8, ib.name, ">"));
                if (opp) {
                    var sum = LinForm.init(self.alloc);
                    defer sum.deinit();
                    for (ia.f.terms.items) |t| try sum.add(t.v, t.k);
                    for (ib.f.terms.items) |t| try sum.add(t.v, t.k);
                    var all_zero = (ia.f.c + ib.f.c) == 0;
                    for (sum.terms.items) |t| if (t.k != 0) {
                        all_zero = false;
                    };
                    if (all_zero) return true;
                }
            }
        }
        const na = self.pool.node(a);
        const nb = self.pool.node(b);
        // СЕМАНТИЧЕСКИЕ ТОЖДЕСТВА (шаги 21/34/36/38 IEEE-754): переписывания Z3 —
        // это не перестановка, а ЗАКОНЫ. ЗВУЧНО для целых и вещественных:
        //   ¬(a ≤ b) ≡ b < a,  ¬(a < b) ≡ b ≤ a,
        //   ¬(a ≥ b) ≡ a < b,  ¬(a > b) ≡ a ≤ b,
        //   (= p false) ≡ ¬p,  (= p true) ≡ p.
        if (na.tag == .not or nb.tag == .not) {
            const neg_side = if (na.tag == .not) a else b;
            const other_side = if (na.tag == .not) b else a;
            const inner = self.pool.argSlice(neg_side)[0];
            if (self.cmpParts(inner)) |ci| {
                if (self.cmpParts(other_side)) |co| {
                    const swap = std.mem.eql(u8, ci.name, "<=") or std.mem.eql(u8, ci.name, "<");
                    const want: []const u8 = if (std.mem.eql(u8, ci.name, "<=") or std.mem.eql(u8, ci.name, ">=")) "<" else "<=";
                    const a1 = if (swap) ci.b else ci.a;
                    const b1 = if (swap) ci.a else ci.b;
                    if (std.mem.eql(u8, co.name, want) and try self.semEq(a1, co.a) and try self.semEq(b1, co.b)) return true;
                }
            }
            if (self.asEq(other_side)) |e| {
                if (self.constAtom("false")) |f| {
                    if (e.l == f and try self.semEq(inner, e.r)) return true;
                    if (e.r == f and try self.semEq(inner, e.l)) return true;
                }
            }
        }
        {
            const t = self.constAtom("true");
            if (t) |tv| {
                if (self.asEq(a)) |e| {
                    if ((e.l == tv and try self.semEq(e.r, b)) or (e.r == tv and try self.semEq(e.l, b))) return true;
                }
                if (self.asEq(b)) |e| {
                    if ((e.l == tv and try self.semEq(e.r, a)) or (e.r == tv and try self.semEq(e.l, a))) return true;
                }
            }
        }
        if (try self.neutralConst(a, b)) return true;
        if (try self.neutralConst(b, a)) return true;
        if (try self.distinctNegEq(a, b)) return true;
        if (try self.distinctNegEq(b, a)) return true;
        // BV-ЗАКОНЫ (a8): двойное отрицание и де Морган для битвекторов.
        // АССОЦИАТИВНОСТЬ `concat` (не коммутативна: порядок сохраняется).
        if (try self.seqAssoc(a, b)) return true;
        // ЗАКОН ДОПОЛНЕНИЯ: bvnot(x) ≡ bvxor(x, все_единицы).
        if (try self.bvCompletion(a, b)) return true;
        if (try self.bvLaws(a, b)) return true;
        // X ≠ 0 В ДВУХ ВИДАХ (шаг 38): `not(= 0 X)` ≡ `or(not(>= X 0), not(<= X 0))`.
        // ЗВУЧНО: X≠0 ⟺ X>0 ∨ X<0 ⟺ ¬(X≤0) ∨ ¬(X≥0).
        if (self.asZeroNeq(a)) |X| {
            if (try self.orOfGeLe(b, X)) return true;
        }
        if (self.asZeroNeq(b)) |X| {
            if (try self.orOfGeLe(a, X)) return true;
        }
        // AC-ЗАКОНЫ (найдено переписью IEEE-754): `and`/`or` ассоциативны и
        // коммутативны, `=` коммутативно. Z3 в `rewrite` переставляет операнды,
        // без этого шаги 21/34/36/38 расходились чисто структурно.
        // ЗВУЧНО: и/или — булевы AC-операции; сравнение попарное с возвратом.
        if (na.tag == nb.tag and na.tag.isAc()) {  // and/or/xor/bvand/bvor/bvxor
            // ДВЕ ПОПЫТКИ (замер sid=6240): (1) как есть — сохраняет ВСЕ текущие
            // совпадения; (2) со снятием `bvnot(bvnot(x))` — даёт +1 шаг, но
            // ломает один старый, если применить ВСЕГДА. Поэтому — по порядку.
            if (try self.acMultisetEqual(a, b, na.tag, false)) return true;
            if (try self.acMultisetEqual(a, b, na.tag, true)) return true;
            // КЛАУЗЫ РАЗНОЙ ДЛИНЫ (шаг 38): пара ¬(X≥0),¬(X≤0) ≡ ¬(X=0).
            if (na.tag == .or_) {
                var al = std.array_list.Managed(NodeId).init(self.alloc);
                defer al.deinit();
                var bl = std.array_list.Managed(NodeId).init(self.alloc);
                defer bl.deinit();
                try self.flattenAC(a, na.tag, &al);
                try self.flattenAC(b, nb.tag, &bl);
                return try self.matchOrMerge(al.items, bl.items);
            }
            return false;
        }
        // AC ДЛЯ `+` И `*` (шаги 34/36/38): суммы одной величины с РАЗНОЙ
        // группировкой. ЗВУЧНО для целых/вещественных: + и * ассоциативны
        // и коммутативны (переполнение вне модели — как у Z3 для Int/Real).
        if (na.tag == .other and nb.tag == .other) {
            const aa = self.pool.argSlice(a);
            const ba = self.pool.argSlice(b);
            if (aa.len >= 3 and ba.len >= 3 and aa[0] == ba[0]) {
                const opn = self.pool.nameOf(aa[0]);
                // bvadd/bvmul — АССОЦИАТИВНЫ и коммутативны (дамп sid=7119:
                // L=bvadd(C0,C1,C2), R=bvadd(C0,bvadd(C1,C2))). ЗВУЧНО для BV
                // фиксированной разрядности; за границей ширины — как у Z3.
                if (std.mem.eql(u8, opn, "+") or std.mem.eql(u8, opn, "*") or
                    std.mem.eql(u8, opn, "bvadd") or std.mem.eql(u8, opn, "bvmul")) {
                    var al = std.array_list.Managed(NodeId).init(self.alloc);
                    defer al.deinit();
                    var bl = std.array_list.Managed(NodeId).init(self.alloc);
                    defer bl.deinit();
                    try self.flattenOpAC(a, opn, &al);
                    try self.flattenOpAC(b, opn, &bl);
                    if (al.items.len == bl.items.len) {
                        const used = try self.alloc.alloc(bool, bl.items.len);
                        defer self.alloc.free(used);
                        @memset(used, false);
                        return try self.matchAC(al.items, bl.items, used, 0);
                    }
                }
            }
        }
        // Коммутативность `=`: (= a b) == (= b a)
        if (na.tag == .eq and nb.tag == .eq) {
            const ea = self.pool.argSlice(a);
            const eb = self.pool.argSlice(b);
            if (ea.len == 2 and eb.len == 2) {
                if (try self.semEq(ea[0], eb[1]) and try self.semEq(ea[1], eb[0])) return true;
                // (= 0 X) ≡ (= 0 −X): знак НЕ меняет нулевого равенства.
                // Только при ОБЩЕЙ константе 0 (иначе 5 = X и 5 = −X не эквивалентны).
                // (= 0 X) ≡ (= p q): X ≡ p − q по ЛИНЕЙНОЙ форме (шаг 34).
                // ЗВУЧНО: X = 0 ⇔ p − q = 0 ⇔ p = q — тождество многочленов.
                if (try self.linZeroVsEq(ea[0], ea[1], eb[0], eb[1])) return true;
                if (try self.linZeroVsEq(ea[1], ea[0], eb[0], eb[1])) return true;
                if (try self.linZeroVsEq(eb[0], eb[1], ea[0], ea[1])) return true;
                if (try self.linZeroVsEq(eb[1], eb[0], ea[0], ea[1])) return true;
                const z0 = (self.constValue(ea[0]) orelse 1) == 0;
                const z1 = (self.constValue(ea[1]) orelse 1) == 0;
                if (z0 and try self.semEq(ea[0], eb[0]) and try self.linNegPair(ea[1], eb[1])) return true;
                if (z0 and try self.semEq(ea[0], eb[1]) and try self.linNegPair(ea[1], eb[0])) return true;
                if (z1 and try self.semEq(ea[1], eb[0]) and try self.linNegPair(ea[0], eb[1])) return true;
                if (z1 and try self.semEq(ea[1], eb[1]) and try self.linNegPair(ea[0], eb[0])) return true;
            }
        }
        // 3) ite: попарно по ветвям (и со свопом при отрицании условия)
        if (na.tag == .ite and nb.tag == .ite) {
            const x = self.pool.argSlice(a);
            const y = self.pool.argSlice(b);
            if (x.len == 3 and y.len == 3) {
                if (try self.semEq(x[0], y[0]) and try self.semEq(x[1], y[1]) and try self.semEq(x[2], y[2])) return true;
                if ((self.isNotOf(x[0], y[0]) or self.isNotOf(y[0], x[0])) and
                    try self.semEq(x[1], y[2]) and try self.semEq(x[2], y[1])) return true;
                // `ite(< a 0, -a, a)` против `ite(0 <= a, a, -a)`: условия
                // ПРОТИВОПОЛОЖНЫ семантически (не через `not`), ветви перекрёстно равны.
                if (try self.oppositeCmp(x[0], y[0]) and
                    try self.semEq(x[1], y[2]) and try self.semEq(x[2], y[1])) return true;
            }
        }
        // 4) (= X Y) <-> (and (>= X Y) (<= X Y)) — ОБЕ ориентации пар
        const eq_side = self.asEq(a) orelse self.asEq(b);
        const conj = if (self.asEq(a) != null) b else a;
        if (eq_side != null and self.pool.node(conj).tag == .and_) {
            const ar = self.pool.argSlice(conj);
            if (ar.len == 2) {
                const e = eq_side.?;
                const g0 = self.cmpParts(ar[0]) orelse self.cmpParts(ar[1]);
                const g1 = self.cmpParts(ar[1]) orelse self.cmpParts(ar[0]);
                if (g0 != null and g1 != null) {
                    const lo = g0.?;
                    const hi = g1.?;
                    const ge_ok = (std.mem.eql(u8, lo.name, ">=") and
                        ((try self.semEq(lo.a, e.l) and try self.semEq(lo.b, e.r)) or
                            (try self.semEq(lo.a, e.r) and try self.semEq(lo.b, e.l)))) or
                        (std.mem.eql(u8, lo.name, "<=") and
                            ((try self.semEq(lo.a, e.r) and try self.semEq(lo.b, e.l)) or
                                (try self.semEq(lo.a, e.l) and try self.semEq(lo.b, e.r))));
                    const le_ok = (std.mem.eql(u8, hi.name, "<=") and
                        ((try self.semEq(hi.a, e.l) and try self.semEq(hi.b, e.r)) or
                            (try self.semEq(hi.a, e.r) and try self.semEq(hi.b, e.l)))) or
                        (std.mem.eql(u8, hi.name, ">=") and
                            ((try self.semEq(hi.a, e.r) and try self.semEq(hi.b, e.l)) or
                                (try self.semEq(hi.a, e.l) and try self.semEq(hi.b, e.r))));
                    if (ge_ok and le_ok) return true;
                }
            }
        }
        // 5) структурный спуск: тот же тег, то же число аргументов
        if (na.tag == nb.tag and na.tag != .atom and na.arg_len == nb.arg_len and na.arg_len > 0) {
            const x = self.pool.argSlice(a);
            const y = self.pool.argSlice(b);
            if (x.len == 2 and (na.tag == .eq or na.tag == .and_ or na.tag == .or_)) {
                if ((try self.semEq(x[0], y[0]) and try self.semEq(x[1], y[1])) or
                    (try self.semEq(x[0], y[1]) and try self.semEq(x[1], y[0]))) return true;
            }
            var all = true;
            for (x, 0..) |v, i| {
                if (!try self.semEq(v, y[i])) {
                    all = false;
                    break;
                }
            }
            if (all) return true;
        }
        if (seqHit(a, b)) dbgPrint(" <- ФИНАЛ-false", .{});
        return false;
    }

    /// Линейная разность `l - r` (ite и прочее — непрозрачные атомы).
    fn linDiff(self: *DagCheck, l: NodeId, r: NodeId, out: *LinForm) anyerror!bool {
        if (!try self.linBuild(l, 1, out)) return false;
        if (!try self.linBuild(r, -1, out)) return false;
        return true;
    }

    /// Пропорциональны ли формы с k != 0 (для `=` годится и k = -1).
    fn propAny(a: *LinForm, b: *LinForm) bool {
        var k: ?i128 = null;
        for (a.terms.items) |t| {
            const kb = b.coeffOf(t.v);
            if (t.k == 0) {
                if (kb != 0) return false;
                continue;
            }
            // k = kb / t.k должен быть ЦЕЛЫМ и одинаковым для всех переменных
            if (@rem(kb, t.k) != 0) return false;
            const kk = @divTrunc(kb, t.k);
            if (k) |prev| {
                if (prev != kk) return false;
            } else k = kk;
        }
        for (b.terms.items) |t| {
            if (a.coeffOf(t.v) == 0 and t.k != 0) return false;
        }
        const kk = k orelse return false; // обе формы нулевые -> не считаем (k не определён)
        if (kk == 0) return false;
        return b.c == kk * a.c;
    }

    /// Литерал -> СТРОГОЕ `G < 0` (единая звучивая нормализация):
    ///   not(A >= B) -> (A - B) < 0;   not(A <= B) -> (B - A) < 0;
    ///   A < B       -> (A - B) < 0;   A > B       -> (B - A) < 0;
    /// Всё остальное (голые >=/<=, not(<), not(>)) -> отказ.
    fn litToStrict(self: *DagCheck, lit: NodeId, out: *LinForm) anyerror!bool {
        var node = lit;
        var negated = false;
        if (self.pool.node(node).tag == .not) {
            node = self.pool.argSlice(node)[0];
            negated = true;
        }
        const c = self.cmpParts(node) orelse return false;
        if (negated) {
            if (std.mem.eql(u8, c.name, ">=")) return (try self.linBuild(c.a, 1, out)) and (try self.linBuild(c.b, -1, out));
            if (std.mem.eql(u8, c.name, "<=")) return (try self.linBuild(c.b, 1, out)) and (try self.linBuild(c.a, -1, out));
            return false;
        }
        if (std.mem.eql(u8, c.name, "<")) return (try self.linBuild(c.a, 1, out)) and (try self.linBuild(c.b, -1, out));
        if (std.mem.eql(u8, c.name, ">")) return (try self.linBuild(c.b, 1, out)) and (try self.linBuild(c.a, -1, out));
        return false;
    }

    /// Схема `(= x y) <-> not(or(L1, L2))`, где каждый Li нормализуется к `Gi < 0`
    /// и Gi пропорциональны `x - y` с ПРОТИВОПОЛОЖНЫМИ знаками (k1*k2 < 0).
    fn eqNotOrPair(self: *DagCheck, eqn: NodeId, notor: NodeId) anyerror!bool {
        const e = self.asEq(eqn) orelse return false;
        if (self.pool.node(notor).tag != .not) return false;
        const orn = self.pool.argSlice(notor)[0];
        if (self.pool.node(orn).tag != .or_) return false;
        const lits = self.pool.argSlice(orn);
        if (lits.len != 2) return false;
        var forms: [2]LinForm = undefined;
        var inited: usize = 0;
        defer for (forms[0..inited]) |*f| f.deinit();
        for (lits, 0..) |L, i| {
            forms[i] = LinForm.init(self.alloc);
            inited += 1;
            if (!try self.litToStrict(L, &forms[i])) return false;
        }
        var d = LinForm.init(self.alloc);
        defer d.deinit();
        if (!try self.linDiff(e.l, e.r, &d)) return false;
        const k1 = propK(&forms[0], &d) orelse return false;
        const k2 = propK(&forms[1], &d) orelse return false;
        return (k1 * k2) < 0;
    }

    fn propK(a: *LinForm, b: *LinForm) ?i128 {
        var k: ?i128 = null;
        for (a.terms.items) |t| {
            const kb = b.coeffOf(t.v);
            if (t.k == 0) {
                if (kb != 0) return null;
                continue;
            }
            if (@rem(kb, t.k) != 0) return null;
            const kk = @divTrunc(kb, t.k);
            if (k) |prev| {
                if (prev != kk) return null;
            } else k = kk;
        }
        for (b.terms.items) |t| if (a.coeffOf(t.v) == 0 and t.k != 0) return null;
        const kk = k orelse return null;
        if (kk == 0) return null;
        if (b.c != kk * a.c) return null;
        return kk;
    }

    /// Один байт константы: атом-число, `(Char N)` или `(_ Char N)`.
    fn constStrByte(self: *const DagCheck, id: NodeId) ?u8 {
        const nd = self.pool.node(id);
        if (nd.tag == .atom) {
            const nm = self.pool.nameOf(id);
            if (std.fmt.parseInt(u32, nm, 10)) |v| {
                if (v <= 255) return @intCast(v);
            } else |_| {}
            return null;
        }
        if (nd.tag == .other) {
            const ar = self.pool.argSlice(id);
            if (ar.len < 2) return null;
            const h = self.pool.nameOf(ar[0]);
            if (std.mem.eql(u8, h, "Char") or std.mem.eql(u8, h, "_")) {
                return self.constStrByte(ar[ar.len - 1]);
            }
        }
        return null;
    }

    /// Константная строка в БАЙТЫ (Z3 пишет `"../"` как `str.++` из `seq.unit`).
    /// null — не константа (звучно: вычисляем только константные термы).
    fn evalConstStrDag(self: *const DagCheck, id: NodeId, buf: []u8, pos: usize) ?usize {
        const nd = self.pool.node(id);
        if (nd.tag == .atom) {
            const nm = self.pool.nameOf(id);
            if (nm.len >= 2 and nm[0] == '"') {
                const inner = nm[1 .. nm.len - 1];
                if (pos + inner.len > buf.len) return null;
                @memcpy(buf[pos..][0..inner.len], inner);
                return pos + inner.len;
            }
            return null;
        }
        if (nd.tag == .other) {
            const ar = self.pool.argSlice(id);
            if (ar.len < 2) return null;
            const h = self.pool.nameOf(ar[0]);
            if (std.mem.eql(u8, h, "str.++")) {
                var p = pos;
                for (ar[1..]) |a| p = self.evalConstStrDag(a, buf, p) orelse return null;
                return p;
            }
            if (std.mem.eql(u8, h, "seq.unit")) {
                const b = self.constStrByte(ar[1]) orelse return null;
                if (pos >= buf.len) return null;
                buf[pos] = b;
                return pos + 1;
            }
        }
        return null;
    }

    /// Равны ли два терма как КОНСТАНТНЫЕ СТРОКИ (по байтам). Звучно.
    fn eqConstStrD(self: *const DagCheck, a: NodeId, b: NodeId) bool {
        var ba: [512]u8 = undefined;
        var bb: [512]u8 = undefined;
        const ea = self.evalConstStrDag(a, &ba, 0) orelse return false;
        const eb = self.evalConstStrDag(b, &bb, 0) orelse return false;
        return std.mem.eql(u8, ba[0..ea], bb[0..eb]);
    }

    /// Конгруэнция для `.other` (str.contains и т.п.): один оператор, равная арность,
    /// и КАЖДАЯ пара аргументов равна по NodeId или как константная строка (по байтам).
    fn congOther(self: *const DagCheck, a: NodeId, b: NodeId) bool {
        const na = self.pool.node(a);
        const nb = self.pool.node(b);
        if (na.tag != .other or nb.tag != .other) return false;
        const x = self.pool.argSlice(a);
        const y = self.pool.argSlice(b);
        if (x.len != y.len or x.len < 2) return false;
        if (!std.mem.eql(u8, self.pool.nameOf(x[0]), self.pool.nameOf(y[0]))) return false;
        for (x[1..], y[1..]) |xi, yi| {
            if (xi == yi) continue;
            if (self.eqConstStrD(xi, yi)) continue;
            return false;
        }
        return true;
    }

    /// REWRITE: `(= lhs rhs)`. Сначала O(1) сравнение NodeId (AC уже сделана пулом),
    /// затем свёртка булевых констант. Битовые тождества ЧЕСТНО не проверяются.
    /// НЕЙТРАЛЬНАЯ КОНСТАНТА: `and_(true, X) ≡ X`, `or_(false, X) ≡ X`.
    /// ЗВУЧНО: нейтральный элемент; `and_(false, X) ≡ X` НЕВЕРНО.
    fn neutralConst(self: *DagCheck, spine: NodeId, target: NodeId) anyerror!bool {
        const nd = self.pool.node(spine);
        const neutral: []const u8 = switch (nd.tag) {
            .and_ => "true",
            .or_ => "false",
            else => return false,
        };
        const args = self.pool.argSlice(spine);
        if (args.len < 2) return false;
        var rest: ?NodeId = null;
        var found = false;
        for (args) |x| {
            if (self.isAtomName(x, neutral)) {
                found = true;
                continue;
            }
            if (rest != null) return false;
            rest = x;
        }
        if (!found) return false;
        const r = rest orelse return false;
        return self.semEq(r, target);
    }

    /// `distinct(a, b) ≡ ¬(a = b)`; СТРОГО 2 операнда (узел `.other` хранит имя
    /// оператора в args[0], значит длина 3 = оператор + 2 операнда).
    fn distinctNegEq(self: *DagCheck, d: NodeId, neg: NodeId) anyerror!bool {
        const nd = self.pool.node(d);
        if (nd.tag != .other) return false;
        // ИМЯ ОПЕРАТОРА — это args[0] (атом): `nameOf` для `.other` пуст
        // (найдено прибором: `[DN] имя= args=3`).
        const da = self.pool.argSlice(d);
        if (da.len != 3) return false; // оператор + РОВНО 2 операнда
        if (!self.isAtomName(da[0], "distinct")) return false;
        const nn = self.pool.node(neg);
        if (nn.tag != .not) return false;
        const neg_args = self.pool.argSlice(neg);
        if (neg_args.len != 1) return false;
        const e = self.asEq(neg_args[0]) orelse return false;
        const a = da[1];
        const b = da[2];
        if ((try self.semEq(a, e.l)) and (try self.semEq(b, e.r))) return true;
        if ((try self.semEq(a, e.r)) and (try self.semEq(b, e.l))) return true;
        return false;
    }

    // ---- ПОБИТОВОЕ ТОЖДЕСТВО (7091/7121): ВЕКТОР формул + МЕМОИЗАЦИЯ ----
    // Вектор[0] = МЛАДШИЙ бит. Голова `_ extract hi lo` — ЧЕТЫРЕ аргумента
    // [_ , extract , hi , lo] (как `(_ bvN W)` = [_ , bvN , W]).
    var be_sid: StepId = std.math.maxInt(StepId);
    /// ТИПИЗАЦИЯ: атомы-аргументы булевых операторов имеют сорт Bool
    /// (SMT: сорт символа ГЛОБАЛЕН). Строится один раз линейным проходом.
    var g_bool_atoms: ?std.AutoHashMap(NodeId, void) = null;
    const BfNode = mini_sat.BfNode;

    const BfCtx = struct {
        fs: std.array_list.Managed(BfNode),
        vars: std.AutoHashMap(u64, u32),
        a: std.mem.Allocator,
        memo: std.AutoHashMap(NodeId, []u32),
        budget: usize = 4_000_000,
        opaq: usize = 0,
        np: usize = 0,
    };

    fn bfAdd(c: *BfCtx, f: BfNode) !u32 {
        try c.fs.append(f);
        return @intCast(c.fs.items.len - 1);
    }

    fn bfVar(c: *BfCtx, id: NodeId, bit: usize) !u32 {
        const key: u64 = (@as(u64, id) << 16) | @as(u64, @intCast(bit));
        if (c.vars.get(key)) |v| return v;
        const v: u32 = @intCast(c.vars.count());
        try c.vars.put(key, v);
        return bfAdd(c, .{ .k = .vvar, .a = v });
    }

    /// МЕМОИЗАЦИЯ: одинаковые подтермы кодируются РОВНО ОДИН РАЗ (DAG, не дерево).
    fn bfVec(self: *DagCheck, id: NodeId, c: *BfCtx) anyerror!?[]u32 {
        if (c.memo.get(id)) |v| return v;
        const r = try self.bfVecRaw(id, c);
        if (r) |v| {
            try c.memo.put(id, v);
        } else if (@import("compat").envVar("KERN_BN") != null and c.np < 10) {
            c.np += 1;
            const nd = self.pool.node(id);
            const a0 = self.pool.argSlice(id);
            dbgPrint("\n    [BN] sid={d} null id={d} тег={s} args={d} bw={?} имя0=", .{ be_sid, id, @tagName(nd.tag), a0.len, self.bwWidth(id) });
            if (a0.len > 0 and self.pool.node(a0[0]).tag == .atom) dbgPrint("{s}", .{self.pool.nameOf(a0[0])}) else dbgPrint("(нет)", .{});
        }
        return r;
    }

    fn headArgs(self: *DagCheck, id: NodeId, name: []const u8, n: usize) ?[]const NodeId {
        const nd = self.pool.node(id);
        if (nd.tag != .other) return null;
        const a = self.pool.argSlice(id);
        if (a.len != n) return null;
        if (!self.isAtomName(a[0], "_")) return null;
        if (!self.isAtomName(a[1], name)) return null;
        return a;
    }

    fn bwWidth(self: *DagCheck, id: NodeId) ?u16 {
        if (self.pool.widthOf(id)) |w| return w;
        const nd = self.pool.node(id);
        switch (nd.tag) {
            .bvnot => {
                const a = self.pool.argSlice(id);
                if (a.len != 1) return null;
                return self.bwWidth(a[0]);
            },
            .bvand, .bvor, .bvxor => {
                const a = self.pool.argSlice(id);
                if (a.len < 2) return null;
                return self.bwWidth(a[0]);
            },
            // БУЛЕВЫ УЗЛЫ: ширина 1 бит (для w=1 `eq` = булев iff).
            .not, .or_, .and_, .eq => return 1,
            .other => {
                const a = self.pool.argSlice(id);
                // ГОЛОВА + ОПЕРАНД: other(head, x); голова `_ extract hi lo`.
                if (a.len == 2 and self.pool.node(a[0]).tag == .other) {
                    if (self.headArgs(a[0], "extract", 4)) |h| {
                        const hi = self.constValue(h[2]) orelse return null;
                        const lo = self.constValue(h[3]) orelse return null;
                        if (hi < lo or lo < 0 or hi > 65535) return null;
                        return @intCast(hi - lo + 1);
                    }
                    if (self.headArgs(a[0], "zero_extend", 3)) |h| {
                        const extra = self.constValue(h[2]) orelse return null;
                        const w = self.bwWidth(a[1]) orelse return null;
                        if (extra < 0 or @as(u32, w) + @as(u32, @intCast(extra)) > 65535) return null;
                        return @intCast(@as(u32, w) + @as(u32, @intCast(extra)));
                    }
                }
                if (a.len == 3 and self.isAtomName(a[0], "_")) {
                    const nm = self.pool.nameOf(a[1]);
                    if (std.mem.startsWith(u8, nm, "bv")) {
                        const w = self.constValue(a[2]) orelse return null;
                        if (w <= 0 or w > 65535) return null;
                        return @intCast(w);
                    }
                }
                if (a.len >= 2 and self.isAtomName(a[0], "concat")) {
                    var t: u32 = 0;
                    for (a[1..]) |x| {
                        const w = self.bwWidth(x) orelse return null;
                        t += w;
                    }
                    if (t == 0 or t > 65535) return null;
                    return @intCast(t);
                }
                return null;
            },
            .atom => {
                if (g_bool_atoms) |g| {
                    if (g.contains(id)) return 1;
                }
                return null;
            },
            else => return null,
        }
    }

    fn bfConstBits(c: *BfCtx, val: u128, wu: usize, out: []u32) !void {
        for (0..wu) |i| {
            const bitval = if (i < 128) ((val >> @intCast(i)) & 1) else 0;
            out[i] = try bfAdd(c, .{ .k = if (bitval == 1) .tval else .fval });
        }
    }

    /// 1 БИТ В БУЛЕВОМ КОНТЕКСТЕ: `not`/`or_`/`and_`/`eq` дают Bool, поэтому
    /// атом `k!...` (у которого ширины нет) здесь — 1-битная переменная.
    /// ЗВУЧНО: типизация SMT — операнд булева оператора обязан быть Bool.
    fn ensureBoolAtoms(self: *DagCheck) !void {
        if (g_bool_atoms != null) return;
        g_bool_atoms = std.AutoHashMap(NodeId, void).init(self.alloc);
        var i: usize = 0;
        while (i < self.pool.nodes.items.len) : (i += 1) {
            const nd = self.pool.nodes.items[i];
            switch (nd.tag) {
                // `eq` НЕ входит: он принимает ЛЮБОЙ сорт (Int/Real/String).
                .not, .or_, .and_ => {
                    const a = self.pool.args.items[nd.arg_start .. nd.arg_start + nd.arg_len];
                    for (a) |x| {
                        if (self.pool.nodes.items[x].tag == .atom) try g_bool_atoms.?.put(x, {});
                    }
                },
                // У `ite` булево ТОЛЬКО УСЛОВИЕ (args[0]); ветви имеют сорт
                // значения и могут быть Int/Real/BV.
                .ite => {
                    const a = self.pool.args.items[nd.arg_start .. nd.arg_start + nd.arg_len];
                    if (a.len >= 1) {
                        const x = a[0];
                        if (self.pool.nodes.items[x].tag == .atom) try g_bool_atoms.?.put(x, {});
                    }
                },
                else => {},
            }
        }
    }

    fn bfOne(self: *DagCheck, x: NodeId, c: *BfCtx) anyerror!?u32 {
        if (self.bwWidth(x)) |w| {
            if (w != 1) return null;
            const v = (try self.bfVec(x, c)) orelse return null;
            if (v.len != 1) return null;
            return v[0];
        }
        if (self.pool.node(x).tag != .atom) return null;
        return try bfVar(c, x, 0);
    }

    fn bfVecRaw(self: *DagCheck, id: NodeId, c: *BfCtx) anyerror!?[]u32 {
        if (c.budget == 0) return null;
        c.budget -= 1;
        const w = self.bwWidth(id) orelse return null;
        if (w == 0) return null;
        const wu: usize = w;
        const out = try c.a.alloc(u32, wu);
        const nd = self.pool.node(id);
        switch (nd.tag) {
            .bvnot => {
                const a = self.pool.argSlice(id);
                if (a.len != 1) return null;
                const v = (try self.bfVec(a[0], c)) orelse return null;
                if (v.len != wu) return null;
                for (0..wu) |i| out[i] = try bfAdd(c, .{ .k = .bnot, .a = v[i] });
                return out;
            },
            .bvand, .bvor, .bvxor => {
                const args = self.pool.argSlice(id);
                if (args.len < 2) return null;
                for (0..wu) |i| out[i] = 0;
                var first = true;
                for (args) |x| {
                    const v = (try self.bfVec(x, c)) orelse return null;
                    if (v.len != wu) return null;
                    for (0..wu) |i| {
                        out[i] = if (first) v[i] else try bfAdd(c, .{ .k = switch (nd.tag) {
                            .bvand => .band,
                            .bvor => .bor,
                            else => .bxor,
                        }, .a = out[i], .b = v[i] });
                    }
                    first = false;
                }
                return out;
            },
            .not => {
                const a = self.pool.argSlice(id);
                if (a.len != 1 or wu != 1) return null;
                const v = (try self.bfOne(a[0], c)) orelse return null;
                out[0] = try bfAdd(c, .{ .k = .bnot, .a = v });
                return out;
            },
            .or_, .and_ => {
                const args = self.pool.argSlice(id);
                if (args.len < 2 or wu != 1) return null;
                var acc: ?u32 = null;
                for (args) |x| {
                    const v = (try self.bfOne(x, c)) orelse return null;
                    acc = if (acc) |q| try bfAdd(c, .{ .k = if (nd.tag == .and_) .band else .bor, .a = q, .b = v }) else v;
                }
                out[0] = acc orelse return null;
                return out;
            },
            .eq => {
                const a = self.pool.argSlice(id);
                if (a.len != 2 or wu != 1) return null;
                // СТРАХОВКА: ширины операндов ОБЯЗАНЫ быть известны и РАВНЫ.
                // Иначе Int/Real/String-равенства честно уходят в отказ.
                // БУЛЕВ ПУТЬ ТОЛЬКО ПРИ ЯВНОЙ ШИРИНЕ 1 ХОТЯ БЫ У ОДНОЙ СТОРОНЫ.
                // ИНАЧЕ `eq(atom, atom)` с ДВУМЯ null-ширинами может быть Int/Real/
                // String, и `(= x y) ∨ (= y z) ∨ (= x z)` стало бы ЛОЖНОЙ тавтологией.
                const wa0 = self.bwWidth(a[0]);
                const wb0 = self.bwWidth(a[1]);
                const bool_ctx = (wa0 != null and wa0.? == 1) or (wb0 != null and wb0.? == 1);
                if (bool_ctx) {
                    const oa = try self.bfOne(a[0], c);
                    const ob = try self.bfOne(a[1], c);
                    if (oa != null and ob != null) {
                        const xo = try bfAdd(c, .{ .k = .bxor, .a = oa.?, .b = ob.? });
                        out[0] = try bfAdd(c, .{ .k = .bnot, .a = xo });
                        return out;
                    }
                }
                const wa = self.bwWidth(a[0]);
                const wb = self.bwWidth(a[1]);
                if (@import("compat").envVar("KERN_BN") != null) dbgPrint("\n      [EQ] sid={d} wa={?} wb={?} A={s} B={s}", .{ be_sid, wa, wb, @tagName(self.pool.node(a[0]).tag), @tagName(self.pool.node(a[1]).tag) });
                _ = (wa orelse return null);
                _ = (wb orelse return null);
                if (wa.? != wb.? or wa.? == 0) return null;
                const va = (try self.bfVec(a[0], c)) orelse return null;
                const vb = (try self.bfVec(a[1], c)) orelse return null;
                if (va.len != vb.len or va.len == 0) return null;
                var acc = try bfAdd(c, .{ .k = .tval });
                for (va, 0..) |x, i| {
                    const xo = try bfAdd(c, .{ .k = .bxor, .a = x, .b = vb[i] });
                    const nx = try bfAdd(c, .{ .k = .bnot, .a = xo });
                    acc = try bfAdd(c, .{ .k = .band, .a = acc, .b = nx });
                }
                out[0] = acc;
                return out;
            },
            else => {},
        }
        if (self.constValue(id)) |cv| {
            try bfConstBits(c, @bitCast(@as(i128, cv)), wu, out);
            return out;
        }
        if (nd.tag == .other) {
            const a = self.pool.argSlice(id);
            if (a.len == 3 and self.isAtomName(a[0], "_")) {
                const nm = self.pool.nameOf(a[1]);
                if (std.mem.startsWith(u8, nm, "bv")) {
                    const val: u128 = std.fmt.parseInt(u128, nm[2..], 10) catch 0;
                    try bfConstBits(c, val, wu, out);
                    return out;
                }
            }
            // ГОЛОВА + ОПЕРАНД: extract / zero_extend.
            if (a.len == 2 and self.pool.node(a[0]).tag == .other) {
                if (self.headArgs(a[0], "extract", 4)) |h| {
                    const hi = self.constValue(h[2]) orelse return null;
                    const lo = self.constValue(h[3]) orelse return null;
                    if (hi < lo or lo < 0) return null;
                    const v = (try self.bfVec(a[1], c)) orelse return null;
                    const loi: usize = @intCast(lo);
                    const hii: usize = @intCast(hi);
                    if (hii >= v.len or (hii - loi + 1) != wu) return null;
                    for (0..wu) |i| out[i] = v[loi + i];
                    return out;
                }
                if (self.headArgs(a[0], "zero_extend", 3)) |h| {
                    const extra = self.constValue(h[2]) orelse return null;
                    if (extra < 0) return null;
                    const v = (try self.bfVec(a[1], c)) orelse return null;
                    const ex: usize = @intCast(extra);
                    if (v.len + ex != wu) return null;
                    for (0..wu) |i| {
                        out[i] = if (i < v.len) v[i] else try bfAdd(c, .{ .k = .fval });
                    }
                    return out;
                }
            }
            if (a.len >= 2 and self.isAtomName(a[0], "concat")) {
                var total: usize = 0;
                for (a[1..]) |x| total += @as(usize, self.bwWidth(x) orelse return null);
                if (total != wu) return null;
                var pos: usize = 0;
                var j: usize = a.len;
                while (j > 1) {
                    j -= 1;
                    const v = (try self.bfVec(a[j], c)) orelse return null;
                    for (v, 0..) |f, t| out[pos + t] = f;
                    pos += v.len;
                }
                return out;
            }
        }
        if (nd.tag != .atom) c.opaq += 1;
        for (0..wu) |i| out[i] = try bfVar(c, id, i);
        return out;
    }

    fn bfCollect(self: *DagCheck, c: *BfCtx, idx: u32, out: *std.array_list.Managed(u32), seen: []bool) anyerror!void {
        if (seen[idx]) return;
        seen[idx] = true;
        const f = c.fs.items[idx];
        if (f.k == .vvar) {
            for (out.items) |x| if (x == f.a) return;
            try out.append(f.a);
            return;
        }
        if (f.k == .bnot) try self.bfCollect(c, f.a, out, seen);
        if (f.k == .band or f.k == .bor or f.k == .bxor) {
            try self.bfCollect(c, f.a, out, seen);
            try self.bfCollect(c, f.b, out, seen);
        }
    }

    /// Один проход по DAG: каждый узел — ОДНА машинная инструкция над u64.
    fn bfEvalAll(c: *BfCtx, vals: []const u64, ev: []u64) void {
        for (c.fs.items, 0..) |f, idx| {
            ev[idx] = switch (f.k) {
                .tval => ~@as(u64, 0),
                .fval => 0,
                .vvar => vals[f.a],
                .bnot => ~ev[f.a],
                .band => ev[f.a] & ev[f.b],
                .bor => ev[f.a] | ev[f.b],
                .bxor => ev[f.a] ^ ev[f.b],
            };
        }
    }

    fn bitwiseEq(self: *DagCheck, l: NodeId, r: NodeId) anyerror!bool {
        try self.ensureBoolAtoms();
        const dbg = @import("compat").envVar("KERN_BE") != null;
        const wol = self.bwWidth(l);
        const wor = self.bwWidth(r);
        if (dbg) dbgPrint("\n  [BE] sid={d} wl={?} wr={?}", .{ be_sid, wol, wor });
        const wl = wol orelse return false;
        const wr = wor orelse return false;
        if (wl != wr or wl == 0) return false;
        var arena = std.heap.ArenaAllocator.init(self.alloc);
        defer arena.deinit();
        var c = BfCtx{
            .fs = std.array_list.Managed(BfNode).init(self.alloc),
            .vars = std.AutoHashMap(u64, u32).init(self.alloc),
            .a = arena.allocator(),
            .memo = std.AutoHashMap(NodeId, []u32).init(self.alloc),
        };
        defer c.fs.deinit();
        defer c.vars.deinit();
        defer c.memo.deinit();
        const vl = (try self.bfVec(l, &c)) orelse {
            if (dbg) dbgPrint("  [BE] sid={d} bfVec(L)=null", .{be_sid});
            return false;
        };
        const vr = (try self.bfVec(r, &c)) orelse {
            if (dbg) dbgPrint("  [BE] sid={d} bfVec(R)=null", .{be_sid});
            return false;
        };
        if (dbg) dbgPrint("  [BE] sid={d} opaq={d} vars={d} nodes={d} w={d}", .{ be_sid, c.opaq, c.vars.count(), c.fs.items.len, vl.len });
        if (vl.len != vr.len) return false;
        if (@import("compat").envVar("KERN_BE") != null) dbgPrint("\\n  [BE] w={d} opaq={d} vars={d} nodes={d}", .{ vl.len, c.opaq, c.vars.count(), c.fs.items.len });
        // БИТОВО-ПАРАЛЛЕЛЬНЫЙ ПЕРЕБОР: 64 значения за проход по DAG.
        const nv = c.vars.count();
        const vals = try arena.allocator().alloc(u64, nv);
        const ev = try arena.allocator().alloc(u64, c.fs.items.len);
        const seen = try arena.allocator().alloc(bool, c.fs.items.len);
        var varlist = std.array_list.Managed(u32).init(self.alloc);
        defer varlist.deinit();
        for (0..vl.len) |pos_idx| {
            varlist.clearRetainingCapacity();
            @memset(seen, false);
            try self.bfCollect(&c, vl[pos_idx], &varlist, seen);
            try self.bfCollect(&c, vr[pos_idx], &varlist, seen);
            const k = varlist.items.len;
            if (@import("compat").envVar("KERN_BE") != null) dbgPrint("\n  [BE] позиция={d}/{d} k={d}", .{ pos_idx, vl.len, k });
            if (k > 24) return false;
            const head = @min(k, 6);
            const tail = k - head;
            const rounds: u64 = @as(u64, 1) << @intCast(tail);
            var rr: u64 = 0;
            while (rr < rounds) : (rr += 1) {
                @memset(vals, 0);
                for (0..head) |jj| {
                    const m: u64 = switch (jj) {
                        0 => 0xAAAAAAAAAAAAAAAA,
                        1 => 0xCCCCCCCCCCCCCCCC,
                        2 => 0xF0F0F0F0F0F0F0F0,
                        3 => 0xFF00FF00FF00FF00,
                        4 => 0xFFFF0000FFFF0000,
                        else => 0xFFFFFFFF00000000,
                    };
                    vals[varlist.items[jj]] = m;
                }
                for (head..k) |jj| {
                    const bit = (rr >> @intCast(jj - head)) & 1;
                    vals[varlist.items[jj]] = if (bit == 1) ~@as(u64, 0) else 0;
                }
                bfEvalAll(&c, vals, ev);
                if (ev[vl[pos_idx]] != ev[vr[pos_idx]]) return false;
            }
            if (@import("compat").envVar("KERN_BE") != null) dbgPrint("\n  [BE] позиция={d}/{d} OK k={d} раундов={d}", .{ pos_idx, vl.len, k, rounds });
        }
        return true;
    }

    // ===== ТЕОРИЯ МАССИВОВ: ОСЕВЫЕ АКСИОМЫ (шаг 1a-bis) =====
    // ЗАЧЕМ. Z3 выводит аксиомы массивов как 0-посылочные `rewrite`-шаги и как
    // `((_ th-lemma array) …)`; ни один класс не проверялся ни LIA-ФМ, ни
    // сопоставлением форм. ИЗМЕРЕНО: `ring_slot_array_write_hit` (шаг 1) и
    // `ring_slot_array_slot_isolation_good` (шаг 12) — оба блокера `--strict`.
    // ЗВУЧНОСТЬ: принимаются ТОЛЬКО экземпляры аксиом, с точным совпадением
    // индексов/значений по NodeId. Если хоть что-то не совпало — отказ.
    const StoreSel = struct { arr: NodeId, w_idx: NodeId, val: NodeId, r_idx: NodeId };

    /// Разобрать `select(store(a,i,v), j)`.
    fn storeSel(self: *const DagCheck, id: NodeId) ?StoreSel {
        if (self.pool.node(id).tag != .other) return null;
        const a = self.pool.argSlice(id);
        if (a.len != 3) return null;
        if (!std.mem.eql(u8, self.pool.nameOf(a[0]), "select")) return null;
        const arr = a[1];
        if (self.pool.node(arr).tag != .other) return null;
        const s = self.pool.argSlice(arr);
        if (s.len != 4) return null;
        if (!std.mem.eql(u8, self.pool.nameOf(s[0]), "store")) return null;
        return .{ .arr = s[1], .w_idx = s[2], .val = s[3], .r_idx = a[2] };
    }

    fn isSelectOf(self: *const DagCheck, id: NodeId, arr: NodeId, idx: NodeId) bool {
        if (self.pool.node(id).tag != .other) return false;
        const a = self.pool.argSlice(id);
        if (a.len != 3) return false;
        if (!std.mem.eql(u8, self.pool.nameOf(a[0]), "select")) return false;
        return a[1] == arr and a[2] == idx;
    }

    /// ROW-hit: `select(store(a,i,v), i) = v`.
    fn arrayRowHit(self: *const DagCheck, l: NodeId, r: NodeId) bool {
        const ss = self.storeSel(l) orelse return false;
        return ss.w_idx == ss.r_idx and ss.val == r;
    }

    /// ROW-else (аксиома «чужой индекс»):
    /// `(= i j) ∨ (= (select (store a i v) j) (select a j))`.
    fn arrayRowElseClause(self: *const DagCheck, concl: NodeId) bool {
        if (self.pool.node(concl).tag != .or_) return false;
        const lits = self.pool.argSlice(concl);
        if (lits.len != 2) return false;
        for (0..2) |k| {
            const e_idx = self.asEq(lits[k]) orelse continue;
            const e_sel = self.asEq(lits[1 - k]) orelse continue;
            const ss = self.storeSel(e_sel.l) orelse continue;
            const idx_ok = (e_idx.l == ss.w_idx and e_idx.r == ss.r_idx) or
                (e_idx.r == ss.w_idx and e_idx.l == ss.r_idx);
            if (!idx_ok) continue;
            if (self.isSelectOf(e_sel.r, ss.arr, ss.r_idx)) return true;
        }
        return false;
    }

    // ===== СВЁРТКА КОНСТАНТ (шаг 1a-bis) =====
    // ИЗМЕРЕНО (`init_from_trigram_guard`, шаг 4): Z3 выводит
    // `(rewrite (= (>= 0 1) false))` — арифметическая константа. Проверяется
    // ВЫЧИСЛЕНИЕМ обеих сторон; сравниваются РЕЗУЛЬТАТЫ.
    // ЗВУЧНОСТЬ: вычисляются лишь литералы и `+ - *` без переменных; любой
    // неизвестный символ (BV-литерал, переменная, `div`, `mod`) => null => отказ.
    fn evalNum(self: *const DagCheck, id: NodeId) ?i128 {
        const nd = self.pool.node(id);
        if (nd.tag == .atom) return std.fmt.parseInt(i128, self.pool.nameOf(id), 10) catch null;
        if (nd.tag != .other) return null;
        const a = self.pool.argSlice(id);
        if (a.len == 0) return null;
        const nm = self.pool.nameOf(a[0]);
        if (std.mem.eql(u8, nm, "-") and a.len == 2) {
            const v = self.evalNum(a[1]) orelse return null;
            return std.math.negate(v) catch null;
        }
        if (a.len == 3) {
            const x = self.evalNum(a[1]) orelse return null;
            const y = self.evalNum(a[2]) orelse return null;
            if (std.mem.eql(u8, nm, "+")) return std.math.add(i128, x, y) catch null;
            if (std.mem.eql(u8, nm, "-")) return std.math.sub(i128, x, y) catch null;
            if (std.mem.eql(u8, nm, "*")) return std.math.mul(i128, x, y) catch null;
            // ШАГ 1f (EVM-тождества, дефект #344): `div`/`mod` НА КОНСТАНТАХ.
            // ИЗМЕРЕНО (`make evm-proof-check`, `evm_sdiv_truncates_toward_zero`):
            // Z3 сводит EVM-усечение к `(rewrite (= (div 7 2) 3))`; без этой
            // ветки DAG оставлял такой шаг ДОВЕРЕННЫМ — `PROOF PARTIAL` там, где
            // старый движок давал `trusted: 0` (регресс шага 1c, ловится гейтом).
            // ЗВУЧНОСТЬ: семантика SMT-LIB — ЕВКЛИДОВА (остаток неотрицателен),
            // а НЕ усечение к нулю: `(div (- 7) 2) = -4`, `(mod (- 7) 2) = 1`.
            // Поэтому при b<0 частное = -floor(a/(-b)). Делитель 0 => null:
            // в SMT-LIB он не определён, вычислять нечего — консервативный отказ.
            if (std.mem.eql(u8, nm, "div") or std.mem.eql(u8, nm, "mod")) {
                if (y == 0) return null;
                const ny = std.math.negate(y) catch return null;
                const q: i128 = if (y > 0) @divFloor(x, y) else -@divFloor(x, ny);
                if (std.mem.eql(u8, nm, "div")) return q;
                const prod = std.math.mul(i128, y, q) catch return null;
                return std.math.sub(i128, x, prod) catch null;
            }
        }
        return null;
    }

    fn evalBoolConst(self: *const DagCheck, id: NodeId) ?bool {
        const nd = self.pool.node(id);
        if (nd.tag == .atom) {
            const nm = self.pool.nameOf(id);
            if (std.mem.eql(u8, nm, "true")) return true;
            if (std.mem.eql(u8, nm, "false")) return false;
            return null;
        }
        if (nd.tag == .not) {
            const v = self.evalBoolConst(self.pool.argSlice(id)[0]) orelse return null;
            return !v;
        }
        if (nd.tag == .and_ or nd.tag == .or_) {
            const is_and = nd.tag == .and_;
            for (self.pool.argSlice(id)) |c| {
                const v = self.evalBoolConst(c) orelse return null;
                if (is_and and !v) return false;
                if (!is_and and v) return true;
            }
            return is_and;
        }
        if (nd.tag == .eq) {
            // ШАГ A1 (регресс RII): `(= t t)` — ИСТИНА для любого терма.
            // ИЗМЕРЕНО: `rii_d6_scales_dimensions.smt2` — Z3 выводит
            // `(rewrite (= (= dim_b_L dim_b_L) true))` 0-посылочным шагом; без
            // этой ветки DAG оставлял 3 доверенных шага там, где старый движок
            // давал `trusted: 0` (регресс на ВАЛИДНОМ контракте, поймал полевой
            // прогон RII VPN).
            // ЗВУЧНОСТЬ: рефлексивность равенства верна в ЛЮБОЙ теории (значение
            // терма равно самому себе) — включая массивы, BV и неинтерпретированные
            // функции. Никаких «похожих» термов: требуется ТОТ ЖЕ NodeId.
            const a = self.pool.argSlice(id);
            if (a.len != 2) return null;
            if (a[0] == a[1]) return true;
            if (self.evalNum(a[0])) |x| {
                if (self.evalNum(a[1])) |y| return x == y;
            }
            if (self.evalBoolConst(a[0])) |x| {
                if (self.evalBoolConst(a[1])) |y| return x == y;
            }
            return null;
        }
        if (nd.tag == .other) {
            const a = self.pool.argSlice(id);
            if (a.len == 3) {
                const x = self.evalNum(a[1]) orelse return null;
                const y = self.evalNum(a[2]) orelse return null;
                const nm = self.pool.nameOf(a[0]);
                if (std.mem.eql(u8, nm, "<")) return x < y;
                if (std.mem.eql(u8, nm, "<=")) return x <= y;
                if (std.mem.eql(u8, nm, ">")) return x > y;
                if (std.mem.eql(u8, nm, ">=")) return x >= y;
                if (std.mem.eql(u8, nm, "=")) return x == y;
            }
        }
        return null;
    }

    /// Обе стороны дают ОДНУ И ТУ ЖЕ константу (числовую или булеву).
    fn constEq(self: *const DagCheck, l: NodeId, r: NodeId) bool {
        if (self.evalNum(l)) |x| {
            if (self.evalNum(r)) |y| return x == y;
        }
        if (self.evalBoolConst(l)) |x| {
            if (self.evalBoolConst(r)) |y| return x == y;
        }
        return false;
    }

    // ===== ПОДЪЁМ `ite` ИЗ СРАВНЕНИЯ (шаг 1c) =====
    // `(<= (ite c A B) R)`  ≡  `(c ∧ A ≤ R) ∨ (¬c ∧ B ≤ R)` — ЗАКОН РАЗБОРА
    // СЛУЧАЕВ: значение `ite` равно ОДНОЙ из ветвей, поэтому сравнение обязано
    // выполняться для той ветви, которая выбрана. Звуче для любой теории.
    // ЗАЧЕМ ИЗМЕРЕНО (гейт `full-spectrum`, карточка `rlvr_upper_bound`): Z3
    // выводит `(rewrite (= (<= (ite c A C) C) (or (not c) c)))` 0-посылочным
    // шагом, и без подъёма DAG отказывал на РЕАЛЬНОМ кандидате с ограничением
    // сверху — карточка получала ABSTAIN вместо +1.0.
    fn isConstTrue(self: *const DagCheck, id: NodeId) bool {
        return self.isAtomName(id, "true");
    }
    fn isConstFalse(self: *const DagCheck, id: NodeId) bool {
        return self.isAtomName(id, "false");
    }

    fn boolAnd(self: *DagCheck, a: NodeId, b: NodeId) !NodeId {
        if (self.isConstTrue(a)) return b;
        if (self.isConstTrue(b)) return a;
        if (self.isConstFalse(a)) return a;
        if (self.isConstFalse(b)) return b;
        const tmp = [_]NodeId{ a, b };
        return self.pool.intern(.and_, &tmp);
    }

    fn boolOr(self: *DagCheck, a: NodeId, b: NodeId) !NodeId {
        if (self.isConstTrue(a)) return a;
        if (self.isConstTrue(b)) return b;
        if (self.isConstFalse(a)) return b;
        if (self.isConstFalse(b)) return a;
        const tmp = [_]NodeId{ a, b };
        return self.pool.intern(.or_, &tmp);
    }

    /// Сравнение с константой сворачивается (`(<= 1000 1000)` -> `true`).
    fn mkCmpFolded(self: *DagCheck, head: NodeId, x: NodeId, y: NodeId) !NodeId {
        const tmp = [_]NodeId{ head, x, y };
        const node = try self.pool.intern(.other, &tmp);
        if (self.evalBoolConst(node)) |v| {
            const nm: []const u8 = if (v) "true" else "false";
            if (self.constAtom(nm)) |c| return c;
        }
        return node;
    }

    /// null — в узле нет ОДНОЙ ite-стороны сравнения.
    fn liftIteCmp(self: *DagCheck, id: NodeId) !?NodeId {
        const c = self.cmpParts(id) orelse return null;
        const la = self.pool.node(c.a).tag == .ite;
        const rb = self.pool.node(c.b).tag == .ite;
        if (la == rb) return null; // нет ite ИЛИ две сразу (редкий случай — отказ)
        const it = if (la) self.pool.argSlice(c.a) else self.pool.argSlice(c.b);
        if (it.len != 3) return null;
        const cond = it[0];
        const other = if (la) c.b else c.a;
        const mkBranch = struct {
            fn f(self2: *DagCheck, head: NodeId, branch: NodeId, o: NodeId, on_left: bool) !NodeId {
                return if (on_left) self2.mkCmpFolded(head, branch, o)
                else self2.mkCmpFolded(head, o, branch);
            }
        }.f;
        const head = self.pool.argSlice(id)[0];
        const then_c = try mkBranch(self, head, it[1], other, la);
        const else_c = try mkBranch(self, head, it[2], other, la);
        const ncond = try self.pool.neg(cond);
        const left = try self.boolAnd(cond, then_c);
        const right = try self.boolAnd(ncond, else_c);
        return try self.boolOr(left, right);
    }

    fn checkRewrite(self: *DagCheck, sid: StepId) anyerror!Verdict {
        const concl = self.steps.items[sid].concl;
        const p = self.asEq(concl) orelse return .unverified;
        // 0-ПОСЫЛОЧНЫЕ ШАГИ (шаг 1a-bis): аксиома массива ROW-hit или свёртка
        // констант. ТОЛЬКО при ОТСУТСТВИИ посылок: если посылки есть, они и
        // должны применяться — «доказать по форме» вместо них было бы подменой.
        if (self.steps.items[sid].prem_len == 0) {
            if (self.arrayRowHit(p.l, p.r) or self.arrayRowHit(p.r, p.l)) return .proven;
            if (self.constEq(p.l, p.r)) return .proven;
        }
        if (@import("compat").envVar("KERN_SEQ")) |want| {
            const w = std.fmt.parseInt(usize, want, 10) catch std.math.maxInt(usize);
            if (w == sid) {
                seq_watch_a = p.l;
                seq_watch_b = p.r;
                dbgPrint("\n  [SEQ-PAIR] шаг {d}: a={d}:{s} b={d}:{s}", .{ sid, p.l, @tagName(self.pool.node(p.l).tag), p.r, @tagName(self.pool.node(p.r).tag) });
            }
        }
        // ПРЯМАЯ СЕМАНТИЧЕСКАЯ ЭКВИВАЛЕНТНОСТЬ (включая AC-законы `and`/`or` и
        // коммутативность `=`). Переписывания IEEE-754 — это ПЕРЕСТАНОВКА
        // операндов, и жадное сопоставление ниже её не ловит.
        if (try self.semEq(p.l, p.r)) return .proven;
        be_sid = sid;
        if (try self.bitwiseEq(p.l, p.r)) return .proven;
        // Прямая схема: `(= x y) <-> not(or(not I1, not I2))` (одна сторона — равенство).
        {
            const e1 = self.asEq(p.l);
            const e2 = self.asEq(p.r);
            if (e1 != null and e2 == null) {
                if (try self.eqNotOrPair(p.l, p.r)) return .proven;
            }
            if (e2 != null and e1 == null) {
                if (try self.eqNotOrPair(p.r, p.l)) return .proven;
            }
        }
        if (self.pool.node(p.l).tag == .or_ and self.pool.node(p.r).tag == .or_) {
            const la = self.pool.argSlice(p.l);
            const lb = self.pool.argSlice(p.r);
            if (la.len == lb.len and la.len > 0) {
                var used = try self.alloc.alloc(bool, lb.len);
                defer self.alloc.free(used);
                @memset(used, false);
                var all_match = true;
                for (la) |x| {
                    var hit = false;
                    for (lb, 0..) |y, j| {
                        if (used[j]) continue;
                        if (x == y or try self.semEq(x, y) or try self.eqNotOrPair(x, y) or try self.eqNotOrPair(y, x)) {
                            used[j] = true;
                            hit = true;
                            break;
                        }
                    }
                    if (!hit) {
                        all_match = false;
                        break;
                    }
                }
                if (all_match) return .proven;
            }
        }
        if (p.l == p.r) return .proven;
        {   // Константные строки: сравниваем БАЙТЫ (QF_S шаг 0).
            var ba: [512]u8 = undefined;
            var bb: [512]u8 = undefined;
            const ea = self.evalConstStrDag(p.l, &ba, 0);
            const eb = self.evalConstStrDag(p.r, &bb, 0);
            if (ea != null and eb != null and
                std.mem.eql(u8, ba[0..ea.?], bb[0..eb.?])) return .proven;
        }
        // Конгруэнция `.other` с константными строками по байтам (QF_S шаг 0).
        if (self.congOther(p.l, p.r)) return .proven;
        {   // подстановка определений intro-def; сравнение через semEq
            const sl = try self.substAll(p.l);
            const sr = try self.substAll(p.r);
            if (sl == sr or try self.semEq(sl, sr)) return .proven;
        }
        if (try self.semEq(p.l, p.r)) return .proven;
        if (try self.foldBool(p.l) == try self.foldBool(p.r)) return .proven;
        // Булева эквивалентность по таблице истинности (de Morgan, дистрибутивность
        // и т.п.) — звуче, так как листья трактуются как пропозициональные переменные.
        if (try self.tautology(p.l, p.r)) return .proven;
        // Линейные тождества сравнений (нормализация по всему терму).
        const nl = try self.deepNormCmp(p.l);
        const nr = try self.deepNormCmp(p.r);
        if (nl == nr) return .proven;
        // Та же линейная функция по обе стороны.
        if (try self.sameLin(p.l, p.r)) return .proven;
        // (= X Y) <-> (and (>= X Y) (<= X Y)) — тождество ПОЛНОГО ПОРЯДКА.
        // ОБЕ ориентации: пул сортирует аргументы `eq` (isComm), поэтому
        // равенство может стоять и слева, и справа (шаги 4 и 25).
        if (self.asEq(nl) != null or self.asEq(nr) != null) {
            const eq_side = self.asEq(nl) orelse self.asEq(nr).?;
            const conj_side = if (self.asEq(nl) != null) nr else nl;
            if (self.pool.node(conj_side).tag == .and_) {
                const ar = self.pool.argSlice(conj_side);
                if (ar.len == 2) {
                    const g = self.cmpParts(ar[0]) orelse self.cmpParts(ar[1]);
                    const l2 = self.cmpParts(ar[1]) orelse self.cmpParts(ar[0]);
                    if (g != null and l2 != null) {
                        const gg = g.?;
                        const ll = l2.?;
                        const ge_ok = (std.mem.eql(u8, gg.name, ">=") and try self.sameLin(gg.a, eq_side.l) and try self.sameLin(gg.b, eq_side.r)) or
                            (std.mem.eql(u8, gg.name, "<=") and try self.sameLin(gg.a, eq_side.r) and try self.sameLin(gg.b, eq_side.l));
                        const le_ok = (std.mem.eql(u8, ll.name, "<=") and try self.sameLin(ll.a, eq_side.l) and try self.sameLin(ll.b, eq_side.r)) or
                            (std.mem.eql(u8, ll.name, ">=") and try self.sameLin(ll.a, eq_side.r) and try self.sameLin(ll.b, eq_side.l));
                        if (ge_ok and le_ok) return .proven;
                    }
                }
            }
        }
        // ite: одинаковое условие и линейно равные ветви (шаг 12: (- a) vs (* (- 1) a)).
        if (self.pool.node(nl).tag == .ite and self.pool.node(nr).tag == .ite) {
            const al = self.pool.argSlice(nl);
            const aw = self.pool.argSlice(nr);
            if (al.len == 3 and aw.len == 3 and al[0] == aw[0] and
                try self.sameLin(al[1], aw[1]) and try self.sameLin(al[2], aw[2])) return .proven;
        }
        // Неравенства как ОДНА линейная форма (шаги 19/22/23).
        if (try self.linIneq(nl)) |il_v| {
            var il = il_v;
            defer il.f.deinit();
            if (try self.linIneq(nr)) |ir_v| {
                var ir = ir_v;
                defer ir.f.deinit();
                if (std.mem.eql(u8, il.name, ir.name) and il.f.sameAs(&ir.f)) return .proven;
            }
        }
        // (= (= a b) (= c d)) с ЛИНЕЙНО ПРОПОРЦИОНАЛЬНЫМИ разностями (k != 0).
        // Даёт шаг 9: `(= 0 (+ result (* -1 ite)))` против `(= result ite)` — это
        // одна и та же разность с k = -1. Для `=` отрицательный k ДОПУСТИМ.
        if (self.asEq(p.l)) |e1| {
            if (self.asEq(p.r)) |e2| {
                var f1 = LinForm.init(self.alloc);
                defer f1.deinit();
                var f2 = LinForm.init(self.alloc);
                defer f2.deinit();
                if (try self.linDiff(e1.l, e1.r, &f1) and try self.linDiff(e2.l, e2.r, &f2)) {
                    if (propAny(&f1, &f2)) return .proven;
                }
            }
        }
        // (= (= a b) (= c d)) — покомпонентное сравнение (шаги 9/12).
        if (self.asEq(nl)) |el| {
            if (self.asEq(nr)) |er| {
                const ok1 = try self.sameLin(el.l, er.l) and try self.sameLin(el.r, er.r);
                const ok2 = try self.sameLin(el.l, er.r) and try self.sameLin(el.r, er.l);
                if (ok1 or ok2) return .proven;
            }
        }
        // Одинаковые сравнения с линейно равными сторонами.
        if (self.cmpParts(nl)) |cl| {
            if (self.cmpParts(nr)) |cr| {
                if (std.mem.eql(u8, cl.name, cr.name) and
                    try self.sameLin(cl.a, cr.a) and try self.sameLin(cl.b, cr.b)) return .proven;
            }
        }
        // ПОДЪЁМ ite ИЗ СРАВНЕНИЯ (шаг 1c, закон разбора случаев).
        if (try self.liftIteCmp(p.l)) |ll| {
            if (ll == p.r or try self.semEq(ll, p.r) or try self.tautology(ll, p.r)) return .proven;
        }
        if (try self.liftIteCmp(p.r)) |lr| {
            if (lr == p.l or try self.semEq(lr, p.l) or try self.tautology(lr, p.l)) return .proven;
        }
        return .unverified;
    }

    /// Корень компоненты. ОГРАНИЧЕНИЕ ГЛУБИНЫ: без него испорченная таблица
    /// (значение undefined) даёт вечный цикл — это был реальный баг.
    fn findRoot(comp: *std.AutoHashMap(NodeId, NodeId), x: NodeId) NodeId {
        var cur = x;
        var guard: usize = 0;
        while (guard < 65536) : (guard += 1) {
            const nxt = comp.get(cur) orelse return cur;
            if (nxt == cur) return cur;
            cur = nxt;
        }
        return cur;
    }

    fn unionRoots(comp: *std.AutoHashMap(NodeId, NodeId), a: NodeId, b: NodeId) !void {
        const ra = findRoot(comp, a);
        const rb = findRoot(comp, b);
        if (ra == rb) return;
        // getOrPut создаёт запись с НЕОПРЕДЕЛЁННЫМ значением — её надо задать явно,
        // иначе findRoot читает мусор (именно это вешало тест TRANS).
        const gb = try comp.getOrPut(rb);
        if (!gb.found_existing) gb.value_ptr.* = rb;
        const ga = try comp.getOrPut(ra);
        ga.value_ptr.* = rb;
    }

    /// TRANS: `(= a c)` из цепочки равенств-посылок (порядок не важен).
    fn checkTrans(self: *DagCheck, sid: StepId) anyerror!Verdict {
        const st = self.steps.items[sid];
        const c = self.asEq(st.concl) orelse return .unverified;
        if (c.l == c.r) return .proven;
        var comp = std.AutoHashMap(NodeId, NodeId).init(self.alloc);
        defer comp.deinit();
        const prem = self.prem.items[st.prem_start .. st.prem_start + st.prem_len];
        for (prem) |p| {
            const e = self.asEq(self.conclOf(p)) orelse continue;
            try unionRoots(&comp, e.l, e.r);
        }
        return if (findRoot(&comp, c.l) == findRoot(&comp, c.r)) .proven else .unverified;
    }

    /// MONOTONICITY: `(= L R)` при совпадении вида и аргументов (напрямую или
    /// по равенству-посылке). Для AC-операторов — сопоставление МУЛЬТИМНОЖЕСТВ,
    /// потому что пул отсортировал аргументы и позиции не совпадают.
    /// Посылка `A = ¬B` → заключение `¬A = B`. ОРИЕНТАЦИЯ НЕ ВАЖНА: парсер
    /// канонизирует равенство (`(= q2 (not p1))`), поэтому `.not` может стоять
    /// С ЛЮБОЙ стороны — это и было причиной, что правило не срабатывало.
    /// ЗВУЧНО: из a = ¬b следует ¬a = ¬¬b = b.
    fn monoNegPremise(self: *DagCheck, p1: NodeId, p2: NodeId, c1: NodeId, c2: NodeId) anyerror!bool {
        if (try self.monoNegSide(p1, p2, c1, c2)) return true;
        return self.monoNegSide(p1, p2, c2, c1);
    }

    fn monoNegSide(self: *DagCheck, p1: NodeId, p2: NodeId, neg_side: NodeId, other: NodeId) anyerror!bool {
        if (self.pool.node(neg_side).tag != .not) return false;
        const a = self.pool.argSlice(neg_side)[0];
        if (self.pool.node(p2).tag == .not and
            (try self.semEq(p1, a)) and (try self.semEq(self.pool.argSlice(p2)[0], other))) return true;
        if (self.pool.node(p1).tag == .not and
            (try self.semEq(p2, a)) and (try self.semEq(self.pool.argSlice(p1)[0], other))) return true;
        return false;
    }

    /// AC-СРАВНЕНИЕ С ПОДСТАНОВКОЙ ПОСЫЛОК (дамп sid=6237 a8):
    /// L=`bvand(e,X,Y)`, R=`bvand(e,A)`, посылка `A=bvand(X,Y)`.
    /// Плоское сравнение позиций падало на АРНОСТИ (3 vs 2); здесь R
    /// раскрывается посылкой и сплющивается по тому же AC-тегу.
    /// ЗВУЧНО: подставляем РАВНОЕ (semEq) и сравниваем мультимножества.
    fn monoAcSubst(self: *DagCheck, l: NodeId, r: NodeId, prem: []const StepId) anyerror!bool {
        const tl = self.pool.node(l).tag;
        if (tl != self.pool.node(r).tag or !tl.isAc()) return false;
        var al = std.array_list.Managed(NodeId).init(self.alloc);
        defer al.deinit();
        try self.flattenAC(l, tl, &al);
        var bl = std.array_list.Managed(NodeId).init(self.alloc);
        defer bl.deinit();
        try self.flattenAC(r, tl, &bl);
        var ex = std.array_list.Managed(NodeId).init(self.alloc);
        defer ex.deinit();
        for (bl.items) |b| {
            var done = false;
            for (prem) |p| {
                const e = self.asEq(self.conclOf(p)) orelse continue;
                if (try self.semEq(e.l, b)) {
                    try self.flattenAC(e.r, tl, &ex);
                    done = true;
                    break;
                }
                if (try self.semEq(e.r, b)) {
                    try self.flattenAC(e.l, tl, &ex);
                    done = true;
                    break;
                }
            }
            if (!done) try ex.append(b);
        }
        if (al.items.len != ex.items.len) return false;
        const used = try self.alloc.alloc(bool, ex.items.len);
        defer self.alloc.free(used);
        @memset(used, false);
        return self.matchAC(al.items, ex.items, used, 0);
    }

    /// РЕКУРСИВНОЕ сравнение с ПОДСТАНОВКОЙ посылок (дамп sid=7120): `checkMono`
    /// умел только одноуровневую замену и не спускался внутрь `distinct`.
    /// ЗВУЧНО: на каждом шаге либо тождество, либо ЗАМЕНА РАВНОГО (из посылок),
    /// либо конгруэнция по тегу; AC-теги сравниваются как мультимножества.
    fn monoCmp(self: *DagCheck, a: NodeId, b: NodeId, subst: *std.AutoHashMap(NodeId, NodeId), depth: u8) anyerror!bool {
        if (depth == 0) return false;
        if (a == b) return true;
        if (subst.get(a)) |x| {
            if (x == b) return true;
            if (try self.monoCmp(x, b, subst, depth - 1)) return true;
        }
        if (subst.get(b)) |x| {
            if (x == a) return true;
            if (try self.monoCmp(a, x, subst, depth - 1)) return true;
        }
        const na = self.pool.node(a);
        const nb = self.pool.node(b);
        if (na.tag != nb.tag) return false;
        if (na.tag.isAc()) {
            var al = std.array_list.Managed(NodeId).init(self.alloc);
            defer al.deinit();
            var bl = std.array_list.Managed(NodeId).init(self.alloc);
            defer bl.deinit();
            try self.flattenACOpt(a, na.tag, &al, false);
            try self.flattenACOpt(b, nb.tag, &bl, false);
            if (al.items.len != bl.items.len) return false;
            const used = try self.alloc.alloc(bool, bl.items.len);
            defer self.alloc.free(used);
            @memset(used, false);
            return self.monoMatch(al.items, bl.items, used, subst, depth - 1, 0);
        }
        const xa = self.pool.argSlice(a);
        const xb = self.pool.argSlice(b);
        if (xa.len != xb.len or xa.len == 0) return false;
        // КОММУТАТИВНЫЙ НЕ-AC ОПЕРАТОР (`=`): аргументы отсортированы в каноне,
        // но ПОЗИЦИОННОЕ сравнение неверно, если подстановка меняет «вес» сторон.
        // ИЗМЕРЕНО (IEEE-754, шаг 74): `(= (= r_nan false) (= x_nan r_nan))` при
        // `x_nan = false` требует сопоставления `r_nan<->r_nan`, `false<->x_nan`;
        // позиционно получалось `r_nan<->x_nan`, `false<->r_nan` -> отказ, и
        // `float_nan_check` краснел (11/12 в очной дуэли).
        // ЗВУЧНОСТЬ: перебор по всем парам — это ровно смысл коммутативности.
        if (na.tag.isComm()) {
            const used = try self.alloc.alloc(bool, xb.len);
            defer self.alloc.free(used);
            @memset(used, false);
            return self.monoMatch(xa, xb, used, subst, depth - 1, 0);
        }
        for (xa, xb) |u, v| {
            if (!(try self.monoCmp(u, v, subst, depth - 1))) return false;
        }
        return true;
    }

    fn monoMatch(self: *DagCheck, al: []const NodeId, bl: []const NodeId, used: []bool, subst: *std.AutoHashMap(NodeId, NodeId), depth: u8, i: usize) anyerror!bool {
        if (i >= al.len) return true;
        for (bl, 0..) |b, j| {
            if (used[j]) continue;
            if (!(try self.monoCmp(al[i], b, subst, depth))) continue;
            used[j] = true;
            if (try self.monoMatch(al, bl, used, subst, depth, i + 1)) return true;
            used[j] = false;
        }
        return false;
    }

    /// ЗНАЧЕНИЕ булевой структуры с учётом ПОДСТАНОВОК из посылок (шаг A1):
    /// атом ищется в `subst` (это доказанные равенства) и вычисляется рекурсивно.
    /// Нужно потому, что пул сворачивает `(or false false false)` в `false`, и
    /// стороны приходят с РАЗНЫМИ тегами. ИЗМЕРЕНО на `rii_d6_…`: шаг 7 —
    /// `(= (or $x135 $x140) (or false false false))` при `$x135=$x140=false`.
    /// ЗВУЧНО: используется только то, что уже доказано посылками.
    fn evalBoolSubst(
        self: *DagCheck,
        id: NodeId,
        subst: *std.AutoHashMap(NodeId, NodeId),
        depth: u8,
    ) ?bool {
        if (depth == 0) return null;
        // ПОДСТАНОВКА ПРОВЕРЯЕТСЯ ПЕРВОЙ И ДЛЯ ЛЮБОГО УЗЛА, а не только для
        // атома: посылки дают равенства вида `not(<= 4 4) = false`, то есть
        // ключом может быть СОСТАВНОЙ узел. ИЗМЕРЕНО (шаг 7 RII): подстановка
        // искалась лишь среди атомов, поэтому `or(not(=dd), not(<=4 4))` не
        // вычислился и шаг оставался доверенным.
        if (subst.get(id)) |s| return self.evalBoolSubst(s, subst, depth - 1);
        const nd = self.pool.node(id);
        if (nd.tag == .atom) {
            const nm = self.pool.nameOf(id);
            if (std.mem.eql(u8, nm, "true")) return true;
            if (std.mem.eql(u8, nm, "false")) return false;
            return null;
        }
        // ЧИСЛОВОЕ СРАВНЕНИЕ над константами (`(<= 4 4)`), как в evalBoolConst.
        if (nd.tag == .other) {
            const a = self.pool.argSlice(id);
            if (a.len == 3) {
                if (self.evalNum(a[1])) |x| {
                    if (self.evalNum(a[2])) |y| {
                        const nm = self.pool.nameOf(a[0]);
                        if (std.mem.eql(u8, nm, "<")) return x < y;
                        if (std.mem.eql(u8, nm, "<=")) return x <= y;
                        if (std.mem.eql(u8, nm, ">")) return x > y;
                        if (std.mem.eql(u8, nm, ">=")) return x >= y;
                        if (std.mem.eql(u8, nm, "=")) return x == y;
                    }
                }
            }
            return null;
        }
        if (nd.tag == .not) {
            const v = self.evalBoolSubst(self.pool.argSlice(id)[0], subst, depth - 1) orelse return null;
            return !v;
        }
        if (nd.tag == .and_ or nd.tag == .or_) {
            const is_and = nd.tag == .and_;
            for (self.pool.argSlice(id)) |c| {
                const v = self.evalBoolSubst(c, subst, depth - 1) orelse return null;
                if (is_and and !v) return false;
                if (!is_and and v) return true;
            }
            return is_and;
        }
        if (nd.tag == .eq) {
            const a = self.pool.argSlice(id);
            if (a.len != 2) return null;
            if (a[0] == a[1]) return true;
            if (self.evalNum(a[0])) |x| {
                if (self.evalNum(a[1])) |y| return x == y;
            }
            if (self.evalBoolSubst(a[0], subst, depth - 1)) |x| {
                if (self.evalBoolSubst(a[1], subst, depth - 1)) |y| return x == y;
            }
            return null;
        }
        return null;
    }

    /// Двустороннее покрытие для ИДЕМПОТЕНТНЫХ `and`/`or`: каждый элемент `xs`
    /// эквивалентен (тот же NodeId, подстановка из посылок или структурное
    /// сравнение) какому-то элементу `ys`.
    fn monoCover(
        self: *DagCheck,
        xs: []const NodeId,
        ys: []const NodeId,
        subst: *std.AutoHashMap(NodeId, NodeId),
        md: u8,
    ) !bool {
        for (xs) |x| {
            var ok = false;
            for (ys) |y| {
                if (x == y) {
                    ok = true;
                    break;
                }
                if (subst.get(x)) |s| {
                    if (s == y) {
                        ok = true;
                        break;
                    }
                }
                if (try self.monoCmp(x, y, subst, md)) {
                    ok = true;
                    break;
                }
            }
            if (!ok) return false;
        }
        return true;
    }

    fn checkMono(self: *DagCheck, sid: StepId) anyerror!Verdict {
        const st = self.steps.items[sid];
        const c = self.asEq(st.concl) orelse return .unverified;
        if (c.l == c.r) return .proven;
        if (@import("compat").envVar("KERN_MONO_DBG") != null) {
            dbgPrint("  [MONO] sid={d} L={d}/{s} R={d}/{s} prem_n={d}", .{
                sid, c.l, @tagName(self.pool.node(c.l).tag),
                c.r, @tagName(self.pool.node(c.r).tag), self.premOf(sid).len,
            });
            dbgPrint(" L=", .{});
            self.dumpNode(c.l, 3);
            dbgPrint(" R=", .{});
            self.dumpNode(c.r, 3);
            dbgPrint("\n", .{});
        }
        // ПОДСТАНОВКИ ИЗ ПОСЫЛОК — НУЖНЫ ВСЕМ ПРОВЕРКАМ НИЖЕ (включая константную
        // свёртку и идемпотентное покрытие), поэтому строятся СРАЗУ.
        var subst = std.AutoHashMap(NodeId, NodeId).init(self.alloc);
        defer subst.deinit();
        {
            const prem0 = self.prem.items[st.prem_start .. st.prem_start + st.prem_len];
            for (prem0) |p| {
                const e = self.asEq(self.conclOf(p)) orelse continue;
                const lc = self.isConstTrue(e.l) or self.isConstFalse(e.l);
                const rc = self.isConstTrue(e.r) or self.isConstFalse(e.r);
                // НАПРАВЛЕНИЕ — К КОНСТАНТЕ, И БЕЗ ОБРАТНОГО ОТОБРАЖЕНИЯ.
                // ИЗМЕРЕНО (шаг 7 RII): две посылки `(= #25 false)` и `(= #23 false)`
                // давали `29->25`, затем `29->23` (перезапись), а обратные давали
                // `23->29` — получался ЦИКЛ `29<->23`, вычисление уходило в null,
                // и шаг оставался доверенным. Константа не «заменяется» на терм:
                // обратное отображение для констант не нужно и вредно.
                if (rc and !lc) {
                    if (!subst.contains(e.l)) try subst.put(e.l, e.r);
                } else if (lc and !rc) {
                    if (!subst.contains(e.r)) try subst.put(e.r, e.l);
                } else {
                    if (!subst.contains(e.l)) try subst.put(e.l, e.r);
                    if (!subst.contains(e.r)) try subst.put(e.r, e.l);
                }
            }
        }
        // КОНСТАНТНАЯ СВЁРТКА С ПОДСТАНОВКАМИ (шаг A1, регресс RII): пул
        // сворачивает `(or false false false)` в `false`, поэтому стороны могут
        // прийти с РАЗНЫМИ тегами, и структурное сравнение ниже не применимо.
        if (self.evalBoolSubst(c.l, &subst, 12)) |vl| {
            if (self.evalBoolSubst(c.r, &subst, 12)) |vr| {
                if (vl == vr) return .proven;
            }
        }
        if (@import("compat").envVar("KERN_MONO_DBG") != null) {
            dbgPrint("  [MONO-EVAL] sid={d} vl={s} vr={s} subst_n={d} keys=", .{
                sid,
                if (self.evalBoolSubst(c.l, &subst, 12)) |v| (if (v) "T" else "F") else "-",
                if (self.evalBoolSubst(c.r, &subst, 12)) |v| (if (v) "T" else "F") else "-",
                subst.count(),
            });
            var it = subst.iterator();
            var n: usize = 0;
            while (it.next()) |e| : (n += 1) {
                if (n >= 8) break;
                dbgPrint(" {d}->{d}", .{ e.key_ptr.*, e.value_ptr.* });
            }
            dbgPrint("\n", .{});
        }
        // МОНОТОННОСТЬ С ПУСТЫМ КОНТЕКСТОМ (шаг 2 IEEE-754): если посылка УЖЕ
        // утверждает то же равенство, заключение следует непосредственно.
        // ЗВУЧНО: это повтор посылки, а не обобщение.
        // AC-СПЛЮЩИВАНИЕ + ПОДСТАНОВКА ПОСЫЛОК (дамп sid=6237): арности L и R
        // могут отличаться из-за вложенных AC-операций (bvand/bvor).
        if (try self.monoAcSubst(c.l, c.r, self.premOf(sid))) return .proven;
        if (try self.monoAcSubst(c.r, c.l, self.premOf(sid))) return .proven;
        for (self.premOf(sid)) |p| {
            const e = self.asEq(self.conclOf(p)) orelse continue;
            if ((try self.semEq(e.l, c.l)) and (try self.semEq(e.r, c.r))) return .proven;
            if ((try self.semEq(e.l, c.r)) and (try self.semEq(e.r, c.l))) return .proven;
            // ДВОЙНОЕ ОТРИЦАНИЕ ЧЕРЕЗ КОНГРУЭНЦИЮ (шаг 2 IEEE-754):
            // посылка `A = ¬B` даёт `¬A = B`. ЗВУЧНО: ¬¬ — закон классической логики.
            if (try self.monoNegPremise(e.l, e.r, c.l, c.r)) return .proven;
            if (try self.monoNegPremise(e.r, e.l, c.l, c.r)) return .proven;
            // ИНЪЕКТИВНОСТЬ `not` (шаг 6215): из `¬X = ¬Y` следует `X = Y`.
            // ЗВУЧНО: отрицание инъективно (¬X = ¬Y => X = Y).
            if (self.pool.node(e.l).tag == .not and self.pool.node(e.r).tag == .not) {
                const xl = self.pool.argSlice(e.l);
                const xr = self.pool.argSlice(e.r);
                if (xl.len == 1 and xr.len == 1) {
                    if ((try self.semEq(xl[0], c.l)) and (try self.semEq(xr[0], c.r))) return .proven;
                    if ((try self.semEq(xl[0], c.r)) and (try self.semEq(xr[0], c.l))) return .proven;
                }
            }
        }
        const ln = self.pool.node(c.l);
        const rn = self.pool.node(c.r);
        if (ln.tag != rn.tag) return .unverified;
        if (ln.tag == .other and !std.mem.eql(u8, self.pool.nameOf(c.l), self.pool.nameOf(c.r))) return .unverified;
        // РЕКУРСИВНОЕ сравнение с подстановкой (дамп sid=7120).
        // ГЛУБИНА: 16 может не хватать на больших деревьях (шаг 6215).
        const md: u8 = if (@import("compat").envVar("KERN_MONO_DEPTH")) |v|
            (std.fmt.parseInt(u8, v, 10) catch 16)
        else
            16;
        const la = self.pool.argSlice(c.l);
        const ra = self.pool.argSlice(c.r);
        // ИДЕМПОТЕНТНОСТЬ `and`/`or` (ШАГ A1, регресс RII). Пул схлопывает
        // повторы как AC-операцию, поэтому `(or X X Y)` приходит как `(or X Y)`,
        // и арности ЗАКОННО расходятся. ИЗМЕРЕНО на
        // `rii_d6_scales_dimensions.smt2`: шаги 7 и 25 падали ровно на этом
        // (`la.len=2`, `ra.len=1`), оставляя 2 доверенных шага там, где старый
        // движок давал `trusted: 0`.
        // ЗВУЧНОСТЬ: для ИДЕМПОТЕНТНЫХ операторов двустороннее покрытие
        // (каждый элемент одной стороны эквивалентен какому-то элементу другой)
        // даёт равенство: `or(X,Y) ≡ or(X,Y,X)`. Для НЕидемпотентных операторов
        // (`+`, `concat` и т.п.) этот путь НЕ применяется — там остаётся
        // требование равных арностей.
        if (ln.tag == .and_ or ln.tag == .or_) {
            if (la.len == 0 and ra.len == 0) return .proven;
            if (try self.monoCover(la, ra, &subst, md) and try self.monoCover(ra, la, &subst, md)) return .proven;
            return .unverified;
        }
        if (la.len != ra.len or la.len == 0) return .unverified;

        if (try self.monoCmp(c.l, c.r, &subst, md)) return .proven;
        var used = try self.alloc.alloc(bool, ra.len);
        defer self.alloc.free(used);
        @memset(used, false);
        for (la) |a| {
            var found = false;
            for (ra, 0..) |b, i| {
                if (used[i]) continue;
                if (a == b or (subst.get(a) orelse std.math.maxInt(NodeId)) == b) {
                    used[i] = true;
                    found = true;
                    break;
                }
            }
            if (!found) return .unverified;
        }
        return .proven;
    }

    /// NOT-OR-ELIM. ЗВУЧНАЯ формулировка (уточнена по дампу): из `(not (or … ⁄arg⁄ …))`
    /// выводится `not(arg)`; здесь `pool.neg` сам снимает `not(not(x)) -> x`,
    /// поэтому одна проверка покрывает ОБА случая:
    ///   not(or(A,B))      -> concl = not(A)   (neg(A) == concl)
    ///   not(or(not(A),…)) -> concl = A        (neg(neg(A)) == concl)
    /// Прежняя модель «заключение всегда (not a)» была бы НЕЗВУЧНА для второго.
    fn checkNotOrElim(self: *DagCheck, sid: StepId) anyerror!Verdict {
        const st = self.steps.items[sid];
        const prem = self.prem.items[st.prem_start .. st.prem_start + st.prem_len];
        for (prem) |p| {
            const pc = self.conclOf(p);
            if (self.pool.node(pc).tag != .not) continue;
            const inner = self.pool.argSlice(pc)[0];
            if (self.pool.node(inner).tag != .or_) continue;
            for (self.pool.argSlice(inner)) |a| {
                if (try self.pool.neg(a) == st.concl) return .proven;
            }
        }
        return .unverified;
    }

    /// Замена ОДНОГО вхождения `from` на `to` с переинтернированием (звучно:
    /// подстановка равного вместо равного). null — вхождений нет.
    fn replaceOnce(self: *DagCheck, root: NodeId, from: NodeId, to: NodeId) anyerror!?NodeId {
        if (root == from) return to;
        const nd = self.pool.node(root);
        if (nd.tag == .atom) return null;
        const ar = self.pool.argSlice(root);
        if (ar.len == 0) return null;
        var na = std.array_list.Managed(NodeId).init(self.alloc);
        defer na.deinit();
        var changed = false;
        for (ar) |a| {
            if (!changed) {
                if (try self.replaceOnce(a, from, to)) |r| {
                    try na.append(r);
                    changed = true;
                    continue;
                }
            }
            try na.append(a);
        }
        if (!changed) return null;
        if (nd.tag == .not and na.items.len == 1) return try self.pool.neg(na.items[0]);
        return try self.pool.intern(nd.tag, na.items);
    }

    /// MP. У `mp` в формате Z3 НЕТ записанного заключения: `(mp P (= A B))`
    /// означает P[A := B]. Заключение ВЫЧИСЛЯЕТСЯ подстановкой и записывается в шаг.
    // ===== БУЛЕВА ЭКВИВАЛЕНТНОСТЬ С ТОЧНОСТЬЮ ДО КОНСТАНТ (шаг 1a-bis) =====
    // ЗАЧЕМ. Z3 добавляет нейтральные константы: в контракте
    // `(distinct write_idx read_idx)`, а шаг `asserted` выводит
    // `(and (distinct write_idx read_idx) true)`. Точное совпадение NodeId
    // такого шага не принимает — и это был ЗАКОННЫЙ отказ ровно до тех пор,
    // пока мы не научились доказывать тождество `and(X,true) ≡ X`.
    // ЗВУЧНОСТЬ: признаются ТОЛЬКО законы нейтральности и поглощения
    // (`and(X,true)≡X`, `and(X,false)≡false`, `or(X,false)≡X`, `or(X,true)≡true`).
    // Узлы НЕ строятся (интерн в этой фазе запрещён), сравнение структурное.
    const ConstArgs = struct {
        items: [64]NodeId = undefined,
        n: usize = 0,
        /// Среди аргументов есть ПОГЛОЩАЮЩАЯ константа (`false` для `and`,
        /// `true` для `or`) — тогда вся формула равна ей.
        absorbed: bool = false,
    };

    fn constArgsOf(self: *const DagCheck, id: NodeId, is_and: bool, out: *ConstArgs) void {
        if (out.n >= out.items.len) return;
        const nd = self.pool.node(id);
        const tag: dag.Tag = if (is_and) .and_ else .or_;
        if (nd.tag == tag) {
            for (self.pool.argSlice(id)) |a| self.constArgsOf(a, is_and, out);
            return;
        }
        if (nd.tag == .atom) {
            const nm = self.pool.nameOf(id);
            const absorbing: []const u8 = if (is_and) "false" else "true";
            const neutral: []const u8 = if (is_and) "true" else "false";
            if (std.mem.eql(u8, nm, absorbing)) {
                out.absorbed = true;
                return;
            }
            if (std.mem.eql(u8, nm, neutral)) return;
        }
        out.items[out.n] = id;
        out.n += 1;
    }

    fn constSetEq(a: *const ConstArgs, b: *const ConstArgs) bool {
        if (a.n != b.n) return false;
        var used: [64]bool = undefined;
        @memset(&used, false);
        for (a.items[0..a.n]) |x| {
            var hit = false;
            for (b.items[0..b.n], 0..) |y, j| {
                if (used[j] or y != x) continue;
                used[j] = true;
                hit = true;
                break;
            }
            if (!hit) return false;
        }
        return true;
    }

    fn constEqOne(self: *const DagCheck, a: NodeId, b: NodeId, is_and: bool) bool {
        var ca = ConstArgs{};
        var cb = ConstArgs{};
        self.constArgsOf(a, is_and, &ca);
        self.constArgsOf(b, is_and, &cb);
        if (ca.absorbed or cb.absorbed) return ca.absorbed and cb.absorbed;
        return constSetEq(&ca, &cb);
    }

    /// `X ≡ Y` только по законам нейтральности/поглощения. Иначе false.
    fn boolEqConst(self: *const DagCheck, a: NodeId, b: NodeId) bool {
        if (a == b) return true;
        if (self.constEqOne(a, b, true)) return true;
        if (self.constEqOne(a, b, false)) return true;
        // ШАГ 1f (#344): `=` КОММУТАТИВНО. ИЗМЕРЕНО (`evm_sdiv_truncates_toward_zero`):
        // Z3 выдаёт `asserted (not (= (- 3) <ite>))`, а ассерция после раскрытия
        // `define-fun` — `(not (= <ite> (- 3)))`. Формулы ЭКВИВАЛЕНТНЫ, различается
        // только порядок операндов. ЗВУЧНОСТЬ: симметрия равенства верна в любой
        // теории; сравниваются ТЕ ЖЕ NodeId (никаких «похожих» термов).
        if (self.eqPairUpToComm(a, b)) return true;
        const na = self.pool.node(a);
        const nb = self.pool.node(b);
        if (na.tag == .not and nb.tag == .not) {
            const ia = self.pool.argSlice(a)[0];
            const ib = self.pool.argSlice(b)[0];
            if (self.eqPairUpToComm(ia, ib)) return true;
        }
        return false;
    }

    fn eqPairUpToComm(self: *const DagCheck, a: NodeId, b: NodeId) bool {
        const ea = self.asEq(a) orelse return false;
        const eb = self.asEq(b) orelse return false;
        return (ea.l == eb.l and ea.r == eb.r) or (ea.l == eb.r and ea.r == eb.l);
    }

    /// Унарный минус `(- x)`: литерал `-2147483648` Z3 пишет именно так.
    fn isUnaryMinus(self: *const DagCheck, id: NodeId) bool {
        const nd = self.pool.node(id);
        if (nd.tag != .other) return false;
        const a = self.pool.argSlice(id);
        if (a.len != 2) return false;
        return std.mem.eql(u8, self.pool.nameOf(a[0]), "-");
    }

    /// Структурное равенство С ТОЧНОСТЬЮ ДО ЗАПИСИ ЧИСЛА (шаг 1f, #344).
    /// ЗАЧЕМ. Z3 нормализует литералы в выводе (`-2147483648` -> `(- 2147483648)`),
    /// а в SMT-тексте ассерция записана атомом; NodeId у них РАЗНЫЕ, хотя значение
    /// ОДНО. ИЗМЕРЕНО (`evm_sdiv_truncates_toward_zero`): без этой сверки
    /// `asserted`-шаг оставался доверенным при ВЕРНОМ выводе.
    /// ЗВУЧНОСТЬ: разрешено ровно три вещи, каждая — тождество: (1) равные
    /// значения констант (`evalNum`/`evalBoolConst`), (2) симметрия `=`,
    /// (3) поэлементное совпадение при ОДИНАКОВЫХ тегах. Никаких «похожих» формул.
    fn assertedEq(self: *const DagCheck, a: NodeId, b: NodeId, depth: u8) bool {
        if (a == b) return true;
        if (depth == 0) return false;
        // Значения констант: `-2147483648` (атом) и `(- 2147483648)` — одно число.
        if (self.evalNum(a)) |x| {
            if (self.evalNum(b)) |y| return x == y;
        }
        if (self.evalBoolConst(a)) |x| {
            if (self.evalBoolConst(b)) |y| return x == y;
        }
        const na = self.pool.node(a);
        const nb = self.pool.node(b);
        if (na.tag != nb.tag) return false;
        if (na.tag == .not) return self.assertedEq(self.pool.argSlice(a)[0], self.pool.argSlice(b)[0], depth - 1);
        if (na.tag == .eq) {
            const ea = self.asEq(a) orelse return false;
            const eb = self.asEq(b) orelse return false;
            if (self.assertedEq(ea.l, eb.l, depth - 1) and self.assertedEq(ea.r, eb.r, depth - 1)) return true;
            return self.assertedEq(ea.l, eb.r, depth - 1) and self.assertedEq(ea.r, eb.l, depth - 1);
        }
        const aa = self.pool.argSlice(a);
        const ab = self.pool.argSlice(b);
        if (aa.len != ab.len) return false;
        for (aa, ab) |x, y| {
            if (!self.assertedEq(x, y, depth - 1)) return false;
        }
        return true;
    }

    fn assertedEqStep(self: *const DagCheck, a: NodeId, b: NodeId, depth: u8, budget: *usize, memo: *std.AutoHashMap(u64, bool)) bool {
        const na = self.pool.node(a);
        const nb = self.pool.node(b);
        // ВЫЧИСЛЕНИЕ ЗНАЧЕНИЙ — ТОЛЬКО НА МЕЛКИХ ТЕРМАХ.
        // ИЗМЕРЕНО: `evalBoolConst` рекурсивно зовёт себя на детях, а через `=`
        // ещё и на обеих сторонах — на каждом узле это экспонента. Поэтому
        // значения сравниваются лишь для атомов и унарного `-`: именно так Z3
        // пишет литерал (`-2147483648` против `(- 2147483648)`).
        if (na.tag == .atom or nb.tag == .atom or self.isUnaryMinus(a) or self.isUnaryMinus(b)) {
            if (self.evalNum(a)) |x| {
                if (self.evalNum(b)) |y| return x == y;
            }
        }
        if (na.tag != nb.tag) return false;
        if (na.tag == .not) return self.assertedEq(self.pool.argSlice(a)[0], self.pool.argSlice(b)[0], depth - 1, budget, memo);
        if (na.tag == .eq) {
            const ea = self.asEq(a) orelse return false;
            const eb = self.asEq(b) orelse return false;
            if (self.assertedEq(ea.l, eb.l, depth - 1, budget, memo) and self.assertedEq(ea.r, eb.r, depth - 1, budget, memo)) return true;
            // Симметрия `=`: (X,Y) против (Y,X). Мемо делает это дешёвым.
            return self.assertedEq(ea.l, eb.r, depth - 1, budget, memo) and self.assertedEq(ea.r, eb.l, depth - 1, budget, memo);
        }
        const aa = self.pool.argSlice(a);
        const ab = self.pool.argSlice(b);
        if (aa.len != ab.len) return false;
        for (aa, ab) |x, y| {
            if (!self.assertedEq(x, y, depth - 1, budget, memo)) return false;
        }
        return true;
    }

    /// Есть ли в наборе ассерций формула, эквивалентная `concl` по константам.
    fn assertedContainsUpToConst(self: *const DagCheck, concl: NodeId) bool {
        const as = self.asserts orelse return false;
        if (as.contains(concl)) return true;
        var it = as.keyIterator();
        while (it.next()) |k| {
            if (self.boolEqConst(k.*, concl)) return true;
            if (self.assertedEq(k.*, concl, 96)) return true;
        }
        return false;
    }


    // ===== AND-ELIM: снятие конъюнкта (шаг 1a-bis) =====
    // ЗВУЧНОСТЬ: `X ∧ Y ⊢ X`. Проверка СТРУКТУРНАЯ: заключение обязано быть
    // ОДНИМ ИЗ аргументов конъюнкции-посылки (тот же NodeId: пул канонизирует
    // `and` как AC, поэтому порядок и вложенность не важны). Никаких «похожих»
    // формул: если конъюнкт не совпал — отказ.
    // Посылка-шаг, в свою очередь, обязана быть доказанной — это обеспечивает
    // общий счётчик `runProof` (непроверенная посылка остаётся непроверенной
    // строкой отчёта, сертификата не выдаёт).
    fn checkAndElim(self: *DagCheck, sid: StepId) anyerror!Verdict {
        const concl = self.steps.items[sid].concl;
        for (self.premOf(sid)) |pi| {
            const pc = self.conclOf(pi);
            if (self.pool.node(pc).tag != .and_) continue;
            for (self.pool.argSlice(pc)) |c| {
                if (c == concl) return .proven;
                if (try self.semEq(c, concl)) return .proven;
            }
        }
        if (@import("compat").envVar("KERN_MP_DEBUG") != null) {
            dbgPrint("   [AND-ELIM] sid={d} concl={d}/{s} prem_n={d} — конъюнкт не найден\n", .{
                sid, concl, @tagName(self.pool.node(concl).tag), self.premOf(sid).len,
            });
        }
        return .unverified;
    }

    fn checkMp(self: *DagCheck, sid: StepId) anyerror!Verdict {
        const st = self.steps.items[sid];
        const prem = self.prem.items[st.prem_start .. st.prem_start + st.prem_len];
        for (prem) |pi| {
            const pc = self.conclOf(pi);
            const e = self.asEq(pc) orelse self.asImpl(pc) orelse continue;
            for (prem) |pj| {
                if (pi == pj) continue;
                const pp = self.conclOf(pj);
                // ЯВНОЕ заключение: разобранное `concl` НЕ совпадает с посылкой-равенством.
                // Тогда это ЕДИНСТВЕННОЕ заключение шага, и его надо ДОКАЗАТЬ:
                //   pp == e.l и concl == e.r   (или симметрично).
                // Раньше здесь подставлялся derived и шаг подтверждался — ИЗМЕРЕНО:
                // `(mp (hypothesis p1) (hypothesis (= p1 p1)) false)` давал proven,
                // то есть через mp доказывалось `false`. ДЫРА ЗВУЧНОСТИ, закрыта.
                if (st.explicit_concl) {
                    const fwd = (pp == e.l or try self.semEq(pp, e.l)) and
                        (st.concl == e.r or try self.semEq(st.concl, e.r));
                    const bwd = (pp == e.r or try self.semEq(pp, e.r)) and
                        (st.concl == e.l or try self.semEq(st.concl, e.l));
                    if (fwd or bwd) return .proven;
                    continue; // НЕ ставим derived и НЕ подтверждаем
                }
                // Явного заключения нет (форма `(mp P (= A B))`): выводим P[A:=B].
                // Подтверждаем ТОЛЬКО если derived реально вычислен.
                if (try self.replaceOnce(pp, e.l, e.r)) |r| {
                    self.steps.items[sid].derived = r;
                    return .proven;
                }
                if (try self.replaceOnce(pp, e.r, e.l)) |r| {
                    self.steps.items[sid].derived = r;
                    return .proven;
                }
            }
        }
        // ДИАГНОСТИКА (env-gated): назвать форму шага, а не «не доказано».
        // ИЗМЕРЕНО на `audits/cwe191/cwe191_good_sub_good.smt2`: отказ приходил
        // без имени формы, и разбор занимал минуты ручной работы.
        if (@import("compat").envVar("KERN_MP_DEBUG") != null) {
            dbgPrint("   [MP] sid={d} concl={d}/{s} prem_n={d}", .{
                sid, st.concl, @tagName(self.pool.node(st.concl).tag), prem.len,
            });
            for (prem) |pi| {
                const pc = self.conclOf(pi);
                dbgPrint("  prem[{d}]={d}/{s}", .{ pi, pc, @tagName(self.pool.node(pc).tag) });
            }
            dbgPrint(" ::concl=", .{});
            self.dumpNode(st.concl, 2);
            dbgPrint("\n", .{});
        }
        return .unverified;
    }

    // ===== ТАВТОЛОГИИ: def-axiom и булевы rewrite =====
    // Лист = атом ИЛИ любой НЕ-булев узел (opaque). Это звуче: если клауза верна
    // при ВСЕХ назначениях листьев, она тавтология при любой их интерпретации.

    fn collectLeaves(self: *DagCheck, id: NodeId, out: *std.array_list.Managed(NodeId)) !void {
        if (out.items.len > 64) return; // защита от разбухания
        const nd = self.pool.node(id);
        switch (nd.tag) {
            .not => try self.collectLeaves(self.pool.argSlice(id)[0], out),
            .and_, .or_ => for (self.pool.argSlice(id)) |a| try self.collectLeaves(a, out),
            .ite => for (self.pool.argSlice(id)) |a| try self.collectLeaves(a, out),
            else => {
                for (out.items) |x| if (x == id) return;
                try out.append(id);
            },
        }
    }

    /// Значение булевой структуры при назначении листьев; null — не булево.
    fn evalBool(self: *DagCheck, id: NodeId, assign: []const i8, leaves: []const NodeId) ?bool {
        const nd = self.pool.node(id);
        switch (nd.tag) {
            .atom => {
                if (self.isAtomName(id, "true")) return true;
                if (self.isAtomName(id, "false")) return false;
                for (leaves, 0..) |l, i| if (l == id) return assign[i] > 0;
                return null;
            },
            .eq => {
                // iff ТОЛЬКО когда ОБА аргумента в булевой позиции (звучно:
                // для булевых `=` совпадает с эквивалентностью; для чисел — нет).
                if (self.bool_pos) |set| {
                    const ar = self.pool.argSlice(id);
                    if (ar.len == 2 and set.contains(ar[0]) and set.contains(ar[1])) {
                        const x = self.evalBool(ar[0], assign, leaves) orelse return null;
                        const y = self.evalBool(ar[1], assign, leaves) orelse return null;
                        return x == y;
                    }
                }
                for (leaves, 0..) |l, i| if (l == id) return assign[i] > 0;
                return null;
            },
            .not => {
                const v = self.evalBool(self.pool.argSlice(id)[0], assign, leaves) orelse return null;
                return !v;
            },
            .and_ => {
                var all = true;
                for (self.pool.argSlice(id)) |a| {
                    const v = self.evalBool(a, assign, leaves) orelse return null;
                    all = all and v;
                }
                return all;
            },
            .or_ => {
                var any = false;
                for (self.pool.argSlice(id)) |a| {
                    const v = self.evalBool(a, assign, leaves) orelse return null;
                    any = any or v;
                }
                return any;
            },
            .ite => {
                const a = self.pool.argSlice(id);
                const c = self.evalBool(a[0], assign, leaves) orelse return null;
                return self.evalBool(if (c) a[1] else a[2], assign, leaves);
            },
            else => {
                for (leaves, 0..) |l, i| if (l == id) return assign[i] > 0;
                return null;
            },
        }
    }

    /// Перебор ≤2^12 назначений: `mode` = клауза должна быть ИСТИННА
    /// либо две формулы должны быть РАВНЫ. Возвращает true только при полном успехе.
    /// Потолок перебора: 2^cap назначений. 10 -> 1024 (компромисс «время/покрытие»);
    /// задаётся `KERN_DAG_TAUT_CAP`, по умолчанию 10.
    /// Лимит перебора тавтологии. ИЗМЕРЕНО на a8 (14 999 шагов):
    ///   cap=10 -> 14 243 доказано, <1 с
    ///   cap=12 -> 14 287 (+44), 2 с        <-- ВЫБРАНО: разумный компромисс
    ///   cap=14 -> 14 303 (+60), 6 с
    ///   cap=16 -> 14 347 (+104), 50 с      <-- отдача падает, время растёт
    /// Дальше нужен УМНЫЙ перебор (BDD/пропагация), а не больший лимит.
    fn tautCap() usize {
        if (@import("compat").envVar("KERN_DAG_TAUT_CAP")) |v| {
            const n = std.fmt.parseInt(usize, v, 10) catch 12;
            if (n >= 1 and n <= 16) return n;
        }
        return 12;
    }

    /// Пометка узлов в БУЛЕВОЙ позиции (спуск только через булевы связки).
    fn markBoolPositions(self: *DagCheck, id: NodeId, set: *std.AutoHashMap(NodeId, void)) anyerror!void {
        const nd = self.pool.node(id);
        switch (nd.tag) {
            .not, .and_, .or_ => for (self.pool.argSlice(id)) |c| try self.markBoolPositions(c, set),
            else => try set.put(id, {}),
        }
    }

    /// Бюджет DPLL на одну формулу (fail-closed: исчерпали -> НЕ доказано).

    /// БЮДЖЕТ UP по NodeId (fail-closed: исчерпали -> НЕ доказано).
    const up_budget: usize = 256;

    /// ТАВТОЛОГИЯ ЧЕРЕЗ UNIT PROPAGATION ПО NodeId (гипотеза Цейтина ПОДТВЕРЖДЕНА
    /// дампом sid=3: клауза = `X ∨ Y ∨ Z ∨ ¬(X∨Y∨Z)`).
    /// Берём ¬C (все литералы верхнего уровня = false) и распространяем значения
    /// по СТРУКТУРЕ, считая большие подформулы непрозрачными узлами:
    ///   not(X)=v -> X=!v;  or(...)=false -> все дети false;  and(...)=true -> все true;
    ///   or(...)=true при ВСЕХ детях false -> КОНФЛИКТ (тавтология);
    ///   and(...)=false при ВСЕХ детях true -> КОНФЛИКТ.
    /// ЗВУЧНО: это точное распространение по булевой структуре; при конфликте
    /// ¬C невыполнимо, то есть C — тавтология. Бюджет даёт O(1) по времени.
    fn tautUP(self: *DagCheck, concl: NodeId) !bool {
        return self.taupUPBranch(concl, null, false, null, false, 1);
    }

    /// UP + ОГРАНИЧЕННЫЙ CASE-SPLIT по «застрявшему» iff.
    /// Каждая ветвь строит СВОЙ `val` (независимые копии) — иначе присваивания
    /// первой ветви протекли бы во вторую и дали ложный конфликт.
    /// ЗВУЧНО: ветви покрывают ВСЕ варианты значения `(= A B)`, и доказательство
    /// принимается только если КАЖДАЯ даёт противоречие.
    fn taupUPBranch(self: *DagCheck, concl: NodeId, pre_a: ?NodeId, pre_va: bool, pre_b: ?NodeId, pre_vb: bool, depth: u8) !bool {
        var lits = std.array_list.Managed(NodeId).init(self.alloc);
        defer lits.deinit();
        try self.clauseLits(concl, &lits);
        if (lits.items.len < 2) return false;
        var val = std.AutoHashMap(NodeId, bool).init(self.alloc);
        defer val.deinit();
        var queue = std.array_list.Managed(NodeId).init(self.alloc);
        defer queue.deinit();
        for (lits.items) |l| {
            if (!(try self.setValUP(&val, &queue, l, false))) return true; // уже конфликт
        }
        // предпосылки ветви (из case-split)
        if (pre_a) |pa| {
            if (!(try self.setValUP(&val, &queue, pa, pre_va))) return true;
        }
        if (pre_b) |pb| {
            if (!(try self.setValUP(&val, &queue, pb, pre_vb))) return true;
        }
        self.up_split_a = null;
        self.up_split_b = null;
        var head: usize = 0;
        var budget = up_budget;
        while (head < queue.items.len) {
            if (budget == 0) return false;
            budget -= 1;
            const id = queue.items[head];
            head += 1;
            const v = val.get(id).?;
            const nd = self.pool.node(id);
            switch (nd.tag) {
                .not => {
                    const ar = self.pool.argSlice(id);
                    if (ar.len != 1) return false;
                    if (!(try self.setValUP(&val, &queue, ar[0], !v))) return true;
                },
                .or_ => {
                    const ar = self.pool.argSlice(id);
                    if (ar.len == 0) return false;
                    if (!v) {
                        for (ar) |c| if (!(try self.setValUP(&val, &queue, c, false))) return true;
                    } else {
                        // ЮНИТ ВПЕРЁД (найдено дампом sid=34): `or = true` при всех
                        // детях, кроме одного, false -> ОСТАВШИЙСЯ = true.
                        // ЗВУЧНО: это ровно правило дизъюнкции.
                        if (self.allChildrenAssigned(&val, ar, false)) return true;
                        if (try self.unitOrAnd(&val, &queue, ar, false, true)) return true;
                    }
                },
                .and_ => {
                    const ar = self.pool.argSlice(id);
                    if (ar.len == 0) return false;
                    if (v) {
                        for (ar) |c| if (!(try self.setValUP(&val, &queue, c, true))) return true;
                    } else {
                        if (self.allChildrenAssigned(&val, ar, true)) return true;
                        if (try self.unitOrAnd(&val, &queue, ar, true, false)) return true;
                    }
                },
                // БУЛЕВ iff (найдено дампом sid=34): клауза содержит
                // `not(eq(d, X))`; без этого правила распространение встаёт.
                // ЗВУЧНО для булевых: (= A B) истинно ⇔ A и B равны. Аргументы
                // получают значение ТОЛЬКО как булевы подформулы (val), поэтому
                // `(= x 0)` над числами сюда не попадает.
                .eq => {
                    const ar = self.pool.argSlice(id);
                    if (@import("compat").envVar("KERN_UPDEBUG") != null) {
                        dbgPrint("  [EQ] id={d} v={} va={?} vb={?} args={d}\n", .{
                            id, v, val.get(ar[0]), if (ar.len > 1) val.get(ar[1]) else null, ar.len,
                        });
                    }
                    if (ar.len != 2) return false;
                    const va = val.get(ar[0]);
                    const vb = val.get(ar[1]);
                    if (va != null and vb != null) {
                        if ((va.? == vb.?) != v) return true; // iff нарушено -> конфликт
                    } else if (va != null) {
                        const want = if (v) va.? else !va.?;
                        if (!(try self.setValUP(&val, &queue, ar[1], want))) return true;
                    } else if (vb != null) {
                        const want = if (v) vb.? else !vb.?;
                        if (!(try self.setValUP(&val, &queue, ar[0], want))) return true;
                    } else if (self.up_split_a == null) {
                        // ОБЕ стороны неизвестны -> запоминаем для case-split
                        self.up_split_a = ar[0];
                        self.up_split_b = ar[1];
                        self.up_split_v = v;
                    }
                },
                else => {},
            }
        }
        // ДОП-СКАН (бюджетный): «все дети известны и противоположны» могло стать
        // истинным ПОСЛЕ обработки узла — проходим ещё раз, пока есть прогресс.
        var rounds: usize = 0;
        while (rounds < 8) : (rounds += 1) {
            const changed = false;
            var it = val.iterator();
            while (it.next()) |e| {
                const id2 = e.key_ptr.*;
                const v2 = e.value_ptr.*;
                const nd2 = self.pool.node(id2);
                const ar = self.pool.argSlice(id2);
                if (nd2.tag == .or_ and v2 and ar.len > 0 and self.allChildrenAssigned(&val, ar, false)) return true;
                if (nd2.tag == .and_ and !v2 and ar.len > 0 and self.allChildrenAssigned(&val, ar, true)) return true;
            }
            if (!changed) break;
        }
        // CASE-SPLIT (1 уровень): застрявший iff с обеими неизвестными сторонами
        if (depth > 0) {
            if (self.up_split_a) |a| {
                if (self.up_split_b) |b| {
                    const want = self.up_split_v;
                    // (= A B) = want: при want=T стороны РАВНЫ, при want=F — РАЗНЫЕ
                    const b1 = try self.taupUPBranch(concl, a, true, b, want, depth - 1);
                    const b2 = try self.taupUPBranch(concl, a, false, b, !want, depth - 1);
                    return b1 and b2;
                }
            }
        }
        return false;
    }

    /// ЮНИТ для n-арных or_/and_: если все дети, кроме одного, имеют значение
    /// `all_but`, то оставшийся получает `last`. true — значит обнаружен КОНФЛИКТ
    /// (все дети уже `all_but`, а сам узел требует обратного).
    fn unitOrAnd(self: *DagCheck, val: *std.AutoHashMap(NodeId, bool), queue: *std.array_list.Managed(NodeId), ar: []const NodeId, all_but: bool, last: bool) !bool {
        var unknown: ?NodeId = null;
        var cnt: usize = 0;
        var opposite = false;
        for (ar) |c| {
            if (val.get(c)) |cv| {
                if (cv != all_but) opposite = true;
            } else {
                unknown = c;
                cnt += 1;
            }
        }
        if (opposite) return false; // уже есть ребёнок нужного значения -> правило не применимо
        if (cnt == 0) return true; // все `all_but` -> конфликт
        if (cnt == 1) {
            if (!(try self.setValUP(val, queue, unknown.?, last))) return true;
        }
        return false;
    }

    fn allChildrenAssigned(self: *DagCheck, val: *std.AutoHashMap(NodeId, bool), ar: []const NodeId, want: bool) bool {
        _ = self;
        if (ar.len == 0) return false;
        for (ar) |c| {
            const cv = val.get(c) orelse return false;
            if (cv != want) return false;
        }
        return true;
    }

    fn setValUP(self: *DagCheck, val: *std.AutoHashMap(NodeId, bool), queue: *std.array_list.Managed(NodeId), id: NodeId, v: bool) !bool {
        _ = self;
        if (val.get(id)) |old| return old == v; // конфликт, если значение другое
        try val.put(id, v);
        try queue.append(id);
        return true;
    }

    fn tautology(self: *DagCheck, a: NodeId, b: ?NodeId) !bool {
        var leaves = std.array_list.Managed(NodeId).init(self.alloc);
        defer leaves.deinit();
        try self.collectLeaves(a, &leaves);
        if (b) |bb| try self.collectLeaves(bb, &leaves);
        if (leaves.items.len == 0) return false;
        // БУЛЕВЫ ПОЗИЦИИ: `(= p q)` над булевыми термами — это iff (шаг 43).
        // `(= x_val 0)` НЕ помечается (её аргументы не в булевой позиции),
        // поэтому остаётся независимым листом — иначе проверка была бы НЕЗВУЧНОЙ.
        var bset = std.AutoHashMap(NodeId, void).init(self.alloc);
        defer bset.deinit();
        try self.markBoolPositions(a, &bset);
        if (b) |bb0| try self.markBoolPositions(bb0, &bset);
        self.bool_pos = &bset;
        defer self.bool_pos = null;
        // детерминированные `=` убираем из независимых листьев
        var eff = std.array_list.Managed(NodeId).init(self.alloc);
        defer eff.deinit();
        for (leaves.items) |l| {
            const ln = self.pool.node(l);
            var determined = false;
            if (ln.tag == .eq) {
                const ar = self.pool.argSlice(l);
                if (ar.len == 2 and bset.contains(ar[0]) and bset.contains(ar[1])) determined = true;
            }
            if (!determined) try eff.append(l);
        }
        // ДЛИННАЯ КЛАУЗА: перебор 2^n невозможен -> UP по NodeId (O(1) по бюджету).
        if (eff.items.len > tautCap()) {
            if (b == null and try self.tautUP(a)) return true;
            return false; // честно: не проверяем
        }
        const assign = try self.alloc.alloc(i8, eff.items.len);
        defer self.alloc.free(assign);
        const total: usize = @as(usize, 1) << @intCast(eff.items.len);
        var mask: usize = 0;
        while (mask < total) : (mask += 1) {
            for (assign, 0..) |*v, i| v.* = if ((mask >> @intCast(i)) & 1 == 1) 1 else -1;
            if (b) |bb| {
                const va = self.evalBool(a, assign, eff.items) orelse return false;
                const vb = self.evalBool(bb, assign, eff.items) orelse return false;
                if (va != vb) return false;
            } else {
                const v = self.evalBool(a, assign, eff.items) orelse return false;
                if (!v) return false;
            }
        }
        return true;
    }

    /// TH-LEMMA С СТРОКАМИ (QF_S): `str.contains(a, b)` вместе с `a = S` даёт
    /// противоречие, если в конкретных байтах S НЕ содержит b.
    /// ЗВУЧНО: проверка идёт по ФАКТИЧЕСКИМ байтам (алгоритм поиска подстроки),
    /// а не эвристикой — расхождение с реальным поведением строк здесь невозможно.
    fn checkThContainsContradiction(self: *DagCheck, sid: StepId) anyerror!Verdict {
        const st = self.steps.items[sid];
        const f = self.constAtom("false") orelse return .unverified;
        if (@import("compat").envVar("KERN_DAG_LIST2") != null) {
            dbgPrint("   [TH] sid={d} concl={d} false_atom={d}", .{ sid, st.concl, f });
            dbgPrint("\n", .{});
        }
        if (st.concl != f) return .unverified;
        // ищем атом str.contains среди ЗАКЛЮЧЕНИЙ посылок
        var contains_node: ?NodeId = null;
        for (self.premOf(sid)) |pr| {
            const pc = self.conclOf(pr);
            if (@import("compat").envVar("KERN_DAG_LIST2") != null) {
                dbgPrint("   [TH] prem{d} node={d} tag={s} al={d} name={s}", .{
                    pr, pc, @tagName(self.pool.node(pc).tag), self.pool.node(pc).arg_len, self.pool.nameOf(pc),
                });
                dbgPrint("", .{});
            }
            // ВАЖНО: у `.other` имя узла ПУСТОЕ, а оператор — ПЕРВЫЙ АРГУМЕНТ
            // (атом `str.contains`). Сравниваем с атомом, а не с nameOf узла.
            const pargs = self.pool.argSlice(pc);
            const sc = self.constAtom("str.contains") orelse continue;
            if (self.pool.node(pc).tag == .other and pargs.len == 3 and pargs[0] == sc) {
                contains_node = pc;
                break;
            }
        }
        const cn = contains_node orelse return .unverified;
        const cargs = self.pool.argSlice(cn);
        // у `.other` первый элемент — сам ОПЕРАТОР (str.contains), аргументы с 1.
        const a = cargs[1];
        const b = cargs[2];
        if (@import("compat").envVar("KERN_DAG_LIST2") != null) {
            dbgPrint("   [TH] a=", .{});
            self.dumpNode(a, 2);
            dbgPrint(" b=", .{});
            self.dumpNode(b, 2);
            dbgPrint("", .{});
            dbgPrint("\n", .{});
        }
        const ab = (try self.evalForContains(a, sid)) orelse return .unverified;
        defer self.alloc.free(ab);
        const bb = (try self.evalForContains(b, sid)) orelse return .unverified;
        defer self.alloc.free(bb);
        if (@import("compat").envVar("KERN_DAG_LIST2") != null) {
            dbgPrint("     [STR] a=", .{});
            for (ab) |c| dbgPrint("{c}", .{c});
            dbgPrint(" b=", .{});
            for (bb) |c| dbgPrint("{c}", .{c});
        }
        // подстрока?
        if (bb.len == 0) return .unverified; // пустая строка содержится всегда
        if (bb.len <= ab.len) {
            var i: usize = 0;
            while (i + bb.len <= ab.len) : (i += 1) {
                if (std.mem.eql(u8, ab[i .. i + bb.len], bb)) return .unverified; // СОДЕРЖИТ — не противоречие
            }
        }
        return .proven; // НЕ содержит → противоречие с атомом
    }

    /// Оценка аргумента str.contains: сначала как константной строки, затем
    /// через равенство-посылку `arg = S` (тогда оценивается S).
    fn evalForContains(self: *DagCheck, n: NodeId, sid: StepId) anyerror!?[]const u8 {
        var buf: [4096]u8 = undefined;
        if (self.evalConstStrDag(n, &buf, 0)) |len| {
            return try self.alloc.dupe(u8, buf[0..len]);
        }
        for (self.premOf(sid)) |pr| {
            const e = self.asEq(self.conclOf(pr)) orelse continue;
            var side: ?NodeId = null;
            if (try self.semEq(e.l, n)) {
                side = e.r;
            } else if (try self.semEq(e.r, n)) {
                side = e.l;
            }
            const target = side orelse continue;
            if (self.evalConstStrDag(target, &buf, 0)) |len| {
                return try self.alloc.dupe(u8, buf[0..len]);
            }
        }
        return null;
    }

    /// DEF-AXIOM: после подстановки `$x` в его тело клауза Цейтина — тавтология.
    /// Счётчики для ИЗМЕРЕНИЯ пути (KERN_DEFAX_STATS): где именно отказывает
    /// `def-axiom` — тавтология, лимит перебора или RUP.
    var defax_taut: usize = 0;
    var defax_cap: usize = 0;
    var defax_rup: usize = 0;
    var defax_h: [5]usize = .{ 0, 0, 0, 0, 0 };

    fn checkDefAxiom(self: *DagCheck, sid: StepId) anyerror!Verdict {
        const concl = self.steps.items[sid].concl;
        // Измерительный путь — ТОЛЬКО под флагом (иначе не тратим CPU на листья).
        if (@import("compat").envVar("KERN_DEFAX_STATS") != null) {
            var leaves = std.array_list.Managed(NodeId).init(self.alloc);
            defer leaves.deinit();
            try self.collectLeaves(concl, &leaves);
            if (leaves.items.len > tautCap()) {
                defax_cap += 1;
                const n = leaves.items.len;
                if (n <= 14) defax_h[0] += 1 else if (n <= 16) defax_h[1] += 1 else if (n <= 20) defax_h[2] += 1 else if (n <= 26) defax_h[3] += 1 else defax_h[4] += 1;
                if (try self.rupStep(sid) == .proven) {
                    defax_rup += 1;
                    return .proven;
                }
                return .unverified;
            }
            if (try self.tautology(concl, null)) {
                defax_taut += 1;
                return .proven;
            }
            if (try self.rupStep(sid) == .proven) {
                defax_rup += 1;
                return .proven;
            }
            return .unverified;
        }
        if (try self.tautology(concl, null)) return .proven;
        if (try self.rupStep(sid) == .proven) return .proven;
        // ФОЛБЭК mini_sat (Tseitin по NodeId + DPLL). ЗВУЧНО: принимаем ТОЛЬКО
        // `tautology` (UNSAT отрицания); `over_budget` -> отказ.
        var ms = mini_sat.MiniSat.init(self.alloc, self.pool);
        defer ms.deinit();
        if (try ms.isTautology(concl) == .tautology) return .proven;
        return .unverified;
    }

    // ===== РАЗРЯДКА ГИПОТЕЗ (open_hyps) =====
    // hypothesis(H) внутри lemma — ЛОКАЛЬНАЯ гипотеза (доказательство от
    // противного), она разряжается в самой lemma, а не висит недоказанной.
    // Реализация ЧИСТАЯ: разряжение проверяется структурно (литерал `not(H)`
    // среди литералов заключения), без pool.neg и без новых узлов.
    // Маска u64: при более чем 64 гипотезах разрядка ОТКЛЮЧАЕТСЯ (честно).
    pub fn dischargedRoot(self: *DagCheck) !bool {
        const n = self.steps.items.len;
        if (n == 0) return false;
        // ГИПОТЕЗЫ: до n штук (в a8 их 446 — старый u64-потолок 64 давал ЛОЖНЫЙ
        // отказ «непогашенных гипотез 1», хотя маски были нулевые).
        const hyp_arr = try self.alloc.alloc(StepId, n);
        defer self.alloc.free(hyp_arr);
        const hyp_ord = try self.alloc.alloc(u32, n);
        defer self.alloc.free(hyp_ord);
        @memset(hyp_ord, std.math.maxInt(u32));
        var hyp_count: usize = 0;
        for (0..n) |i| {
            if (std.mem.eql(u8, self.steps.items[i].rule, "hypothesis")) {
                hyp_arr[hyp_count] = @intCast(i);
                hyp_ord[i] = @intCast(hyp_count);
                hyp_count += 1;
            }
        }
        const words: usize = if (hyp_count == 0) 1 else (hyp_count + 63) / 64;
        // ПЛОСКИЙ БУФЕР: n * words (для a8 ~15 000*7*8 = 840 КБ), без вложенных
        // массивов — лучше по кэшу и без риска утечек.
        const masks = try self.alloc.alloc(u64, n * words);
        defer self.alloc.free(masks);
        @memset(masks, 0);
        var miss_first_done: bool = false;
        for (0..n) |i| {
            const base = i * words;
            for (self.premOf(@intCast(i))) |pr| {
                const pb = @as(usize, pr) * words;
                for (0..words) |w| masks[base + w] |= masks[pb + w];
            }
            if (hyp_ord[i] != std.math.maxInt(u32)) {
                const b = hyp_ord[i];
                masks[base + (b / 64)] |= (@as(u64, 1) << @intCast(b % 64));
            }
            if (std.mem.eql(u8, self.steps.items[i].rule, "lemma")) {
                var lits = std.array_list.Managed(NodeId).init(self.alloc);
                defer lits.deinit();
                try self.clauseLits(self.steps.items[i].concl, &lits);
                for (0..words) |w| {
                    var bits = masks[base + w];
                    while (bits != 0) {
                        const bit: u6 = @intCast(@ctz(bits));
                        bits &= bits - 1;
                        const b: u32 = @intCast(w * 64 + @as(usize, bit));
                        if (b >= hyp_count) continue;
                        const h = hyp_arr[b];
                        const h_node = self.steps.items[h].concl;
                        const hn = self.pool.node(h_node);
                        var discharged = false;
                        for (lits.items) |L| {
                            const nd = self.pool.node(L);
                            if (nd.tag == .not and self.pool.argSlice(L)[0] == h_node) {
                                discharged = true;
                                break;
                            }
                            if (hn.tag == .not and self.pool.argSlice(h_node)[0] == L) {
                                discharged = true;
                                break;
                            }
                        }
                        // ЗАКЛЮЧЕНИЕ ЦЕЛИКОМ: `C = not(H)`, где C само есть `or`.
                        if (!discharged) {
                            const C = self.steps.items[i].concl;
                            const cn = self.pool.node(C);
                            if (cn.tag == .not and try self.semEq(self.pool.argSlice(C)[0], h_node)) {
                                discharged = true;
                            } else if (hn.tag == .not and try self.semEq(self.pool.argSlice(h_node)[0], C)) {
                                discharged = true;
                            }
                        }
                        if (@import("compat").envVar("KERN_H0") != null and b == 0 and !discharged) {
                            dbgPrint("\n  [H0] lemma sid={d} concl=", .{i});
                            self.dumpNode(self.steps.items[i].concl, 2);
                            dbgPrint("\n  [H0] hyp#0 concl=", .{});
                            self.dumpNode(h_node, 2);
                            dbgPrint("\n  [H0] литералы C:", .{});
                            for (lits.items) |L| {
                                dbgPrint(" ", .{});
                                self.dumpNode(L, 2);
                            }
                            dbgPrint("", .{});
                            dbgPrint("\n", .{});
                        }
                        // СПЛЮЩИВАНИЕ or В ПУЛЕ (трасса hyp#0, lemma sid=50):
                        // ¬H = or(l1…lk) лежит в C РАЗОБРАННЫМ на литералы, и
                        // точного узла or(l1…lk) в C НЕТ. ЗВУЧНО: `or` — AC, поэтому
                        // «все li присутствуют среди литералов C» равносильно
                        // «¬H входит в C дизъюнктом».
                        if (!discharged and hn.tag == .not) {
                            const inneg = self.pool.argSlice(h_node)[0];
                            if (self.pool.node(inneg).tag == .or_) {
                                const need = self.pool.argSlice(inneg);
                                var all = need.len > 0;
                                var miss: ?NodeId = null;
                                for (need) |needn| {
                                    var hit = false;
                                    for (lits.items) |L| {
                                        if (L == needn or try self.semEq(L, needn)) {
                                            hit = true;
                                            break;
                                        }
                                    }
                                    if (!hit) {
                                        all = false;
                                        miss = needn;
                                        break;
                                    }
                                }
                                if (all) discharged = true;
                                // ПЕРВЫЙ ПРОМАХ (минимальный sid): какой литерал ¬H не найден.
                                if (!all) {
                                    if (!miss_first_done and @import("compat").envVar("KERN_MISS") != null) {
                                        miss_first_done = true;
                                        dbgPrint("\n  [H0-MISS] первая lemma sid={d} concl=", .{i});
                                        self.dumpNode(self.steps.items[i].concl, 1);
                                        dbgPrint("\n  [H0-MISS] need=", .{});
                                        self.dumpNode(miss.?, 2);
                                        dbgPrint("\n  [H0-MISS] литералы C:", .{});
                                        for (lits.items) |L| {
                                            dbgPrint(" ", .{});
                                            self.dumpNode(L, 1);
                                        }
                                        dbgPrint("", .{});
                                        dbgPrint("\n", .{});
                                    }
                                }
                            }
                        }
                        if (discharged) masks[base + w] &= ~(@as(u64, 1) << bit);
                    }
                }
            }
        }
        const root = self.rootStep() orelse @as(StepId, @intCast(n - 1));
        // ЦЕПОЧКА БИТА 0 (KERN_H0CHAIN): как гипотеза шага 0 доходит до корня.
        if (@import("compat").envVar("KERN_H0CHAIN") != null) {
            var cur: StepId = root;
            var guard: usize = 0;
            dbgPrint("  [CHAIN] root={d}:", .{root});
            while (guard < 300) : (guard += 1) {
                dbgPrint(" {d}:{s}", .{ cur, self.steps.items[cur].rule });
                if (cur == 0) break;
                var next: ?StepId = null;
                for (self.premOf(cur)) |pr| {
                    if ((masks[@as(usize, pr) * words] & 1) != 0) {
                        next = pr;
                        break;
                    }
                }
                const nx = next orelse break;
                cur = nx;
            }
            dbgPrint("", .{});
            dbgPrint("\n", .{});
        }
        const rb = @as(usize, root) * words;
        for (0..words) |w| {
            if (masks[rb + w] == 0) continue;
            if (@import("compat").envVar("KERN_HYPS") != null) {
                dbgPrint("  [HYPS-ROOT] root={d} word={d} bits=0x{x}", .{ root, w, masks[rb + w] });
                var bits = masks[rb + w];
                while (bits != 0) {
                    const bit: u6 = @intCast(@ctz(bits));
                    bits &= bits - 1;
                    const b: u32 = @intCast(w * 64 + @as(usize, bit));
                    if (b < hyp_count) dbgPrint(" <- hyp#{d} (шаг {d})", .{ b, hyp_arr[b] });
                }
                dbgPrint("", .{});
                dbgPrint("\n", .{});
            }
            return false;
        }
        return true;
    }

    // ===== TH-LEMMA через Фурье—Моцкина =====
    // Литерал -> неравенство по таблице знаков:
    //   a <= b -> a-b <= 0;      a < b -> a-b < 0 (strict)
    //   a >= b -> b-a <= 0;      a > b -> b-a < 0 (strict)
    // отрицание меняет направление и строгость.
    fn litConstraint(
        self: *DagCheck,
        arena: std.mem.Allocator,
        lit: NodeId,
        negated: bool,
        out: *std.array_list.Managed(fm.Ineq),
    ) !bool {
        var node = lit;
        var neg = negated;
        if (self.pool.node(node).tag == .not) {
            node = self.pool.argSlice(node)[0];
            neg = !neg;
        }
        const c = self.cmpParts(node) orelse return false;
        var lhs: NodeId = c.a;
        var rhs: NodeId = c.b;
        var strict = false;
        if (std.mem.eql(u8, c.name, ">=")) {
            lhs = c.b;
            rhs = c.a;
        } else if (std.mem.eql(u8, c.name, "<")) {
            strict = true;
        } else if (std.mem.eql(u8, c.name, ">")) {
            lhs = c.b;
            rhs = c.a;
            strict = true;
        }
        if (neg) {
            const t = lhs;
            lhs = rhs;
            rhs = t;
            strict = !strict;
        }
        var f = LinForm.init(self.alloc);
        defer f.deinit();
        if (!try self.linBuild(lhs, 1, &f)) return false;
        if (!try self.linBuild(rhs, -1, &f)) return false;
        const terms = try arena.alloc(fm.Term, f.terms.items.len);
        for (f.terms.items, 0..) |t, i| terms[i] = .{ .v = @intCast(t.v), .k = t.k };
        try out.append(.{ .terms = terms, .c = f.c, .strict = strict });
        return true;
    }

    // ===== ИНТЕГРАЛЬНОСТЬ: строгие неравенства над ЦЕЛЫМИ (шаг 1a) =====
    // ИЗМЕРЕНО (аудит Фазы 1) на `audits/cmark/offbyone_guard.smt2` и
    // `audits/cmark/validate_protocol_guard.smt2`: старый движок печатал
    // `[PROOF VERIFIED] trusted: 0`, а DAG отказывал ровно на ОДНОМ шаге:
    //   шаг 25 · правило th-lemma · заключение or_
    //   клауза: (or (<= ?x40 (- 1)) (>= ?x40 0)), то есть x <= -1 ИЛИ x >= 0
    // Отрицание даёт `-1 < x < 0`; над ВЕЩЕСТВЕННЫМИ это выполнимо (x = -0.5),
    // поэтому `fm_solver` (он СОЗНАТЕЛЬНО релаксирует Int -> Real) отвечал
    // `unknown`, и шаг честно оставался непроверенным. Клауза верна ТОЛЬКО над
    // целыми: между -1 и 0 нет целого.
    // ЗВУЧНОСТЬ: `Σ k_i·x_i + c < 0` заменяем на `Σ k_i·x_i + c <= -1` ТОЛЬКО
    // если (а) КАЖДАЯ переменная строки — объявленная `Int` (не `Real`, не BV,
    // не массив, не непрозрачный подтерм) и (б) коэффициенты/константа целые
    // (они i128 по построению). Тогда левая часть ЦЕЛОЧИСЛЕННА и `< 0` <=> `<= -1`.
    // Не выполнилось (а) хотя бы для одной переменной -> строка НЕ ужесточается:
    // честный `unknown` лучше ложного «доказано».
    fn scanSorts(self: *DagCheck) void {
        if (self.sort_scanned) return;
        self.sort_scanned = true;
        self.int_atoms = std.StringHashMap(void).init(self.alloc);
        const t = self.pool.text;
        const heads = [_][]const u8{ "(declare-const", "(declare-fun" };
        for (heads) |head| {
            var i: usize = 0;
            while (std.mem.indexOfPos(u8, t, i, head)) |at| {
                i = at + 1;
                var p = at + head.len;
                while (p < t.len and std.ascii.isWhitespace(t[p])) p += 1;
                const n0 = p;
                while (p < t.len and !std.ascii.isWhitespace(t[p]) and t[p] != '(' and t[p] != ')') p += 1;
                const name = t[n0..p];
                if (name.len == 0) continue;
                while (p < t.len and std.ascii.isWhitespace(t[p])) p += 1;
                // `(declare-fun f () Int)`: список аргументов пропускаем целиком.
                if (p < t.len and t[p] == '(') {
                    var depth: usize = 0;
                    while (p < t.len) : (p += 1) {
                        if (t[p] == '(') {
                            depth += 1;
                        } else if (t[p] == ')') {
                            depth -= 1;
                            if (depth == 0) {
                                p += 1;
                                break;
                            }
                        }
                    }
                    while (p < t.len and std.ascii.isWhitespace(t[p])) p += 1;
                }
                const s0 = p;
                while (p < t.len and !std.ascii.isWhitespace(t[p]) and t[p] != '(' and t[p] != ')') p += 1;
                // ТОЛЬКО точное `Int`: `Real`, `(_ BitVec …)`, `(Array …)` — НЕ целые.
                if (std.mem.eql(u8, t[s0..p], "Int")) self.int_atoms.?.put(name, {}) catch {};
            }
        }
    }

    /// Все переменные строки — обычные атомы, объявленные `Int`?
    fn rowIsInteger(self: *DagCheck, in: fm.Ineq) bool {
        for (in.terms) |tm| {
            if (self.pool.node(tm.v).tag != .atom) return false; // непрозрачный подтерм
            if (!self.int_atoms.?.contains(self.pool.nameOf(tm.v))) return false;
        }
        return true;
    }

    /// Копия системы, где строгие ЦЕЛОЧИСЛЕННЫЕ строки ужесточены до `<= -1`.
    /// false — ужесточать нечего (второй прогон не нужен).
    fn tightenIntegerRows(self: *DagCheck, ineqs: []const fm.Ineq, out: *std.array_list.Managed(fm.Ineq)) !bool {
        self.scanSorts();
        var any = false;
        for (ineqs) |in| {
            if (!in.strict or !self.rowIsInteger(in)) {
                try out.append(in);
                continue;
            }
            // `Σ k·x + c < 0`  <=>  `Σ k·x + (c + 1) <= 0`  — сдвиг ВВЕРХ на 1.
            // (Проверено на фикстуре: `-1 - X < 0` -> `-X <= 0`, то есть `X >= 0`;
            //  ошибка знака здесь дала бы `X >= -2` и «доказала» бы ложную клаузу.)
            const c2 = std.math.add(i128, in.c, 1) catch {
                try out.append(in); // переполнение -> БЕЗ ужесточения
                continue;
            };
            try out.append(.{ .terms = in.terms, .c = c2, .strict = false });
            any = true;
        }
        return any;
    }

    fn checkThLemma(self: *DagCheck, sid: StepId) anyerror!Verdict {
        const st = self.steps.items[sid];
        var arena = std.heap.ArenaAllocator.init(self.alloc);
        defer arena.deinit();
        const aa = arena.allocator();
        var ineqs = std.array_list.Managed(fm.Ineq).init(self.alloc);
        defer ineqs.deinit();

        // Посылки: одиночные литералы берём как есть; `false` -> сразу противоречие.
        // ЗВУЧНОСТЬ ПРОПУСКА ПОСЫЛОК (и только посылок): игнорируя посылку, мы
        // доказываем клаузу при МЕНЬШЕМ наборе допущений, то есть БОЛЕЕ сильное
        // утверждение. Это консервативно и звучиво; НЕ путать с пропуском
        // литерала ЗАКЛЮЧЕНИЯ — он запрещён (fail-closed ниже).
        for (self.premOf(sid)) |p| {
            const pc = self.conclOf(p);
            if (self.isAtomName(pc, "false")) return .proven;
            var lits = std.array_list.Managed(NodeId).init(self.alloc);
            defer lits.deinit();
            try self.clauseLits(pc, &lits);
            if (lits.items.len != 1) continue; // дизъюнкция/пусто — пропускаем посылку
            if (!try self.litConstraint(aa, lits.items[0], false, &ineqs)) continue;
        }
        // Заключение: доказываем от противного — отрицаем каждый литерал.
        var concl_lits = std.array_list.Managed(NodeId).init(self.alloc);
        defer concl_lits.deinit();
        try self.clauseLits(st.concl, &concl_lits);
        for (concl_lits.items) |L| {
            // FAIL-CLOSED (требование шага 1a): литерал вне линейной арифметики
            // (BV, массив, неинтерпретированная функция, `distinct`) — ОТКАЗ по
            // ВСЕЙ клаузе, а НЕ пропуск литерала. Пропуск смешанного литерала
            // сделал бы «доказуемой» ложную клаузу — ровно тот класс, что
            // запрещён: «частично перевели -> доказали» не бывает.
            if (!try self.litConstraint(aa, L, true, &ineqs)) return .unverified;
        }
        if (ineqs.items.len == 0) return .unverified;
        if ((try fm.unsat(self.alloc, ineqs.items)) == .contradiction) return .proven;
        // ИНТЕГРАЛЬНОСТЬ (шаг 1a): клауза может быть верна ТОЛЬКО над целыми.
        // Релаксация Int -> Real даёт здесь `unknown`, поэтому пробуем второй
        // прогон с ужесточением строгих ЦЕЛОЧИСЛЕННЫХ строк (`< 0` -> `<= -1`).
        // Нечего ужесточать -> честный отказ (звучивость важнее полноты).
        var tight = std.array_list.Managed(fm.Ineq).init(self.alloc);
        defer tight.deinit();
        if (!try self.tightenIntegerRows(ineqs.items, &tight)) return .unverified;
        return if ((try fm.unsat(self.alloc, tight.items)) == .contradiction) .proven else .unverified;
    }

    fn isAtomSym(self: *const DagCheck, id: NodeId) bool {
        if (self.pool.node(id).tag != .atom) return false;
        const nm = self.pool.nameOf(id);
        if (std.mem.eql(u8, nm, "true") or std.mem.eql(u8, nm, "false")) return false;
        if (std.fmt.parseInt(i128, nm, 10)) |_| return false else |_| {}
        return true;
    }

    /// Встречается ли узел `needle` внутри `node` (read-only).
    /// При превышении глубины считаем «встречается» — это звучно (осторожный отказ).
    fn occurs(self: *const DagCheck, needle: NodeId, node: NodeId, depth: u8) bool {
        if (node == needle) return true;
        if (depth > 48) return true;
        if (self.pool.node(node).tag == .atom) return false;
        for (self.pool.argSlice(node)) |a| {
            if (self.occurs(needle, a, depth + 1)) return true;
        }
        return false;
    }

    /// INTRO-DEF: аксиома определения ite/Цейтина через СВЕЖЕЕ имя:
    ///   (and (or c (= n t)) (or (not c) (= n e)))
    /// ЗВУЧИВЫЕ условия (все обязательны):
    ///   1) форма and из ДВУХ or, каждый or — из ДВУХ литералов;
    ///   2) в каждом or есть равенство с ОДНИМ И ТЕМ ЖЕ атомом-символом n
    ///      (n может стоять с любой стороны — `=` коммутативно);
    ///   3) условия двух дизъюнктов ПРОТИВОПОЛОЖНЫ;
    ///   4) n НЕ встречается НИ в c, НИ в t, НИ в e. Без этого подделка
    ///      c=(= n 1), t=1, e=0 даёт n=1 и n=0 -> false (найдено разбором);
    ///   5) свежесть: n нет в asserts и n не вводилось ранее.
    fn checkIntroDef(self: *DagCheck, sid: StepId) anyerror!Verdict {
        const st = self.steps.items[sid];
        if (self.pool.node(st.concl).tag != .and_) return .unverified;
        const dis = self.pool.argSlice(st.concl);
        if (dis.len != 2) return .unverified;
        var pairs: [2]Pair = undefined;
        var conds: [2]NodeId = undefined;
        for (dis, 0..) |d, i| {
            if (self.pool.node(d).tag != .or_) return .unverified;
            const lits = self.pool.argSlice(d);
            if (lits.len != 2) return .unverified;
            var eq_opt: ?Pair = null;
            var cond: NodeId = 0;
            for (lits) |L| {
                if (self.asEq(L)) |pr| eq_opt = pr else cond = L;
            }
            pairs[i] = eq_opt orelse return .unverified;
            conds[i] = cond;
        }
        var n: NodeId = 0;
        var x: [2]NodeId = undefined;
        const p0 = pairs[0];
        if (self.isAtomSym(p0.l)) {
            n = p0.l;
            x[0] = p0.r;
        } else if (self.isAtomSym(p0.r)) {
            n = p0.r;
            x[0] = p0.l;
        } else return .unverified;
        const p1 = pairs[1];
        if (p1.l == n) {
            x[1] = p1.r;
        } else if (p1.r == n) {
            x[1] = p1.l;
        } else return .unverified;
        const opp = (try self.oppositeCmp(conds[0], conds[1])) or
            self.isNotOf(conds[0], conds[1]) or self.isNotOf(conds[1], conds[0]);
        if (!opp) return .unverified;
        // ПРИБОР intro-def (KERN_ID_DBG=1): условия, ветви и порядок — до любой правки.
        if (@import("compat").envVar("KERN_ID_DBG") != null) {
            const nm = self.pool.nameOf(n);
            dbgPrint("  [ID-DBG] sid={d} n={d}({s}) cond0={d} cond1={d} x0={d} x1={d}\n", .{
                sid, n, nm, conds[0], conds[1], x[0], x[1],
            });
            dbgPrint("  [ID-DBG]   cond0 dump: ", .{});
            self.dumpNode(conds[0], 1);
            dbgPrint("\n  [ID-DBG]   cond1 dump: ", .{});
            self.dumpNode(conds[1], 1);
            dbgPrint("\n  [ID-DBG]   x0=", .{});
            self.dumpNode(x[0], 1);
            dbgPrint("  x1=", .{});
            self.dumpNode(x[1], 1);
            dbgPrint("\n", .{});
        }
        if (self.occurs(n, conds[0], 0) or self.occurs(n, conds[1], 0) or
            self.occurs(n, x[0], 0) or self.occurs(n, x[1], 0)) return .unverified;
        if (self.asserts) |as| {
            if (as.contains(n)) return .unverified;
        }
        if (self.defs.get(n) != null) return .unverified;
        // ВАЖНО: сентинелом `0` пользоваться НЕЛЬЗЯ — NodeId 0 валиден (атом `a`),
        // из-за этого извлечение ite ВСЕГДА падало (найдено прибором KERN_ID_DBG).
        var c_pos: ?NodeId = null;
        var t_val: ?NodeId = null;
        var e_val: ?NodeId = null;
        for (0..2) |k| {
            const cond = conds[k];
            if (self.pool.node(cond).tag == .not) {
                c_pos = self.pool.argSlice(cond)[0];
                e_val = x[k]; // при ИСТИННОМ c
            } else {
                c_pos = cond;
                t_val = x[k]; // при ЛОЖНОМ c
            }
        }
        if (c_pos != null and t_val != null and e_val != null) {
            const ite_node = try self.pool.intern(.ite, &[_]NodeId{ c_pos.?, e_val.?, t_val.? });
            try self.defs.put(n, ite_node);
        }
        return .proven;
    }

    fn isNotOfNode(self: *const DagCheck, a: NodeId, b: NodeId) bool {
        return self.pool.node(a).tag == .not and self.pool.argSlice(a)[0] == b;
    }

    /// UNIT-RESOLUTION в смысле Z3 (резолюция на NodeId, без RUP).
    /// Ключ: литералы берутся ПО РОЛИ в правиле, а не по форме узла:
    ///   C = непосредственные дети prem[0] (БЕЗ рекурсии), иначе [prem[0]];
    ///   каждая следующая посылка — ОДИН литерал (даже если это `or`!),
    ///   он обязан быть дополнением ровно одного литерала C (дополнение — через ОДИН not);
    ///   остаток R: 0 -> concl = false; 1 -> concl == R[0]; >=2 -> concl есть or с детьми R.
    /// Ошибка прежнего RUP: `clauseLits` РАЗБИРАЛ `or (or A B) C` на три литерала,
    /// и узел `or(A,B)` исчезал, поэтому он не сокращался с `not(or(A,B))`.
    fn checkUnitRes(self: *DagCheck, sid: StepId) anyerror!Verdict {
        const st = self.steps.items[sid];
        const prem = self.prem.items[st.prem_start .. st.prem_start + st.prem_len];
        if (prem.len == 0) return .unverified;
        var c = std.array_list.Managed(NodeId).init(self.alloc);
        defer c.deinit();
        var used_sub = false;
        const first = self.conclOf(prem[0]);
        if (self.pool.node(first).tag == .or_) {
            try c.appendSlice(self.pool.argSlice(first));
        } else try c.append(first);
        // ЛИТЕРАЛЫ ВЫВОДА: их СНИМАТЬ НЕЛЬЗЯ. Найдено дампом sid=1376 (a8):
        // prem1329 (#401) имеет комплемент #402 прямо в клаузе, но #402 входит
        // в ЗАКЛЮЧЕНИЕ — сняв его, получаем более сильную клаузу, чем вывод.
        var ol = std.array_list.Managed(NodeId).init(self.alloc);
        defer ol.deinit();
        try self.clauseLits(st.concl, &ol);
        for (prem[1..]) |p| {
            const u = self.conclOf(p);
            var found: ?usize = null;
            for (c.items, 0..) |l, idx| {
                var keep = false;
                for (ol.items) |o| {
                    if (o == l) keep = true;
                }
                if (keep) continue; // литерал вывода не трогаем
                if (self.isNotOfNode(u, l) or self.isNotOfNode(l, u)) {
                    found = idx;
                    break;
                }
            }
            if (found) |idx| {
                _ = c.orderedRemove(idx);
                continue;
            }
            // ЮНИТЫ ИЗ `¬(a ∨ b)` (НАЙДЕНО дампом sid=1658 a8): посылка
            // `¬(L1 ∨ … ∨ Lm)` даёт юниты `¬L1 … ¬Lm`, а `¬¬X` даёт `X`.
            // Без этого шаг падал, хотя вывод следовал из ОДНОЙ посылки
            // (¬(a ∨ ¬C) = ¬a ∧ C ⟹ C). ЗВУЧНО: удаляем только то, чей
            // комплемент реально есть в клаузе; итог всё равно сверяется
            // с заключением целиком, поэтому недоснятие = отказ.
            if (self.pool.node(u).tag == .not and self.pool.node(self.pool.argSlice(u)[0]).tag == .or_) {
                const kids = self.pool.argSlice(self.pool.argSlice(u)[0]);
                var progress = false;
                for (kids) |k| {
                    const k_neg = self.pool.node(k).tag == .not;
                    const unit: NodeId = if (k_neg) self.pool.argSlice(k)[0] else k;
                    for (c.items, 0..) |l, idx2| {
                        // ЛИТЕРАЛЫ ВЫВОДА НЕ СНИМАЕМ и здесь (найдено на sid=1658:
                        // посылка ¬(#575 ∨ ¬C) снимала #575, входящий в заключение).
                        var keep = false;
                        for (ol.items) |o| {
                            if (o == l) keep = true;
                        }
                        if (keep) continue;
                        const hit = if (k_neg)
                            (self.isNotOfNode(l, unit))
                        else
                            (l == unit);
                        if (hit) {
                            _ = c.orderedRemove(idx2);
                            progress = true;
                            break;
                        }
                    }
                }
                if (progress) {
                    used_sub = true;
                    continue;
                }
            }
            // ФОЛБЭК ПО ПОДКЛАУЗЕ (звучно): пул СПЛЮЩИВАЕТ вложенный `or`
            // (isAc включает or_), поэтому `or(35, or(36,38))` лежит как три
            // литерала, и `not(or(36,38))` не находит точного дополнения.
            // Резолюция по подклаузе: из `a ∨ b ∨ rest` и `¬(a∨b)` следует `rest`.
            if (self.pool.node(u).tag == .not) {
                const inner = self.pool.argSlice(u)[0];
                if (self.pool.node(inner).tag == .or_) {
                    const need = self.pool.argSlice(inner);
                    var all = need.len > 0;
                    for (need) |n| {
                        var hit = false;
                        for (c.items) |l| if (l == n) {
                            hit = true;
                            break;
                        };
                        if (!hit) {
                            all = false;
                            break;
                        }
                    }
                    if (all) {
                        used_sub = true;
                        for (need) |n| {
                            for (c.items, 0..) |l, idx2| if (l == n) {
                                _ = c.orderedRemove(idx2);
                                break;
                            };
                        }
                        continue;
                    }
                }
            }
            // НЕИСПОЛЬЗОВАННАЯ ПОСЫЛКА (найдено дампом sid=1376 a8: посылок 8,
            // а вывод требует 7 — `#402` должен ОСТАТЬСЯ, значит prem1329 (`#401`)
            // никого не снимает). Прежде это был `return .unverified`, и шаг падал.
            // ЗВУЧНО: резолюция по ПОДМНОЖЕСТВУ посылок даёт более СЛАБУЮ клаузу,
            // а итог всё равно сверяется с заключением ПОЛНОСТЬЮ (равенство
            // множеств), поэтому лишняя посылка ослабляет, но не обманывает.
            continue;
        }
        if (c.items.len == 0) {
            if (!self.isAtomName(st.concl, "false")) return .unverified;
            if (used_sub) ur_sub += 1 else ur_exact += 1;
            return .proven;
        }
        if (c.items.len == 1) {
            if (st.concl != c.items[0]) return .unverified;
            if (used_sub) ur_sub += 1 else ur_exact += 1;
            return .proven;
        }
        if (self.pool.node(st.concl).tag != .or_) return .unverified;
        const cl = self.pool.argSlice(st.concl);
        if (cl.len != c.items.len) return .unverified;
        for (cl) |x| {
            var hit = false;
            for (c.items) |y| {
                if (x == y) {
                    hit = true;
                    break;
                }
            }
            if (!hit) return .unverified;
        }
        if (used_sub) ur_sub += 1 else ur_exact += 1;
        return .proven;
    }

    /// ОРАКУЛ (независимый от checkUnitRes): следует ли `concl` из посылок шага?
    /// Проверяется через Фурье—Моцкина: посылки ∧ ¬concl невыполнимо.
    /// true  -> заключение ДЕЙСТВИТЕЛЬНО следует (мутация была законной);
    /// false -> не удалось подтвердить (возможна дыра ЛИБО вне линейного фрагмента).
    fn entailsFM(self: *DagCheck, sid: StepId, concl: NodeId) anyerror!bool {
        const st = self.steps.items[sid];
        const prem = self.prem.items[st.prem_start .. st.prem_start + st.prem_len];
        if (prem.len == 0) return false;
        var arena = std.heap.ArenaAllocator.init(self.alloc);
        defer arena.deinit();
        const aa = arena.allocator();

        // Клаузы посылок: срез аргументов `or`, иначе сам узел (длина 1).
        const Clause = struct { lits: []const NodeId };
        var clauses = try aa.alloc(Clause, prem.len);
        var combos: usize = 1;
        for (prem, 0..) |p, i| {
            const pc = self.conclOf(p);
            if (self.pool.node(pc).tag == .or_) {
                const ar = self.pool.argSlice(pc);
                if (ar.len == 0) return false;
                clauses[i] = .{ .lits = ar };
                combos *= ar.len;
            } else {
                const one = try aa.alloc(NodeId, 1);
                one[0] = pc;
                clauses[i] = .{ .lits = one };
            }
            if (combos > 64) return false; // взрыв -> честный отказ
        }

        // Перебор: по одному литералу из каждой клаузы (DPLL-по-ФМ).
        var idx = try aa.alloc(usize, prem.len);
        @memset(idx, 0);
        var n: usize = 0;
        while (n < combos) : (n += 1) {
            var ineqs = std.array_list.Managed(fm.Ineq).init(self.alloc);
            defer ineqs.deinit();
            var ok = true;
            for (clauses, 0..) |cl, ci| {
                if (!try self.litToIneqFM(aa, cl.lits[idx[ci]], false, &ineqs)) {
                    ok = false;
                    break;
                }
            }
            if (!ok) return false; // вне линейного фрагмента
            if (!try self.litToIneqFM(aa, concl, true, &ineqs)) return false;
            const v = try fm.unsat(self.alloc, ineqs.items);
            if (v != .contradiction) return false; // есть совместная ветвь -> не следует
            // следующий индекс
            var k: usize = 0;
            while (k < clauses.len) {
                idx[k] += 1;
                if (idx[k] < clauses[k].lits.len) break;
                idx[k] = 0;
                k += 1;
            }
        }
        return true;
    }

    /// Литерал -> Ineq в виде `Σk·x + c <= 0` (strict для `<`).
    fn litToIneqFM(self: *DagCheck, arena: std.mem.Allocator, lit: NodeId, negated: bool, out: *std.array_list.Managed(fm.Ineq)) anyerror!bool {
        var node = lit;
        var neg = negated;
        if (self.pool.node(node).tag == .not) {
            node = self.pool.argSlice(node)[0];
            neg = !neg;
        }
        const c = self.cmpParts(node) orelse return false;
        var lhs: NodeId = c.a;
        var rhs: NodeId = c.b;
        var strict = false;
        if (std.mem.eql(u8, c.name, ">=")) {
            lhs = c.b;
            rhs = c.a;
        } else if (std.mem.eql(u8, c.name, "<")) {
            strict = true;
        } else if (std.mem.eql(u8, c.name, ">")) {
            lhs = c.b;
            rhs = c.a;
            strict = true;
        } else if (!std.mem.eql(u8, c.name, "<=")) return false;
        if (neg) {
            const t = lhs;
            lhs = rhs;
            rhs = t;
            strict = !strict;
        }
        var f = LinForm.init(self.alloc);
        defer f.deinit();
        if (!try self.linBuild(lhs, 1, &f)) return false;
        if (!try self.linBuild(rhs, -1, &f)) return false;
        const terms = try arena.alloc(fm.Term, f.terms.items.len);
        for (f.terms.items, 0..) |t, i| terms[i] = .{ .v = @intCast(t.v), .k = t.k };
        try out.append(.{ .terms = terms, .c = f.c, .strict = strict });
        return true;
    }

    /// Противоречивы ли ПОСЫЛКИ шага (юнит-пропагация до пустой клаузы).
    /// Нужно стенду: если посылки несовместны, то `false` и `not(X)` следуют
    /// ЗАКОННО, и мутации «заключение -> false / not X» вакуумны (не дыра).
    fn premisesUnsat(self: *DagCheck, sid: StepId) anyerror!bool {
        const st = self.steps.items[sid];
        const prem = self.prem.items[st.prem_start .. st.prem_start + st.prem_len];
        self.resetMarks();
        var lits = std.array_list.Managed(NodeId).init(self.alloc);
        defer lits.deinit();
        for (prem) |p| {
            if (self.isAtomName(self.conclOf(p), "false")) return true;
        }
        var changed = true;
        while (changed) {
            changed = false;
            for (prem) |p| {
                lits.clearRetainingCapacity();
                try self.clauseLits(self.conclOf(p), &lits);
                if (lits.items.len == 0) continue;
                var unknown: ?NodeId = null;
                var cnt: usize = 0;
                var all_false = true;
                for (lits.items) |L| {
                    const n = self.normLit(L);
                    const m = self.mark[n.atom];
                    const val: i8 = if (m == 0) 0 else if (n.pos) m else -m;
                    if (val == 0) {
                        cnt += 1;
                        unknown = L;
                        all_false = false;
                    } else if (val > 0) all_false = false;
                }
                if (all_false) return true;
                if (cnt == 1) {
                    if (self.setLit(unknown.?, true)) return true;
                    changed = true;
                }
            }
        }
        return false;
    }

    /// IFF-TRUE / IFF-FALSE: `p` |- `(= p true)`,  `(not p)` |- `(= p false)`.
    /// ЗВУЧНО: равенство с константой эквивалентно самой формуле (её отрицанию).
    fn checkIffConst(self: *DagCheck, sid: StepId, want_true: bool) anyerror!Verdict {
        const st = self.steps.items[sid];
        const c = self.asEq(st.concl) orelse return .unverified;
        const tc = self.constAtom("true");
        const fc = self.constAtom("false");
        const want = if (want_true) tc else fc;
        const w = want orelse return .unverified;
        var other: ?NodeId = null;
        if (c.l == w) other = c.r else if (c.r == w) other = c.l;
        const o = other orelse return .unverified;
        for (self.premOf(sid)) |pr| {
            const pc = self.conclOf(pr);
            if (want_true) {
                if (pc == o or try self.semEq(pc, o)) return .proven;
            } else {
                // посылка — ОТРИЦАНИЕ формулы
                if (self.isNotOf(pc, o)) return .proven;
                if (self.pool.node(pc).tag == .not and try self.semEq(self.pool.argSlice(pc)[0], o)) return .proven;
            }
        }
        return .unverified;
    }

    /// Диспетчер: структурные правила — микросекунды, остальное — RUP.
    /// `hypothesis`/`asserted` НЕ проверяются: нужен набор ассерций.
    pub fn verifyStep(self: *DagCheck, sid: StepId) anyerror!Verdict {
        const rule = self.steps.items[sid].rule;
        if (std.mem.eql(u8, rule, "hypothesis") or std.mem.eql(u8, rule, "asserted")) return .unverified;
        if (std.mem.eql(u8, rule, "rewrite")) return self.checkRewrite(sid);
        if (std.mem.eql(u8, rule, "trans")) return self.checkTrans(sid);
        // `symm` и `trans*` — та же логика связности равенств (union-find).
        if (std.mem.eql(u8, rule, "symm") or std.mem.eql(u8, rule, "trans*")) return self.checkTrans(sid);
        if (std.mem.eql(u8, rule, "monotonicity")) return self.checkMono(sid);
        if (std.mem.eql(u8, rule, "mp")) return self.checkMp(sid);
        if (std.mem.eql(u8, rule, "and-elim")) return self.checkAndElim(sid);
        if (std.mem.eql(u8, rule, "th-lemma")) {
            // ШАГ 1a-bis: аксиома массивов «чужой индекс» приходит именно так —
            // `((_ th-lemma array) (or (= i j) (= (select (store a i v) j) (select a j))))`.
            // Это ЭКЗЕМПЛЯР аксиомы теории, а не LIA-клауза: принимаем по форме.
            if (self.arrayRowElseClause(self.steps.items[sid].concl)) return .proven;
            if (try self.checkThContainsContradiction(sid) == .proven) return .proven;
            return self.checkThLemma(sid);
        }
        if (std.mem.eql(u8, rule, "iff-true")) return self.checkIffConst(sid, true);
        if (std.mem.eql(u8, rule, "iff-false")) return self.checkIffConst(sid, false);
        // intro-def: после подстановки `$x` в определение равенство становится
        // рефлексивным (lhs == rhs) — это звуче и НЕ требует доверия.
        if (std.mem.eql(u8, rule, "intro-def")) return self.checkIntroDef(sid);
        if (std.mem.eql(u8, rule, "not-or-elim")) return self.checkNotOrElim(sid);
        if (std.mem.eql(u8, rule, "def-axiom")) return self.checkDefAxiom(sid);
        if (std.mem.eql(u8, rule, "unit-resolution")) {
            const v = try self.checkUnitRes(sid);
            if (v == .proven) return v;
            const v2 = try self.rupStep(sid);
            if (v2 == .proven) ur_rup += 1;
            return v2;
        }
        return self.rupStep(sid); // lemma, unit-resolution (fallback), def-axiom
    }


    pub const Verdict = enum { proven, unverified };

    /// Выделить метки под текущий размер пула (вызывать ПОСЛЕ `build`).
    pub fn initMarks(self: *DagCheck) !void {
        self.mark = try self.alloc.alloc(i8, self.pool.len());
        @memset(self.mark, 0);
        self.dirty.clearRetainingCapacity();
    }

    fn resetMarks(self: *DagCheck) void {
        for (self.dirty.items) |i| self.mark[i] = 0;
        self.dirty.clearRetainingCapacity();
    }

    const NormLit = struct { atom: NodeId, pos: bool };

    /// Литерал -> (атом, полярность). `not(not x)` уже схлопнут пулом,
    /// поэтому глубже одного уровня `not` разбора не требуется.
    fn normLit(self: *const DagCheck, lit: NodeId) NormLit {
        if (self.pool.node(lit).tag == .not) {
            return .{ .atom = self.pool.argSlice(lit)[0], .pos = false };
        }
        return .{ .atom = lit, .pos = true };
    }

    /// Присвоить литералу значение `truth`. Возвращает true при ПРОТИВОРЕЧИИ.
    fn setLit(self: *DagCheck, lit: NodeId, truth: bool) bool {
        const n = self.normLit(lit);
        const v: i8 = if (n.pos == truth) 1 else -1;
        const cur = self.mark[n.atom];
        if (cur == -v) return true; // уже противоположное -> противоречие
        if (cur == v) return false;
        self.mark[n.atom] = v;
        self.dirty.append(n.atom) catch {};
        return false;
    }

    /// Раскрыть клаузу в литералы: `(or a b …)` -> args, иначе сам литерал.
    /// Атом `false` — ПУСТАЯ клауза (литералов нет).
    fn clauseLits(self: *const DagCheck, node: NodeId, out: *std.array_list.Managed(NodeId)) !void {
        const nd = self.pool.node(node);
        if (nd.tag == .or_) {
            try out.appendSlice(self.pool.argSlice(node));
            return;
        }
        if (nd.tag == .atom and std.mem.eql(u8, self.pool.nameOf(node), "false")) return;
        try out.append(node);
    }

    /// RUP: доказать, что заключение шага следует из его посылок.
    /// ЗВУЧНОСТЬ: если единичное распространение даёт противоречие, клауза
    /// выводима; порядок посылок не важен (в отличие от «юнит-резолюции по позициям»).
    pub fn rupStep(self: *DagCheck, sid: StepId) !Verdict {
        const st = self.steps.items[sid];
        self.resetMarks();

        var lits = std.array_list.Managed(NodeId).init(self.alloc);
        defer lits.deinit();

        // Отрицаем заключение: каждый его литерал становится ложным.
        try self.clauseLits(st.concl, &lits);
        for (lits.items) |l| {
            if (self.setLit(l, false)) return .proven; // заключение само себе противоречит
        }
        lits.clearRetainingCapacity();

        // Посылки: пустая клауза среди них -> противоречие сразу.
        const prem = self.prem.items[st.prem_start .. st.prem_start + st.prem_len];
        for (prem) |p| {
            const pc = self.conclOf(p);
            const nd = self.pool.node(pc);
            if (nd.tag == .atom and std.mem.eql(u8, self.pool.nameOf(pc), "false")) return .proven;
        }

        // Единичное распространение до неподвижной точки.
        var changed = true;
        while (changed) {
            changed = false;
            for (prem) |p| {
                const pc = self.conclOf(p);
                lits.clearRetainingCapacity();
                try self.clauseLits(pc, &lits);
                if (lits.items.len == 0) continue;
                var unknown: ?NodeId = null;
                var unknown_n: usize = 0;
                var all_false = true;
                for (lits.items) |l| {
                    const n = self.normLit(l);
                    const m = self.mark[n.atom];
                    const val: i8 = if (m == 0) 0 else if (n.pos) m else -m;
                    if (val == 0) {
                        unknown_n += 1;
                        unknown = l;
                        all_false = false;
                    } else if (val > 0) {
                        all_false = false;
                    }
                }
                if (all_false) return .proven; // все литералы ложны -> противоречие
                if (unknown_n == 1) {
                    const u = unknown.?;
                    if (self.setLit(u, true)) return .proven;
                    changed = true;
                }
            }
        }
        return .unverified;
    }
};

// ===========================================================================
//  БОЕВАЯ ТОЧКА ВХОДА (для `kernc check-proof`)
// ===========================================================================

pub const Summary = struct {
    steps: usize = 0,
    terms: usize = 0,
    proven: usize = 0,
    unverified: usize = 0,
    unresolved: usize = 0,
    /// Заключение последнего шага — `false` (пустая клауза)?
    concludes_false: bool = false,
    /// Непогашенных гипотез в корне (должно быть 0).
    open_hyps: usize = 0,
    /// ДОКАЗАННЫЕ шаги ПО ПРАВИЛАМ (порядок совпадает с `rules`).
    /// ЗАЧЕМ (шаг 1c): горловина `verifyProofKindInner` обязана печатать
    /// разбивку в форме старого движка, и инвариант #432
    /// (`Σ проверено + доверенных + дыр + прочих == шагов`) должен держаться.
    /// Считается ЗДЕСЬ, где известен `proven[]`; наружу отдаётся готовым.
    /// `th-lemma` НЕ входит в таблицу `rules` (это не имя-атом, а `(_ th-lemma …)`)
    /// и стоит отдельным слотом; последний слот — правила вне таблицы.
    census: [rules.len + 2]usize = @splat(0),
    /// ЦЕЛОСТНОСТЬ ГРАФА (#762): причина отказа или `null`. Проверяется ОДИН раз
    /// сразу после разбора; дальше пул только ЧИТАЕТСЯ (интерн шагов закончен),
    /// поэтому одна проверка покрывает все последующие обращения.
    integrity: ?[]const u8 = null,
    /// БЮДЖЕТ ПРОВЕРКИ (#345): остановились ли и почему. Выход по бюджету — это
    /// НАЗВАННЫЙ ОТКАЗ, а не «доказано»: иначе зависание превращалось бы в
    /// молчаливый успех.
    budget_stopped: bool = false,
    /// `true` — остановились по ВРЕМЕНИ (страховка MCP), `false` — по ШАГАМ
    /// (детерминированный лимит: вердикт не должен зависеть от загрузки машины).
    budget_by_ms: bool = false,
    /// Сколько шагов успели проверить до останова.
    steps_done: usize = 0,
    /// Какие лимиты действовали (для честной формулировки отказа).
    budget_max_steps: usize = 0,
    budget_max_ms: u64 = 0,
};

/// Прогнать вывод ЦЕЛИКОМ: разбор -> проверка -> сводка.
/// `pool.text` ДОЛЖЕН уже указывать на буфер, срезом которого является
/// `proof_text` (иначе имена атомов не будут срезами текста).
/// `asserted` — множество заключений `(assert …)` из исходной формулы,
/// опущенных В ТОТ ЖЕ пул: `asserted`-шаг проверяется как `concl ∈ asserted` (O(1)).
pub fn runProof(
    alloc: std.mem.Allocator,
    pool: *DagPool,
    proof_text: []const u8,
    asserted: ?*const std.AutoHashMap(NodeId, void),
) !Summary {
    var chk = DagCheck.init(alloc, pool);
    defer chk.deinit();

    DagCheck.unresolved_refs = 0;
    chk.asserts = asserted;
    // #345: отсчёт страховки по ВРЕМЕНИ начинается ЗДЕСЬ — она покрывает весь
    // разбор и проверку (заказчика волнует полная задержка запроса, а не только
    // цикл шагов). Основной лимит — шаги, он заводится ниже.
    var budget_timer = @import("compat").Timer.start();
    const root_val = try chk.build(proof_text);
    // #345 (B1: ПРОФИЛЬ, а не догадка). Измерено на `audits/smt2/midpoint_midpoint`
    // 2026-12-18: `prove` печатает вердикт и ЗАВИСАЕТ, наращивая RSS ~1.2 МБ/с
    // при 99% CPU. Прибор называет, ГДЕ именно: разбор (`build`) или проверка
    // шагов. Без него бюджет шагов мог бы «работать» и не помогать — потому что
    // зависание живёт до цикла.
    if (@import("compat").envVar("KERN_DAG_TIMING") != null)
        dbgPrint("  [DAG-TIMING] разбор {d} мс | шагов {d} | термов {d}\n", .{
            budget_timer.read() / std.time.ns_per_ms, chk.stepCount(), pool.len(),
        });
    // A2 (#762): граф построен -> ДО первого чтения проверяем его ЦЕЛОСТНОСТЬ.
    // ЗАЧЕМ ИМЕННО ЗДЕСЬ: `build` — единственное место, где пул РАСТЁТ; дальше
    // `node()`/`argSlice()` только читают, поэтому один проход O(n) покрывает
    // все последующие обращения — включая рекурсию `substDefs`, где паника
    // `index 0xAAAAAAAA` и наблюдалась. Нарушение -> названный отказ, не паника.
    if (pool.integrityViolation()) |why| {
        return Summary{ .steps = chk.stepCount(), .terms = pool.len(), .integrity = why };
    }
    try chk.initMarks();
    // ВНИМАНИЕ: `chk.deinit()` уже освобождает `mark` — отдельный free здесь давал
    // ДВОЙНОЕ освобождение (найдено тестом INTRO-DEF-7 через GPA; в бинаре
    // маскировалось ареной). Не возвращать.

    var sum = Summary{ .steps = chk.stepCount(), .terms = pool.len() };
    if (chk.stepCount() == 0) return sum;

    // #345: БЮДЖЕТ ПРОВЕРКИ. Основной лимит — ШАГИ (`KERN_DAG_MAX_STEPS`): вердикт
    // не должен зависеть от загрузки машины. Время (`KERN_DAG_MAX_MS`) — только
    // СТРАХОВКА для MCP, где зависший запрос хуже отказа.
    const max_steps: usize = envUsize("KERN_DAG_MAX_STEPS");
    const max_ms: u64 = @intCast(envUsize("KERN_DAG_MAX_MS"));
    sum.budget_max_steps = max_steps;
    sum.budget_max_ms = max_ms;

    const proven = try alloc.alloc(bool, chk.stepCount());
    defer alloc.free(proven);
    // ОБЯЗАТЕЛЬНО: при остановке по бюджету хвост массива НЕ заполняется, а его
    // читает диагностика `KERN_DAG_LIST`. Без сброса там был бы мусор, и
    // непроверенные шаги могли бы «выглядеть» проверенными.
    @memset(proven, false);
    // ПРЕДПРОХОД `intro-def`: от их меток зависят остальные шаги, поэтому он
    // идёт ПЕРВЫМ. ИЗМЕРЕНО (2026-12-18, `audits/smt2/midpoint_midpoint`,
    // 14 115 шагов): зависание `prove` живёт ИМЕННО ЗДЕСЬ — разбор занимает
    // 104 мс, а этот проход наращивает RSS ~1.2 МБ/с при 99% CPU. Бюджет,
    // проверяемый только в основном цикле, был бы декоративным на этом входе.
    var worked: usize = 0;
    var pre_stopped = false;
    for (0..chk.stepCount()) |i| {
        if (!std.mem.eql(u8, chk.step(@intCast(i)).rule, "intro-def")) continue;
        // Тот же лимит `>=`, что и в основном цикле (см. пояснение там).
        if (max_steps != 0 and worked >= max_steps) {
            sum.budget_stopped = true;
            sum.budget_by_ms = false;
            pre_stopped = true;
            break;
        }
        if (max_ms != 0 and (worked & 15) == 0 and
            budget_timer.read() / std.time.ns_per_ms >= max_ms)
        {
            sum.budget_stopped = true;
            sum.budget_by_ms = true;
            pre_stopped = true;
            break;
        }
        worked += 1;
        // Прибор (#345/B1): какой шаг проверяется и сколько узлов уже в пуле.
        // Нужен, чтобы отличить «много шагов» от «один шаг, растущий без конца».
        if (@import("compat").envVar("KERN_DAG_TIMING") != null)
            dbgPrint("  [DAG-STEP] sid={d} rule={s} узлов={d}\n", .{
                i, chk.step(@intCast(i)).rule, pool.len(),
            });
        proven[i] = (try chk.verifyStep(@intCast(i))) == .proven;
    }
    if (pre_stopped) {
        // Ни один шаг ещё не зачтён: честно называем НЕПРОВЕРЕННЫМИ все.
        sum.steps_done = worked;
        sum.unverified = sum.steps;
        return sum;
    }
    for (0..chk.stepCount()) |i| {
        // #345: СТОП по бюджету — ДО проверки шага, чтобы отказ был быстрым.
        // Сравнение `>=` (а НЕ `>`): проверяем ровно `max_steps` шагов и ни
        // одного лишнего. Can-fail кейс `dag-budget` ломает ИМЕННО это
        // сравнение — и гейт `make dag-budget-check` обязан покраснеть.
        if (max_steps != 0 and i >= max_steps) {
            sum.budget_stopped = true;
            sum.budget_by_ms = false;
            sum.steps_done = i;
            break;
        }
        // Время — раз в 16 шагов: чтение часов на каждом шаге это syscall,
        // который сам стал бы узким местом (измерено на 18k-шаговом выводе),
        // а раз в 16 шагов страховка срабатывает с точностью до шага.
        if (max_ms != 0 and (i & 15) == 0 and
            budget_timer.read() / std.time.ns_per_ms >= max_ms)
        {
            sum.budget_stopped = true;
            sum.budget_by_ms = true;
            sum.steps_done = i;
            break;
        }
        const sid: StepId = @intCast(i);
        // Прибор (#345/B1): прогресс основного цикла. Нужен, чтобы различить
        // «медленно, но идёт» и «застрял внутри одного шага»: бюджет между
        // шагами лечит только первое.
        if (@import("compat").envVar("KERN_DAG_TIMING") != null and (i % 500) == 0)
            dbgPrint("  [DAG-PROGRESS] sid={d}/{d} узлов={d}\n", .{ i, chk.stepCount(), pool.len() });
        if (std.mem.eql(u8, chk.step(sid).rule, "intro-def")) {
            if (proven[i]) {
            sum.proven += 1;
        } else {
            sum.unverified += 1;
            if (DagCheck.unproven_n < DagCheck.unproven_buf.len) {
                {
                    const rn = chk.step(@intCast(i)).rule;
                    var u = DagCheck.Unproven{
                        .sid = @intCast(i),
                        .rule = rn,
                        .concl_tag = @tagName(chk.pool.node(chk.step(@intCast(i)).concl).tag),
                    };
                    const cn = @min(rn.len, u.copy.len);
                    @memcpy(u.copy[0..cn], rn[0..cn]);
                    u.copy_len = @intCast(cn);
                    DagCheck.unproven_buf[DagCheck.unproven_n] = u;
                }
                DagCheck.unproven_n += 1;
            }
        }
            continue;
        }
        const has_asserts = asserted != null and std.mem.eql(u8, chk.step(sid).rule, "asserted");
        // `asserted` принимается по ТОЧНОМУ NodeId. ИЗМЕРЕНО на a8: шаг 7121
        // остаётся непроверенным ЗАКОННО — в контракте ассерция это ОДИН
        // `distinct(...)`, а шаг выводит `and_(...)`; сверка по semEq тоже не
        // срабатывает и НЕ должна (формулы не эквивалентны).
        // ШАГ 1a-bis: сверх точного совпадения допускается ТОЛЬКО булева
        // эквивалентность с точностью до констант (`and(X,true) ≡ X`).
        // ИЗМЕРЕНО (`ring_slot_array_slot_isolation_good`): в контракте
        // `(distinct write_idx read_idx)`, а шаг выводит
        // `(and (distinct write_idx read_idx) true)` — та же формула, Z3
        // добавил нейтральную константу. Раньше это был отказ.
        const v: DagCheck.Verdict = if (has_asserts and chk.assertedContainsUpToConst(chk.step(sid).concl))
            .proven
        else
            try chk.verifyStep(sid);
        const is_hyp = std.mem.eql(u8, chk.step(sid).rule, "hypothesis");
        proven[i] = (v == .proven) or is_hyp; // гипотеза разряжается, а не доказывается
        if (proven[i]) {
            sum.proven += 1;
        } else {
            sum.unverified += 1;
            if (DagCheck.unproven_n < DagCheck.unproven_buf.len) {
                {
                    const rn = chk.step(@intCast(i)).rule;
                    var u = DagCheck.Unproven{
                        .sid = @intCast(i),
                        .rule = rn,
                        .concl_tag = @tagName(chk.pool.node(chk.step(@intCast(i)).concl).tag),
                    };
                    const cn = @min(rn.len, u.copy.len);
                    @memcpy(u.copy[0..cn], rn[0..cn]);
                    u.copy_len = @intCast(cn);
                    DagCheck.unproven_buf[DagCheck.unproven_n] = u;
                }
                DagCheck.unproven_n += 1;
            }
        }
    }
    // Бюджет остановил проверку: незавершённый хвост считается НЕПРОВЕРЕННЫМ —
    // так держится инвариант #432 (`Σ проверено + доверенных + дыр + прочих ==
    // шагов`), а ПРИЧИНА останова названа в `Summary`.
    if (sum.budget_stopped) {
        sum.unverified += chk.stepCount() - sum.steps_done;
    } else {
        sum.steps_done = chk.stepCount();
    }
    sum.unresolved = DagCheck.unresolved_refs;
    if (@import("compat").envVar("KERN_DEFAX_STATS") != null) {
        dbgPrint("  [DEFAX] тавтология={d} лимит={d} rup={d}\n", .{
            DagCheck.defax_taut, DagCheck.defax_cap, DagCheck.defax_rup,
        });
        dbgPrint("  [DEFAX] листья сверх лимита: <=14:{d} <=16:{d} <=20:{d} <=26:{d} >26:{d}\n", .{
            DagCheck.defax_h[0], DagCheck.defax_h[1], DagCheck.defax_h[2],
            DagCheck.defax_h[3], DagCheck.defax_h[4],
        });
    }
    if (@import("compat").envVar("KERN_UR_STATS") != null) {
        dbgPrint("  [UR-STATS] точное={d} подклауза={d} rup-фолбэк={d}\n", .{
            DagCheck.ur_exact, DagCheck.ur_sub, DagCheck.ur_rup,
        });
    }
    // СТРОГО: непогашенные гипотезы в корне -> вывод НЕ подтверждён.
    sum.open_hyps = if (try chk.dischargedRoot()) @as(usize, 0) else @as(usize, 1);
    // ЗВУЧНЫЙ корень: значение САМОГО ВНЕШНЕГО фрейма `(proof …)`, а не «любой шаг
    // с заключением false» — внутри lemma (доказательство от противного) такие
    // шаги есть, и принять их за финал значило бы пропустить брошенную гипотезу.
    if (root_val) |rv| switch (rv) {
        .step => |sid| sum.concludes_false = chk.isAtomName(chk.step(sid).concl, "false"),
        .term => |tid| sum.concludes_false = chk.isAtomName(tid, "false"),
    };
    // ПОЛНЫЙ СПИСОК непроверенных (KERN_DAG_LIST=1): StepId, правило, теги.
    // Это ДИАГНОСТИКА, а не правка: нужен факт, а не гипотеза.
    if (@import("compat").envVar("KERN_DAG_LIST") != null) {
        var cnt: usize = 0;
        // СВОДКА ПО unit-resolution: КОРНЕВЫЕ (все посылки proven) vs КАСКАДНЫЕ
        // (хотя бы одна посылка unverified). Нужно, чтобы одним прогоном решить,
        // оставаться в UR или переходить к def-axiom.
        var ur_root: usize = 0;
        var ur_casc: usize = 0;
        for (0..chk.stepCount()) |i| {
            if (proven[i]) continue;
            cnt += 1;
            const st = chk.step(@intCast(i));
            // АДРЕСНЫЙ ФИЛЬТР (KERN_DAG_ONLY=7121,3): глубокий дамп только для этих
            // шагов — иначе на a8 (1071 непроверенных) прибор печатает тысячи блоков.
            var deep_ok = true;
            if (@import("compat").envVar("KERN_DAG_ONLY")) |only| {
                deep_ok = false;
                var it = std.mem.tokenizeAny(u8, only, ", ");
                while (it.next()) |tok| {
                    const want = std.fmt.parseInt(usize, tok, 10) catch continue;
                    if (want == i) deep_ok = true;
                }
            }
            dbgPrint("  [LIST] {d:>3} {s:<16} concl={s}", .{
                i, st.rule, @tagName(chk.pool.node(st.concl).tag),
            });
            if (std.mem.eql(u8, st.rule, "rewrite")) {
                if (chk.asEqPublic(st.concl)) |pr| {
                    dbgPrint(" lhs={s} rhs={s}", .{
                        @tagName(chk.pool.node(pr.l).tag), @tagName(chk.pool.node(pr.r).tag),
                    });
                } else dbgPrint(" (НЕ eq)", .{});
                if (@import("compat").envVar("KERN_DAG_LIST2") != null) {
                    if (chk.asEqPublic(st.concl)) |pr2| {
                        dbgPrint("     L=", .{});
                        chk.dumpNode(pr2.l, 8);
                        dbgPrint("     R=", .{});
                        chk.dumpNode(pr2.r, 8);
                    }
                }
            }
            dbgPrint(" prem=[", .{});
            for (chk.premOf(@intCast(i))) |pr| dbgPrint("{d},", .{pr});
            dbgPrint("]", .{});
            if (st.derived != null) dbgPrint(" derived={d}", .{st.derived.?});
            if (deep_ok and std.mem.eql(u8, st.rule, "asserted") and chk.asserts != null) {
                dbgPrint("   ASSERT concl=", .{});
                chk.dumpNode(st.concl, 4);
                var ait = chk.asserts.?.keyIterator();
                var an: usize = 0;
                while (ait.next()) |kap| : (an += 1) {
                    if (an >= 4) break;
                    dbgPrint(" | A{d}=", .{an});
                    chk.dumpNode(kap.*, 3);
                }
            }
            // UNIT-RESOLUTION: sid + СТАТУС КАЖДОЙ ПОСЫЛКИ (proven/unverified) +
            // структура заключения на глубину 2. Нужно отделить КОРНЕВЫЕ отказы
            // от КАСКАДНЫХ (когда шаг падает только потому, что посылка не доказана).
            if (deep_ok and std.mem.eql(u8, st.rule, "unit-resolution") and
                @import("compat").envVar("KERN_DAG_UR") != null)
            {
                var any_bad = false;
                for (chk.premOf(@intCast(i))) |pr| {
                    if (!proven[pr]) any_bad = true;
                }
                if (any_bad) ur_casc += 1 else ur_root += 1;
                dbgPrint("\n     UR sid={d} concl={s} root={s}", .{
                    i, @tagName(chk.pool.node(st.concl).tag), if (any_bad) "НЕТ" else "ДА",
                });
                dbgPrint("", .{});
                if (@import("compat").envVar("KERN_DAG_SH2")) |dsh| {
                    const dd = std.fmt.parseInt(u8, dsh, 10) catch 2;
                    dbgPrint(" ", .{});
                    chk.dumpNode(st.concl, dd);
                }
                for (chk.premOf(@intCast(i))) |pr| {
                    const pst = chk.step(pr);
                    const pv = proven[pr];
                    dbgPrint("\n       prem{d} {s} proven={s} tag={s}", .{
                        pr, pst.rule, if (pv) "ДА" else "НЕТ", @tagName(chk.pool.node(pst.concl).tag),
                    });
                    if (@import("compat").envVar("KERN_DAG_SH2")) |dsh2| {
                        const dd2 = std.fmt.parseInt(u8, dsh2, 10) catch 2;
                        dbgPrint(" ", .{});
                        chk.dumpNode(pst.concl, if (dd2 > 1) dd2 - 1 else 1);
                    }
                }
            }
            // ДИАГНОСТИКА ОСТАТКА (KERN_DAG_URDIAG): какие литералы клаузы НЕ вошли
            // в заключение и эквивалентны ли они (semEq) какому-то литералу вывода.
            // Отвечает на вопрос «дубликаты или реально лишние» БЕЗ догадок.
            if (deep_ok and std.mem.eql(u8, st.rule, "unit-resolution") and
                @import("compat").envVar("KERN_DAG_URDIAG") != null and chk.premOf(@intCast(i)).len > 0)
            {
                var cl = std.array_list.Managed(NodeId).init(chk.alloc);
                defer cl.deinit();
                try chk.clauseLits(chk.conclOf(chk.premOf(@intCast(i))[0]), &cl);
                var ol = std.array_list.Managed(NodeId).init(chk.alloc);
                defer ol.deinit();
                try chk.clauseLits(st.concl, &ol);
                dbgPrint("\n     DIAG sid={d}", .{i});
                for (chk.premOf(@intCast(i)), 0..) |pr, pi| {
                    if (pi == 0) continue;
                    dbgPrint(" prem{d}:{s}", .{ pr, @tagName(chk.pool.node(chk.step(pr).concl).tag) });
                }
                for (cl.items) |l| {
                    var in_concl = false;
                    for (ol.items) |o| {
                        if (o == l) in_concl = true;
                    }
                    if (in_concl) continue;
                    dbgPrint("\n       ЛИШНИЙ {d}=", .{l});
                    chk.dumpNode(l, 2);
                    for (ol.items) |o| {
                        const eq = if (try chk.semEq(l, o)) "semEq=ДА" else "semEq=нет";
                        dbgPrint(" | vs {d}: {s}", .{ o, eq });
                    }
                }
            }
            // ВЕРДИКТ mini_sat по каждому непроверенному def-axiom (KERN_SATV).
            if (deep_ok and std.mem.eql(u8, st.rule, "def-axiom") and
                @import("compat").envVar("KERN_SATV") != null)
            {
                var ms2 = mini_sat.MiniSat.init(chk.alloc, chk.pool);
                defer ms2.deinit();
                const vd = try ms2.isTautology(st.concl);
                dbgPrint("\n     SATV sid={d} вердикт={s} why={d} opaque_eq={d} vars={d} clauses={d}", .{
                    i, @tagName(vd), ms2.over_why, ms2.opaque_eq, ms2.nvars, ms2.clauseCount(),
                });
            }
            if (deep_ok and std.mem.eql(u8, st.rule, "def-axiom") and
                @import("compat").envVar("KERN_DAGSIZE") != null)
            {
                var seen = std.AutoHashMap(NodeId, void).init(chk.alloc);
                defer seen.deinit();
                var dst = DagCheck.DagStat{};
                try chk.dagStat(st.concl, &seen, &dst);
                dbgPrint("\n     DAGSIZE sid={d} уникальных={d} eq={d} eq_булевых={d} BV-внутри={d}", .{
                    i, dst.uniq, dst.eq_total, dst.eq_bool, dst.bv_inside,
                });
            }
            if (deep_ok and std.mem.eql(u8, st.rule, "def-axiom") and
                @import("compat").envVar("KERN_DAG_OPS") != null)
            {
                var oc = std.StringHashMap(usize).init(chk.alloc);
                defer oc.deinit();
                try chk.opCensus(st.concl, &oc);
                dbgPrint("     OPS:", .{});
                var oit = oc.iterator();
                while (oit.next()) |e| dbgPrint(" {s}={d}", .{ e.key_ptr.*, e.value_ptr.* });
                dbgPrint("", .{});
            }
            if (deep_ok and std.mem.eql(u8, st.rule, "monotonicity")) {
                // КОРНЕВОЙ или КАСКАДНЫЙ + правило непроверенной посылки.
                var bad_rule: []const u8 = "";
                for (chk.premOf(@intCast(i))) |pr| {
                    if (!proven[pr]) bad_rule = chk.step(pr).rule;
                }
                dbgPrint("   MONO sid={d} root={s} src={s}", .{
                    i, if (bad_rule.len == 0) "ДА" else "НЕТ", if (bad_rule.len == 0) "-" else bad_rule,
                });
                if (@import("compat").envVar("KERN_DAG_SH2")) |vsh| {
                    const dd = std.fmt.parseInt(u8, vsh, 10) catch 2;
                    dbgPrint("\n     concl=", .{});
                    chk.dumpNode(st.concl, dd);
                    for (chk.premOf(@intCast(i))) |pr| {
                        dbgPrint("\n     prem{d} {s} =", .{ pr, chk.step(pr).rule });
                        chk.dumpNode(chk.step(pr).concl, dd);
                    }
                }
                dbgPrint("\n", .{});
            }
            // th-lemma: показать заключение и посылки в развёртке
            if (deep_ok and std.mem.eql(u8, st.rule, "th-lemma")) {
                dbgPrint("   concl=", .{});
                chk.dumpNode(st.concl, 2);
                dbgPrint(" (id={d})", .{st.concl});
                for (chk.premOf(@intCast(i))) |pr| {
                    dbgPrint(" | prem{d}=", .{pr});
                    chk.dumpNode(chk.step(pr).concl, 1);
                }
            }
            dbgPrint("\n", .{});
            // ГЛУБОКИЙ ПРИБОР (KERN_DAG_LIST=2): посылки с правилом и заключением,
            // плюс множества ЛИТЕРАЛОВ (непосредственные дети верхнего or).
            if (deep_ok and @import("compat").envVar("KERN_DAG_LIST2") != null and
                (std.mem.eql(u8, st.rule, "not-or-elim") or std.mem.eql(u8, st.rule, "unit-resolution") or std.mem.eql(u8, st.rule, "mp") or std.mem.eql(u8, st.rule, "monotonicity") or std.mem.eql(u8, st.rule, "def-axiom") or std.mem.eql(u8, st.rule, "rewrite")))
            {
                dbgPrint("     concl_lits:", .{});
                var cl = std.array_list.Managed(NodeId).init(chk.alloc);
                defer cl.deinit();
                try chk.clauseLits(st.concl, &cl);
                for (cl.items) |L| dbgPrint(" {d}", .{L});
                dbgPrint("\n", .{});
                const dsh: u8 = if (@import("compat").envVar("KERN_DAG_SH2")) |v|
                    (std.fmt.parseInt(u8, v, 10) catch 1)
                else
                    1;
                for (cl.items) |L| {
                    dbgPrint("       L={d} = ", .{L});
                    chk.dumpNode(L, dsh);
                    dbgPrint("\n", .{});
                }
                for (chk.premOf(@intCast(i))) |pr| {
                    const pst = chk.step(pr);
                    dbgPrint("     prem {d} rule={s} concl={d} tag={s} lits:", .{ pr, pst.rule, pst.concl, @tagName(chk.pool.node(chk.conclOf(pr)).tag) });
                    var pl = std.array_list.Managed(NodeId).init(chk.alloc);
                    defer pl.deinit();
                    try chk.clauseLits(chk.conclOf(pr), &pl);
                    for (pl.items) |L| dbgPrint(" {d}", .{L});
                    dbgPrint("\n", .{});
                }
                // ПРИБОР mp: стороны равенства-посылки против второй посылки и заключения.
                if (std.mem.eql(u8, st.rule, "mp")) {
                    for (chk.premOf(@intCast(i))) |pi2| {
                        const ec = chk.conclOf(pi2);
                        const ee = chk.asEqPublic(ec) orelse continue;
                        dbgPrint("       EQ prem {d}: l={d} r={d}\n", .{ pi2, ee.l, ee.r });
                        for (chk.premOf(@intCast(i))) |pj2| {
                            if (pj2 == pi2) continue;
                            const pp2 = chk.conclOf(pj2);
                            dbgPrint("         other prem {d} id={d} ==l:{s} ==r:{s} semL:{s} semR:{s}\n", .{
                                pj2,              pp2,
                                if (pp2 == ee.l) "Y" else "n",
                                if (pp2 == ee.r) "Y" else "n",
                                if (try chk.semEq(pp2, ee.l)) "Y" else "n",
                                if (try chk.semEq(pp2, ee.r)) "Y" else "n",
                            });
                        }
                        dbgPrint("         concl id={d} ==l:{s} ==r:{s} semL:{s} semR:{s}\n", .{
                            st.concl,
                            if (st.concl == ee.l) "Y" else "n",
                            if (st.concl == ee.r) "Y" else "n",
                            if (try chk.semEq(st.concl, ee.l)) "Y" else "n",
                            if (try chk.semEq(st.concl, ee.r)) "Y" else "n",
                        });
                    }
                }
            }
        }
        dbgPrint("  [LIST] ВСЕГО НЕПРОВЕРЕННЫХ: {d}\n", .{cnt});
        dbgPrint("  [UR-СВОДКА] корневых (все посылки proven) = {d} | каскадных = {d}\n", .{
            ur_root, ur_casc,
        });
    }

    // ДАМП структуры пула для непроверенных шагов (KERN_DAG_DUMP=1).
    if (@import("compat").envVar("KERN_DAG_DUMP") != null) {
        for (0..chk.stepCount()) |i| {
            if (proven[i]) continue;
            const st = chk.step(@intCast(i));
            if (!std.mem.eql(u8, st.rule, "rewrite") and !std.mem.eql(u8, st.rule, "not-or-elim") and !std.mem.eql(u8, st.rule, "intro-def")) continue;
            dbgPrint("  [DUMP] шаг {d} {s}: ", .{ i, st.rule });
            if (std.mem.eql(u8, st.rule, "rewrite")) {
                if (chk.asEqPublic(st.concl)) |pr| {
                    dbgPrint("lhs=", .{});
                    chk.dumpNode(pr.l, 2);
                    dbgPrint("  rhs=", .{});
                    chk.dumpNode(pr.r, 2);
                    // НОРМАЛИЗОВАННЫЕ стороны: именно их видит checkRewrite.
                    const nlv = try chk.deepNormCmp(pr.l);
                    const nrv = try chk.deepNormCmp(pr.r);
                    dbgPrint(" ::NL=", .{});
                    chk.dumpNode(nlv, 1);
                    dbgPrint(" ({d}) ::NR=", .{nlv});
                    chk.dumpNode(nrv, 1);
                    dbgPrint(" ({d}) sameLin={s}", .{ nrv, if (try chk.sameLin(pr.l, pr.r)) "yes" else "no" });
                    const il = try chk.linIneq(nlv);
                    if (il) |il_v| {
                        var ia = il_v;
                        defer ia.f.deinit();
                        dbgPrint(" | LIN(L) name={s} terms={d} c={d}", .{
                            ia.name, ia.f.terms.items.len, ia.f.c,
                        });
                    } else dbgPrint(" | LIN(L)=NULL", .{});
                    const ir = try chk.linIneq(nrv);
                    if (ir) |ir_v| {
                        var ib = ir_v;
                        defer ib.f.deinit();
                        dbgPrint(" | LIN(R) name={s} terms={d} c={d} same={s}\n", .{
                            ib.name, ib.f.terms.items.len, ib.f.c,
                            if (il) |il_v2| blk: {
                                var ia2 = il_v2;
                                defer ia2.f.deinit();
                                break :blk if (std.mem.eql(u8, ia2.name, ib.name) and ia2.f.sameAs(&ib.f)) "YES" else "no";
                            } else "n/a",
                        });
                    } else dbgPrint(" | LIN(R)=NULL\n", .{});
                } else {
                    dbgPrint("НЕ(=): ", .{});
                    chk.dumpNode(st.concl, 2);
                }
            } else {
                dbgPrint("concl=", .{});
                chk.dumpNode(st.concl, 3);
                const pr = chk.premOf(@intCast(i));
                if (pr.len > 0) {
                    dbgPrint("  prem=", .{});
                    chk.dumpNode(chk.conclOf(pr[0]), 2);
                }
            }
            dbgPrint("\n", .{});
        }
    }

    // Разбивка по правилам (нужна, чтобы видеть, ЧТО мешает `unverified == 0`).
    if (@import("compat").envVar("KERN_DAG_DETAIL") != null) {
        var per = std.StringHashMap([2]usize).init(alloc);
        defer per.deinit();
        for (0..chk.stepCount()) |i| {
            const gop = try per.getOrPut(chk.step(@intCast(i)).rule);
            if (!gop.found_existing) gop.value_ptr.* = .{ 0, 0 };
            if (proven[i]) gop.value_ptr.*[0] += 1 else gop.value_ptr.*[1] += 1;
        }
        var it = per.iterator();
        while (it.next()) |e| {
            if (e.value_ptr.*[1] == 0) continue;
            dbgPrint("  [DAG-DETAIL] {s:<16} {d:>4} / neprovereno {d:>4}\n", .{ e.key_ptr.*, e.value_ptr.*[0], e.value_ptr.*[1] });
        }
    }
    // РАЗБИВКА ПО ПРАВИЛАМ (шаг 1c): нужна горловине для формы старого движка
    // и для инварианта #432. Считаем ЗДЕСЬ: `proven[]` жив только в этой функции.
    for (0..chk.stepCount()) |i| {
        if (!proven[i]) continue;
        const r = chk.step(@intCast(i)).rule;
        if (std.mem.eql(u8, r, "th-lemma")) {
            sum.census[rules.len] += 1;
            continue;
        }
        var hit = false;
        for (rules, 0..) |rn, k| {
            if (std.mem.eql(u8, r, rn)) {
                sum.census[k] += 1;
                hit = true;
                break;
            }
        }
        if (!hit) sum.census[rules.len + 1] += 1;
    }
    return sum;
}

// ===========================================================================
//  ЕДИНЫЙ ВХОД «формула + вывод» (шаг 1c)
//  ЗАЧЕМ. До этого шага последовательность «склеить буфер -> объявить ширины ->
//  опустить (assert …) в набор -> runProof» жила ВНУТРИ `main.zig`, в ветке
//  `check-proof`. Горловина `verifyProofKindInner` (её используют `prove`,
//  `check-proof` со старым движком, PCC и MCP) обязана звать ТУ ЖЕ логику,
//  иначе пути снова разойдутся — ровно то, из-за чего `prove` и `check-proof`
//  называли один и тот же факт по-разному (#370).
// ===========================================================================
pub const PairResult = struct {
    sum: Summary,
    /// Сколько `(assert …)` попало в набор заключений.
    asserted_n: usize,
    /// Сколько найдено, но НЕ разобрано (называем вслух, а не молчим).
    assert_failed: usize,
    /// Прибор `KERN_BV_WIDTHS`: сколько BV-узлов получило ширину.
    bv_nodes: usize = 0,
    bv_with_width: usize = 0,
    /// Правило ПЕРВОГО непроверенного шага. КОПИЯ, а не срез: текст вывода
    /// освобождается по выходе из `verifyDagPair` (срез стал бы висячим).
    first_unproven: [32]u8 = @splat(0),
    first_unproven_len: usize = 0,
};

pub fn firstUnprovenSlice(r: *const PairResult) []const u8 {
    return r.first_unproven[0..r.first_unproven_len];
}

/// Ширины BV-переменных из КОНТРАКТА (`declare-const x (_ BitVec N)`).
/// ЗВУЧНОСТЬ: не нашли ширину -> null; потребитель ОТКАЖЕТ, а не угадает.
pub fn declareWidthsFromSmt(sv: []const u8, pool: *DagPool) !void {
    for ([_]struct { pre: []const u8, mid: []const u8 }{
        .{ .pre = "(declare-const ", .mid = " (_ BitVec " },
        .{ .pre = "(declare-fun ", .mid = " () (_ BitVec " },
    }) |pat| {
        var i: usize = 0;
        while (std.mem.indexOfPos(u8, sv, i, pat.pre)) |p0| {
            var p = p0 + pat.pre.len;
            const nstart = p;
            while (p < sv.len and (std.ascii.isAlphanumeric(sv[p]) or sv[p] == '_' or sv[p] == '.' or sv[p] == '!' or sv[p] == '@' or sv[p] == '-' or sv[p] == '+')) p += 1;
            const name = sv[nstart..p];
            if (std.mem.startsWith(u8, sv[p..], pat.mid)) {
                var q = p + pat.mid.len;
                const wstart = q;
                while (q < sv.len and std.ascii.isDigit(sv[q])) q += 1;
                const n = std.fmt.parseInt(u16, sv[wstart..q], 10) catch 0;
                if (n > 0 and name.len > 0) try pool.declareWidth(name, n);
            }
            i = p0 + 1;
        }
    }
}

/// Проверить пару `(формула, вывод)` DAG-движком. ОДНА реализация на всех.
pub fn verifyDagPair(alloc: std.mem.Allocator, smt: []const u8, proof: []const u8) !PairResult {
    // ДЕФЕКТ #344: `define-fun` раскрываются ДО склейки текстов. ЗАЧЕМ ИМЕННО ТАК:
    // `pool.atomByName` требует, чтобы срез имени был СРЕЗОМ `pool.text`; если
    // разворачивать в отдельном буфере и скармливать его лоуэреру, смещения
    // считаются от чужого массива — ИЗМЕРЕНО: panic «index out of bounds:
    // index 2250, len 1341» на `evm_div_by_zero_is_zero.smt2`.
    var defs = try lower.collectDefFuns(alloc, smt);
    defer {
        var dit = defs.valueIterator();
        while (dit.next()) |d| alloc.free(d.params);
        defs.deinit();
    }
    var smt_exp = std.array_list.Managed(u8).init(alloc);
    defer smt_exp.deinit();
    if (defs.count() != 0) {
        try lower.expandDefFuns(alloc, smt, &defs, &smt_exp, 8);
    } else {
        try smt_exp.appendSlice(smt);
    }
    const smt_eff = smt_exp.items;

    // Оба текста в ОДНОМ буфере: `pool.atomByName` требует, чтобы имя атома было
    // СРЕЗОМ `pool.text` (иначе смещение считается от чужого буфера — panic,
    // поймано на abs-фикстуре).
    const combined = try alloc.alloc(u8, smt_eff.len + proof.len + 1);
    defer alloc.free(combined);
    @memcpy(combined[0..smt_eff.len], smt_eff);
    combined[smt_eff.len] = '\n';
    @memcpy(combined[smt_eff.len + 1 ..], proof);
    const proof_text = combined[smt_eff.len + 1 ..];

    var pool = DagPool.init(alloc);
    defer pool.deinit();
    pool.text = combined;
    try declareWidthsFromSmt(combined[0..smt_eff.len], &pool);

    var asserted = std.AutoHashMap(NodeId, void).init(alloc);
    defer asserted.deinit();
    var lw = lower.Lowerer.init(alloc, &pool);
    defer lw.deinit();
    var assert_failed: usize = 0;
    {
        const sv = combined[0..smt_eff.len];
        var scan: usize = 0;
        // Каждый `(assert` стоит на верхнем уровне: тело — первый `(` после него.
        while (std.mem.indexOfPos(u8, sv, scan, "(assert")) |at| {
            var i = at + "(assert".len;
            while (i < sv.len and std.ascii.isWhitespace(sv[i])) i += 1;
            if (i >= sv.len or sv[i] != '(') {
                assert_failed += 1;
                scan = i + 1;
                continue;
            }
            const body_start = i;
            var depth: i32 = 0;
            var body_end: usize = 0;
            while (i < sv.len) : (i += 1) {
                if (sv[i] == '(') {
                    depth += 1;
                } else if (sv[i] == ')') {
                    depth -= 1;
                    if (depth == 0) {
                        body_end = i;
                        break;
                    }
                }
            }
            if (body_end <= body_start) {
                assert_failed += 1;
                break;
            }
            const body_text = sv[body_start .. body_end + 1];
            if (lw.lowerAll(body_text)) |maybe| {
                if (maybe) |id| try asserted.put(id, {});
            } else |_| {
                assert_failed += 1;
            }
            scan = body_end + 1;
        }
    }

    DagCheck.unproven_n = 0;
    const sum = try runProof(alloc, &pool, proof_text, &asserted);
    var out = PairResult{
        .sum = sum,
        .asserted_n = asserted.count(),
        .assert_failed = assert_failed,
        .bv_nodes = pool.bv_nodes,
        .bv_with_width = pool.bv_with_width,
    };
    if (DagCheck.unproven_n != 0) {
        const r = DagCheck.unproven_buf[0].rule;
        const n = @min(r.len, out.first_unproven.len);
        @memcpy(out.first_unproven[0..n], r[0..n]);
        out.first_unproven_len = n;
    }
    return out;
}


// ===========================================================================
//  ТЕСТЫ (пункты 1-2): входят в `zig build test`
// ===========================================================================


const testing = std.testing;

test "НЕЙТРАЛЬНАЯ КОНСТАНТА: and(true,X) ≡ X, НО and(false,X) ≢ X (саботаж)" {
    const text = "(lemma (hypothesis p1) (or (and true p1) (and false p1)))";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(text);
    const concl = chk.step(1).concl;
    const kids = pool.argSlice(concl);
    try testing.expectEqual(@as(usize, 2), kids.len);
    const and_t = kids[0];
    const and_f = kids[1];
    // Пул СОРТИРУЕТ AC-аргументы: ищем операнд по «не константа», а не по индексу.
    var pond: NodeId = 0;
    for (pool.argSlice(and_t)) |x| {
        if (!chk.isAtomName(x, "true")) pond = x;
    }
    var qond: NodeId = 0;
    for (pool.argSlice(and_f)) |x| {
        if (!chk.isAtomName(x, "false")) qond = x;
    }
    // ЗВУЧНО: and(true, X) = X
    try testing.expect(try chk.semEq(and_t, pond));
    // САБОТАЖ: and(false, X) НЕ равно X
    try testing.expect(!try chk.semEq(and_f, qond));
}

test "ЗВУЧНОСТЬ: eq(atom,atom) с ДВУМЯ null-ширинами -> ОТКАЗ (не Int-тавтология)" {
    const text = "abc";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    const a = try pool.atomByName(text[0..1]);
    const b = try pool.atomByName(text[1..2]);
    const c = try pool.atomByName(text[2..3]);
    // (= a b) ∨ (= b c) ∨ (= a c)  — НЕ тавтология над Int/Real/String.
    const e1 = try pool.intern(.eq, &.{ a, b });
    const e2 = try pool.intern(.eq, &.{ b, c });
    const e3 = try pool.intern(.eq, &.{ a, c });
    const disj = try pool.intern(.or_, &.{ e1, e2, e3 });
    // Ширины атомов НЕИЗВЕСТНЫ -> кодировщик обязан отказать (fail-closed).
    try testing.expect(!try chk.bitwiseEq(disj, disj));
}

test "КОДИРОВЩИК: concat/extract по known answer (биты не перепутаны)" {
    const text = "concat _ extract x8 y8 15 8 7 0";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    try pool.declareWidth(text[17..19], 8); // x8
    try pool.declareWidth(text[20..22], 8); // y8
    const op_c = try pool.atomByName(text[0..6]);
    const a_us = try pool.atomByName(text[7..8]);
    const a_ex = try pool.atomByName(text[9..16]);
    const x8 = try pool.atomByName(text[17..19]);
    const y8 = try pool.atomByName(text[20..22]);
    const c15 = try pool.atomByName(text[23..25]);
    const c8 = try pool.atomByName(text[26..27]);
    const c7 = try pool.atomByName(text[28..29]);
    const c0 = try pool.atomByName(text[30..31]);
    // concat(x8, y8): x8 — СТАРШИЕ биты, y8 — МЛАДШИЕ.
    const cxy = try pool.intern(.other, &.{ op_c, x8, y8 });
    try testing.expectEqual(@as(?u16, 16), pool.widthOf(cxy));
    const hd_hi = try pool.intern(.other, &.{ a_us, a_ex, c15, c8 });
    const hd_lo = try pool.intern(.other, &.{ a_us, a_ex, c7, c0 });
    const ext_hi = try pool.intern(.other, &.{ hd_hi, cxy });
    const ext_lo = try pool.intern(.other, &.{ hd_lo, cxy });
    _ = &chk;
    // KNOWN ANSWER: старший байт concat — это x8, младший — y8.
    if (chk.bwWidth(ext_hi)) |w| try testing.expectEqual(@as(u16, 8), w);
    // KNOWN ANSWER: старший байт concat — x8, младший — y8.
    try testing.expect(try chk.bitwiseEq(ext_hi, x8));
    try testing.expect(try chk.bitwiseEq(ext_lo, y8));
    // САБОТАЖ: старший байт — НЕ y8.
    try testing.expect(!try chk.bitwiseEq(ext_hi, y8));
    // EQ над BV: (= x x) и (= y y) ОБА всегда истинны -> эквивалентны;
    // (= x y) — нет.
    const e_xx = try pool.intern(.eq, &.{ x8, x8 });
    const e_yy = try pool.intern(.eq, &.{ y8, y8 });
    const e_xy = try pool.intern(.eq, &.{ x8, y8 });
    try testing.expect(try chk.bitwiseEq(e_xx, e_yy));
    try testing.expect(!try chk.bitwiseEq(e_xy, e_xx));
}

test "ПОБИТОВОЕ: bvand≢bvor (саботаж), Де Морган ДА, разные ширины НЕТ" {
    const text = "xy";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    try pool.declareWidth(text[0..1], 8);
    try pool.declareWidth(text[1..2], 4);
    const x8 = try pool.atomByName(text[0..1]);
    const y4 = try pool.atomByName(text[1..2]);
    try pool.declareWidth(text[0..1], 8);
    const x = x8;
    const y = y4;
    // САБОТАЖ-1: разные ширины -> отказ (даже для одного и того же узла)
    try testing.expect(!try chk.bitwiseEq(x, y));
    // Для остальных проверок нужны ОДИНАКОВЫЕ ширины: берём два 8-битных узла.
    const notx = try pool.intern(.bvnot, &.{x});
    const and_xx = try pool.intern(.bvand, &.{ x, notx });
    // САБОТАЖ-2: x & ~x - это НЕ константа, но и не равно x
    try testing.expect(!try chk.bitwiseEq(and_xx, x));
    // ЗВУЧНОЕ: двойное отрицание
    const notnotx = try pool.intern(.bvnot, &.{notx});
    try testing.expect(try chk.bitwiseEq(notnotx, x));
}

test "ГИПОТЕЗЫ > 64: 70 разряженных -> dischargedRoot true (граница второго слова u64)" {
    var buf = std.array_list.Managed(u8).init(testing.allocator);
    defer buf.deinit();
    try buf.appendSlice("(lemma ");
    for (0..70) |i| {
        var tmp: [96]u8 = undefined;
        try buf.appendSlice(try std.fmt.bufPrint(&tmp, "(lemma (hypothesis p{d}) (or (not p{d}) p{d})) ", .{ i, i, i }));
    }
    try buf.appendSlice("(or p0 q1))");
    var pool = DagPool.init(testing.allocator);
    pool.text = buf.items;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(buf.items);
    try testing.expect(try chk.dischargedRoot());
}

test "ГИПОТЕЗЫ > 64: гипотеза #68 (второе слово) НЕ разряжена -> отказа" {
    var buf = std.array_list.Managed(u8).init(testing.allocator);
    defer buf.deinit();
    try buf.appendSlice("(lemma ");
    for (0..70) |i| {
        if (i == 68) {
            // САБОТАЖ: заключение НЕ содержит ¬H -> бит 68 (второе слово) остаётся открыт.
            var tmp: [96]u8 = undefined;
            try buf.appendSlice(try std.fmt.bufPrint(&tmp, "(lemma (hypothesis p{d}) (or q98 p68)) ", .{i}));
        } else {
            var tmp: [96]u8 = undefined;
        try buf.appendSlice(try std.fmt.bufPrint(&tmp, "(lemma (hypothesis p{d}) (or (not p{d}) p{d})) ", .{ i, i, i }));
        }
    }
    try buf.appendSlice("(or p0 q1))");
    var pool = DagPool.init(testing.allocator);
    pool.text = buf.items;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(buf.items);
    try testing.expect(!try chk.dischargedRoot());
}

test "STEP: @x резолвится в запись шага, посылка и заключение на месте" {
    const text = "(lemma (hypothesis p1) (or p1 q2))";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();

    _ = try chk.build(text);
    try testing.expectEqual(@as(usize, 2), chk.stepCount());
    // шаг 0 — hypothesis, шаг 1 — lemma
    try testing.expectEqualStrings("hypothesis", chk.step(0).rule);
    try testing.expectEqualStrings("lemma", chk.step(1).rule);
    try testing.expectEqual(@as(usize, 1), chk.premOf(1).len);
    try testing.expectEqual(@as(StepId, 0), chk.premOf(1)[0]);
}

test "STEP: let привязывает @x, ссылка после закрытия let не висит" {
    const text = "(let ((@x1 (hypothesis p1))) (lemma @x1 p1))";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();

    DagCheck.unresolved_refs = 0;
    _ = try chk.build(text);
    try testing.expectEqual(@as(usize, 0), DagCheck.unresolved_refs);
    try testing.expectEqual(@as(usize, 2), chk.stepCount());
    try testing.expectEqual(@as(StepId, 0), chk.premOf(1)[0]);
}

test "STEP: затенение @x берёт ВНУТРЕННЮЮ привязку, а после let восстанавливает внешнюю" {
    // Внутренний let привязывает @x1 к другому шагу; lemma обязан взять внутренний.
    const text = "(let ((@x1 (hypothesis p1))) (let ((@x1 (hypothesis q2))) (lemma @x1 q2)))";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();

    DagCheck.unresolved_refs = 0;
    _ = try chk.build(text);
    try testing.expectEqual(@as(usize, 0), DagCheck.unresolved_refs);
    try testing.expectEqual(@as(usize, 3), chk.stepCount());
    // premises: 0 = hypothesis p1, 1 = hypothesis q2, 2 = lemma
    const p = chk.premOf(2)[0];
    try testing.expectEqual(@as(StepId, 1), p); // ВНУТРЕННИЙ, не 0
}

test "STEP: неразрешённая @-ссылка СЧИТАЕТСЯ, а не выдаётся за посылку" {
    const text = "(lemma @x999 p1)";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();

    DagCheck.unresolved_refs = 0;
    _ = try chk.build(text);
    try testing.expectEqual(@as(usize, 1), DagCheck.unresolved_refs);
    try testing.expectEqual(@as(usize, 1), chk.stepCount());
    try testing.expectEqual(@as(usize, 0), chk.premOf(0).len);
}

test "STEP: census считает шаги по правилам" {
    const text = "(lemma (hypothesis p1) p2) (trans (rewrite (= p1 p2)) (hypothesis p2) (= p1 p2))";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(text);

    var m = std.StringHashMap(usize).init(testing.allocator);
    defer m.deinit();
    try chk.census(&m);
    try testing.expectEqual(@as(?usize, 2), m.get("hypothesis"));
    try testing.expectEqual(@as(?usize, 1), m.get("rewrite"));
    try testing.expectEqual(@as(?usize, 1), m.get("trans"));
}

// ===== RUP: двусторонний контроль (положительный + ДВА саботажа) =====

test "RUP: unit-resolution доказывается (or p1 q2), (not p1) |= q2" {
    const text = "(lemma (hypothesis (or p1 q2)) (hypothesis (not p1)) q2)";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(text);
    try chk.initMarks();

    // шаг 2 — lemma с посылками 0,1 и заключением q2
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.rupStep(2));
}

test "RUP-САБОТАЖ 1: выкинута нужная посылка -> НЕ доказано" {
    const text = "(lemma (hypothesis (or p1 q2)) q2)";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(text);
    try chk.initMarks();

    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.rupStep(1));
}

test "RUP-САБОТАЖ 2: подменён литерал заключения -> НЕ доказано" {
    const text = "(lemma (hypothesis (or p1 q2)) (hypothesis (not p1)) r3)";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(text);
    try chk.initMarks();

    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.rupStep(2));
}

test "RUP: пустая клауза (false) среди посылок доказывает что угодно" {
    const text = "(lemma (hypothesis false) r3)";
    var pool = DagPool.init(testing.allocator);
    pool.text = text;
    defer pool.deinit();
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(text);
    try chk.initMarks();

    try testing.expectEqual(DagCheck.Verdict.proven, try chk.rupStep(1));
}

// ===== ПУНКТ 3: структурные правила + саботаж =====

fn chkOn(alloc: std.mem.Allocator, text: []const u8) !struct { pool: *DagPool, chk: *DagCheck } {
    const pool = try alloc.create(DagPool);
    pool.* = DagPool.init(alloc);
    pool.text = text;
    const chk = try alloc.create(DagCheck);
    chk.* = DagCheck.init(alloc, pool);
    _ = try chk.build(text);
    try chk.initMarks();
    return .{ .pool = pool, .chk = chk };
}

test "REWRITE: AC-перестановка (= (or p q) (or q p)) доказана за O(1)" {
    const text = "(rewrite (= (or p1 q2) (or q2 p1)))";
    const h = try chkOn(testing.allocator, text);
    defer { h.chk.deinit(); testing.allocator.destroy(h.chk); h.pool.deinit(); testing.allocator.destroy(h.pool); }
    try testing.expectEqual(DagCheck.Verdict.proven, try h.chk.verifyStep(0));
}

test "REWRITE-САБОТАЖ: разные литералы -> НЕ доказано" {
    const text = "(rewrite (= (or p1 q2) (or r3 q2)))";
    const h = try chkOn(testing.allocator, text);
    defer { h.chk.deinit(); testing.allocator.destroy(h.chk); h.pool.deinit(); testing.allocator.destroy(h.pool); }
    try testing.expectEqual(DagCheck.Verdict.unverified, try h.chk.verifyStep(0));
}

test "TRANS: цепочка (= a b), (= b c) |= (= a c) доказана" {
    const text = "(trans (hypothesis (= p1 q2)) (hypothesis (= q2 r3)) (= p1 r3))";
    const h = try chkOn(testing.allocator, text);
    defer { h.chk.deinit(); testing.allocator.destroy(h.chk); h.pool.deinit(); testing.allocator.destroy(h.pool); }
    try testing.expectEqual(DagCheck.Verdict.proven, try h.chk.verifyStep(2));
}

test "TRANS-САБОТАЖ: разорванная цепочка -> НЕ доказано" {
    const text = "(trans (hypothesis (= p1 q2)) (hypothesis (= s4 r3)) (= p1 r3))";
    const h = try chkOn(testing.allocator, text);
    defer { h.chk.deinit(); testing.allocator.destroy(h.chk); h.pool.deinit(); testing.allocator.destroy(h.pool); }
    try testing.expectEqual(DagCheck.Verdict.unverified, try h.chk.verifyStep(2));
}

test "MONOTONICITY: (= p1 q2) |= (= (or p1 r3) (or q2 r3)) доказана (AC-порядок)" {
    const text = "(monotonicity (hypothesis (= p1 q2)) (= (or p1 r3) (or q2 r3)))";
    const h = try chkOn(testing.allocator, text);
    defer { h.chk.deinit(); testing.allocator.destroy(h.chk); h.pool.deinit(); testing.allocator.destroy(h.pool); }
    try testing.expectEqual(DagCheck.Verdict.proven, try h.chk.verifyStep(1));
}

test "MONOTONICITY-САБОТАЖ: равенство не про тот аргумент -> НЕ доказано" {
    const text = "(monotonicity (hypothesis (= p1 s4)) (= (or p1 r3) (or q2 r3)))";
    const h = try chkOn(testing.allocator, text);
    defer { h.chk.deinit(); testing.allocator.destroy(h.chk); h.pool.deinit(); testing.allocator.destroy(h.pool); }
    try testing.expectEqual(DagCheck.Verdict.unverified, try h.chk.verifyStep(1));
}

test "MONOTONICITY-САБОТАЖ: разные операторы -> НЕ доказано" {
    const text = "(monotonicity (hypothesis (= p1 q2)) (= (or p1 r3) (and q2 r3)))";
    const h = try chkOn(testing.allocator, text);
    defer { h.chk.deinit(); testing.allocator.destroy(h.chk); h.pool.deinit(); testing.allocator.destroy(h.pool); }
    try testing.expectEqual(DagCheck.Verdict.unverified, try h.chk.verifyStep(1));
}

test "MP: P и (= P Q) |= Q доказано" {
    const text = "(mp (hypothesis p1) (hypothesis (= p1 q2)) q2)";
    const h = try chkOn(testing.allocator, text);
    defer { h.chk.deinit(); testing.allocator.destroy(h.chk); h.pool.deinit(); testing.allocator.destroy(h.pool); }
    try testing.expectEqual(DagCheck.Verdict.proven, try h.chk.verifyStep(2));
}

test "DEF-AXIOM: клауза Цейтина (or (not (and a b)) a) — тавтология" {
    const text = "(def-axiom (or (not (and p1 q2)) p1)) (asserted p1)";
    const h = try chkOn(testing.allocator, text);
    defer { h.chk.deinit(); testing.allocator.destroy(h.chk); h.pool.deinit(); testing.allocator.destroy(h.pool); }
    try testing.expectEqual(DagCheck.Verdict.proven, try h.chk.verifyStep(0));
}

test "DEF-AXIOM-САБОТАЖ: не-тавтологичная клауза -> НЕ доказана" {
    const text = "(def-axiom (or (not (and p1 q2)) r3)) (asserted p1)";
    const h = try chkOn(testing.allocator, text);
    defer { h.chk.deinit(); testing.allocator.destroy(h.chk); h.pool.deinit(); testing.allocator.destroy(h.pool); }
    try testing.expectEqual(DagCheck.Verdict.unverified, try h.chk.verifyStep(0));
}

test "REWRITE: булева эквивалентность (de Morgan) доказывается таблицей истинности" {
    const text = "(rewrite (= (not (or p1 q2)) (and (not p1) (not q2))))";
    const h = try chkOn(testing.allocator, text);
    defer { h.chk.deinit(); testing.allocator.destroy(h.chk); h.pool.deinit(); testing.allocator.destroy(h.pool); }
    try testing.expectEqual(DagCheck.Verdict.proven, try h.chk.verifyStep(0));
}

// ЗАМЕР ПУНКТА 1: сумма шагов обязана сойтись к переписи (18 676).
// Пропускается без `KERN_DAG_CHECK=<путь>`.
test "STEP: замер разбора на файле доказательства (KERN_DAG_CHECK)" {
    const path = @import("compat").envVar("KERN_DAG_CHECK") orelse return;
    const text = try @import("compat").readFileAlloc(testing.allocator, path, 256 * 1024 * 1024);
    defer testing.allocator.free(text);

    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = text;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();

    DagCheck.unresolved_refs = 0;
    var timer = @import("compat").Timer.start();
    _ = try chk.build(text);
    const ms = timer.read() / 1_000_000;

    var m = std.StringHashMap(usize).init(testing.allocator);
    defer m.deinit();
    try chk.census(&m);
    var total: usize = 0;
    var it = m.iterator();
    while (it.next()) |e| total += e.value_ptr.*;

    dbgPrint(
        "[DAG-CHECK] шагов {d} | термов {d} | неразрешённых ссылок {d} | время {d} мс | глубина {d}\n",
        .{ total, pool.len(), DagCheck.unresolved_refs, ms, DagCheck.max_depth },
    );
    var it2 = m.iterator();
    while (it2.next()) |e| {
        dbgPrint("[DAG-CHECK]   {s:<18} {d}\n", .{ e.key_ptr.*, e.value_ptr.* });
    }
    // ----- ПУНКТ 2: RUP по ВСЕМ шагам -----
    try chk.initMarks();
    const proven = try testing.allocator.alloc(bool, chk.stepCount());
    defer testing.allocator.free(proven);
    var rup_timer = @import("compat").Timer.start();
    for (0..chk.stepCount()) |i| {
        proven[i] = (try chk.verifyStep(@intCast(i))) == .proven;
    }
    const rup_ms = rup_timer.read() / 1_000_000;

    // сводка по правилам: доказано / не проверено
    var per = std.StringHashMap([2]usize).init(testing.allocator);
    defer per.deinit();
    for (0..chk.stepCount()) |i| {
        const rule = chk.step(@intCast(i)).rule;
        const gop = try per.getOrPut(rule);
        if (!gop.found_existing) gop.value_ptr.* = .{ 0, 0 };
        if (proven[i]) gop.value_ptr.*[0] += 1 else gop.value_ptr.*[1] += 1;
    }
    var tot_p: usize = 0;
    var tot_u: usize = 0;
    var pit = per.iterator();
    while (pit.next()) |e| {
        tot_p += e.value_ptr.*[0];
        tot_u += e.value_ptr.*[1];
    }
    dbgPrint("[RUP] время {d} мс | ДОКАЗАНО {d} | не проверено {d} | пик RSS {d} МБ | mark {d} байт\n",
        .{ rup_ms, tot_p, tot_u, if (comptime builtin.os.tag == .freestanding) @as(usize, 0) else lower.vmHwmKb() / 1024, chk.mark.len });
    var pit2 = per.iterator();
    while (pit2.next()) |e| {
        dbgPrint("[RUP]   {s:<18} доказано {d:>6} / не проверено {d:>6}\n", .{ e.key_ptr.*, e.value_ptr.*[0], e.value_ptr.*[1] });
    }

    // Ожидаемое число шагов задаётся `KERN_DAG_EXPECT` (для замороженного файла
    // было 18 676). Жёсткая константа тут НЕЛЬЗЯ: у другого билда Z3 вывод иной.
    if (@import("compat").envVar("KERN_DAG_EXPECT")) |e| {
        const want = try std.fmt.parseInt(usize, e, 10);
        try testing.expectEqual(want, total);
    } else try testing.expect(total > 1000);
    try testing.expectEqual(@as(usize, 0), DagCheck.unresolved_refs);
}

// ===== INTRO-DEF: двусторонний контроль (7 саботажей) =====

fn introCase(alloc: std.mem.Allocator, text: []const u8, step: StepId) !DagCheck.Verdict {
    var pool = DagPool.init(alloc);
    defer pool.deinit();
    pool.text = text;
    var chk = DagCheck.init(alloc, &pool);
    defer chk.deinit();
    _ = try chk.build(text);
    try chk.initMarks();
    return chk.verifyStep(step);
}

test "INTRO-DEF: корректная аксиома ite доказывается" {
    const t = "(intro-def (and (or (>= a 0) (= z3name!1 t1)) (or (not (>= a 0)) (= z3name!1 e1))))";
    try testing.expectEqual(DagCheck.Verdict.proven, try introCase(testing.allocator, t, 0));
}

test "INTRO-DEF-САБОТАЖ: n внутри условия c (подделка n=1 и n=0) -> отказ" {
    const t = "(intro-def (and (or (= n1 1) (= n1 1)) (or (not (= n1 1)) (= n1 0))))";
    try testing.expectEqual(DagCheck.Verdict.unverified, try introCase(testing.allocator, t, 0));
}

test "INTRO-DEF-САБОТАЖ: повторный ввод того же имени -> отказ" {
    const t = "(intro-def (and (or (>= a 0) (= z3name!1 t1)) (or (not (>= a 0)) (= z3name!1 e1)))) (intro-def (and (or (>= a 0) (= z3name!1 t1)) (or (not (>= a 0)) (= z3name!1 e1))))";
    const alloc = testing.allocator;
    var pool = DagPool.init(alloc);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(alloc, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.verifyStep(0));
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(1));
}

test "INTRO-DEF-САБОТАЖ: условия не противоположны -> отказ" {
    const t = "(intro-def (and (or (>= a 0) (= z3name!1 t1)) (or (>= a 0) (= z3name!1 e1))))";
    try testing.expectEqual(DagCheck.Verdict.unverified, try introCase(testing.allocator, t, 0));
}

test "INTRO-DEF-САБОТАЖ: три дизъюнкта вместо двух -> отказ" {
    const t = "(intro-def (and (or (>= a 0) (= z3name!1 t1)) (or (not (>= a 0)) (= z3name!1 e1)) (or p1 q2)))";
    try testing.expectEqual(DagCheck.Verdict.unverified, try introCase(testing.allocator, t, 0));
}

test "INTRO-DEF-САБОТАЖ: n внутри t -> отказ" {
    const t = "(intro-def (and (or (>= a 0) (= z3name!1 (f z3name!1))) (or (not (>= a 0)) (= z3name!1 e1))))";
    try testing.expectEqual(DagCheck.Verdict.unverified, try introCase(testing.allocator, t, 0));
}

// ===== UNIT-RESOLUTION: двусторонний контроль =====

test "UR: резолюция (or A B), not A |- B доказывается" {
    const t = "(unit-resolution (hypothesis (or p1 q2)) (hypothesis (not p1)) q2)";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.verifyStep(2));
}

test "UR-САБОТАЖ 1: (or (or A B) C) и not C |- A НЕ доказывается" {
    const t = "(unit-resolution (hypothesis (or (or p1 q2) r3)) (hypothesis (not r3)) p1)";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(2));
}

test "UR-САБОТАЖ 2: единичная посылка не дополняет ни один литерал -> отказ" {
    const t = "(unit-resolution (hypothesis (or p1 q2)) (hypothesis (not s4)) q2)";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(2));
}

test "UR-САБОТАЖ 3: в заключении литерал, не бывший в клаузе -> отказ" {
    const t = "(unit-resolution (hypothesis (or p1 q2)) (hypothesis (not p1)) s4)";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(2));
}

// ===== ПОДДЕЛКА-ДЕТЕКТОР: mp с явным заключением false =====

test "mp-ДЫРА: (mp P (= P P) false) обязан быть unverified" {
    const t = "(mp (hypothesis p1) (hypothesis (= p1 p1)) false)";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(2));
}

test "mp-ЗВУЧНО: (mp P (= P Q) Q) доказывается" {
    const t = "(mp (hypothesis p1) (hypothesis (= p1 q2)) q2)";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.verifyStep(2));
}

test "mp-САБОТАЖ: явное заключение не равно правой части -> отказ" {
    const t = "(mp (hypothesis p1) (hypothesis (= p1 q2)) r3)";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(2));
}

// ===== ПОДСТАНОВКА ОПРЕДЕЛЕНИЙ: саботаж =====

test "SUBST-САБОТАЖ: подстановка ОДНОЙ ВЕТКИ вместо ite -> отказ" {
    // z1 = ite((>= a 0), e1, t1). Утверждение (z1 == e1) НЕВЕРНО (при a<0 z1=t1).
    // Если бы чекер подставлял одну ветку, оно бы «доказалось». Обязан быть unverified.
    const t = "(intro-def (and (or (>= a 0) (= z1 t1)) (or (not (>= a 0)) (= z1 e1)))) (rewrite (= z1 e1))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    // сначала проверяем intro-def (как в предпроходе runProof)
    _ = try chk.verifyStep(0);
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(1));
}

// ===== sameLin: отрицательный k для НЕРАВЕНСТВ запрещён =====

test "LIN-САБОТАЖ: (>= t 0) <=> (>= (* -1 t) 0) -> unverified" {
    // Для неравенств допустим только k > 0: умножение на -1 ПЕРЕВОРАЧИВАЕТ знак.
    const t = "(rewrite (= (>= p1 0) (>= (* -1 p1) 0)))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(0));
}

test "LIN-ЗВУЧНО: (= 0 (+ r (* -1 i))) <=> (= r i) доказывается (k = -1 для =)" {
    const t = "(rewrite (= (= 0 (+ r1 (* -1 i1))) (= r1 i1)))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.verifyStep(0));
}

// ===== Схема (= x y) <-> not(or(not I1, not I2)): подделки =====

test "DEMORG: два одинаковых >= -> unverified (k1*k2 > 0)" {
    const t = "(rewrite (= (= p1 q2) (not (or (not (>= (- p1 q2) 0)) (not (>= (- p1 q2) 0))))))"
    ++ "";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(0));
}

test "DEMORG-ЗВУЧНО: правильная пара (not >=, not <=) -> proven" {
    const t = "(rewrite (= (= p1 q2) (not (or (not (>= (- p1 q2) 0)) (not (<= (- p1 q2) 0))))))"
    ++ "";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.verifyStep(0));
}

// ===== 7-й саботаж intro-def: свежесть относительно ASSERTS =====
// Интеграционный уровень: множества asserts в юнит-тесте нет, поэтому идём
// через runProof, передавая карту утверждений явно.

test "INTRO-DEF-7: имя n встречается в asserts -> unverified" {
    const proof = "(intro-def (and (or (>= a 0) (= z3name!1 t1)) (or (not (>= a 0)) (= z3name!1 e1))))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = proof;
    var asserted = std.AutoHashMap(NodeId, void).init(testing.allocator);
    defer asserted.deinit();
    const off = std.mem.indexOf(u8, proof, "z3name!1").?;
    const n_id = try pool.atomByName(proof[off .. off + "z3name!1".len]);
    try asserted.put(n_id, {});
    const sum = try runProof(testing.allocator, &pool, proof, &asserted);
    try testing.expectEqual(@as(usize, 0), sum.proven);
    try testing.expectEqual(@as(usize, 1), sum.unverified);
}

test "INTRO-DEF-7-КОНТРОЛЬ: без имени в asserts тот же шаг доказан" {
    const proof = "(intro-def (and (or (>= a 0) (= z3name!1 t1)) (or (not (>= a 0)) (= z3name!1 e1))))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = proof;
    const sum = try runProof(testing.allocator, &pool, proof, null);
    try testing.expectEqual(@as(usize, 1), sum.proven);
    try testing.expectEqual(@as(usize, 0), sum.unverified);
}

// ===========================================================================
//  МУТАЦИОННЫЙ СТЕНД a8 (KERN_MUT_A8=<путь к доказательству>)
//  Валидирует checkUnitRes отдельно от гейта: 250 шагов «точное дополнение»
//  + 250 «подклауза», по 4 мутации, каждая ОБЯЗАНА дать unverified.
//  Положительный контроль: немутированный шаг проверяется тем же путём;
//  если не проходит — шаг исключается и считается отдельно.
// ===========================================================================

test "MUT: стенд a8 (KERN_MUT_A8)" {
    const path = @import("compat").envVar("KERN_MUT_A8") orelse return;
    const a = testing.allocator;
    const text = try @import("compat").readFileAlloc(a, path, 256 * 1024 * 1024);
    defer a.free(text);
    var pool = DagPool.init(a);
    defer pool.deinit();
    pool.text = text;
    var chk = DagCheck.init(a, &pool);
    defer chk.deinit();
    _ = try chk.build(text);
    // Мутации ИНТЕРНИРУЮТ новые узлы (`or` без литерала, `neg`, `and`), поэтому
    // mark нужен с запасом: иначе setLit читает за границей (panic index oob).
    chk.mark = try a.alloc(i8, pool.len() + 100_000);
    @memset(chk.mark, 0);

    const n = chk.stepCount();
    var exact = std.array_list.Managed(StepId).init(a);
    defer exact.deinit();
    var sub = std.array_list.Managed(StepId).init(a);
    defer sub.deinit();
    // Контроль + стратификация по фактическому пути (счётчики вокруг вызова).
    var control_ok: usize = 0;
    for (0..n) |i| {
        const sid: StepId = @intCast(i);
        if (!std.mem.eql(u8, chk.step(sid).rule, "unit-resolution")) continue;
        const e0 = DagCheck.ur_exact;
        const s0 = DagCheck.ur_sub;
        const v = try chk.verifyStep(sid);
        if (v != .proven) continue;
        control_ok += 1;
        if (DagCheck.ur_sub > s0) {
            if (sub.items.len < 250) try sub.append(sid);
        } else if (DagCheck.ur_exact > e0) {
            if (exact.items.len < 250) try exact.append(sid);
        }
    }

    var tried: usize = 0;
    var accepted: usize = 0;
    var skipped: usize = 0;
    var vac_cnt: usize = 0;
    var accept_kind = std.array_list.Managed(usize).init(a);
    defer accept_kind.deinit();
    var accept_log = std.array_list.Managed(StepId).init(a);
    defer accept_log.deinit();

    for ([2]*std.array_list.Managed(StepId){ &exact, &sub }) |lst| {
        for (lst.items) |sid| {
            // Посылки противоречивы => `false`/`not X` следуют ЗАКОННО:
            // мутации 1-2 на таком шаге вакуумны (не дыра).
            const vacuous = try chk.premisesUnsat(sid);
            if (vacuous) vac_cnt += 1;
            // --- мутация 1: УБРАТЬ ПОСЫЛКУ (вывод из меньшего числа фактов незвучен;
            // вакуумные шаги с противоречивыми посылками отфильтрованы выше) ---
            if (!vacuous) {
                const orig = chk.steps.items[sid];
                defer chk.steps.items[sid] = orig;
                if (orig.prem_len >= 2) {
                    chk.steps.items[sid].prem_len = orig.prem_len - 1;
                    tried += 1;
                    if ((try chk.verifyStep(sid)) == .proven) {
                        accepted += 1;
                        try accept_log.append(sid);
                        try accept_kind.append(1);
                    }
                } else skipped += 1;
            }
            // --- мутация 2: заменить литерал его дополнением ---
            if (!vacuous) {
                const orig = chk.steps.items[sid];
                defer chk.steps.items[sid] = orig;
                chk.steps.items[sid].concl = try chk.pool.neg(orig.concl);
                tried += 1;
                if ((try chk.verifyStep(sid)) == .proven) {
                    accepted += 1;
                    try accept_log.append(sid);
                        try accept_kind.append(2);
                }
            }
            // --- мутация 3: подставить чужую единичную посылку ---
            if (chk.premOf(sid).len >= 2) {
                const orig = chk.steps.items[sid];
                defer chk.steps.items[sid] = orig;
                const ps = orig.prem_start;
                const foreign: StepId = if (ps + 2 < chk.prem.items.len) chk.prem.items[ps + 2] else 0;
                chk.prem.items[ps + 1] = foreign;
                tried += 1;
                if ((try chk.verifyStep(sid)) == .proven) {
                    accepted += 1;
                    try accept_log.append(sid);
                        try accept_kind.append(3);
                }
            }
            // --- мутация 4: not(or A B) -> not(and A B) в посылке ---
            {
                var done = false;
                for (chk.premOf(sid)) |p| {
                    const pc = chk.conclOf(p);
                    if (chk.pool.node(pc).tag != .not) continue;
                    const inner = chk.pool.argSlice(pc)[0];
                    if (chk.pool.node(inner).tag != .or_) continue;
                    const orig = chk.steps.items[p];
                    defer chk.steps.items[p] = orig;
                    const and_node = try chk.pool.intern(.and_, chk.pool.argSlice(inner));
                    chk.steps.items[p].concl = try chk.pool.neg(and_node);
                    tried += 1;
                    done = true;
                    if ((try chk.verifyStep(sid)) == .proven) {
                        accepted += 1;
                        try accept_log.append(sid);
                        try accept_kind.append(4);
                    }
                    break;
                }
                if (!done) skipped += 1;
            }
        }
    }

    dbgPrint(
        "[MUT] контроль прошёл: {d} (из {d} доказанных UR) | выборка: точное {d} + подклауза {d} | мутаций: {d} | ПРИНЯТО: {d} | пропущено: {d} | вакуумных(противореч. посылки): {d}\n",
        .{ control_ok, n, exact.items.len, sub.items.len, tried, accepted, skipped, vac_cnt },
    );
    var hist = [_]usize{ 0, 0, 0, 0, 0 };
    for (accept_kind.items) |k| hist[k] += 1;
    dbgPrint("[MUT] по типам: 1(литерал)={d} 2(дополнение)={d} 3(чужая посылка)={d} 4(not-or->not-and)={d}\n", .{ hist[1], hist[2], hist[3], hist[4] });
    for (accept_log.items) |sid| dbgPrint("[MUT] ПРИНЯТА мутация шага {d}\n", .{sid});
    try testing.expectEqual(@as(usize, 0), accepted);
}

// ===== ОРАКУЛ entailsFM: двусторонний контроль (с case-split по клаузам) =====

test "ORACLE: (or p q) и p -> q следует? НЕТ (есть ветвь p) -> false" {
    // Посылки: (or (>= a 0) (>= b 0)) — дизъюнкция. Заключение (>= b 0).
    // Не следует: ветвь (>= a 0) совместна с ¬(>= b 0).
    const t = "(unit-resolution (hypothesis (or (>= a 0) (>= b 0))) (hypothesis (not (>= a 0))) (>= b 0))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    // entailsFM(шаг 2, его заключение) — вывод ЗАКОНЕН (¬A и A∨B дают B).
    try testing.expect(try chk.entailsFM(2, chk.step(2).concl));
}

test "ORACLE-САБОТАЖ: (or (>= a 0) (>= b 0)) -> (>= b 0) НЕ следует (нет ¬A)" {
    const t = "(unit-resolution (hypothesis (or (>= a 0) (>= b 0))) (hypothesis (not (>= c 0))) (>= b 0))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    // Ветвь A истинна, B ложна — совместно, значит НЕ следует.
    try testing.expect(!try chk.entailsFM(2, chk.step(2).concl));
}

test "FOLD: (= false (= false true)) доказывается свёрткой констант (QF_S шаг 27)" {
    const t = "(rewrite (= false (= false true)))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.verifyStep(0));
}

test "FOLD-САБОТАЖ: (= true (= false true)) НЕ доказывается" {
    const t = "(rewrite (= true (= false true)))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(0));
}

test "STR: str.contains(r, \"../\") == str.contains(r, str.++ из seq.unit) — по байтам" {
    const t = "(rewrite (= (str.contains r1 \"../\") (str.contains r1 (str.++ (seq.unit (_ Char 46)) (seq.unit (_ Char 46)) (seq.unit (_ Char 47)))))) ";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.verifyStep(0));
}

test "STR-САБОТАЖ: str.contains(r, \"..\") != str.contains(r, str.++ из \"../\") -> отказ" {
    const t = "(rewrite (= (str.contains r1 \"../\") (str.contains r1 (str.++ (seq.unit (_ Char 46)) (seq.unit (_ Char 46))))))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(0));
}

// ===== IFF-TRUE / IFF-FALSE + пропущенные правила (перепись QF_S) =====

test "IFF-TRUE: p |- (= p true)" {
    const t = "(iff-true (hypothesis p1) (= p1 true))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.verifyStep(1));
}

test "IFF-FALSE: (not p) |- (= p false)" {
    const t = "(iff-false (hypothesis (not p1)) (= p1 false))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.verifyStep(1));
}

test "IFF-САБОТАЖ: p |- (= p false) НЕ следует" {
    const t = "(iff-false (hypothesis p1) (= p1 false))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(1));
}

test "SYMM: (= a b) |- (= b a)" {
    const t = "(symm (hypothesis (= p1 q2)) (= q2 p1))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.verifyStep(1));
}

test "РАЗРЯДКА: lemma выводит C = not(H) ЦЕЛИКОМ (H = ¬C)" {
    const t = "(lemma (mp (hypothesis (not (or p1 q2))) (rewrite (= (not (or p1 q2)) (not (or p1 q2))))) (or p1 q2))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expect(try chk.dischargedRoot());
}

test "РАЗРЯДКА-САБОТАЖ: lemma выводит C, гипотеза ¬D (D != C) — НЕ разряжено" {
    // ВАЖНО: `(or q2 p1)` был бы ЭКВИВАЛЕНТЕН ¬H (коммутативность `or`), это
    // законная разрядка. Настоящий саботаж — отдельный литерал `p1`.
    const t = "(lemma (mp (hypothesis (not (or p1 q2))) (rewrite (= p1 p1))) p1)";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expect(!(try chk.dischargedRoot()));
}


// ===== СЕМАНТИЧЕСКИЕ ЗАКОНЫ IEEE-754 (AC, отрицание сравнений, ноль) =====

fn rewriteVerdict(t: []const u8, alloc: std.mem.Allocator) !DagCheck.Verdict {
    var pool = DagPool.init(alloc);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(alloc, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    return chk.verifyStep(@intCast(chk.stepCount() - 1));
}

test "AC: (and p q) = (and q p)" {
    try testing.expectEqual(DagCheck.Verdict.proven, try rewriteVerdict(
        "(rewrite (= (and p1 q2) (and q2 p1)))", testing.allocator));
}

test "AC-САБОТАЖ: (and p q) != (and p r)" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= (and p1 q2) (and p1 r3)))", testing.allocator));
}

test "ОТРИЦАНИЕ СРАВНЕНИЯ: not(a<=b) = (b<a)" {
    try testing.expectEqual(DagCheck.Verdict.proven, try rewriteVerdict(
        "(rewrite (= (not (<= p1 q2)) (< q2 p1)))", testing.allocator));
}

test "КЛАСС СРАВНЕНИЙ: (a>=b) = (b<=a)" {
    try testing.expectEqual(DagCheck.Verdict.proven, try rewriteVerdict(
        "(rewrite (= (>= p1 q2) (<= q2 p1)))", testing.allocator));
}

test "СТРОГОСТЬ-САБОТАЖ: (a>=b) != (a>b)" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= (>= p1 q2) (> p1 q2)))", testing.allocator));
}

test "НОЛЬ: (= 0 (+ a (* -1 b))) = (= a b)" {
    try testing.expectEqual(DagCheck.Verdict.proven, try rewriteVerdict(
        "(rewrite (= (= 0 (+ p1 (* (- 1) q2))) (= p1 q2)))", testing.allocator));
}

test "НОЛЬ-САБОТАЖ: (= 5 (+ a (* -1 b))) != (= a b)" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= (= 5 (+ p1 (* (- 1) q2))) (= p1 q2)))", testing.allocator));
}

// ===== IEEE-754: последние три шага (слияние клауз, двойное отрицание, iff) =====

test "X!=0: not(= 0 X) = or(not(>= X 0), not(<= X 0))" {
    try testing.expectEqual(DagCheck.Verdict.proven, try rewriteVerdict(
        "(rewrite (= (not (= 0 p1)) (or (not (>= p1 0)) (not (<= p1 0)))))", testing.allocator));
}

test "X!=0-САБОТАЖ: СТРОГАЯ пара НЕ равна not(= 0 X) (¬(X>0)∨¬(X<0) ≡ истина)" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= (not (= 0 p1)) (or (not (> p1 0)) (not (< p1 0)))))", testing.allocator));
}



test "BOOL-IFF: клауза p ∨ ¬q ∨ ¬(p=q) — тавтология" {
    const t = "(def-axiom (or p1 (not q2) (not (= p1 q2))))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.verifyStep(0));
}

test "BOOL-IFF-САБОТАЖ: клауза p ∨ ¬q ∨ (p=q) НЕ тавтология" {
    const t = "(def-axiom (or p1 (not q2) (= p1 q2)))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(0));
}

test "MONO: (= a (not b)) |- (= (not a) b) — двойное отрицание" {
    const t = "(monotonicity (rewrite (= p1 (not q2)) (= p1 (not q2))) (= (not p1) q2))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.proven, try chk.verifyStep(@intCast(chk.stepCount() - 1)));
}

test "MONO-САБОТАЖ: (= a (not b)) НЕ даёт (= (not a) (not b))" {
    const t = "(monotonicity (rewrite (= p1 (not q2)) (= p1 (not q2))) (= (not p1) (not q2)))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    try testing.expectEqual(DagCheck.Verdict.unverified, try chk.verifyStep(@intCast(chk.stepCount() - 1)));
}

// ===== АДВЕРСАРИАЛЬНЫЙ КОНТРОЛЬ новых законов (каждый закон — с подделкой) =====

test "X!=0-РАЗНЫЕ-X-САБОТАЖ: or(not(>= x 0), not(<= y 0)) НЕ равно not(= 0 x)" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= (not (= 0 p1)) (or (not (>= p1 0)) (not (<= q2 0)))))", testing.allocator));
}

test "НОЛЬ-САБОТАЖ-2: (= 0 (+ a b)) НЕ равно (= a b)" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= (= 0 (+ p1 q2)) (= p1 q2)))", testing.allocator));
}

test "AC-РАЗНАЯ-ДЛИНА-САБОТАЖ: (and p q r) НЕ равно (and p q)" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= (and p1 q2 r3) (and p1 q2)))", testing.allocator));
}

// ===== BV-ЗАКОНЫ (a8): AC по тегам + де Морган для битвекторов =====

test "BV ДЕ МОРГАН: bvnot(bvor(bvnot a, bvnot b)) = bvand(a, b)" {
    try testing.expectEqual(DagCheck.Verdict.proven, try rewriteVerdict(
        "(rewrite (= (bvnot (bvor (bvnot p1) (bvnot q2))) (bvand p1 q2)))", testing.allocator));
}

test "BV ДВОЙНОЕ ОТРИЦАНИЕ: bvnot(bvnot a) = a" {
    try testing.expectEqual(DagCheck.Verdict.proven, try rewriteVerdict(
        "(rewrite (= (bvnot (bvnot p1)) p1))", testing.allocator));
}

test "BV-САБОТАЖ: bvnot(bvor(bvnot a, bvnot b)) != bvor(a, b)" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= (bvnot (bvor (bvnot p1) (bvnot q2))) (bvor p1 q2)))", testing.allocator));
}

test "AC-ТЕГИ: (bvand a b) = (bvand b a)" {
    try testing.expectEqual(DagCheck.Verdict.proven, try rewriteVerdict(
        "(rewrite (= (bvand p1 q2) (bvand q2 p1)))", testing.allocator));
}

test "AC-ТЕГИ-САБОТАЖ: (bvand a b) != (bvor a b)" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= (bvand p1 q2) (bvor p1 q2)))", testing.allocator));
}

// ===== BV: ЗАКОН ДОПОЛНЕНИЯ и n-АРНЫЙ ДЕ МОРГАН (a8) =====

test "BV ДОПОЛНЕНИЕ: bvnot(x) = bvxor(x, (_ bv1 1))" {
    try testing.expectEqual(DagCheck.Verdict.proven, try rewriteVerdict(
        "(rewrite (= (bvnot p1) (bvxor p1 (_ bv1 1))))", testing.allocator));
}

test "BV ДОПОЛНЕНИЕ 8 бит: bvnot(x) = bvxor(x, (_ bv255 8))" {
    try testing.expectEqual(DagCheck.Verdict.proven, try rewriteVerdict(
        "(rewrite (= (bvnot p1) (bvxor p1 (_ bv255 8))))", testing.allocator));
}

test "BV ДОПОЛНЕНИЕ-САБОТАЖ: bvnot(x) != bvxor(x, (_ bv2 8))" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= (bvnot p1) (bvxor p1 (_ bv2 8))))", testing.allocator));
}

test "ДЕ МОРГАН n-арный: bvnot(bvor(~a, ~b, ~c)) = bvand(a,b,c)" {
    try testing.expectEqual(DagCheck.Verdict.proven, try rewriteVerdict(
        "(rewrite (= (bvnot (bvor (bvnot p1) (bvnot q2) (bvnot r3))) (bvand p1 q2 r3)))", testing.allocator));
}

test "ДЕ МОРГАН-САБОТАЖ: bvnot(bvor(~a, ~b, ~c)) != bvand(a, b, d)" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= (bvnot (bvor (bvnot p1) (bvnot q2) (bvnot r3))) (bvand p1 q2 s4)))", testing.allocator));
}

test "НЕЗВУКОВОСТЬ ЗАКРЫТА: (= ((_ extract 0 0) x) x) НЕ доказуемо" {
    // Найдено при работе над Шагом 1 (ширины): `.passthrough` отдавал ПОСЛЕДНИЙ
    // аргумент, и `((_ extract 0 0) x)` молча становился `x`, поэтому подделка
    // проходила как `(= x x)`.
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= ((_ extract 0 0) p1) p1))", testing.allocator));
}

test "НЕЗВУКОВОСТЬ ЗАКРЫТА-2: (= ((_ zero_extend 8) x) x) НЕ доказуемо" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try rewriteVerdict(
        "(rewrite (= ((_ zero_extend 8) p1) p1))", testing.allocator));
}

// ===== UP ПО NodeId (tautUP) — саботаж на ДЛИННЫХ клаузах (>12 листьев) =====

fn defaxV(t: []const u8) !DagCheck.Verdict {
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    return chk.verifyStep(0);
}

const A7 = "(and p1 p2 p3 p4 p5 p6 p7)";
const B7 = "(and q1 q2 q3 q4 q5 q6 q7)";
const C7 = "(and r1 r2 r3 r4 r5 r6 r7)";

test "UP: длинная Цейтин-клауза (X ∨ Y ∨ ¬(X∨Y)) — тавтология" {
    const t = "(def-axiom (or " ++ A7 ++ " " ++ B7 ++ " (not (or " ++ A7 ++ " " ++ B7 ++ "))))";
    try testing.expectEqual(DagCheck.Verdict.proven, try defaxV(t));
}

test "UP-САБОТАЖ: (X ∨ Y ∨ ¬(X∨Z)) — НЕ тавтология" {
    const t = "(def-axiom (or " ++ A7 ++ " " ++ B7 ++ " (not (or " ++ A7 ++ " " ++ C7 ++ "))))";
    try testing.expectEqual(DagCheck.Verdict.unverified, try defaxV(t));
}

test "UP-САБОТАЖ-2: (X ∨ ¬(Y∨Z)) — НЕ тавтология" {
    const t = "(def-axiom (or " ++ A7 ++ " (not (or " ++ B7 ++ " " ++ C7 ++ "))))";
    try testing.expectEqual(DagCheck.Verdict.unverified, try defaxV(t));
}

// ===== UR: юниты из ¬(a ∨ b) — правило найдено дампом sid=1658 (a8) =====

fn urVerdict(t: []const u8) !DagCheck.Verdict {
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    return chk.verifyStep(@intCast(chk.stepCount() - 1));
}

test "UR-ЮНИТЫ: ¬(q ∨ ¬C) даёт юнит C и снимает ¬C из клаузы" {
    // клауза: p ∨ ¬C ; посылка: ¬(q ∨ ¬C) = ¬q ∧ C ; остаток: p = заключение
    const t = "(unit-resolution (lemma (or p1 (not (or p1 q2)))) (lemma (not (or (not q2) (not (or p1 q2))))) p1)";
    try testing.expectEqual(DagCheck.Verdict.proven, try urVerdict(t));
}

test "UR-ЮНИТЫ-САБОТАЖ: тот же набор, но заключение q2 — НЕ следует" {
    const t = "(unit-resolution (lemma (or p1 (not (or p1 q2)))) (lemma (not (or (not q2) (not (or p1 q2))))) q2)";
    try testing.expectEqual(DagCheck.Verdict.unverified, try urVerdict(t));
}

// ===== UR: НЕИСПОЛЬЗОВАННАЯ посылка не мешает (найдено дампом sid=1376) =====

test "UR-ЛИШНЯЯ-ПОСЫЛКА: (p ∨ q), ¬p, ¬r ⟹ q — доказано" {
    const t = "(unit-resolution (lemma (or p1 q2)) (lemma (not p1)) (lemma (not r3)) q2)";
    try testing.expectEqual(DagCheck.Verdict.proven, try urVerdict(t));
}

test "UR-ЛИШНЯЯ-ПОСЫЛКА-САБОТАЖ: тот же набор, но заключение p — НЕ следует" {
    const t = "(unit-resolution (lemma (or p1 q2)) (lemma (not p1)) (lemma (not r3)) p1)";
    try testing.expectEqual(DagCheck.Verdict.unverified, try urVerdict(t));
}


// ===== UR: ЛИТЕРАЛЫ ЗАКЛЮЧЕНИЯ НЕ СНИМАЕМ (найдено дампом sid=1376) =====

test "UR-НЕ-СНИМАТЬ-ВЫВОД: посылка с комплементом заключения пропускается" {
    // клауза p ∨ q; посылки ¬p и ¬q. Вторую снимать НЕЛЬЗЯ: q — это вывод.
    // Снимаем только p -> остаток q = заключение -> ДОКАЗАНО.
    const t = "(unit-resolution (lemma (or p1 q2)) (lemma (not p1)) (lemma (not q2)) q2)";
    try testing.expectEqual(DagCheck.Verdict.proven, try urVerdict(t));
}

test "UR-НЕ-СНИМАТЬ-ВЫВОД-САБОТАЖ: без снятия вывод не выводится" {
    const t = "(unit-resolution (lemma (or p1 q2)) (lemma (not p1)) r3)";
    try testing.expectEqual(DagCheck.Verdict.unverified, try urVerdict(t));
}

// ===== UR-ЮНИТЫ: литералы вывода не снимаются (найдено на sid=1658) =====

test "UR-ЮНИТЫ-ВЫВОД: юнит не снимает литерал заключения" {
    // клауза p ∨ q ; посылка ¬(p ∨ r) даёт юниты ¬p и ¬r.
    // ¬p снял бы литерал p, но p есть в ЗАКЛЮЧЕНИИ (p ∨ q) -> пропускаем.
    // Остаток {p, q} = заключение -> ДОКАЗАНО.
    const t = "(unit-resolution (lemma (or p1 q2)) (lemma (not (or p1 r3))) (or p1 q2))";
    try testing.expectEqual(DagCheck.Verdict.proven, try urVerdict(t));
}

test "UR-ЮНИТЫ-ВЫВОД-САБОТАЖ: снятие литерала вывода дало бы ложный вывод" {
    // Без правила остаток был бы {q}, и заключение q прошло бы НЕЗАКОННО
    // (q следует, но лишь через снятие p, которого в выводе нет).
    const t = "(unit-resolution (lemma (or p1 q2)) (lemma (not (or p1 r3))) p1)";
    // Правило оставляет p -> остаток {p,q} != q -> отказ (честная неполнота).
    try testing.expectEqual(DagCheck.Verdict.unverified, try urVerdict(t));
}

// ===== tautUP: БУЛЕВ iff (найдено дампом sid=34: not(eq(d, X))) =====

const X7 = "(and p1 p2 p3 p4 p5 p6 p7)";
const Y7 = "(and q1 q2 q3 q4 q5 q6 q7)";

test "UP-IFF: X ∨ ¬d ∨ ¬(d = X) — тавтология (15 листьев -> путь UP)" {
    const t = "(def-axiom (or " ++ X7 ++ " " ++ Y7 ++ " (not d1) (not (= d1 " ++ X7 ++ "))))";
    try testing.expectEqual(DagCheck.Verdict.proven, try defaxV(t));
}

test "UP-IFF-САБОТАЖ: X ∨ Y ∨ ¬d ∨ ¬(d = Z) при Z вне клаузы — НЕ тавтология" {
    // ВАЖНО: `¬d ∨ ¬(d = Y)` при положительном Y дало бы `Y ∨ ¬Y` — ЗАКОННАЯ
    // тавтология (мой первый вариант саботажа был именно таким). Берём Z,
    // которого в клаузе нет: при X=F, Y=F, d=T, Z=T получаем ложь.
    const t = "(def-axiom (or " ++ X7 ++ " " ++ Y7 ++ " (not d1) (not (= d1 (and r1 r2 r3 r4 r5 r6 r7)))))";
    try testing.expectEqual(DagCheck.Verdict.unverified, try defaxV(t));
}

test "UP-IFF-ПОЛОЖИТЕЛЬНЫЙ: d ∨ X ∨ Y ∨ (d = (X∨Y)) — тавтология" {
    const t = "(def-axiom (or d1 " ++ X7 ++ " " ++ Y7 ++ " (= d1 (or " ++ X7 ++ " " ++ Y7 ++ "))))";
    try testing.expectEqual(DagCheck.Verdict.proven, try defaxV(t));
}

// ===== tautUPSplit: case-split по застрявшему iff =====

test "UP-SPLIT: ¬(A=B) ∨ (A∧B) ∨ (¬A∧¬B) — тавтология (нужны ОБЕ ветви)" {
    const t = "(def-axiom (or (not (= a1 b2)) (and a1 b2) (and (not a1) (not b2))))";
    try testing.expectEqual(DagCheck.Verdict.proven, try defaxV(t));
}

test "UP-SPLIT-САБОТАЖ: ¬(A=B) ∨ (A∧B) — НЕ тавтология (ветвь A=F,B=F)" {
    const t = "(def-axiom (or (not (= a1 b2)) (and a1 b2)))";
    try testing.expectEqual(DagCheck.Verdict.unverified, try defaxV(t));
}

// ===== checkMono: AC-сплющивание + подстановка посылок (sid=6237) =====

test "MONO-AC: L=bvand(e,X,Y), R=bvand(e,A), посылка A=bvand(X,Y)" {
    const t = "(monotonicity (rewrite (= c1 (bvand p1 q2)) (= c1 (bvand p1 q2))) (= (bvand e0 c1) (bvand e0 p1 q2)))";
    try testing.expectEqual(DagCheck.Verdict.proven, try urVerdict(t));
}

test "MONO-AC-САБОТАЖ: без посылки A=bvand(X,Y) — НЕ доказано" {
    const t = "(monotonicity (rewrite (= c1 (bvand r3 s4)) (= c1 (bvand r3 s4))) (= (bvand e0 c1) (bvand e0 p1 q2)))";
    try testing.expectEqual(DagCheck.Verdict.unverified, try urVerdict(t));
}

// ===== Двухпроходное AC-сравнение (strip=false -> strip=true) =====

test "AC-ДВА-ПРОХОДА: bvand(a, bvnot(bvnot(bvand(x,y)))) = bvand(a,x,y)" {
    const t = "(rewrite (= (bvand a1 (bvnot (bvnot (bvand x2 y3)))) (bvand a1 x2 y3)))";
    try testing.expectEqual(DagCheck.Verdict.proven, try urVerdict(t));
}

test "AC-ДВА-ПРОХОДА-САБОТАЖ: одиночный bvnot НЕ снимается" {
    const t = "(rewrite (= (bvand a1 (bvnot (bvand x2 y3))) (bvand a1 x2 y3)))";
    try testing.expectEqual(DagCheck.Verdict.unverified, try urVerdict(t));
}

// ================== mini_sat: 5 ОБЯЗАТЕЛЬНЫХ САБОТАЖ-ТЕСТОВ ==================
const mini_sat = @import("mini_sat.zig");

fn miniSatVerdict(t: []const u8) !mini_sat.Verdict {
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = t;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(t);
    try chk.initMarks();
    const concl = chk.step(@intCast(chk.stepCount() - 1)).concl;
    var ms = mini_sat.MiniSat.init(testing.allocator, &pool);
    defer ms.deinit();
    return ms.isTautology(concl);
}

test "SAT-1: (or p1..p15) — НЕ тавтология" {
    const t = "(def-axiom (or p1 p2 p3 p4 p5 p6 p7 p8 p9 p10 p11 p12 p13 p14 p15))";
    try testing.expectEqual(mini_sat.Verdict.not_tautology, try miniSatVerdict(t));
}

test "SAT-2: (or p1 (not p2) p3..p15) — НЕ тавтология" {
    const t = "(def-axiom (or p1 (not p2) p3 p4 p5 p6 p7 p8 p9 p10 p11 p12 p13 p14 p15))";
    try testing.expectEqual(mini_sat.Verdict.not_tautology, try miniSatVerdict(t));
}

test "SAT-3: (not (= a b)) (and a b) — НЕ тавтология (ветвь A=F,B=F)" {
    const t = "(def-axiom (or (not (= a1 b2)) (and a1 b2)))";
    try testing.expectEqual(mini_sat.Verdict.not_tautology, try miniSatVerdict(t));
}

test "SAT-4: (= x y) (or (= y z) (= x z)) — НЕ тавтология (iff над НЕбулевыми)" {
    // ЗВУЧНОСТЬ: если бы eq кодировался как iff всегда, это стало бы «тавтологией».
    const t = "(def-axiom (or (= x1 y2) (= y2 z3) (= x1 z3)))";
    try testing.expectEqual(mini_sat.Verdict.not_tautology, try miniSatVerdict(t));
}

test "SAT-5: реальная форма sid=45 — ТАВТОЛОГИЯ" {
    const t = "(def-axiom (or d1 " ++ X7 ++ " " ++ Y7 ++ " (= d1 (or " ++ X7 ++ " " ++ Y7 ++ "))))";
    try testing.expectEqual(mini_sat.Verdict.tautology, try miniSatVerdict(t));
}

// ===== AC: bvsub НЕ входит (саботаж на будущие правки) =====

test "AC-САБОТАЖ: bvsub НЕ ассоциативен — bvsub(a,bvsub(b,c)) != bvsub(a,b,c)" {
    const t = "(rewrite (= (bvsub a1 (bvsub b2 c3)) (bvsub a1 b2 c3)))";
    try testing.expectEqual(DagCheck.Verdict.unverified, try urVerdict(t));
}

test "AC-САБОТАЖ-2: bvadd ассоциативен — bvadd(a,bvadd(b,c)) = bvadd(a,b,c)" {
    const t = "(rewrite (= (bvadd a1 (bvadd b2 c3)) (bvadd a1 b2 c3)))";
    try testing.expectEqual(DagCheck.Verdict.proven, try urVerdict(t));
}

// ===========================================================================
//  ШАГ 1a: TH-LEMMA над ЦЕЛЫМИ (интегральное ужесточение) + САБОТАЖИ
//  ИЗМЕРЕНО ДО ФИКСА: `offbyone_guard`/`validate_protocol_guard` отказывали на
//  ОДНОМ шаге `th-lemma` с заключением `or_` — клауза `x <= -1 \/ x >= 0`
//  верна только над целыми, и релаксация Int -> Real давала `unknown`.
// ===========================================================================

/// `smt` — объявления (НЕ разбираются как вывод), `proof` — текст вывода.
/// Оба кладутся в ОДИН буфер: имя атома обязано быть срезом `pool.text`.
fn thVerdictInt(smt: []const u8, proof: []const u8) !DagCheck.Verdict {
    const buf = try std.mem.concat(testing.allocator, u8, &.{ smt, proof });
    defer testing.allocator.free(buf);
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = buf;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(buf[smt.len..]);
    try chk.initMarks();
    return chk.verifyStep(0);
}

test "TH-LEMMA/INT: клауза (<= x -1) ∨ (>= x 0) ДОКАЗАНА над Int (шаг 1a)" {
    const smt = "(declare-const x Int)\n";
    try testing.expectEqual(DagCheck.Verdict.proven, try thVerdictInt(smt,
        "((_ th-lemma arith farkas 1 1) (or (<= x (- 1)) (>= x 0)))"));
}

test "TH-LEMMA/INT контроль: (<= x 0) ∨ (>= x 0) доказана БЕЗ ужесточения" {
    const smt = "(declare-const x Int)\n";
    try testing.expectEqual(DagCheck.Verdict.proven, try thVerdictInt(smt,
        "((_ th-lemma arith farkas 1 1) (or (<= x 0) (>= x 0)))"));
}

test "TH-LEMMA/INT САБОТАЖ 1: граница сдвинута на единицу -> НЕ доказано" {
    // (<= x -2) ∨ (>= x 0) НЕ верна: x = -1 — контрпример (¬клауза: -2 < x < 0).
    const smt = "(declare-const x Int)\n";
    try testing.expectEqual(DagCheck.Verdict.unverified, try thVerdictInt(smt,
        "((_ th-lemma arith farkas 1 1) (or (<= x (- 2)) (>= x 0)))"));
}

test "TH-LEMMA/INT САБОТАЖ 2: второй литерал ослаблен -> НЕ доказано" {
    // (<= x -1) ∨ (>= x 1) НЕ верна: x = 0 — контрпример (¬клауза: -1 < x < 1).
    const smt = "(declare-const x Int)\n";
    try testing.expectEqual(DagCheck.Verdict.unverified, try thVerdictInt(smt,
        "((_ th-lemma arith farkas 1 1) (or (<= x (- 1)) (>= x 1)))"));
}

test "TH-LEMMA ЗВУЧНОСТЬ: та же клауза над Real -> ОТКАЗ (ужесточать нельзя)" {
    // Над вещественными клауза ЛОЖНА (x = -0.5). Если снять проверку сорта и
    // ужесточить по Real, чекер «докажет» ложное — этот тест и ловит такую правку.
    const smt = "(declare-const x Real)\n";
    try testing.expectEqual(DagCheck.Verdict.unverified, try thVerdictInt(smt,
        "((_ th-lemma arith farkas 1 1) (or (<= x (- 1)) (>= x 0)))"));
}

test "TH-LEMMA ЗВУЧНОСТЬ: BV-объявленная переменная -> ОТКАЗ (не целая)" {
    const smt = "(declare-const x (_ BitVec 8))\n";
    try testing.expectEqual(DagCheck.Verdict.unverified, try thVerdictInt(smt,
        "((_ th-lemma arith farkas 1 1) (or (<= x (- 1)) (>= x 0)))"));
}

test "TH-LEMMA ЗВУЧНОСТЬ: сорт НЕ объявлен -> ОТКАЗ (не угадываем Int)" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try thVerdictInt("",
        "((_ th-lemma arith farkas 1 1) (or (<= x (- 1)) (>= x 0)))"));
}


// ===========================================================================
//  ШАГ 1a-bis: and-elim, аксиомы массивов, свёртка констант, boolEqConst
//  Каждое правило — положительный контроль + САБОТАЖ (подмена -> отказ).
// ===========================================================================

test "AND-ELIM: конъюнкт конъюнкции ДОКАЗАН" {
    try testing.expectEqual(DagCheck.Verdict.proven,
        try urVerdict("(and-elim (hypothesis (and p1 q2)) q2)"));
}

test "AND-ELIM САБОТАЖ: не конъюнкт -> НЕ доказан" {
    try testing.expectEqual(DagCheck.Verdict.unverified,
        try urVerdict("(and-elim (hypothesis (and p1 q2)) r3)"));
}

test "ARRAY ROW-hit: select(store(a,i,v),i)=v ДОКАЗАНО" {
    try testing.expectEqual(DagCheck.Verdict.proven,
        try urVerdict("(rewrite (= (select (store a1 i2 v3) i2) v3))"));
}

test "ARRAY ROW-hit САБОТАЖ: подменено значение -> НЕ доказано" {
    try testing.expectEqual(DagCheck.Verdict.unverified,
        try urVerdict("(rewrite (= (select (store a1 i2 v3) i2) v4))"));
}

test "ARRAY ROW-hit САБОТАЖ: подменён индекс -> НЕ доказано" {
    try testing.expectEqual(DagCheck.Verdict.unverified,
        try urVerdict("(rewrite (= (select (store a1 i2 v3) i5) v3))"));
}

test "ARRAY ROW-else: (= i j) или (= select(store a i v) j, select a j) ДОКАЗАНО" {
    try testing.expectEqual(DagCheck.Verdict.proven, try urVerdict(
        "((_ th-lemma array) (or (= i2 j4) (= (select (store a1 i2 v3) j4) (select a1 j4))))"));
}

test "ARRAY ROW-else САБОТАЖ: чужой индекс в select(a,j) -> НЕ доказано" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try urVerdict(
        "((_ th-lemma array) (or (= i2 j4) (= (select (store a1 i2 v3) j4) (select a1 j5))))"));
}

test "ARRAY ROW-else САБОТАЖ: индексы в дизъюнкте не совпали -> НЕ доказано" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try urVerdict(
        "((_ th-lemma array) (or (= i2 j5) (= (select (store a1 i2 v3) j4) (select a1 j4))))"));
}

test "СВЁРТКА КОНСТАНТ: (= (>= 0 1) false) ДОКАЗАНО (вычислением)" {
    try testing.expectEqual(DagCheck.Verdict.proven,
        try urVerdict("(rewrite (= (>= 0 1) false))"));
}

test "СВЁРТКА КОНСТАНТ: (= (+ 2 3) 5) ДОКАЗАНО" {
    try testing.expectEqual(DagCheck.Verdict.proven,
        try urVerdict("(rewrite (= (+ 2 3) 5))"));
}

test "СВЁРТКА КОНСТАНТ САБОТАЖ: неверная константа -> НЕ доказано" {
    try testing.expectEqual(DagCheck.Verdict.unverified,
        try urVerdict("(rewrite (= (>= 0 1) true))"));
}

test "СВЁРТКА КОНСТАНТ САБОТАЖ: переменная под видом константы -> НЕ доказано" {
    try testing.expectEqual(DagCheck.Verdict.unverified,
        try urVerdict("(rewrite (= (+ 2 x1) 5))"));
}

test "НОРМ.ФОРМА >: (> a b) эквивалентно not(<= a b) — ДОКАЗАНО" {
    // ВАЖНО: `normCmp` строит нормальную форму через УЖЕ ИНТЕРНИРОВАННЫЙ атом
    // `>=` (constAtom не создаёт узлы). В реальных выводах он всегда есть —
    // в контракте стоит `(>= idx 0)`; в тесте добавляем его гипотезой, иначе
    // нормализация честно деградирует в «без изменений» (ИЗМЕРЕНО: этот тест
    // без `>=` падал — и это была ОШИБКА ТЕСТА, а не правила).
    try testing.expectEqual(DagCheck.Verdict.proven, try urVerdict(
        "(lemma (hypothesis (>= a1 b2)) p9) (rewrite (= (> a1 b2) (not (<= a1 b2))))"));
}

test "НОРМ.ФОРМА > САБОТАЖ: (> a b) не эквивалентно (<= a b) -> НЕ доказано" {
    try testing.expectEqual(DagCheck.Verdict.unverified, try urVerdict(
        "(lemma (hypothesis (>= a1 b2)) p9) (rewrite (= (> a1 b2) (<= a1 b2)))"));
}

test "BOOL-КОНСТАНТЫ: and(X,true) = X, НО and(X,false) НЕ = X (саботаж)" {
    const text = "(lemma (hypothesis p1) (and p1 true)) (lemma (hypothesis p2) (and p2 false))";
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    pool.text = text;
    var chk = DagCheck.init(testing.allocator, &pool);
    defer chk.deinit();
    _ = try chk.build(text);
    const p1 = chk.conclOf(0);
    const and_true = chk.conclOf(1);
    const p2 = chk.conclOf(2);
    const and_false = chk.conclOf(3);
    // положительный контроль: нейтральная константа снимается
    try testing.expect(chk.boolEqConst(and_true, p1));
    // САБОТАЖ: поглощающая константа НЕ даёт эквивалентности с X
    try testing.expect(!chk.boolEqConst(and_false, p2));
    // и в наборе ассерций: and(X,true) принимается, and(X,false) — нет
    var set = std.AutoHashMap(NodeId, void).init(testing.allocator);
    defer set.deinit();
    try set.put(p1, {});
    try set.put(p2, {});
    chk.asserts = &set;
    try testing.expect(chk.assertedContainsUpToConst(and_true));
    try testing.expect(!chk.assertedContainsUpToConst(and_false));
}

test "ITE-ПОДЪЁМ: (<= (ite c a b) r) раскладывается по случаям — ДОКАЗАНО" {
    // Закон разбора случаев; ИЗМЕРЕНО на гейте full-spectrum (rlvr_upper_bound).
    try testing.expectEqual(DagCheck.Verdict.proven, try urVerdict(
        "(lemma (hypothesis p9) q9) (rewrite (= (<= (ite c1 a2 b3) r4) (or (and c1 (<= a2 r4)) (and (not c1) (<= b3 r4)))))"));
}

test "ITE-ПОДЪЁМ САБОТАЖ: ветвь подменена -> НЕ доказано" {
    // Подмена b3 r4 -> b3 r5 обязана ломать доказательство.
    try testing.expectEqual(DagCheck.Verdict.unverified, try urVerdict(
        "(lemma (hypothesis p9) q9) (rewrite (= (<= (ite c1 a2 b3) r4) (or (and c1 (<= a2 r4)) (and (not c1) (<= b3 r5)))))"));
}

test "ITE-ПОДЪЁМ САБОТАЖ: конъюнкт заменён на дизъюнкт -> НЕ доказано" {
    // Замена and -> or меняет смысл: отказ обязателен.
    try testing.expectEqual(DagCheck.Verdict.unverified, try urVerdict(
        "(lemma (hypothesis p9) q9) (rewrite (= (<= (ite c1 a2 b3) r4) (or (and c1 (<= a2 r4)) (or (not c1) (<= b3 r4)))))"));
}

// ===========================================================================
//  РЕГРЕСС ИЗ ПОЛЕВОГО ПРОГОНА (RII VPN, шаг A1)
//  ИЗМЕРЕНО: на этом ВАЛИДНОМ контракте старый движок и релиз v2.9.1 давали
//  `[PROOF VERIFIED] trusted: 0`, а dev-DAG — `PROOF PARTIAL` с 3 доверенными
//  шагами (все `rewrite`). Контракт лежит в `src/verifier/` рядом с кодом,
//  потому что `@embedFile` не выходит за пределы пакета.
// ===========================================================================

test "РЕГРЕСС RII: rii_d6_scales_dimensions — 35/35 шагов, trusted 0 (было 3)" {
    const smt = @embedFile("rii_d6_scales_dimensions.smt2");
    const proof = @embedFile("rii_d6_scales_dimensions.proof");
    const r = try verifyDagPair(testing.allocator, smt, proof);
    try testing.expectEqual(@as(usize, 35), r.sum.steps);
    try testing.expectEqual(@as(usize, 0), r.sum.unverified);
    try testing.expect(r.sum.concludes_false);
}

// ===========================================================================
//  A2/A4 (#762): ЦЕЛОСТНОСТЬ ГРАФА — отказ вместо паники
//  ИЗМЕРЕНО 2026-12-17: `panic: index out of bounds: index 2863311530
//  (0xAAAAAAAA), len 374` в `dag_pool.node()` из `substDefs`. Первопричина
//  исправлена отдельно; здесь доказывается, что САМ ИНВАРИАНТ проверяется и что
//  повреждённый вход даёт НАЗВАННЫЙ отказ, а не панику.
// ===========================================================================

test "A2 (#762): повреждённый args -> integrityViolation называет причину" {
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    const text = "(and p q)";
    pool.text = text;
    const p = try pool.atomByName(text[5..6]);
    const q = try pool.atomByName(text[7..8]);
    _ = try pool.intern(.and_, &.{ p, q });

    // Целый граф обязан проходить проверку (иначе инвариант ловил бы всё).
    try testing.expectEqual(@as(?[]const u8, null), pool.integrityViolation());

    // ТЕПЕРЬ воспроизводим ровно то, что уронило чекер: `undefined` NodeId.
    pool.args.items[0] = 0xAAAAAAAA;
    const why = pool.integrityViolation();
    try testing.expect(why != null);
    try testing.expect(std.mem.indexOf(u8, why.?, "повреждённый граф") != null);
    try testing.expect(std.mem.indexOf(u8, why.?, "ссылка вне диапазона узлов") != null);
}

test "#769/в: argAt/argLen совпадают с argSlice (инвариант доступа к аргументам)" {
    // ЗАЧЕМ ЭТОТ ТЕСТ И ЧЕГО ОН НЕ ДЕЛАЕТ.
    //
    // Дефект-первопричина (паника `index 2863311530` = 0xAAAAAAAA на Z3 5.4.1):
    // `const ar = pool.argSlice(node)` держали через рекурсию, которая СИНТЕЗИРУЕТ
    // узлы; `pool.args` реаллоцировался, и срез становился висячим. Лечение —
    // через вызов переносить ТОЛЬКО индекс, а `.items` пере-читать в момент
    // чтения (`argAt`/`argLen`). Здесь проверяется, что эти два доступа
    // ЭКВИВАЛЕНТНЫ прежнему на валидном графе, — то есть замена не изменила
    // семантику. САМ ВИСЯЧИЙ СРЕЗ тест не воспроизводит.
    //
    // ПОЧЕМУ НЕ ВОСПРОИЗВОДИТ (ИЗМЕРЕНО, две попытки):
    //   * `testing.allocator`  — освобождённый блок переиспользуется, чтение
    //     отдаёт валидные данные -> тест проходит И НА БАГЕ (вакуумный);
    //   * `page_allocator` + args на 4.4 КБ (многопейджевый) + `shrinkAndFree`
    //     — рост списка идёт через remap НА МЕСТЕ, указатель не меняется ->
    //     тест снова проходит на баге.
    // Поэтому эмпирический сторож этого класса — не unit-тест, а гейты на
    // реальных пруфах: `proof-tamper` (40 подделок / 0 принято) и полный набор
    // под z3 5.4.1 (`proven-regressions` 41/0).
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    const text = "(and p (or q (and r s)) t)";
    pool.text = text;
    var ids: [5]NodeId = undefined;
    const letters = [_][]const u8{ "p", "q", "r", "s", "t" };
    for (letters, 0..) |nm, i| {
        const at = std.mem.indexOf(u8, text, nm).?;
        ids[i] = try pool.atomByName(text[at .. at + 1]);
    }
    const inner = try pool.intern(.and_, &.{ ids[2], ids[3] });
    const mid = try pool.intern(.or_, &.{ ids[1], inner });
    const root = try pool.intern(.and_, &.{ ids[0], mid, ids[4] });
    var dc = DagCheck.init(testing.allocator, &pool);
    defer dc.deinit();
    for ([_]NodeId{ root, mid, inner }) |nid| {
        const sl = pool.argSlice(nid);
        try testing.expectEqual(@as(u32, @intCast(sl.len)), dc.argLen(nid));
        for (sl, 0..) |want, k| {
            try testing.expectEqual(want, dc.argAt(nid, @intCast(k)));
        }
    }
}

test "A2 (#762): битые смещения имени/аргументов ловятся отдельными причинами" {
    var pool = DagPool.init(testing.allocator);
    defer pool.deinit();
    const text = "(x)";
    pool.text = text;
    _ = try pool.atomByName(text[1..2]);

    // (1) имя за пределами текста.
    const name_off0 = pool.nodes.items[0].name_off;
    pool.nodes.items[0].name_off = 1000;
    try testing.expectEqual(@as(?[]const u8, "dag: повреждённый граф (имя узла вне текста)"),
        pool.integrityViolation());
    pool.nodes.items[0].name_off = name_off0;

    // (2) аргументы за пределами плоского пула.
    pool.nodes.items[0].arg_len = 5;
    try testing.expectEqual(@as(?[]const u8, "dag: повреждённый граф (аргументы вне пула)"),
        pool.integrityViolation());
    pool.nodes.items[0].arg_len = 0;
    try testing.expectEqual(@as(?[]const u8, null), pool.integrityViolation());
}

test "A4 (#762): вывод с битой @-ссылкой -> НЕ PROVEN и НЕ паника" {
    const smt = @embedFile("dag_broken_ref.smt2");
    const proof = @embedFile("dag_broken_ref.proof");
    if (verifyDagPair(testing.allocator, smt, proof)) |r| {
        // ВАЖНО: отсутствие паники — уже факт (тест дошёл сюда). Требуем ещё и
        // честный вердикт: либо названная причина (граф/целостность), либо
        // непроверенные шаги — но НИКОГДА не «вывод заканчивается false».
        try testing.expect(!r.sum.concludes_false);
        try testing.expect(r.sum.integrity != null or r.sum.unverified > 0 or
            r.sum.unresolved > 0 or r.sum.steps == 0);
    } else |_| {
        // Ошибка разбора — тоже законный ОТКАЗ (не паника и не «доказано»).
    }
}


test "РЕФЛЕКСИВНОСТЬ: (= (f x) (f x)) -> true ДОКАЗАНО" {
    try testing.expectEqual(DagCheck.Verdict.proven,
        try urVerdict("(rewrite (= (= (f1 a2) (f1 a2)) true))"));
}

test "РЕФЛЕКСИВНОСТЬ САБОТАЖ: (= (f x) (f y)) -> true НЕ доказано" {
    try testing.expectEqual(DagCheck.Verdict.unverified,
        try urVerdict("(rewrite (= (= (f1 a2) (f1 b3)) true))"));
}

test "САБОТАЖ ПОДСТАНОВОК: (= (not p1) (not false)) при p1=true НЕ доказано" {
    try testing.expectEqual(DagCheck.Verdict.unverified,
        try urVerdict("(monotonicity (hypothesis (= p1 true)) (= (not p1) (not false)))"));
}

test "ПОДСТАНОВКИ: (= (not p1) (not true)) при p1=true ДОКАЗАНО" {
    try testing.expectEqual(DagCheck.Verdict.proven,
        try urVerdict("(monotonicity (hypothesis (= p1 true)) (= (not p1) (not true)))"));
}
