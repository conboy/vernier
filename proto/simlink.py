# SPDX-License-Identifier: Apache-2.0
"""The chip's RTL in Verilator behind the same interface as the FPGA board (fpga/link.py).

About 1 ms of chip time per second: 200 times faster than Icarus, so slow protocols run in real time.
`python3 simlink.py` builds the simulator (needs Verilator 5 and a C++ compiler)."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = [os.path.join(HERE, "../src", f"{f}.v") for f in ("project", "vn_engine", "vn_lines", "vn_mem", "vn_fifo", "vn_spi")]
SRAM = [os.path.join(HERE, "../test/sram_model", f"RM_IHPSG13_1P_{f}_bm_bist.v") for f in ("512x32_c2", "core_behavioral")]
EXE = os.path.join(HERE, "build/Vsimtop")


def build():
    files = [os.path.join(HERE, "simtop.v")] + SRC + SRAM
    if os.path.exists(EXE) and all(os.path.getmtime(f) < os.path.getmtime(EXE) for f in files + [__file__]):
        return
    cmd = ["verilator", "--binary", "--timing", "-O3", "-Wno-fatal", "-Wno-lint", "--top-module", "simtop",
           "-DSIM_RTL", "-DFUNCTIONAL", "-DSIM", "-I" + os.path.join(HERE, "../src"), "-j", "4",
           "-MAKEFLAGS", "OPT_FAST=-O3 OPT_SLOW=-O1 OPT_GLOBAL=-O2", "-Mdir", os.path.dirname(EXE)]
    r = subprocess.run(cmd + files, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode:
        sys.exit(r.stdout)


class SimLink:
    def __init__(self, log):
        build()
        self.log = os.path.abspath(log)
        self.p = subprocess.Popen([EXE, "+log=" + self.log], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)

    def cmd(self, line):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()
        r = self.p.stdout.readline().strip()
        if not r or r[0] == "?":
            raise RuntimeError(f"simulator: {r!r} to {line[:80]!r}")
        return r

    async def xfer(self, data):
        return bytes.fromhex(self.cmd("x " + bytes(data).hex()))

    async def wait(self, ns):
        self.cmd(f"w {ns:.3f}")

    def reset(self):
        self.cmd("r")

    def drive(self, oe=0, level=0xFF, ui=0x1F, down=0, loop=0):
        """The outside world: which uio pads it drives and to what level; ui0-4; which uio pads
        have a pull-down instead of a pull-up; whether uo0-4 come back in on ui0-4."""
        self.cmd(f"d {oe:x} {level:x} {ui:x} {down:x} {int(loop)}")

    def events(self):
        """[(time in ps, levels of uio0-7, uo0-5, ui0-1)]"""
        end = int(self.cmd("l"))
        with open(self.log) as f:
            ev = [(int(t), int(v, 16)) for t, v in (l.split() for l in f)]
        return ev + [(end, ev[-1][1])]

    def close(self):
        self.p.stdin.close()
        self.p.wait()


if __name__ == "__main__":
    build()
    print(EXE)
