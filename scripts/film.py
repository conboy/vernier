#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The held-out protocols as a film, from the records made on the FPGA: python3 scripts/film.py [name ...]

Writes docs/img/film.gif; with names, one still per protocol next to it instead (still-NAME.png).  Nothing in it is
drawn by hand: a waveform is a piece of proto/results/records, and the boxes under it are what sigrok's decoder
says about the record, where it says it.  Needs Pillow and sigrok-cli (or VN_SIGROK, see sw/vernier/wave.py)."""
import bisect
import gzip
import json
import os
import re
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../sw")]
from figures import AXIS, BLUE, GRID, IMG, INK, SOFT, WHITE, record    # noqa: E402
from vernier.wave import command, sigrok                               # noqa: E402

W, H, Z = 960, 540, 2                                   # drawn at twice the size, then made smaller: smooth lines
LEFT, RIGHT, TOP, BOTTOM = 110, 924, 172, 372           # where the waveform goes
ROWS, ROW = 3, 30                                       # rows of readings under it
BOX = "#e6f0fc"
SWEEP, STEP, HOLD = 9, 80, 760                          # frames per protocol, ms per frame, ms at the end


def font(size, bold=False, mono=False, cache={}):
    k = size, bold, mono
    if k not in cache:
        names = ["NotoSansMono-Regular.ttf", "DejaVuSansMono.ttf"] if mono else \
            ["NotoSans-Bold.ttf", "DejaVuSans-Bold.ttf"] if bold else ["NotoSans-Regular.ttf", "DejaVuSans.ttf"]
        for n in names:
            try:
                cache[k] = ImageFont.truetype(n, size * Z)
                break
            except OSError:
                pass
    return cache[k]


class Frame:
    def __init__(self, base=None):
        self.im = base.copy() if base else Image.new("RGB", (W * Z, H * Z), WHITE)
        self.d = ImageDraw.Draw(self.im)
        if not base:
            self.box(.5, .5, W - .5, H - .5, WHITE, GRID, 6)        # the same frame as the other figures

    def text(self, x, y, s, size=15, color=INK, anchor="ls", **f):
        self.d.text((x * Z, y * Z), s, fill=color, font=font(size, **f), anchor=anchor)

    def line(self, pts, color, width):
        self.d.line([(x * Z, y * Z) for x, y in pts], fill=color, width=round(width * Z), joint="curve")

    def box(self, x0, y0, x1, y1, fill, outline=None, r=4):
        self.d.rounded_rectangle((x0 * Z, y0 * Z, x1 * Z - 1, y1 * Z - 1), r * Z, fill=fill, outline=outline, width=Z)

    def done(self):
        return self.im.resize((W, H), Image.LANCZOS)


def width(s, size=15, **f):
    return font(size, **f).getlength(s) / Z


def span(d):
    return next(f"{d / k:.{0 if d / k >= 10 else 1}f} {u}" for u, k in (("s", 1e9), ("ms", 1e6), ("µs", 1e3), ("ns", 1)) if d >= k)


def long_names():
    """What sigrok calls its protocols."""
    r = subprocess.run([c.replace("{dir}", "/tmp") for c in command()] + ["-L"], capture_output=True, text=True, check=True)
    return {m[1]: m[2] for m in re.finditer(r"^\s+(\w+)\s+(\S.*?)\s*$", r.stdout.partition("protocol decoders")[2], re.M)}


class Card:
    """One protocol: a piece of its record and sigrok's readings in it."""

    def __init__(self, p, root):
        self.name, self.words = p["name"], sum(p["words"].values())
        c = p["checks"][0]
        path = os.path.join(root, "results/records", c["record"])
        self.rec = record(path)
        with tempfile.TemporaryDirectory() as d:
            vcd = os.path.join(d, "pads.vcd")
            with gzip.open(path) as f, open(vcd, "wb") as g:
                raw = f.read()
                g.write(raw)
            ann = sigrok(vcd, *c["decoders"], show=c["show"], samples=True, session=c["session"])
        n, u = re.search(rb"\$timescale (\d+) ?(\w+)", raw).groups()
        unit = int(n) * {b"ps": 1e-3, b"ns": 1.0, b"us": 1e3, b"ms": 1e6}[u]
        assert [t for *_, t in ann] == c["reads"]       # the same as on the day of the record
        self.ann = list(dict.fromkeys((a * unit, b * unit, t) for a, b, _, t in ann if a < b and t.strip()))
        self.wires = {}                                 # pad: what the decoder calls it
        for k, w in re.findall(r"(\w+)=((?:uio|uo|ui)\d)", " ".join(c["decoders"])):
            if len(self.rec[w]) > 2:
                self.wires.setdefault(w, k)
        self.edges = {w: [t for t, _ in self.rec[w][1:]] for w in self.wires}
        self.a, self.b = self.window()

    def inside(self, w, a, b):
        return bisect.bisect_right(self.edges[w], b) - bisect.bisect_left(self.edges[w], a)

    def rows(self, a, b):
        """The readings between a and b, in rows: [(row, start, end, text, fits)]"""
        out, end = [], [0.0] * ROWS
        for s, e, t in self.ann:
            if s >= b or e <= a or (e - s) > 4 * (b - a):
                continue
            x0, x1 = (LEFT + (min(max(v, a), b) - a) / (b - a) * (RIGHT - LEFT) for v in (s, e))
            r = next((r for r in range(ROWS) if end[r] <= x0 + .5), None)
            if r is not None:
                end[r] = x1
                out.append((r, x0, x1, t, s >= a and e <= b and width(t) < x1 - x0 - 6))
        return out

    def window(self):
        """The piece to show: readings that fit in their boxes, edges that can be told apart, no long silence."""
        busy = max(self.wires, key=lambda w: len(self.edges[w]))
        best = None
        for i in range(0, len(self.ann), max(1, len(self.ann) // 150)):
            for n in range(1, 9):
                part = self.ann[i:i + n]
                if len(part) < n:
                    break
                a, b = min(p[0] for p in part), max(p[1] for p in part)
                a, b = a - .04 * (b - a), b + .04 * (b - a)
                t = self.edges[busy][bisect.bisect_left(self.edges[busy], a):bisect.bisect_right(self.edges[busy], b)]
                if not t:
                    continue
                gaps = [q - p for p, q in zip([a, *t], [*t, b])]
                e = sum(g > (b - a) / 300 for g in gaps)    # a burst of a carrier counts as one edge
                rows = self.rows(a, b)
                whole = sum(r[4] for r in rows) / n
                texts = {r[3] for r in rows if r[4]}
                texts = min(len(texts), 5) + .3 * min(sum(any(c.isdigit() for c in t) for t in texts), 5)
                alive = sum(self.inside(w, a, b) > 0 for w in self.wires) / len(self.wires)
                k = texts + 2 * whole + 2 * alive - (e < 8) - max(0, e - 70) / 40 - 3 * max(0, max(gaps) / (b - a) - .3)
                if best is None or k > best[0]:
                    best = k, a, b
        return best[1:]

    def draw(self, base, part):
        """The card with the pen at `part` of the window."""
        f = Frame(base)
        a, b = self.a, self.b
        pen = a + part * (b - a)
        X = lambda t: LEFT + (min(max(t, a), b) - a) / (b - a) * (RIGHT - LEFT)
        n = len(self.wires)
        pitch = min(64, (BOTTOM - TOP) / n)
        top = TOP + ((BOTTOM - TOP) - n * pitch) / 2
        h = pitch * (.62 if n > 1 else .9)
        for j, w in enumerate(self.wires):
            low = top + pitch * (j + 1) - (pitch - h) / 2
            f.text(LEFT - 12, low - h / 2 + 5, self.wires[w], 13 if pitch > 20 else 11, SOFT, "rs", mono=True)
            i = bisect.bisect_right(self.rec[w], (a, 2))
            lev = self.rec[w][i - 1][1] if i else 1
            pts = [(X(a), low - h * lev)]
            while i < len(self.rec[w]) and self.rec[w][i][0] < pen:
                t, v = self.rec[w][i]
                pts += [(X(t), low - h * lev), (X(t), low - h * v)]
                lev, i = v, i + 1
            f.line(pts + [(X(pen), low - h * lev)], BLUE, 1.6 if n < 6 else 1.2)
        for r, x0, x1, t, fits in self.rows(a, b):
            if x1 > X(pen) + .5 or x1 - x0 < 3:
                continue
            y = BOTTOM + 18 + r * ROW
            f.box(x0 + .75, y, x1 - .75, y + ROW - 6, BOX, BLUE)
            while t and width(t) > x1 - x0 - 6:
                t = t[:-2] + "…" if len(t) > 2 else ""
            f.text((x0 + x1) / 2, y + 17.5, t, 15, anchor="ms")
        if part < 1:
            f.line([(X(pen), TOP - 8), (X(pen), BOTTOM + 8)], AXIS, 1)
        return f.done()


def base(card, title, i, n):
    """What stays the same while a card is on."""
    f = Frame()
    f.text(36, 42, "Vernier on an FPGA, one program after another", 15, SOFT)
    f.text(W - 36, 42, f"{i + 1} of {n}", 15, SOFT, "rs")
    size = next(s for s in (32, 28, 24) if width(title, s, bold=True) < W - 72)
    f.text(36, 98, title, size, bold=True)
    f.text(36, 130, f"{card.words} instructions of firmware", 17, INK)
    f.text(W - 36, 130, f"{span(card.b - card.a)} shown", 15, SOFT, "rs")
    f.text(LEFT - 12, BOTTOM + 35, "sigrok", 13, SOFT, "rs", mono=True)
    w = (W - 72) / n
    for k in range(n):
        f.box(36 + k * w + 1.5, 504, 36 + (k + 1) * w - 1.5, 512, BLUE if k <= i else GRID, r=2)
    return f.im


def slide(lines):
    f = Frame()
    for x, y, s, size, color, bold in lines:
        f.text(x, y, s, size, color, bold=bold)
    return f.done()


def main(names):
    root = os.path.join(HERE, "../proto")
    with open(os.path.join(root, "results/board.json")) as f:
        held = json.load(f)["protocols"][11:]
    assert len(held) == 45 and all(p["ok"] for p in held)
    title = long_names()
    title = {p["name"]: title.get(p["name"]) or title[p["checks"][0]["decoders"][-1].split(":")[0]] for p in held}
    held.sort(key=lambda p: title[p["name"]].lower())
    if names:
        for i, p in enumerate(held):
            if p["name"] in names:
                c = Card(p, root)
                c.draw(base(c, title[p["name"]], i, 45), 1).save(os.path.join(IMG, f"still-{p['name']}.png"))
        return
    frames = [(slide([(80, 200, "One chip, 45 protocols that it was not designed for", 32, INK, True),
                      (80, 262, "The design was frozen first. Everything after that is firmware.", 20, INK, False),
                      (80, 316, "A logic analyser beside the chip in the FPGA recorded each waveform.", 20, SOFT, False),
                      (80, 346, "The boxes under it are what sigrok's decoder reads there.", 20, SOFT, False)]), 4200)]
    for i, p in enumerate(held):
        c = Card(p, root)
        b = base(c, title[p["name"]], i, 45)
        frames += [(c.draw(b, (k + 1) / SWEEP), STEP if k < SWEEP - 1 else HOLD) for k in range(SWEEP)]
        print(p["name"], end=" ", flush=True)
    frames.append((slide([(80, 200, "45 of 45, each read back without a mistake", 32, INK, True),
                          (80, 262, "The same bitstream from the first to the last.", 20, INK, False),
                          (80, 316, "Not shown: 11 protocols that it was designed for,", 20, SOFT, False),
                          (80, 346, "and 6 that a random generator made up.", 20, SOFT, False)]), 5000))
    rgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
    ramp = [(INK, WHITE, 8), (SOFT, WHITE, 8), (BLUE, WHITE, 8), (INK, BOX, 8), (BLUE, BOX, 4), (GRID, WHITE, 2), (AXIS, WHITE, 2)]
    pal = Image.new("P", (1, 1))                        # one palette for all: the colours, and the steps between them
    pal.putpalette([round(a + (b - a) * i / n) for c, d, n in ramp for i in range(n + 1) for a, b in zip(rgb(c), rgb(d))])
    ims = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f, _ in frames]
    out = os.path.join(IMG, "film.gif")
    ims[0].save(out, save_all=True, append_images=ims[1:], duration=[d for _, d in frames], loop=0, optimize=False)
    print(f"\n{out}: {len(ims)} frames, {sum(d for _, d in frames) / 1000:.0f} s, {os.path.getsize(out) / 1e6:.1f} MB")


if __name__ == "__main__":
    main(sys.argv[1:])
