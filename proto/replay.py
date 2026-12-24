#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Judge the recorded pads again: no chip, no board and no simulator needed, only sigrok-cli.

    python3 proto/replay.py [proto/results/board.json] [name ...]

run.py --json FILE --keep DIR kept what the chip's pads did on the FPGA, with the decoders that were asked and what they
read.  This runs the same decoders on the same records and compares.  The records are ordinary VCD files (gunzip
them): PulseView or GTKWave shows them."""
import argparse
import gzip
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../sw"))
from vernier.wave import sigrok

ap = argparse.ArgumentParser()
ap.add_argument("results", nargs="?", default=os.path.join(HERE, "results/board.json"))
ap.add_argument("names", nargs="*")
ap.add_argument("--records", help="directory of the records; default: next to the results")
a = ap.parse_args()
where = a.records or os.path.join(os.path.dirname(a.results), "records")
with open(a.results) as f:
    res = json.load(f)
good = total = 0
for p in res["protocols"]:
    if a.names and p["name"] not in a.names:
        continue
    for c in p["checks"]:
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "pads.vcd")
            with gzip.open(os.path.join(where, c["record"])) as f, open(path, "wb") as g:
                g.write(f.read())
            got = [text for _, text in sigrok(path, *c["decoders"], show=c["show"], session=c["session"])]
        same = got == c["reads"]
        total, good = total + 1, good + same
        print(f"{'same' if same else 'DIFFERENT':9} {p['name']:18} {len(got):5} items   {' '.join(c['decoders'])[:90]}")
print(f"{good} of {total} records read the same ({res['what']['chip']}, {res['what']['date']}, commit {res['what']['commit']})")
sys.exit(good != total)
