#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Runs vernier_board.py in MicroPython against the RTL in Verilator: python3 try_it.py

Only the demo board is a mock (mock/): the script, the host library and MicroPython are the real ones.
Needs Verilator 5, and MicroPython for Unix as `micropython` or as the command in $MICROPYTHON."""
import asyncio
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../proto"))
from simlink import SimLink

with tempfile.TemporaryDirectory() as d:                    # the board's file system
    shutil.copytree(os.path.join(HERE, "mock"), d, dirs_exist_ok=True)
    shutil.copy(os.path.join(HERE, "../vernier/host.py"), d)
    shutil.copy(os.path.join(HERE, "vernier_board.py"), d)
    with open(os.path.join(d, "programs.json"), "w") as f:
        subprocess.run([sys.executable, os.path.join(HERE, "pack.py")], stdout=f, check=True)
    os.chmod(d, 0o755)
    chip = SimLink(os.path.join(d, "pads.log"))
    chip.reset()
    cmd = shlex.split(os.environ.get("MICROPYTHON", "micropython").format(dir=d))
    p = subprocess.Popen(cmd + ["vernier_board.py"], cwd=d, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    said = ""
    for line in p.stdout:
        if line.startswith("SPI "):
            p.stdin.write(asyncio.run(chip.xfer(bytes.fromhex(line[4:]))).hex() + "\n")
            p.stdin.flush()
        else:
            print(line, end="")
            said += line
    chip.close()
    ok = p.wait() == 0 and "received b'ier!'" in said and said.count("every deadline met") == 2
    print("PASS" if ok else "FAIL")
    sys.exit(not ok)
