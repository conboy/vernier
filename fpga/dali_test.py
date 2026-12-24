#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""fw/dali_tx.vs on the FPGA board: python3 dali_test.py OUTDIR   (OpenOCD must be running)

Engine 0 transmits; engine 1 stamps every edge into its memory.  The recording is written as VCD
for an outside decoder (sigrok-cli -P dali), and the timing is checked here.  Two deliberately
wrong transmitters are recorded as well: the outside decoder has to refuse those."""
import asyncio
import random
import sys

from hw_test import FW, assemble, reset
from link import JtagLink

TE = 1e6 / 2400                                 # us
# Edges, and a tick every millisecond without one so that the 4.4 ms stamp never wraps unseen.
# Word: stamp << 2 | tick << 1 | 1
CAPTURE = """
.pin i0 = uio0
    ctl finein
    ldi p1, 60000
    ldi x, 128
    ldi y, 2048
    sync
loop:
    wait i0 edge stamp else +p1 tick
    mov isr, t
    shl isr
    shl isr
    or isr, 1
    jmp store
tick:
    mov isr, t
    shl isr
    shl isr
    or isr, 3
store:
    st word inc
    jmp !xy loop
    halt
"""


def word(bits, value):
    return 1 << 31 | value << 31 - bits | bits


async def record(v, src, frames):
    """Edge times in us, the first one at 0."""
    await v.load(1, assemble(CAPTURE))
    await v.data(1, 32, *[0] * 480)
    await v.load(0, assemble(src))
    await v.start(0)
    await asyncio.sleep(.002)
    await v.write(v._e(0, 3), *[word(*f) for f in frames])      # all queued: the engine sets the gaps
    await v.start(1)
    await asyncio.sleep(sum(2 * n + 30 for n, _ in frames) * TE * 1e-6 + .02)
    s = await v.status(0)
    await v.stop(0, 1)
    raw = [w for w in await v.read(0x2000 + 512 + 32, 480) if w & 1]
    assert len(raw) < 480, "recording full"
    t, edges, prev = 0, [], raw[0] >> 2
    for w in raw:
        t += (w >> 2) - prev & 0xFFFFFF
        prev = w >> 2
        if not w & 2:
            edges.append(t / 64 / 60)
    assert not s.late and not s.overflow, s
    return [e - edges[0] for e in edges]


def vcd(path, edges, lead=20000, tail=20000):
    with open(path, "w") as f:
        f.write("$timescale 1 us $end\n$scope module top $end\n$var wire 1 ! dali $end\n$upscope $end\n"
                "$enddefinitions $end\n#0\n1!\n")
        for i, e in enumerate(edges):
            f.write(f"#{round(e + lead)}\n{i & 1}!\n")          # idle high, so the first edge falls
        f.write(f"#{round(edges[-1] + lead + tail)}\n1!\n")


async def main(out):
    link = JtagLink()
    link.connect()
    v = await reset(link)
    r = random.Random(1)
    src = FW("dali_tx")
    sets = {"named": [(16, 0xFE00), (16, 0xFEFE), (16, 0x0305), (16, 0x07A0)],
            "random": [(16, r.randrange(1 << 16)) for _ in range(4)],
            "dali2": [(24, r.randrange(1 << 24)) for _ in range(4)]}
    bad = {"bad_polarity": src.replace("msb fineout", "msb fineout inv"),
           "bad_rate": src.replace("CLK_HZ / 2400 ", "CLK_HZ / 1200 ")}
    assert all(b != src for b in bad.values())
    for name, frames in sets.items():
        e = await record(v, src, frames)
        vcd(f"{out}/{name}.vcd", e)
        d = [b - a for a, b in zip(e, e[1:])]
        short = [x for x in d if x < 1.5 * TE]
        full = [x for x in d if 1.5 * TE <= x < 2.5 * TE]
        gaps = [x for x in d if x >= 2.5 * TE]
        assert len(gaps) == len(frames) - 1, gaps
        print(name, " ".join(f"{x:0{n // 4}X}" for n, x in frames), f"| {len(e)} edges")
        print(f"   half bits {min(short):.4f}-{max(short):.4f} us (want {TE:.4f}), "
              f"whole {min(full):.4f}-{max(full):.4f} (want {2 * TE:.4f}), gaps {min(gaps) / TE:.2f}-{max(gaps) / TE:.2f} TE")
    for name, s in bad.items():
        vcd(f"{out}/{name}.vcd", await record(v, s, sets["named"]))

if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
