#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Any program on the chip's RTL: load it, give it words, see what the pads do and what sigrok makes of it.

    python3 proto/try.py fw/uart_tx.vs --send Hi --sigrok uart:rx=uio0:baudrate=115200
    python3 proto/try.py fw/uart_tx.vs fw/uart_rx.vs BIT=64 --pins uio1=uio0 --send Hi     (one on each engine)

NAME=VALUE overrides a .def of the programs.  All edges go to a VCD file, in steps of 1 ps.  Needs Verilator 5, and
sigrok-cli for --sigrok.  Tests with random data and a verdict are in heldout.py, about twenty lines each."""
import argparse
import asyncio
import os
import re
import shutil
import sys

import bench
from vernier.asm import AsmError
from vernier.wave import PADS, available, write_vcd

CLOCK = 16.666                                          # ns, in simtop.v


def words(args):
    """Numbers as they are, anything else letter by letter."""
    out = []
    for a in args:
        try:
            out.append(int(a, 0))
        except ValueError:
            out += a.encode()
    return out


def picture(before, moves, width):
    """A line for each pad that moved: ‾ high, _ low, / and \\ one change, # several."""
    a, b = moves[0][0], moves[-1][0]
    a, step = a - (b - a) / 40 - 1, ((b - a) * 1.05 + 2) / width
    for k, pad in enumerate(PADS):
        mine = [(int((t - a) / step), s >> k & 1) for t, s, diff in moves if diff >> k & 1]
        if not mine:
            continue
        line, level = [], before >> k & 1
        for col in range(width):
            here = [v for c, v in mine if c == col]
            line.append("#" if len(here) > 1 else "\\/"[here[0]] if here else "_‾"[level])
            level = here[-1] if here else level
        print(f"  {pad:5}{''.join(line)}")


async def go(a, b):
    await b.open()
    b.wires(sum(1 << PADS.index(p) for p in a.down), a.loop)
    defs = {k: float(v) for k, v in a.defs}
    progs, used = [], set()
    for e, path in enumerate(a.programs):
        with open(path) as f:
            src = f.read()
        mine = {k: v for k, v in defs.items() if re.search(rf"^\s*\.def\s+{k}\s*=", src, re.M)}
        used |= set(mine)
        progs.append(bench.assemble(src, dict(p.split("=") for p in a.pins), **mine))
        await b.v.load(e, progs[-1])
    if set(defs) - used:
        sys.exit(f"no program has a .def for {', '.join(sorted(set(defs) - used))}")

    await b.record()
    await b.start(*range(len(progs)))
    todo, got, left = [words(a.send), words(a.send1)], [[], []], a.time
    while left > 0:                                     # the time begins anew with every word that is taken
        step = min(left, 1 if any(todo) else a.time / 50)
        await b.wait(step * 1e-6)
        left -= step
        for e in range(len(progs)):
            s = await b.v.status(e)
            if s.rx:
                r = await b.v.recv(e, s.rx)
                got[e] += r
            if todo[e] and s.tx < 4:
                await b.v.send(e, todo[e].pop(0))
                left = a.time

    for e, p in enumerate(progs):
        s = await b.v.status(e)
        where = "halted" if s.halted else "now at `" + next((src.strip() for pc, _, src in p.listing if pc == s.pc), "?") + "`"
        wrong = ["MISSED A DEADLINE"] * s.late + ["A FULL QUEUE LOST A WORD"] * s.overflow + ["WRONG STUFF BIT"] * s.stufferr
        print(f"engine {e}: {a.programs[e]}, {len(p.words)} instruction{'s'[:len(p.words) - 1]}, {where}; {', '.join(wrong) or 'no deadline missed'}")
        if len(todo[e]) + s.tx:
            print(f"  words that it did not take: {len(todo[e]) + s.tx}")
        if got[e]:
            text = "".join(chr(w) if 32 <= w < 127 else "." for w in got[e])
            print(f"  to the host: {' '.join(f'{w:#x}' for w in got[e])}   {text}")

    ev = await b.events()
    moves = [(t, s, s ^ old) for (_, old), (t, s) in zip(ev, ev[1:]) if s != old]
    if not moves:
        return print("no pad moved")
    first = moves[0][0]
    print(f"{len(moves)} changes on the pads in {(moves[-1][0] - first) / 1000:.3f} us:")
    picture(ev[0][1], moves, min(shutil.get_terminal_size((100, 0)).columns, 160) - 8)
    for t, s, diff in moves[:a.edges]:
        print(f"  {(t - first) / CLOCK:12.3f} clocks {t - first:12.2f} ns   "
              + "  ".join(f"{p}={s >> k & 1}" for k, p in enumerate(PADS) if diff >> k & 1))
    write_vcd(a.vcd, [(round((t - ev[0][0]) * 1000), s) for t, s in ev], unit="1 ps")
    print(f"waveform: {os.path.relpath(a.vcd)}")
    if a.sigrok:
        if not available():
            sys.exit("no sigrok-cli here")
        print("sigrok reads:", "  ".join(await b.sigrok(*a.sigrok.split(","), show=a.show)) or "nothing")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("args", nargs="+", metavar="PROGRAM.vs | NAME=VALUE")
    ap.add_argument("--send", nargs="+", default=[], metavar="WORD", help="words for engine 0: numbers, or text")
    ap.add_argument("--send1", nargs="+", default=[], metavar="WORD", help="the same for engine 1")
    ap.add_argument("--time", type=float, default=1000, metavar="US", help="stop when no word went in for so long (default: 1000 us)")
    ap.add_argument("--pins", nargs="+", default=[], metavar="PAD=PAD", help="other pads than the program names")
    ap.add_argument("--down", nargs="+", default=[], metavar="PAD", help="uio pads with a pull-down; the others have a pull-up")
    ap.add_argument("--loop", action="store_true", help="uo0-4 are wired to ui0-4")
    ap.add_argument("--edges", type=int, default=0, metavar="N", help="list the first N changes with their times")
    ap.add_argument("--sigrok", metavar="STACK", help="decoders as for sigrok-cli -P, for example i2c:scl=uio5:sda=uio4,eeprom24xx")
    ap.add_argument("--show", metavar="WHAT", help="as for sigrok-cli -A, for example uart=rx-data")
    ap.add_argument("--vcd", default=os.path.join(bench.BUILD, "try.vcd"), metavar="FILE")
    a = ap.parse_args()
    a.programs = [x for x in a.args if "=" not in x]
    a.defs = [x.split("=", 1) for x in a.args if "=" in x]
    if not 1 <= len(a.programs) <= 2:
        ap.error("one program for each engine: one or two")
    if a.send1 and len(a.programs) < 2:
        ap.error("--send1 is for a second program")
    b = bench.SimBench("try", "")
    try:
        asyncio.run(go(a, b))
    except (AsmError, OSError) as e:
        sys.exit(e)
    finally:
        if hasattr(b, "link"):
            b.close()


if __name__ == "__main__":
    main()
