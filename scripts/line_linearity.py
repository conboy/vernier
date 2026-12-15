#!/usr/bin/env python3
"""Delay-line linearity from the layout's SDF:  line_linearity.py file.sdf [clock_ns]

For every tapped line (u_out, u_in of each engine) it adds up cell and wire delays
along the chain, rising and falling, and reports: the mean tap delay, how many
clocks the whole line spans, and the worst differential (DNL) and integral (INL)
nonlinearity in taps, against the straight line through the first and last tap.
The arrival time at a tap is taken where its signal leaves the chain: the wire to
its other loads (the output multiplexer or the snapshot flip-flop) is added.
"""
import re
import sys
from collections import defaultdict

sdf, clk = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 16.666
unesc = lambda s: s.replace("\\", "")
cell = {}                                     # instance -> (rise, fall) of A->X
wire = defaultdict(dict)                      # driver pin -> {load pin: (rise, fall)}
inst = None
num = r"\(([\d.]+):([\d.]+):([\d.]+)\)"
for line in open(sdf):
    s = line.strip()
    if s.startswith("(INTERCONNECT"):
        a, b = s.split()[1:3]
        d = re.findall(num, s)
        d = d if len(d) > 1 else d * 2           # one triple: the same for rise and fall
        wire[unesc(a)][unesc(b)] = (float(d[0][1]), float(d[1][1]))
    elif s.startswith("(INSTANCE"):
        inst = unesc(s[len("(INSTANCE"):-1].strip())
    elif s.startswith("(IOPATH A X") and inst and inst.endswith("u_dly"):
        d = re.findall(num, s)
        cell[inst] = (float(d[0][1]), float(d[1][1]))

lines = defaultdict(dict)
for i in cell:
    m = re.match(r"(.*)\.g_t\[(\d+)\]\.d\.u_dly$", i)
    if m:
        lines[m.group(1)][int(m.group(2))] = i
print(f"{'line':16} taps  tap ns (r/f)   span clocks (r/f)   DNL taps  INL taps")
for name in sorted(lines):
    taps = [lines[name][k] for k in sorted(lines[name])]
    res = []
    for e in (0, 1):                          # 0 rising, 1 falling
        t, arr = 0.0, []
        for k, i in enumerate(taps):
            if k:
                t += wire[taps[k - 1] + ".X"].get(i + ".A", (0, 0))[e]
            t += cell[i][e]
            nxt = taps[k + 1] + ".A" if k + 1 < len(taps) else None
            side = [v[e] for p, v in wire[i + ".X"].items() if p != nxt]
            arr.append(t + (max(side) if side else 0.0))
        n = len(arr) - 1
        step = (arr[-1] - arr[0]) / n
        inl = max(abs(a - (arr[0] + k * step)) for k, a in enumerate(arr)) / step
        dnl = max(abs((arr[k + 1] - arr[k]) / step - 1) for k in range(n))
        res.append((step, t / clk, dnl, inl))
    (sr, cr, dr, ir), (sf, cf, df, if_) = res
    print(f"{name:16} {len(taps):4}  {sr:.3f}/{sf:.3f}    {cr:.2f}/{cf:.2f}"
          f"           {max(dr, df):5.2f}     {max(ir, if_):5.2f}")
