#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""How even are the delay lines of a finished layout?  Static timing, wires included.

    line_linearity.py <run dir, e.g. runs/wokwi> <pdk root> <corner: typ|slow|fast> [--pad N] [--json FILE]

Output lines: for each of the 64 codes, the time from the launch flip-flop through that code's
tap and the selector tree to pad uio_out[N].  Input lines: for each of the 72 samplers, the
arrival of the signal at the flip-flop minus the arrival of its clock, which is the instant
in the past that this sample shows.  Both edges are looked at on their own.

Prints per line and edge: the mean step (one tap), the span in clocks, the worst differential
(DNL) and integral (INL) nonlinearity against the best straight line, in taps and in ps.  The
chip calibrates the slope of that line for each edge, so what is left is its real error.
Also the skew, a constant for each engine and pad: how much later rising edges get there than
falling ones.

Needs OpenSTA (`sta`; LibreLane's container has it)."""
import argparse
import glob
import json
import os
import re
import subprocess
import tempfile

ap = argparse.ArgumentParser()
ap.add_argument("run"), ap.add_argument("pdk"), ap.add_argument("corner", choices=["typ", "slow", "fast"])
ap.add_argument("--pad", type=int, default=0), ap.add_argument("--json"), ap.add_argument("--clock", type=float, default=1e3 / 60)
a = ap.parse_args()
one = lambda pat: glob.glob(pat)[0]
lib = one(f"{a.pdk}/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_{a.corner}_*.lib")
sram = one(f"{a.pdk}/ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram/lib/RM_IHPSG13_1P_512x32_c2_bm_bist_{a.corner}_*.lib")
nl, spef = one(f"{a.run}/final/nl/*.nl.v"), one(f"{a.run}/final/spef/nom/*.spef")
netlist = open(nl).read()

# the first rank of samplers: the flip-flops that drive s1
flop = {}
for m in re.finditer(r"sg13cmos5l_dfrbpq?_\d+ (\S+)\s*\(([^;]*?)\);", netlist):
    q = re.search(r"\.Q\(\\g_e\[(\d)\]\.u_in\.s1\[(\d+)\]\s*\)", m[2])
    if q:
        flop[int(q[1]), int(q[2])] = m[1]
assert len(flop) == 144, len(flop)

esc = lambda s: s.replace("[", "\\[").replace("]", "\\]")
tcl = [f"read_liberty {lib}", f"read_liberty {sram}", f"read_verilog {nl}", "link_design tt_um_conboy_vernier", f"read_spef {spef}",
       "create_clock -name clk -period 1000 [get_ports clk]", "set_propagated_clock [get_clocks clk]"]
PORTS = [f"uio_out[{i}]" for i in range(8)] + [f"uo_out[{i}]" for i in range(6)]
report = "-unconstrained -format full_clock_expanded -digits 4"
for e in (0, 1):
    for edge in ("rise", "fall"):
        for k in range(64):
            pin = esc(f"g_e[{e}].u_out.u_sel.g_a[{k // 4}].m.u_mux/A{k % 4}")
            tcl += [f'puts "BEGIN out {e} {edge} {k}"',
                    f"report_checks {report} -{edge}_through [get_pins {{{pin}}}] -{edge}_to [get_ports {{uio_out[{a.pad}]}}]"]
        for k in range(72):
            tcl += [f'puts "BEGIN in {e} {edge} {k}"',
                    f"report_checks {report} -{edge}_through [get_pins {{{esc(f'g_e[{e}].u_in.u_a.u_inv')}/Y}}] -{edge}_to [get_pins {flop[e, k]}/D]"]
        for port in PORTS:
            tcl += [f'puts "BEGIN pad {e} {edge} {PORTS.index(port)}"',
                    f"report_checks {report} -{edge}_through [get_pins {{{esc(f'g_e[{e}].u_out.u_sel.g_a[0].m.u_mux/A0')}}}] -{edge}_to [get_ports {{{port}}}]"]
    for k in range(72):                         # the clock at each sampler: where its own launch path starts
        tcl += [f'puts "BEGIN clk {e} rise {k}"', f"report_checks {report} -from [get_pins {flop[e, k]}/CLK]"]
with tempfile.NamedTemporaryFile("w", suffix=".tcl", delete=False) as f:
    f.write("\n".join(tcl) + "\n")
r = subprocess.run(["sta", "-exit", f.name], capture_output=True, text=True)
os.unlink(f.name)
if "Error" in r.stdout + r.stderr:
    raise SystemExit("\n".join(l for l in (r.stdout + r.stderr).splitlines() if "Error" in l or "Warning" in l) + "\nafter " + [l for l in r.stdout.splitlines() if l.startswith("BEGIN")][-1])

# every line of a path: delay, time, edge, pin
at, path = {}, None
for line in r.stdout.splitlines():
    if line.startswith("BEGIN"):
        kind, e, edge, k = line.split()[1:]
        path = at[kind, int(e), edge, int(k)] = []
    m = re.match(r"\s+-?[\d.]+\s+(-?[\d.]+) [\^v] (\S+)", line)
    if m and path is not None:
        path.append((m[2], float(m[1])))


def time(path, pin):
    return next(t for p, t in path if p.endswith(pin))


def straight(y):
    """Best straight line through y[0], y[1], ...: offset, slope, distances from it"""
    n = len(y)
    mx, my = (n - 1) / 2, sum(y) / n
    s = sum((i - mx) * (v - my) for i, v in enumerate(y)) / sum((i - mx) ** 2 for i in range(n))
    return my - s * mx, s, [v - (my + s * (i - mx)) for i, v in enumerate(y)]


res = {}
print(f"{a.corner:12} {'edge':5} tap ps  span clocks   DNL taps  INL taps   INL ps")
for e in (0, 1):
    for kind in ("in", "out"):
        for edge in ("rise", "fall"):
            if kind == "out":
                y = [at[kind, e, edge, k][-1][1] - at[kind, e, edge, k][0][1] for k in range(64)]
            else:
                y = []
                for k in range(72):
                    p = at[kind, e, edge, k]
                    y.append(time(p, f"/D") - time(p, "u_a.u_inv/Y") - time(at["clk", e, "rise", k], flop[e, k] + "/CLK"))
            _, s, d = straight(y)
            dnl = max(abs((v - u) / s - 1) for u, v in zip(y, y[1:]))
            inl = max(map(abs, d))
            res[f"{kind}{e}_{edge}"] = y
            print(f"engine {e} {kind:4} {edge:5} {1e3 * s:6.1f}  {(y[-1] - y[0]) / a.clock:8.2f}     {dnl:7.2f}   {inl / s:7.2f}   {1e3 * inl:6.0f}")
# One number per engine and pad: the best straight lines of both edges, at code 0.  The lines are fitted for pad N;
# another pad differs from it only in the last stretch, which code 0 shows as well as any other.
print("rising edges after falling ones, ps, pads " + " ".join(PORTS))
for e in (0, 1):
    fit = straight(res[f"out{e}_rise"])[0] - straight(res[f"out{e}_fall"])[0]
    last = [at["pad", e, "rise", i][-1][1] - at["pad", e, "fall", i][-1][1] for i in range(len(PORTS))]
    skew = res[f"skew{e}"] = [fit + x - last[a.pad] for x in last]
    tap = straight(res[f"out{e}_rise"])[1]
    print(f"engine {e}: " + " ".join(f"{1e3 * x:+5.0f}" for x in skew) + f"   mean {1e3 * sum(skew) / len(skew):+.0f} ({sum(skew) / len(skew) / tap:+.2f} taps)")
if a.json:
    json.dump(res, open(a.json, "w"))
