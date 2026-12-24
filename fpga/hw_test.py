#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Vernier on the FPGA board: python3 hw_test.py [name ...]   (OpenOCD must be running, see README.md)

The pads are a wired-AND bus inside the FPGA, so the partner of a protocol is always the
other engine.  Nothing here is simulated: every number comes from the hardware."""
import asyncio
import os
import random
import re
import sys
import time
import traceback
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../sw"), os.path.join(HERE, "../test")]
from link import JtagLink
from vernier.asm import assemble
from vernier.host import Vernier, WORDS
from vernier.wave import write_vcd, sigrok, available

CLK = 1e3 / 60                                  # ns
SEED, COUNT = int(os.environ.get("SEED", 1)), int(os.environ.get("COUNT", 200))
FW = lambda n: open(os.path.join(HERE, "../fw", n + ".vs")).read()
fw = lambda n, **k: assemble(FW(n), **k)
TESTS, CAL = [], {}
UART_MIN = 16.0                                 # clocks per bit, measured by uart_limit

# Engine as logic analyser: stamps every edge of uio0 into data memory, 9 cycles per edge.
CAPTURE = """
.def N = 496
.pin i0 = uio0
    ctl finein
    ldi x, 64
    ldi y, 64 + 4 * N
loop:
    wait i0 edge stamp
    mov isr, t
    st word inc
    jmp !xy loop
    push x
    halt
"""


def test(f):
    TESTS.append(f)
    return f


def note(s):
    print("      ", s)


async def reset(link, cal=True, board=0):
    """A fresh chip; board=2 connects uio4-7 to the motion sensor."""
    link.control(0)
    link.control(1 | board)
    link.board = board
    v = Vernier(link)
    assert await v.read(0) == 0x56524E32
    if cal:
        if not CAL:
            await calibration(v)
        for e in CAL:
            await v.set_cal(e, *CAL[e])
    return v


async def calibration(v):
    for e in range(2):
        CAL[e], lag = await v.calibrate(e, fw("cal"))
        o, f, i, j = CAL[e]
        note(f"engine {e}: taps per clock out {o:.2f}/{f:.2f} (rise/fall), in {i:.2f}/{j:.2f}, "
             f"one tap = {CLK / o:.2f} ns, loop delay {lag[0]:.2f}/{lag[1]:.2f} clocks, short line {v.short_line[e]}")


class Analyser:
    """fpga/logic_an.v: every change of the pads, seen from outside the chip."""
    def __init__(self, link):
        self.link, self.port = link, Vernier(link)

    async def _to(self, port, f, *a):
        self.link.control(1 | self.link.board | port)
        r = await f(*a)
        self.link.control(1 | self.link.board)
        return r

    async def start(self, slow=0):
        """Begin a record, 2^slow clocks per step.  16384 changes, or idle stretches of 65535 steps, fit."""
        self.step = 1 << slow
        await self._to(4, self.port.write, 0x4000, slow)

    async def events(self):
        """[(clock, levels)], from the start or the oldest of 16384 changes on"""
        async def get():
            n, out = await self.port.read(0x4000), []
            for k in range(0, n, 256):
                r = await self.port.read(k, min(256, n - k))
                out += r if isinstance(r, list) else [r]
            return out
        t, ev = 0, []
        for w in await self._to(4, get):
            t += (w >> 16) * self.step
            ev.append((t, w & 0xFFFF))
        return ev

    async def vcd(self, name):
        """Save the record; returns the file's name.  1 ns steps."""
        os.makedirs(os.path.join(HERE, "build"), exist_ok=True)
        path = os.path.join(HERE, "build", name + ".vcd")
        ev = await self.events()
        write_vcd(path, [(round(t * CLK), s) for t, s in ev])
        return path


async def on_time(v):
    for e in range(2):
        s = await v.status(e)
        assert not s.late and not s.overflow, (e, s)


async def capture(v, e, prog, feed, n=496, after=None):
    """Run prog on engine e; the other engine stamps n edges of uio0. Returns stamps in clocks."""
    c = 1 - e
    await v.load(c, assemble(CAPTURE, N=n))
    await v.start(c)
    await v.load(e, prog)
    await v.start(e)
    await feed()
    assert await v.recv(c, 1) == [64 + 4 * n]
    raw = await v.peek(c, 16, n)
    out, base = [0.0], raw[0]
    for a, b in zip(raw, raw[1:]):
        out.append(out[-1] + ((b - a) & 0xFFFFFF) / 64)
    return out


@test
async def host_port(link):
    """ID, both memories in full, FIFOs, clock frequency"""
    v = await reset(link, cal=False)
    r = random.Random(1)
    for rounds in range(4):
        w = [[r.getrandbits(32) for _ in range(WORDS)] for _ in range(2)]
        for e in range(2):
            for k in range(0, WORDS, 256):
                await v.data(e, k, *w[e][k:k + 256])
        for e in range(2):
            got = await v.peek(e, 0, 256) + await v.peek(e, 256, 256)
            assert got == w[e], [(i, hex(a), hex(b)) for i, (a, b) in enumerate(zip(got, w[e])) if a != b][:5]
    _, locked, a = link.status(); t = time.monotonic()
    await asyncio.sleep(2)
    _, locked, b = link.status(); u = time.monotonic()
    f = (b - a) / (u - t) / 1e6
    note(f"4 x {2 * WORDS * 4 // 1024} KB written and read back; clock {f:.3f} MHz, PLL locked {locked}")
    assert locked and abs(f - 60) < .1


@test
async def calibrate(link):
    """The chip measures its own delay lines; repeatable"""
    CAL.clear()
    v = await reset(link)
    first = dict(CAL)
    CAL.clear()
    await calibration(v)
    for e in CAL:
        for a, b in zip(first[e], CAL[e]):
            assert abs(a - b) < .05 * a and 5 < a < 63, (first, CAL)


@test
async def slow_host(link):
    """Calibration with a host that pauses for up to 6 ms between transfers"""
    v = await reset(link)
    r = random.Random(7)

    class Slow:
        async def xfer(self, data):
            if r.random() < .05:
                await asyncio.sleep(r.random() * .006)
            return await link.xfer(data)
    v.link = Slow()
    for e in range(2):
        for k in range(3):
            cal, lag = await v.calibrate(e, fw("cal"))
            for a, b in zip(cal, CAL[e]):
                assert abs(a - b) < .06 * b, (e, k, cal, CAL[e])
            assert all(2 < x < 6 for x in lag), lag


@test
async def uart(link):
    """TX to RX at odd bit rates up to 3.75 Mbit/s, 2 % off, both ways round"""
    v = await reset(link)
    r = random.Random(2)
    for bit, off in ((520.8333, 1), (62.24, 1.02), (43.21, .98), (17.37, 1), (UART_MIN, 1)):
        for tx in (0, 1):
            await v.load(tx, fw("uart_tx", BIT=bit))
            await v.load(1 - tx, fw("uart_rx", BIT=bit * off, pins={"uio1": "uio0"}))
            await v.start(tx)
            await v.start(1 - tx)
            for _ in range(16):
                d = [r.randrange(256) for _ in range(4)]
                await v.send(tx, *d)
                got = await v.recv(1 - tx, 4)
                assert got == d, (bit, off, tx, d, got)
            await on_time(v)
            await v.stop(0, 1)
        note(f"{60 / bit:.3f} Mbit/s, receiver off by {100 * (off - 1):+.0f} %: 128 bytes good")


@test
async def uart_limit(link):
    """The shortest bit at which uart_rx still meets every deadline, wherever in a clock cycle the start edge falls"""
    v = await reset(link)
    r, ok = random.Random(8), {}
    src = open(os.path.join(HERE, "../fw/uart_tx.vs")).read()
    assert src.count("at +6 o0=0") == 1
    for q in range(8 * 4, 20 * 4 + 1):
        ok[q / 4] = True, True, True
        await v.load(1, fw("uart_rx", BIT=q / 4, pins={"uio1": "uio0"}))
        for phase in range(8):
            await v.load(0, assemble(src.replace("at +6 o0=0", f"at +{6 + phase / 8} o0=0"), BIT=q / 4))
            await v.start(0)
            await v.start(1)
            d, got = [r.randrange(256) for _ in range(12)], []
            for i in range(0, 12, 4):
                await v.send(0, *d[i:i + 4])
                try:
                    got += await v.recv(1, 4, tries=30)
                except TimeoutError:
                    break
            st = [await v.status(e) for e in range(2)]
            ok[q / 4] = tuple(a and b for a, b in zip(ok[q / 4], (got == d, not st[0].late, not st[1].late)))
            await v.stop(0, 1)
    clean = min(b for b in ok if all(all(ok[c]) for c in ok if c >= b))
    data = min(b for b in ok if all(ok[c][0] for c in ok if c >= b))
    note(f"no deadline missed from {clean} clocks per bit ({60 / clean:.2f} Mbit/s); data right from {data} ({60 / data:.2f} Mbit/s)")
    assert clean <= UART_MIN


@test
async def spi(link):
    """Controller to target, full duplex, mode 0"""
    v = await reset(link)
    r = random.Random(3)
    for half in (30, 14, 12):
        await v.load(1, fw("spi_target"))
        await v.load(0, fw("spi_controller", HALF=half))
        await v.start(0)
        await v.start(1)
        for _ in range(40):
            a, b = ([r.randrange(256) for _ in range(4)] for _ in range(2))
            await v.send(1, *b)
            await v.send(0, *a[:3], a[3] | 256)
            x, y = await v.recv(0, 4), await v.recv(1, 4)
            assert (x, y) == (b, a), (half, a, b, x, y)
        await on_time(v)
        note(f"SCK {30 / half:.2f} MHz: 160 bytes each way good")


@test
async def i2c(link):
    """Controller to EEPROM target: write, random read, wrong address"""
    v = await reset(link)
    r = random.Random(4)
    W, R = (lambda b, f=0: b << 8 | 0x80 | f), (lambda nack, f=0: 0xFF00 | nack << 7 | f)
    for khz in (100, 400, 1000):
        await v.load(1, fw("i2c_target"))
        await v.load(0, fw("i2c_controller", SCL_HZ=khz * 1e3))
        await v.data(1, 256, *[0] * 64)
        await v.start(1)
        await v.start(0)

        async def go(*w):
            out = []
            for i in range(0, len(w), 4):
                await v.send(0, *w[i:i + 4])
                out += await v.recv(0, len(w[i:i + 4]))
            return out
        for _ in range(20):
            a, d = r.randrange(0, 252), [r.randrange(256) for _ in range(4)]
            o = await go(W(0xA0, 1), W(a), *[W(x) for x in d[:3]], W(d[3], 2))
            assert not any(x & 1 for x in o), (khz, "nack", o)
            o = await go(W(0xA0, 1), W(a), W(0xA1, 1), R(0), R(0), R(0), R(1, 2))
            assert [x >> 1 for x in o[3:]] == d, (khz, a, d, o)
        o = await go(W(0x42, 3))
        assert o[0] & 1, "a wrong address must not be acknowledged"
        await on_time(v)
        note(f"{khz} kHz: 20 random writes read back, wrong address refused")


@test
async def ps2(link):
    """Device to host"""
    v = await reset(link)
    par = lambda b: b << 1 | (1 - bin(b).count("1") % 2) << 9 | 1 << 10
    await v.load(0, fw("ps2_device"))
    await v.load(1, fw("ps2_host"))
    await v.start(1)
    await v.start(0)
    for d in ((0x1C, 0xF0), (0xE0, 0x75), (0x00, 0xFF)):
        await v.send(0, *map(par, d))
        assert [x >> 5 for x in await v.recv(1, 2)] == [par(b) for b in d]
    await on_time(v)


@test
async def can(link):
    """One node on two engines: stuffing, arbitration logic, CRC; nobody else, so no acknowledge"""
    from models import can_bits
    v = await reset(link)
    r = random.Random(5)
    await v.load(0, fw("can_tx", pins={"i0": "uio0"}))
    await v.load(1, fw("can_rx", pins={"i0": "uio0"}))
    await v.start(0, 1)
    frames = [(0x000, bytes(8)), (0x7FF, b"\xff" * 8), (0x555, b"")]
    frames += [(r.randrange(2048), r.randbytes(r.randrange(9))) for _ in range(40)]
    for ident, data in frames:
        b = can_bits(ident, data)
        n = len(b) - 1
        b += [0] * (-len(b) % 32)
        await v.data(0, 128, *[int("".join(map(str, b[i:i + 32])), 2) for i in range(0, len(b), 32)])
        await v.send(0, 512 << 8 | n)
        h = (await v.recv(1))[0]
        w = await v.recv(1, (len(data) + 3) // 4) if data else []
        raw = b"".join(x.to_bytes(4, "big") for x in w[:len(data) // 4])
        if len(data) % 4:
            raw += (w[-1] & (1 << 8 * (len(data) % 4)) - 1).to_bytes(len(data) % 4, "big")
        assert (h >> 7 & 0x7FF, h & 15, raw) == (ident, len(data), data), (ident, data, hex(h), raw)
        assert await v.recv(1) == [1], "CRC good at the receiver"
        assert await v.recv(0) == [2], "sent, not acknowledged"
    await on_time(v)
    note(f"{len(frames)} frames at 500 kbit/s")


@test
async def ethernet(link):
    """10BASE-T transmitter into the receiver. The carrier detector needs a third engine, so the
    receiver here is told the frame's length instead (one line of eth_rx.vs differs)."""
    from vernier.eth import send, rx_frame, tx_words
    v = await reset(link)
    r = random.Random(6)
    src = FW("eth_rx").replace("jmp f1 end", "jmp xy end").replace("ldi x, BUF", "ldi x, BUF\n    ldi y, STOP")
    src = ".def STOP = 0\n" + src
    await v.load(0, fw("eth_tx"))
    await v.start(0)
    for n in [60, 61, 62, 63, 64, 200, 700, 900] + [r.randrange(60, 900) for _ in range(12)]:
        f = r.randbytes(n)
        bits = (n + 4) * 8
        await v.load(1, assemble(src, STOP=256 + 4 * ((bits + 31) // 32), pins={"uio2": "uio0"}))
        await v.set_flags(off=2)
        await v.start(1)
        await send(v, 0, f)
        end = (await v.recv(1))[0]
        w = await v.peek(1, 64, end // 4 - 64)
        assert rx_frame(w) == f, (n, end, hex(w[0]), f[:8].hex())
        s = await v.status(1)
        assert not s.late, s
        await v.stop(1)
    assert not (await v.status(0)).late
    note("20 frames of 60 to 900 bytes at 10 Mbit/s, FCS good")


@test
async def ws2812(link):
    """Pulse widths of a pixel string, measured by the other engine"""
    v = await reset(link)
    px = [0x10FF03, 0x800001, 0x5A5A5A, 0xFFFFFF, 0, 0x123456, 0xC0FFEE, 0x0F0F0F]
    e = await capture(v, 0, fw("ws2812", pins={"uio6": "uio0"}), lambda: v.send(0, *[p << 8 for p in px]), 24 * 8 * 2)
    hi = [(b - a) * CLK for a, b in zip(e[0::2], e[1::2])]
    got = [int("".join("1" if h > 600 else "0" for h in hi[i:i + 24]), 2) for i in range(0, len(hi), 24)]
    if len(e) % 2 == 0 and got != px:           # the first stamp may be the line going low at start
        hi = [(b - a) * CLK for a, b in zip(e[1::2], e[2::2])]
        got = [int("".join("1" if h > 600 else "0" for h in hi[i:i + 24]), 2) for i in range(0, len(hi) // 24 * 24, 24)]
        assert got == px[:len(got)] and len(got) >= 7, (list(map(hex, got)))
    z, o = [h for h in hi if h < 600], [h for h in hi if h >= 600]
    note(f"0: {min(z):.1f}-{max(z):.1f} ns high, 1: {min(o):.1f}-{max(o):.1f} ns high (wanted 400 and 800)")
    assert max(abs(h - 400) for h in z) < 5 and max(abs(h - 800) for h in o) < 5


class SensorI2c:
    """The board's LSM9DS1 as an I2C target: SCL uio4, SDA uio5."""
    A, M = 0x6B, 0x1E                           # accelerometer and gyroscope, magnetometer

    def __init__(self, v, hz):
        self.v, self.hz = v, hz

    async def start(self):
        await self.v.load(0, fw("i2c_controller", SCL_HZ=self.hz, pins={"uio4": "uio5", "uio5": "uio4"}))
        await self.v.start(0)

    async def bus(self, *w):
        out = []
        for i in range(0, len(w), 4):
            await self.v.send(0, *w[i:i + 4])
            out += await self.v.recv(0, len(w[i:i + 4]))
        return out

    async def read(self, dev, reg, n=1):
        reg |= 0x80 if dev == self.M and n > 1 else 0       # the magnetometer needs a bit to step on
        o = await self.bus(dev << 9 | 0x81, reg << 8 | 0x80, dev << 9 | 0x181,
                           *[0xFF00] * (n - 1), 0xFF82)
        assert not any(x & 1 for x in o[:3]), ("not acknowledged", o)
        return bytes(x >> 1 for x in o[3:])

    async def write(self, dev, reg, val):
        o = await self.bus(dev << 9 | 0x81, reg << 8 | 0x80, val << 8 | 0x82)
        assert not any(x & 1 for x in o), ("not acknowledged", o)


class SensorSpi:
    """The same part over four wires, SPI mode 3: SCK uio4, MOSI uio5, CS uio6 or uio7, MISO ui0 or ui1."""
    A, M = 0, 1

    def __init__(self, v, half):
        self.v, self.half, self.dev = v, half, None

    async def start(self):
        pass

    async def select(self, dev):
        if dev != self.dev:                     # two chip selects: two pin maps for one program
            self.dev = dev
            await self.v.load(0, fw("spi_controller", CPOL=1, CPHA=1, HALF=self.half,
                                    pins={"uio0": "uio5", "uio1": "uio4", "uio2": f"uio{6 + dev}", "uio3": f"ui{dev}"}))
            await self.v.start(0)

    async def bus(self, *b):
        out = []
        w = [*b[:-1], b[-1] | 256]
        for i in range(0, len(w), 4):
            await self.v.send(0, *w[i:i + 4])
            out += await self.v.recv(0, len(w[i:i + 4]))
        return bytes(out)

    async def read(self, dev, reg, n=1):
        await self.select(dev)
        return (await self.bus(0x80 | (0x40 if dev and n > 1 else 0) | reg, *bytes(n)))[1:]

    async def write(self, dev, reg, val):
        await self.select(dev)
        await self.bus(reg, val)


async def motion(s, n=20):
    """Switch the sensor on, read n samples, switch it off.  Returns g, gauss, degrees C (means)."""
    le = lambda b: [int.from_bytes(b[i:i + 2], "little", signed=True) for i in range(0, len(b), 2)]
    assert await s.read(s.A, 0x0F) == b"\x68" and await s.read(s.M, 0x0F) == b"\x3d", "WHO_AM_I"
    await s.write(s.A, 0x10, 0x60)              # gyroscope and accelerometer, 119 samples a second
    await s.write(s.A, 0x20, 0x60)
    await s.write(s.M, 0x22, 0x00)              # magnetometer, 10 samples a second
    await asyncio.sleep(.3)
    acc, tmp = [], []
    for _ in range(n):
        while not (await s.read(s.A, 0x27))[0] & 1:
            pass
        acc.append([x * 0.061e-3 for x in le(await s.read(s.A, 0x28, 6))])
        tmp.append(25 + le(await s.read(s.A, 0x15, 2))[0] / 16)
    mag = [x * 0.14e-3 for x in le(await s.read(s.M, 0x28, 6))]
    await s.write(s.A, 0x20, 0)                 # as it was after power-up
    await s.write(s.A, 0x10, 0)
    await s.write(s.M, 0x22, 3)
    a = [sum(c) / n for c in zip(*acc)]
    return a, mag, sum(tmp) / n


async def sensor(link, s, wires):
    a, m, t = await motion(s)
    size = lambda x: sum(c * c for c in x) ** .5
    note(f"{wires}: acceleration {' '.join(f'{x:+.3f}' for x in a)}, together {size(a):.3f} g; "
         f"magnetic field {size(m):.2f} gauss; {t:.1f} degrees C")
    assert .9 < size(a) < 1.1 and .05 < size(m) < 4 and 0 < t < 70, (a, m, t)


@test
async def sensor_i2c(link):
    """A part nobody here designed: the board's LSM9DS1 motion sensor, over I2C"""
    v = await reset(link, board=2)
    for hz in (100e3, 400e3):
        s = SensorI2c(v, hz)
        await s.start()
        await sensor(link, s, f"{hz / 1e3:.0f} kHz")
        await v.stop(0)
    await on_time(v)


@test
async def sensor_spi(link):
    """The same sensor over SPI mode 3, up to its limit of 10 MHz"""
    v = await reset(link, board=2)
    for half in (30, 6, 3):
        await sensor(link, SensorSpi(v, half), f"{30 / half:.0f} MHz")
        await on_time(v)


TONE = """
.pin o0 = uio0
.def P = 10.5
    ctl {FINE}
    ldi p0, P
    at now oe0=1
    sync +8
loop:
    at +p0 o0=0
    at +p0 o0=1
    jmp loop
"""


def residual(e, period):
    d = [t - i * period for i, t in enumerate(e)]
    return (max(d) - min(d)) * CLK


@test
async def edge_placement(link):
    """Tones whose period is no multiple of the clock, delay line on and off"""
    v = await reset(link)

    async def nothing():
        pass
    for p in (12.629, 17.03125, 23.4567):
        res = {}
        for fine in ("fineout", "w8"):
            e = await capture(v, 0, assemble(TONE.replace("{FINE}", fine), P=p), nothing, 496)
            res[fine] = residual(e[4:], round(p * 64) / 64)
            await v.stop(0, 1)
        note(f"period {p} clocks: {res['fineout']:.2f} ns p-p with the delay lines, {res['w8']:.2f} ns on the clock grid")
        assert res["fineout"] < res["w8"] / 3, res


@test
async def lockstep(link):
    """Random programs against the ISA model: pushed words, flags, all of data memory"""
    v = await reset(link)
    src_text = open(os.path.join(HERE, "../test/test_random.py")).read()
    ns = {"random": random}
    exec(src_text[src_text.index("REGS ="):src_text.index("@cocotb.test()")], ns)
    from vernier.model import Model
    n_ins = n_push = halted = 0
    relay = assemble("loop:\n pull block\n push osr\n jmp loop")
    for seed in range(SEED, SEED + COUNT):
        r = random.Random(seed)
        # the start time is unknown here, so absolute times must not reach a result
        src = re.sub(r"^(push|mov \w+,|add \w+,|sub \w+,|and \w+,|or \w+,|xor \w+,) t\b", r"\1 x", ns["program"](r), flags=re.M)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            prog = assemble(src)
        e, tx = seed & 1, [r.getrandbits(32) for _ in range(4)]
        data = [r.getrandbits(32) for _ in range(WORDS - 256)]
        await v.load(1 - e, relay)              # what is pushed to the other engine comes back through it
        await v.write(v._e(1 - e, 2), 0)
        await v.start(1 - e)
        await v.load(e, prog)
        await v.write(v._e(e, 2), 0)
        await v.write(v._e(e, 3), *tx)
        for k in range(0, len(data), 256):
            await v.data(e, 256 + k, *data[k:k + 256])
        await v.start(e)
        m = Model((prog.words + [0] * 256)[:256] + data, 1000, tx)
        m.execute(1000 + 50_000_000)            # some loops run for many milliseconds
        await asyncio.sleep((m.now - 1000) * CLK * 1e-9 + .0005)
        s = await v.status(e)
        assert s.halted == m.halted, (seed, s, m.halted)
        # nobody read while it ran: each queue keeps the first four
        want = [[w for p, w in m.rx if p == q] for q in (0, 1)]
        for q, n in ((0, s.rx), (1, (await v.status(1 - e)).rx)):
            got = await v.recv(e ^ q, n) if n else []
            assert got == want[q][:4], (f"seed {seed}: pushed {[hex(x) for x in got]}{' to the other engine' * q}, "
                                        f"model {[hex(x) for x in want[q]]}\n{src}")
            n_push += len(got)
        assert s.overflow == (len(want[0]) > 4), (seed, s, len(want[0]))
        if m.halted:
            assert s.late == m.late, (seed, s, m.late)
            halted += 1
        mem = await v.peek(e, 256, WORDS - 256)
        bad = [(k + 256, hex(a), hex(b)) for k, (a, b) in enumerate(zip(m.mem[256:], mem)) if a != b]
        assert not bad, f"seed {seed}: memory (word, model, chip) {bad[:5]}\n{src}"
        n_ins += len(prog.words)
        await v.stop(e, 1 - e)
    note(f"{COUNT} programs ({halted} ran to a halt), {n_ins} instructions, {n_push} pushed words, "
         f"{COUNT * (WORDS - 256) * 4 // 1024} KB of memory: identical")


async def main():
    link = JtagLink()
    link.connect()
    want = sys.argv[1:]
    bad = 0
    for f in TESTS:
        if want and f.__name__ not in want:
            continue
        t, n = time.time(), link.scans
        print(f"  {f.__name__}: {' '.join(f.__doc__.split())}")
        try:
            await asyncio.wait_for(f(link), 3000)
            r = "PASS"
        except Exception as x:
            traceback.print_exc(limit=-2)
            r, bad = f"FAIL {type(x).__name__}: {str(x)[:1500]}", bad + 1
        print(f"  {r}  ({time.time() - t:.1f} s, {link.scans - n} scans)")
    print("ALL PASSED" if not bad else f"{bad} FAILED")
    return bad

if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
