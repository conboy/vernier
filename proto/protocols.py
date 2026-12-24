# SPDX-License-Identifier: Apache-2.0
"""Protocols on the pads, each with random data, read back by a sigrok decoder and, where there is a
receiver in fw/, by the other engine."""
PROTOCOLS = {}


def protocol(f):
    PROTOCOLS[f.__name__] = f
    return f


def odd(b):
    return 1 - bin(b).count("1") % 2


# ---- the protocols the chip was designed with ----------------------------------------------

@protocol
async def uart(b):
    """UART 8N1, 115200 baud"""
    bit = b.CLK / 115200
    d = b.bytes(24)
    await b.load(0, "uart_tx", BIT=bit)
    await b.load(1, "uart_rx", {"uio1": "uio0"}, BIT=bit)
    await b.start(1, 0)
    await b.record()
    got = []
    for i in range(0, len(d), 4):
        await b.send(0, *d[i:i + 4])
        got += await b.recv(1, 4)
    assert got == d
    await b.reads("uart:rx=uio0:baudrate=115200", show="uart=rx-data", want=[f"{x:02X}" for x in d])


@protocol
async def spi(b):
    """SPI, all four modes, full duplex"""
    for mode in range(4):
        cpol, cpha = mode >> 1, mode & 1
        d, back = b.bytes(8), b.bytes(8)
        await b.load(0, "spi_controller", CPOL=cpol, CPHA=cpha, HALF=30)
        target = mode == 0                              # fw/spi_target.vs speaks mode 0
        if target:
            await b.load(1, "spi_target")
        await b.start(0)
        if target:
            await b.start(1)
            await b.send(1, *back[:4])
        await b.record()
        for i in range(0, 8, 4):
            await b.send(0, *d[i:i + 3], d[i + 3] | 256)
            got = await b.recv(0, 4)
            if target:
                assert (got, await b.recv(1, 4)) == (back[i:i + 4], d[i:i + 4])
                await b.send(1, *back[4:] if i == 0 else ())
        await b.wait(20e-6)
        await b.v.stop(1)
        pins = f"spi:clk=uio1:mosi=uio0:miso=uio3:cs=uio2:cpol={cpol}:cpha={cpha}"
        await b.reads(pins, show="spi=mosi-data", want=[f"{x:02X}" for x in d])
        if target:
            await b.reads(pins, show="spi=miso-data", want=[f"{x:02X}" for x in back])


@protocol
async def i2c(b):
    """I2C, 400 kHz: controller against an EEPROM target, read by sigrok's EEPROM decoder"""
    W, R = (lambda x, f=0: x << 8 | 0x80 | f), (lambda nack, f=0: 0xFF00 | nack << 7 | f)
    await b.load(1, "i2c_target")
    await b.load(0, "i2c_controller", SCL_HZ=400e3)
    await b.v.data(1, 256, *[0] * 64)
    await b.start(1)
    await b.start(0)
    await b.record()

    async def go(*w):
        out = []
        for i in range(0, len(w), 4):
            await b.send(0, *w[i:i + 4])
            out += await b.recv(0, len(w[i:i + 4]))
        return out
    a, d = b.rng.randrange(250), b.bytes(4)
    assert not any(x & 1 for x in await go(W(0xA0, 1), W(a), *map(W, d[:3]), W(d[3], 2)))
    await b.wait(20e-6)
    assert [x >> 1 for x in (await go(W(0xA0, 1), W(a), W(0xA1, 1), R(0), R(0), R(0), R(1, 2)))[3:]] == d
    await b.wait(20e-6)
    pins = "i2c:scl=uio5:sda=uio4"
    await b.reads(pins, show="i2c=data-write", want=[f"Data write: {x:02X}" for x in (a, *d, a)])
    await b.reads(pins, show="i2c=data-read", want=[f"Data read: {x:02X}" for x in d])
    text = f"(addr={a:02X}, 4 bytes): " + " ".join(f"{x:02X}" for x in d)
    await b.reads(pins, "eeprom24xx", show="eeprom24xx=page-write:seq-random-read", want=["Page write " + text, "Sequential random read " + text])


@protocol
async def ps2(b):
    """PS/2, 12.5 kHz: keyboard to host"""
    d = b.bytes(4)
    par = lambda x: x << 1 | odd(x) << 9 | 1 << 10
    await b.load(0, "ps2_device")
    await b.load(1, "ps2_host")
    await b.start(1)
    await b.start(0)
    await b.record()
    await b.send(0, *map(par, d))
    assert [x >> 5 for x in await b.recv(1, 4)] == [par(x) for x in d]
    await b.wait(100e-6)
    await b.reads("ps2:clk=uio5:data=uio4", show="ps2=word", want=[f"Data: {x:02x}" for x in d])


@protocol
async def jtag(b):
    """JTAG, 5 MHz: reset, then random scans of the instruction and data registers"""
    await b.load(0, "jtag", HALF=6)
    await b.start(0)
    await b.record()

    async def cmd(tms, n, tdi=0):
        await b.send(0, tms << 8 | n - 1, tdi)
        return (await b.recv(0))[0] >> 32 - n
    await cmd(1, 5)
    await cmd(0, 1)
    want = []
    for ir, n in ((True, 4), (False, 32), (True, 5), (False, 17)):
        x = b.rng.getrandbits(n)
        await cmd(1, 2 if ir else 1)
        await cmd(0, 2)
        await cmd(0, n - 1, x)
        await cmd(1, 1, x >> n - 1)
        await cmd(1, 1)
        await cmd(0, 1)
        want.append(f"{'IR' if ir else 'DR'} TDI: {x:0{n}b} ({hex(x)}), {n} bits")
    await b.reads("jtag:tdi=uio0:tdo=uio3:tck=uio1:tms=uio2", show="jtag=bitstring-tdi", want=want)


@protocol
async def swd(b):
    """SWD, 3 MHz: line reset, switch from JTAG, a read nobody answers"""
    await b.load(0, "swd", HALF=10)
    await b.start(0)
    await b.record()
    for w in (0xFFFFFFFF, 0x9EFFFFFF, 0xFFFFFFE7, 0x000FFFFF):
        await b.send(0, 0x100, w)
    await b.send(0, 0xA5)
    assert (await b.recv(0))[0] >> 5 == 7
    await b.wait(5e-6)
    await b.reads("swd:swclk=uio5:swdio=uio4", show="swd", want=["LINERESET", "JTAG->SWD", "IDCODE", "NOREPLY"])


@protocol
async def onewire(b):
    """1-Wire: reset, ROM command, random bytes"""
    await b.load(0, "onewire")
    await b.start(0)
    await b.record()
    d = [0x33, *b.bytes(3)]
    await b.send(0, 256)
    assert (await b.recv(0))[0] >> 7 & 1 == 1, "nobody is there"
    for x in d:
        await b.send(0, x)
        assert (await b.recv(0))[0] == x
    await b.wait(100e-6)
    await b.reads("onewire_link:owr=uio7", show="onewire_link",
                  want=["Reset", "Presence: false"] + [f"Bit: {x >> i & 1}" for x in d for i in range(8)])


@protocol
async def ws2812(b):
    """WS2812 pixels, 800 kbit/s"""
    await b.load(0, "ws2812")
    await b.start(0)
    await b.record()
    px = [b.bytes(3) for _ in range(6)]
    await b.send(0, *[g << 24 | r << 16 | bl << 8 for r, g, bl in px])
    await b.idle(0)
    await b.wait(400e-6)
    await b.reads("rgb_led_ws281x:din=uio6", show="rgb_led_ws281x=rgb", want=["#%02x%02x%02x" % tuple(p) for p in px])


@protocol
async def spdif(b):
    """S/PDIF, 44.1 kHz stereo, 24 bits, from the engine's own memory"""
    from vernier.spdif import cells
    s = [(b.rng.getrandbits(24), b.rng.getrandbits(24)) for _ in range(40)]
    w = cells(s) + [0xFFFFFFFE]                         # one more edge ends the last bit
    await b.load(0, "spdif_tx", WORDS=len(w))
    await b.v.data(0, 256, *w)
    await b.record()
    await b.start(0)
    await b.wait(1.2e-3)
    want = []
    for i, (l, r) in enumerate(s):
        want += [f"Preamble {'M' if i else 'B'}", f"Audio 0x{l:x}", f"P: {odd(l) ^ 1}", "Preamble W", f"Audio 0x{r:x}", f"P: {odd(r) ^ 1}"]
    # the decoder needs the first subframe to learn the bit rate
    await b.reads("spdif:data=uio0", show="spdif=preamble:samples:parity", want=want[3:], trigger="uio0")


@protocol
async def can(b):
    """CAN 2.0A, 500 kbit/s, by one node on two engines (so nobody acknowledges)"""
    from vernier.can import crc, data, frame
    await b.load(0, "can_tx", {"i0": "uio0"})
    await b.load(1, "can_rx", {"i0": "uio0"})
    await b.start(0, 1)
    await b.record()
    want = []
    for _ in range(4):                                  # identifiers from 7F0 on are forbidden
        ident, d = b.rng.randrange(0x7F0), bytes(b.bytes(b.rng.randrange(1, 9)))
        n, words = frame(ident, d)
        await b.v.data(0, 128, *words)
        await b.send(0, 512 << 8 | n)
        h = (await b.recv(1))[0]
        w = await b.recv(1, (len(d) + 3) // 4)
        assert (h >> 7 & 0x7FF, h & 15, data(w, len(d))) == (ident, len(d), d)
        assert await b.recv(1) == [1] and await b.recv(0) == [2], "CRC good, nobody acknowledges"
        want += [f"Identifier: {ident} (0x{ident:x})", f"Data length code: {len(d)}",
                 *[f"Data byte {i}: 0x{x:02x}" for i, x in enumerate(d)], f"CRC-15 sequence: 0x{crc(ident, d):04x}"]
    await b.reads("can:can_rx=uio0:nominal_bitrate=500000", show="can=id:data:dlc:crc-sequence:warnings", want=want)


@protocol
async def usb(b):
    """USB 1.1, full and low speed: a host asks a device for its descriptor and gives it an address"""
    from vernier.usb import answer, crc16, patch_address, queue_in, transaction
    for speed, bit in ("full", 5), ("low", 40):
        ls = {"uio0": "uio1", "uio1": "uio0"} if bit == 40 else {}
        dev = await b.load(0, "usb_device", ls, BIT=bit)
        await b.load(1, "usb_host", ls, BIT=bit, RESET=60e-6 * b.CLK)
        await b.pads(down=["uio0" if ls else "uio1"])
        await b.start(0, 1)

        async def do(*a, **k):
            w = transaction(*a, **k) if a else []
            await b.v.data(1, 256, *w)
            await b.v.set_flags(0, 2)
            await b.send(1, len(w))
            end = b.now() + 0.02
            while not await b.v.read(3) >> 1 & 1:
                assert b.now() < end, "the host does not finish"
                await b.wait(20e-6)
            n = (await b.v.status(1)).rx
            return answer(await b.recv(1, n)) if n else None
        await b.record()
        desc, addr = bytes(8), 25
        get, put = bytes.fromhex("8006000100000800"), bytes([0, 5, addr, 0, 0, 0, 0, 0])
        while crc16(desc) >> 9 != 0x7E:                 # one packet each way ends in six ones: then a stuff bit
            desc = bytes([18, 1, 0x10, 1, 0xFF, *b.bytes(2), 8])    # comes before the end of packet, too
        assert crc16(put) >> 9 == 0x7E
        assert await do() is None and await b.recv(0) == [0x30000], "bus reset"

        async def setup(a, request):
            assert await do("SETUP", a, data=request) == ("ACK", b"")
            w = await b.recv(0, 4)
            assert b"".join(x.to_bytes(4, "little") for x in w[:2]) == request and w[3] == 0x10000 | 80
        await setup(0, get)
        assert await do("IN", 0) == ("NAK", b""), "nothing to send yet"
        await queue_in(b.v, 0, desc, 1)
        assert await do("IN", 0) == ("DATA1", desc) and await b.recv(0) == [0x10000]
        assert await do("OUT", 0, data=b"", toggle=1) == ("ACK", b"")
        assert (await b.recv(0, 2))[1] == 0x20000 | 16 | 4
        await setup(0, put)
        await queue_in(b.v, 0, b"", 1)
        assert await do("IN", 0) == ("DATA1", b"") and await b.recv(0) == [0x10000]
        await patch_address(b.v, 0, dev, addr)
        assert await do("IN", 0) == (None, b""), "that is not its address any more"
        await setup(addr, get)
        kinds = "setup in out sof data0 data1 data2 ack nak stall invalid".split()
        text = lambda d: f"[ {bytes(d).hex(' ').upper()} ]" if d else "[ ]"
        await b.reads(f"usb_signalling:dp=uio0:dm=uio1:signalling={speed}-speed", f"usb_packet:signalling={speed}-speed",
                      show="usb_packet=sync-err:crc5-err:crc16-err:" + ":".join("packet-" + k for k in kinds),
                      want=["SETUP ADDR 0 EP 0", "DATA0 " + text(get), "ACK", "IN ADDR 0 EP 0", "NAK",
                            "IN ADDR 0 EP 0", "DATA1 " + text(desc), "ACK", "OUT ADDR 0 EP 0", "DATA1 [ ]", "ACK",
                            "SETUP ADDR 0 EP 0", "DATA0 " + text(put), "ACK", "IN ADDR 0 EP 0", "DATA1 [ ]", "ACK",
                            "IN ADDR 0 EP 0", f"SETUP ADDR {addr} EP 0", "DATA0 " + text(get), "ACK"])
        await b.v.stop(0, 1)
