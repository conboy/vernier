# Vernier on an FPGA board

The Verilog in `src/` runs unchanged at 60 MHz on a RealDigital Blackboard, a teaching board with a small Zynq
(XC7Z007S). The bitstream comes from open-source tools (Yosys, nextpnr and Project X-Ray, packed as openXC7).
One USB cable is all the wiring:

* **The host** talks through the JTAG cable. `jtag_spi.v` turns a JTAG scan into an SPI transfer on the chip's
  own host port, so `sw/vernier/host.py` works as it is.
* **The pads** meet inside the FPGA: a wired AND with pull-ups, so that the two engines can talk to each other.
* **A logic analyser** (`logic_an.v`) records every change of the pads, 16,384 of them, from outside the chip. Its
  records go to sigrok.
* **A motion sensor** (LSM9DS1) sits on the board. On request it is connected to four pads and two inputs. It is
  the only partner here that is neither ours nor inside the FPGA.
* **A flip-flop** with its data on `uio0` and its clock on `uio1` is there to be measured.

The delay cells become look-up tables. `place.py` puts each line into a column of slices, so that its steps are as
even as the FPGA allows: about 0.34 ns.

## Running it

    CHIPDB=.../xc7z010.bin sh build.sh                         # in the openXC7 nix shell: 5 minutes, build/s1.bit

    sh run_hw.sh build/s1.bit                                  # load it, run all hardware tests: 15 seconds
    COUNT=20000 sh run_hw.sh - lockstep                        # one of them, on the loaded FPGA
    sh run_hw.sh - measure.py                                  # the measurements in the figures
    python3 ../proto/run.py --board build/s1.bit               # the 56 protocols, with sigrok: 4 minutes
    python3 blind/blind.py spec c00425979cdf-1                 # the text of a random protocol
    sh run_hw.sh - blind/blind.py run c00425979cdf-1 blind/p4.vs       # its transmitter
    sh run_hw.sh - blind/blind_rx.py c00425979cdf-1 blind/r4.vs        # its receiver

The scripts load the FPGA's volatile memory and nothing else; after a power cycle the board is what it was
before. They need `openFPGALoader` and OpenOCD, and `sudo` for the USB cable (`SUDO=` turns that off).

The bitstream of the held-out test is in the repository, and `proto/run.py` checks its hash:

    mkdir -p build && gunzip -c ../proto/frozen/frozen.bit.gz > build/frozen.bit

## Files

| | |
|---|---|
| `top.v`, `top.xdc` | clock, pads, sensor, flip-flop |
| `jtag_spi.v`, `link.py`, `openocd.cfg` | the host's link, both ends |
| `logic_an.v` | the logic analyser |
| `cells_xc7.v` | the four IHP cells and the memory macro that `src/` names, as FPGA primitives |
| `add_xc7.v` | a carry chain in place of the prefix adder `vn_add` (proven equal with Yosys) |
| `place.py`, `build.sh` | placement of the delay lines; the build |
| `hw_test.py`, `measure.py`, `dali_test.py` | tests and measurements |
| `blind/` | the random protocols: generator and judge, specifications (`spec*.txt`), transmitters (`p*.vs`), receivers (`r*.vs`), and every run (`log.txt`) |
| `test/` | the FPGA's top level in simulation (`make`) |

## What it does not show

* The FPGA's delay lines are not the chip's. They show that the method works with real and uneven delays. How
  fine and how even the chip's lines are is a matter of its layout
  ([architecture.md](../docs/architecture.md#the-delay-lines-in-the-layout)).
* Both engines run on one clock. Two ends whose clocks differ appear only where a test makes them differ: the
  UART with 2 % between bit times, the receivers of the random protocols with a sender 1 % off.
* Apart from the sensor's six wires, no pin of the FPGA is involved: no cables, no reflections, no levels.
