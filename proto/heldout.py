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
