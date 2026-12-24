#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Draws the figures of the documents (docs/img/*.svg) from measured data: python3 scripts/figures.py

character, subclock   results/fpga/measure.json, taken on the board by fpga/measure.py
linearity             results/layout/linearity_*.json, from the final layout by scripts/line_linearity.py
gallery               proto/results/board.json and its records of the FPGA's pads
blocks, lines         no data: the block diagram, and how the delay lines work"""
import gzip
import json
import os
import re
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
IMG, RESULTS = os.path.join(HERE, "../docs/img"), os.path.join(HERE, "../results")
INK, SOFT, GRID, AXIS, WHITE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
BLUE, ORANGE, AQUA, GRAY = "#257de0", "#f47230", "#00b894", "#8a8a8a"
SANS = "system-ui,-apple-system,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
CLK = 1e3 / 60


class Svg:
    def __init__(self, w, h, title):
        self.w, self.h, self.title, self.out = w, h, title, []

    def add(self, tag, text=None, **a):
        attr = "".join(f' {k.replace("_", "-")}="{v:.2f}"' if isinstance(v, float) else f' {k.replace("_", "-")}="{v}"' for k, v in a.items())
        self.out.append(f"<{tag}{attr}/>" if text is None else f"<{tag}{attr}>{text}</{tag}>")

    def line(self, x1, y1, x2, y2, color=GRID, width=1, **a):
        self.add("line", x1=float(x1), y1=float(y1), x2=float(x2), y2=float(y2), stroke=color, stroke_width=width, **a)

    def path(self, pts, color, width=2):
        self.add("path", d="M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts), stroke=color, stroke_width=width, fill="none",
                 stroke_linejoin="round", stroke_linecap="round")

    def dot(self, x, y, color, r=4.0, ring=1.5):
        self.add("circle", cx=float(x), cy=float(y), r=float(r), fill=color, stroke=WHITE, stroke_width=ring)

    def rect(self, x, y, w, h, fill, r=0, **a):
        self.add("rect", x=float(x), y=float(y), width=float(w), height=float(h), rx=r, fill=fill, **a)

    def text(self, x, y, s, size=12, color=INK, anchor="start", weight=400, mono=False):
        self.add("text", escape(s), x=float(x), y=float(y), font_size=size, fill=color, text_anchor=anchor, font_weight=weight,
                 font_family=MONO if mono else SANS)

    def arrow(self, x1, y1, x2, y2, both=False):
        self.line(x1, y1, x2, y2, SOFT, 1.5)
        for (a, b), (c, d) in (((x1, y1), (x2, y2)),) + ((((x2, y2), (x1, y1)),) if both else ()):
            n = ((c - a) ** 2 + (d - b) ** 2) ** .5
            u, v = (c - a) / n, (d - b) / n
            self.add("path", d=f"M{c:.1f} {d:.1f}L{c - 7 * u - 4 * v:.1f} {d - 7 * v + 4 * u:.1f}L{c - 7 * u + 4 * v:.1f} {d - 7 * v - 4 * u:.1f}Z", fill=SOFT)

    def head(self, title, sub=(), x=20, y=28):
        self.text(x, y, title, 15, weight=600)
        for i, s in enumerate([sub] if isinstance(sub, str) else sub):
            self.text(x, y + 19 + 16 * i, s, 12, SOFT)

    def save(self, name):
        os.makedirs(IMG, exist_ok=True)
        with open(os.path.join(IMG, name), "w") as f:
            f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" role="img">'
                    f"<title>{escape(self.title)}</title>\n")
            f.write(f'<rect x="0.5" y="0.5" width="{self.w - 1}" height="{self.h - 1}" rx="6" fill="{WHITE}" stroke="{GRID}"/>\n')
            f.write("\n".join(self.out) + "\n</svg>\n")


def signed(v, digits=1):
    t = f"{v:+.{digits}f}"
    return t[1:] if float(t) == 0 else t.replace("-", "−")


def data(name):
    with open(os.path.join(RESULTS, name)) as f:
        return json.load(f)


def character(m):
    """One UART character: the pad with the delay line on, off, and where the clock ticks are."""
    f = m["frame"]
    level = [0] + [ord(f["char"]) >> i & 1 for i in range(8)] + [1]
    ideal = [b * f["bit_clocks"] for b in f["edges_at_bit"]]
    s = Svg(880, 346, "A UART character with bits of 5.7 clock cycles: with the delay line its edges fall between the clock ticks")
    err = {k: [(t - i) * CLK for r in f[k + "_clocks"] for t, i in zip(r, ideal)] for k in ("fine", "grid")}
    s.head(f"One UART character (“{f['char']}”) with bits of 5.7 clocks, as it leaves the FPGA",
           "The numbers are nanoseconds from where each edge belongs, timed by the chip's other engine.")
    x0, k = 176, (850 - 176) / 63                       # clock -3 at x0
    X = lambda c: x0 + (c + 3) * k
    # the bits, and the instructions that send them
    top = 78
    for i, b in enumerate(level):
        a, e = X(i * f["bit_clocks"]), X((i + 1) * f["bit_clocks"])
        s.text((a + e) / 2, top + 34, str(b), 13, INK, "middle", 600)
        s.line(a, top + 22, a, 286, AXIS)
    s.line(X(10 * f["bit_clocks"]), top + 22, X(10 * f["bit_clocks"]), 286, AXIS)
    for a, e, label, code in ((0, 1, "start", "at +6 o0=0"), (1, 9, "eight data bits: ", "at +p0 out loop bit"), (9, 10, "stop", "at +p0 o0=1")):
        l, r = X(a * f["bit_clocks"]) + 2, X(e * f["bit_clocks"]) - 2
        s.path([(l, top + 20), (l, top + 15), (r, top + 15), (r, top + 20)], SOFT, 1)
        if e - a > 1:
            s.text((l + r) / 2 - 78, top + 8, label, 12, SOFT, "middle")
            s.text((l + r) / 2 + 38, top + 8, code, 12, INK, "middle", mono=True)
        else:
            s.text((l + r) / 2, top + 8, code, 12, INK, "middle", mono=True)
    for y, key, color, name, ctl in ((158, "fine", BLUE, "Delay line on", "ctl w8 lsb fineout"), (226, "grid", GRAY, "Delay line off", "ctl w8 lsb")):
        s.text(20, y - 4, name, 13, INK, weight=600)
        s.text(20, y + 13, ctl, 11, SOFT, mono=True)
        edges = f[key + "_clocks"][0]
        pts, lev = [(X(-3), y - 17)], 1
        for t in edges:
            pts += [(X(t), y - 17 if lev else y + 17)]
            lev ^= 1
            pts += [(X(t), y - 17 if lev else y + 17)]
        s.path(pts + [(X(60), y - 17)], color)
        for i, (t, w) in enumerate(zip(edges, ideal)):
            if i:
                s.text(X(w) + 4, y + 31, signed((t - w) * CLK), 11, SOFT)
    y = 286
    s.line(X(-3), y, X(60), y, AXIS)
    for c in range(-3, 61):
        s.line(X(c), y, X(c), y + (7 if c % 10 == 0 else 4), SOFT if c % 10 == 0 else AXIS)
        if c % 10 == 0:
            s.text(X(c), y + 20, str(c), 11, SOFT, "middle")
    s.text(20, y + 5, "Clock ticks, 60 MHz", 13, INK, weight=600)
    s.text(20, y + 21, "16.7 ns each", 11, SOFT)
    n = f["times"]
    s.text(X(-3), 332, f"In {n} characters: {signed(min(err['fine']))} to {signed(max(err['fine']))} ns with the delay line, "
                       f"{signed(min(err['grid']))} to {signed(max(err['grid']))} ns without.", 12, SOFT)
    s.save("character.svg")


def subclock(m):
    """Left: the edges it makes. Right: the edges it measures."""
    s = Svg(880, 330, "Edges placed and edges measured, both finer than a clock cycle, on the FPGA board")
    t, w = m["tones"], 400
    fine, grid = t["fine_ns"], t["grid_ns"]
    pp = lambda v: max(v) - min(v)
    s.head("Edges it makes", (f"A square wave with a period of {t['period_clocks']:g} clocks, first 80 of {len(fine)} edges.",
                              "How far is each edge from an even spacing, in ns?"))
    x0, x1, y0, k = 48, 420, 184, 11.0
    for v in (-8, -4, 0, 4, 8):
        s.line(x0, y0 - v * k, x1, y0 - v * k, AXIS if v == 0 else GRID)
        s.text(x0 - 8, y0 - v * k + 4, signed(v, 0), 11, SOFT, "end")
    for i in range(80):
        x = x0 + 6 + i * (x1 - x0 - 12) / 79
        s.dot(x, y0 - grid[i] * k, GRAY, 3.2, 1)
        s.dot(x, y0 - fine[i] * k, BLUE, 3.2, 1)
    s.dot(x0 + 6, 294, BLUE)
    s.text(x0 + 16, 298, f"delay line on: {pp(fine):.1f} ns peak to peak", 12, INK)
    s.dot(x0 + 6, 314, GRAY)
    s.text(x0 + 16, 318, f"delay line off: {pp(grid):.1f} ns peak to peak", 12, INK)
    # right: the sensor
    r = m["sensor"]
    X0, X1 = 476, 850
    s.head("Edges it measures", ("The board's motion sensor: from the falling clock edge to its data,",
                                 "in ns; bars count edges. The data sheet allows 5 to 50."), x=X0 - 16)
    lo, hi, base, top = 0, 56, 262, 92
    X = lambda v: X0 + (v - lo) * (X1 - X0) / (hi - lo)
    step = 0.5
    rows = {}
    for name in ("rising_ns", "falling_ns"):
        h = {}
        for v in r[name]:
            h[int(v / step)] = h.get(int(v / step), 0) + 1
        rows[name] = h
    most = max(max(h.values()) for h in rows.values())
    unit = (base - top - 20) / most
    s.line(X0, base, X1, base, AXIS)
    for v in range(0, 60, 10):
        s.line(X(v), base, X(v), base + 5, AXIS)
        s.text(X(v), base + 18, str(v), 11, SOFT, "middle")
    for v, name in ((5, "5 min."), (50, "50 max.")):
        s.line(X(v), base, X(v), top + 8, SOFT, 1.5, stroke_dasharray="6 4")
        s.text(X(v) + (6 if v < 20 else -6), top + 18, name, 11, SOFT, "start" if v < 20 else "end")
    for name, color in (("rising_ns", BLUE), ("falling_ns", ORANGE)):
        for b, n in rows[name].items():
            h = max(n * unit, 1.5)
            s.rect(X(b * step) + 0.3, base - h, (X1 - X0) / (hi - lo) * step - 0.6, h, color, 1)
    mean = lambda v: sum(v) / len(v)
    s.dot(X0 + 6, 294, BLUE)
    s.text(X0 + 16, 298, f"data rises after {mean(r['rising_ns']):.1f} ns ({len(r['rising_ns'])} edges)", 12, INK)
    s.dot(X0 + 6, 314, ORANGE)
    s.text(X0 + 16, 318, f"data falls after {mean(r['falling_ns']):.1f} ns ({len(r['falling_ns'])} edges)", 12, INK)
    s.line(442, 20, 442, 316, GRID)
    s.save("subclock.svg")


def linearity():
    """Distance of every tap of every line from the best straight line, three corners."""
    s = Svg(880, 300, "Distance of every tap of all delay lines in the final layout from a straight line, in taps, at three corners")
    s.head("How even are the delay lines of the final layout?",
           "Distance of each tap from the best straight line, in taps. Static timing with extracted wires; two engines, both edges.")
    for c, (corner, name) in enumerate((("typ", "typical, 1.20 V, 25 °C"), ("slow", "slow, 1.08 V, 125 °C"), ("fast", "fast, 1.32 V, −40 °C"))):
        d = data(f"layout/linearity_{corner}.json")
        x0, x1, y0, k = 60 + 276 * c, 292 + 276 * c, 170, 150
        s.text(x0, 84, name, 12, INK, weight=600)
        for v in (-.5, -.25, 0, .25, .5):
            s.line(x0, y0 - v * k, x1, y0 - v * k, AXIS if v == 0 else GRID)
            if c == 0:
                s.text(x0 - 8, y0 - v * k + 4, signed(v, 2) if v else "0", 11, SOFT, "end")
        worst = 0
        for key in d:
            if key.startswith("skew"):
                continue
            y = d[key]
            n = len(y)
            mx, my = (n - 1) / 2, sum(y) / n
            slope = sum((i - mx) * (v - my) for i, v in enumerate(y)) / sum((i - mx) ** 2 for i in range(n))
            r = [(v - (my + slope * (i - mx))) / slope for i, v in enumerate(y)]
            worst = max(worst, *map(abs, r))
            s.path([(x0 + i * (x1 - x0) / 71, y0 - v * k) for i, v in enumerate(r)], BLUE if key.startswith("out") else ORANGE, 1.5)
        for t in (0, 16, 32, 48, 64):
            s.text(x0 + t * (x1 - x0) / 71, 262, str(t), 11, SOFT, "middle")
        s.text(x1, 84, f"worst {worst:.2f}", 12, SOFT, "end")
    s.text(176, 284, "tap", 12, SOFT, "middle")
    s.path([(330, 280), (350, 280)], BLUE)
    s.text(356, 284, "output lines (64 taps in use)", 12)
    s.path([(560, 280), (580, 280)], ORANGE)
    s.text(586, 284, "input lines (72 samples)", 12)
    s.save("linearity.svg")


def blocks():
    s = Svg(880, 400, "Block diagram: two engines with their own memory, queues and delay lines, a crossbar to the pads, and an SPI port for the host")
    FILL, EDGE = "#f4f7fb", "#c9d6e6"

    def box(x, y, w, h, title, sub=(), fill=FILL, accent=None):
        s.rect(x, y, w, h, fill, 6, stroke=accent or EDGE, stroke_width=1.5 if accent else 1)
        s.text(x + w / 2, y + 19, title, 13, INK, "middle", 600)
        for i, t in enumerate(sub):
            s.text(x + w / 2, y + 36 + 15 * i, t, 11, SOFT, "middle")

    box(250, 18, 380, 44, "Host port: SPI on four pins", ("registers, both memories, queues, calibration",))
    s.text(240, 36, "ui5–7, uo7", 11, SOFT, "end")
    s.text(240, 52, "uo6: data is waiting", 11, SOFT, "end")
    for e, x in enumerate((24, 484)):
        s.rect(x, 90, 372, 214, "#ffffff", 8, stroke=AXIS, stroke_width=1)
        s.text(x + 12, 109, f"Engine {e}", 13, INK, weight=600)
        box(x + 12, 118, 112, 72, "SRAM", ("512 × 32 bits:", "256 instructions", "and data"))
        box(x + 136, 118, 112, 72, "Sequencer", ("deadline T, 18.6 bits", "2 cycles per", "instruction"))
        box(x + 260, 118, 100, 72, "Queues", ("4 words each way", "to the host or", "the other engine"))
        box(x + 12, 200, 348, 42, "Serial datapath", ("order, NRZI, stuffing, CRC, Manchester, pairs, 1 or 4 bits",))
        box(x + 12, 252, 170, 42, "Output delay line", ("puts o0 at T, to 1/64 clock",), "#eaf2fd", BLUE)
        box(x + 190, 252, 170, 42, "Input delay line", ("72 samples of i0 per clock",), "#fdf0e9", ORANGE)
        s.arrow(x + 97, 304, x + 97, 330)
        s.arrow(x + 275, 330, x + 275, 304)
        s.arrow(x + 186, 90, x + 186 + (100 if e == 0 else -100), 62, True)
    s.arrow(396, 154, 484, 154, True)
    s.text(440, 146, "words", 11, SOFT, "middle")
    s.arrow(396, 222, 484, 222, True)
    s.text(440, 214, "4 flags", 11, SOFT, "middle")
    box(24, 330, 832, 44, "Crossbar: any engine pin to any pad, or to one of four nets inside the chip",
        ("uio0–7 in and out, uo0–5 out, ui0–4 in; push-pull or open drain for each pin; both engines may share pads",))
    s.text(440, 392, "One counter keeps time for both engines: started together, they stay together to the cycle.", 12, SOFT, "middle")
    s.save("blocks.svg")


def lines():
    s = Svg(880, 470, "How the delay lines work: the output line picks the tap at which a launched edge leaves; the input line samples a wire at 72 instants per clock")

    def cell(x, y, color, fill):
        s.rect(x, y, 30, 22, fill, 3, stroke=color, stroke_width=1.5)
        s.path([(x + 9, y + 16), (x + 13, y + 16), (x + 17, y + 6), (x + 21, y + 6)], color, 1.5)

    def flop(x, y, w=30, h=26, t=None):
        s.rect(x, y, w, h, WHITE, 2, stroke=INK, stroke_width=1.2)
        s.path([(x + w / 2 - 4, y + h), (x + w / 2, y + h - 6), (x + w / 2 + 4, y + h)], INK, 1.2)
        if t is not None:
            s.text(x + w / 2, y + 15, t, 12, INK, "middle", mono=True)

    # --- out
    s.head("Output line: an edge starts with the clock and leaves at its tap")
    y = 66
    s.text(50, y - 8, "launch", 11, SOFT, "middle")
    flop(30, y - 2, 40)
    xs = [94 + 46 * i for i in range(4)] + [292 + 46 * i for i in range(6)] + [628, 674]
    s.line(70, y + 11, xs[9] + 46, y + 11, SOFT, 1.5)
    s.text(xs[9] + 60, y + 14, "· · ·", 14, SOFT, "middle", 600)
    s.line(xs[10] - 24, y + 11, xs[11] + 38, y + 11, SOFT, 1.5)
    for i, x in enumerate(xs):
        cell(x, y, GRAY if i < 4 else BLUE, "#f4f4f4" if i < 4 else "#eaf2fd")
    taps = [xs[4] - 8] + [x + 38 for x in xs[4:]]
    for x in taps:
        s.arrow(x, y + 11, x, y + 62)
    s.text((xs[0] + xs[3] + 30) / 2, y + 42, "4 guard taps: the selector has", 11, SOFT, "middle")
    s.text((xs[0] + xs[3] + 30) / 2, y + 57, "settled before the edge comes", 11, SOFT, "middle")
    s.rect(taps[0] - 16, y + 62, taps[-1] - taps[0] + 32, 28, "#eaf2fd", 6, stroke=BLUE, stroke_width=1.5)
    s.text((taps[0] + taps[-1]) / 2, y + 81, "select 1 of 64", 13, INK, "middle", 600)
    s.arrow(taps[-1] + 16, y + 76, 800, y + 76)
    s.text(806, y + 80, "o0", 13, INK, weight=600, mono=True)
    mid = (taps[0] + taps[-1]) / 2
    s.arrow(mid, y + 128, mid, y + 90)
    s.text(mid, y + 144, "tap = fraction of the deadline × taps per clock + trim, one set for rising and one for falling edges", 12, INK, "middle")
    s.line(20, 232, 860, 232, GRID)

    # --- in
    s.head("Input line: every clock takes a picture of the wire's last clock", y=262)
    y = 300
    s.text(28, y + 15, "i0", 13, INK, weight=600, mono=True)
    xs = [110 + 58 * i for i in range(9)] + [716]
    s.arrow(50, y + 11, 72, y + 11)
    s.line(72, y + 11, xs[8] + 48, y + 11, SOFT, 1.5)
    s.text(xs[8] + 66, y + 14, "· · ·", 14, SOFT, "middle", 600)
    s.line(xs[9] - 26, y + 11, xs[9] + 44, y + 11, SOFT, 1.5)
    for x in xs:
        cell(x, y, ORANGE, "#fdf0e9")
    taps = [xs[0] - 16] + [x + 44 for x in xs]
    bits = "00000111110"
    for x, b in zip(taps, bits):
        s.arrow(x, y + 11, x, y + 42)
        flop(x - 15, y + 42, t=b)
    s.text(taps[0], y + 84, "now", 11, SOFT, "middle")
    s.text(taps[-1], y + 84, "71 taps ago", 11, SOFT, "middle")
    k = (taps[4] + taps[5]) / 2
    s.line(k, y + 40, k, y + 92, ORANGE, 2)
    s.line(taps[0], y + 92, k, y + 92, ORANGE, 2)
    s.text((taps[0] + k) / 2, y + 108, "the wire fell this many taps ago", 11, SOFT, "middle")
    s.text(20, y + 138, "Time of an edge = clock − taps since the edge ÷ taps per clock.", 12, INK)
    s.text(20, y + 156, "Level at any fraction of the last clock = one of the samples.", 12, INK)
    s.save("lines.svg")


def record(path):
    """A VCD of the pads: {wire: [(time in ns, level), ...]}, changes only."""
    names, out, t, unit = {}, {}, 0, 1.0
    with gzip.open(path, "rt") as f:
        for l in f:
            if l[0] == "#":
                t = int(l[1:]) * unit
            elif l[0] in "01":
                w = out[names[l[1:].strip()]]
                if not w or w[-1][1] != int(l[0]):
                    w.append((t, int(l[0])))
            elif l.startswith("$timescale"):
                n, u = re.match(r"\$timescale (\d+) ?(\w+)", l).groups()
                unit = int(n) * {"ps": 1e-3, "ns": 1.0, "us": 1e3, "ms": 1e6}[u]
            elif l.startswith("$var"):
                w = l.split()
                names[w[3]], out[w[4]] = w[4], []
    return out


def piece(rec, wires):
    """A window of the record that shows something: many wires alive, no long silence, uneven intervals."""
    t = {w: [t for t, _ in rec[w][1:]] for w in wires}
    busy = max(wires, key=lambda w: len(t[w]))
    for n in (18,) if len(wires) > 1 else (24, 48, 96):             # a carrier needs more edges until something happens
        n, best = min(n, len(t[busy]) - 1), None
        for i in range(0, len(t[busy]) - n, max(1, (len(t[busy]) - n) // 1000)):
            e = t[busy][i:i + n + 1]
            a, b = e[0], e[-1]
            d = [(q - p) / (b - a) for p, q in zip(e, e[1:])]
            alive = sum(any(a <= x <= b for x in t[w]) for w in wires)
            m = sorted(d)[len(d) // 2] / 2
            kinds = len({(round(x / m), round(y / m)) for x, y in zip(d[::2], d[1::2])}) if len(wires) == 1 else 9
            k = (max(d) < .3, alive, min(kinds, 4), sum(min(4, sum(a <= x <= b for x in t[w])) for w in wires))
            if best is None or k > best[0]:
                best = k, a, b
        k, a, b = best
        if k[0] and k[2] > 1:
            break
    return a - .06 * (b - a), b + .06 * (b - a)


def gallery():
    """The 45 held-out protocols: a piece of every record that sigrok read."""
    root = os.path.join(HERE, "../proto")
    with open(os.path.join(root, "results/board.json")) as f:
        held = sorted((p for p in json.load(f)["protocols"][11:]), key=lambda p: p["name"])
    assert len(held) == 45
    cols, W, H, x0, y0 = 5, 168, 72, 20, 72
    s = Svg(880, y0 + 9 * H + 8, "Pieces of the recorded pads for each of the 45 held-out protocols")
    s.head("The 45 held-out protocols, as they left the FPGA", "A piece of each record that sigrok decoded, and how long it is. Of wide buses, four wires.")
    for i, p in enumerate(held):
        x, y = x0 + i % cols * W, y0 + i // cols * H
        c = p["checks"][0]
        rec = record(os.path.join(root, "results/records", c["record"]))
        wires = [w for w in dict.fromkeys(re.findall(r"=((?:uio|uo|ui)\d)", " ".join(c["decoders"]))) if len(rec[w]) > 2]
        wires = sorted(sorted(wires, key=lambda w: -len(rec[w]))[:4], key=wires.index)
        a, b = piece(rec, wires)
        d = b - a
        size = next(f"{d / k:.{0 if d / k >= 10 else 1}f} {u}" for u, k in (("s", 1e9), ("ms", 1e6), ("µs", 1e3), ("ns", 1)) if d >= k)
        s.text(x, y + 10, p["name"], 11, weight=600)
        s.text(x + W - 18, y + 10, size, 10, SOFT, "end")
        X = lambda t: x + (min(max(t, a), b) - a) / d * (W - 18)
        h = {1: 18, 2: 14, 3: 10, 4: 7}[len(wires)]
        for j, w in enumerate(wires):
            low = y + 18 + (h + 4) * (j + 1) - 4 if len(wires) > 1 else y + 44
            lev = next((v for t, v in reversed(rec[w]) if t <= a), rec[w][0][1])
            pts = [(X(a), low - h * lev)]
            for t, v in rec[w]:
                if a < t < b:
                    pts += [(X(t), low - h * lev), (X(t), low - h * v)]
                    lev = v
            s.path(pts + [(X(b), low - h * lev)], BLUE, 1.3)
    s.save("gallery.svg")


if __name__ == "__main__":
    m = data("fpga/measure.json")
    character(m), subclock(m), linearity(), gallery(), blocks(), lines()
