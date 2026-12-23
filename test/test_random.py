"""Random programs: RTL against the instruction-level model in sw/vernier/model.py."""
import random
from bench import *
from vernier.host import WORDS
from vernier.model import Model

REGS = ["c", "x", "y", "osr", "p0", "p1", "p2", "p3", "isr"]


def program(r):
    """A random program without outside events: straight blocks, bounded loops, forward jumps, one subroutine."""
    L = []
    kind = r.choice(["ones", "same lim5", "same lim6"])
    modes = [r.choice(["w8", "w16", "w32"]), r.choice(["lsb", "msb"])]
    wide = r.random() < .3                      # four bits at a time: no NRZI, stuffing, CRC or pair
    for f in ("inv", "fineout", "crcinv") if wide else ("nrzi", "inv", "stuff " + kind, "crc", "diff", "fineout", "crcinv"):
        if r.random() < .4:
            modes.append(f)
    if wide:
        modes.append("x4")
    feed = r.random() < .4
    L += [f"ldi {x}, 0" for x in ("c", "y", "isr", "osr")]         # registers survive a restart
    L += [f"ldi polyh, {r.getrandbits(16)}", f"ldi polyl, {r.getrandbits(16)}"]
    L += [f"ldi p{k}, {r.randrange(64 * 3, 64 * 40)} / 64" for k in range(4)]
    L += ["ctl " + " ".join(m for m in modes  if not m.startswith(("nrzi", "stuff", "crc"))), "ldi crc, " + r.choice("01"),
          "pull block", "ctl " + " ".join(modes + (["autopull"] if feed else [])), f"ldi x, {r.randrange(1200, 2000)}",
          "sync +20"]

    def when():
        return r.choice([f"+{r.randrange(0, 30)}", f"+{r.randrange(0, 64)}/8", f"+p{r.randrange(4)}",
                         f"+p{r.randrange(4)}/{2 ** r.randrange(8)}", f"+p{r.randrange(4)}{r.randrange(-3, 8):+d}"])

    def act():
        k = r.random()
        if k < .5:
            return r.choice(["out", "out", "outn", "out o2=1", f"out o3={r.randrange(2)}"])
        s = "oe" if k < .7 else "o"
        return " ".join(f"{s}{i}={r.randrange(2)}" for i in range(4) if r.random() < .5)

    def plain(n):
        for _ in range(n):
            k = r.random()
            a, b = r.choice(REGS), r.choice(REGS + ["ctl", "crc", "t"])
            if k < .5:
                L.append(f"at {when()} {act()}")
            elif k < .6:
                L.append(f"ldi {r.choice(['x', 'y', 'isr', 'osr'])}, {r.getrandbits(22)}")
            elif k < .78:
                op = r.choice(["mov", "add", "sub", "and", "or", "xor", "shr", "shl"])
                if a[0] == "p" and op != "mov":
                    a = "x"
                if a[0] == "p" and b not in ("p0", "p1", "p2", "p3"):
                    b = "p" + str(r.randrange(4))
                e = "" if op[:2] == "sh" else ", " + (str(r.randrange(-8192, 8192)) if r.random() < .5 and a[0] != "p" else b)
                L.append(f"{op} {a}{e}")
            elif k < .86:
                L.append("push " + r.choice(REGS + ["crc", "t", "ctl"]) + r.choice(["", " clear"]) + r.choice(["", "", " peer"]))
            elif k < .93:
                L.append(f"and x, 1023\nadd x, {r.choice([1024, 3072])}\n{r.choice(['ld', 'st'])} {r.choice(['', 'word'])} {r.choice(['', 'inc'])}")
            else:
                L.append("sync " + when())
    for b in range(r.randrange(4, 9)):
        k = r.random()
        if k < .35:
            L.append(f"ldi c, {r.randrange(0, 12)}\nl{b}:")
            plain(r.randrange(0, 3))
            L.append(f"at {when()} {act()} loop m{b}\njmp n{b}\nm{b}:")
            L.append(f"at {when()} out loop m{b}\nn{b}:")
        elif k < .6:
            c = r.choice(["cz", "xz", "yz", "late", "oe", "xy", "due", "crcok", "xn", "ob"])
            L.append(f"jmp {r.choice(['', '!'])}{c} s{b}")
            plain(r.randrange(1, 4))
            L.append(f"s{b}:")
        elif k < .7:
            L.append("call sub")
        elif k < .8:
            L.append(f"j{r.choice(['eq', 'ne'])} {r.randrange(256)}/{r.randrange(256)} s{b}")
            plain(2)
            L.append(f"s{b}:")
        else:
            plain(r.randrange(2, 8))
    L.append("halt\nsub:")
    plain(3)
    L.append("ret")
    return ".pin o0 = uio0\n.pin b1 = uio1\n.pin b2 = uio2\n.pin b3 = uio3\n" + "\n".join(L)


DATA = [k + i for k in (256, 496) for i in range(16)]        # words that start out random; the rest is 0
DRAIN = "loop:\n pull block\n jmp loop"                       # empties the other engine's queue, which `push .. peer` fills


@cocotb.test()
async def lockstep(dut):
    v = await setup(dut, 34)
    seed0, count = int(os.environ.get("SEED", "1")), int(os.environ.get("COUNT", "150"))
    u, top = dut.user_project.g_e[1].u_eng, dut.user_project
    sram = top.g_e[1].u_mem.u_sram.i_SRAM_1P_behavioral_bm_bist.memory                  # behind the scenes, to save simulated host traffic
    for k in range(WORDS):
        sram[k].value = 0
    await v.load(0, assemble(DRAIN))
    await v.start(0)
    seen = instructions = checked = 0
    for seed in range(seed0, seed0 + count):
        r = random.Random(seed)
        src = program(r)
        prog = assemble(src)
        tx = [r.getrandbits(32) for _ in range(4)]
        await v.load(1, prog)
        await v.write(v._e(1, 2), 0)
        await v.write(v._e(1, 3), *tx)
        mem = prog.words + [0] * (WORDS - len(prog.words))
        for k in DATA:
            mem[k] = r.getrandbits(32)
        for k in range(len(prog.words), WORDS):
            sram[k].value = mem[k]
        pins, rx, start, seen_to = [], [], [None], [0]

        async def watch():
            fired = False
            while True:
                await RisingEdge(dut.clk)
                seen_to[0] = int(u.now.value)
                if start[0] is None and int(u.state.value) == 2:
                    start[0] = int(u.now.value)
                if fired:
                    lvl, oe = int(u.o_lvl.value) | int(u.b_lvl.value) << 4, int(u.o_oe.value) | int(u.b_oe.value) << 4
                    pins.append((fired - 1, int(u.o_frac.value), tuple(lvl >> i & 1 for i in range(7)),
                                 tuple(oe >> i & 1 for i in range(5))))
                fired = int(u.now.value) + 1 if int(u.fire_at.value) else False
                if int(u.rx_push.value):
                    rx.append((int(u.rx_peer.value), int(u.rx_data.value)))
                if int(u.exec.value) and int(u.is_dat.value) and int(u.op.value) == 1 and int(u.q_full.value):
                    rx.append("full")
        w = cocotb.start_soon(watch())
        await v.start(1)
        for _ in range(60):
            s = await v.status(1)
            while s.rx:
                await v.read(v._e(1, 3))
                s = await v.status(1)
            if s.halted or (s.tx == 0 and s.pc == last):
                break
            last = s.pc if s.tx == 0 else None
        w.cancel()
        m = Model(mem, start[0], tx)
        # a halted program is run to its end; a running one only as far as it was watched
        end = (pins[-1][0] + 400 if pins else start[0] + 4000) if s.halted else start[0] + (seen_to[0] - start[0] & 0x3FFFF) - 4
        m.execute(end)
        want = [(c & 0x3FFFF, f, l, o) for c, f, l, o in m.pins
                if not (m.halted and (c, f) == m.pins[-1][:2] and o == (0,) * 5 and l == (1,) * 7)]
        n = min(len(want), len(pins))
        bad = next((i for i in range(n) if want[i] != pins[i]), None)
        assert bad is None and abs(len(want) - len(pins)) <= (0 if s.halted else 2), (
            f"seed {seed}: action {bad}: model {want[bad] if bad is not None else len(want)} "
            f"rtl {pins[bad] if bad is not None else len(pins)}\n{src}")
        if "full" in rx:
            k = rx.index("full")                # the host did not keep up: an overflow, not a difference
            rx = rx[:k]
        show = lambda q: [(p, hex(x)) for p, x in q]
        assert m.rx[:len(rx)] == rx, f"seed {seed}: pushed {show(rx)}, model {show(m.rx)}\n{src}"
        assert m.halted == s.halted, (seed, m.halted, s)
        if s.halted:
            assert m.late == s.late, (seed, m.late, s, [p for p in m.pins][:6], src)
            got = [int(sram[k].value) for k in range(256, WORDS)]
            bad = [(k + 256, hex(a), hex(b)) for k, (a, b) in enumerate(zip(m.mem[256:], got)) if a != b]
            assert not bad, f"seed {seed}: memory (word, model, rtl) {bad[:5]}\n{src}"
            checked += 1
        seen += len(pins)
        instructions += len(prog.words)
        await v.stop(1)
    dut._log.info(f"RESULT {count} random programs, {instructions} instructions, {seen} pin actions: identical; "
                  f"memory compared after {checked}")
