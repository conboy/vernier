"""Checks of the sub-clock claims: calibration, edge placement, timestamps, sampling.

Every test prints the numbers it found; docs/verification.md quotes them.  The
engine never sees the tap delays of the simulation: it only gets what
calibrate() measured through the host port."""
import random
from bench import *
from models import flip_flop
from cocotb.triggers import with_timeout

TAP_WORST = max(TAP)                # ns, the resolution of the line in this corner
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
        # the layout's reference is a plain mean of its cell delays, so allow 4 %
        assert abs(got - w) < (0.04 if SKEW else 0.02) * w + 0.3, (got, w)
    # the same loop, closed outside the chip: the difference is the pad round trip
    _, lag2 = await v.calibrate(0, fw("cal", VIA=1))
    rtt = [(b - a) * CLK for a, b in zip(lag, lag2)]
    dut._log.info(f"RESULT {CORNER}: pad round trip {rtt[0]:.2f}/{rtt[1]:.2f} ns (simulated 7.00)")
    # two averaged stamps, each good to half a tap out, half a tap in and 1/64 clock of rounding
    assert all(abs(r - 7.0) < 2 * (TAP_WORST + CLK / 64) + SKEW for r in rtt), rtt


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
        assert res["fineout"] < 2.2 * TAP_WORST + SKEW
        assert res["w8"] > 0.9 * CLK * (1 - 1 / 32) - SKEW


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
    assert max(map(abs, d)) < 2.3 * TAP_WORST + SKEW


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
    at now oe0=1
    sync +8
    at +0 o0=0
    at +p0 in
    push isr
    halt
"""
    seen = []
    for k in range(128, 448, 4):
        await v.load(1, assemble(src, D=k / 64))
        await v.start(1)
        seen.append((k, (await v.recv(1, 1))[0] & 1))
        await v.stop(1)
        await Timer(100, "ns")
    flips = [k for (k, a), (_, b) in zip(seen, seen[1:]) if a != b]
    assert len(flips) == 1, seen
    dut._log.info(f"RESULT {CORNER}: the pin's own falling edge is sampled {(flips[0] + 2) / 64 * CLK:.2f} ns after its deadline")


@cocotb.test(timeout_time=6, timeout_unit="ms")
async def spdif(dut):
    """44.1 kHz S/PDIF from a 60 MHz clock that has no business making it."""
    from vernier.spdif import cells, PRE
    v = await setup(dut, 34)
    cell = 1e9 / (44100 * 128)
    await v.load(0, fw("spdif_tx"))
    rnd = random.Random(3)
    audio = [(rnd.getrandbits(24), rnd.getrandbits(24)) for _ in range(24)]
    w = cells(audio)
    await v.write(v._e(0, 3), *w[:4])
    ts = []

    async def listen():
        last = 1
        while True:
            await Edge(dut.pad)
            b = Pad(dut, 0).v
            if b != last:
                last = b
                ts.append(now())
    cocotb.start_soon(listen())
    await v.start(0)
    k = 4
    while k < len(w):
        if 4 - (await v.status(0)).tx >= 2:
            await v.write(v._e(0, 3), *w[k:k + 2])
            k += 2
    assert not (await v.status(0)).late
    await Timer(4 * 32 * cell * 1.02, "ns", round_mode="round")
    # decode: edges to cells, cells to subframes
    cell *= 1 - 40e-6                         # 16.666 ns instead of 1/60 MHz in the simulation
    pos = [round((t - ts[0]) / cell) for t in ts]
    err = [t - ts[0] - p * cell for t, p in zip(ts, pos)]
    slope = (err[-1] - err[0]) / pos[-1]
    err = [e - slope * p for e, p in zip(err, pos)]
    dut._log.info(f"RESULT {CORNER}: S/PDIF cell {cell:.2f} ns, jitter p-p {max(err) - min(err):.2f} ns, "
                  f"rate error {slope / cell * 1e6:+.0f} ppm (AES3 allows 4.1 ns, 50 ppm)")
    assert max(err) - min(err) < 2.5 * TAP_WORST + CLK / 64 + SKEW     # the cadence moves by 1/64 clock
    assert abs(slope / cell) < 25e-6
    on = set(pos)
    exp = [1 - (x >> i & 1) for x in w for i in range(32)]
    bad = [i for i in range(len(exp)) if exp[i] != int(i in on)]
    assert not bad, ("".join(map(str, exp[:70])), "".join(str(int(i in on)) for i in range(70)))
    e = [int(i in on) for i in range(len(exp))]
    got = []
    for s in range(0, 48 * 64, 64):
        b = [e[s + 9 + 2 * i] for i in range(28)]
        assert all(e[s + 8 + 2 * i] for i in range(28)) and sum(b) % 2 == 0
        got.append(sum(x << i for i, x in enumerate(b[:24])))
    assert got == [x for lr in audio for x in lr]


@cocotb.test(timeout_time=40, timeout_unit="ms")
async def shmoo(dut):
    """Setup, hold and clock-to-output of a part on the pads, with the chip as the instrument."""
    v = await setup(dut, 34, cal=False)
    cal, _ = await v.calibrate(0, fw("cal"))
    await v.set_cal(1, *cal)                    # same silicon, same numbers
    ts, th, tco = 3.4, 1.3, 6.2
    cocotb.start_soon(flip_flop(dut, Pad(dut, 0), Pad(dut, 1), Pad(dut, 2), ts, th, tco))
    sgn = lambda x: ((x + (1 << 23) & 0xFFFFFF) - (1 << 23)) / 64 * CLK
    res, co = {}, []
    await v.load(1, fw("margin_clk"))

    async def shot(d_at, c_at):
        """One D edge and one CLK edge; returns Q and the stamps of engines 0 and 1."""
        await v.send(0, d_at)
        await v.send(1, c_at)
        await v.set_flags(on=8)
        q = (await v.recv(1))[0] & 1
        st = [await v.read(v._e(e, 6)) for e in range(2)]
        await v.set_flags(off=8)
        return q, st
    # setup and hold: engine 0's input line watches D, engine 1's watches CLK
    for hold in (0, 1):
        await v.load(0, fw("margin_d", HOLD=hold))
        await v.start(0, 1)
        shots = []
        for f in range(-16, 33):                # CLK after D, or D after CLK, in 1/64 clock
            q, (d, c) = await shot(*((32, 32 + f) if not hold else (32 + f, 32)))
            shots.append((q, sgn(c - d if not hold else d - c)))
        res[hold] = min(g for q, g in shots if q), max(g for q, g in shots if not q)
        await v.stop(0, 1)
    # clock to output: engine 0's input line watches Q instead, with setup to spare
    await v.load(0, fw("margin_d", HOLD=0, pins={"i0": "uio2"}))
    await v.start(0, 1)
    for _ in range(8):
        q, (qt, c) = await shot(32, 60)
        assert q
        co.append(sgn(qt - c))
    await v.stop(0, 1)
    res["co"] = sum(co) / len(co)
    dut._log.info(f"RESULT {CORNER}: setup between {res[0][1]:.2f} and {res[0][0]:.2f} ns (part: {ts}), hold between "
                  f"{res[1][1]:.2f} and {res[1][0]:.2f} ns (part: {th}), clock to output {res['co']:.2f} ns (part: {tco})")
    tol = 1.5 * TAP_WORST + CLK / 64 + SKEW
    assert abs(res[0][0] - ts) < tol and abs(res[1][0] - th) < tol and abs(res["co"] - tco) < tol, res
