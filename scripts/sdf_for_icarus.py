#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Make the layout's SDF and netlist usable by Icarus Verilog, wire delays included.

    sdf_for_icarus.py in.sdf in.v out.sdf out.v out.tap

* Icarus crashes on INTERCONNECT (wire) delays, and leaving them out is no option here: the delay
  lines are even only together with their wires.  So every wire delay is added to the paths of the
  cell it leads to, from the pin where it arrives.  For logic cells that is exact.  A flip-flop has
  no path from D, and its clock pin's wire only counts for Q: the last piece of wire into those two
  pins is missing in the instant it samples (for the input lines' samplers that is 1 to 4 ps).
* Drops the SRAM macros' entries: their simulation model has no specify block, and
  Icarus cannot parse their bus-bit paths.
* Renames escaped identifiers (`\\g_e[0].u_in.g_t[9].d.u_dly`) the same way in both
  files: Icarus reads the dots in such SDF instance names as hierarchy.
* Writes the mean delay of a tap (cell and wire) to out.tap, so the tests know what the layout really
  has: output lines, rising and falling edge, then input lines.  Only the cells of the lines count;
  the same cell also serves as a hold-time fix in thousands of other places.
"""
import re
import sys

src_sdf, src_v, dst_sdf, dst_v, dst_tap = sys.argv[1:6]
names = {}


def safe(name):
    s = "esc_" + re.sub(r"\W", "_", name)
    if names.setdefault(s, name) != name:
        sys.exit(f"name clash: {name} and {names[s]}")
    return s


v = open(src_v).read()
v = re.sub(r"\\(\S+)", lambda m: safe(m.group(1)), v)
open(dst_v, "w").write(v)

TRIPLE = r"\((-?[\d.]*):(-?[\d.]*):(-?[\d.]*)\)"
wire = {}                                       # (instance, pin): delay of its wire for a rising and a falling edge
WIRE = re.compile(rf"\s*\(INTERCONNECT \S+ (\S+)\.(\w+) {TRIPLE} {TRIPLE}\)")
with open(src_sdf) as f:
    for line in f:
        if m := WIRE.match(line):
            wire[m[1], m[2]] = float(m[4]), float(m[7])

INVERTS = re.compile(r"sg13\w+?_(inv|nand\d|nor\d|a\d*oi|o\d*ai|a\d+oi|o\d+ai)_\d+$")
MIXED = re.compile(r"sg13\w+?_(nand\db\w*|nor\db\w*|xor\d|xnor\d|mux\d|ebuf\w*|einv\w*)_\d+$")
PATH = re.compile(rf"(.*\(IOPATH )(\(?(?:posedge |negedge )?(\w+)\)?)( \w+ ){TRIPLE} {TRIPLE}(.*)", re.S)


def with_wire(line, ctype, inst):
    """An IOPATH line with the delay of the wire in front of it."""
    m = PATH.match(line)
    if not m or (inst, m[3]) not in wire:
        return line
    r, f_ = wire[inst, m[3]]                    # the output's rise follows the input's rise, its fall, or either
    if MIXED.match(ctype) or "dfr" in ctype or "dlh" in ctype:
        r = f_ = r if m[3] in ("CLK", "GATE") else (r + f_) / 2
    elif INVERTS.match(ctype):
        r, f_ = f_, r
    t = [float(m[k]) + (r if k < 8 else f_) for k in range(5, 11)]
    return f"{m[1]}{m[2]}{m[4]}({t[0]:.4f}:{t[1]:.4f}:{t[2]:.4f}) ({t[3]:.4f}:{t[4]:.4f}:{t[5]:.4f}){m[11]}"


out, block, depth, keep, ctype, inst = [], [], 0, True, "", ""
taps, added = {"u_out": [], "u_in": []}, 0
with open(src_sdf) as f:
    for line in f:
        s = line.strip()
        if "INTERCONNECT" in s or s.startswith(("(VOLTAGE", "(PROCESS", "(TEMPERATURE")):
            continue
        if depth == 0 and s == "(CELL":
            block, depth, keep, ctype, inst = [line], 1, True, "", ""
            continue
        if depth:
            depth += s.count("(") - s.count(")")
            if s.startswith("(INSTANCE"):
                inst = s[len("(INSTANCE"):-1].strip()
                if "\\" in s:
                    line = line.replace(s, f"(INSTANCE {safe(inst.replace(chr(92), ''))})")
            if "CELLTYPE" in s:
                ctype = s.split('"')[1]
                keep = not ctype.startswith("RM_IHPSG13")
            if "(IOPATH" in s:
                new = with_wire(line, ctype, inst)
                added += new != line
                line = new
                if ctype == "sg13cmos5l_dlygate4sd3_1" and (k := re.search(r"g_e.*(u_out|u_in)\\\.g_t.*u_dly", inst)):
                    m = PATH.match(line)
                    taps[k[1]].append((float(m[6]), float(m[9])))
            block.append(line)
            if depth <= 0:
                depth = 0
                if keep and any("IOPATH" in b or "SETUP" in b or "HOLD" in b for b in block):
                    out.extend(block)
            continue
        out.append(line)
open(dst_sdf, "w").writelines(out)
mean = [sum(t[k] for t in taps[line]) / len(taps[line]) for line in ("u_out", "u_in") for k in (0, 1)]
open(dst_tap, "w").write(" ".join(f"{m:.4f}" for m in mean) + "\n")
print(f"{len(wire)} wires, added to {added} paths; one tap out {mean[0]:.4f}/{mean[1]:.4f}, in {mean[2]:.4f}/{mean[3]:.4f} ns "
      f"(rise/fall, {len(taps['u_out'])} and {len(taps['u_in'])} cells)", file=sys.stderr)
