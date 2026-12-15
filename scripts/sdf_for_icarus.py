#!/usr/bin/env python3
"""Make the layout's SDF and netlist usable by Icarus Verilog.

    sdf_for_icarus.py in.sdf in.v out.sdf out.v out.tap

* Keeps every standard cell's delays.  Drops the INTERCONNECT (wire) delays, which
  need -ginterconnect, and that crashes Icarus; static timing covers them.
* Drops the SRAM macros' entries: their simulation model has no specify block, and
  Icarus cannot parse their bus-bit paths.
* Renames escaped identifiers (`\\g_e[0].u_in.g_t[9].d.u_dly`) the same way in both
  files: Icarus reads the dots in such SDF instance names as hierarchy.
* Writes the mean rise and fall delay of the delay-line cell (sg13cmos5l_dlygate4sd3_1)
  to out.tap, so the tests know what tap delay the layout really has.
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

out, block, depth, keep, ctype = [], [], 0, True, ""
rise, fall = [], []
with open(src_sdf) as f:
    for line in f:
        s = line.strip()
        if "INTERCONNECT" in s or s.startswith(("(VOLTAGE", "(PROCESS", "(TEMPERATURE")):
            continue
        if depth == 0 and s == "(CELL":
            block, depth, keep, ctype = [line], 1, True, ""
            continue
        if depth:
            if s.startswith("(INSTANCE") and "\\" in s:
                inst = s[len("(INSTANCE"):-1].strip().replace("\\", "")
                line = line.replace(s, f"(INSTANCE {safe(inst)})")
            if "CELLTYPE" in s:
                ctype = s.split('"')[1]
                keep = not ctype.startswith("RM_IHPSG13")
            if ctype == "sg13cmos5l_dlygate4sd3_1" and s.startswith("(IOPATH"):
                r, f_ = re.findall(r"\(([\d.]+):([\d.]+):([\d.]+)\)", s)[:2]
                rise.append(float(r[1]))
                fall.append(float(f_[1]))
            block.append(line)
            depth += s.count("(") - s.count(")")
            if depth <= 0:
                depth = 0
                if keep and any("IOPATH" in b or "SETUP" in b or "HOLD" in b for b in block):
                    out.extend(block)
            continue
        out.append(line)
open(dst_sdf, "w").writelines(out)
open(dst_tap, "w").write(f"{sum(rise) / len(rise):.4f} {sum(fall) / len(fall):.4f}\n")
