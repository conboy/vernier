"""What surrounds the engines: pin map, bus pins, queues between engines, edge trim."""
import random
import warnings
import cocotb
from cocotb.triggers import ClockCycles, Timer
import os
from bench import *
from models import *

NS_BIT = lambda cycles: cycles * CLK
OUTS = [f"uio{i}" for i in range(8)] + [f"uo{i}" for i in range(6)] + [f"net{i}" for i in range(4)]
INS = [f"uio{i}" for i in range(8)] + [f"ui{i}" for i in range(5)] + [f"net{i}" for i in range(4)]


@cocotb.test()
async def pin_map(dut):
    """Any output on any pad: random maps, levels, directions and open drains, two engines
    at once, against the rules in docs/isa.md.  Every input is read back through the map too."""
    v = await setup(dut)
    r = random.Random(7)
    for turn in range(40):
        few = r.sample(OUTS, r.choice([2, 4, 12]))              # few pads: many drivers on each
        drivers, ins = [], []
        ext = r.getrandbits(8), r.getrandbits(8) & r.getrandbits(8)
        ui = r.getrandbits(5)
        for i in range(8):
            Pad(dut, i).drive(ext[0] >> i & 1 if ext[1] >> i & 1 else None)
        for i in range(5):
            Ui(dut, i).drive(ui >> i & 1)
        for e in range(NE):
            pads, od = [r.choice(few) for _ in range(7)], [r.random() < .3 for _ in range(4)]
            lvl, oe, nib = r.getrandbits(4), r.getrandbits(4), r.getrandbits(4)
            x4 = r.random() < .7
            lvl4 = lvl & 14 | nib & 1 if x4 else lvl
            for k in range(4):
                drivers.append((pads[k], lvl4 >> k & 1, oe >> k & 1, od[k]))
            for k in range(3):                                  # lanes 1-3 follow o0's direction, in x4 mode only
                drivers.append((pads[4 + k], nib >> k + 1 & 1 if x4 else 1, oe & 1 if x4 else 0, od[0]))
            src = [r.choice(INS) for _ in range(4)]
            ins.append(src)
            text = "\n".join([f".pin o{k} = {pads[k]}{' od' if od[k] else ''}" for k in range(4)] +
                             [f".pin b{k + 1} = {pads[4 + k]}" for k in range(3)] + [f".pin i{k} = {src[k]}" for k in range(4)])
            text += f"""
                ctl w8 lsb {'x4' if x4 else ''}
                ldi osr, {nib}
                at now {' '.join(f'oe{k}={oe >> k & 1}' for k in range(4))}
                at +8 {' '.join(f'o{k}={lvl >> k & 1}' for k in range(4))} {'out' if x4 else ''}
                ctl w8 lsb
                sync +20
            """ + "\n".join(f"at +4 in i{k}" for k in range(4)) + "\nat +4\npush isr\nhold: jmp hold"
            await v.load(e, assemble(text))
        await v.start(*range(NE))
        got = [(await v.recv(e))[0] >> 4 for e in range(NE)]
        await Timer(100, "ns")

        # the rules: lows win; open drain drives lows only; a direction that is off does not
        # count, except on a uo pad, which always drives; a net or a uo pad nobody drives is high
        def bus(pad):
            on = [(l, o, d) for p, l, o, d in drivers if p == pad]
            drives = any(o and not (d and l) for l, o, d in on)
            low = any(l == 0 and (o or pad[:2] == "uo") for l, o, d in on)
            return drives, 0 if low else 1
        seen = {}
        for i in range(8):
            drives, level = bus(f"uio{i}")
            assert int(dut.uio_oe.value[i]) == drives, (turn, i, drivers)
            if drives:
                assert int(dut.uio_out.value[i]) == level, (turn, i, drivers)
            clash = drives and ext[1] >> i & 1 and level != ext[0] >> i & 1
            seen[f"uio{i}"] = None if clash else level if drives else ext[0] >> i & 1 if ext[1] >> i & 1 else 1
        for i in range(6):
            assert int(dut.uo_out.value[i]) == bus(f"uo{i}")[1], (turn, i, drivers)
        seen |= {f"net{i}": bus(f"net{i}")[1] for i in range(4)} | {f"ui{i}": ui >> i & 1 for i in range(5)}
        for e in range(NE):
            for k in range(4):
                want = seen[ins[e][k]]
                assert want is None or got[e] >> k & 1 == want, (turn, e, k, ins[e][k], bin(got[e]), seen)
        await v.stop(*range(NE))
        await Timer(100, "ns")
        assert int(dut.uio_oe.value) == 0, "a stopped engine drives nothing"
    release_pads(dut)


@cocotb.test()
async def four_lanes(dut):
    """x4: a nibble per `out` on o0 and b1-b3, and one per `in` from i0-i3; both bit orders and all word lengths."""
    v = await setup(dut)
    r = random.Random(3)
    for order in ("msb", "lsb"):
        for w in (8, 16, 32):
            for inv in ("", "inv"):
                await v.load(0, assemble(f"""
                    .pin o0 = uio0
                    .pin b1 = uio1
                    .pin b2 = uio2
                    .pin b3 = uio3
                    .pin o1 = uio4
                    .pin i0 = uio0
                    .pin i1 = uio1
                    .pin i2 = uio2
                    .pin i3 = uio3
                    ctl w{w} {order} x4 autopull autopush {inv}
                    at now oe0=1 oe1=1 oe2=1 oe3=1
                    at +4 o1=0
                w:  jmp oe w
                    sync +4
                n:  at +4 o1=0 out
                    at +4 o1=1 in
                    jmp !oe n
                    jmp w
                """))
                await v.start(0)
                words, lanes = [r.getrandbits(w) for _ in range(3)], []

                async def watch():
                    clk = Pad(dut, 4)
                    while True:
                        await until(dut, clk, 0)
                        await until(dut, clk, 1)
                        lanes.append(sum(Pad(dut, i).v << i for i in range(4)))
                j = cocotb.start_soon(watch())
                await v.send(0, *words)
                assert await v.recv(0, 3) == words, (order, w, inv)
                j.cancel()
                shift = range(w - 4, -1, -4) if order == "msb" else range(0, w, 4)
                want = [x >> k & 15 ^ (15 if inv else 0) for x in words for k in shift]
                assert lanes[:len(want)] == want, (order, w, inv, lanes, want)
                await v.stop(0)
    await on_time(v)


@cocotb.test()
async def engine_to_engine(dut):
    """Words from one engine to the other, without the host: `push peer`, autopush with `peer`, and a full queue."""
    v = await setup(dut)
    bit = 30
    for how in ("ctl w8 lsb autopush peer", "ctl w8 lsb"):
        by_hand = "push isr peer" if "peer" not in how else ""
        await v.load(0, assemble(f"""
            .pin i0 = uio1
            ldi p0, {bit}
            {how}
        a:  wait i0 high
            wait i0 fall stamp
            sync +0
            at +p0/2
            ldi c, 7
        b:  at +p0 in loop b
            at +4
            {by_hand}
            jmp a
        """))
        await v.load(1, assemble(f"""
            .pin o0 = uio0
            ldi p0, {bit / 2}
            at now oe0=1
        a:  pull block
            at now o0=0
            ctl w8 lsb
            ldi c, 7
        b:  at +p0 out loop b
            at +p0 o0=1
            at +p0
            at +p0
            jmp a
        """))
        await v.start(0, 1)
        rx, tx = Pad(dut, 1), Pad(dut, 0)
        rx.drive(1)
        await Timer(1, "us")
        data, got = [0xC3, 0x5A, 0x00, 0xFF, 0x12, 0x99], []
        j = cocotb.start_soon(uart_recv(dut, tx, len(data), NS_BIT(bit / 2), got))
        await uart_send(rx, data, NS_BIT(bit))
        await Timer(8, "us")
        assert got == data, (how, got)
        j.cancel()
        await on_time(v)
        assert (await v.status(0)).rx == 0, "nothing for the host"
        await v.stop(0, 1)
    # a word on its way to the other engine takes no place in one's own queue: the fourth `push x` fits
    await v.load(0, assemble("""
        .pin i0 = uio1
        ldi x, 77
        push x
        push x
        push x
        ctl w8 lsb autopush peer
        ldi c, 7
        sync +4
    b:  at +4 in loop b
        push x
        halt
    """))
    await v.write(v._e(0, 2), 0)
    await v.start(0)
    await Timer(3, "us")
    s = await v.status(0)
    assert s.halted and s.rx == 4 and not s.overflow and (await v.status(1)).tx == 1, s
    assert await v.recv(0, 4) == [77] * 4
    await v.stop(0)
    # nobody reads: four words fit, the fifth is lost and noticed; the host's own queue is not touched
    await v.write(v._e(1, 2), 0)
    await v.load(1, assemble("halt"))
    for n in (4, 5):
        await v.write(v._e(1, 2), 0)
        await v.load(0, assemble("ldi x, 17\n" + "push x peer\nadd x, 1\n" * n + "halt"))
        await v.start(0)
        await Timer(3, "us")
        s0, s1 = await v.status(0), await v.status(1)
        assert s0.halted and s1.tx == 4 and s0.rx == 0 and s0.overflow == (n == 5), (n, s0, s1)
    await v.load(1, assemble("a: pull block\npush osr\njmp a"))      # (loading does not empty a queue)
    s1 = await v.status(1)
    if s1.tx:
        await v.start(1)
        assert await v.recv(1, s1.tx) == [17 + i for i in range(s1.tx)]


@cocotb.test(skip=GL and not os.environ.get("VN_SDF_TAP"))      # a netlist without the layout's delays has nothing to trim
async def edge_trim(dut):
    """Extra taps per edge direction move that edge, and only that one, by quarters of a tap (on average)."""
    v = await setup(dut)
    src = """
        .pin o0 = uio0
        ctl fineout
        ldi p0, 8.265625
        ldi c, 199
        at now oe0=1
        at +20 o0=0
    a:  at +p0 o0=1
        at +p0 o0=0 loop a
        halt
    """
    N, P = 200, 529                                     # pulses; the period in 1/64 of a clock

    def pulse(trim):
        """Mean width against the deadlines, from the rounding to whole taps: fraction/64 x taps per clock + trim."""
        err = [0, 0]
        for i in range(2 * N):
            k, f = i % 2, (i + 1) * P % 64
            taps = min(63, (f * round(4 * CLK / TAPS[k]) + 64 * round(4 * trim[k]) + 128) // 256)
            err[k] += (taps * TAPS[k] - f / 64 * CLK) / N
        return err[1] - err[0]

    mean = {}
    for trim in ((0, 0), (1.75, 0), (0, 1.25), (0.5, 0.5)):
        v.trim = trim
        for e in range(NE):
            await v.set_cal(e, *(CLK / t for t in TAPS))
        await v.load(0, assemble(src))
        rise, fall, pin = [], [], Pad(dut, 0)
        await v.start(0)
        await until(dut, pin, 0)
        for _ in range(N):
            rise.append(await until(dut, pin, 1))
            fall.append(await until(dut, pin, 0))
        # each edge against its own deadline; where the first deadline lies does not matter, only the difference
        r, f = (sum(t - (2 * i + k) * P / 64 * CLK for i, t in enumerate(edges)) / N for k, edges in ((1, rise), (2, fall)))
        mean[trim] = f - r
        await Timer(1, "us")
        await v.stop(0)
    for trim, m in mean.items():
        got, want = m - mean[(0, 0)], pulse(trim) - pulse((0, 0))
        line = trim[1] * TAPS[1] - trim[0] * TAPS[0]
        dut._log.info(f"RESULT trim rise {trim[0]}, fall {trim[1]} taps: the pulse gets {got * 1000:+.0f} ps wider, expected {want * 1000:+.0f} (without the rounding to whole taps: {line * 1000:+.0f})")
        assert abs(got - want) < 0.04, (trim, got, want)


@cocotb.test()
async def uart_rx_phases(dut):
    """uart_rx at its shortest bit: on time wherever in a clock cycle the start edge falls (found on the FPGA)"""
    v = await setup(dut)
    line = Pad(dut, 0)
    line.drive(1)
    for bit, late in ((15, True), (16, False)):         # and half a clock per half bit less is too little
        await v.load(1, fw("uart_rx", BIT=bit, pins={"uio1": "uio0"}))
        await v.write(v._e(1, 2), 0)
        await v.start(1)
        await Timer(1, "us")
        for ph in range(16):
            await RisingEdge(dut.clk)
            await Timer(ph * CLK_PS // 16 + 1, "ps")
            for b in (0, 1, 0, 1, 0, 0, 1, 0, 1, 1):
                line.drive(b)
                await Timer(round(bit * CLK_PS), "ps")
            await Timer(300, "ns")
            assert await v.recv(1) == [0xA5], (bit, ph)
        assert (await v.status(1)).late == late, bit
        await v.stop(1)
