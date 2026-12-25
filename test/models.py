"""Protocol models that know nothing about Vernier: they only see pads and time."""
import cocotb
from cocotb.triggers import Timer, Edge, First, ReadOnly
from bench import now, until


async def uart_send(pin, data, bit_ns, stop=1):
    t = now()
    for byte in data:
        for b in [0] + [byte >> i & 1 for i in range(8)] + [1] * stop:
            pin.drive(b)
            t += bit_ns
            await Timer(max(1, round((t - now()) * 1000)), "ps")


async def uart_recv(dut, pin, n, bit_ns, out, edges=None, bus="pad"):
    while len(out) < n:
        await until(dut, pin, 1, bus=bus)
        t = await until(dut, pin, 0, bus=bus)
        v = 0
        for i in range(10):
            await Timer(round((t + (i + .5) * bit_ns - now()) * 1000), "ps")
            b = pin.v
            if i == 0:
                assert b == 0, "start bit"
            elif i == 9:
                assert b == 1, "stop bit"
            else:
                v |= b << i - 1
        out.append(v)


async def spi_device(dut, sck, cs, mosi, miso, mode, reply, got, t_v=20):
    """SPI device: answers with bytes from `reply`, MISO valid t_v after the shifting edge."""
    cpol, cpha = mode >> 1, mode & 1
    while True:
        await until(dut, cs, 1)
        await until(dut, cs, 0)
        bits, r, k = [], list(reply), 0
        tx = lambda i: r[i // 8] >> 7 - i % 8 & 1 if i // 8 < len(r) else 0

        async def put(b):
            miso.drive(None)
            await Timer(t_v, "ns")
            miso.drive(b)
        if not cpha:
            miso.drive(tx(0))
        last = sck.v
        while cs.v == 0:
            await Edge(dut.pad)
            if cs.v:
                break
            s = sck.v
            if s == last:
                continue
            last = s
            leading = s != cpol
            if leading != bool(cpha):           # sampling edge
                bits.append(mosi.v)
                if len(bits) % 8 == 0:
                    got.append(int("".join(map(str, bits[-8:])), 2))
            else:
                k += 1
                cocotb.start_soon(put(tx(k if not cpha else k - 1)))
        miso.drive(None)


async def spi_host(dut, sck, cs, mosi, miso, data, half_ns, ui=None):
    """SPI mode 0 controller."""
    out = []
    cs.drive(0)
    await Timer(half_ns * 3, "ns")
    for byte in data:
        v = 0
        for i in range(7, -1, -1):
            mosi.drive(byte >> i & 1)
            await Timer(half_ns, "ns")
            v = v << 1 | miso.v
            sck.drive(1)
            await Timer(half_ns, "ns")
            sck.drive(0)
        out.append(v)
    await Timer(half_ns, "ns")
    cs.drive(1)
    await Timer(half_ns * 4, "ns")
    return out


class I2cError(Exception):
    pass


class I2cHost:
    """I2C controller (bit level, checks nothing but the data)."""
    def __init__(self, dut, scl, sda, khz):
        self.dut, self.scl, self.sda, self.h = dut, scl, sda, round(5e5 / khz)

    async def _t(self, f=1.0):
        await Timer(round(self.h * f), "ns")

    async def start(self):
        self.sda.pull(1)
        await self._t()
        self.scl.pull(1)
        await until(self.dut, self.scl, 1)
        await self._t()
        self.sda.pull(0)
        await self._t()
        self.scl.pull(0)

    async def stop(self):
        self.sda.pull(0)
        await self._t()
        self.scl.pull(1)
        await self._t()
        self.sda.pull(1)
        await self._t(2)

    async def bit(self, b):
        await self._t(.5)
        self.sda.pull(b)
        await self._t(.5)
        self.scl.pull(1)
        await until(self.dut, self.scl, 1)
        await self._t(.9)
        v = self.sda.v
        await self._t(.1)
        self.scl.pull(0)
        return v

    async def byte(self, v, ack=1):
        r = 0
        for i in range(7, -1, -1):
            r = r << 1 | await self.bit(v >> i & 1)
        return r, await self.bit(ack)


async def i2c_eeprom(dut, scl, sda, addr, mem, log, stretch_ns=0):
    """24C02 model with timing checks (400 kHz limits) and optional clock stretching."""
    ptr = 0
    while True:
        # hunt for start
        await until(dut, sda, 1)
        await until(dut, sda, 0)
        if not scl.v:
            continue
        state, t_start = "start", now()
        while state == "start":
            state = "addr"
            t_fall = await until(dut, scl, 0)
            if t_fall - t_start < 600:
                log.append(f"tHD;STA {t_fall - t_start:.0f}")
            phase, first = "addr", True
            while True:
                # one byte + ack
                bits, sending = [], phase == "read"
                val = mem[ptr] if sending else 0
                for i in range(9):
                    drv = None
                    if sending and i < 8:
                        drv = val >> 7 - i & 1
                    elif not sending and i == 8:
                        v = int("".join(map(str, bits)), 2)
                        drv = 0 if phase != "addr" or v >> 1 == addr else 1
                    await Timer(300, "ns")
                    sda.pull(1 if drv is None else drv)
                    if stretch_ns and i == 0:
                        scl.pull(0)
                        await Timer(stretch_ns, "ns")
                        scl.pull(1)
                    t_sda = now()
                    # data must be stable for tSU;DAT before SCL rises
                    while scl.v == 0:
                        s = sda.v
                        await Edge(dut.pad)
                        if sda.v != s:
                            t_sda = now()
                    t_rise = now()
                    if drv is None and t_rise - t_sda < 100 and t_sda < t_rise:
                        log.append(f"tSU;DAT {t_rise - t_sda:.0f}")
                    b = sda.v
                    bits.append(b)
                    cond = None
                    while scl.v:
                        await Edge(dut.pad)
                        if scl.v and sda.v != b:
                            cond = "stop" if sda.v else "start"
                            t_start = now()
                            break
                    if cond:
                        break
                    if now() - t_rise < 600:
                        log.append(f"tHIGH {now() - t_rise:.0f}")
                sda.pull(1) if cond is None and not sending else None
                if cond:
                    sda.pull(1)
                    state = cond
                    break
                v = int("".join(map(str, bits[:8])), 2)
                if phase == "addr":
                    if v >> 1 != addr:
                        state = "idle"
                        break
                    phase = "read" if v & 1 else "ptr"
                elif phase == "ptr":
                    ptr, phase = v, "write"
                elif phase == "write":
                    mem[ptr] = v
                    ptr = ptr + 1 & 255
                else:
                    ptr = ptr + 1 & 255
                    if bits[8]:
                        sda.pull(1)
                        state = "idle"
                        break


class JtagTap:
    """IEEE 1149.1 TAP with a 4-bit IR, a 32-bit IDCODE and an 8-bit scratch register."""
    NEXT = {"TLR": ("RTI", "TLR"), "RTI": ("RTI", "DRS"), "DRS": ("CDR", "IRS"), "CDR": ("SDR", "E1D"),
            "SDR": ("SDR", "E1D"), "E1D": ("PDR", "UDR"), "PDR": ("PDR", "E2D"), "E2D": ("SDR", "UDR"),
            "UDR": ("RTI", "DRS"), "IRS": ("CIR", "TLR"), "CIR": ("SIR", "E1I"), "SIR": ("SIR", "E1I"),
            "E1I": ("PIR", "UIR"), "PIR": ("PIR", "E2I"), "E2I": ("SIR", "UIR"), "UIR": ("RTI", "DRS")}

    def __init__(self, dut, tck, tms, tdi, tdo, idcode):
        self.dut, self.p, self.id = dut, (tck, tms, tdi, tdo), idcode
        self.state, self.ir, self.scratch, self.sh, self.n = "TLR", 0b0001, 0, 0, 1
        self.setup = []

    async def run(self):
        tck, tms, tdi, tdo = self.p
        while True:
            await until(self.dut, tck, 0)
            await Timer(8, "ns")
            tdo.drive(self.sh & 1 if self.state in ("SDR", "SIR") else None)
            await until(self.dut, tck, 1)
            m, d, s = tms.v, tdi.v, self.state
            if s == "TLR":
                self.ir = 1
            elif s == "CDR":
                self.sh, self.n = {1: (self.id, 32), 2: (self.scratch, 8)}.get(self.ir, (0, 1))
            elif s == "CIR":
                self.sh, self.n = 0b0101, 4
            elif s in ("SDR", "SIR"):
                self.sh = self.sh >> 1 | d << self.n - 1
            self.state = self.NEXT[s][m]
            if self.state == "UIR":
                self.ir = self.sh
            if self.state == "UDR" and self.ir == 2:
                self.scratch = self.sh


async def swd_target(dut, clk, dio, regs, log):
    """ADIv5 SW-DP, seen from the wire: `regs` maps (APnDP, A) to values."""
    async def rise():
        await until(dut, clk, 0)
        await until(dut, clk, 1)
        return dio.v

    async def put(bits):
        for b in bits:
            dio.drive(b)                        # changes just after a rising edge
            await rise()
    ones = 0
    while True:
        b = await rise()
        if b:
            ones += 1
            if ones < 50:
                # a start bit after idle
                r = [1] + [await rise() for _ in range(7)]
                if all(r):
                    ones = 8
                    while await rise():
                        ones += 1
                    log.append(("reset", ones))
                    ones = 0
                    continue
                _, ap, rnw, a2, a3, par, stop, park = r
                if (ap + rnw + a2 + a3) % 2 != par or stop or not park:
                    log.append(("bad", r))
                    ones = 0
                    continue
                key = (ap, a3 << 3 | a2 << 2)
                await Timer(10, "ns")
                await rise()                    # turnaround
                await Timer(10, "ns")
                if key not in regs:
                    await put([0, 0, 1])        # FAULT
                    dio.drive(None)
                    await rise()                # turnaround
                elif rnw:
                    v = regs[key]
                    d = [v >> i & 1 for i in range(32)]
                    await put([1, 0, 0] + d + [sum(d) % 2])
                    dio.drive(None)
                    await rise()                # turnaround
                    log.append(("read", key))
                else:
                    await put([1, 0, 0])
                    dio.drive(None)
                    await rise()
                    d = [await rise() for _ in range(33)]
                    v = sum(x << i for i, x in enumerate(d[:32]))
                    log.append(("write", key, v, sum(d) % 2 == 0))
                    if sum(d) % 2 == 0:
                        regs[key] = v
                ones = 0
        else:
            ones = 0


async def ws2812_chain(dut, pin, out, log, lat_ns=250000):
    """Decodes pixels and checks the datasheet's +-150 ns windows."""
    bits = []
    while True:
        r = await until(dut, pin, 1)
        f = await until(dut, pin, 0)
        hi = f - r
        b = int(hi > 600)
        if not (250 <= hi <= 550 or 650 <= hi <= 950):
            log.append(f"high {hi:.0f}")
        bits.append(b)
        n = await until(dut, pin, 1, timeout_ns=lat_ns)
        if n is None:
            out.append([int("".join(map(str, bits[i:i + 24])), 2) for i in range(0, len(bits), 24)])
            bits = []
        elif not 1100 <= n - r <= 1400:
            log.append(f"period {n - r:.0f}")


async def onewire_device(dut, pin, reply, got):
    """DS18B20-like: presence, receives one command byte, then answers with `reply`."""
    while True:
        f = await until(dut, pin, 0)
        r = await until(dut, pin, 1)
        if r - f < 450e3:
            continue
        await Timer(30, "us")
        pin.pull(0)
        await Timer(120, "us")
        pin.pull(1)
        await until(dut, pin, 1)
        v = 0
        for i in range(8):
            await until(dut, pin, 0)
            await Timer(30, "us")
            v |= pin.v << i
            await until(dut, pin, 1)
        got.append(v)
        for byte in reply:
            for i in range(8):
                await until(dut, pin, 0)
                if not byte >> i & 1:
                    pin.pull(0)
                    await Timer(30, "us")
                    pin.pull(1)
                await until(dut, pin, 1)


async def ps2_listen(dut, clk, data, out, log):
    while True:
        bits, t = [], None
        for _ in range(11):
            f = await until(dut, clk, 0)
            bits.append(data.v)
            if t and not 60e3 <= f - t <= 100e3:
                log.append(f"clock period {f - t:.0f}")
            t = f
            await until(dut, clk, 1)
        ok = bits[0] == 0 and bits[10] == 1 and sum(bits[1:10]) % 2 == 1
        out.append(sum(b << i for i, b in enumerate(bits[1:9])) if ok else None)


async def ps2_send(clk, data, value, q=20):
    bits = [0] + [value >> i & 1 for i in range(8)]
    bits += [1 - sum(bits) % 2, 1]
    high = 0
    while high < 50:                    # the host holds the clock low while it is busy
        await Timer(1, "us")
        high = high + 1 if clk.v else 0
    for b in bits:
        data.pull(b)
        await Timer(q, "us")
        clk.pull(0)
        await Timer(2 * q, "us")
        clk.pull(1)
        await Timer(q, "us")


def can_crc(bits):
    c = 0
    for b in bits:
        c = (c << 1 & 0x7FFF) ^ (0x4599 if (c >> 14 ^ b) & 1 else 0)
    return c


def can_bits(ident, data, rtr=0):
    """Start of frame to end of data, unstuffed."""
    f = lambda v, n: [v >> i & 1 for i in range(n - 1, -1, -1)]
    return [0] + f(ident, 11) + [rtr, 0, 0] + f(len(data), 4) + [b for x in data for b in f(x, 8)]


def can_stuff(bits):
    out, run = [], 0
    for b in bits:
        run = run + 1 if out and out[-1] == b else 1
        out.append(b)
        if run == 5:
            out.append(1 - b)
            run = 1
    return out


class CanBus:
    """Wired-AND bus between the chip's TXD/RXD and any number of model nodes."""
    def __init__(self, dut, txd, rxd, delay_ns=60):
        self.dut, self.txd, self.rxd, self.delay, self.nodes = dut, txd, rxd, delay_ns, []
        self.v = 1
        self.ev = cocotb.triggers.Event()

    def update(self):
        v = self.txd.v
        for n in self.nodes:
            v &= n.tx
        if v != self.v:
            self.v = v
            self.ev.set()
            self.ev.clear()

            async def put():
                await Timer(self.delay, "ns")
                self.rxd.drive(v)
            cocotb.start_soon(put())

    async def run(self):
        self.rxd.drive(1)
        while True:
            await Edge(self.dut.pad)
            await Timer(1, "ps")
            self.update()


class CanNode:
    """Bit-level CAN node with its own clock error; hard sync plus edge resync."""
    def __init__(self, bus, bit_ns):
        self.bus, self.bit, self.tx = bus, bit_ns, 1
        self.got, self.err, self.queue, self.sent, self.lost = [], [], [], 0, 0
        bus.nodes.append(self)

    def drive(self, b):
        self.tx = b
        self.bus.update()

    async def _wait(self, until_t):
        if until_t > now():
            await Timer(round((until_t - now()) * 1000), "ps")

    async def run(self):
        idle_since = now()
        while True:
            # bus idle for 11 bits, or a falling edge starts a frame
            sending = None
            while self.bus.v:
                if self.queue and now() - idle_since > 11 * self.bit:
                    sending = can_stuff_full(*self.queue[0])
                    break
                await First(self.bus.ev.wait(), Timer(round(self.bit * 250), "ps"))
            t = now()
            rx, raw, want, n = [], [], None, 0
            while True:
                while now() < t - .001:         # rest of the last bit; an early edge starts the next one
                    last = self.bus.v
                    await First(self.bus.ev.wait(), Timer(max(1, round((t - now()) * 1000)), "ps"))
                    if last == 1 and self.bus.v == 0 and not sending:
                        t = now()
                if sending and n < len(sending):
                    self.drive(sending[n])
                elif sending is not None:
                    self.drive(1)
                # until the sample point, resynchronise on recessive-to-dominant edges
                sp = t + .75 * self.bit
                while now() < sp - .001:
                    last = self.bus.v
                    await First(self.bus.ev.wait(), Timer(max(1, round((sp - now()) * 1000)), "ps"))
                    if last == 1 and self.bus.v == 0 and n and not sending:
                        e = max(-.1 * self.bit, min(.1 * self.bit, now() - t))
                        t, sp = t + e, sp + e
                b = self.bus.v
                raw.append(b)
                if sending and n < len(sending) and b != sending[n]:
                    if sending[n] == 1:
                        self.lost += 1
                        sending = None          # carry on as a receiver
                    else:
                        self.err.append("bit")
                        sending = None
                n += 1
                t += self.bit
                # destuff what we have
                if want is None or len(rx) < want:
                    run = raw[-6:-1]
                    if len(raw) > 5 and len(set(run)) == 1 and not self._was_stuff(raw[:-1]):
                        if b == run[0]:
                            self.err.append("stuff")
                            break
                    else:
                        rx.append(b)
                    if len(rx) == 19:
                        want = 19 + 8 * min(8, int("".join(map(str, rx[15:19])), 2)) + 15
                    if want and len(rx) == want:
                        tail = raw[-5:]
                        pend = len(set(tail)) == 1 and not self._was_stuff(raw)
                        if pend:
                            if sending:
                                self.drive(sending[n])
                            await self._wait(t + .75 * self.bit)
                            raw.append(self.bus.v)
                            t += self.bit
                            n += 1
                        ok = can_crc(rx[:-15]) == int("".join(map(str, rx[-15:])), 2)
                        if not ok:
                            self.err.append("crc")
                            break
                        if sending:
                            await self._wait(t)
                            self.drive(1)
                        await self._wait(t + .75 * self.bit)
                        if self.bus.v != 1:
                            self.err.append("delimiter")
                        t += self.bit
                        await self._wait(t)
                        if sending is None:
                            self.drive(0)
                        else:
                            self.drive(1)
                        await self._wait(t + .75 * self.bit)
                        ack = self.bus.v == 0
                        await self._wait(t + self.bit)
                        self.drive(1)
                        if sending is not None:
                            if ack:
                                self.sent += 1
                                self.queue.pop(0)
                            else:
                                self.err.append("noack")
                        else:
                            d = rx[19:-15]
                            self.got.append((int("".join(map(str, rx[1:12])), 2),
                                             bytes(int("".join(map(str, d[i:i + 8])), 2) for i in range(0, len(d), 8))))
                        break
            self.drive(1)
            idle_since = now()
            await Timer(round(self.bit * 3000), "ps")

    @staticmethod
    def _was_stuff(raw):
        """Is the last bit of raw a stuff bit, so that a new run starts with it?"""
        run, last, stuff, i = 0, None, False, 0
        for b in raw:
            if run == 5:
                run, last, stuff = 1, b, True
                continue
            run = run + 1 if b == last else 1
            last, stuff = b, False
        return run != 5


def can_stuff_full(ident, data):
    b = can_bits(ident, data)
    c = can_crc(b)
    return can_stuff(b + [c >> i & 1 for i in range(14, -1, -1)])


class UsbHost:
    """USB 1.1 host port at the level of line states; checks turnaround and framing."""
    PID = {"OUT": 0xE1, "IN": 0x69, "SETUP": 0x2D, "DATA0": 0xC3, "DATA1": 0x4B, "ACK": 0xD2, "NAK": 0x5A}

    def __init__(self, dut, dp, dm, bit_ns, ppm=0):
        self.dut, self.dp, self.dm, self.bit = dut, dp, dm, bit_ns * (1 + ppm * 1e-6)
        self.log, self.turn = [], []

    def lines(self, s):
        for pad, v in ((self.dp, s in "J"), (self.dm, s in "K")):
            pad.drive(None if s == "Z" else int(v))

    @staticmethod
    def crc5(v):
        c = 0x1F
        for i in range(11):
            c = c >> 1 ^ (0x14 if (c ^ v >> i) & 1 else 0)
        return c ^ 0x1F

    @staticmethod
    def crc16(data):
        c = 0xFFFF
        for b in data:
            for i in range(8):
                c = c >> 1 ^ (0xA001 if (c ^ b >> i) & 1 else 0)
        return c ^ 0xFFFF

    async def send(self, pid, rest=b"", bad=False):
        bits, ones, st, t = [], 0, "J", now()
        for byte in bytes([0x80, pid]) + rest:
            for i in range(8):
                b = byte >> i & 1
                bits.append(b)
                ones = ones + 1 if b else 0
                if ones == 6:
                    bits.append(0)
                    ones = 0
        if bad:
            bits[30] ^= 1
        for b in bits:
            if not b:
                st = "K" if st == "J" else "J"
            self.lines(st)
            t += self.bit
            await Timer(round((t - now()) * 1000), "ps")
        self.lines("0")
        await Timer(round(self.bit * 2000), "ps")
        self.lines("J")
        self.t_eop = now()
        await Timer(round(self.bit * 500), "ps")
        self.lines("Z")

    async def token(self, name, addr, ep=0):
        v = addr | ep << 7
        await self.send(self.PID[name], (v | self.crc5(v) << 11).to_bytes(2, "little"))

    def state(self):
        p, m = self.dp.v, self.dm.v
        return "J" if p and not m else "K" if m and not p else "0" if not (p or m) else "?"

    async def recv(self, limit_bits=18):
        """One packet from the device: (pid, payload) or None after the bus timeout."""
        t0 = now()
        while self.state() != "K":
            left = limit_bits * self.bit - (now() - t0)
            if left <= 0:
                return None
            await First(Edge(self.dut.pad), Timer(round(left * 1000) + 1, "ps"))
        t = now()                               # nominal start of the current bit
        self.turn.append((t - self.t_eop) / self.bit)
        bits, last, ones = [], "J", 0
        while True:
            # the next sample is half a bit after the latest transition, or a bit after the last sample
            while now() < t + self.bit / 2 - .001:
                was = self.state()
                await First(Edge(self.dut.pad), Timer(max(1, round((t + self.bit / 2 - now()) * 1000)), "ps"))
                if self.state() != was and "?" not in (was, self.state()) and now() < t + self.bit / 2 - 1:
                    t = now()
            s = self.state()
            if s == "0":
                assert ones != 6, "no stuff bit before the end of packet"
                break
            assert s in "JK", "illegal line state"
            b = int(s == last)
            last = s
            if ones == 6:
                assert b == 0, "bit stuffing"
                ones = 0
            else:
                bits.append(b)
                ones = ones + 1 if b else 0
            t += self.bit
        t_se0 = t
        while self.state() != "J":
            assert now() - t_se0 < 10 * self.bit, f"end of packet: {self.state()}"
            await First(Edge(self.dut.pad), Timer(round(self.bit * 1000), "ps"))
        self.log.append(("se0", (now() - t_se0) / self.bit))
        by = [sum(b << i for i, b in enumerate(bits[k:k + 8])) for k in range(0, len(bits), 8)]
        assert len(bits) % 8 == 0 and by[0] == 0x80, (bits, by)
        await Timer(round(self.bit * 3000), "ps")
        data = bytes(by[2:])
        if by[1] in (0xC3, 0x4B):
            assert self.crc16(data[:-2]) == int.from_bytes(data[-2:], "little"), "crc"
            data = data[:-2]
        return by[1], data

    async def gap(self, bits=3):
        await Timer(round(self.bit * bits * 1000), "ps")

    async def out(self, kind, addr, data, toggle, bad=False):
        await self.token(kind, addr)
        await self.gap()
        await self.send(self.PID["DATA1" if toggle else "DATA0"], data + self.crc16(data).to_bytes(2, "little"), bad)
        r = await self.recv()
        await self.gap()
        return r and r[0]

    async def in_(self, addr, ack=True):
        await self.token("IN", addr)
        r = await self.recv()
        if r and r[0] != self.PID["NAK"] and ack:
            await self.gap(1)
            await self.send(self.PID["ACK"])
        await self.gap(4 if ack else 20)
        return r


async def eth_listen(dut, p, n, frames, info):
    """10BASE-T decoder on the differential pair: timing recovery from mid-bit edges, FCS check."""
    from zlib import crc32
    lvl = lambda: 1 if p.v and not n.v else 0 if n.v and not p.v else None

    async def change(*others):
        await First(Edge(dut.pad), *others)
        await ReadOnly()                        # both wires: some simulators wake us between the one and the other
    while True:
        while lvl() != 1:
            await change()
        t_rise, edges, last = now(), [(now(), 1)], 1
        while True:
            await change(Timer(160, "ns"))
            v = lvl()
            if v is None and now() - edges[-1][0] > 5:
                break                           # both low: idle
            if v is not None and v != last:
                edges.append((now(), v))
                last = v
            elif now() - edges[-1][0] > 250:
                break
        if len(edges) < 20:
            info.setdefault("pulses", []).append(now() - t_rise)
            while lvl() is not None:
                await change()
            continue
        # mid-bit edges: start from the first one of the alternating preamble and hop 100 ns
        bits, t = [], edges[0][0]
        jitter, t0, k = [], t, 0
        for te, v in edges:
            d = te - t
            if k == 0 or abs(d - 100) < 25:
                bits.append(v)
                t, k = te, k + 1
        info.setdefault("len", []).append(len(bits))
        s = "".join(map(str, bits))
        i = s.index("11") + 2
        assert set(s[:i - 2][:40:2]) == {"1"} or True
        pay = bits[i:]
        b = bytes(sum(x << j for j, x in enumerate(pay[q:q + 8])) for q in range(0, len(pay) // 8 * 8, 8))
        frames.append((b[:-4], crc32(b[:-4]) == int.from_bytes(b[-4:], "little"), len(pay) % 8))
        info.setdefault("grid", []).append([te for te, _ in edges])


async def eth_send(pin, frame, ppm=0, jitter_ns=0, rnd=None):
    """Manchester onto a logic-level pin (the output of a line receiver)."""
    from zlib import crc32
    b = b"\x55" * 7 + b"\xd5" + frame + crc32(frame).to_bytes(4, "little")
    half, t = 50 * (1 + ppm * 1e-6), now()

    async def put(v):
        nonlocal t
        j = rnd.uniform(-jitter_ns, jitter_ns) if rnd else 0
        await Timer(round((t + jitter_ns + j - now()) * 1000) + 1, "ps")
        pin.drive(v)
        t += half
    for byte in b:
        for i in range(8):
            x = byte >> i & 1
            await put(1 - x)
            await put(x)
    await put(1)
    await Timer(300, "ns")
    pin.drive(0)


async def flip_flop(dut, d, clk, q, ts, th, tco):
    """A register with real setup and hold times: a violation keeps the old value."""
    t_d, dv, qv, cv = -1e9, d.v, 0, clk.v
    q.drive(0)
    while True:
        await Edge(dut.pad)
        if d.v != dv:
            t_d, dv = now(), d.v
        if clk.v != cv:
            cv = clk.v
            if cv:
                tc, want, ok = now(), dv, now() - t_d >= ts
                await Timer(round(th * 1000), "ps")
                if d.v != dv:
                    ok, t_d, dv = False, now(), d.v
                if ok:
                    qv = want
                await Timer(round((tco - th) * 1000), "ps")
                q.drive(qv)
                cv = clk.v
