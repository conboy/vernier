"""More protocols, each against a model written from its specification."""
import random
from bench import *
from models import *


@cocotb.test()
async def jtag(dut):
    """Reset the TAP, read IDCODE, load an instruction, write and read back a register."""
    v = await setup(dut)
    await v.load(0, fw("jtag"))
    await v.start(0)
    tap = JtagTap(dut, Pad(dut, 1), Pad(dut, 2), Pad(dut, 0), Pad(dut, 3), 0x1BA00477)
    cocotb.start_soon(tap.run())

    async def cmd(tms, n, tdi=0):
        await v.send(0, tms << 8 | n - 1, tdi)
        return (await v.recv(0))[0] >> 32 - n

    async def scan(ir, n, tdi):                 # from Run-Test/Idle and back
        await cmd(1, 2 if ir else 1)
        await cmd(0, 2)
        lo = await cmd(0, n - 1, tdi)
        hi = await cmd(1, 1, tdi >> n - 1)
        await cmd(1, 1)
        await cmd(0, 1)
        return hi << n - 1 | lo
    await cmd(1, 5)
    assert tap.state == "TLR"
    await cmd(0, 1)
    assert await scan(False, 32, 0) == 0x1BA00477
    assert await scan(True, 4, 2) == 0b0101
    await scan(False, 8, 0xA6)
    assert tap.scratch == 0xA6 and tap.state == "RTI"
    assert await scan(False, 8, 0x31) == 0xA6
    await on_time(v)


@cocotb.test()
async def swd(dut):
    """Line reset, DPIDR, a write that reads back, and a FAULT."""
    v = await setup(dut)
    await v.load(1, fw("swd"))
    await v.start(1)
    regs, log = {(0, 0): 0x2BA01477, (0, 4): 0}, []
    cocotb.start_soon(swd_target(dut, Pad(dut, 5), Pad(dut, 4), regs, log))
    par = lambda x: bin(x).count("1") & 1

    def req(ap, rnw, a):
        b = ap | rnw << 1 | (a >> 2 & 3) << 2
        return 0x81 | b << 1 | par(b) << 5
    for w in (0xFFFFFFFF, 0x00FFFFFF):
        await v.send(1, 0x100, w)
    await v.send(1, req(0, 1, 0))
    ack, data, p = await v.recv(1, 3)
    assert (ack >> 5, data, p >> 31) == (1, 0x2BA01477, par(data)), (hex(ack), hex(data), log)
    await v.send(1, req(0, 0, 4), 0x50000F01, par(0x50000F01))
    assert (await v.recv(1))[0] >> 5 == 1
    await v.send(1, req(0, 1, 4))
    ack, data, p = await v.recv(1, 3)
    assert data == 0x50000F01, log
    await v.send(1, req(1, 1, 0xC))
    assert (await v.recv(1))[0] >> 5 == 4
    assert log[0][0] == "reset" and log[0][1] >= 50, log
    assert not [x for x in log if x[0] == "bad"], log
    await on_time(v)


@cocotb.test()
async def ws2812(dut):
    v = await setup(dut)
    await v.load(0, fw("ws2812"))
    await v.start(0)
    await Timer(1, "us")
    out, log, px = [], [], [0x10FF03, 0x800001, 0x5A5A5A, 0xFFFFFF, 0, 0x123456]
    cocotb.start_soon(ws2812_chain(dut, Pad(dut, 6), out, log))
    await v.send(0, *[p << 8 for p in px])
    await Timer(300 + 6 * 31, "us")
    assert out == [px] and not log, (out, log[:5])
    await on_time(v)


@cocotb.test()
async def onewire(dut):
    v = await setup(dut)
    await v.load(2, fw("onewire"))
    await v.start(2)
    got = []
    dev = cocotb.start_soon(onewire_device(dut, Pad(dut, 7), [0x28, 0xFF, 0x4B], got))
    await v.send(2, 0x100, 0x33, 0xFF, 0xFF)
    assert (await v.recv(2))[0] & 0x80 == 0, "presence"
    r = await v.recv(2, 3)
    assert got == [0x33] and [x & 255 for x in r[1:]] == [0x28, 0xFF], (got, r)
    dev.cancel()
    release_pads(dut)
    await v.send(2, 0xFF, 0x100)
    r = await v.recv(2, 2)
    assert r[1] & 0x80, "no device, no presence pulse"
    await on_time(v)


@cocotb.test()
async def ps2(dut):
    """Keyboard and host, at once, on two pin pairs."""
    v = await setup(dut)
    await v.load(0, fw("ps2_device"))
    await v.load(1, fw("ps2_host", pins={"uio4": "uio0", "uio5": "uio1"}))
    await v.start(0, 1)
    out, log = [], []
    cocotb.start_soon(ps2_listen(dut, Pad(dut, 5), Pad(dut, 4), out, log))

    def frame(b):
        return b << 1 | (1 - bin(b).count("1") % 2) << 9 | 1 << 10
    await v.send(0, frame(0x1C), frame(0xF0), frame(0x1C))
    for b in (0xE0, 0x75):
        await ps2_send(Pad(dut, 1), Pad(dut, 0), b)
    assert [x >> 5 for x in await v.recv(1, 2)] == [frame(0xE0), frame(0x75)]
    await Timer(1000, "us")
    assert out == [0x1C, 0xF0, 0x1C] and not log, (out, log)
    await on_time(v)


def can_frame(ident, data):
    b = can_bits(ident, data)
    b += [0] * (-len(b) % 32)
    return len(can_bits(ident, data)) - 1, [int("".join(map(str, b[i:i + 32])), 2) for i in range(0, len(b), 32)]


@cocotb.test()
async def can(dut):
    """A node on two engines: send, receive, acknowledge, lose arbitration and retry."""
    v = await setup(dut)
    await v.load(0, fw("can_tx"))
    await v.load(1, fw("can_rx"))
    bus = CanBus(dut, Pad(dut, 0), Pad(dut, 1))
    cocotb.start_soon(bus.run())
    node = CanNode(bus, 2000 * 1.004)               # 0.4 % fast clock on the other side
    cocotb.start_soon(node.run())
    await v.start(0, 1)

    async def rx():
        h = (await v.recv(1))[0]
        n = h & 15
        w = await v.recv(1, (n + 3) // 4) if n else []
        st = (await v.recv(1))[0]
        raw = b"".join(x.to_bytes(4, "big") for x in w[:n // 4])
        if n % 4:
            raw += (w[-1] & (1 << 8 * (n % 4)) - 1).to_bytes(n % 4, "big")
        return h >> 7 & 0x7FF, raw, st

    async def tx(ident, data):
        n, words = can_frame(ident, data)
        await v.data(0, 128, *words)
        await v.send(0, 128 * 4 << 8 | n)
    frames = [(0x123, bytes([0xDE, 0xAD, 0xBE, 0xEF, 1])), (0x000, bytes(8)), (0x7FF, b"\xff" * 4), (0x555, b"")]
    for f in frames:
        await tx(*f)
        assert (await v.recv(0))[0] == 1, node.err
        assert node.got[-1] == f, (node.got, node.err)
        assert await rx() == (*f, 1)                # our receiver hears our own frame
    node.queue.append((0x2A5, b"\x00\x00\x00\x00\x55\xF8"))
    assert await rx() == (0x2A5, b"\x00\x00\x00\x00\x55\xF8", 1)
    await Timer(5, "us")
    assert node.sent == 1, node.err
    # both start together; the lower identifier wins and the chip tries again
    await Timer(30, "us")
    n, words = can_frame(0x301, b"\x11\x22")
    await v.data(0, 128, *words)
    node.queue += [(0x300, b"\x33")]
    await until(dut, Pad(dut, 1), 0)
    await v.send(0, 128 * 4 << 8 | n)
    node.queue += [(0x2FF, b"\x44")]
    assert await rx() == (0x300, b"\x33", 1)
    a, b = await rx(), await rx()
    assert a == (0x2FF, b"\x44", 1) and b == (0x301, b"\x11\x22", 1), (a, b, node.err)
    assert (await v.recv(0))[0] == 1 and not node.err, node.err


async def usb_enumerate(dut, bit, ppm):
    """Enough of an enumeration to need every path: SETUP, NAK, IN, ACK, status, new address."""
    from vernier.usb import queue_in, patch_address
    v = await setup(dut, 34)
    ls = bit == 40
    prog = fw("usb_device", BIT=bit)
    await v.load(0, prog)
    await v.start(0)
    dp, dm = Pad(dut, 0), Pad(dut, 1)
    h = UsbHost(dut, dp, dm, bit * 1000 / 60, ppm)
    dut.pull_low.value = 2          # D- is pulled low by the host port, D+ high by the device
    h.lines("J")
    await Timer(1, "us")
    await Timer(5, "us")
    ack, nak = h.PID["ACK"], h.PID["NAK"]
    desc = bytes.fromhex("12010002ffffff08")
    setup_pkt = bytes.fromhex("8006000100001200")

    async def event():
        return (await v.recv(0))[0]
    for addr in (0, 0x55):
        assert await h.out("SETUP", addr, setup_pkt, 0, bad=True) is None, "damaged data must not be acknowledged"
        assert await h.out("SETUP", addr + 1, setup_pkt, 0) is None, "another device's address"
        for _ in range(2 + 1):
            await event()                       # the damaged payload is marked by having no status word
        assert await h.out("SETUP", addr, setup_pkt, 0) == ack
        w = await v.recv(0, 4)
        assert b"".join(x.to_bytes(4, "little") for x in w[:2]) == setup_pkt
        assert w[3] == 0x10000 | 10 * 8, hex(w[3])
        assert (await h.in_(addr))[0] == nak
        await queue_in(v, 0, desc, 1)
        assert await h.in_(addr, ack=False) == (h.PID["DATA1"], desc)
        assert await event() == 0x20000, "lost acknowledge"
        await queue_in(v, 0, desc, 1)
        assert await h.in_(addr) == (h.PID["DATA1"], desc)
        assert await event() == 0x10000
        assert await h.out("OUT", addr, b"", 1) == ack
        w = await v.recv(0, 2)
        assert w[1] == 0x20000 | 2 * 8 | 4, hex(w[1])
        await patch_address(v, 0, prog, 0x55)
    h.lines("0")
    await Timer(10, "us")
    h.lines("J")
    await Timer(1, "us")
    assert await event() == 0x30000, "bus reset"
    dut._log.info(f"RESULT usb {'low' if ls else 'full'} speed {ppm:+} ppm: device turnaround "
                  f"{min(h.turn):.2f}-{max(h.turn):.2f} bit times")
    assert 2 <= min(h.turn) and max(h.turn) <= 6.5, h.turn
    assert not (await v.status(0)).late
    await on_time(v)


@cocotb.test(timeout_time=8, timeout_unit="ms")
async def usb_low_speed(dut):
    for ppm in (0, 15000, -15000):
        await usb_enumerate(dut, 40, ppm)


@cocotb.test(timeout_time=8, timeout_unit="ms")
async def usb_full_speed(dut):
    for ppm in (0, 2500, -2500):
        await usb_enumerate(dut, 5, ppm)


@cocotb.test(timeout_time=3, timeout_unit="ms")
async def ethernet_tx(dut):
    """10BASE-T frames streamed from the engine's memory."""
    from vernier.eth import send
    v = await setup(dut, 34)
    await v.load(0, fw("eth_tx"))
    await v.start(0)
    frames, info = [], {}
    cocotb.start_soon(eth_listen(dut, Pad(dut, 0), Pad(dut, 1), frames, info))
    rnd = random.Random(5)
    sent = [bytes(rnd.randrange(256) for _ in range(n)) for n in (60, 121)]
    for f in sent:
        await send(v, 0, f)
        await Timer(30 + len(f) * .8, "us", round_mode="round")
    assert not (await v.status(0)).late
    assert frames == [(f, True, 0) for f in sent], (frames, info.get("len"))
    for g in info["grid"]:
        half = 3 * CLK
        err = [(t - g[0]) % half for t in g[:-1]]
        assert max(min(x, half - x) for x in err) < .2, "edges on the 50 ns grid"
    await on_time(v)


@cocotb.test(timeout_time=3, timeout_unit="ms")
async def three_at_once(dut):
    """Ethernet out, SWD host and I2C target together, on one set of pads and one host link."""
    from vernier.eth import send
    v = await setup(dut, 34)
    await v.load(0, fw("eth_tx"))
    await v.load(1, fw("swd", pins={"uio4": "uio2", "uio5": "uio3"}))
    await v.load(2, fw("i2c_target"))
    await v.data(2, 256, *[0] * 64)
    await v.start(0, 1, 2)
    frames, info, regs, log = [], {}, {(0, 0): 0x2BA01477, (0, 4): 0}, []
    cocotb.start_soon(eth_listen(dut, Pad(dut, 0), Pad(dut, 1), frames, info))
    cocotb.start_soon(swd_target(dut, Pad(dut, 3), Pad(dut, 2), regs, log))
    rnd, spans = random.Random(9), {}
    par = lambda x: bin(x).count("1") & 1
    sent = [bytes(rnd.randrange(256) for _ in range(150)) for _ in range(3)]

    async def ethernet():
        for f in sent:
            await send(v, 0, f)
            await Timer(150, "us")

    async def debug():
        for w in (0xFFFFFFFF, 0x00FFFFFF):
            await v.send(1, 0x100, w)
        await v.send(1, 0xA5)
        assert (await v.recv(1, 3))[1] == 0x2BA01477
        for _ in range(12):
            w = rnd.getrandbits(32)
            await v.send(1, 0xA9, w, par(w))
            assert (await v.recv(1))[0] >> 5 == 1, log
            await v.send(1, 0x8D)
            r = await v.recv(1, 3)
            assert r[0] >> 5 == 1 and r[1] == w, (r, hex(w), log)

    async def eeprom():
        h = I2cHost(dut, Pad(dut, 5), Pad(dut, 4), 400)
        for n in range(6):
            b = [rnd.randrange(256) for _ in range(4)]
            await h.start()
            for x in (0xA0, 4 * n, *b):
                assert (await h.byte(x))[1] == 0
            await h.stop()
            await h.start()
            for x in (0xA0, 4 * n):
                await h.byte(x)
            await h.start()
            await h.byte(0xA1)
            assert [(await h.byte(0xFF, i == 3))[0] for i in range(4)] == b
            await h.stop()

    async def timed(name, co):
        t = now()
        await co
        spans[name] = t, now()
    jobs = [cocotb.start_soon(timed(f.__name__, f())) for f in (ethernet, debug, eeprom)]
    for j in jobs:
        await j
    assert frames == [(f, True, 0) for f in sent], info.get("len")
    common = min(b for _, b in spans.values()) - max(a for a, _ in spans.values())
    dut._log.info(f"RESULT all three protocols active together for {common / 1000:.0f} us")
    assert common > 100000
    await on_time(v)


@cocotb.test(timeout_time=3, timeout_unit="ms")
async def ethernet_rx(dut):
    """Frames with another clock and edge jitter, reassembled in SRAM."""
    from vernier.eth import rx_frame
    v = await setup(dut, 34)
    rxp = Pad(dut, 2)
    rxp.drive(0)
    await v.load(1, fw("eth_rx"))
    await v.load(2, fw("eth_carrier"))
    await v.start(1, 2)
    await Timer(2, "us")
    rnd = random.Random(9)
    for ppm, jit, n in ((0, 0, 60), (200, 4, 61), (-200, 4, 90), (100, 6, 1514)):
        f = bytes(rnd.randrange(256) for _ in range(n))
        await eth_send(rxp, f, ppm, jit, rnd)
        end = (await v.recv(1))[0]
        w = []
        for a in range(64, end // 4, 8):
            r = await v.read(0x2200 + a, min(8, end // 4 - a))
            w += r if isinstance(r, list) else [r]
        assert rx_frame(w) == f, (ppm, jit, n, end, [i for i, (a, b) in enumerate(zip(b"".join(x.to_bytes(4, "little") for x in w), f)) if a != b][:9])
        assert not (await v.status(1)).late
        # a lone link pulse is not a frame
        rxp.drive(1)
        await Timer(100, "ns")
        rxp.drive(0)
        await Timer(3, "us")
        assert (await v.status(1)).rx == 0
    await on_time(v)
