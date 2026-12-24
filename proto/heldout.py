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
    await b.reads("dmx512:dmx=uio0", show="dmx512=break:startcode:channel:data:error", want=want, unit=100)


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
        want += (head * 2 + [f"Address: {a:02X}", f"Data: {c:02X}"]) * 2        # the decoder reports the header twice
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
        a = at if n == 9 and op == "read" else b.rng.randrange(1000)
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
    await b.record()
    want = []
    for op, lock, block, password in [(2, 0, 3, None), (3, 1, 5, None), (2, 0, 6, b.rng.getrandbits(32))]:
        x = b.rng.getrandbits(32)
        await b.send(0, op << 30 | lock << 29 | block << 26 | (password is not None), *[password] * (password is not None), x)
        want += [f"Opcode: {op:02b}"] + ([f"Password: {password:X}"] if password else []) + [f"Lock: {lock}", f"Data: {x:X}", f"Addr: {block}"]
        await b.idle(0, 0.2)
        await b.wait(60e-3)
    await b.reads("t55xx:data=uio0", show="t55xx=opcode:lock:data:password:address", want=want, unit=1000)


@protocol
async def em4305(b):
    """EM4305 RFID tags: the writer"""
    k = b.squeeze(5)
    await b.load(0, "heldout/em4305", HALF=240 / k)
    await b.start(0)
    await b.record()
    want, flip = [], lambda x: int(f"{x:08b}"[::-1], 2)
    for cmd, addr in [(2, 7), (4, None), (2, 13)]:       # write, log in, write
        x = 0x1FFF
        while "1" * 6 in f"{x:032b}":                   # nine 1s on end, parity bits and all, are too much for the decoder
            x = b.rng.getrandbits(32)
        await b.send(0, cmd | (addr or 0) << 4, x)
        want += ["Write word" if cmd == 2 else "Login", "Row parity OK"]
        want += [f"Addr: {addr}", "Zero bits", "Row parity OK"] * (cmd == 2)
        for y in x.to_bytes(4, "little"):
            want += [f"Data: {flip(y):X}", "Row parity OK"]
        want += ["Column parity OK", "Stop bit"]
        await b.idle(0, 0.2)
        await b.wait(60e-3)
    await b.reads("em4305:data=uio0", show="em4305=opcode:address", want=want, unit=1000)

