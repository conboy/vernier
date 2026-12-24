# SPDX-License-Identifier: Apache-2.0
"""One chip with its two engines on a shared set of pads, and a record of what the pads did.

The chip is either the RTL in Verilator (simlink.py) or the same RTL in the FPGA (../fpga); a
protocol in protocols.py cannot tell which.  `sigrok` hands the record to a protocol decoder
that nobody here wrote and returns what it read."""
import asyncio
import gzip
import hashlib
import os
import random
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "../sw"), os.path.join(HERE, "../fpga")]
from vernier.asm import assemble
from vernier.host import Vernier
from vernier.wave import PADS, write_vcd, sigrok

BUILD = os.path.join(HERE, "build")


class Bench:
    full = False                                        # the record was cut short
    CLK = 60e6
    K = 1

    def __init__(self, name, seed):
        self.name, self.rng = name, random.Random(f"{name} {seed}")
        self.pause = random.Random(seed)
        self.words, self.said, self.checks = {}, [], []
        os.makedirs(BUILD, exist_ok=True)

    # --- the chip
    async def load(self, e, fw, pins={}, **defs):
        """Assemble fw/<fw>.vs, load it into engine e and count its instructions."""
        with open(os.path.join(HERE, "../fw", fw + ".vs")) as f:
            prog = assemble(f.read(), pins, **defs)
        name = os.path.basename(fw)
        self.words[f"{name} on engine 1" if e and name in self.words else name] = len(prog.words)
        await self.v.load(e, prog)
        return prog

    async def pads(self, down=(), loop=False):
        """uio pads with a pull-down (the others have pull-ups); `loop` wires uo0-4 to ui0-4."""
        self.wires(sum(1 << PADS.index(p) for p in down), loop)

    async def start(self, *engines):
        await self.v.start(*engines)

    lazy = 0                                            # the longest pause between two words from the host, s

    async def send(self, e, *words):
        if not self.lazy:
            return await self.v.send(e, *words)
        for w in words:
            await self.wait(self.pause.uniform(0, self.lazy))
            await self.v.send(e, w)

    async def record_send(self, e, *words):
        """record(), and in the same breath the words (four at most) that set things off.  Next to a clock
        that never stops, the analyser is full after a few milliseconds."""
        await self.record()
        if self.lazy:
            await self.send(e, *words)
        else:
            await self.v.write(self.v._e(e, 3), *words)

    async def recv(self, e, n=1, seconds=0.02):
        """n words that engine e pushed; waits up to `seconds` for each."""
        out = []
        while len(out) < n:
            end = self.now() + seconds
            while not (k := (await self.v.status(e)).rx):
                if self.now() > end:
                    raise TimeoutError(f"engine {e}: {len(out)} of {n} words: {out}, {await self.v.status(e)}")
                await self.wait(seconds / 200)
            for _ in range(min(k, n - len(out))):
                out.append(await self.v.read(0x10 * (e + 1) + 3))
        return out

    async def idle(self, e, seconds=0.02):
        """Until engine e has taken every queued word."""
        end = self.now() + seconds
        while (await self.v.status(e)).tx:
            assert self.now() < end, f"engine {e} does not take its words: {await self.v.status(e)}"
            await self.wait(seconds / 200)

    async def on_time(self):
        """No engine that ran has missed a deadline or lost a word."""
        for e in range(2):
            s = await self.v.status(e)
            assert not s.late and not s.overflow, (e, s)

    def bytes(self, n):
        return [self.rng.randrange(256) for _ in range(n)]

    def note(self, s):
        self.said.append(s)

    keep = None                                         # a directory for the records and what sigrok read in them

    # --- the judge
    async def sigrok(self, *stack, show, trigger=None, unit=None, session=False):
        """What a stack of sigrok decoders reads on the pads since record(): the texts of `show`.
        With `trigger` the capture begins at the first change of that pad.  `unit` is the time step
        it sees, in ns: some decoders look at every sample and take for ever at 1 ns."""
        ev = await self.events()
        if trigger:
            k = PADS.index(trigger)
            i = next(i for i in range(1, len(ev)) if (ev[i][1] ^ ev[i - 1][1]) >> k & 1)
            ev = [(ev[i][0] - 20, ev[i - 1][1])] + ev[i:]
        span = ev[-1][0] - ev[0][0]
        unit = int(unit) if unit else next(u for u in (1, 10, 100, 1000, 10000, 100000) if span / u < 5e7)
        path = os.path.join(BUILD, f"{self.name}-{self.kind}.vcd")
        write_vcd(path, [(round((t - ev[0][0]) / unit), s) for t, s in ev], unit=f"{unit} ns" if unit < 1000 else f"{unit // 1000} us")
        got = [text for _, text in sigrok(path, *stack, show=show, session=session)]
        if self.keep:
            with open(path, "rb") as f:
                vcd = f.read()
            name = f"{self.name}-{hashlib.sha256(vcd).hexdigest()[:6]}.vcd.gz"
            with open(os.path.join(self.keep, name), "wb") as f:
                f.write(gzip.compress(vcd, mtime=0))
            self.checks.append(dict(record=name, decoders=stack, show=show, session=session, trigger=trigger, reads=got))
        return got

    async def dump(self):
        """After a failure: everything the pads did since record(), for a wave viewer (1 ns steps)."""
        for e in range(2):
            self.note(f"engine {e}: {await self.v.status(e)}")
        try:
            write_vcd(os.path.join(BUILD, f"{self.name}-{self.kind}-failed.vcd"), [(round(t), s) for t, s in await self.events()])
        except Exception as e:
            self.note(f"no record of the failure: {e}")

    async def reads(self, *stack, show, want, **options):
        """sigrok must read exactly `want`."""
        got = await self.sigrok(*stack, show=show, **options)
        short = " (the analyser was full: the record ends early)" * self.full
        assert got == list(want), f"sigrok ({' '.join(stack)}) reads {got}, not {list(want)}{short}"


class SimBench(Bench):
    kind = "sim"
    CAL = (40.0, 38.91, 40.0, 39.0)               # what calibrate() finds in this simulation

    async def open(self):
        from simlink import SimLink
        self.link = SimLink(os.path.join(BUILD, f"{self.name}-sim.log"))
        self.v = Vernier(self.link)
        for e in range(2):
            await self.v.set_cal(e, *self.CAL)
        self.t0 = 0
        return self

    def squeeze(self, k):
        """For protocols that take seconds: here (and only here) time runs k times faster.  The script
        divides the time constants of its firmware by what this returns; everything else stays in real units."""
        self.K = k
        return k

    def now(self):
        return int(self.link.cmd("l")) * 1e-12 * self.K

    async def wait(self, seconds):
        await self.link.wait(seconds * 1e9 / self.K)

    def wires(self, down, loop):
        self.link.drive(down=down, loop=loop)

    async def record(self, slow=0):
        self.t0 = self.now() * 1e9

    async def events(self):
        ev = [(t / 1000 * self.K, s) for t, s in self.link.events()]
        k = max(i for i, (t, _) in enumerate(ev) if t <= self.t0 or i == 0)
        return [(self.t0, ev[k][1])] + ev[k + 1:]

    def close(self):
        self.link.close()


class BoardBench(Bench):
    kind = "board"
    CAL = {}

    async def open(self):
        from link import JtagLink
        import hw_test
        self.link = JtagLink()
        self.link.connect()
        self.v = await hw_test.reset(self.link)      # calibrates once, then loads what it found
        self.la = hw_test.Analyser(self.link)
        return self

    def squeeze(self, k):
        return 1

    def now(self):
        return time.time()

    async def wait(self, seconds):
        time.sleep(seconds)

    def wires(self, down, loop):
        self.link.board = down << 4 | loop << 3
        self.link.control(1 | self.link.board)

    async def record(self, slow=0):
        await self.la.start(slow)
        self.seen = None

    async def events(self):
        """What the analyser has.  It goes on recording: when nothing has changed on the wires since the
        last look, the record is the same as then, without the silence that has been added."""
        time.sleep(1.2 * 65536 * self.la.step / self.CLK)    # the wires stay quiet until the record says so itself
        ev = [(t * 1e9 / self.CLK, s) for t, s in await self.la.events()]
        self.full = len(ev) >= 16384                    # what is missing then, sigrok cannot report
        n = max((i for i in range(1, len(ev)) if ev[i][1] != ev[i - 1][1]), default=0)
        if not self.seen or self.seen[:n + 1] != ev[:n + 1]:
            self.seen = ev
        return self.seen

    def close(self):
        self.link.control(0)


class Board:
    """The FPGA: loads a bitstream into volatile memory and keeps OpenOCD running meanwhile."""
    SUDO = os.environ.get("SUDO", "sudo -n").split()

    def __init__(self, bit):
        fpga = os.path.join(HERE, "../fpga")
        with socket.socket() as s:                      # not by process name: the OSS CAD Suite's tools run under another one
            assert s.connect_ex(("localhost", 6666)), "an OpenOCD is running: somebody else has the board"
        which = lambda p: subprocess.run(["which", p], capture_output=True, text=True, check=True).stdout.strip()
        subprocess.run(self.SUDO + [which("openFPGALoader"), "-c", "ft2232", "--index-chain", "1", "-m", bit], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.p = subprocess.Popen(self.SUDO + [which("openocd"), "-f", os.path.join(fpga, "openocd.cfg")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.5)

    def close(self):
        from link import JtagLink
        JtagLink().s.sendall(b"shutdown\x1a")
        self.p.wait()
