#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Writes the tables of docs/results.md from what run.py recorded: python3 proto/report.py

Reads proto/results/sim.json and board.json, and replaces what stands between the markers
<!-- NAME --> and <!-- /NAME --> in the document.  The rest of the page is written by hand."""
import json
import os
import re
import sys

import bench                                            # noqa: F401  (sets the path)
from protocols import PROTOCOLS
import heldout                                          # noqa: F401  (adds its protocols)

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "../docs/results.md")

DESIGNED = "uart spi i2c ps2 jtag swd onewire ws2812 spdif can usb".split()
KNOWN = {"lpc", "parallel", "dali"}                     # not quite unknown before the freeze: HELDOUT.md
# What the other engine does, where the script also checks what arrived there.  This is our own judge, not sigrok.
OTHER = dict(
    uart="receives the bytes", spi="target: full duplex in modes 0 and 3", i2c="EEPROM: stores and returns the bytes",
    ps2="host: receives the keys", can="receives the frames, CRC checked", usb="host: enumerates the device",
    am230x="host: reads humidity and temperature, checksum checked", i2s="receiver: stores the samples",
    mdio="PHY with 32 registers", microwire="93C66 EEPROM: write, erase, read back", sda2506="the EEPROM: write, read back",
    wiegand="panel: receives the card number", graycode="reader: keeps count", signature="the signature analyser itself",
    cec="a second complete node: receives and acknowledges", dali="lamp: takes levels, answers queries", swim="STM8 target: write, read back",
    lpc="device: stores writes, answers reads", iec="listener: receives every byte with EOI", ieee488="the same listener",
    dsi="dimmer: receives the levels", sdcard_sd="the card: answers with registers and status", avr_pdi="XMEGA device: memory, pointer, key, repeat",
    maple_bus="controller: answers requests", flexray="receiver: both CRCs checked", usb_power_delivery="the other port: receives, answers with GoodCRC")


def load(name):
    with open(os.path.join(HERE, "results", name)) as f:
        r = json.load(f)
    r["by"] = {p["name"]: p for p in r["protocols"]}
    return r


def words(p):
    """Instructions: 'first engine + second engine', one such pair for every set of programs."""
    n = list(p["words"].items())
    if len(n) == 4:
        return f"{n[0][1]} + {n[1][1]}, {n[2][1]} + {n[3][1]}"
    return " + ".join(str(v) for _, v in n)


def doc(name):
    return " ".join(PROTOCOLS[name].__doc__.split())


def items(p):
    return sum(len(c["reads"]) for c in p["checks"])


def stamp(sim, board):
    rows = [("Chip", lambda w: w["chip"]), ("Run at", lambda w: w["date"]), ("Commit", lambda w: f"`{w['commit']}`"),
            ("Changed since the freeze", lambda w: ", ".join(w["changed_since_freeze"]) or "nothing"),
            ("Bitstream, SHA-256", lambda w: f"`{w['bitstream_sha256'][:16]}…`" if "bitstream_sha256" in w else "–"),
            ("Seed of the random data", lambda w: f"`{w['seed'][:12]}…`" if len(w["seed"]) > 12 else w["seed"])]
    a, b = sim["what"], board["what"]
    return "\n".join(["| | Simulation | Board |", "|---|---|---|"] + [f"| {n} | {f(a)} | {f(b)} |" for n, f in rows])


def table(names, sim, board):
    out = ["| Protocol, and what is on the wires | Instructions | Items sigrok read | Simulation | FPGA | The other engine, checked too |", "|---|---|---|---|---|---|"]
    for n in names:
        s, b = sim["by"].get(n), board["by"].get(n)
        ok = lambda p: "not run" if p is None else "pass" if p["ok"] else "**FAIL**"
        mark = " †" if n in KNOWN else ""
        k = f" ‡{s['squeeze']}" if s and s["squeeze"] > 1 else ""
        out.append(f"| `{n}`{mark}<br>{doc(n)} | {words(b or s)} | {items(b or s):,} | {ok(s)}{k} | {ok(b)} | {OTHER.get(n, '')} |")
    return "\n".join(out)


def asked(names, board):
    out = ["| Protocol | Decoders and their options | What was compared | Hints |", "|---|---|---|---|"]
    for n in names:
        seen = []
        for c in board["by"][n]["checks"]:
            hint = [f"record starts at the first edge of {c['trigger']}"] * bool(c["trigger"]) + ["file converted to sigrok's own format first"] * c["session"]
            row = ("<br>".join(f"`{d}`" for d in c["decoders"]), f"`{c['show']}`", ", ".join(hint))
            if row not in seen:
                seen.append(row)
                out.append(f"| {n if len(seen) == 1 else ''} | " + " | ".join(row) + " |")
    return "\n".join(out)


def main():
    sim, board = load("sim.json"), load("board.json")
    held = [n for n in PROTOCOLS if n not in DESIGNED]
    assert len(held) == 45 and len(DESIGNED) == 11, (len(held), len(DESIGNED))
    good = lambda r, names: sum(r["by"][n]["ok"] for n in names if n in r["by"])
    both = [n for n in held if n in OTHER]
    size = sorted(max(w for w in board["by"][n]["words"].values()) for n in held)
    parts = dict(
        stamp=stamp(sim, board),
        score="\n".join([
            "| | Simulation of the RTL | FPGA |", "|---|---|---|",
            f"| Held-out protocols | **{good(sim, held)} of {len(held)}** | **{good(board, held)} of {len(held)}** |",
            f"| Protocols it was designed with | {good(sim, DESIGNED)} of {len(DESIGNED)} | {good(board, DESIGNED)} of {len(DESIGNED)} |"]),
        size=f"The largest program of each held-out protocol has between {size[0]} and {size[-1]} instructions, half of them at most {size[len(size) // 2]}; an engine "
             f"holds 256. For {len(both)} of the 45 the other engine plays the other end, and the script checks what arrived there as well.",
        held=table(sorted(held), sim, board), designed=table(DESIGNED, sim, board), asked=asked(DESIGNED + sorted(held), board))
    with open(PAGE) as f:
        page = f.read()
    for name, text in parts.items():
        page, n = re.subn(rf"(<!-- {name} -->\n).*?(<!-- /{name} -->)", lambda m: m[1] + text + "\n" + m[2], page, flags=re.S)
        assert n == 1, f"docs/results.md needs one pair of markers for '{name}'"
    with open(PAGE, "w") as f:
        f.write(page)
    print(f"held out: {good(sim, held)} and {good(board, held)} of {len(held)}; designed with: {good(sim, DESIGNED)} and {good(board, DESIGNED)} of {len(DESIGNED)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
