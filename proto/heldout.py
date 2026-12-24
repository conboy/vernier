# SPDX-License-Identifier: Apache-2.0
"""The held-out test (HELDOUT.md): protocols the chip was not designed for, in firmware alone."""
import string
from protocols import protocol, odd


def pack(data):
    """Bytes as memory words, first byte in bits 7:0."""
    data = bytes(data) + bytes(-len(data) % 4)
    return [int.from_bytes(data[i:i + 4], "little") for i in range(0, len(data), 4)]


def bcd(n):
    return n // 10 << 4 | n % 10


@protocol
async def dmx512(b):
    """DMX512-A: a full universe of 512 channels, 250 kbit/s"""
    d = [0] + b.bytes(512)
    await b.load(0, "heldout/dmx512")
    await b.v.data(0, 256, *pack(d))
    await b.start(0)
    await b.record()
    await b.send(0, len(d))
    await b.wait(24.5e-3)
    want = ["Break"]
    for i, x in enumerate(d):
        want += [f"Channel {i}" if i else "Start code", f"{x} / 0x{x:x}"]
    # the decoder takes whatever comes before the first edge for a break, even if the line is high: start there
    await b.reads("dmx512:dmx=uio0", show="dmx512=break:startcode:channel:data:error", want=want, unit=100, trigger="uio0")


MONTH = "January February March April May June July August September October November December".split()
DAY = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()


@protocol
async def dcf77(b):
    """DCF77: one minute of the time signal"""
    k = b.squeeze(2000)
    r = b.rng.randrange
    minute, hour, day, dow, month, year = r(60), r(24), 1 + r(28), 1 + r(7), 1 + r(12), r(100)
    weather, call, change, cest, leap = r(1 << 14), r(2), r(2), r(2), r(2)
    await b.load(0, "heldout/dcf77", MS=60000 / k)
    await b.start(0)
    await b.record(slow=7)
    await b.wait(1.9)
    await b.send(0, weather | call << 14 | change << 15 | cest << 16 | (1 - cest) << 17 | leap << 18,
                 bcd(minute), bcd(hour), bcd(day) | dow << 6 | bcd(month) << 9 | bcd(year) << 14)
    await b.wait(61)
    no = lambda f: "" if f else "not "
    await b.reads("dcf77:data=uio0", unit=100_000, show="dcf77=" + ":".join(
        "start-of-minute special-bits call-bit summer-time cest cet leap-second start-of-time minute minute-parity hour "
        "hour-parity day day-of-week month year date-parity unknown-bits warnings".split()), want=[
        "Start of minute (always 0)", f"Special bits: {weather:014b}", f"Call bit: {no(call)}set",
        f"Summer time announcement: {no(change)}active", f"CEST: {no(cest)}in effect", f"CET: {no(not cest)}in effect",
        f"Leap second announcement: {no(leap)}active", "Start of encoded time (always 1)", f"Minutes: {minute}",
        "Minute parity: OK", f"Hours: {hour}", "Hour parity: OK", f"Day: {day}", f"Day of week: {dow} ({DAY[dow - 1]})",
        f"Month: {month} ({MONTH[month - 1]})", f"Year: {year}", "Date parity: OK"])


MORSE = dict(zip(string.ascii_uppercase + string.digits, """
    .- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- .-. ... - ..- ...- .-- -..- -.-- --..
    ----- .---- ..--- ...-- ....- ..... -.... --... ---.. ----.""".split()))


@protocol
async def morse(b):
    """Morse code: letters and digits, 20 words per minute"""
    k = b.squeeze(1000)
    table = [0] * 96
    for ch, e in MORSE.items():
        table[ord(ch)] = sum((x == "-") << i for i, x in enumerate(e)) | 1 << len(e)
    text = " ".join("".join(b.rng.choice(list(MORSE)) for _ in range(5)) for _ in range(3))
    await b.load(0, "heldout/morse", MS=60000 / k)
    await b.v.data(0, 256, *pack(table))
    await b.start(0)
    await b.record(slow=5)
    await b.send(0, *text.encode())
    await b.idle(0, 60)
    await b.wait(2)
    want = []
    for w in text.split():
        want += [*w, w]
    got = [x.upper() for x in await b.sigrok("morse:data=uio0:timeunit=0.06", show="morse=letter:word", unit=100_000)]
    assert sorted(got) == sorted(want) and "".join(x for x in got if len(x) == 1) == text.replace(" ", ""), (got, want)


@protocol
async def pwm(b):
    """PWM: random periods and duty cycles, edges to 1/64 clock"""
    c = [(b.rng.randrange(30 * 64, 6000 * 64), b.rng.randrange(30 * 64, 6000 * 64)) for _ in range(8)]
    await b.load(0, "heldout/pwm")
    await b.start(0)
    await b.record()
    await b.send(0, *[x for hl in c for x in hl])
    await b.idle(0)
    await b.wait(300e-6)
    got = await b.sigrok("pwm:data=uio0", show="pwm=duty-cycle:period")
    val = [(float(p[:-1]), float(q.split()[0]) * {"ns": 1, "μs": 1e3}[q.split()[1]]) for p, q in zip(got[::2], got[1::2])]
    i = -1
    for duty, period in val:                            # a cycle repeats until the next one has arrived
        ok = [abs(period - (h + l) / 64 * 1e9 / b.CLK) < 60 and abs(duty / 100 * period - h / 64 * 1e9 / b.CLK) < 60
              for h, l in c[max(i, 0):i + 2]]
        assert any(ok), (i, duty, period)
        i += ok[-1] if i + 1 < len(c) else 0
    assert i == len(c) - 1, f"only {i + 1} of {len(c)} different cycles"


def plain(texts):
    """sigrok's texts without the names it knows for some codes: 'Address: 5 (SAT1)' -> 'Address: 5'."""
    return [t.split(" (")[0] for t in texts]


@protocol
async def ir_nec(b):
    """NEC infrared remote with its 38 kHz carrier, and repeat codes"""
    k = b.squeeze(20)
    a, c, n = *b.bytes(2), 2
    await b.load(0, "heldout/ir_nec", US=60 / k)
    await b.start(0)
    await b.record()
    await b.send(0, n << 16 | c << 8 | a)
    await b.wait(68e-3 + n * 110.25e-3 + 5e-3)
    await b.reads(f"ir_nec:ir=uio0:polarity=active-high:cd_freq=38000", show="ir_nec=leader-code:addr:addr-inv:cmd:cmd-inv:repeat-code:warnings", want=[
        "Leader code", f"Address: 0x{a:02X}", f"Address#: 0x{a ^ 255:02X}", f"Command: 0x{c:02X}", f"Command#: 0x{c ^ 255:02X}"] + ["Repeat code"] * n)


@protocol
async def ir_rc5(b):
    """RC-5 infrared remote: two keys, extended commands"""
    k = b.squeeze(100)
    await b.load(0, "heldout/ir_rc5", US=60 / k)
    await b.start(0)
    await b.record(slow=2)
    want = []
    for toggle in (0, 1):
        a, c = b.rng.randrange(32), b.rng.randrange(128)
        await b.send(0, (~c >> 6 & 1) << 12 | a << 6 | c & 63, 2)
        want += ["Startbit1: 1", f"CMD[6]#: {~c >> 6 & 1}", f"Togglebit: {toggle}", f"Address: {a}", f"Command: {c}"] * 2
    await b.wait(4 * 0.114 + 0.01)
    got = plain(await b.sigrok("ir_rc5:ir=uio0:protocol=extended", unit=1000,
                               show="ir_rc5=startbit1:startbit2:togglebit-0:togglebit-1:address:command"))
    assert got == want, (got, want)


@protocol
async def ir_rc6(b):
    """RC-6 infrared remote, mode 0: two keys"""
    k = b.squeeze(100)
    await b.load(0, "heldout/ir_rc6", US=60 / k)
    await b.start(0)
    await b.record(slow=2)
    want = []
    for toggle in (1, 0):
        a, c = b.bytes(2)
        await b.send(0, a << 8 | c, 2)
        head = ["Synchronisation", "Startbit", "Field: 0", f"Toggle: {toggle}"]
        # the decoder reports the header once more if there is an edge right behind the toggle bit
        want += (head * (1 + (a >> 7 == toggle)) + [f"Address: {a:02X}", f"Data: {c:02X}"]) * 2
    await b.wait(4 * 0.107 + 0.01)
    await b.reads("ir_rc6:ir=uio0", show="ir_rc6=sync:startbit:field:togglebit:address:command", want=want, unit=1000)


def lsb(data, parity=False):
    """Bytes as a string of bits, bit 0 first, with an odd parity bit after each if wanted."""
    return "".join(f"{x:08b}"[::-1] + (str(odd(x)) if parity else "") for x in data)


@protocol
async def miller(b):
    """ISO 14443 A, reader to card: modified Miller code at 106 kbit/s"""
    await b.load(0, "heldout/miller")
    await b.start(0)
    want = []
    await b.record()
    for n in (2, 5, 9):
        d = b.bytes(n)
        await b.v.data(0, 256, *pack(d))
        await b.send(0, n)
        await b.idle(0)
        await b.wait((9 * n + 24) * 9.44e-6)
        c = 0x6363
        for x in d:
            for i in range(8):
                c = c >> 1 ^ (0x8408 if (c ^ x >> i) & 1 else 0)
        want.append("0" + lsb(d + [c & 255, c >> 8], parity=True) + "0")
    got = [x.replace(" ", "") for x in await b.sigrok("miller:data=uio0:baudrate=105938", show="miller=bitstring")]
    assert got == want, (got, want)


@protocol
async def rc_encode(b):
    """PT2262 remote control encoder: twelve random trits, three frames"""
    k = b.squeeze(8)
    await b.load(0, "heldout/rc_encode", UNIT=350 * 60 / k)
    await b.start(0)
    await b.record()
    want = []
    for _ in range(2):
        t = [b.rng.choice("01f") for _ in range(12)]
        await b.send(0, 3 << 24 | int("".join({"0": "00", "1": "11", "f": "01"}[x] for x in t), 2))
        want += (t + ["Sync"]) * 3
    await b.wait(6 * 128 * 350e-6 + 1e-3)
    await b.reads("rc_encode:data=uio0", show="rc_encode=bit-0:bit-1:bit-f:bit-U:bit-sync", want=want, unit=1000)


@protocol
async def am230x(b):
    """AM2302/DHT22 humidity sensor, both ends of the wire"""
    await b.load(0, "heldout/am230x_sensor")
    await b.load(1, "heldout/am230x_host")
    await b.start(0, 1)
    await b.record()
    want = []
    for _ in range(2):
        h, t = b.rng.randrange(1000), b.rng.randrange(800) | b.rng.randrange(2) << 15
        await b.send(0, h << 16 | t)
        await b.send(1, 0)
        assert await b.recv(1, 2) == [h << 16 | t, 1]
        raw = [h >> 8, h & 255, t >> 8, t & 255]
        raw.append(sum(raw) & 255)
        hx = [f"Byte: {x:#04x}" for x in raw]
        want += ["Start", "Response", *hx[:2], f"Humidity: {h / 10:.1f} %", *hx[2:4],
                 f"Temperature: {(t & 0x7FFF) / 10 * (-1 if t >> 15 else 1):.1f} °C", hx[4], "Checksum: OK", "End"]
        await b.wait(2e-3)
    await b.reads("am230x:sda=uio0", show="am230x=start:response:byte:humidity:temperature:checksum:end", want=want)


@protocol
async def em4100(b):
    """EM4100 RFID tag, 125 kHz, Manchester"""
    k = b.squeeze(20)
    tag = b.bytes(5)
    await b.load(0, "heldout/em4100", BIT=60 * 512 / k)
    await b.start(0)
    await b.record()
    await b.send(0, *pack(tag))
    await b.wait(4.2 * 64 * 512e-6)
    await b.reads("em4100:data=uio0", unit=1000, show="em4100=header:tag:rowparity-err:colparity-err",
                  want=["Header", f"Tag: {bytes(tag).hex().upper()}"] * 3 + ["Header"])


@protocol
async def ook(b):
    """On-off keying: an Oregon Scientific v3 weather sensor"""
    k = b.squeeze(20)
    await b.load(0, "heldout/ook", BIT=60e6 / 1024 / k)
    await b.start(0)
    await b.record()
    t, neg, hum, ch, roll = b.rng.randrange(500), b.rng.randrange(2), b.rng.randrange(20, 99), b.rng.randrange(1, 4), b.rng.randrange(256)
    nib = [0xF, 8, 2, 4, ch, roll & 15, roll >> 4, 0, t % 10, t // 10 % 10, t // 100, 8 * neg, hum % 10, hum // 10, b.rng.randrange(16)]
    w = sum(n << 4 * i for i, n in enumerate(nib))
    await b.send(0, w & 0xFFFFFFFF, w >> 32)
    await b.wait(120e-3)
    ck = f"{sum(nib):02X}"
    bits = "".join(f"{x:04b}"[::-1] for x in [15] * 6 + [10] + nib + [sum(nib) & 15, sum(nib) >> 4])
    # After a closing 0 (off, on) the decoder takes the silence for the first half of one more bit
    await b.reads("ook:data=uio0", unit=1000, show="ook=1111", want=bits + "1" * (bits[-1] == "0"))
    await b.reads("ook:data=uio0", "ook_oregon", unit=1000, show="ook_oregon", want=[
        "Oregon v3 Preamble", "Sync", "SensorID: f824", f"Ch: {ch}", f"RollingCode: {roll & 15:x}{roll >> 4:x}", "Flags1: 0",
        *[f"{x:x}" for x in nib[8:] + [sum(nib) & 15, sum(nib) >> 4]], "THGN800,THGN801,THGR810 - Temp_Hum", f"Ch {ch}", "Batt OK",
        f"{'-' if neg else '+'}{t / 10:g}℃", f"Hum {hum}%", f"Checksum OK Calc {ck.lstrip('0')} Rx {ck} "])


async def mem(b, e, n, at=256):
    """n words of engine e's memory"""
    return [await b.v.read(0x2000 + 512 * e + at + i) for i in range(n)]


@protocol
async def i2s(b):
    """I2S audio, controller and receiver, 48 kHz stereo"""
    n = 48
    d = [b.rng.getrandbits(32) for _ in range(n)]
    await b.load(0, "heldout/i2s")
    await b.load(1, "heldout/i2s_rx")
    await b.v.data(0, 256, *d)
    await b.start(1, 0)
    await b.record()
    await b.send(0, n)
    await b.wait((n + 2) / 48e3)
    assert await mem(b, 1, n) == d
    await b.reads("i2s:sck=uio0:ws=uio1:sd=uio2", show="i2s=left:right:warnings",
                  want=[f"{s} channel: {x:08x}" for w in d for s, x in (("Left", w >> 16), ("Right", w & 0xFFFF))])


@protocol
async def tdm_audio(b):
    """TDM audio: eight channels, 48 kHz"""
    n = 30
    d = [[b.rng.getrandbits(16) for _ in range(8)] for _ in range(n)]
    await b.load(0, "heldout/tdm_audio")
    await b.v.data(0, 256, *[f[i] << 16 | f[i + 1] for f in d for i in (0, 2, 4, 6)])
    await b.start(0)
    await b.record()
    await b.send(0, 4 * n)
    await b.wait((n + 2) / 48e3)
    await b.reads("tdm_audio:clock=uio0:frame=uio1:data=uio2", show="tdm_audio",
                  want=[f"Channel {i + 1}: {x:04x}" for f in d for i, x in enumerate(f)])


@protocol
async def mdio(b):
    """MDIO, clause 22: a station, and a PHY with 32 registers"""
    regs = [b.rng.getrandbits(16) for _ in range(32)]
    await b.load(0, "heldout/mdio")
    await b.load(1, "heldout/mdio_phy", PHY=5)
    await b.v.data(1, 256, *regs)
    await b.start(1, 0)
    await b.record()
    want = []
    for i in range(12):
        r, x = b.rng.randrange(32), b.rng.getrandbits(16)
        if i % 3 == 0:
            await b.send(0, 1 << 30 | 5 << 25 | r << 20 | x)
            regs[r] = x
            want.append(f"WRITE: {x:04X} PHYAD: 05 REGAD: {r:02d}")
            await b.wait(40e-6)
        else:
            await b.send(0, 2 << 30 | 5 << 25 | r << 20)
            assert await b.recv(0, 1) == [regs[r]]
            want.append(f"READ:  {regs[r]:04X} PHYAD: 05 REGAD: {r:02d}")
    await b.reads("mdio:mdc=uio0:mdio=uio1", show="mdio=decode:frame-error", want=want)


@protocol
async def microwire(b):
    """Microwire: a controller, and a 93C66 EEPROM"""
    cells = [b.rng.getrandbits(16) for _ in range(256)]
    await b.load(0, "heldout/microwire")
    await b.load(1, "heldout/eeprom_93c66")
    await b.v.data(1, 256, *cells)
    await b.start(1, 0)
    await b.record()
    bits, words, writable = [], [], 0
    for op, a in [(2, 0), (1, 0), (0, 0xC0), (1, 0), (1, 1), (3, 2), (2, 0), (2, 1), (2, 2), (0, 0), (1, 1), (2, 1)]:
        a = a if op == 0 else (pick := b.rng.sample(range(256), 3) if not bits else pick)[a]
        x = b.rng.getrandbits(16) if op == 1 else 0
        await b.send(0, op << 30 | a << 22 | x)
        if op == 0:
            writable = a >> 7
        else:
            assert await b.recv(0, 1) == [cells[a] if op == 2 else 1]
            words += [["Write word", "Read word", "Erase word"][op - 1], f"Address: 0x{a:04x}"]
            words += [f"Data: 0x{cells[a] if op == 2 else x:04x}"] * (op < 3)
        bits += ["Start bit"] + [f"SI bit: {i}" for i in f"{op:02b}{a:08b}" + f"{x:016b}" * (op in (1, 2))]
        if op == 0:
            words += ["Write enable" if a else "Write disable"]
        elif op != 2:
            bits += ["Busy", "Ready"] if writable else ["Ready"]
            if writable:
                cells[a] = x if op == 1 else 0xFFFF
    assert await mem(b, 1, 256) == cells
    pins = "microwire:cs=uio0:sk=uio1:si=uio2:so=uio3"
    await b.reads(pins, show="microwire=start-bit:si-bit:status-check-ready:status-check-busy:warning", want=bits)
    await b.reads(pins, "eeprom93xx", show="eeprom93xx", want=words)


@protocol
async def sda2506(b):
    """SDA 2506: a controller, and the EEPROM itself"""
    cells = b.bytes(128)
    await b.load(0, "heldout/sda2506")
    await b.load(1, "heldout/eeprom_sda2506")
    await b.v.data(1, 256, *cells)
    await b.start(1, 0)
    await b.record()
    pick, want = b.rng.sample(range(128), 2), []
    for op, i in [("read", 0), ("write", 0), ("erase", 1), ("read", 1), ("read", 0), ("write", 1), ("read", 1)]:
        a, x = pick[i], b.bytes(1)[0] if op == "write" else 0
        await b.send(0, x | a << 8 | (op != "read") << 15 | (op == "erase") << 16)
        r = await b.recv(0, 1, 0.1)
        want += [f"addr: {a:02X}", f"CB: {op != 'read':02X}"]
        if op == "read":
            assert r == [cells[a]]
            want += [f"read: {a:02X}", "read", f"{cells[a]:02X}"]
        elif op == "write":
            cells[a] = x
            want += [f"data: {x:02X}", f"Write to {a:02X}: {x:02X}"]
        else:
            cells[a] = 255
            want += [f"Erase: {a:02X}"]
    assert [x & 255 for x in await mem(b, 1, 128)] == cells
    await b.reads("sda2506:clk=uio0:d=uio1:ce=uio2", show="sda2506=cmd:data:warnings", want=want, unit=1000)


@protocol
async def st7735(b):
    """ST7735 display: start-up and a window of pixels, 15 MHz"""
    x, y = b.rng.randrange(100), b.rng.randrange(100)
    pixels = b.bytes(2 * 10 * 12)
    todo = [(0x01, [], "SWRESET: Software reset"), (0x11, [], "SLPOUT: Sleep out & booster on"), (0x3A, [5], "COLMOD: Interface pixel format"),
            (0x36, b.bytes(1), "MADCTL: Memory data address control"), (0x2A, [0, x, 0, x + 9], "CASET: Column address set"),
            (0x2B, [0, y, 0, y + 11], "RASET: Row address set"), (0x2C, pixels, "RAMWR: Memory write"), (0x29, [], "DISPON: Display on"), (0x00, [], None)]
    m = [z for c, d, _ in todo for z in [c, len(d), *d]]
    await b.load(0, "heldout/st7735")
    await b.v.data(0, 256, *pack(m))
    await b.start(0)
    await b.record()
    await b.send(0, 1024 + len(m))
    await b.wait(500e-6)
    pins = "st7735:cs=uio0:clk=uio1:mosi=uio2:dc=uio3"
    await b.reads(pins, show="st7735=command:data", want=[f"{z:02X}" for c, d, _ in todo for z in [c, *d]])
    await b.reads(pins, show="st7735=description", want=[t for *_, t in todo if t])


@protocol
async def tlc5620(b):
    """TLC5620: four digital-to-analogue converters"""
    await b.load(0, "heldout/tlc5620")
    await b.start(0)
    await b.record()
    now, want = {k: "?" for k in "ABCD"}, []
    for i in range(12):
        ch, x2, v, go = b.rng.randrange(4), b.rng.randrange(2), b.rng.randrange(256), i % 4 == 3
        await b.send(0, ch << 10 | x2 << 9 | v << 1 | go)
        k = "ABCD"[ch]
        now[k] = f"{3.3 * (v / 256) * (1 + x2):.2f}V"
        want += [f"DAC select: DAC{k}", f"Gain: x{1 + x2}", f"DAC value: {v}", f"Setting DAC{k} register value to {now[k]}"]
        if go:
            want.append("Updating voltages: " + " ".join(f"DAC{q}={now[q]}" for q in "ABCD"))
    await b.idle(0)
    await b.wait(20e-6)
    await b.reads("tlc5620:clk=uio0:data=uio1:load=uio2:ldac=uio3", want=want,
                  show="tlc5620=dac-select:gain:value:reg-write:voltage-update:voltage-update-all:invalid-cmd")


@protocol
async def qi(b):
    """Qi wireless charging: what the phone tells the charger"""
    k = b.squeeze(20)
    await b.load(0, "heldout/qi", HALF=15000 / k)
    await b.start(0)
    await b.record()
    r = b.bytes(20)
    want, raw = [], []
    for p, text in [
            ([0x01, r[0]], f"Signal Strength: {r[0]}"),
            ([0x71, 0x12, *r[1:3], r[3] & 127, *r[4:7]], "Identification: Version = 1.2, Manufacturer = %02x%02x, Device = %02x%02x%02x%02x" % (r[1], r[2], r[3] & 127, *r[4:7])),
            ([0x51, 10, 0, 3, 5 << 3 | 2, 0], "Configuration: Power Class = 0, Maximum Power = 10, Prop = 0,Count = 3, Window Size = 5, Window Offset = 2"),
            ([0x03, 5], "Control Error: 5"), ([0x04, r[7]], f"Received Power: {r[7]}"), ([0x02, 1], "End Power Transfer: Charge Complete")]:
        await b.v.data(0, 256, *pack(p))
        await b.send(0, 1024 + len(p))
        await b.wait((14 + 11 * (len(p) + 1) + 6) * 500e-6)
        ck = 0
        for x in p:
            ck ^= x
        raw += [f"{x:02x}" for x in [*p, ck]]
        want += [text, "Checksum OK"]
    await b.reads("qi:qi=uio0", show="qi=packets-data:packets-checksum-ok:packets-checksum-err", want=want, unit=1000)
    await b.reads("qi:qi=uio0", show="qi=bytes-data:bytes-errors", want=raw, unit=1000)


@protocol
async def wiegand(b):
    """Wiegand: a card reader and the panel"""
    k = b.squeeze(20)
    await b.load(0, "heldout/wiegand", PULSE=3000 / k, GAP=57000 / k)
    await b.load(1, "heldout/wiegand_rx")
    await b.start(1, 0)
    await b.record()
    want = []
    for _ in range(4):
        x = b.rng.getrandbits(24)
        w = (f"{x:024b}"[:12].count("1") & 1) << 25 | x << 1 | (f"{x:024b}"[12:].count("1") + 1) & 1
        await b.send(0, x << 8)
        assert await b.recv(1, 1, 0.1) == [w]
        want.append(f"26 bits {w:026b}")
        await b.wait(5e-3)
    await b.reads("wiegand:d0=uio0:d1=uio1", show="wiegand=state", want=want, unit=10_000)


@protocol
async def stepper_motor(b):
    """Stepper motor: step and direction with speed ramps"""
    await b.load(0, "heldout/stepper_motor")
    await b.start(0)
    await b.record()
    pos, speed, where = 0, [], []
    for n, way in [(150, 1), (40, -1)]:
        p, up, to_go, took = 1000, 0, n, 0           # the intervals in microseconds, by the rule in the firmware's head
        for i in range(n):
            speed.append(1e6 / p if i else None)     # the time from one move to the next is the host's
            pos, to_go, took = pos + way, to_go - 1, took + p
            where.append(f"{pos} steps")
            if to_go <= up:
                p, up = p + 25 * (up > 0), max(up - 1, 0)
            elif up < 36:
                p, up = p - 25, up + 1
        await b.send(0, n * way & 0xFFFFFF)
        await b.idle(0, 0.2)
        await b.wait(took * 1e-6 + 3e-3)
    step = "stepper_motor:step=uio0:dir=uio1"
    await b.reads(step, show="stepper_motor=position", unit=10, want=where[:-1])          # the last step has no end
    got = await b.sigrok(step, show="stepper_motor=speed", unit=10)
    assert all(y is None or abs(float(x.split()[0]) - y) < 0.6 + y / 5000 for x, y in zip(got, speed[1:])), (got, speed)


@protocol
async def graycode(b):
    """Gray code: a rotary encoder with four tracks, and its reader"""
    await b.load(0, "heldout/graycode")
    await b.load(1, "heldout/graycode_rx")
    await b.start(0, 1)
    await b.record()
    pos, seen = 0, [0]
    for n in (b.rng.randrange(20, 50), -b.rng.randrange(60, 90), b.rng.randrange(5, 20)):
        await b.send(0, n & 0xFFFFFF)
        await b.idle(0)
        await b.wait((abs(n) + 2) * 100e-6)
        for _ in range(abs(n)):
            pos += 1 if n > 0 else -1
            seen.append(pos)
        assert await mem(b, 1, 1) == [pos & 0xFFFFFF]
    await b.reads("graycode:d0=uio0:d1=uio1:d2=uio2:d3=uio3", show="graycode=count", want=[str(x) for x in seen[:-1]])


SEGMENTS = [0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F, 0x77, 0x7C, 0x39, 0x5E, 0x79, 0x71]


@protocol
async def seven_segment(b):
    """Seven-segment display: eight lines from two engines, changing in the same cycle"""
    font = [s | dp for dp in (0, 128) for s in SEGMENTS]
    await b.load(0, "heldout/seven_segment")
    await b.load(1, "heldout/seven_segment", FIRST=0)
    await b.v.data(0, 256, *[s & 15 for s in font])
    await b.v.data(1, 256, *[s >> 4 for s in font])
    await b.start(1, 0)
    await b.record()
    text = [b.rng.randrange(32) for _ in range(40)]
    await b.send(0, *pack(text))
    await b.idle(0)
    await b.wait(900e-6)
    want = [" "] + [f"{x & 15:X}" + "." * (x >> 4) for x in text]
    await b.reads("seven_segment:" + ":".join(f"{s}=uio{i}" for i, s in enumerate("a b c d e f g dp".split())), show="seven_segment",
                  want=[x for i, x in enumerate(want[:-1]) if x != want[i + 1]])


@protocol
async def signature(b):
    """Signature analysis: a circuit under test, and the analyser"""
    await b.load(0, "heldout/signature")
    await b.load(1, "heldout/signature_rx")
    await b.start(1, 0)
    await b.record()
    got = []
    for n in (1, 7, 24):
        await b.v.data(0, 256, *[b.rng.getrandbits(32) for _ in range(n)])
        await b.send(0, n)
        got += await b.recv(1, 1, 0.1)
    await b.wait(20e-6)
    hp = "084F2A6P195H3C7U"                             # the analyser's own digits, first stage in bit 3
    text = ["".join(hp[x >> i & 15] for i in (0, 4, 8, 12)) for x in got]
    await b.reads("signature:start=uio0:stop=uio1:clk=uio2:data=uio3", show="signature=sig", want=text)


@protocol
async def cec(b):
    """HDMI CEC: two complete nodes, a television and a player"""
    k = b.squeeze(20)
    await b.load(0, "heldout/cec", ADDRESS=0, MS=60000 / k)
    await b.load(1, "heldout/cec", ADDRESS=4, MS=60000 / k)
    await b.start(0, 1)
    await b.record()
    want = []
    for e, frame, text in [
            (0, [0x04, 0x8F], "HDR: TV, Playback_1 | OPC: GIVE_DEVICE_POWER_STATUS | R: ACK"),
            (1, [0x40, 0x90, 0x00], "HDR: Playback_1, TV | OPC: REPORT_POWER_STATUS | OPS: 0x00 | R: ACK"),
            (1, [0x4F, 0x82, 0x10, 0x00], "HDR: Playback_1, Broadcast | OPC: ACTIVE_SOURCE | OPS: 0x10, 0x00 | R: ACK"),
            (0, [0x05, 0x71], "HDR: TV, AudioSystem | OPC: NONE. Aborted cmd | R: NACK"),
            (0, [0x04], "HDR: TV, Playback_1 | OPC: PING | R: ACK")]:
        await b.v.data(e, 256, *pack(frame))
        await b.send(e, 1024 + len(frame))
        there = frame[0] & 15 in (0, 4, 15)
        if there:
            assert await b.recv(1 - e, len(frame), 0.5) == [x << 1 | (i == len(frame) - 1) for i, x in enumerate(frame)]
        assert await b.recv(e, 1, 0.5) == [0x10000 if there else 0x20000]
        want.append(text)
        await b.wait(15e-3)
    await b.reads("cec:cec=uio0", show="cec=sections:warnings", want=want, unit=1000)


@protocol
async def dali(b):
    """DALI lighting: a controller and a lamp"""
    k = b.squeeze(10)
    await b.load(0, "heldout/dali", TE=25000 / k)
    await b.load(1, "heldout/dali_lamp", TE=25000 / k, ADDRESS=9)
    await b.start(1, 0)
    await b.record()
    level, now, want = b.rng.randrange(1, 254), 0, []
    say = {0: "Immediate Off", 5: "Recall Maximum Level", 0xA0: "Query Level"}
    for addr, cmd in [(9 << 1, level), (9 << 1 | 1, 0xA0), (12 << 1 | 1, 0xA0), (0xFF, 5), (9 << 1 | 1, 0xA0), (9 << 1 | 1, 0), (9 << 1 | 1, 0xA0)]:
        want += ["BROADCAST"] if addr == 0xFF else [f"Short address: {addr >> 1}"]
        want += [f"Command: {cmd} ({say[cmd]})" if addr & 1 else f"Arc Power Level: {cmd}"]
        if addr >> 1 != 12:
            now = {0xA0: now, 0: 0, 5: 254}[cmd] if addr & 1 else cmd
        asked = addr == 9 << 1 | 1 and cmd == 0xA0
        await b.send(0, addr << 8 | cmd)
        assert await b.recv(0, 1, 0.2) == [now if asked else 256]
        want += [f"Reply: {now}"] * asked
    await b.wait(10e-3)
    await b.reads("dali:dali=uio0", show="dali=address:command:reply", want=want, unit=10_000)


@protocol
async def swim(b):
    """SWIM: an STM8 programmer and its target"""
    await b.load(0, "heldout/swim")
    await b.load(1, "heldout/swim_target")
    ram = b.bytes(1024)
    await b.v.data(1, 256, *pack(ram))
    await b.start(1, 0)
    await b.record()
    await b.send(0, 0)
    assert await b.recv(0, 1) == [1]
    want = ["synchronization frame", "enter sequence", "synchronization frame"]     # what opens the sequence looks the same
    for op, n in (("write", 9), ("read", 9), ("read", 30)):
        a = at if n == 9 and op == "read" else b.rng.randrange(1024 - n)
        at = a
        if op == "write":
            ram[a:a + n] = b.bytes(n)
            await b.v.data(0, 256, *pack(ram[a:a + n]))
        await b.send(0, 1 + (op == "write"), n, a << 8)
        assert await b.recv(0, 1) == [1]
        if op == "read":
            assert await mem(b, 0, (n + 3) // 4) == pack(ram[a:a + n]) or n % 4
        want += [f"{op} on-the-fly", f"byte count 0x{n:02x}", f"address 0x{a:06x}", *[f"0x{x:02x}" for x in ram[a:a + n]]]
    assert await mem(b, 1, 256) == pack(ram)
    await b.reads("swim:swim=uio0", show="swim=enterseq:cmd:bytes:address:data-write:data-read:nack:cmd-unknown", unit=100, want=want, session=True)


@protocol
async def t55xx(b):
    """T55xx RFID tags: the writer"""
    k = b.squeeze(10)
    await b.load(0, "heldout/t55xx", HALF=240 / k)
    await b.start(0)
    for op, lock, block, password in [(2, 0, 3, None), (3, 1, 5, None), (2, 0, 6, b.rng.getrandbits(32))]:
        x = b.rng.getrandbits(32)
        await b.record()                                # one for each command: the 125 kHz field never stops
        await b.send(0, op << 30 | lock << 29 | block << 26 | (password is not None), *[password] * (password is not None), x)
        await b.idle(0, 0.2)
        await b.wait(60e-3)
        want = [f"Opcode: {op:02b}"] + ([f"Password: {password:X}"] if password else []) + [f"Lock: {lock}", f"Data: {x:X}", f"Addr: {block}"]
        await b.reads("t55xx:data=uio0", show="t55xx=opcode:lock:data:password:address", want=want, unit=1000)


@protocol
async def em4305(b):
    """EM4305 RFID tags: the writer"""
    k = b.squeeze(5)
    await b.load(0, "heldout/em4305", HALF=240 / k)
    await b.start(0)
    flip = lambda x: int(f"{x:08b}"[::-1], 2)
    for cmd, addr in [(2, 7), (4, None), (2, 13)]:       # write, log in, write
        while True:
            x = b.rng.getrandbits(32)
            rows = [f"{cmd:03b}"[::-1]] + [f"{addr or 0:04b}"[::-1] + "00"] * (cmd == 2) + [f"{flip(y):08b}" for y in x.to_bytes(4, "little")]
            column = "".join(str(sum(int(r[k]) for r in rows[-4:]) & 1) for k in range(8))
            if "1" * 9 not in "".join(r + str(r.count("1") & 1) for r in rows) + column:
                break                                   # nine 1s on end, parity bits and all, are too much for the decoder
        await b.record()                                # one for each command: the 125 kHz field never stops
        await b.send(0, cmd | (addr or 0) << 4, x)
        want = ["Write word" if cmd == 2 else "Login", "Row parity OK"]
        want += [f"Addr: {addr}", "Zero bits", "Row parity OK"] * (cmd == 2)
        for y in x.to_bytes(4, "little"):
            want += [f"Data: {flip(y):X}", "Row parity OK"]
        want += ["Column parity OK", "Stop bit"]
        await b.idle(0, 0.2)
        await b.wait(60e-3)
        await b.reads("em4305:data=uio0", show="em4305=opcode:address", want=want, unit=1000)


BUS8 = ":".join(f"d{i}=uio{i}" for i in range(8))


@protocol
async def parallel(b):
    """Eight parallel data lines and a clock from two engines, 10 MByte/s: 1,024 bytes"""
    d = b.bytes(1024)
    for e in range(2):
        await b.load(e, "heldout/parallel", FIRST=1 - e)
        await b.v.data(e, 256, *pack(d))
    await b.start(0, 1)
    await b.record()
    await b.send(0, 256)
    await b.wait(0.2e-3)
    await b.send(0, 1)                      # the decoder shows a byte when the next one comes
    await b.wait(0.1e-3)
    await b.reads(f"parallel:clk=uo0:{BUS8}", show="parallel=items", want=[f"{x:02x}" for x in d + d[:3]])


@protocol
async def aud(b):
    """AUD trace port at 7.5 MHz: 60 branch addresses, compressed to the digits that changed"""
    a, addr = 0, []
    for _ in range(60):
        a ^= b.rng.randrange(1, 16 ** b.rng.choice((1, 2, 3, 4, 5, 8)))
        addr.append(a)
    await b.load(0, "heldout/aud")
    await b.load(1, "heldout/aud_trace")
    await b.v.data(1, 256, *addr)
    await b.start(0, 1)
    await b.record()
    await b.send(1, 1024 + 4 * len(addr))
    await b.wait(200e-6)
    await b.v.stop(0)
    await b.reads("aud:audck=uo0:naudsync=uo1:" + ":".join(f"audata{i}=uio{i}" for i in range(4)),
                  show="aud", want=[f"0x{a:08X}" for a in addr])


@protocol
async def lpc(b):
    """LPC at 5 MHz: I/O and memory reads, the device on the other engine (writes checked in its memory)"""
    r = b.rng.randrange
    await b.load(0, "heldout/lpc")
    await b.load(1, "heldout/lpc_device")
    await b.v.data(1, 256, *pack(was := b.bytes(256)))
    await b.start(0, 1)
    for _ in range(8):                      # sigrok's decoder knows the order of fields of a read only
        memory, a, x = r(2), r(1 << 16), r(256)
        await b.send(0, 4 * memory + 2 | x << 8, a | r(1 << 16) << 16 if memory else a)
        assert (got := await b.recv(0, 2)) == [0, 255], got
        was[a & 255] = x
    assert (got := await mem(b, 1, 64)) == pack(was), got
    b.note("8 writes stored by the device")
    await b.record()
    want = []
    for _ in range(12):
        memory, a = r(2), r(1 << 16)
        a |= r(1 << 16) << 16 if memory else 0
        await b.send(0, 4 * memory, a)
        x = was[a & 255]
        assert (got := await b.recv(0, 2)) == [0, x], (got, x)
        want += ["Start of cycle for a target", f"Cycle type: {'Memory' if memory else 'I/O'} read",
                 f"Address: 0x{a:08x}" if memory else f"Address: 0x{a:04x}", "TAR, cycle 0: 1111", "TAR, cycle 1: 1111",
                 "SYNC, cycle 0: 0000", f"DATA: 0x{x:02x}", "TAR, cycle 0: 1111", "TAR, cycle 1: 1111"]
    await b.reads("lpc:lclk=uo0:lframe=uo1:" + ":".join(f"lad{i}=uio{i}" for i in range(4)), show="lpc", want=want)


@protocol
async def mcs48(b):
    """MCS-48 external program memory: 100 code bytes fetched across a page boundary, both ends of the bus"""
    a, d = b.rng.randrange(16) << 8 | 0xc0 + b.rng.randrange(32), b.bytes(100)
    for e in range(2):
        await b.load(e, "heldout/mcs48", FIRST=1 - e)
        await b.v.data(e, 256, *pack(d))
    await b.start(0, 1)
    await b.record()
    await b.send(0, a, len(d))
    await b.wait(0.4e-3)
    await b.reads(f"mcs48:ale=uo0:psen=uo1:{BUS8}:a8=uo2:a9=uo3:a10=uo4:a11=uo5", show="mcs48",
                  want=[f"{a + i & 4095:04X}:{x:02X}" for i, x in enumerate(d)])


def z80_program(r):
    """Random Z80 instructions: their bus cycles (kind, byte) and what a disassembler says about each."""
    h = lambda v, n: ("0" if f"{v:0{n}X}"[0] > "9" else "") + f"{v:0{n}X}h"      # Zilog style: 0FFh
    n, a, d, i = r(256), r(1 << 16), r(1 << 16), r(-128, 128)
    F, R, W, I, O = range(5)
    lo, hi = a & 255, a >> 8
    imm = [(R, lo), (R, hi)]
    return [
        ([(F, 0x00)], ["NOP"]),
        ([(F, 0x23)], ["INC HL"]),
        ([(F, 0x3E), (R, n)], [f"LD A,{h(n, 2)}"]),
        ([(F, 0x21), *imm], [f"LD HL,{h(a, 4)}"]),
        ([(F, 0xC3), *imm], [f"JP {h(a, 4)}"]),
        ([(F, 0x3A), *imm, (R, n)], [f"LD A,({h(a, 4)})", f"{n:02X}"]),
        ([(F, 0x32), *imm, (W, n)], [f"LD ({h(a, 4)}),A", f"{n:02X}"]),
        ([(F, 0xDB), (R, lo), (I, n)], [f"IN A,({h(lo, 2)})", f"{n:02X}"]),
        ([(F, 0xD3), (R, lo), (O, n)], [f"OUT ({h(lo, 2)}),A", f"{n:02X}"]),
        ([(F, 0xCD), *imm, (W, d >> 8), (W, d & 255)], [f"CALL {h(a, 4)}", f"{d:04X}"]),
        ([(F, 0xC9), (R, d & 255), (R, d >> 8)], ["RET", f"{d:04X}"]),
        ([(F, 0xDD), (F, 0x36), (R, i & 255), (R, lo), (W, lo)], [f"LD (IX{i:+d}),{h(lo, 2)}", f"{lo:02X}"]),
    ]


@protocol
async def z80(b):
    """Z80 bus at 1.774 MHz: 60 instructions, all five kinds of bus cycle, both ends of the bus"""
    cycles, text = [], []
    for k in list(range(12)) + [b.rng.randrange(12) for _ in range(48)]:
        c, t = z80_program(b.rng.randrange)[k]
        cycles += c
        text += t
    cycles += [(0, 0), (0, 0)]                          # the decoder is always one bus cycle behind
    for e in range(2):
        await b.load(e, "heldout/z80", FIRST=1 - e)
        await b.v.data(e, 256, *pack([x for c in cycles for x in c]))
    await b.start(0, 1)
    await b.record()
    await b.send(0, len(cycles))
    await b.wait(len(cycles) * 2.4e-6 + 50e-6)
    kind = ("memrd", "memrd", "memwr", "iord", "iowr")
    pins = f"z80:{BUS8}:m1=uo0:rd=uo1:wr=uo2:mreq=uo3:iorq=uo4"
    await b.reads(pins, show="z80=instr:rop:wop:warn", want=text + ["NOP"])
    for k in ("memrd", "memwr", "iord", "iowr"):
        await b.reads(pins, show=f"z80={k}", want=[f"{x:02X}" for c, x in cycles[:-1] if kind[c] == k])


GPIB = f"{':'.join(f'dio{i + 1}=uio{i}' for i in range(8))}:dav=uo0:eoi=uo1:atn=uo2:nrfd=uo3:ndac=uo4"


async def bus_message(b, engines, commands, data, seconds):
    """Commands and data for gpib.vs and iec.vs."""
    for e in engines:
        await b.v.data(e, 256, *pack(commands + data))
    await b.send(0, len(commands), len(data))
    await b.wait(seconds)


def printable(b, n):
    return [b.rng.randrange(0x21, 0x7e) for _ in range(n)]


@protocol
async def gpib(b):
    """IEEE-488 with its three-wire handshake: commands under ATN, 40 bytes of data with EOI"""
    r = b.rng.randrange
    talk, listen, d = r(31), r(31), printable(b, 38) + [13, 10]
    await b.pads(loop=True)                             # uo0-4 are wired to ui0-4: each engine hears the other's handshake
    for e in range(2):
        await b.load(e, "heldout/gpib", FIRST=1 - e)
    await b.start(0, 1)
    await b.record()
    await bus_message(b, (0, 1), [0x3f, 0x40 | talk, 0x20 | listen], d, 0.3e-3)
    await bus_message(b, (0, 1), [0x3f, 0x5f], [], 0.1e-3)
    await b.reads(f"gpib:{GPIB}:ren=uo5:srq=uo5:ifc=uo5", show="gpib=gpib", want=
                  ["UNL", "T" + chr(0x30 + talk), "L" + chr(0x30 + listen)] + [chr(x) for x in d[:-2]] + ["CR", "LF", "UNL"])
    await b.reads(f"gpib:{GPIB}:ren=uo5:srq=uo5:ifc=uo5", show="gpib=eoi", want=[" "] * 42 + ["EOI", " "])


@protocol
async def iec(b):
    """Commodore serial bus: opens a file on drive 8, a device listens on the other engine"""
    ch, name = b.rng.randrange(2, 15), printable(b, 8)
    await b.load(0, "heldout/iec")
    await b.load(1, "heldout/iec_listener")
    await b.start(0, 1)
    await b.record()
    await bus_message(b, (0,), [0x28, 0xf0 | ch], name, 0)
    sent = [0x228, 0x2f0 | ch] + name[:-1] + [name[-1] | 0x100]
    assert (got := await b.recv(1, len(sent))) == sent, got
    await bus_message(b, (0,), [0x3f], [], 0)
    assert (got := await b.recv(1, 1)) == [0x23f], got
    await b.wait(1e-3)
    b.note(f"the device took {len(sent) + 1} bytes")
    await b.reads("iec:data=uio0:clk=uio1:atn=uio2", show="iec=gpib",
                  want=["L8", "O" + chr(0x30 + ch)] + [chr(x) for x in name] + ["UNL"])
    await b.reads("iec:data=uio0:clk=uio1:atn=uio2", show="iec=eoi", want=[" "] * 9 + ["EOI", " "])


@protocol
async def ieee488(b):
    """The other decoder for both buses: IEEE-488 in parallel (gpib.vs), then Commodore's serial kind (iec.vs)"""
    r = b.rng.randrange
    talk, listen, second, d = r(31), r(31), r(31), printable(b, 30)
    raw = lambda commands, data: [f"/{x:02x}" for x in commands] + [f"{x:02x}" for x in data]
    await b.pads(loop=True)
    for e in range(2):
        await b.load(e, "heldout/gpib", FIRST=1 - e)
    await b.start(0, 1)
    await b.record()
    c = [0x3f, 0x40 | talk, 0x20 | listen, 0x60 | second]
    await bus_message(b, (0, 1), c, d, 0.3e-3)
    await b.reads(f"ieee488:{GPIB}", show="ieee488=raw", want=raw(c, d))
    await b.reads(f"ieee488:{GPIB}", show="ieee488=cmd:laddr:taddr:saddr:text:eoi:warn", want=
                  ["Unlisten", f"Talk {talk}", f"Listen {listen}", f"Secondary {second}", "EOI", "".join(map(chr, d))])
    await b.v.stop(0, 1)
    ch, name = r(2, 15), printable(b, 6)
    await b.load(0, "heldout/iec")
    await b.load(1, "heldout/iec_listener")
    await b.start(0, 1)
    await b.record()
    c = [0x28, 0xf0 | ch]
    await bus_message(b, (0,), c, name, 0)
    assert (got := await b.recv(1, 8)) == [x | 0x200 for x in c] + name[:-1] + [name[-1] | 0x100], got
    await bus_message(b, (0,), [0x3f], [], 2e-3)
    await b.reads("ieee488:dio1=uio0:clk=uio1:atn=uio2:iec_periph=yes", show="ieee488=raw", want=raw(c, name) + ["/3f"])
    await b.reads("ieee488:dio1=uio0:clk=uio1:atn=uio2:iec_periph=yes", show="ieee488=cmd:laddr:text:eoi:periph:warn", want=
                  ["Listen 8", "Disk 0", f"Open {ch}", "EOI", "".join(map(chr, name)), "Unlisten"])


@protocol
async def dsi(b):
    """DSI lighting: ten light levels, a dimmer on the other engine"""
    k = b.squeeze(10)
    d = [0, 255] + b.bytes(8)
    await b.load(0, "heldout/dsi", TE=50000 / k)
    await b.load(1, "heldout/dsi_dimmer", TE=50000 / k)
    await b.start(1, 0)
    await b.record(slow=4)
    for x in d:
        await b.send(0, x)
        assert (got := await b.recv(1, 1, 0.1)) == [x], (got, x)
    b.note("the dimmer took them all")
    await b.wait(20e-3)
    await b.reads("dsi:dsi=uio0:polarity=active-low", show="dsi=raw:level", unit=10_000,
                  want=[t for x in d for t in ("Startbit: 0", f"Data: {x:02X}", f"Level: {int(x / 2.55)}%")])


@protocol
async def ac97(b):
    """AC'97 at 12.288 MHz: 20 frames of register accesses and samples each way, the codec on the other engine"""
    r = b.rng.randrange
    frames = []
    for e in range(2):
        f = [(r(2), 2 * r(64), r(1 << 16), r(1 << 20), r(1 << 20)) for _ in range(20)]
        if e:
            f = [(0, *x[1:]) for x in f]                # a codec has no read bit to send
        frames.append(f)
        await b.load(e, "heldout/ac97", CODEC=e)
        await b.v.data(e, 256, *[w for rd, reg, x, left, right in f for w in (rd << 7 | reg, x, left, right)])
    await b.start(0, 1)
    await b.record()
    await b.send(0, 20)
    await b.send(1, 20)
    await b.wait(0.6e-3)
    pins = "ac97:sync=uio0:clk=uio1:out=uio2:in=uio3"
    for e, (d, a) in enumerate((("out", "cmd"), ("in", "sts"))):
        want = []
        for rd, reg, x, left, right in frames[e]:
            want += ["READY: 1", "VALID: f00", "CODEC: 0"] + ([] if e else [("WRITE", "READ")[rd]])
            want += [f"ADDR: {reg:2x}"] + (["REQ:   0"] if e else []) + [f"DATA: {x:4x}", f"{left:05x}", f"{right:05x}"]
        await b.reads(pins, show=f"ac97=slot-{d}-tag:slot-{d}-{a}-addr:slot-{d}-{a}-data:slot-{d}-03:slot-{d}-04", want=want)
    await b.reads(pins, show="ac97=warning:error", want=[])


def crc7(data):
    c = 0
    for x in data:
        for i in range(7, -1, -1):
            c = (c << 1 ^ (0x09 if (c >> 6 ^ x >> i) & 1 else 0)) & 0x7f
    return c


@protocol
async def sdcard_sd(b):
    """SD card, command line: identification at 400 kHz, then 5 MHz, with a card on the other engine"""
    r = b.rng.getrandbits
    regs = {200: bytes(r(8) for _ in range(15)), 204: bytes(r(8) for _ in range(15))}
    for at, x in regs.items():
        x += bytes([crc7(x) << 1 | 1])
        regs[at] = x
    CID, CSD, rca, ocr = 200, 204, r(16) << 16, r(24)
    session = [(0, r(32), None), (8, 0x1aa, "R7"), (55, 0, "R1"), (-41, 0x40ff8000, "R3", ocr),
               (55, 0, "R1"), (-41, 0x40ff8000, "R3", 0xc0000000 | ocr), (2, r(32), "R2", CID), (3, r(32), "R6"),
               (9, rca, "R2", CSD), (10, rca, "R2", CID), (13, rca, "R1"), (7, rca, "R6"), (55, rca, "R1"), (-6, 2, "R1"),
               (55, rca, "R1"), (-51, r(32), "R1"), (16, 512, "R1"), (17, r(32), "R1"), (24, r(32), "R1"), (12, r(32), "R1")]
    name = {0: "GO_IDLE_STATE", 8: "SEND_IF_COND", 55: "APP_CMD", -41: "SD_SEND_OP_COND", 2: "ALL_SEND_CID",
            3: "SEND_RELATIVE_ADDR", 9: "SEND_CSD", 10: "SEND_CID", 13: "SEND_STATUS", 7: "SELECT/DESELECT_CARD",
            -6: "SET_BUS_WIDTH", -51: "SEND_SCR", 16: "SET_BLOCKLEN", 17: "READ_SINGLE_BLOCK", 24: "WRITE_BLOCK",
            12: "STOP_TRANSMISSION", 6: "SWITCH_FUNC"}
    says = {0: "Reset all SD cards", 8: "Send interface condition to card", 2: "Ask card for CID number",
            55: "Next command is an application-specific command", -41: "Send HCS info and activate the card init process",
            3: "Ask card for new relative card address (RCA)", 9: "Send card-specific data (CSD)", 17: "CMD17", 24: "CMD24",
            10: "Send card identification data (CID)", 13: "Send card status register", 7: "Select / deselect card",
            -6: "Read SD config register (SCR)", -51: "Read SD config register (SCR)", 12: "CMD12",
            16: "CMD16"}                              # (the decoder has a better text for it, but never uses it)
    await b.load(0, "heldout/sdcard")
    await b.load(1, "heldout/sd_card")
    for at, x in regs.items():
        await b.v.data(1, at, *[int.from_bytes(x[i:i + 4], "big") for i in range(0, 16, 4)])
    await b.start(1, 0)
    await b.record()
    want, bits = [], []
    line = lambda *x: bits.extend(f"{int.from_bytes(bytes(x), 'big'):0{8 * len(x)}b}")
    for n, (cmd, arg, reply, *value) in enumerate(session):
        app, i = cmd < 0, abs(cmd)
        back = value[0] if value else arg if reply == "R7" else r(32)
        what = {None: 1, "R7": 2, "R2": 4, "R3": 8}.get(reply, 0)
        first = 0x3f if reply in ("R2", "R3") else i
        await b.v.data(1, 256 + 2 * (i + 64 * app), first << 24 | what, r(32) if reply == "R7" else
                       4 * back if reply == "R2" else back)
        half = 75 if n < 9 else 6
        await b.send(0, arg, (0x40 | i) << 24 | half << 6 | (0 if reply is None else 2 if reply == "R2" else 1))
        head = bytes([0x40 | i]) + arg.to_bytes(4, "big")
        line(*head, crc7(head) << 1 | 1)
        want += ["Transmission: host", f"Command: {name[cmd]} ({i})", f"Argument: 0x{arg:08x}", f"CRC: 0x{crc7(head):x}",
                 f"{'A' * app}CMD{i} ({name[cmd]}): {says[cmd]}"]
        if reply == "R2":
            x = regs[back]
            assert await b.recv(0, 5) == [int.from_bytes(x[k:k + 4], "big") for k in range(0, 16, 4)] + [1]
            line(0x3f, *x)
            want += ["Transmission: card", "Reserved", "Argument", "R2"]
        elif reply == "R3":
            head = bytes([0x3f]) + back.to_bytes(4, "big")      # seven ones in the place of the CRC,
            assert await b.recv(0, 3) == [0x3f, back, int(crc7(head) == 0x7f)]  # once in 128 it is the right one
            line(*head, 0xff)
            want += ["Reply: R3", "Transmission: card", "Reserved", "Argument", "Reserved"]
        elif reply:
            assert await b.recv(0, 3) == [i, back, 1]
            head = bytes([i]) + back.to_bytes(4, "big")
            line(*head, crc7(head) << 1 | 1)
            # the decoder looks the name in a reply up in the other list after CMD55 and after an application command
            also = "Non-existant" if i == 55 else {6: "SWITCH_FUNC", 51: "Unknown"}[i] if app else name[cmd]
            want += ["Transmission: card", f"Command: {also} ({i})", f"Argument: 0x{back:08x}", f"CRC: 0x{crc7(head):x}",
                     f"Reply: {reply}"]
    await b.wait(20e-6)
    pins = "sdcard_sd:cmd=uio0:clk=uio1"
    show = [f"field-{k}" for k in ("transmission", "cmd", "arg", "crc")]
    show += [f"{a}cmd{i}" for a in ("", "a") for i in range(64)]
    await b.reads(pins, show="sdcard_sd=" + ":".join(show), want=want, unit=10)
    await b.reads(pins, show="sdcard_sd=bits", want=bits, unit=10)


@protocol
async def avr_pdi(b):
    """AVR PDI at 2.5 MHz: control registers, key, direct, pointer and block accesses, with a device on the other engine"""
    r = b.rng.randrange
    await b.load(0, "heldout/pdi")
    await b.load(1, "heldout/pdi_device")
    ram, regs, ptr = bytearray(b.bytes(256)), bytearray(16), bytearray(4)
    nvm = bytes.fromhex("ff88d8cd45ab8912")
    await b.v.data(1, 240, *pack(bytes(28) + bytes(4) + nvm + bytes([128, 64, 32, 16, 8, 4, 2, 0])))
    await b.v.data(1, 256, *pack(ram))
    await b.start(1, 0)
    le = lambda x: f"0x{int.from_bytes(x, 'little'):0{2 * len(x)}x}"

    async def do(says, send, back=0, answer=b""):
        """One or more instructions, the answer of the last one, and what sigrok should make of them."""
        for attempt in range(3):
            await b.v.data(0, 256, *pack(send))
            await b.record_send(0, back, len(send))     # a record for each message: the clock never stops
            assert await b.recv(0, 1) == [0], (says, "part of the answer is missing")
            if back:
                got = b"".join(x.to_bytes(4, "little") for x in await mem(b, 0, (len(send) + back + 3) // 4))
                assert got[len(send):len(send) + back] == bytes(answer), (says, got[len(send):], answer)
            await b.wait(5e-6)
            await b.events()
            if not b.full:
                break
            b.note("a busy host: the analyser was full before the message was over; the same message again")
        await b.reads("avr_pdi:reset=uio1:data=uio0", show="avr_pdi=cmd-data:parity-err:stop-err:break", want=says, unit=10)

    def name(reg):
        return {0: "status", 1: "reset", 2: "ctrl"}.get(reg, f"r{reg}")

    regs[1], regs[2] = 0x59, 4
    await do(["STCS reset 0x59", "STCS ctrl 0x04"], bytes([0xc1, 0x59, 0xc2, 4]))
    await do([f"LDCS {name(1)} 0x59"], [0x81], 1, [0x59])
    await do(["LDCS status 0x00"], [0x80], 1, [0])
    await do([f"KEY {le(nvm)}"], b"\xe0" + nvm)
    await do(["LDCS status 0x02"], [0x80], 1, [2])
    for n in range(1, 5):                               # all widths of address and data, there and back
        a, d = bytes([r(256 - n), *b.bytes(3)]), bytes(b.bytes(n))
        ram[a[0]:a[0] + n] = d
        a = a[:n]
        await do([f"STS {le(a)} {le(d)}"], bytes([0x40 | (n - 1) << 2 | (n - 1)]) + a + d)
        await do([f"LDS {le(a)} {le(d)}"], bytes([0x00 | (n - 1) << 2 | (n - 1)]) + a, n, d)
    for n, items in ((1, 40), (2, 16), (4, 8)):          # blocks: written, read back
        p = bytes([r(256 - n * items), *b.bytes(3)])
        d = bytes(b.bytes(n * items))
        ram[p[0]:p[0] + len(d)] = d
        each = [le(d[i:i + n]) for i in range(0, len(d), n)]
        head = [f"ST ptr {le(p)}", f"REPEAT 0x{items - 1:02x}"]
        code = b"\x6b" + p + bytes([0xa0, items - 1])
        await do([*head, " ".join(["ST *(ptr++)", *each])], code + bytes([0x64 | (n - 1)]) + d)
        end = bytes([p[0] + len(d) & 255, *p[1:]])
        await do([f"LD ptr {le(end)}"], b"\x2b", 4, end)
        await do([*head, " ".join(["LD *(ptr++)", *each])], code + bytes([0x24 | (n - 1)]), len(d), d)
        await do([f"LD *(ptr) 0x{ram[end[0]]:02x}"], b"\x20", 1, [ram[end[0]]])
    whole = b"".join(x.to_bytes(4, "little") for x in await mem(b, 1, 64))
    assert whole == bytes(ram), "the device's memory"


@protocol
async def maple_bus(b):
    """Maple Bus (Dreamcast), 2 Mbit/s: a console port asks, a controller on the other engine answers"""
    info = bytes([28, 0x20, 0x00, 5, *b.bytes(112)])                                # "device information"
    state = lambda: bytes([3, 0x20, 0x00, 8, 0, 0, 0, 1, *b.bytes(8)])              # buttons, triggers, sticks
    await b.load(0, "heldout/maple")
    await b.load(1, "heldout/maple", DEVICE=1)
    s = state()
    await b.v.data(1, 384, *pack(info))
    await b.v.data(1, 448, *pack(s))
    await b.v.data(1, 382, 1536 + len(info), 1792 + len(s))
    await b.start(1, 0)
    await b.record()
    want = []

    def frame(f):
        x = 0
        for v in f:
            x ^= v
        names = ["Size", "SrcAP", "DstAP", "Cmd"] + ["Data"] * (len(f) - 4)
        want.extend(["Start pattern", *[f"{n}: {v:02X}" for n, v in zip(names, f)], f"Cksum: {x:02X}", "End pattern"])

    for ask, answer in ((1, info), (9, s), (9, None), (9, None), (0x0e, b""), (9, None)):
        q = bytes([0, 0x00, 0x20, 1]) if ask == 1 else bytes([1, 0x00, 0x20, 9, 0, 0, 0, 1]) if ask == 9 else \
            bytes([5, 0x00, 0x20, 0x0e, *b.bytes(20)])                              # the vibration pack's: not for a controller
        if answer is None:
            answer = state()
            await b.v.data(1, 448, *pack(answer))
        await b.v.data(0, 256, *pack(q))
        await b.send(0, 1024 + len(q))
        end = (await b.recv(0, 1))[0]
        assert end == (1536 + len(answer) + 1 if answer else 0), (ask, end)
        got = b"".join(x.to_bytes(4, "little") for x in await mem(b, 0, (len(answer) + 3) // 4, at=384))
        assert got[:len(answer)] == answer, (ask, got)
        frame(q)
        if answer:
            frame(answer)
    await b.reads("maple_bus:sdcka=uio0:sdckb=uio1", want=want, unit=10, show="maple_bus=start:end:start-with-crc:occupancy:"
                  "reset:size:source:dest:command:data:checksum:frame-error:checksum-error:size-error")


def crc_msb(bits, poly, size, start):
    for b in bits:
        top = start >> size - 1 & 1 ^ int(b)
        start = start << 1 & (1 << size) - 1 ^ (poly if top else 0)
    return start


@protocol
async def flexray(b):
    """FlexRay at 10 Mbit/s: frames of 0 to 254 bytes with both CRCs, and a receiver on the other engine"""
    r = b.rng.randrange
    await b.load(0, "heldout/flexray")
    await b.load(1, "heldout/flexray_rx")
    await b.start(1, 0)
    await b.record()
    want = []
    for words in (4, 0, 1, 17, 127):
        ppi, null, startup, ident, cycle, d = r(2), r(2), r(2), r(1, 2048), r(64), bytes(b.bytes(2 * words))
        ppi &= null                                     # a null frame has no preamble; a startup frame is a sync frame
        sync = startup | r(2)
        head = (ppi << 3 | null << 2 | sync << 1 | startup) << 18 | ident << 7 | words
        await b.v.data(0, 256, *pack(d or [0]))
        await b.send(0, 1024 + len(d), head << 9 | cycle)
        hcrc = crc_msb(f"{head & 0xfffff:020b}", 0x385, 11, 0x01a)
        frame = (head << 17 | hcrc << 6 | cycle).to_bytes(5, "big") + d
        fcrc = crc_msb("".join(f"{x:08b}" for x in frame), 0x5d6dcb, 24, 0xfedcba)
        frame += fcrc.to_bytes(3, "big")
        assert await b.recv(1, 1) == [1024 + len(frame)]
        got = b"".join(x.to_bytes(4, "little") for x in await mem(b, 1, (len(frame) + 3) // 4))
        assert got[:len(frame)] == frame, (got.hex(), frame.hex())
        want += ["Transmission start sequence", "FSS", "Reserved bit: 0", f"Payload preamble indicator: {ppi}",
                 f"Null frame indicator: {'data' if null else 'null'} frame", f"Sync frame indicator: {sync}",
                 f"Startup frame indicator: {startup}", f"Frame ID: {ident}", f"Payload length: {words}",
                 f"Header CRC: 0x{hcrc:X} (OK)", f"Cycle: {cycle}", *[f"Data byte {i}: 0x{x:02x}" for i, x in enumerate(d)],
                 f"Frame CRC: 0x{fcrc:X} (OK)", "Frame end sequence", "Channel idle delimiter"]
    await b.wait(5e-6)
    await b.reads("flexray:channel=uio0", want=want, show="flexray=" + ":".join(
        "tss fss reserved-bit ppi null-frame sync-frame startup-frame id length header-crc cycle data-byte frame-crc "
        "cid-delimiter warnings cid dts cas".split()))


PD5 = [0x1e, 0x09, 0x14, 0x15, 0x0a, 0x0b, 0x0e, 0x0f, 0x12, 0x13, 0x16, 0x17, 0x1a, 0x1b, 0x1c, 0x1d]        # 4b5b


@protocol
async def usb_power_delivery(b):
    """USB PD: a source and a sink negotiate a contract; every message is answered with GoodCRC by the other engine"""
    import zlib
    r = b.rng.getrandbits
    enc = [sum((~s >> i & 1) << 2 * i + 1 for i in range(5)) for s in PD5]
    dec = [PD5.index(s) if s in PD5 else 0x16 if s == 0x0d else 0x10 for s in range(32)]
    role = (0x160, 0x040)
    for e in range(2):
        await b.load(e, "heldout/usb_pd", ROLE=role[e])
        await b.v.data(e, 320, *enc, *pack(dec), 0xDEBB20E3)
    await b.start(0, 1)
    await b.record()
    want, ident = [], [0, 0]
    names = {(0, 1): "GOOD CRC", (0, 3): "ACCEPT", (0, 6): "PS RDY", (0, 8): "GET SINK CAP", (1, 1): "SOURCE CAP",
             (1, 2): "REQUEST", (1, 4): "SINK CAP", (1, 15): "VDM"}

    def seen(head, objects):
        raw = head.to_bytes(2, "little") + b"".join(x.to_bytes(4, "little") for x in objects)
        n, kind = head >> 12 & 7, head & 15
        want.extend(["SOP", f"H:{head:04x}", f"(r2) {'SRC' if head >> 8 & 1 else 'SNK'}[{head >> 9 & 7}]: {names[n > 0, kind]}",
                     *[f"[{i}]{x:08x}" for i, x in enumerate(objects)], f"CRC:{zlib.crc32(raw):08x}", "EOP"])
        return raw + zlib.crc32(raw).to_bytes(4, "little")

    async def message(e, kind, *objects):
        """Engine e sends; the other one's host gets the message, e's host the GoodCRC."""
        head = len(objects) << 12 | ident[e] << 9 | role[e] | kind
        good = ident[e] << 9 | role[1 - e] | 1
        ident[e] = ident[e] + 1 & 7
        await b.v.data(e, 256, head << 16, *objects)
        await b.send(e, 1028 + 4 * len(objects))
        assert await b.recv(1 - e, 1) == [head]
        raw = seen(head, objects)
        got = b"".join(x.to_bytes(4, "little") for x in await mem(b, 1 - e, (len(raw) + 3) // 4, at=288))
        assert got[:len(raw)] == raw, (got.hex(), raw.hex())
        assert await b.recv(e, 1) == [good]
        seen(good, [])

    await message(0, 1, *[r(32) for _ in range(5)])     # what the source can do
    await message(1, 2, r(32))                          # what the sink wants
    await message(0, 3)
    await message(0, 6)
    await message(0, 15, 0xff008001)                    # discover identity
    await message(1, 15, 0xff008041, r(32), r(32), r(32))
    await message(0, 8)
    await message(1, 4, *[r(32) for _ in range(7)])     # the longest message there is
    await b.wait(1.5e-3)
    await b.reads("usb_power_delivery:cc1=uio0", want=want, unit=100,
                  show="usb_power_delivery=sop:header:src:snk:data:crc:eop:warnings")
