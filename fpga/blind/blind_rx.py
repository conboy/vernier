#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Receivers for the randomly drawn protocols of blind.py, judged on the FPGA board.

    python3 blind_rx.py SEED FIRMWARE.vs        (OpenOCD running)
    RATE=.02 JIT=.01 TRIALS=50 NOTE=... python3 blind_rx.py ...     other conditions

Engine 0 plays edges computed by the judge's encoder (no transmitter firmware is involved);
engine 1 runs the receiver on uio0.  What a receiver has to do:
  * push one word per good frame, {byte address of the payload[31:16], address[15:4], length[3:0]},
    with the payload in data memory, left alone until two more good frames have come;
  * push nothing for a frame whose address, payload or CRC has a wrong bit, or that breaks off;
    (excused, and counted: damage whose waveform is exactly that of another valid frame)
  * take a frame that follows the one before, good or bad, by the minimum gap;
  * accept a sender whose clock is up to 1 % off and whose every edge is up to 0.01 T out of place."""
import asyncio
import hashlib
import os
import random
import secrets
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]
import blind

PLAYER = """
.def IDLE = 1
.pin o0 = uio0
    ctl w32 fineout
    at now o0={IDLE}
    at +4 oe0=1
next:
    pull block
    mov y, osr
    ldi x, 256
    sync +60
play:
    ld word inc
    mov p0, osr
    at +p0 o0={1 - IDLE}
    ld word inc
    mov p0, osr
    at +p0 o0={IDLE}
    jmp !xy play
    jmp next
"""


def damaged(p, addr, data, r):
    """Edges of a frame with one wrong bit in address, payload or CRC (the CRC is the right frame's)."""
    real, seen = blind.bits_of, []

    def spy(v, n, msb):
        seen.append(real(v, n, msb))
        return seen[-1]
    blind.bits_of = spy
    try:
        blind.encode(p, addr, data)
        crc, calls = list(seen[-1]), len(seen)
        k = r.randrange(p["abits"] + 8 * len(data) + len(crc))
        if k < p["abits"]:
            addr ^= 1 << k
        elif k < p["abits"] + 8 * len(data):
            k -= p["abits"]
            data = bytes(b ^ (1 << k % 8 if i == k // 8 else 0) for i, b in enumerate(data))
        else:
            crc[k - p["abits"] - 8 * len(data)] ^= 1
        seen.clear()

        def swap(v, n, msb):
            seen.append(real(v, n, msb))
            return crc if len(seen) == calls else seen[-1]
        blind.bits_of = swap
        return blind.encode(p, addr, data)
    finally:
        blind.bits_of = real


async def main(seed, path):
    from hw_test import assemble, reset
    from link import JtagLink
    rate, jit = float(os.environ.get("RATE", .01)), float(os.environ.get("JIT", .01))
    trials = int(os.environ.get("TRIALS", 100))
    p, src = blind.draw(seed), open(path).read()
    T = p["T"] * 1000
    link = JtagLink()
    link.connect()
    v = await reset(link)
    r = random.Random(secrets.randbits(64))
    rx, tx = assemble(src), assemble(PLAYER, IDLE=p["idle"])
    await v.load(0, tx)
    await v.start(0)
    await asyncio.sleep(.001)
    await v.load(1, rx)
    await v.start(1)
    n = dict(good=0, got=0, bad=0, refused=0, late=0, alias=0)
    shown = 0
    for trial in range(trials):
        kinds = r.choice([("good", "good"), ("flip", "good"), ("cut", "good")])
        play, want, t0, hurt = [], [], 0.0, None
        for i, kind in enumerate(kinds):
            a, d = r.randrange(1 << p["abits"]), r.randbytes(r.randrange(1, 7))
            if kind == "flip":
                e, length = damaged(p, a, d, r)
                while e == blind.encode(p, a, d)[0]:    # seed 1: the last bit may not reach the wire
                    e, length = damaged(p, a, d, r)
            else:
                e, length = blind.encode(p, a, d)
            if kind == "flip":
                hurt = e
            if kind == "cut":
                k = 2 * r.randrange(1, len(e) // 2)
                e, length = e[:k], e[k - 1]
            if kind == "good":
                want.append((a, d))
            f = 1 + r.uniform(-rate, rate)
            play += [t0 + x * f + r.uniform(-jit, jit) * T for x in e]
            t0 += length * f + p["gap"] * T
        play = [round(x * .06 * 64) for x in play]              # 1/64 clocks
        iv = [play[0] + 6400] + [b - a for a, b in zip(play, play[1:])]
        assert len(iv) <= 448 and min(iv) > 64 * 20 and len(iv) % 2 == 0
        await v.write(0x2000 + 64, *iv)
        await v.send(0, 256 + 4 * len(iv))
        await asyncio.sleep(t0 * 1e-9 + .002 + r.random() * .004)
        s = await v.status(1)
        out = await v.recv(1, s.rx) if s.rx else []
        res = []
        for w in ([out] if isinstance(out, int) else out):
            ptr, ln = w >> 16, w & 15
            m = await v.read(0x2000 + 512 + ptr // 4, 3)
            res.append((w >> 4 & 0xFFF, b"".join(x.to_bytes(4, "little") for x in m)[ptr % 4:][:ln]))
        for x in list(res):
            if hurt and x not in want and 1 <= len(x[1]) <= 6 and x[0] < 1 << p["abits"] and blind.encode(p, *x)[0] == hurt:
                res.remove(x)
                n["alias"] += 1
        left = list(res)
        for x in want:
            if x in left:
                left.remove(x)
                n["got"] += 1
        n["good"] += len(want)
        n["bad"] += 2 - len(want)
        n["refused"] += max(0, 2 - len(want) - len(left))
        ok = res == want and not s.late and not s.overflow and not s.halted
        n["late"] += s.late
        if not ok and shown < 3:
            shown += 1
            print("   ", kinds, "want", [(hex(a), d.hex()) for a, d in want], "got", [(hex(a), d.hex()) for a, d in res], s)
        n["wrong"] = n.get("wrong", 0) + (not ok)
    st = await v.status(0)
    assert not st.late, "player late"
    line = (f"{time.strftime('%Y-%m-%d %H:%M:%S')} RX seed {seed} {os.path.basename(path)} "
            f"sha {hashlib.sha256(src.encode()).hexdigest()[:12]} {len(rx.words)} words, rate +-{rate:.1%} jitter +-{jit:g} T: "
            f"{n['got']}/{n['good']} good frames received, {n['refused'] - n['alias']}/{n['bad'] - n['alias']} bad refused ({n['alias']} looked valid), "
            f"{trials - n['wrong']}/{trials} trials {'FAIL' if n['wrong'] else 'PASS'} {os.environ.get('NOTE', '')}").rstrip()
    print(line)
    with open(os.path.join(HERE, "log.txt"), "a") as f:
        f.write(line + "\n")

if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2]))
