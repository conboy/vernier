#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""How much load is a micron of wire, really?  wire_model.py final.def nom.spef

Placement and timing repair happen before there are any wires, so the tools multiply an
estimated length by a load per micron from the technology LEF.  This script takes a routed
layout, adds up the length of every net per layer (DEF), and fits the load per micron to the
capacitance that extraction found for the same nets (SPEF).  The result goes into LAYERS_RC
in src/config.json."""
import re
import sys
import numpy as np

LAYERS = ("Metal1", "Metal2", "Metal3", "Metal4")


def lengths(path):
    """net -> microns on each layer"""
    text = open(path).read()
    unit = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", text)[1])
    out = {}
    for block in text[text.index("\nNETS "):text.index("\nEND NETS")].split("\n    - ")[1:]:
        at = block.find("+ ROUTED")
        if at < 0:
            continue
        um = dict.fromkeys(LAYERS, 0.0)
        for seg in re.split(r"\+ ROUTED|\bNEW\b", block[at:])[1:]:
            layer, pts = seg.split()[0], re.findall(r"\( (\S+) (\S+)(?: \S+)? \)", seg)
            if len(pts) < 2 or "RECT" in seg or layer not in um:
                continue
            (x0, y0), (x1, y1) = pts[:2]
            um[layer] += (abs(int(x1) - int(x0)) if x1 != "*" else 0) / unit + (abs(int(y1) - int(y0)) if y1 != "*" else 0) / unit
        out[block.split()[0].replace("\\", "")] = [um[k] for k in LAYERS]
    return out


def loads(path):
    """net -> extracted capacitance in fF"""
    names, out, unit = {}, {}, 1.0
    with open(path) as f:
        for line in f:
            if line.startswith("*C_UNIT"):
                unit = float(line.split()[1]) * {"PF": 1000, "FF": 1}[line.split()[2]]
            elif line.startswith("*D_NET"):
                _, net, c = line.split()
                out[names.get(net, net)] = float(c) * unit
            elif re.match(r"\*\d+ \S+\s*$", line):
                a, b = line.split()
                names[a] = b.replace("\\", "")
    return out


length, load = lengths(sys.argv[1]), loads(sys.argv[2])
nets = [n for n in length if n in load and sum(length[n]) > 5]
a = np.array([length[n] + [1] for n in nets])
b = np.array([load[n] for n in nets])
w = 1 / np.maximum(b, 1)                                    # relative error: short nets count as much as long ones
fit, *_ = np.linalg.lstsq(a * w[:, None], b * w, rcond=None)
err = np.median(np.abs(a @ fit - b) / b)
print(f"{len(nets)} nets, {a[:, :4].sum() / 1e6:.2f} m of wire; median error of the fit {100 * err:.0f} %")
for k, layer in enumerate(LAYERS[1:], 1):
    print(f'  "{layer}": {{ "cap": {fit[k] / 1000:.3e} }}      {fit[k]:.3f} fF/um over {a[:, k].sum() / 1e3:.0f} mm')
print(f"  and {fit[4]:.2f} fF per net for its vias and pins")
