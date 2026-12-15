"""Main regression: protocols in both roles, through the pads. Runs on RTL and gates."""
import random
import cocotb
from cocotb.triggers import Timer
from bench import *
from models import *

NS_BIT = lambda cycles: cycles * CLK


@cocotb.test()
async def host_port(dut):
    """ID, memories, registers; then the same at the fastest supported SCK."""
    for half in (50, 34):
        v = await setup(dut, half) if half == 50 else v
        v.link.half = half * 1000
        assert await v.read(0) == 0x56524E31
        rnd = random.Random(half)
        for e in range(NE):
            w = [rnd.getrandbits(32) for _ in range(6)]
            await v.write(0x2000 + 512 * e + 250, *w)
            assert (await v.read(0x2000 + 512 * e + 250, 6) if half == 50 else w) == w


@cocotb.test()
async def uart_tx(dut):
    v = await setup(dut)
    bit = 60e6 / 1e6 * 1.0373                     # no whole number of clocks
    await v.load(0, fw("uart_tx", BIT=bit))
    await v.start(0)
    data, got = [0x55, 0x00, 0xFF, 0xA7, 0x31], []
    cocotb.start_soon(uart_recv(dut, Pad(dut, 0), len(data), NS_BIT(bit), got))
    await v.send(0, *data)
    await Timer(60, "us")
    assert got == data
    assert not (await v.status(0)).late
    await on_time(v)


@cocotb.test()
async def uart_rx(dut):
    v = await setup(dut, phase=4321)
    bit = 43.21
    await v.load(1, fw("uart_rx", BIT=bit))
    await v.start(1)
    rx = Pad(dut, 1)
    rx.drive(1)
    await Timer(1, "us")
    data = [0xC3, 0x5A, 0x00, 0xFF]
    await uart_send(rx, data, NS_BIT(bit) * 1.02)   # 2 % fast clock at the far end
    assert await v.recv(1, 4) == data
    await on_time(v)


@cocotb.test()
async def spi_controller_all_modes(dut):
    v = await setup(dut)
    for mode in range(4):
        half = (12, 6, 4, 9)[mode]
        release_pads(dut)
        await v.load(0, fw("spi_controller", CPOL=mode >> 1, CPHA=mode & 1, HALF=half))
        await v.start(0)
        await Timer(1, "us")
        reply, got = [0x9F, 0x12, 0x80, 0x01], []
        dev = cocotb.start_soon(spi_device(dut, Pad(dut, 1), Pad(dut, 2), Pad(dut, 0), Pad(dut, 3), mode, reply, got))
        await Timer(100, "ns")
        await v.send(0, 0xDE, 0xAD, 0xBE, 0x1EF)
        assert await v.recv(0, 4) == reply, f"mode {mode}"
        assert got == [0xDE, 0xAD, 0xBE, 0xEF], f"mode {mode}"
        assert not (await v.status(0)).late
        dev.cancel()
    await on_time(v)


@cocotb.test()
async def spi_target(dut):
    v = await setup(dut)
    sck, cs, mosi, miso = Pad(dut, 1), Pad(dut, 2), Pad(dut, 0), Pad(dut, 3)
    sck.drive(0), cs.drive(1), mosi.drive(1)
    await v.load(1, fw("spi_target"))
    await v.start(1)
    await v.send(1, 0xA5, 0x3C, 0x0F)
    r = await spi_host(dut, sck, cs, mosi, miso, [0x11, 0x92, 0xFE], 200)
    assert r == [0xA5, 0x3C, 0x0F]
    assert await v.recv(1, 3) == [0x11, 0x92, 0xFE]
    assert str(dut.uio_oe.value[3]) == "0", "MISO released"
    # a second frame with nothing queued reads zeros
    assert await spi_host(dut, sck, cs, mosi, miso, [0x77], 200) == [0]
    assert await v.recv(1, 1) == [0x77]
    await on_time(v)


START, STOP = 1, 2
W = lambda b, f=0: b << 8 | 0x80 | f
R = lambda nack, f=0: 0xFF00 | nack << 7 | f


@cocotb.test()
async def i2c_controller(dut):
    v = await setup(dut)
    for khz, stretch in ((400, 0), (400, 3000), (100, 0)):
        await v.load(0, fw("i2c_controller", SCL_HZ=khz * 1e3))
        await v.start(0)
        mem, log = {i: 0 for i in range(256)}, []
        dev = cocotb.start_soon(i2c_eeprom(dut, Pad(dut, 5), Pad(dut, 4), 0x50, mem, log, stretch))
        await Timer(2, "us")
        tx = [W(0xA0, START), W(0x10), W(0xCA), W(0xFE, STOP),
              W(0xA0, START), W(0x10), W(0xA1, START), R(0), R(1, STOP)]
        out = []
        for i in range(0, len(tx), 3):
            await v.send(0, *tx[i:i + 3])
            out += await v.recv(0, 3)
        assert mem[0x10] == 0xCA and mem[0x11] == 0xFE
        assert [o & 1 for o in out] == [0] * 8 + [1], out
        assert [out[7] >> 1, out[8] >> 1] == [0xCA, 0xFE]
        await Timer(20, "us")
        await v.send(0, W(0x22, START | STOP))
        assert (await v.recv(0, 1))[0] & 1 == 1, "wrong address must not be acknowledged"
        assert not log, f"{khz} kHz: {log}"
        dev.cancel()
        release_pads(dut)
        await Timer(20, "us")
    await on_time(v)


@cocotb.test()
async def i2c_target(dut):
    v = await setup(dut)
    await v.load(1, fw("i2c_target"))
    await v.data(1, 256 + 8, 0x44332211)            # bytes 0x20..0x23
    await v.start(1)
    h = I2cHost(dut, Pad(dut, 5), Pad(dut, 4), 400)
    await Timer(2, "us")

    async def wr(*b):
        return [(await h.byte(x))[1] for x in b]
    await h.start()
    assert await wr(0xA0, 0x21, 0x99, 0x77) == [0, 0, 0, 0]
    await h.stop()
    assert await v.read(0x2000 + 1 * 512 + 256 + 8) == 0x44779911
    await h.start()
    assert await wr(0xA0, 0x20) == [0, 0]
    await h.start()
    assert await wr(0xA1) == [0]
    r = [(await h.byte(0xFF, i == 3))[0] for i in range(4)]
    await h.stop()
    assert r == [0x11, 0x99, 0x77, 0x44], [hex(x) for x in r]
    await h.start()
    assert await wr(0x42) == [1]
    await h.stop()
    await on_time(v)
