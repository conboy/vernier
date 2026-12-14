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
