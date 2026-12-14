"""Checks of the sub-clock claims: calibration, edge placement, timestamps, sampling.

Every test prints the numbers it found; docs/verification.md quotes them.  The
engine never sees the tap delays of the simulation: it only gets what
calibrate() measured through the host port."""
import random
from bench import *
from cocotb.triggers import with_timeout

TAP_WORST = max(TAP)                # ns, the resolution of the line in this corner
TONE = """
.pin o0 = uio0
.def P = 10.5
    ctl {FINE}
    ldi p0, P
    at +0 oe0=1
    sync +8
loop:
    at +p0 o0=0
    at +p0 o0=1
    jmp loop
"""


def spread(ts, period):
    """Peak-to-peak deviation from a perfectly even train of the given period."""
    d = [t - i * period for i, t in enumerate(ts)]
    return max(d) - min(d)


async def edges(dut, n, count):
    pad, out, last = Pad(dut, n), [], None
    last = pad.v
    while len(out) < count:
        await Edge(dut.pad)
        if pad.v != last:
            last = pad.v
            out.append((now(), last))
    return out


@cocotb.test()
async def calibrate(dut):
    """The chip measures its own delay lines against the clock, then its own pads."""
    v = await setup(dut, cal=False)
    (orise, ofall, irise, ifall), lag = await v.calibrate(0, fw("cal"))
    want = [CLK / t for t in TAP]
    dut._log.info(f"RESULT {CORNER}: taps/clock out {orise:.2f}/{ofall:.2f} in {irise:.2f}/{ifall:.2f}"
                  f" (simulated {want[0]:.2f}/{want[1]:.2f})")
    for got, w in ((orise, want[0]), (ofall, want[1]), (irise, want[0]), (ifall, want[1])):
        assert abs(got - w) < 0.02 * w + 0.3, (got, w)
    # the same loop, closed outside the chip: the difference is the pad round trip
    _, lag2 = await v.calibrate(0, fw("cal", VIA=1))
    rtt = [(b - a) * CLK for a, b in zip(lag, lag2)]
    dut._log.info(f"RESULT {CORNER}: pad round trip {rtt[0]:.2f}/{rtt[1]:.2f} ns (simulated 7.00)")
    # two averaged stamps, each good to half a tap out, half a tap in and 1/64 clock of rounding
    assert all(abs(r - 7.0) < 2 * (TAP_WORST + CLK / 64) for r in rtt), rtt


@cocotb.test()
async def edge_placement(dut):
    """A period that is no multiple of the clock: even to a tap, not to a clock."""
    v = await setup(dut)
    for cyc in (10.629, 8.6806, 5.03125):           # 5.6448 Mcell/s, 6.912 M, and a short one
        res = {}
        for fine in ("fineout", "w8"):
            await v.load(0, assemble(TONE.replace("{FINE}", fine), P=cyc))
            await v.start(0)
            e = (await edges(dut, 0, 403))[3:]
            assert not (await v.status(0)).late
            await v.stop(0)
            q = round(cyc * 64) / 64 * CLK
            res[fine] = spread([t for t, _ in e], q)
        dut._log.info(f"RESULT {CORNER}: period {cyc} clk: jitter p-p fine {res['fineout']:.2f} ns, "
                      f"clock grid {res['w8']:.2f} ns")
        assert res["fineout"] < 2.2 * TAP_WORST
        assert res["w8"] > 0.9 * CLK * (1 - 1 / 32)


@cocotb.test()
async def timestamps(dut):
    """Random asynchronous edges, stamped to about a tap."""
    v = await setup(dut, phase=3210)
    random.seed(7)
    await v.load(1, fw("stamp"))
    await v.start(1)
    sent, got, pad = [], [], Pad(dut, 0)
    await Timer(1, "us")
    lvl = 1
    for _ in range(60):
        for _ in range(4):
            await Timer(random.randrange(120000, 900000), "ps")
            lvl ^= 1
            pad.drive(lvl)
            sent.append(now())
        got += await v.recv(1, 4)
    pad.drive(None)
    d = []
    for (a, b), (ga, gb) in zip(zip(sent, sent[1:]), zip(got, got[1:])):
        d.append(((gb - ga) & 0xFFFFFF) / 64 * CLK - (b - a))
    rms = (sum(x * x for x in d) / len(d)) ** .5
    dut._log.info(f"RESULT {CORNER}: {len(d)} intervals, error max {max(map(abs, d)):.2f} ns, rms {rms:.2f} ns")
    assert max(map(abs, d)) < 2.3 * TAP_WORST


@cocotb.test()
async def sampling(dut):
    """`in` at any 1/64 of a cycle: find where a pulse starts and ends."""
    v = await setup(dut)
    src = """
.pin o0 = uio0
.pin i0 = uio0
.def D = 0
    ctl fineout finein w8 msb
    ldi p0, D
    at +0 oe0=1
    sync +8
    at +0 o0=0
    at +p0 in
    push isr
    halt
"""
    seen = []
    for k in range(128, 448, 4):
        await v.load(2, assemble(src, D=k / 64))
        await v.start(2)
        seen.append((k, (await v.recv(2, 1))[0] & 1))
        await v.stop(2)
        await Timer(100, "ns")
    flips = [k for (k, a), (_, b) in zip(seen, seen[1:]) if a != b]
    assert len(flips) == 1, seen
    dut._log.info(f"RESULT {CORNER}: the pin's own falling edge is sampled {(flips[0] + 2) / 64 * CLK:.2f} ns after its deadline")
