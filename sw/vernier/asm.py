# SPDX-License-Identifier: Apache-2.0
"""Vernier assembler.

    from vernier.asm import assemble
    prog = assemble(open("fw/uart_tx.vs").read(), pins={"uio0": "uo3"}, BIT=60e6/115200)

Syntax (docs/isa.md has the semantics):

    .pin o0 = uio0 [od]          pads: uio0-7, uo0-5 (outputs), ui0-4 (inputs), net0-3
    .pin b1 = uio1               bus pins b1-b3 carry lanes 1-3 of an `out` in x4 mode (lane 0 is o0)
    .def NAME = expr             overridden by keyword arguments of assemble()
    .if expr / .else / .endif    conditional assembly; {expr} is replaced by its value
    label:
    at +p0 o1=0 out loop label   timed pin action, see below
    wait i0 fall stamp           wait for an event; `else +p1 label` adds a timeout
    either i0 fall / i1 rise -> label [stamp]
    ...
"""
import re
import warnings

PADS_OUT = {f"uio{i}": i for i in range(8)} | {f"uo{i}": 8 + i for i in range(6)} | {f"net{i}": 16 + i for i in range(4)}
PADS_IN = {f"uio{i}": i for i in range(8)} | {f"ui{i}": 8 + i for i in range(5)} | {f"net{i}": 16 + i for i in range(4)}
REGS = {"c": 0, "x": 1, "y": 2, "osr": 3, "p0": 4, "p1": 5, "p2": 6, "p3": 7, "ctl": 8, "isr": 9,
        "polyh": 10, "polyl": 11, "crc": 12, "t": 13, "sticky": 14}
FIXED = {"p0", "p1", "p2", "p3", "t"}            # immediates given in cycles, stored in 1/64 cycles
CONDS = {"cz": 1, "xz": 2, "yz": 3, "i0": 4, "i1": 5, "i2": 6, "i3": 7, "txe": 8, "rxf": 9, "crcok": 10,
         "stufferr": 11, "late": 12, "last": 13, "mismatch": 14, "oe": 15, "f0": 16, "f1": 17, "f2": 18,
         "f3": 19, "xy": 20, "due": 21, "se0": 22, "xn": 23, "ob": 24}
EVENTS = {"low": 0, "high": 1, "rise": 2, "fall": 3, "edge": 4}
ALU = {"mov": 0, "add": 1, "sub": 2, "and": 3, "or": 4, "xor": 5, "shr": 6, "shl": 7}
CTL = {"w8": 0, "w16": 1, "w32": 2, "lsb": 0, "msb": 1 << 2, "nrzi": 1 << 3, "inv": 1 << 4, "stuff": 1 << 5,
       "same": 1 << 6, "ones": 0, "on_in": 1 << 7, "on_out": 0, "crc": 1 << 8, "autopull": 1 << 9,
       "autopush": 1 << 10, "track": 1 << 11, "strict": 1 << 12, "crcinv": 1 << 13, "fineout": 1 << 14,
       "finein": 1 << 15, "diff": 1 << 16, "gain0": 0, "gain1": 1 << 17, "gain2": 2 << 17, "gain3": 3 << 17,
       "lim5": 1 << 19, "lim6": 0, "usb": 1 << 20, "feed": 1 << 21, "x4": 1 << 22, "peer": 1 << 23}


class AsmError(Exception):
    pass


class AsmWarning(UserWarning):
    pass


class Program:
    def __init__(self):
        self.words, self.labels, self.listing = [], {}, []
        self.om, self.od, self.im, self.bm = [31] * 4, 0, [31] * 4, [31] * 3

    @property
    def out_map(self):
        return self.od << 20 | sum(p << 5 * i for i, p in enumerate(self.om))

    @property
    def in_map(self):
        return sum(p << 5 * i for i, p in enumerate(self.im))

    @property
    def bus_map(self):
        return sum(p << 5 * i for i, p in enumerate(self.bm))


def assemble(src, pins={}, **defs):
    """Assemble a program.  `pins` moves pads, {"uio0": "uio6"}, or one pin, {"i0": "uio2"};
    other keywords override .def."""
    prog, env = Program(), {}
    lines = []

    def ev(s, what="expression"):
        try:
            return eval(s, {"__builtins__": {}, "round": round, "int": int}, {**env, **prog.labels})
        except Exception as e:
            raise AsmError(f"bad {what} '{s}': {e}")

    keep = []                                   # .if stack
    for no, raw in enumerate(src.splitlines(), 1):
        s = raw.split(";")[0].strip()
        if not s:
            continue
        try:
            if s == ".endif":
                keep.pop()
                continue
            if s == ".else":
                keep[-1] = not keep[-1]
                continue
            if s.startswith(".if "):
                keep.append(bool(ev(s[4:])) if all(keep) else False)
                continue
            if not all(keep):
                continue
            s = re.sub(r"\{(.*?)\}", lambda m: str(ev(m[1])), s)
            if m := re.fullmatch(r"\.def\s+(\w+)\s*=\s*(.+)", s):
                env[m[1]] = defs[m[1]] if m[1] in defs else ev(m[2])
            elif m := re.fullmatch(r"\.pin\s+([oib])([0-3])\s*=\s*(\w+)(\s+od)?", s):
                k = int(m[2])
                pad = pins.get(f"{m[1]}{m[2]}", pins.get(m[3], m[3]))
                if m[1] == "o":
                    prog.om[k] = PADS_OUT[pad]
                    prog.od |= bool(m[4]) << k
                elif m[1] == "b":
                    if k == 0 or m[4]:
                        raise AsmError("bus pins are b1-b3; lane 0 is o0, whose `od` holds for all four")
                    prog.bm[k - 1] = PADS_OUT[pad]
                else:
                    prog.im[k] = PADS_IN[pad]
            else:
                while m := re.match(r"(\w+):\s*", s):
                    if m[1] in prog.labels:
                        raise AsmError(f"label {m[1]} defined twice")
                    prog.labels[m[1]] = len(lines)
                    s = s[m.end():]
                if s:
                    lines.append((no, s))
        except KeyError as e:
            raise AsmError(f"line {no}: unknown pad {e}")
        except AsmError as e:
            raise AsmError(f"line {no}: {e}")
    if unknown := set(defs) - set(env):
        raise AsmError(f"no .def for {sorted(unknown)}")
    if len(lines) > 256:
        raise AsmError(f"{len(lines)} instructions, a program holds at most 256")
    # Straight-line view, good enough for a warning: turning autopull on while OSR is
    # empty starts a background refill that the next `pull` then races with.
    # Likewise, `loop` does not count while a stuff bit is due: a loop that moves no bits, with
    # stuffing still on, may never end.
    apull = full = stuffing = False
    for pc, (no, s) in enumerate(lines):
        w = s.split()
        if w[0] == "at" and "loop" in w and stuffing:
            top = prog.labels.get(w[w.index("loop") + 1], pc)
            if top <= pc and not any({"out", "in"} & set(x.split()) for _, x in lines[top:pc + 1]):
                warnings.warn(f"line {no}: this loop moves no bits, but stuffing is on: `loop` stops counting "
                              "while a stuff bit is due, so it may never end; use a `ctl` without `stuff` first", AsmWarning)
        if w[0] == "ctl":
            apull = "autopull" in w and not full
            stuffing = "stuff" in w
        elif w[0] in ("pull", "ld") or (w[0] in ALU or w[0] == "ldi") and w[1].rstrip(",") == "osr":
            if apull and w[0] == "pull":
                warnings.warn(f"line {no}: `pull` with autopull on: the background refill may already "
                              "have taken the word, so this takes the next one", AsmWarning)
            apull, full = False, True
        elif w[0] == "at" and ("out" in w):
            full = False
    for pc, (no, s) in enumerate(lines):
        try:
            w = _encode(s, ev, prog.labels)
        except (AsmError, KeyError, IndexError, ValueError) as e:
            raise AsmError(f"line {no}: {s}: {e if isinstance(e, AsmError) else 'cannot parse (' + repr(e) + ')'}")
        prog.words.append(w)
        prog.listing.append((pc, w, s))
    return prog


def _delta(s, ev):
    if s == "now":
        return 0x81
    if not s.startswith("+"):
        raise AsmError(f"expected +time, got '{s}'")
    s = s[1:]
    if m := re.fullmatch(r"p([0-3])(?:/(\d+))?", s):
        sh = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5, 64: 6, 128: 7}[int(m[2] or 1)]
        return 0x80 | int(m[1]) << 4 | sh << 1
    if m := re.fullmatch(r"p([0-3])([+-]\d+)", s):
        k = int(m[2])
        if not -8 <= k <= 7:
            raise AsmError("offset from a period must be -8..7 cycles")
        return 0xC0 | int(m[1]) << 4 | (k & 15)
    v = ev(s, "time")
    if v == int(v) and 0 <= v < 64:
        return int(v)
    if v * 8 == int(v * 8) and 0 <= v < 8:
        return 0x40 | int(v * 8)
    raise AsmError(f"time {v} needs a period register (immediates: 0..63 cycles, or eighths below 8)")


def _event(pin, ty):
    if m := re.fullmatch(r"i([0-3])", pin):
        if int(m[1]) > 1 and EVENTS[ty] > 1:
            raise AsmError("edges are stored for i0 and i1 only; i2 and i3 have levels")
        return int(m[1]) << 3 | EVENTS[ty]
    if m := re.fullmatch(r"f([0-3])", pin):
        if ty not in ("low", "high"):
            raise AsmError("flags have levels, not edges")
        return (4 | int(m[1])) << 3 | EVENTS[ty]
    raise AsmError(f"unknown event source {pin}")


def _encode(s, ev, labels):
    def lab(x):
        if x not in labels:
            raise AsmError(f"unknown label {x}")
        return labels[x]

    op, _, rest = s.partition(" ")
    rest = rest.strip()
    a = rest.split()
    if op == "at":
        w = _delta(a[0], ev) << 22
        level = direction = False
        i = 1
        while i < len(a):
            t = a[i]
            if m := re.fullmatch(r"o(e?)([0-3])=([01])", t):
                if m[1]:
                    direction = True
                else:
                    level = True
                w |= 1 << 18 + int(m[2]) | int(m[3]) << 14 + int(m[2])
            elif t == "out":
                w |= 1 << 13
            elif t == "outn":
                w |= 1 << 13 | 1 << 8
            elif t == "in":
                w |= 1 << 12
                if i + 1 < len(a) and re.fullmatch(r"i[0-3]", a[i + 1]):
                    i += 1
                    w |= int(a[i][1]) << 10
            elif t == "loop":
                i += 1
                w |= 1 << 9 | lab(a[i])
            else:
                raise AsmError(f"unknown item '{t}'")
            i += 1
        if level and direction:
            raise AsmError("one instruction can set levels or directions, not both")
        return w | direction << 30
    if "now" in a[:-1] or a[-1:] == ["now"]:
        raise AsmError("`now` is for `at` only; a plain `sync` does the same for T")
    br = lambda k: 2 << 30 | k << 27
    if op == "jmp":
        if len(a) == 1:
            return br(0) | lab(a[0])
        neg = a[0].startswith("!")
        return br(0) | CONDS[a[0].lstrip("!")] << 22 | neg << 21 | lab(a[1])
    if op == "wait":
        w = br(1) | _event(a[0], a[1]) << 21
        a = a[2:]
        if a and a[0] == "stamp":
            w |= 1 << 20
            a = a[1:]
        if a:
            if a[0] != "else":
                raise AsmError("expected: else +time label")
            w |= 1 << 19 | _delta(a[1], ev) << 11 | lab(a[2])
        return w
    if op == "either":
        m = re.fullmatch(r"(\w+) (\w+) / (\w+) (\w+) -> (\w+)( stamp)?", rest)
        if not m:
            raise AsmError("expected: either A type / B type -> label [stamp]")
        return br(2) | _event(m[1], m[2]) << 21 | _event(m[3], m[4]) << 15 | bool(m[6]) << 14 | lab(m[5])
    if op in ("jeq", "jne"):
        v, _, mask = a[0].partition("/")
        return br(3) | (ev(v) & 255) << 19 | (ev(mask or "255") & 255) << 11 | (op == "jne") << 10 | lab(a[1])
    if op == "call":
        return br(4) | lab(a[0])
    if op == "ret":
        return br(5)
    if op == "flag":
        st = cl = 0
        for t in a:
            if t[0] == "+":
                st |= 1 << int(t[2])
            elif t[0] == "-":
                cl |= 1 << int(t[2])
            else:
                raise AsmError("expected +fN or -fN")
        return br(6) | st << 23 | cl << 19
    if op == "halt":
        return br(7)
    if op == "sync":
        return br(7) | 1 << 26 | _delta(a[0] if a else "+0", ev) << 11
    dt = lambda k: 3 << 30 | k << 26
    if op == "pull":
        if set(a) - {"block", "sync"}:
            raise AsmError("pull [block] [sync]")
        return dt(0) | ("block" in a) << 25 | ("sync" in a) << 24
    if op == "push":
        if set(a[1:]) - {"clear", "peer"}:
            raise AsmError("push REG [clear] [peer]")
        return dt(1) | ("clear" in a) << 25 | ("peer" in a) << 24 | REGS[a[0]] << 18
    if op == "ctl":
        v = 0
        for t in a:
            v |= CTL[t]
        if "x4" in a and (no := {"nrzi", "stuff", "crc", "diff", "usb"} & set(a)):
            raise AsmError(f"{', '.join(sorted(no))}: only with one bit at a time, not with x4")
        return dt(6) | v
    if op == "ldi":
        r, _, e = rest.partition(",")
        v = ev(e)
        v = round(v * 64) if r.strip() in FIXED else int(v)
        if not 0 <= v < 1 << 22:
            raise AsmError(f"immediate {v} does not fit 22 bits")
        return dt(2) | REGS[r.strip()] << 22 | v
    if op in ALU:
        r, _, e = rest.partition(",")
        r, e = r.strip(), e.strip()
        w = dt(3) | REGS[r] << 22 | ALU[op] << 15
        if op in ("shr", "shl"):
            return w
        if e in REGS:
            return w | REGS[e] << 18
        v = ev(e)
        v = round(v * 64) if r in FIXED else int(v)
        if not -8192 <= v < 8192:
            raise AsmError(f"immediate {v} does not fit 14 signed bits; use ldi")
        return w | 1 << 14 | (v & 0x3FFF)
    if op in ("ld", "st"):
        if set(a) - {"inc", "word"}:
            raise AsmError(f"{op} [word] [inc]")
        return dt(4 if op == "ld" else 5) | ("inc" in a) << 25 | ("word" in a) << 24
    raise AsmError(f"unknown instruction '{op}'")


if __name__ == "__main__":
    import sys
    p = assemble(open(sys.argv[1]).read(), **{k: float(v) for k, v in (d.split("=") for d in sys.argv[2:])})
    print(f"; out map {p.out_map:06x}  in map {p.in_map:05x}  {len(p.words)} words")
    for pc, w, s in p.listing:
        print(f"{pc:02x}  {w:08x}  {s}")
