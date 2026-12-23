# SPDX-License-Identifier: Apache-2.0
"""Instruction-level reference model of one Vernier engine: docs/isa.md as a program.

Written from the document, not from the RTL, one instruction at a time and without a
thought for how hardware would do it.  It is used three times:
  * test/test_random.py runs random programs on it and on the RTL, and compares;
  * fpga/hw_test.py does the same with the chip in an FPGA;
  * formal/isa2v.py translates `Isa.step` into Verilog, and formal/isa.sby proves that the
    engine does the same thing for every instruction in every state.

Whatever is outside the engine (memory, queues, pins, flags) goes through the hooks at the
end of `Isa`.  `Model` implements them for programs that do not look at outside pins."""

M18, M24, M32 = (1 << 18) - 1, (1 << 24) - 1, (1 << 32) - 1
WIDTH = [8, 16, 32, 32]


class Isa:
    # --- the control register
    def bit(self, n):
        return self.ctl >> n & 1

    def width(self):
        return WIDTH[self.ctl & 3]

    def lanes(self):
        return 4 if self.bit(22) else 1             # x4: `out` and `in` move four bits

    def stuff_due(self):
        """Is the next bit a stuff bit?"""
        return self.bit(5) and self.run == (5 if self.bit(19) else 6)

    def stuff_bit(self):
        return 1 - self.runbit if self.bit(6) else 0

    def crc_out(self):
        v = self.crc
        if self.bit(2):
            v = v >> 32 - self.width()
        if self.bit(13):
            v = ~v
        return v & (1 << self.width()) - 1

    def next_bits(self):
        """What the next `out` takes from OSR, lane 0 in bit 0."""
        v = self.osr >> self.width() - self.lanes() if self.bit(2) else self.osr
        return v & (1 << self.lanes()) - 1

    # --- time
    def delta(self, d):
        kind, p = d >> 6, self.p[d >> 4 & 3]
        if kind == 0:
            return (d & 63) << 6
        if kind == 1:
            return (d & 63) << 3
        if kind == 2:
            return p >> (d >> 1 & 7)
        return p + ((d & 7) - (d & 8) << 6)

    def cycles_to(self, t):
        """Clock cycles until time t, or -1 if it has passed."""
        gap = (t >> 6) - self.now & M18
        return -1 if gap > 1 << 17 else gap

    # --- registers
    def get(self, r):
        if r >= 4 and r <= 7:
            return self.p[r & 3]
        return {0: self.c, 1: self.x, 2: self.y, 3: self.osr, 8: self.ctl, 9: self.isr,
                12: self.crc_out(), 13: self.t}.get(r, 0)

    def put(self, r, v):
        if r == 0:
            self.c = v & 0xFFFF
        elif r == 1:
            self.x = v & M24
        elif r == 2:
            self.y = v & M24
        elif r == 3:
            self.osr, self.ocnt = v, self.width()
        elif r <= 7:
            self.p[r & 3] = v & 0x3FFFFF
        elif r == 8:
            self.set_ctl(v)
        elif r == 9:
            self.isr, self.icnt = v, 0
        elif r == 10:
            self.poly = self.poly & 0xFFFF | (v & 0xFFFF) << 16
        elif r == 11:
            self.poly = self.poly & 0xFFFF << 16 | v & 0xFFFF
        elif r == 12:
            self.crc = (M32 if v & 1 else 0) if self.bit(2) else v
        elif r == 13:
            self.t = v & M24
        elif r == 14:                                   # write ones to clear
            self.late = self.late and not v & 1
            self.stufferr = self.stufferr and not v & 2
            self.mismatch = self.mismatch and not v & 4
            self.overflow = self.overflow and not v & 8

    def set_ctl(self, v):
        if not self.bit(5):
            self.run = 0                                # stuffing starts afresh when it is switched on
        if not self.bit(3):
            self.lastraw = 1                            # and so does NRZI
        self.ctl, self.icnt = v & M24, 0

    # --- one instruction.  Returns False if it cannot complete (it waits for a word or an
    # event).  An `at` that waits for its deadline moves `now` on to the cycle it acts in.
    def step(self):
        w = self.fetch(self.pc)
        npc = self.pc + 1 & 255
        label = w & 255
        if w >> 31 == 0:
            npc = self.at(w, npc, label)
        elif w >> 30 == 2:
            npc = self.branch(w, npc, label)
        else:
            npc = self.data(w, npc)
        if npc < 0:
            return False
        self.pc = npc
        self.now = self.now + (3 if w >> 27 == 0b11010 else 2)      # `ld` and `st` take three cycles
        return True

    def branch(self, w, npc, label):
        op = w >> 27 & 7
        if op == 0:                                     # jmp
            return label if self.cond(w >> 22 & 31) ^ (w >> 21 & 1) else npc
        if op == 1:                                     # wait
            if self.event(w >> 21 & 63, w >> 20 & 1):
                return npc
            tn = self.t + self.delta(w >> 11 & 255) & M24
            if w >> 19 & 1 and self.cycles_to(tn) <= 0:
                self.t = tn
                return label
            return -1
        if op == 2:                                     # either
            if self.event(w >> 21 & 63, w >> 14 & 1):
                return npc
            if self.event(w >> 15 & 63, w >> 14 & 1):
                return label
            return -1
        if op == 3:                                     # jeq, jne
            return label if ((self.isr ^ w >> 19) & w >> 11 & 255 == 0) ^ (w >> 10 & 1) else npc
        if op == 4:                                     # call
            self.link = npc
            return label
        if op == 5:                                     # ret
            return self.link
        if op == 6:                                     # flag
            self.set_flags(w >> 23 & 15, w >> 19 & 15)
        elif w >> 26 & 1:                               # sync
            self.t = (self.now << 6) + self.delta(w >> 11 & 255) & M24
        else:                                           # halt: the status register shows where
            self.stop()
            return self.pc
        return npc

    def data(self, w, npc):
        op, r = w >> 26 & 15, w >> 22 & 15
        if op == 0:                                     # pull
            if self.waiting():
                self.osr, self.ocnt = self.take(), self.width()
                if w >> 24 & 1:
                    self.t = self.now << 6 & M24
            elif w >> 25 & 1:
                return -1
        elif op == 1:                                   # push
            self.push(w >> 24 & 1, self.get(w >> 18 & 15))
            if w >> 25 & 1:
                self.isr, self.icnt = 0, 0
        elif op == 2:                                   # ldi
            self.put(r, w & 0x3FFFFF)
        elif op == 3:                                   # ALU
            a = self.get(r)
            b = w & 0x1FFF | (M32 ^ 0x1FFF if w >> 13 & 1 else 0) if w >> 14 & 1 else self.get(w >> 18 & 15)
            self.put(r, [b, a + b & M24, a - b & M24, a & b, a | b, a ^ b, a >> 1, a << 1 & M32][w >> 15 & 7])
        elif op == 4 or op == 5:                        # ld, st
            word, a, lane = w >> 24 & 1, self.x >> 2 & 511, self.x & 3
            if op == 5:
                self.store(a, self.isr if word else (self.isr & 255) << 8 * lane, 15 if word else 1 << lane)
            else:
                self.osr, self.ocnt = self.load(a) if word else self.load(a) >> 8 * lane & 255, self.width()
            if w >> 25 & 1:
                self.x = self.x + (4 if word else 1) & M24
        elif op == 6:                                   # ctl
            self.set_ctl(w & M24)
        return npc

    def cond(self, k):
        if k == 0:
            return 1
        if k == 1:
            return self.c == 0
        if k == 2:
            return self.x == 0
        if k == 3:
            return self.y == 0
        if k >= 4 and k <= 7:
            return self.level(k & 3)
        if k == 8:
            return not self.waiting()
        if k == 9:
            return self.full(self.bit(23))
        if k == 10:
            return self.isr & (1 << self.width()) - 1 == self.crc_out()
        if k == 11:
            return self.stufferr
        if k == 12:
            return self.late
        if k == 13:
            return self.last
        if k == 14:
            return self.mismatch
        if k == 15:
            return self.ocnt == 0
        if k >= 16 and k <= 19:
            return self.flag(k & 3)
        if k == 20:
            return self.x & 0xFFFF == self.y & 0xFFFF
        if k == 21:
            return self.stuff_due()
        if k == 22:
            return not self.level(0) and not self.level(1)
        if k == 23:
            return self.x >> 23
        if k == 24:
            return self.next_bits() & 1
        return 0

    def event(self, e, stamp):
        """Has event e happened?  If so, take it, and with `stamp` its time."""
        pin, kind = e >> 3, e & 7
        time = self.now << 6 & M24
        if pin >= 4:
            hit = self.flag(pin & 3) == kind & 1
        elif kind <= 1:
            hit = self.level(pin & 3) == kind
        else:                                           # an edge later than T; kept for i0 and i1
            there, rising, when = self.edge(pin & 1)
            newer = when != self.t and not when - self.t >> 23 & 1
            hit = pin <= 1 and there and newer and (kind >= 4 or rising == (kind == 2))
            if hit:
                time = when
                self.edge_done(pin & 1)
        if hit and stamp:
            self.t = time
        return hit

    # --- timed pin actions
    def at(self, w, npc, label):
        d = w >> 22 & 255
        tn = self.now << 6 & M24 if d & 0b11000001 == 0b10000001 else self.t + self.delta(d) & M24
        out, outn, due = w >> 13 & 1, w >> 8 & 1, self.stuff_due()
        if out and not outn and self.bit(9) and self.ocnt == 0 and not due:
            return -1                                   # autopull has no word yet
        gap = self.cycles_to(tn)
        late = gap < 0
        if late:
            self.late = self.late or not self.bit(11)
        else:
            self.now = self.now + gap
        self.t = tn
        old = self.lvl[0]
        for k in range(4):
            if w >> 18 + k & 1:
                if w >> 30 & 1:
                    self.oe[k] = w >> 14 + k & 1
                    if k == 0:
                        self.oe[4] = w >> 14 & self.bit(22)     # the bus pins turn with o0, in x4 mode only
                else:
                    self.lvl[k] = w >> 14 + k & 1
        if out:
            self.out(outn, due, old)
        self.act(0 if late else tn & 63)
        if w >> 12 & 1:
            self.sample(w >> 10 & 3, due)
        if w >> 9 & 1 and (due or self.c != 0):         # loop; a stuff bit does not count
            npc = label
            if not due:
                self.c = self.c - 1
        if late and self.bit(12):                       # strict
            self.stop()
        return npc

    def out(self, outn, due, old):
        bits = self.next_bits()
        b = self.stuff_bit() if due else bits & 1
        v = ((old if b else 1 - old) if self.bit(3) else b ^ self.bit(4)) ^ outn
        self.lvl[0] = v
        if self.bit(16):
            self.lvl[1] = 1 - v
        if self.bit(22):
            for k in range(1, 4):
                self.lvl[3 + k] = bits >> k & 1 ^ self.bit(4) ^ outn
        if outn:
            return                                      # the complement, and the bit stays where it is
        self.lastout = b
        if not self.bit(7):
            self.follow(b, due)
        if not due:
            self.osr = self.osr << self.lanes() & M32 if self.bit(2) else self.osr >> self.lanes()
            self.ocnt = max(0, self.ocnt - self.lanes())

    def follow(self, b, stuffed):
        """CRC and run counter, for a bit that went out or came in."""
        if self.bit(8) and not stuffed:
            if self.bit(2):
                self.crc = self.crc << 1 & M32 ^ (self.poly if self.crc >> 31 ^ b else 0)
            else:
                self.crc = self.crc >> 1 ^ (self.poly if self.crc & 1 ^ b else 0)
        if self.bit(6):
            self.run = self.run + 1 & 7 if b == self.runbit and self.run != 0 else 1
        else:
            self.run = self.run + 1 & 7 if b else 0
        self.runbit = b

    def sample(self, pin, due):
        if self.bit(20) and not self.before(0) and not self.before(1):
            return                                      # USB: both lines low is no bit
        raw = self.look(pin)
        b = raw == self.lastraw if self.bit(3) else raw ^ self.bit(4)
        self.lastraw, self.last = raw, b
        self.mismatch = self.mismatch or b != self.lastout
        if due and self.bit(7):
            self.stufferr = self.stufferr or b != self.stuff_bit()
        else:
            v = b
            if self.bit(22):
                for k in range(1, 4):
                    v = v | (self.before(k) ^ self.bit(4)) << k
            if self.bit(2):
                self.isr = self.isr << self.lanes() & M32 | v
            else:
                self.isr = self.isr >> self.lanes() & (1 << self.width() - self.lanes()) - 1 | v << self.width() - self.lanes()
            self.icnt = self.icnt + self.lanes() & 63
            if self.bit(10) and self.icnt == self.width():
                self.icnt = 0
                self.push(self.bit(23), self.isr & (1 << self.width()) - 1)
        if self.bit(7):
            self.follow(b, due)

    def push(self, peer, word):
        if self.full(peer):
            self.overflow = True
        else:
            self.give(peer, word)

    def stop(self):
        """Halt and let go of every pin."""
        self.halted = True
        for k in range(7):
            self.lvl[k] = 1
        for k in range(5):
            self.oe[k] = 0

    # --- the outside, for subclasses
    #   fetch(a)               instruction at word a
    #   load(a), store(a, v, lanes)     data memory; lanes: which bytes of v count
    #   waiting(), take()      the TX queue: is there a word; get it
    #   full(peer), give(peer, v)       the RX queue, or the other engine's TX queue
    #   act(frac)              the pins now are what lvl (o0-o3, b1-b3) and oe (o0-o3, b) say
    #   level(k), before(k)    input k, synchronised: in this cycle, one cycle earlier
    #   look(k)                input k as `in` sees it: through the input line if that is on
    #   edge(k), edge_done(k)  the newest edge of i0 or i1: (is there one, rising, time); forget it
    #   flag(k), set_flags(on, off)


class Model(Isa):
    """An engine with memory and queues, for programs that do not look at outside pins."""

    def __init__(self, words, start, tx=()):
        self.mem = list(words) + [0] * (512 - len(words))
        self.now, self.pc, self.link = start, 0, 0      # `now` is the cycle in which an instruction executes
        self.t = start - 1 << 6 & M24
        self.c = self.x = self.y = self.osr = self.isr = self.crc = self.poly = self.ctl = 0
        self.p = [0] * 4
        self.ocnt = self.icnt = self.run = self.runbit = self.last = 0
        self.lastout = self.lastraw = 1
        self.lvl, self.oe = [1] * 7, [0] * 5
        self.late = self.stufferr = self.mismatch = self.overflow = self.halted = False
        self.tx, self.rx, self.pins = list(tx), [], []

    def execute(self, limit):
        """Run until the engine stops or `limit` cycles have passed."""
        while self.now < limit and not self.halted:
            if self.bit(9) and not self.ocnt and self.tx:       # autopull works while the next instruction is fetched
                self.osr, self.ocnt = self.tx.pop(0), self.width()
            if not self.step():
                break
        return self

    def fetch(self, a):
        return self.mem[a]

    load = fetch

    def store(self, a, v, lanes):
        m = sum(255 << 8 * k for k in range(4) if lanes >> k & 1)
        self.mem[a] = self.mem[a] & ~m | v & m

    def waiting(self):
        return bool(self.tx)

    def take(self):
        return self.tx.pop(0)

    def full(self, peer):
        return False                                    # somebody always reads in time

    def give(self, peer, word):
        self.rx.append((peer, word))                    # (for the other engine, word)

    def act(self, frac):
        self.pins.append((self.now, frac, tuple(self.lvl), tuple(self.oe)))

    def stop(self):
        super().stop()
        self.pins.append((self.now, 0, tuple(self.lvl), tuple(self.oe)))

    def flag(self, k):
        raise NotImplementedError("programs for this model do not look outside")

    level = before = look = edge = flag

    def set_flags(self, on, off):
        pass
