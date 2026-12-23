#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Turns the instruction-set model into hardware: isa2v.py > isa_step.v

sw/vernier/model.py says in plain Python what one instruction does.  This script reads the
source of `Isa.step` and everything it calls, runs it on symbols instead of numbers, and
writes the result as one combinational Verilog module: state in, instruction in, state out.
formal/isa.sby then proves that vn_engine does the same, for every instruction and state.

How it works:
  * A value is a Verilog wire plus the interval its Python value lies in.  Python integers
    have no width, so every wire is signed and as wide as its interval needs: nothing is
    ever cut off that Python would have kept.
  * `if` on a symbol runs both sides on copies of the state and selects.  `return` inside an
    `if` runs the rest of the function for the other case, then selects.  Loops have constant
    bounds and are unrolled; calls are expanded in place.
  * The hooks at the end of `Isa` become ports."""
import ast
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, "../sw/vernier/model.py")

# state: attribute -> width, or (entries, width)
STATE = {"now": 18, "pc": 8, "link": 8, "t": 24, "c": 16, "x": 24, "y": 24, "osr": 32, "isr": 32, "crc": 32, "poly": 32,
         "ctl": 24, "p": (4, 22), "ocnt": 6, "icnt": 6, "run": 3, "runbit": 1, "last": 1, "lastout": 1, "lastraw": 1,
         "lvl": (7, 1), "oe": (5, 1), "late": 1, "stufferr": 1, "mismatch": 1, "overflow": 1, "halted": 1}
# what the hooks bring in, and what they report
ENV = {"ir": 32, "mem_q": 32, "tx_word": 32, "tx_there": 1, "rx_full": 1, "px_full": 1, "level": (4, 1), "before": (4, 1),
       "look": (4, 1), "flags": (4, 1), "edge_there": (2, 1), "edge_rising": (2, 1), "edge_time": (2, 24)}
EVENTS = ["took", "gave", "gave_peer", "gave_word", "acted", "frac", "loaded", "stored", "mem_a", "mem_v", "mem_lanes",
          "flag_on", "flag_off", "edge0_done", "edge1_done"]


class V:
    """A symbolic integer in [lo, hi]."""
    def __init__(self, name, lo, hi):
        self.name, self.lo, self.hi = name, lo, hi

    @property
    def const(self):
        return self.lo == self.hi


def width(lo, hi):
    return max((hi if hi >= 0 else ~hi).bit_length(), (lo if lo >= 0 else ~lo).bit_length()) + 1


def num(n):
    n = int(n)
    w = width(n, n)
    return V(f"{w}'sh{n & (1 << w) - 1:x}", n, n)


class Undefined:
    pass


UNDEF = Undefined()


class Translator:
    def __init__(self, source):
        tree = ast.parse(source)
        self.lines, self.n, self.depth = [], 0, 0
        self.consts, self.funcs = {}, {}
        for node in tree.body:
            if isinstance(node, ast.Assign):
                exec(compile(ast.Module([node], []), MODEL, "exec"), {}, self.consts) if not self.consts else \
                    exec(compile(ast.Module([node], []), MODEL, "exec"), self.consts, self.consts)
            elif isinstance(node, ast.ClassDef) and node.name == "Isa":
                self.funcs = {f.name: f for f in node.body if isinstance(f, ast.FunctionDef)}
        self.s = {}                                         # self.*
        self.env = {}

    # --- wires
    def wire(self, expr, lo, hi):
        if lo == hi:
            return num(lo)
        self.n += 1
        self.lines.append(f"  wire signed [{width(lo, hi) - 1}:0] n{self.n} = {expr};")
        return V(f"n{self.n}", lo, hi)

    def truth(self, a):
        if a.const:
            return num(a.lo != 0)
        if a.lo >= 0 and a.hi <= 1:
            return a
        return self.wire(f"{{1'b0, {a.name} != 0}}", 0, 1)

    def flip(self, a):
        a = self.truth(a)
        return num(1 - a.lo) if a.const else self.wire(f"{{1'b0, {a.name} == 0}}", 0, 1)

    def mux(self, c, a, b):
        """c ? a : b, for numbers, lists and tuples alike"""
        if isinstance(a, (list, tuple)):
            return type(a)(self.mux(c, x, y) for x, y in zip(a, b, strict=True))
        if a is b or a is UNDEF or a is None:
            return b
        if b is UNDEF or b is None:
            return a
        c = self.truth(c)
        if c.const:
            return a if c.lo else b
        if a.const and b.const and a.lo == b.lo:
            return a
        return self.wire(f"({c.name} != 0) ? {a.name} : {b.name}", min(a.lo, b.lo), max(a.hi, b.hi))

    def bin(self, op, a, b):
        if a.const and b.const:
            return num({"+": a.lo + b.lo, "-": a.lo - b.lo, "*": a.lo * b.lo, "&": a.lo & b.lo, "|": a.lo | b.lo,
                        "^": a.lo ^ b.lo, "<<": a.lo << max(0, b.lo), ">>": a.lo >> max(0, b.lo)}[op])
        if op == "+":
            r = a.lo + b.lo, a.hi + b.hi
        elif op == "-":
            r = a.lo - b.hi, a.hi - b.lo
        elif op == "*":
            q = [x * y for x in (a.lo, a.hi) for y in (b.lo, b.hi)]
            r = min(q), max(q)
        elif op in "&|^":
            k = max(width(a.lo, a.hi), width(b.lo, b.hi)) - 1
            top = (1 << k) - 1
            if a.lo >= 0 and b.lo >= 0:
                r = 0, min(a.hi, b.hi) if op == "&" else top
            elif op == "&" and (a.lo >= 0 or b.lo >= 0):
                r = 0, a.hi if a.lo >= 0 else b.hi
            else:
                r = ~top, top
            if op == "&":                                   # x & 0 is 0; bits above a mask are gone
                for m, o in ((a, b), (b, a)):
                    if m.const and m.lo == 0:
                        return num(0)
                    if m.const and m.lo > 0 and o.lo >= 0 and o.hi <= m.lo and m.lo & m.lo + 1 == 0:
                        return o
        else:
            assert b.lo >= 0, f"shift by a negative amount: {b.lo}..{b.hi}"
            if op == "<<":
                r = min(a.lo << b.lo, a.lo << b.hi), max(a.hi << b.lo, a.hi << b.hi)
                op = "<<<"
            else:
                r = min(a.lo >> b.lo, a.lo >> b.hi), max(a.hi >> b.lo, a.hi >> b.hi)
                op = ">>>"
        return self.wire(f"{a.name} {op} {b.name}", *r)

    def cmp(self, op, a, b):
        if op in ("==", "!=") and (a.hi < b.lo or b.hi < a.lo):
            return num(op == "!=")
        if a.const and b.const:
            return num({"==": a.lo == b.lo, "!=": a.lo != b.lo, "<": a.lo < b.lo, "<=": a.lo <= b.lo,
                        ">": a.lo > b.lo, ">=": a.lo >= b.lo}[op])
        if op in ("<", ">="):
            if a.hi < b.lo:
                return num(op == "<")
            if a.lo >= b.hi:
                return num(op == ">=")
        if op in (">", "<="):
            if a.hi <= b.lo:
                return num(op == "<=")
            if a.lo > b.hi:
                return num(op == ">")
        return self.wire(f"{{1'b0, {a.name} {op} {b.name}}}", 0, 1)

    # --- expressions
    OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.BitAnd: "&", ast.BitOr: "|", ast.BitXor: "^", ast.LShift: "<<", ast.RShift: ">>"}
    CMP = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">="}

    def lift(self, v):
        return [self.lift(x) for x in v] if isinstance(v, list) else num(v)

    def ev(self, e, loc):
        if isinstance(e, ast.Constant):
            return None if e.value is None else num(e.value)
        if isinstance(e, ast.Name):
            if e.id in loc:
                assert loc[e.id] is not UNDEF, f"line {e.lineno}: {e.id} may be undefined"
                return loc[e.id]
            return self.lift(self.consts[e.id])
        if isinstance(e, ast.Attribute):
            return self.s[e.attr]
        if isinstance(e, ast.BinOp):
            return self.bin(self.OPS[type(e.op)], self.ev(e.left, loc), self.ev(e.right, loc))
        if isinstance(e, ast.UnaryOp):
            a = self.ev(e.operand, loc)
            if isinstance(e.op, ast.Not):
                return self.flip(a)
            if isinstance(e.op, ast.USub):
                return self.bin("-", num(0), a)
            if isinstance(e.op, ast.Invert):
                return self.bin("-", num(-1), a)
        if isinstance(e, ast.Compare):
            assert len(e.ops) == 1
            return self.cmp(self.CMP[type(e.ops[0])], self.ev(e.left, loc), self.ev(e.comparators[0], loc))
        if isinstance(e, ast.BoolOp):                       # `a and b` is b if a else a, as in Python
            v = self.ev(e.values[0], loc)
            for x in e.values[1:]:
                if v.const and bool(v.lo) != isinstance(e.op, ast.And):
                    return v
                w = self.ev(x, loc)
                v = self.mux(v, w, v) if isinstance(e.op, ast.And) else self.mux(v, v, w)
            return v
        if isinstance(e, ast.IfExp):
            c = self.truth(self.ev(e.test, loc))
            if c.const:
                return self.ev(e.body if c.lo else e.orelse, loc)
            return self.either(c, lambda: self.ev(e.body, loc), lambda: self.ev(e.orelse, loc))
        if isinstance(e, (ast.List, ast.Tuple)):
            return [self.ev(x, loc) for x in e.elts]
        if isinstance(e, ast.Subscript):
            return self.pick(self.ev(e.value, loc), self.ev(e.slice, loc))
        if isinstance(e, ast.Call):
            return self.call(e, loc)
        raise NotImplementedError(f"line {e.lineno}: {ast.unparse(e)}")

    def pick(self, lst, i):
        if i.const:
            return lst[i.lo]
        assert i.lo >= 0 and i.hi < len(lst), f"index {i.lo}..{i.hi} into {len(lst)} entries: mask it"
        r = lst[i.hi]
        for k in range(i.hi - 1, i.lo - 1, -1):
            r = self.mux(self.cmp("==", i, num(k)), lst[k], r)
        return r

    def either(self, c, f, g):
        """Evaluate f and g on copies of the state and merge the states; returns the merged value."""
        before = self.copy(self.s)
        a = f()
        after, self.s = self.s, before
        b = g()
        self.s = self.merge(c, after, self.s)
        return self.mux(c, a, b)

    @staticmethod
    def copy(d):
        return {k: list(v) if isinstance(v, list) else v for k, v in d.items()}

    def merge(self, c, a, b):
        return {k: self.mux(c, a.get(k, UNDEF), b.get(k, UNDEF)) for k in {**a, **b}}

    def call(self, e, loc):
        f = e.func
        if isinstance(f, ast.Name):
            a = [self.ev(x, loc) for x in e.args]
            if f.id == "max":
                c = self.cmp(">=", a[0], a[1])
                r = self.mux(c, a[0], a[1])
                return r if r.const else V(r.name, max(a[0].lo, a[1].lo), max(a[0].hi, a[1].hi))
            raise NotImplementedError(f.id)
        if isinstance(f.value, ast.Dict):                   # {...}.get(key, default)
            key, r = self.ev(e.args[0], loc), self.ev(e.args[1], loc)
            for k, v in zip(f.value.keys, f.value.values):
                r = self.mux(self.cmp("==", key, self.ev(k, loc)), self.ev(v, loc), r)
            return r
        assert isinstance(f.value, ast.Name) and f.value.id == "self", ast.unparse(e)
        a = [self.ev(x, loc) for x in e.args]
        if f.attr in self.funcs:
            fn = self.funcs[f.attr]
            names = [x.arg for x in fn.args.args][1:]
            _, r = self.block(fn.body, dict(zip(names, a, strict=True)))
            return r
        return getattr(self, "hook_" + f.attr)(*a)

    # --- statements: returns (has it returned?, value)
    def block(self, body, loc):
        for i, s in enumerate(body):
            if isinstance(s, ast.Expr):
                if not isinstance(s.value, ast.Constant):
                    self.ev(s.value, loc)
            elif isinstance(s, ast.Return):
                return num(1), self.ev(s.value, loc) if s.value else None
            elif isinstance(s, ast.Assign):
                v = self.ev(s.value, loc)
                for t in s.targets:
                    self.assign(t, v, loc)
            elif isinstance(s, ast.For):
                assert isinstance(s.iter, ast.Call) and s.iter.func.id == "range"
                for k in range(*[ast.literal_eval(x) for x in s.iter.args]):
                    loc[s.target.id] = num(k)
                    done, _ = self.block(s.body, loc)
                    assert done.const and not done.lo, "no return inside a loop"
            elif isinstance(s, ast.If):
                c = self.truth(self.ev(s.test, loc))
                if c.const:
                    done, val = self.block(s.body if c.lo else s.orelse, loc)
                else:
                    s0, l0 = self.copy(self.s), dict(loc)
                    d1, v1 = self.block(s.body, loc)
                    s1, l1 = self.s, dict(loc)
                    self.s = s0
                    loc.clear(); loc.update(l0)
                    d2, v2 = self.block(s.orelse, loc)
                    self.s = self.merge(c, s1, self.s)
                    m = self.merge(c, l1, loc)
                    loc.clear(); loc.update(m)
                    done, val = self.mux(c, d1, d2), self.mux(c, v1, v2)
                if done.const:
                    if done.lo:
                        return done, val
                    continue
                s1 = self.copy(self.s)                      # some paths are finished: run the rest for the others
                d2, v2 = self.block(body[i + 1:], loc)
                self.s = self.merge(done, s1, self.s)
                return self.mux(done, num(1), d2), self.mux(done, val, v2)
            else:
                raise NotImplementedError(f"line {s.lineno}: {ast.unparse(s)}")
        return num(0), None

    def assign(self, t, v, loc):
        if isinstance(t, ast.Tuple):
            for x, y in zip(t.elts, v, strict=True):
                self.assign(x, y, loc)
        elif isinstance(t, ast.Name):
            loc[t.id] = v
        elif isinstance(t, ast.Attribute):
            assert t.attr in self.s, f"line {t.lineno}: self.{t.attr} is not in STATE"
            self.s[t.attr] = v
        else:                                               # self.list[index] = v
            lst, i = self.s[t.value.attr], self.ev(t.slice, loc)
            for k in range(max(0, i.lo), i.hi + 1):
                lst[k] = self.mux(self.cmp("==", i, num(k)), v, lst[k])

    # --- hooks
    def hook_fetch(self, a):
        return self.env["ir"]

    def hook_load(self, a):
        self.s["loaded"], self.s["mem_a"] = num(1), a
        return self.env["mem_q"]

    def hook_store(self, a, v, lanes):
        self.s["stored"], self.s["mem_a"], self.s["mem_v"], self.s["mem_lanes"] = num(1), a, v, lanes

    def hook_waiting(self):
        return self.env["tx_there"]

    def hook_take(self):
        self.s["took"] = num(1)
        return self.env["tx_word"]

    def hook_full(self, peer):
        return self.mux(peer, self.env["px_full"], self.env["rx_full"])

    def hook_give(self, peer, v):
        self.s["gave"], self.s["gave_peer"], self.s["gave_word"] = num(1), peer, v

    def hook_act(self, frac):
        self.s["acted"], self.s["frac"] = num(1), frac

    def hook_level(self, k):
        return self.pick(self.env["level"], k)

    def hook_before(self, k):
        return self.pick(self.env["before"], k)

    def hook_look(self, k):
        return self.pick(self.env["look"], k)

    def hook_flag(self, k):
        return self.pick(self.env["flags"], k)

    def hook_edge(self, k):
        return [self.pick(self.env[n], k) for n in ("edge_there", "edge_rising", "edge_time")]

    def hook_edge_done(self, k):
        for i in (0, 1):
            self.s[f"edge{i}_done"] = self.mux(self.cmp("==", k, num(i)), num(1), self.s[f"edge{i}_done"])

    def hook_set_flags(self, on, off):
        self.s["flag_on"], self.s["flag_off"] = on, off

    # --- the module
    def module(self):
        ports, head = [], []

        def inputs(spec):
            out = {}
            for n, w in spec.items():
                if isinstance(w, tuple):
                    out[n] = []
                    ports.append(f"  input  wire [{w[0] * w[1] - 1}:0] {n}")
                    for k in range(w[0]):
                        head.append(f"  wire signed [{w[1]}:0] i_{n}_{k} = {{1'b0, {n}[{k * w[1]} +: {w[1]}]}};")
                        out[n].append(V(f"i_{n}_{k}", 0, (1 << w[1]) - 1))
                else:
                    ports.append(f"  input  wire [{w - 1}:0] {n}")
                    head.append(f"  wire signed [{w}:0] i_{n} = {{1'b0, {n}}};")
                    out[n] = V(f"i_{n}", 0, (1 << w) - 1)
            return out
        self.s = {**inputs(STATE), **{n: num(0) for n in EVENTS}}
        self.env = inputs(ENV)
        _, ok = self.block(self.funcs["step"].body, {})
        tail = []
        for n, v in [("ok", ok), *self.s.items()]:
            vs = v if isinstance(v, list) else [v]
            w = max(width(x.lo, x.hi) for x in vs)
            sfx = [f"_{k}" for k in range(len(vs))] if isinstance(v, list) else [""]
            for x, s in zip(vs, sfx):
                ports.append(f"  output wire signed [{w - 1}:0] n_{n}{s}")
                tail.append(f"  assign n_{n}{s} = {x.name};")
        return "\n".join(["// Generated by formal/isa2v.py from sw/vernier/model.py. Do not edit.", "`default_nettype none",
                          "module isa_step (", ",\n".join(ports), ");", *head, *self.lines, *tail, "endmodule", ""])


if __name__ == "__main__":
    sys.stdout.write(Translator(open(MODEL).read()).module())
