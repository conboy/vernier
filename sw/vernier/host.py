# SPDX-License-Identifier: Apache-2.0
"""Host side of Vernier, independent of how the SPI bytes travel.

`link` needs one coroutine: await link.xfer(bytes_out) -> bytes_in, one chip
select per call.  The test bench drives it from cocotb (test/bench.py); on the
demo board, any SPI master on ui[5:7]/uo[7] will do."""

ENG, MEM = 0x10, 0x2000
ID, RUN, NOW, FLAGS, PINS, SCOPE = 0, 1, 2, 3, 4, 5
OMAP, IMAP, STATUS, FIFO, OCAL, RCAL, STAMP, ICAL, ENTRY, TIME, BMAP = range(11)
WORDS = 512                             # memory of one engine


class Status:
    def __init__(self, w):
        self.raw = w
        self.halted = bool(w >> 31 & 1)
        self.rx, self.tx = w >> 20 & 7, w >> 16 & 7
        self.late, self.stufferr, self.mismatch, self.overflow = (bool(w >> b & 1) for b in (8, 9, 10, 11))
        self.pc = w & 255

    def __repr__(self):
        f = [n for n in ("halted", "late", "stufferr", "mismatch", "overflow") if getattr(self, n)]
        return f"<pc={self.pc:#x} rx={self.rx} tx={self.tx} {' '.join(f)}>"


class Vernier:
    def __init__(self, link):
        self.link, self.running = link, 0

    async def write(self, addr, *words):
        b = (0x8000 | addr).to_bytes(2, "big") + b"".join((w & 0xFFFFFFFF).to_bytes(4, "big") for w in words)
        await self.link.xfer(b)

    async def read(self, addr, n=1):
        r = await self.link.xfer(addr.to_bytes(2, "big") + bytes(2 + 4 * n))
        out = [int.from_bytes(r[4 + 4 * i:8 + 4 * i], "big") for i in range(n)]
        return out[0] if n == 1 else out

    def _e(self, e, reg):
        return ENG * (e + 1) + reg

    async def load(self, e, prog, entry=0):
        """Stop engine e and load an assembled program."""
        await self.stop(e)
        await self.write(MEM + WORDS * e, *prog.words)
        await self.write(self._e(e, OMAP), prog.out_map, prog.in_map, 1)
        await self.write(self._e(e, BMAP), prog.bus_map)
        await self.write(self._e(e, ENTRY), entry)

    async def start(self, *engines):
        """Start engines in the same clock cycle."""
        for e in engines:
            self.running |= 1 << e
        await self.write(RUN, self.running)

    async def stop(self, *engines):
        for e in engines:
            self.running &= ~(1 << e)
        await self.write(RUN, self.running)

    async def set_flags(self, on=0, off=0):
        """Set and clear shared flags f0-f3 without disturbing the others."""
        await self.write(FLAGS, off << 4 | on)

    async def status(self, e):
        return Status(await self.read(self._e(e, STATUS)))

    async def send(self, e, *words):
        """Queue words for `pull`, waiting for room."""
        words = list(words)
        while words:
            room = 4 - (await self.status(e)).tx
            if room:
                await self.write(self._e(e, FIFO), *words[:room])
                del words[:room]

    async def recv(self, e, n=1, tries=1000):
        """Read n words that the engine pushed."""
        out = []
        while len(out) < n and tries:
            k = min((await self.status(e)).rx, n - len(out))
            if k:
                r = await self.read(self._e(e, FIFO), k)
                out += [r] if k == 1 else r
            else:
                tries -= 1
        if len(out) < n:
            raise TimeoutError(f"engine {e}: {len(out)} of {n} words, {await self.status(e)}")
        return out

    async def data(self, e, word, *values):
        """Write data memory (word address; shared with the program, which starts at 0)."""
        await self.write(MEM + WORDS * e + word, *values)

    async def peek(self, e, word, n=1):
        """Read data memory."""
        return await self.read(MEM + WORDS * e + word, n)

    # The way from an output line to a pad takes rising and falling edges a slightly different time: a constant
    # for each engine and pad, in the final layout 0.33 ns at most (typical corner, docs/verification.md).  These
    # extra taps for (rising, falling) edges even it out; {engine: (rising, falling)} works too.  For the average
    # pad of that layout {0: (0.5, 0)} is right.
    trim = (0, 0)

    async def set_cal(self, e, out_rise, out_fall, in_rise, in_fall):
        """Taps per clock period, for each line and edge direction."""
        q = lambda v: min(511, round(v * 4))
        t = [round(4 * x) for x in (self.trim.get(e, (0, 0)) if isinstance(self.trim, dict) else self.trim)]
        await self.write(self._e(e, OCAL), t[1] << 28 | q(out_fall) << 16 | t[0] << 12 | q(out_rise))
        await self.write(self._e(e, ICAL), q(in_fall) << 16 | q(in_rise))

    async def calibrate(self, e, cal_prog, taps=range(0, 60, 5)):
        """Measure both delay lines of engine e against the clock.

        cal_prog is fw/cal.vs: it loops the output line back into the input
        line through an internal net and places one edge per queued word.
        Returns (out_rise, out_fall, in_rise, in_fall) in taps per clock, and
        the fixed loop delay in clock cycles for each edge direction."""
        await self.load(e, cal_prog)
        trim, self.trim = self.trim, (0, 0)
        await self.set_cal(e, 64, 64, 64, 64)               # 1 tap per 1/64 cycle: address taps directly
        await self.start(e)

        async def edge(tap):
            await self.write(self._e(e, FIFO), tap)
            t = (await self.recv(e))[0]                     # the deadline; the edge is out by now
            raw = await self.read(self._e(e, RCAL))
            stamp = await self.read(self._e(e, STAMP))
            lag = (stamp - t + (1 << 23) & 0xFFFFFF) - (1 << 23)    # both wrap at 2^24
            return raw & 127, raw >> 8 & 127, lag / 64

        # Input line: one edge, seen in two consecutive snapshots, moves by exactly one period.
        n_in = {0: [], 1: []}
        for tap in range(64):
            for pol in (0, 1):
                a, b, _ = await edge(tap)
                if a < b < 72:
                    n_in[pol].append(b - a)
        # A line shorter than one clock would never show an edge twice: a clock is then
        # at least 71 taps, more than any corner of this process gives at 60 MHz.
        # short_line says that this happened (a slower clock, or another process).
        self.short_line = getattr(self, "short_line", {})
        self.short_line[e] = [not n_in[p] for p in (0, 1)]
        in_fall, in_rise = (sum(n_in[p]) / len(n_in[p]) if n_in[p] else 72.0 for p in (0, 1))
        await self.set_cal(e, 64, 64, in_rise, in_fall)

        # Output line: slope of arrival time against tap number.
        res = []
        for pol in (0, 1):
            pts = []
            for tap in taps:
                lag = {}
                for q in (0, 1):
                    lag[q] = (await edge(tap))[2]
                pts.append((tap, lag[pol]))
            mx, my = (sum(v) / len(pts) for v in zip(*pts))
            slope = sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)
            # the requested time itself moved by tap/64
            res.append((1 / (slope + 1 / 64), my - slope * mx))
        (out_fall, lag_fall), (out_rise, lag_rise) = res
        self.trim = trim
        await self.set_cal(e, out_rise, out_fall, in_rise, in_fall)
        await self.stop(e)
        return (out_rise, out_fall, in_rise, in_fall), (lag_rise, lag_fall)
