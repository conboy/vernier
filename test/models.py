"""Protocol models that know nothing about Vernier: they only see pads and time."""
import cocotb
from cocotb.triggers import Timer, Edge, First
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
    for b in bits:
        data.pull(b)
        await Timer(q, "us")
        clk.pull(0)
        await Timer(2 * q, "us")
        clk.pull(1)
        await Timer(q, "us")
