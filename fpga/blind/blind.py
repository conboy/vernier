#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Protocols nobody chose, drawn at random, to be implemented in firmware on frozen RTL.

    python3 blind.py spec SEED              print the specification
    python3 blind.py run SEED FIRMWARE.vs   judge firmware on the FPGA board (OpenOCD running)

The host may hand the chip an address and a payload and nothing else: framing, checks, scrambling,
stuffing and line coding all happen in the engine.  Every run is appended to log.txt."""
import asyncio
import hashlib
import os
import random
import secrets
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOL = 5.0                                       # ns, on every interval between edges


def draw(seed):
    r = random.Random(f"vernier-blind-{seed}")
    p = dict(T=r.randrange(4000, 16000) / 1000, idle=r.randrange(2),
             pre=r.choice([0, r.randrange(2, 7)]), brk=r.randrange(10, 37) / 4, delim=r.randrange(4, 17) / 4,
             code=r.choice(["pwm", "distance", "bmc", "miller", "ppm4", "toggle0"]),
             abits=r.randrange(5, 13), lbits=r.randrange(3, 6), bias=r.randrange(2), len_first=r.randrange(2),
             msb=r.randrange(2), gap=r.randrange(8, 30))
    a, b = sorted(r.sample(range(3, 14), 2))
    p["short"], p["long"] = a / 16, b / 16
    p["swap"] = r.randrange(2)                  # which bit value gets the short one
    n = r.randrange(5, 17)
    p["crc"] = (n, r.randrange(1 << n) | 1, r.choice([0, (1 << n) - 1]), r.choice([0, (1 << n) - 1]))
    n = r.randrange(7, 12)
    p["lfsr"] = r.choice([None, (n, sorted({0, *r.sample(range(1, n), r.choice([1, 3]))}), r.randrange(1, 1 << n))])
    p["stuff"] = r.randrange(3, 8) if p["code"] == "toggle0" else r.choice([0, r.randrange(3, 8)])
    return p


def spec(p):
    act, idl = ("low", "high") if p["idle"] else ("high", "low")
    n, poly, init, xo = p["crc"]
    order = "most" if p["msb"] else "least"
    ln = f"{p['lbits']}-bit length (number of payload bytes{', minus one' if p['bias'] else ''})"
    ad = f"{p['abits']}-bit address"
    o = [f"T = {p['T']:.3f} us. The line idles {idl}; 'active' is {act}.", "",
         "SYNC"]
    if p["pre"]:
        o.append(f"  {p['pre']} pulses, each active for T/2 then idle for T/2.")
    o += [f"  Active for {p['brk']} T, then idle for {p['delim']} T.", "",
          "BITS, in this order", f"  {ln if p['len_first'] else ad}", f"  {ad if p['len_first'] else ln}",
          "  payload, 1 to 6 bytes", f"  {n}-bit CRC",
          f"  Address, length and each payload byte go {order} significant bit first.",
          f"  CRC: polynomial 0x{poly:X} (x^{n} implied), register starts at 0x{init:X}, over all bits before it in the",
          f"  order sent, shifting left; the result is XORed with 0x{xo:X} and sent most significant bit first.", ""]
    if p["lfsr"]:
        m, taps, s = p["lfsr"]
        o += ["SCRAMBLING", f"  All bits above, CRC included, are XORed with a {m}-bit LFSR that starts each frame at 0x{s:X}.",
              f"  Its output is bit 0. After each bit, the XOR of bits {', '.join(map(str, taps))} enters at bit {m - 1} as the rest shifts right.", ""]
    if p["stuff"]:
        o += ["STUFFING", f"  After {p['stuff']} equal bits in a row (after any scrambling) the opposite bit is inserted. The inserted bit counts",
              "  as the first of the next run. This also applies after the last bit of the CRC.", ""]
    s, l = (p["short"], p["long"])
    z, w = (l, s) if p["swap"] else (s, l)
    o += ["LINE CODE", {
        "pwm": f"  Each bit takes T: active for {z} T if 0, {w} T if 1, then idle for the rest.",
        "distance": f"  Each bit is active for T/4, then idle for {z} T if 0, {w} T if 1.",
        "bmc": "  Each bit takes T. The line toggles at the start of every bit, and again in the middle if the bit is 1.",
        "miller": "  Each bit takes T. A 1 toggles the line in the middle of the bit. A 0 that follows a 0 toggles it at the start.\n"
                  "  Anything else does not toggle; the first bit has no predecessor and counts as following a 1.",
        "ppm4": "  Two bits form a symbol of four slots of T/2; the bit sent first is the high bit of a number 0 to 3. The line is\n"
                "  active in the slot of that number and idle in the others. An odd bit count is padded with a 0.",
        "toggle0": "  Each bit takes T. The line toggles at the start of a 0 and holds for a 1."}[p["code"]], "",
          "END", f"  The line is idle from the end of the last bit, for at least {p['gap']} T before the next frame.", "",
          f"Every interval between two edges must be within {TOL:.0f} ns."]
    return "\n".join(o)


def bits_of(v, n, msb):
    b = [v >> i & 1 for i in range(n)]
    return b[::-1] if msb else b


def encode(p, addr, data):
    """The judge's own encoder: edge times in ns from the first edge, and the end of the frame."""
    a, l = bits_of(addr, p["abits"], p["msb"]), bits_of(len(data) - p["bias"], p["lbits"], p["msb"])
    b = l + a if p["len_first"] else a + l
    for d in data:
        b += bits_of(d, 8, p["msb"])
    n, poly, c, xo = p["crc"]
    for x in b:
        top = c >> n - 1 ^ x
        c = c << 1 & (1 << n) - 1 ^ (poly if top else 0)
    b += bits_of(c ^ xo, n, 1)
    if p["lfsr"]:
        n, taps, s = p["lfsr"]
        for i in range(len(b)):
            b[i] ^= s & 1
            s = s >> 1 | (sum(s >> t for t in taps) & 1) << n - 1
    if p["stuff"]:
        o, run, last = [], 0, None
        for x in b:
            o.append(x)
            run, last = (run + 1 if x == last else 1), x
            if run == p["stuff"]:
                o.append(1 - x)
                run, last = 1, 1 - x
        b = o
    seg = [(1, .5), (0, .5)] * p["pre"] + [(1, p["brk"]), (0, p["delim"])]
    lv, prev = 0, 1
    if p["code"] == "ppm4":
        b += [0] * (len(b) % 2)
        for i in range(0, len(b), 2):
            seg += [(int(k == b[i] * 2 + b[i + 1]), .5) for k in range(4)]
    else:
        for x in b:
            w = p["short"] if x == p["swap"] else p["long"]
            if p["code"] == "pwm":
                seg += [(1, w), (0, 1 - w)]
            elif p["code"] == "distance":
                seg += [(1, .25), (0, w)]
            else:
                lv ^= {"bmc": 1, "miller": int(x == 0 and prev == 0), "toggle0": 1 - x}[p["code"]]
                seg.append((lv, .5))
                lv ^= {"bmc": x, "miller": x, "toggle0": 0}[p["code"]]
                seg.append((lv, .5))
                prev = x
    e, t, cur = [], 0, 0
    for v, d in seg:
        if v != cur:
            e.append(t * p["T"] * 1000)
            cur = v
        t += d
    if cur:
        e.append(t * p["T"] * 1000)
    return e, t * p["T"] * 1000


def judge(p, frames, edges):
    """One verdict per frame; the gap counts against the later frame."""
    verdict, i, end = [], 0, None
    for f in frames:
        want, length = encode(p, *f)
        got = edges[i:i + len(want)]
        ok = len(got) == len(want) and all(abs(b - a - d + c) <= TOL for a, b, c, d in zip(got, got[1:], want, want[1:]))
        if ok and end is not None:
            ok = got[0] - end >= p["gap"] * p["T"] * 1000 - TOL
        if ok:
            end = got[0] + length
        verdict.append(ok)
        i += len(want)
    if len(edges) != i:
        verdict[-1] = False
    return verdict


async def run(seed, path):
    sys.path.insert(0, os.path.join(HERE, ".."))
    from hw_test import assemble, reset
    from link import JtagLink
    from dali_test import CAPTURE
    p, src = draw(seed), open(path).read()
    link = JtagLink()
    link.connect()
    v = await reset(link)
    r, total, good = random.Random(secrets.randbits(64)), 0, 0
    prog = assemble(src)
    dump = []
    for k in range(20):
        frames = [(r.randrange(1 << p["abits"]), r.randbytes(r.randrange(1, 7))) for _ in range(2)]
        if k < 2:                               # extremes: long runs for the stuffing
            frames = [((1 << p["abits"]) - 1 if k else 0, bytes([255 * k]) * n) for n in (6, 1)]
        await v.load(1, assemble(CAPTURE))
        await v.data(1, 32, *[0] * 480)
        await v.load(0, prog)
        for i, (_, d) in enumerate(frames):
            await v.data(0, 256 + 2 * i, *[int.from_bytes(d[j:j + 4].ljust(4, b"\0"), "little") for j in (0, 4)])
        await v.start(0)
        await asyncio.sleep(.001)
        await v.start(1)
        await v.send(0, *[1024 + 8 * i << 16 | a << 4 | len(d) for i, (a, d) in enumerate(frames)])
        await asyncio.sleep(.03)
        s = await v.status(0)
        await v.stop(0, 1)
        raw = [w for w in await v.read(0x2000 + 512 + 32, 480) if w & 1]
        t, edges, prev = 0, [], (raw[0] >> 2 if raw else 0)
        for w in raw:
            t += (w >> 2) - prev & 0xFFFFFF
            prev = w >> 2
            if not w & 2:
                edges.append(t / 64 * 1000 / 60)
        ok = judge(p, frames, edges)
        if s.late or s.overflow:
            ok = [False] * 2
        total, good = total + 2, good + sum(ok)
        dump.append((frames, ok, str(s), edges))
    line = (f"{time.strftime('%Y-%m-%d %H:%M:%S')} seed {seed} {os.path.basename(path)} "
            f"sha {hashlib.sha256(src.encode()).hexdigest()[:12]} {len(prog.words)} words: "
            f"{good}/{total} frames {'PASS' if good == total else 'FAIL'}")
    print(line)
    with open(os.path.join(HERE, "log.txt"), "a") as f:
        f.write(line + "\n")
    import json
    if os.environ.get("DUMP"):
        json.dump([(([(a, d.hex()) for a, d in f]), ok, s, e) for f, ok, s, e in dump], open(os.environ["DUMP"], "w"))

if __name__ == "__main__":
    if sys.argv[1] == "spec":
        print(spec(draw(sys.argv[2])))
    else:
        asyncio.run(run(sys.argv[2], sys.argv[3]))
