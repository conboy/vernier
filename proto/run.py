#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Runs the protocols of protocols.py on the chip, and has sigrok read back what it did.

    python3 proto/run.py [name ...]                          the RTL in Verilator
    python3 proto/run.py --board fpga/build/s1.bit [name ...]    the FPGA (loads the bitstream first)
    ... --json RESULTS.json --keep DIR         also keep what was recorded; replay.py reads it again

Needs sigrok-cli (or VN_SIGROK, see sw/vernier/wave.py) and Verilator 5."""
import argparse
import asyncio
import concurrent.futures as cf
import hashlib
import json
import os
import subprocess
import sys
import time
import traceback

import bench
from protocols import PROTOCOLS
import heldout


def frozen():
    """The files that changed since the freeze (HELDOUT.md): there must be none."""
    changed = []
    for line in open(os.path.join(bench.HERE, "frozen.sha256")):
        want, path = line.split()
        if path.endswith(".bit") and not os.path.exists(os.path.join(bench.HERE, path)):
            continue                                    # build products are not in the repository
        with open(os.path.join(bench.HERE, path), "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() != want:
                changed.append(path)
    return changed


def run(name, seed, board, lazy=0, keep=None):
    f = PROTOCOLS[name]
    b = (bench.BoardBench if board else bench.SimBench)(name, seed)
    b.lazy, b.keep = lazy, keep
    t = time.time()

    async def go():
        await b.open()
        try:
            await f(b)
            await b.on_time()
        except Exception:
            await b.dump()
            raise
    try:
        asyncio.run(go())
        ok, why = True, ""
    except Exception as e:
        ok, why = False, "".join(traceback.format_exception(e)[-3:])
    finally:
        if hasattr(b, "link"):
            b.close()
    return dict(name=name, ok=ok, why=why, words=b.words, notes=b.said, squeeze=b.K, seconds=round(time.time() - t, 1), checks=b.checks)


def about(a):
    """What ran: enough to repeat it."""
    git = lambda *c: subprocess.run(["git", "-C", bench.HERE, *c], capture_output=True, text=True).stdout.strip()
    d = dict(date=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), commit=git("describe", "--always", "--abbrev=12", "--dirty"),
             chip="FPGA" if a.board else "RTL in Verilator", seed=a.seed, slow_host_us=a.lazy, changed_since_freeze=frozen())
    if a.board:
        with open(a.board, "rb") as f:
            d["bitstream_sha256"] = hashlib.sha256(f.read()).hexdigest()
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*")
    ap.add_argument("--board", metavar="BITSTREAM")
    with open(os.path.join(bench.HERE, "FREEZE")) as f:
        ap.add_argument("--seed", default=f.read().strip(), help="random payloads depend on it; default: the freeze commit")
    ap.add_argument("-j", type=int, default=os.cpu_count() // 2)
    ap.add_argument("--json", help="write the results there")
    ap.add_argument("--keep", metavar="DIR", help="keep every record of the pads there, for replay.py")
    ap.add_argument("--lazy", type=float, default=0, metavar="US", help="a slow host: pauses of up to US microseconds between words")
    a = ap.parse_args()
    names, what = a.names or list(PROTOCOLS), about(a)
    if frozen():
        print("CHANGED SINCE THE FREEZE:", *frozen())
    if a.keep:
        os.makedirs(a.keep, exist_ok=True)
    if a.board:
        board = bench.Board(a.board)
        try:
            res = [show(run(n, a.seed, True, a.lazy * 1e-6, a.keep)) for n in names]
        finally:
            board.close()
    else:
        import simlink
        simlink.build()
        with cf.ProcessPoolExecutor(a.j) as ex:
            res = [show(r) for r in ex.map(run, names, *zip(*[(a.seed, False, a.lazy * 1e-6, a.keep)] * len(names)))]
    if a.json:
        with open(a.json, "w") as f:
            f.write('{"what": ' + json.dumps(what, indent=1) + ',\n "protocols": [\n' + ",\n".join(map(json.dumps, res)) + "\n]}\n")
    bad = [r["name"] for r in res if not r["ok"]]
    print(f"{len(res) - len(bad)} of {len(res)} protocols pass" + (": not " + ", ".join(bad) if bad else ""))
    return bool(bad)


def show(r):
    w = ", ".join(f"{k} {n}" for k, n in r["words"].items())
    print(f"{'pass' if r['ok'] else 'FAIL'}  {r['name']:12} {r['seconds']:5.1f} s   words: {w}")
    for n in r["notes"]:
        print("          ", n)
    if not r["ok"]:
        print("          ", r["why"].strip().replace("\n", "\n           "))
    sys.stdout.flush()
    return r


if __name__ == "__main__":
    sys.exit(main())
