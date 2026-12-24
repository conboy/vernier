# The chip on Tiny Tapeout's demo board

`vernier_board.py` runs in MicroPython on the demo board. It selects the project, starts the 60 MHz clock, reads
the chip's ID, lets both engines calibrate their delay lines, and then sends a text from one engine to the other
over `uio0`. No wires are needed.

    python3 pack.py > programs.json                                              # assemble the programs on the PC
    mpremote cp programs.json ../vernier/host.py vernier_board.py :              # copy three files to the board
    mpremote exec "import asyncio, vernier_board as b; asyncio.run(b.demo())"

It should say

    ID: 0x56524e32
    engine 0: taps per clock, output line 40.0 rising, 38.9 falling; input line 40.0, 39.0
    engine 1: taps per clock, output line 40.0 rising, 38.9 falling; input line 40.0, 39.0
    sent b'Vern' received b'Vern'
    sent b'ier!' received b'ier!'
    engine 0: every deadline met
    engine 1: every deadline met

with other numbers of taps: these are from the simulation, and the layout promises 42 to 46 at room temperature.

For another protocol, add its program to `WANTED` in `pack.py`. The host library is the same file as on the PC,
and [`docs/info.md`](../../docs/info.md) has a short tour of it.

**There is no chip yet, so this has not run on a demo board.** `try_it.py` runs it in real MicroPython (1.29) against
the RTL in Verilator, with a stand-in for the board's SDK ([`mock/`](mock)). What can still be wrong is what the
stand-in assumes about the SDK, taken from its documentation.
