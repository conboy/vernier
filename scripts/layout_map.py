#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A map of the finished layout, one micrometre per pixel: layout_map.py final.def OUT.png LEF ...   (needs Pillow)

Every standard cell is drawn where it was placed; the memories and the delay lines, which keep their names through
synthesis, have colours of their own."""
import re
import sys
from PIL import Image, ImageDraw, ImageFont

deff, out, *lefs = sys.argv[1:]
size = {}
for path in lefs:
    for line in open(path):
        w = line.split()
        if w[:1] == ["MACRO"]:
            name = w[1]
        elif w[:1] == ["SIZE"]:
            size[name] = float(w[1]), float(w[3])
GRAY, FLOP, SRAM, BLUE, ORANGE, INK = "#d2d2d2", "#ababab", "#5b6675", "#257de0", "#f47230", "#191919"
text = open(deff).read()
unit = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", text)[1])
x1, y1 = (int(v) / unit for v in re.search(r"DIEAREA \( \S+ \S+ \) \( (\S+) (\S+) \)", text).groups())
K = 1                                           # pixels per micrometre
im = Image.new("RGB", (round(x1 * K), round(y1 * K)), "white")
d = ImageDraw.Draw(im)
box = {}
later = []
for name, cell, x, y, turn in re.findall(r"^\s*- (\S+) (\S+) .*?(?:PLACED|FIXED) \( (\S+) (\S+) \) (\w+)", text[text.index("\nCOMPONENTS"):text.index("\nEND COMPONENTS")], re.M):
    name = name.replace("\\", "")
    if re.search(r"fill|decap", cell):
        continue
    x, y, (w, h) = int(x) / unit, int(y) / unit, size[cell]
    if turn[-1] in "WE":
        w, h = h, w
    what = "sram" if cell.startswith("RM_") else "out" if ".u_out." in name else "in" if ".u_in." in name else ""
    color = {"sram": SRAM, "out": BLUE, "in": ORANGE}.get(what) or (FLOP if "_df" in cell else GRAY)
    r = (x * K, (y1 - y - h) * K, (x + w) * K - 1, (y1 - y) * K - 1)
    later.append((bool(what), r, color))
    if what:
        e = re.match(r"g_e\[(\d)\]", name)[1]
        b = box.setdefault((what, e), [1e9, 1e9, 0, 0])
        box[what, e] = [min(b[0], r[0]), min(b[1], r[1]), max(b[2], r[2]), max(b[3], r[3])]
for _, r, color in sorted(later, key=lambda v: v[0]):
    d.rectangle(r, color)
font = lambda n: ImageFont.truetype("DejaVuSans.ttf", n)
for (what, e), (a, b, c, f) in sorted(box.items()):
    if what == "sram":
        for k, t in enumerate((f"SRAM of engine {e}", "512 x 32 bits")):
            d.text(((a + c) / 2, (b + f) / 2 - 14 + 30 * k), t, "white", font(24 - 4 * k), "mm")
    else:
        t = f"{'output' if what == 'out' else 'input'} line {e}"
        w = d.textlength(t, font(20))
        x, y = min(max((a + c) / 2, w / 2 + 8), x1 * K - w / 2 - 8), f + 22
        d.rounded_rectangle((x - w / 2 - 6, y - 14, x + w / 2 + 6, y + 13), 5, "white", BLUE if what == "out" else ORANGE, 2)
        d.text((x, y), t, INK, font(20), "mm")
d.rectangle((0, 0, im.width - 1, im.height - 1), None, "#c2c2c2")
im.quantize(32).save(out, optimize=True)
print(out, im.size, {k: [round(v) for v in b] for k, b in box.items()})
