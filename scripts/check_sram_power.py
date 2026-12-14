#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the SRAM supply connections on the finished layout.

OpenROAD in LibreLane 3.1.0rc1 reports false shorts where the power stripes
cross the SRAM's LEF obstruction (PSM-0069), so RUN_IRDROP_REPORT is off and
nothing in the flow looks at these connections any more.  This does, on the
GDS: every Metal4 supply pin of every SRAM must touch a stripe of the right
net, and no piece of Metal4 may join two nets.

usage: check_sram_power.py final.gds final.def sram.lef
"""
import collections
import re
import sys
import klayout.db as kdb

gds, deff, lef = sys.argv[1:4]
M4 = (50, 0)                                     # Metal4 drawing
WANT = {"VDD!": "VPWR", "VDDARRAY!": "VPWR", "VSS!": "VGND"}

# supply pins from the LEF
pins, pin, layer, size = collections.defaultdict(list), None, None, None
for line in open(lef):
    w = line.split()
    if not w:
        continue
    if w[0] == "SIZE" and size is None:
        size = float(w[1]), float(w[3])
    elif w[0] == "PIN":
        pin = w[1]
    elif w[0] == "END" and pin and w[1:] == [pin]:
        pin = None
    elif w[0] == "LAYER":
        layer = w[1]
    elif w[0] == "RECT" and pin in WANT and layer == "Metal4":
        pins[pin].append(tuple(map(float, w[-5:-1])))
macro = re.search(r"MACRO (\S+)", open(lef).read())[1]

# instances and stripes from the DEF
text = open(deff).read()
dbu = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", text)[1])
insts = re.findall(r"- (\S+) " + macro + r".*?(?:FIXED|PLACED) \( (\d+) (\d+) \) (\w+)", text, re.S)
special = text[text.index("SPECIALNETS"):text.index("END SPECIALNETS")]
stripes = {}
for net in ("VPWR", "VGND"):
    body = re.search(r"- " + net + r"\b(.*?);", special, re.S)[1]
    stripes[net] = [(int(w), int(x1), int(y1), x2, y2) for w, x1, y1, x2, y2 in re.findall(
        r"Metal4 (\d+) (?:\+ SHAPE STRIPE )?\( (\d+) (\d+)(?: \d+)? \) \( (\S+) (\S+)(?: \d+)? \)", body)]
assert insts and all(stripes.values()), "nothing to check: wrong files?"

ly = kdb.Layout()
ly.read(gds)
top = ly.top_cell()
m4 = kdb.Region(top.begin_shapes_rec(ly.layer(*M4))).merged()
um = lambda v: round(v / ly.dbu)

labels = collections.defaultdict(set)            # merged polygon -> nets seen on it
polys = list(m4.each())
index = kdb.Shapes()
number = {}
for k, p in enumerate(polys):
    index.insert(p)
    number[str(p)] = k


def mark(x1, y1, x2, y2, net):
    """Every Metal4 polygon under this rectangle belongs to `net`."""
    box = kdb.Box(um(x1), um(y1), um(x2), um(y2))
    hit = 0
    for s in index.each_touching(box):
        if not (kdb.Region(s.polygon) & kdb.Region(box)).is_empty():
            labels[number[str(s.polygon)]].add(net)
            hit += 1
    return hit


for net, segs in stripes.items():
    for w, x1, y1, x2, y2 in segs:
        x2 = x1 if x2 == "*" else int(x2)
        y2 = y1 if y2 == "*" else int(y2)
        h = w / 2
        if x1 == x2:
            mark((x1 - h) / dbu, y1 / dbu, (x1 + h) / dbu, y2 / dbu, net)
on_stripe = {k: set(v) for k, v in labels.items()}

bad = 0
for name, ox, oy, orient in insts:
    ox, oy = int(ox) / dbu, int(oy) / dbu
    count = collections.Counter()
    for pin, rects in pins.items():
        for x1, y1, x2, y2 in rects:
            if orient in ("FS", "S"):
                y1, y2 = size[1] - y2, size[1] - y1
            if orient in ("FN", "S"):
                x1, x2 = size[0] - x2, size[0] - x1
            assert orient in ("N", "FS", "S", "FN"), orient
            box = kdb.Box(um(ox + x1), um(oy + y1), um(ox + x2), um(oy + y2))
            nets = set()
            for s in index.each_touching(box):
                if not (kdb.Region(s.polygon) & kdb.Region(box)).is_empty():
                    nets |= on_stripe.get(number[str(s.polygon)], set())
                    labels[number[str(s.polygon)]].add(WANT[pin])
            count[pin, "ok" if nets == {WANT[pin]} else "open" if not nets else "SHORT"] += 1
    for pin in WANT:
        ok, op, sh = (count[pin, k] for k in ("ok", "open", "SHORT"))
        state = "ok" if ok and not sh and not op else "FAIL" if sh or not ok else "partly connected"
        bad += state == "FAIL"
        print(f"{name.replace(chr(92), ''):28} {pin:10} {ok:3} of {ok + op + sh:3} pin shapes on {WANT[pin]}  {state}")
shorts = [k for k, v in labels.items() if len(v) > 1]
for k in shorts:
    print("SHORT: one Metal4 shape carries", sorted(labels[k]), "at", polys[k].bbox().to_dtype(ly.dbu))
print("PASS" if not bad and not shorts else "FAIL")
sys.exit(bool(bad or shorts))
