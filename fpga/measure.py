#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The measurements behind the figures in the documents: python3 measure.py [FILE.json]   (OpenOCD running)

frame: a UART character with bits of 5.7 clocks, its edges timed by the other engine.
tones: a square wave whose period is no multiple of the clock, every edge timed by the other engine.
part:  the two engines move a clock edge across a data edge at a flip-flop and count what it takes.
sensor: how long after the falling clock edge the data output of the board's LSM9DS1 motion sensor changes."""
import asyncio
import json
import sys
import time

from hw_test import CAPTURE, CLK, FW, TONE, assemble, capture, fw, note, on_time, reset
from link import JtagLink


# Stamps the eight edges of one character; they come too fast to be stored one by one.
EDGES = """
.pin i0 = uio0
    ctl w32 lsb finein
    sync
next:
""" + "".join(f"    wait i0 edge stamp\n    mov {r}, t\n" for r in ("p0", "p1", "p2", "p3", "x", "y", "osr", "crc")) + """
    push p0
    push p1
    push p2
    push p3
    wait f3 high
    push x
    push y
    push osr
    push crc
    wait f3 low
    jmp next
"""


async def frame(link, bit=5.7, char="V", times=64):
    """Eight edges, in clocks after the first one: with the delay line and without."""
    v = await reset(link)
    level = [0] + [ord(char) >> i & 1 for i in range(8)] + [1]          # start bit, data, stop bit
    at = [i for i in range(10) if level[i] != ([1] + level)[i]]
    assert len(at) == 8
    step = round(bit * 64) / 64
    out = dict(char=char, bit_clocks=step, times=times, edges_at_bit=at)
    for key, source in (("fine", FW("uart_tx")), ("grid", FW("uart_tx").replace(" fineout", ""))):
        await v.stop(0, 1)
        await v.load(1, assemble(EDGES))
        await v.load(0, assemble(source, BIT=bit))
        await v.start(1, 0)
        rows = []
        for _ in range(times):
            await v.send(0, ord(char))
            raw = await v.recv(1, 4)
            await v.set_flags(on=8)
            raw += await v.recv(1, 4)
            await v.set_flags(off=8)
            rows.append([((x - raw[0]) & 0x3FFFFF) / 64 for x in raw])
        await on_time(v)
        out[key + "_clocks"] = rows
        err = [(t - b * step) * CLK for r in rows for t, b in zip(r, at)]
        note(f"a UART character with {step:.3f} clocks per bit, {key}: edges {min(err):+.2f} to {max(err):+.2f} ns from their places")
    return out


async def tones(link, period=12.629):
    v = await reset(link)
    out = dict(period_clocks=round(period * 64) / 64)

    async def nothing():
        pass
    for fine in ("fineout", "w8"):
        e = (await capture(v, 0, assemble(TONE.replace("{FINE}", fine), P=period), nothing, 496))[4:]
        d = [(t - i * out["period_clocks"]) * CLK for i, t in enumerate(e)]
        mean = sum(d) / len(d)
        out["fine_ns" if fine == "fineout" else "grid_ns"] = [round(x - mean, 3) for x in d]
        await v.stop(0, 1)
    for k in ("fine_ns", "grid_ns"):
        note(f"{k}: {max(out[k]) - min(out[k]):.2f} ns peak to peak over {len(out[k])} edges")
    return out


async def part(link, shots=4096, first=-48, steps=128):
    v = await reset(link)
    sgn = lambda x: ((x + (1 << 23) & 0xFFFFFF) - (1 << 23)) / 64
    # one shot at a time first: how far apart do the input lines see the two edges, against what was asked for?
    await v.load(1, fw("margin_clk", pins={"i1": "ui3"}))
    await v.load(0, fw("margin_d", HOLD=0))
    await v.start(0, 1)
    off = []
    for f in range(-16, 48):
        await v.send(0, 32)
        await v.send(1, 32 + f)
        await v.set_flags(on=8)
        await v.recv(1)
        d, c = [await v.read(v._e(e, 6)) for e in range(2)]
        off.append(sgn(c - d) - f / 64)
        await v.set_flags(off=8)
    await v.stop(0, 1)
    offset = sum(off) / len(off)
    out = dict(shots=shots, zero_clocks=round(offset, 4), x_ns=[round(((first + k) / 64 + offset) * CLK, 3) for k in range(steps)])
    for new in (1, 0):
        await v.load(0, fw("aperture_d", NEW=new))
        await v.load(1, fw("aperture_clk", FROM=first, STEPS=steps, SHOTS=shots, pins={"i1": "ui3"}))
        await v.start(0, 1)
        await asyncio.sleep(.01)
        await v.set_flags(on=8)
        await asyncio.sleep(1.1 * steps * shots * 256 / 60e6)
        assert await v.recv(1) == [1024 + 4 * steps]
        n = await v.peek(1, 256, steps)
        await on_time(v)
        await v.stop(0, 1)
        await v.set_flags(off=8)
        out["took_new_rising" if new else "took_new_falling"] = n if new else [shots - x for x in n]
    for k in ("took_new_rising", "took_new_falling"):
        some = [(x, n) for x, n in zip(out["x_ns"], out[k]) if 0 < n < shots]
        first1 = next(x for x, n in zip(out["x_ns"], out[k]) if n == shots)
        note(f"{k}: always from {first1:+.2f} ns on (clock after data); undecided steps: {some}")
    return out


async def sensor(link, half=30, n=496):
    """One engine reads WHO_AM_I (0x68) again and again, the other stamps edges: first those of SCK at its
    pad, then those of the sensor's data output.  The same input line sees both, so its delay cancels."""
    v = await reset(link, board=2)
    pads = {"uio0": "uio5", "uio1": "uio4", "uio2": "uio6"}
    frame, out = 36 * half * 64, {}
    for what, pin in (("sck", "uio4"), ("sdo", "ui0")):
        await v.load(1, fw("spi_timing", HALF=half, pins=pads))
        await v.load(0, assemble(CAPTURE, N=n, pins={"i0": pin}))
        await v.start(1)
        await asyncio.sleep(.01)
        await v.start(0)
        await v.set_flags(on=8)
        t0 = (await v.recv(1, 1))[0]
        assert await v.recv(0, 1) == [64 + 4 * n]
        raw = await v.peek(0, 16, n)
        await v.stop(0, 1)
        await v.set_flags(off=8)
        seen = {}                                       # number of the clock period in the frame: delays after its falling edge
        for a in raw:
            t = ((a - t0 & 0xFFFFFF) - half * 64) % frame
            seen.setdefault(t // (2 * half * 64), []).append(t % (2 * half * 64) / 64 * CLK)
        out[what] = seen
    ns = lambda x: sum(x) / len(x)
    # periods 1 to 8 carry the command, 9 to 16 the answer 0 1 1 0 1 0 0 0
    falls = [t for k in range(1, 17) for t in out["sck"][k] if t < half * CLK]
    base = ns(falls)
    res = dict(sck_mhz=1e3 / (2 * half * CLK), sck_after_deadline_ns=round(base, 3), sck_spread_ns=round(max(falls) - min(falls), 3),
               rising_ns=[round(t - base, 3) for k in (10, 13) for t in out["sdo"].get(k, [])],
               falling_ns=[round(t - base, 3) for k in (12, 14) for t in out["sdo"].get(k, [])])
    note(f"periods with edges of the data output: { {k: len(x) for k, x in sorted(out['sdo'].items())} }")
    for k in ("rising_ns", "falling_ns"):
        note(f"sensor, clock to data, {k}: {ns(res[k]):.2f} ns, {min(res[k]):.2f} to {max(res[k]):.2f}, {len(res[k])} edges")
    return res


async def main():
    link = JtagLink()
    link.connect()
    res = dict(date=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), clock_ns=CLK, frame=await frame(link), tones=await tones(link), part=await part(link), sensor=await sensor(link))
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w") as f:
            json.dump(res, f)

if __name__ == "__main__":
    asyncio.run(main())
