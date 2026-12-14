# SPDX-License-Identifier: Apache-2.0
"""Host side of Vernier, independent of how the SPI bytes travel.

`link` needs one coroutine: await link.xfer(bytes_out) -> bytes_in, one chip
select per call.  The test bench drives it from cocotb; sw/rp2350_link.py
does the same on the demo board."""

ENG, MEM = 0x10, 0x2000
ID, RUN, NOW, FLAGS, PINS, SCOPE = 0, 1, 2, 3, 4, 5
OMAP, IMAP, STATUS, FIFO, CAL, RCAL, STAMP, ENTRY, TIME = 0, 1, 2, 3, 4, 5, 6, 8, 9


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
        await self.write(MEM + 512 * e, *prog.words)
        await self.write(self._e(e, OMAP), prog.out_map, prog.in_map, 1)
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
        """Write data memory (word address; programs sit in words 0-255)."""
        await self.write(MEM + 512 * e + word, *values)

    async def set_cal(self, e, out_rise, out_fall, in_rise, in_fall):
        """Taps per clock period, for each line and edge direction."""
        q = lambda v: min(255, round(v * 4))
        await self.write(self._e(e, CAL), q(in_fall) << 24 | q(in_rise) << 16 | q(out_fall) << 8 | q(out_rise))
