"""More protocols, each against a model written from its specification."""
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


@cocotb.test()
async def ps2(dut):
    """Keyboard and host, at once, on two pin pairs."""
    v = await setup(dut)
    await v.load(0, fw("ps2_device"))
    src = open(os.path.join(FW, "ps2_host.vs")).read().replace("uio4", "uio0").replace("uio5", "uio1")
    await v.load(1, assemble(src))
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
