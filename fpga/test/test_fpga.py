"""The whole FPGA top level in simulation, with the scan chain as OpenOCD and the Zynq present it."""
import random, sys, os
import cocotb
from cocotb.triggers import Timer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from link import JtagLink
from vernier.host import Vernier
from vernier.asm import assemble
from hw_test import Analyser

HALF = 100


class SimJtag(JtagLink):
    """drscan as a coroutine: DAP bypass bit nearest TDO, TDO registered on falling TCK."""
    def __init__(self, dut):
        self.b, self.scans, self.last = dut.u_bs, 0, 0

    async def tick(self, tdi=0):
        b = self.b
        b.TDI.value = tdi
        await Timer(HALF, "ns"); b.TCK.value = 1
        await Timer(HALF, "ns"); b.TCK.value = 0
        await Timer(1, "ns")

    async def drscan(self, total, v):
        b = self.b
        b.SEL.value = 1
        await self.tick()
        b.CAPTURE.value = 1; await self.tick(); b.CAPTURE.value = 0
        b.SHIFT.value = 1
        out, dap, self.undef = [], 0, []
        for i in range(total + 1):              # the DAP's bit is appended first by OpenOCD
            t = str(self.b.TDO.value)
            tdo = int(t) if t in '01' else 0
            if t not in '01':
                self.undef.append(i)
            out.append(dap); dap = tdo
            await self.tick(0 if i == 0 else v >> i - 1 & 1)
        b.SHIFT.value = 0
        for _ in range(3): await self.tick()
        return sum(x << i for i, x in enumerate(out[1:]))

    async def ascan(self, header, payload=0, n=0):
        from link import frame
        total, v = frame(header, payload, n)
        x = await self.drscan(total, v)
        bits = f"{x:0{total}b}"[::-1]
        return int(bits[self.skew + 17:self.skew + 17 + n], 2) if n else 0

    async def xfer(self, data):
        n = 8 * len(data)
        r = (await self.ascan(n, int.from_bytes(data, "big"), n)).to_bytes(len(data), "big")
        if data[0] < 0x80:                      # a read: everything after its header must be defined
            first = self.skew + 17
            assert not [i for i in self.undef if first + 32 <= i < first + n], "undefined read data"
        return r


@cocotb.test()
async def through_jtag(dut):
    await Timer(1, "us")
    l = SimJtag(dut)
    await l.ascan(0x8000)
    await l.ascan(0x8001)
    a = await l.ascan(0xFFFF, 0, 64)
    dut._log.info(f"status {a:016x}")
    for s in (0, 1, 2):
        l.skew = s
        dut._log.info(f"skew {s}: id {(await l.xfer(bytes(8))).hex()}")
    l.skew = JtagLink.skew
    v = Vernier(l)
    assert await v.read(0) == 0x56524E32
    a = await l.ascan(0xFFFF, 0, 64)
    assert a >> 56 == 0xA5 and a >> 48 & 1
    w = [random.getrandbits(32) for _ in range(20)]
    await v.write(0x2000 + 100, *w)
    r = await v.read(0x2000 + 100, 20)
    assert r == w, [f"{i}:{a:08x}/{b:08x}" for i, (a, b) in enumerate(zip(r, w)) if a != b]
    fwd = os.path.join(os.path.dirname(__file__), "../../fw/")
    f = lambda n, **k: assemble(open(fwd + n + ".vs").read(), **k)
    await v.load(0, f("uart_tx", BIT=43.21)); await v.load(1, f("uart_rx", BIT=43.21, pins={"uio1": "uio0"}))
    await v.start(1, 0)
    d = [0x55, 0xA7, 0, 0xFF, 0x31, 0x80, 1]
    got = []
    for i in range(0, 7, 2):
        await v.send(0, *d[i:i + 2]); got += await v.recv(1, len(d[i:i + 2]))
    assert got == d, got

    # the logic analyser, at full resolution and with 2^3 clocks per step; pads uo0-4 looped back to ui0-4
    class Link:
        board = 8
        xfer = staticmethod(l.xfer)
        def control(self, c): self.c = c
    link = Link()

    async def xfer(data, plain=l.xfer):
        await l.ascan(0x8000 | link.c)
        return await plain(data)
    link.c, link.xfer = 1 | 8, xfer
    v = Vernier(link)
    await v.stop(0, 1)
    prog = """
        .pin o0 = uo0
        .pin o1 = uio3
        .pin i0 = ui0
        ldi c, 9
        sync +20
        at +0 oe0=1 oe1=1
        at +40 o0=0
    a:  at +40 o0=1
        wait i0 high
        at +0 o1=0
        at +40 o0=0
        wait i0 low
        at +0 o1=1 loop a
        halt
    """
    for slow in (0, 3):
        a = Analyser(link)
        await a.start(slow)
        await v.load(0, assemble(prog))
        await v.start(0)
        await Timer(20, "us")
        ev = await a.events()
        up = [t for (t, s), (_, r) in zip(ev[1:], ev) if s & ~r & 1 << 3]
        dut._log.info(f"analyser, 2^{slow} clocks per step: {len(ev)} changes, uio3 rises at {up}")
        assert len(up) == 10 and all(abs(b - a - 80) <= 1 << slow for a, b in zip(up, up[1:])), up
