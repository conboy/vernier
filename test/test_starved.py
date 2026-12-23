"""An engine that waits for a word on an autopull `out` must leave the memory port to others.

Found on the FPGA (fpga/hw_test.py, lockstep): with its deadline past, such an engine read the
next instruction in every cycle, so the host could not reach its memory and `feed`, the one
thing that could have ended the wait, never got a cycle."""
from bench import *

WAITS = """
.pin o0 = uio0
    ctl w32 lsb autopull
    ldi c, 31
    at now oe0=1
bit:
    at +4 out loop bit
    ldi x, 77
    push x
    halt
"""
FEEDS = """
.pin o0 = uio0
    ldi x, 1024
    ldi y, 4
    ldi c, 127
    ldi polyh, 0xEDB8
    ldi polyl, 0x8320
    mov crc, -1
    at now oe0=1
    ctl w32 lsb autopull feed crc crcinv
bit:
    at +4 out loop bit
    push crc
    halt
"""


@cocotb.test()
async def host_reaches_memory(dut):
    v = await setup(dut)
    await v.data(0, 256, 1, 2, 3, 4)
    await v.load(0, assemble(WAITS))
    await v.start(0)
    await Timer(5, "us")
    assert await v.read(0x2000 + 256, 4) == [1, 2, 3, 4]
    await v.data(0, 257, 0xAB, 0xCD)
    assert await v.read(0x2000 + 256, 4) == [1, 0xAB, 0xCD, 4]
    await v.send(0, 0x12345678)
    assert await v.recv(0) == [77]              # and the wait still ends when a word comes


@cocotb.test()
async def feed_ends_the_wait(dut):
    from zlib import crc32
    v = await setup(dut)
    w = [0xDEADBEEF, 0x01234567, 0x89ABCDEF, 0x55AA33CC]
    await v.data(0, 256, *w)
    await v.load(0, assemble(FEEDS))
    await v.start(0)
    await Timer(20, "us")
    s = await v.status(0)
    assert s.halted and s.rx == 1, s
    assert await v.recv(0) == [crc32(b"".join(x.to_bytes(4, "little") for x in w))]
