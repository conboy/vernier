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
