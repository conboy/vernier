# SPDX-License-Identifier: Apache-2.0
"""Vernier on Tiny Tapeout's demo board.  This runs there, in MicroPython; see README.md."""
import asyncio
import json
from machine import Pin, SoftSPI
from ttboard.demoboard import DemoBoard
from ttboard.mode import RPMode
from host import Vernier

CLOCK = 60_000_000


class Link:
    """One SPI transfer per call, on the pins that lead to the chip's host port."""
    def __init__(self, tt, baudrate=1_000_000):
        p = tt.pins
        self.cs = p.pin_ui_in6
        self.cs.init(Pin.OUT, value=1)
        self.spi = SoftSPI(baudrate=baudrate, polarity=0, phase=0, sck=p.pin_ui_in5, mosi=p.pin_ui_in7, miso=p.pin_uo_out7)

    async def xfer(self, data):
        answer = bytearray(len(data))
        self.cs.value(0)
        self.spi.write_readinto(data, answer)
        self.cs.value(1)
        return answer


class Program:
    """What the assembler made, from programs.json (pack.py writes it on the PC)."""
    def __init__(self, d):
        self.words, self.out_map, self.in_map, self.bus_map = d["words"], d["out_map"], d["in_map"], d["bus_map"]


def programs(path="programs.json"):
    with open(path) as f:
        return {name: Program(d) for name, d in json.load(f).items()}


def chip():
    """Selects the project, starts its clock, resets it."""
    tt = DemoBoard.get()
    tt.mode = RPMode.ASIC_RP_CONTROL
    tt.shuttle.tt_um_conboy_vernier.enable()
    tt.reset_project(True)
    tt.clock_project_PWM(CLOCK)
    link = Link(tt)
    tt.reset_project(False)
    return Vernier(link)


async def demo():
    v, p = chip(), programs()
    print("ID:", hex(await v.read(0)))
    for e in (0, 1):
        taps, _ = await v.calibrate(e, p["cal"])
        print(f"engine {e}: taps per clock, output line {taps[0]:.1f} rising, {taps[1]:.1f} falling; input line {taps[2]:.1f}, {taps[3]:.1f}")
    # engine 0 sends on uio0, engine 1 receives from the same pad: no wires needed
    await v.load(0, p["uart_tx"])
    await v.load(1, p["uart_rx"])
    await v.start(0, 1)
    for text in (b"Vern", b"ier!"):
        await v.send(0, *text)
        print("sent", text, "received", bytes(await v.recv(1, len(text))))
    for e in (0, 1):
        s = await v.status(e)
        print(f"engine {e}:", "missed a deadline" if s.late else "every deadline met")


if __name__ == "__main__":
    asyncio.run(demo())
