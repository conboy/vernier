# SPDX-License-Identifier: Apache-2.0
"""Instruction-level reference model of one Vernier engine.

Written from docs/isa.md, not from the RTL; test/test_random.py runs both on
random programs and compares every pin action (cycle, fraction, level,
direction), every pushed word and the final registers.  It covers everything
except waiting for outside events, sampling of outside pins and clock
recovery, which the protocol tests exercise instead."""

M24, M32 = (1 << 24) - 1, (1 << 32) - 1
W = {0: 8, 1: 16, 2: 32, 3: 32}


class Model:
    def __init__(self, words, start, tx=()):
        self.mem = list(words) + [0] * (1024 - len(words))
        self.now, self.pc, self.link = start, 0, 0       # `now` is the cycle in which an instruction executes
        self.t = (start - 1) << 6
        self.c = self.x = self.y = self.osr = self.isr = self.crc = self.poly = self.ctl = 0
        self.p = [0] * 4
        self.ocnt, self.run, self.runbit, self.lastout = 0, 0, 0, 1
        self.lvl, self.oe, self.late, self.halted = [1] * 7, [0] * 5, False, False      # o0-o3, b1-b3; one direction for b
        self.tx, self.rx, self.pins = list(tx), [], []

    # --- control fields
    def bit(self, n):
        return self.ctl >> n & 1

    @property
    def width(self):
        return W[self.ctl & 3]

    def due(self):
        return self.bit(5) and self.run == (5 if self.bit(19) else 6)

    def crc_out(self):
        v = self.crc
        if self.bit(2):
            v >>= 32 - self.width
        if self.bit(13):
            v = ~v
        return v & (1 << self.width) - 1

    def delta(self, d):
        k, p = d >> 6, self.p[d >> 4 & 3]
        if k == 0:
            return (d & 63) << 6
        if k == 1:
            return (d & 63) << 3
        if k == 2:
            return p >> (d >> 1 & 7)
        off = d & 15
        return p + ((off - 16 if off & 8 else off) << 6)

    def get(self, r):
        return [self.c, self.x, self.y, self.osr, *self.p, self.ctl, self.isr, 0, 0, self.crc_out(), self.t, 0, 0][r]

    def put(self, r, v):
        if r == 0:
            self.c = v & 0xFFFF
        elif r == 1:
            self.x = v & M24
        elif r == 2:
            self.y = v & M24
        elif r == 3:
            self.osr, self.ocnt = v, self.width
        elif r < 8:
            self.p[r - 4] = v & 0x3FFFFF
        elif r == 8:
            if not self.bit(5):
                self.run = 0
            self.ctl = v & M24
        elif r == 9:
            self.isr = v
        elif r == 10:
            self.poly = self.poly & 0xFFFF | (v & 0xFFFF) << 16
        elif r == 11:
            self.poly = self.poly & ~0xFFFF | v & 0xFFFF
        elif r == 12:
            self.crc = (M32 if v & 1 else 0) if self.bit(2) else v
        elif r == 13:
            self.t = v & M24
        elif r == 14 and v & 1:
            self.late = False

    # --- one instruction; returns False when the engine stops or starves
    def step(self):
        w = self.mem[self.pc]
        npc, cost = self.pc + 1 & 255, 2
        # with autopull, an empty OSR refills while the next instruction is fetched
        data = w >> 30 == 3
        if self.bit(9) and not self.ocnt and self.tx:
            self.osr, self.ocnt = self.tx.pop(0), self.width
        if not w >> 31:
            npc = self.at(w, npc)
            if npc is None:
                return False
        elif not data:
            op = w >> 27 & 7
            if op == 0:
                if self.cond(w >> 22 & 31) ^ (w >> 21 & 1):
                    npc = w & 255
            elif op == 3:
                if ((self.isr & 255 ^ w >> 19 & 255) & w >> 11 & 255 == 0) ^ (w >> 10 & 1):
                    npc = w & 255
            elif op == 4:
                self.link, npc = npc, w & 255
            elif op == 5:
                npc = self.link
            elif op == 7:
                if not w >> 26 & 1:
                    self.halted = True
                    self.lvl, self.oe = [1] * 7, [0] * 5
                    self.note(self.now, 0)
                    return False
                self.t = (self.now << 6) + self.delta(w >> 11 & 255) & M24
        else:
            op = w >> 26 & 15
            if op == 0:
                if self.tx:
                    self.osr, self.ocnt = self.tx.pop(0), self.width
                    if w >> 24 & 1:
                        self.t = self.now << 6 & M24
                elif w >> 25 & 1:
                    return False
            elif op == 1:
                self.rx.append((w >> 24 & 1, self.get(w >> 18 & 15)))      # (for the other engine, word)
                if w >> 25 & 1:
                    self.isr = 0
            elif op == 2:
                self.put(w >> 22 & 15, w & 0x3FFFFF)
            elif op == 3:
                d = w >> 22 & 15
                a = self.get(d)
                b = (w & 0x3FFF | (0xFFFFC000 if w >> 13 & 1 else 0)) if w >> 14 & 1 else self.get(w >> 18 & 15)
                self.put(d, [b, (a + b) & M24, (a - b) & M24, a & b, a | b, a ^ b, a >> 1, a << 1 & M32][w >> 15 & 7])
            elif op in (4, 5):
                cost, word, inc = 3, w >> 24 & 1, w >> 25 & 1
                a, sh = self.x >> 2 & 1023, 8 * (self.x & 3)
                if op == 4:
                    self.osr = self.mem[a] if word else self.mem[a] >> sh & 255
                    self.ocnt = self.width
                elif word:
                    self.mem[a] = self.isr
                else:
                    self.mem[a] = self.mem[a] & ~(255 << sh) | (self.isr & 255) << sh
                if inc:
                    self.x = self.x + (4 if word else 1) & M24
            elif op == 6:
                self.put(8, w & M24)
        self.pc = npc
        self.now += cost
        return True

    def next_bits(self):
        """The bits that the next `out` takes from OSR, lane 0 first."""
        n = 4 if self.bit(22) else 1
        v = self.osr >> self.width - n if self.bit(2) else self.osr
        return [v >> i & 1 for i in range(n)]

    def cond(self, k):
        return bool({23: self.x >> 23, 24: self.next_bits()[0], 0: 1, 1: self.c == 0, 2: self.x == 0, 3: self.y == 0, 12: self.late, 15: self.ocnt == 0,
                     20: self.x & 0xFFFF == self.y & 0xFFFF, 21: self.due(),
                     10: self.isr & (1 << self.width) - 1 == self.crc_out()}[k])

    def note(self, cycle, frac):
        self.pins.append((cycle, frac, tuple(self.lvl), tuple(self.oe)))

    def at(self, w, npc):
        d = w >> 22 & 255
        tn = self.now << 6 & M24 if d >> 6 == 2 and d & 1 else self.t + self.delta(d) & M24
        out, outn = w >> 13 & 1, w >> 8 & 1
        shifts = out and not outn
        due = self.due()
        if shifts and self.bit(9) and not self.ocnt and not due:
            return None                                  # starved
        gap = (tn >> 6) - self.now & 0x3FFFF
        late = gap >> 17
        if not late:
            self.now += gap
        self.t = tn
        if late and not self.bit(11):
            self.late = True
        for k in range(4):
            if w >> 18 + k & 1:
                (self.oe if w >> 30 & 1 else self.lvl)[k] = w >> 14 + k & 1
                if w >> 30 & 1 and k == 0:
                    self.oe[4] = self.oe[0] & self.bit(22)       # the bus pins turn with o0, in x4 mode only
        if out:
            msb, lanes = self.bit(2), self.next_bits()
            b = lanes[0]
            for k, l in enumerate(lanes[1:]):
                self.lvl[4 + k] = l ^ self.bit(4) ^ outn
            if due:
                b = 1 - self.runbit if self.bit(6) else 0
            v = (b ^ 1 ^ self.prev0 if self.bit(3) else b ^ self.bit(4)) ^ outn
            self.lvl[0] = v
            if self.bit(16):
                self.lvl[1] = 1 - v
            if shifts:
                self.lastout = b
                if not due:
                    if self.bit(8):
                        top = self.crc >> 31 if msb else self.crc & 1
                        self.crc = (self.crc << 1 & M32 if msb else self.crc >> 1) ^ (self.poly if top ^ b else 0)
                    self.osr = self.osr << len(lanes) & M32 if msb else self.osr >> len(lanes)
                    self.ocnt = max(0, self.ocnt - len(lanes))
                if self.bit(6):
                    self.run = (self.run + 1 & 7) if b == self.runbit and self.run else 1
                else:
                    self.run = self.run + 1 & 7 if b else 0
                self.runbit = b
        self.note(self.now, 0 if late else tn & 63)
        self.prev0 = self.lvl[0]
        if w >> 9 & 1 and (due or self.c):
            npc = w & 255
            if not due:
                self.c -= 1
        return npc

    prev0 = 1

    def execute(self, limit):
        """Run until the engine stops or `limit` cycles have passed."""
        while self.now < limit and self.step():
            pass
        return self
