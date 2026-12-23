# SPDX-License-Identifier: Apache-2.0
"""Pins the delay lines and takes them out of timing: place.py in.json out.json

Every line is a column of slices, four taps to a slice.  An input line's capture flops sit in
the slice of their tap; an output line's first selector level sits in the next column.  So
the wiring repeats every four taps, and the line is as even as the fabric allows."""
import json
import re
import sys

LINES = {("in", 0): (12, 10), ("in", 1): (12, 30), ("out", 0): (20, 10), ("out", 1): (20, 30)}
d = json.load(open(sys.argv[1]))
top = d["modules"]["top"]
cells, nets = top["cells"], top["netnames"]
drv = {}                                            # net bit -> (cell, name) of the flop that drives it
for name, c in cells.items():
    if c["type"].startswith("FD"):
        drv[c["connections"]["Q"][0]] = name


def bel(cell, x, y, b):
    cells[cell]["attributes"]["BEL"] = f"SLICE_X{x}Y{y}/{b}"


count = {"taps": 0, "flops": 0, "mux": 0, "async": 0}
for name in cells:
    if m := re.fullmatch(r"u_chip\.g_e\[(\d)\]\.u_(in|out)\.g_t\[(\d+)\]\.d\.u_dly\.u_lut", name):
        x, y = LINES[m[2], int(m[1])]
        i = int(m[3]) + 1                           # tap i drives t[i]
        bel(name, x, y + i // 4, "ABCD"[i % 4] + "6LUT")
        count["taps"] += 1
    elif m := re.fullmatch(r"u_chip\.g_e\[(\d)\]\.u_out\.u_sel\.(?:g_a\[(\d+)\]\.m|g_b\[(\d+)\]\.m|m_c)\.u_mux\.u_lut", name):
        x, y = LINES["out", int(m[1])]
        if m[2]:
            k = int(m[2])                           # taps 4k+4 .. 4k+7
            bel(name, x + 1, y + 1 + k, "A6LUT")
        elif m[3]:
            bel(name, x + 1, y + 2 + 4 * int(m[3]), "C6LUT")
        else:
            bel(name, x + 1, y + 8, "D6LUT")
        count["mux"] += 1
for e in range(2):
    x, y = LINES["in", e]
    for i, b in enumerate(nets[f"u_chip.g_e[{e}].u_in.s1"]["bits"]):
        bel(drv[b], x, y + i // 4, "ABCD"[i % 4] + "FF")
        count["flops"] += 1
        cells[drv[b]]["attributes"]["NEXTPNR_MCP_SETUP"] = "8"
for n in ("u_chip.sy1", "u_la.a"):                  # synchronisers: also fed from the output lines
    for b in nets[n]["bits"]:
        if b in drv:
            cells[drv[b]]["attributes"]["NEXTPNR_MCP_SETUP"] = "8"
            count["async"] += 1
print(count)
assert count["taps"] == 2 * (71 + 67) and count["flops"] == 2 * 72 and count["mux"] == 42, count
json.dump(d, open(sys.argv[2], "w"))
