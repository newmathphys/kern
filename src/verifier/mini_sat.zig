// Copyright (c) 2026 Vital Kalinousky. SPDX-License-Identifier: AGPL-3.0-or-later. Commercial use requires a license.
//! mini_sat — ИЗОЛИРОВАННЫЙ пропозициональный решатель для `def-axiom`.
//!
//! ЗАЧЕМ: `tautUP` идёт «сверху вниз» и не связывает общую подформулу из РАЗНЫХ
//! дизъюнктов. Tseitin кодирует каждый NodeId РОВНО ОДИН раз -> общие подформулы
//! становятся одной переменной, и DPLL видит клаузу целиком.
//!
//! ЗАМЕР (ШАГ 0, KERN_DAGSIZE): 64 оставшихся def-axiom — 8..100 уникальных
//! NodeId, НИ ОДНОГО BV-узла, булевый eq у 22.
//!
//! ЗВУЧНОСТЬ `eq`: iff ТОЛЬКО если хотя бы одна сторона — явный булев узел
//! (not/or_/and_/eq/true/false), иначе — НЕПРОЗРАЧНЫЙ атом. Иначе
//! `(= x y) ∨ (= y z) ∨ (= x z)` над небулевыми стало бы ложной «тавтологией».
//!
//! БЮДЖЕТЫ (fail-closed): vars 256, clauses 2048, conflicts 100k.

const std = @import("std");
const dag = @import("dag_pool.zig");

pub const Verdict = enum { tautology, not_tautology, over_budget };

/// ЧУЖОЙ БУЛЕВ DAG (булева абстракция битвекторного тождества).
pub const BfKind = enum { tval, fval, vvar, bnot, band, bor, bxor };
pub const BfNode = struct { k: BfKind, a: u32 = 0, b: u32 = 0 };

pub const MiniSat = struct {
    alloc: std.mem.Allocator,
    pool: *dag.DagPool,
    var_of: std.AutoHashMap(dag.NodeId, u32),
    /// Уже закодированные узлы (МЕМОИЗАЦИЯ: без неё клаузы дублируются!).
    done: std.AutoHashMap(dag.NodeId, void),
    nvars: usize = 0,
    lits: std.array_list.Managed(i32),
    bounds: std.array_list.Managed(usize),
    assign: std.array_list.Managed(i8),
    trail: std.array_list.Managed(u32),
    max_vars: usize = 256,
    max_clauses: usize = 2048,
    max_conflicts: usize = 100_000,
    conflicts: usize = 0,
    over: bool = false,
    /// Причина бюджета (для прибора): 0=нет, 1=vars, 2=clauses, 3=conflicts.
    over_why: u8 = 0,
    /// Сколько `eq` оставлено НЕПРОЗРАЧНЫМ (страховка звучности сработала).
    opaque_eq: usize = 0,

    pub fn init(alloc: std.mem.Allocator, pool: *dag.DagPool) MiniSat {
        return .{
            .alloc = alloc,
            .pool = pool,
            .var_of = std.AutoHashMap(dag.NodeId, u32).init(alloc),
            .done = std.AutoHashMap(dag.NodeId, void).init(alloc),
            .lits = std.array_list.Managed(i32).init(alloc),
            .bounds = std.array_list.Managed(usize).init(alloc),
            .assign = std.array_list.Managed(i8).init(alloc),
            .trail = std.array_list.Managed(u32).init(alloc),
        };
    }

    pub fn deinit(self: *MiniSat) void {
        self.var_of.deinit();
        self.done.deinit();
        self.lits.deinit();
        self.bounds.deinit();
        self.assign.deinit();
        self.trail.deinit();
    }

    pub fn clauseCount(self: *const MiniSat) usize {
        return self.bounds.items.len;
    }

    fn addClause(self: *MiniSat, cl: []const i32) !void {
        if (self.clauseCount() >= self.max_clauses) {
            self.over = true;
            self.over_why = 2;
            return;
        }
        try self.lits.appendSlice(cl);
        try self.bounds.append(self.lits.items.len);
    }

    fn varFor(self: *MiniSat, id: dag.NodeId) !?u32 {
        if (self.var_of.get(id)) |v| return v;
        if (self.nvars >= self.max_vars) {
            self.over = true;
            self.over_why = 1;
            return null;
        }
        const v: u32 = @intCast(self.nvars);
        self.nvars += 1;
        try self.var_of.put(id, v);
        try self.assign.append(0);
        return v;
    }

    fn litOf(self: *MiniSat, id: dag.NodeId) !?i32 {
        const v = (try self.varFor(id)) orelse return null;
        return @as(i32, @intCast(v)) + 1;
    }

    fn isConst(self: *MiniSat, id: dag.NodeId) bool {
        if (self.pool.node(id).tag != .atom) return false;
        const nm = self.pool.nameOf(id);
        return std.mem.eql(u8, nm, "true") or std.mem.eql(u8, nm, "false");
    }

    fn isBoolNode(self: *MiniSat, id: dag.NodeId) bool {
        return switch (self.pool.node(id).tag) {
            .not, .and_, .or_, .eq => true,
            .atom => self.isConst(id),
            else => false,
        };
    }


    /// Литерал узла + Цейтин-клаузы. null — бюджет.
    fn encode(self: *MiniSat, id: dag.NodeId) anyerror!?i32 {
        // МЕМОИЗАЦИЯ: повторный вызов НЕ должен дублировать клаузы (иначе 28
        // переменных дают >2048 клауз — измерено прибором SATV, why=2).
        if (self.pool.node(id).tag != .not and self.done.contains(id)) return try self.litOf(id);
        if (self.isConst(id)) {
            const v = (try self.varFor(id)) orelse return null;
            const lit: i32 = @as(i32, @intCast(v)) + 1;
            if (std.mem.eql(u8, self.pool.nameOf(id), "true")) {
                try self.addClause(&.{lit});
            } else {
                try self.addClause(&.{-lit});
            }
            return lit;
        }
        const nd = self.pool.node(id);
        switch (nd.tag) {
            .atom, .other => {
                const l = try self.litOf(id);
                try self.done.put(id, {});
                return l;
            },
            .not => {
                const c = self.pool.argSlice(id);
                if (c.len != 1) return null;
                const l = (try self.encode(c[0])) orelse return null;
                return -l;
            },
            .or_, .and_ => {
                const c = self.pool.argSlice(id);
                if (c.len == 0) return null;
                const v = (try self.varFor(id)) orelse return null;
                const vlit: i32 = @as(i32, @intCast(v)) + 1;
                var cl = std.array_list.Managed(i32).init(self.alloc);
                defer cl.deinit();
                if (nd.tag == .or_) {
                    for (c) |ch| {
                        const l = (try self.encode(ch)) orelse return null;
                        try self.addClause(&.{ -l, vlit });
                    }
                    try cl.append(-vlit);
                } else {
                    for (c) |ch| {
                        const l = (try self.encode(ch)) orelse return null;
                        try self.addClause(&.{ -vlit, l });
                    }
                    try cl.append(vlit);
                }
                for (c) |ch| {
                    const l = (try self.encode(ch)) orelse return null;
                    try cl.append(if (nd.tag == .or_) l else -l);
                }
                try self.addClause(cl.items);
                try self.done.put(id, {});
                return vlit;
            },
            .eq => {
                const c = self.pool.argSlice(id);
                if (c.len != 2) return try self.litOf(id);
                // ЗВУЧНОСТЬ: iff только при явном булевом узле с одной из сторон.
                if (!self.isBoolNode(c[0]) and !self.isBoolNode(c[1])) {
                    self.opaque_eq += 1;
                    const l = try self.litOf(id);
                    try self.done.put(id, {});
                    return l;
                }
                const a = (try self.encode(c[0])) orelse return null;
                const b = (try self.encode(c[1])) orelse return null;
                const v = (try self.varFor(id)) orelse return null;
                const vlit: i32 = @as(i32, @intCast(v)) + 1;
                try self.addClause(&.{ -vlit, -a, b });
                try self.addClause(&.{ -vlit, a, -b });
                try self.addClause(&.{ vlit, -a, -b });
                try self.addClause(&.{ vlit, a, b });
                try self.done.put(id, {});
                return vlit;
            },
            else => return try self.litOf(id),
        }
    }


    // ---- ЧУЖОЙ БУЛЕВ DAG: эквивалентность без DagPool (шаги 7091/7121) ----
    /// ЭКВИВАЛЕНТНЫ ли два узла ЧУЖОГО булева DAG. Tseitin по индексам + DPLL.
    /// Неравенство кодируется ДВУМЯ клаузами: `(a ∨ b)` и `(¬a ∨ ¬b)`.
    /// UNSAT == эквивалентны. МЕМОИЗАЦИЯ `memo`: каждый индекс кодируется РОВНО
    /// один раз (иначе общие подформулы забьют max_clauses).
    pub fn equivForeign(self: *MiniSat, dagf: []const BfNode, ra: u32, rb: u32) !Verdict {
        const memo = try self.alloc.alloc(i32, dagf.len);
        defer self.alloc.free(memo);
        @memset(memo, 0);
        const la = (try self.encForeign(dagf, memo, ra)) orelse return .over_budget;
        if (self.over) return .over_budget;
        const lb = (try self.encForeign(dagf, memo, rb)) orelse return .over_budget;
        if (self.over) return .over_budget;
        try self.addClause(&.{ la, lb });
        try self.addClause(&.{ -la, -lb });
        if (self.over) return .over_budget;
        const sat = try self.search();
        if (self.over) return .over_budget;
        return if (sat) .not_tautology else .tautology;
    }

    fn newVarF(self: *MiniSat) !?i32 {
        if (self.nvars >= self.max_vars) {
            self.over = true;
            self.over_why = 1;
            return null;
        }
        try self.assign.append(0);
        self.nvars += 1;
        return @intCast(self.nvars);
    }

    fn encForeign(self: *MiniSat, dagf: []const BfNode, memo: []i32, idx: u32) anyerror!?i32 {
        const i: usize = @intCast(idx);
        if (memo[i] != 0) return memo[i];
        const nd = dagf[i];
        const lit: i32 = switch (nd.k) {
            .tval => blk: {
                const v = (try self.newVarF()) orelse return null;
                try self.addClause(&.{v});
                break :blk v;
            },
            .fval => blk: {
                const v = (try self.newVarF()) orelse return null;
                try self.addClause(&.{ -v });
                break :blk v;
            },
            .vvar => (try self.newVarF()) orelse return null,
            .bnot => blk: {
                const a = (try self.encForeign(dagf, memo, nd.a)) orelse return null;
                break :blk -a;
            },
            .band, .bor, .bxor => blk: {
                const a = (try self.encForeign(dagf, memo, nd.a)) orelse return null;
                if (self.over) return null;
                const b = (try self.encForeign(dagf, memo, nd.b)) orelse return null;
                if (self.over) return null;
                const z = (try self.newVarF()) orelse return null;
                switch (nd.k) {
                    .band => {
                        try self.addClause(&.{ -z, a });
                        try self.addClause(&.{ -z, b });
                        try self.addClause(&.{ z, -a, -b });
                    },
                    .bor => {
                        try self.addClause(&.{ z, -a });
                        try self.addClause(&.{ z, -b });
                        try self.addClause(&.{ -z, a, b });
                    },
                    else => {
                        try self.addClause(&.{ -z, a, b });
                        try self.addClause(&.{ -z, -a, -b });
                        try self.addClause(&.{ z, -a, b });
                        try self.addClause(&.{ z, a, -b });
                    },
                }
                if (self.over) return null;
                break :blk z;
            },
        };
        memo[i] = lit;
        return lit;
    }

    /// ТАВТОЛОГИЯ ли `concl` (UNSAT у отрицания клаузы).
    pub fn isTautology(self: *MiniSat, concl: dag.NodeId) !Verdict {
        const nd = self.pool.node(concl);
        const lits: []const dag.NodeId = if (nd.tag == .or_) self.pool.argSlice(concl) else &[_]dag.NodeId{concl};
        if (lits.len < 2) return .not_tautology;
        for (lits) |l| {
            const t = (try self.encode(l)) orelse return .over_budget;
            try self.addClause(&.{-t});
        }
        if (self.over) return .over_budget;
        const sat = try self.search();
        if (self.over) return .over_budget;
        return if (sat) .not_tautology else .tautology;
    }

    fn search(self: *MiniSat) anyerror!bool {
        if (self.conflicts >= self.max_conflicts) {
            self.over = true;
            self.over_why = 3;
            return false;
        }
        switch (try self.propagate()) {
            .conflict => return false,
            .ok => {},
        }
        var pick: ?u32 = null;
        for (self.assign.items, 0..) |a, i| {
            if (a == 0) {
                pick = @intCast(i);
                break;
            }
        }
        const v = pick orelse return true;
        const mark = self.trail.items.len;
        // ОБЕ ВЕТВИ обязательны: иначе ложный «UNSAT» (незвучность).
        self.assign.items[v] = 1;
        try self.trail.append(v);
        if (try self.search()) return true;
        self.undoTo(mark);
        self.assign.items[v] = -1;
        try self.trail.append(v);
        if (try self.search()) return true;
        self.undoTo(mark);
        self.conflicts += 1;
        return false;
    }

    fn undoTo(self: *MiniSat, mark: usize) void {
        while (self.trail.items.len > mark) {
            const v = self.trail.pop().?;
            self.assign.items[v] = 0;
        }
    }

    const PRes = enum { ok, conflict };

    fn propagate(self: *MiniSat) anyerror!PRes {
        var changed = true;
        while (changed) {
            changed = false;
            var ci: usize = 0;
            var start: usize = 0;
            while (ci < self.bounds.items.len) : (ci += 1) {
                const end = self.bounds.items[ci];
                const cl = self.lits.items[start..end];
                start = end;
                var sat = false;
                var un: i32 = 0;
                var n_un: usize = 0;
                for (cl) |l| {
                    const v: usize = @intCast(if (l > 0) l - 1 else -(l + 1));
                    const a = self.assign.items[v];
                    if (a == 0) {
                        un = l;
                        n_un += 1;
                    } else if ((a == 1) == (l > 0)) {
                        sat = true;
                        break;
                    }
                }
                if (sat) continue;
                if (n_un == 0) return .conflict;
                if (n_un == 1) {
                    const v: usize = @intCast(if (un > 0) un - 1 else -(un + 1));
                    self.assign.items[v] = if (un > 0) 1 else -1;
                    try self.trail.append(@intCast(v));
                    changed = true;
                }
            }
        }
        return .ok;
    }
};
