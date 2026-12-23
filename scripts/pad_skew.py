#!/usr/bin/env python3
"""Rise/fall delay from the output delay lines to the pads, by static timing.

    pad_skew.py <run dir, e.g. runs/wokwi> <pdk root> <corner: typ|slow|fast>

Writes an OpenSTA script for the final netlist and parasitics, runs `sta` (from
LibreLane's environment), and prints, for a few taps of each engine's output
line, the delay from the tap to the worst pad for a rising and a falling edge.
The difference is the same for every tap: a fixed duty-cycle skew of the path
after the line (multiplexer, buffers, pad output).  test/bench.py's SKEW for
gate-level runs with SDF comes from here.
"""
import glob
import os
import re
import subprocess
import sys
import tempfile

run, pdk, corner = sys.argv[1:4]
lib = glob.glob(f"{pdk}/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_{corner}_*.lib")[0]
sram = glob.glob(f"{pdk}/ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram/lib/RM_IHPSG13_1P_1024x32_c2_bm_bist_{corner}_*.lib")[0]
nl = glob.glob(f"{run}/final/nl/*.nl.v")[0]
spef = glob.glob(f"{run}/final/spef/nom/*.spef")[0]
tcl = [f"read_liberty {lib}", f"read_liberty {sram}", f"read_verilog {nl}",
       "link_design tt_um_conboy_vernier", f"read_spef {spef}"]
for e in (0, 1):
    for k in (0, 32, 63):
        for edge in ("rise", "fall"):
            pin = "{g_e\\[%d\\].u_out.g_t\\[%d\\].d.u_dly/X}" % (e, k)
            tcl += [f'puts "BEGIN {e} {k} {edge}"',
                    f"report_checks -unconstrained -{edge}_through [get_pins {pin}] "
                    "-to [get_ports uio_out*] -format full -digits 3"]
with tempfile.NamedTemporaryFile("w", suffix=".tcl", delete=False) as f:
    f.write("\n".join(tcl) + "\n")
out = subprocess.run(["sta", "-exit", f.name], capture_output=True, text=True).stdout
os.unlink(f.name)

res, cur, a0 = {}, None, None
for line in out.splitlines():
    if line.startswith("BEGIN"):
        cur, a0 = tuple(line.split()[1:]), None
        continue
    m = re.match(r"\s+[\d.-]+\s+([\d.-]+)\s+[\^v]\s+(\S+)", line)
    if m and cur:
        t, pin = float(m.group(1)), m.group(2)
        if pin.endswith("u_dly/X"):
            a0 = t
        elif pin.startswith("uio_out") and a0 is not None:
            res[cur] = (pin, t - a0)
            cur = None
for e in ("0", "1"):
    for k in ("0", "32", "63"):
        (pr, r), (pf, f_) = res[(e, k, "rise")], res[(e, k, "fall")]
        print(f"engine {e} tap {k:>2}: rise {r:.3f} ns ({pr}), fall {f_:.3f} ns ({pf}), skew {r - f_:+.3f} ns")
