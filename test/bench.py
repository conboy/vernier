"""Shared test bench: clock, reset, host SPI link, pad helpers."""
import os
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Lock, ClockCycles, Timer, Edge, First, FallingEdge, RisingEdge
from cocotb.utils import get_sim_time
from vernier.asm import assemble
from vernier.host import Vernier

GL = os.environ.get("GATES") == "yes"
CORNER = os.environ.get("CORNER") or "typ"
TAP = {"typ": (0.415, 0.430), "slow": (0.63, 0.66), "fast": (0.30, 0.31)}[CORNER]
TAPS = TAP * 2                      # output lines, rising and falling edge; input lines
if os.environ.get("VN_SDF_TAP"):    # gate level with the layout's delays: what its lines have
    TAPS = tuple(map(float, os.environ["VN_SDF_TAP"].split()))
    TAP = max(TAPS[::2]), max(TAPS[1::2])
# With the layout's delays, the way from the output line to a pad takes rising edges a little longer or
# shorter than falling ones.  It is a constant per engine and pad, not a limit of the resolution, and
# `trim` in host.py can even it out.  These are the worst of the 28 engine-pad pairs in ns, from static
# timing of the final layout (scripts/line_linearity.py); the RTL model has none.
SKEW = {"typ": 0.33, "slow": 0.52, "fast": 0.24}[CORNER] if os.environ.get("VN_SDF_TAP") else 0.0
CLK_PS = 16666
CLK = CLK_PS / 1000
NE = 2                              # engines
FW = os.path.join(os.path.dirname(__file__), "..", "fw")


SHADOW = {"ui": 0x5F, "lvl": 0xFF, "oe": 0}


def release_pads(dut):
    SHADOW.update(lvl=0xFF, oe=0)
    dut.ext_lvl.value, dut.ext_oe.value = 0xFF, 0


def now():
    return get_sim_time("ps") / 1000


def fw(name, **kw):
    return assemble(open(os.path.join(FW, name + ".vs")).read(), **kw)


class SimLink:
    """SPI mode 0 master on ui[5:7] / uo[7]."""
    def __init__(self, dut, half_ns=50):
        self.dut, self.half = dut, round(half_ns * 1000)
        self.ui, self.lock = dut.ui_in, Lock()

    def _set(self, **kw):
        v = SHADOW["ui"]
        for k, b in kw.items():
            n = {"sck": 5, "cs": 6, "mosi": 7}[k]
            v = v & ~(1 << n) | b << n
        SHADOW["ui"] = v
        self.ui.value = v

    async def xfer(self, data):
        async with self.lock:
            return await self._xfer(data)

    async def _xfer(self, data):
        out = bytearray()
        self._set(sck=0, cs=0)
        await Timer(self.half, "ps")
        for byte in data:
            r = 0
            for i in range(7, -1, -1):
                self._set(sck=0, mosi=byte >> i & 1)
                await Timer(self.half, "ps")
                r = r << 1 | (1 if str(self.dut.uo.value[7]) == "1" else 0)
                self._set(sck=1)
                await Timer(self.half, "ps")
            out.append(r)
        self._set(sck=0)
        await Timer(self.half, "ps")
        self._set(cs=1)
        await Timer(self.half * 2, "ps")
        return bytes(out)


async def setup(dut, spi_half=50, cal=True, phase=0):
    """Reset the chip; the clock has an arbitrary phase against everything else."""
    dut.ena.value = 1
    SHADOW["ui"] = 0x5F             # CS high, SCK low, ui[4:0] idle high
    dut.ui_in.value = 0x5F
    release_pads(dut)
    dut.pull_low.value = 0
    dut.rst_n.value = 0
    if phase:
        await Timer(phase, "ps")
    cocotb.start_soon(Clock(dut.clk, CLK_PS, "ps").start())
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)
    v = Vernier(SimLink(dut, spi_half))
    if cal:
        # what calibrate() would find; test_subclock checks the real procedure
        for e in range(NE):
            await v.set_cal(e, *(CLK / t for t in TAPS))
    return v


async def on_time(v):
    """No engine that ran has missed a deadline."""
    for e in range(NE):
        s = await v.status(e)
        assert not s.late and not s.overflow, (e, s)


class Pad:
    """One bidirectional pad, seen from outside. Open drain or driven."""
    def __init__(self, dut, n):
        self.dut, self.n = dut, n

    def drive(self, b):
        # shadow copies: cocotb applies writes later, so reading back would lose updates
        m, sh = 1 << self.n, SHADOW
        if b is not None:
            sh["lvl"] = sh["lvl"] | m if b else sh["lvl"] & ~m
            self.dut.ext_lvl.value = sh["lvl"]
        sh["oe"] = sh["oe"] & ~m if b is None else sh["oe"] | m
        self.dut.ext_oe.value = sh["oe"]

    def pull(self, b):                  # open drain
        self.drive(None if b else 0)

    @property
    def v(self):
        return 0 if str(self.dut.pad.value[self.n]) == "0" else 1


class Uo:
    def __init__(self, dut, n):
        self.dut, self.n = dut, n

    @property
    def v(self):
        return 1 if str(self.dut.uo.value[self.n]) == "1" else 0


class Ui:
    def __init__(self, dut, n):
        self.dut, self.n = dut, n

    def drive(self, b):
        SHADOW["ui"] = SHADOW["ui"] & ~(1 << self.n) | b << self.n
        self.dut.ui_in.value = SHADOW["ui"]


async def change(dut, bus="pad"):
    await Edge(getattr(dut, bus))


async def until(dut, pin, level, timeout_ns=None, bus="pad"):
    """Wait for a level on a pin; returns the time, or None on timeout."""
    end = None if timeout_ns is None else now() + timeout_ns
    while pin.v != level:
        t = [Edge(getattr(dut, bus))]
        if end is not None:
            left = end - now()
            if left <= 0:
                return None
            t.append(Timer(round(left * 1000) + 1, "ps"))
        await First(*t)
    return now()
