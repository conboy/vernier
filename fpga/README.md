# Vernier on an FPGA board

The files in `src/` run unchanged on a RealDigital Blackboard (Zynq XC7Z007S, 100 MHz clock on pin
H16) at the chip's 60 MHz. Only a USB cable is needed:

* The host talks through the JTAG cable. `jtag_spi.v` turns one scan of the USER1 register into one
  SPI transaction on the chip's real host port, so `sw/vernier/host.py` works as it is.
* The pads are a wired-AND bus inside the FPGA, so the two engines talk to each other. No package pin
  is driven.

| File | |
|---|---|
| `cells_xc7.v` | the IHP cells and the SRAM macro that `src/` instantiates, as FPGA primitives |
| `add_xc7.v` | replaces the prefix adder `vn_add` with a carry chain (proven equal with Yosys `sat`) |
| `place.py` | pins the 260 delay taps to a regular pattern of slices and takes them out of timing |
| `top.v`, `top.xdc`, `jtag_spi.v` | clock, JTAG link, pads |
| `link.py`, `openocd.cfg` | the host's end of the link |
| `hw_test.py` | the tests |
| `test/` | the same top level in simulation (`make`) |

## Running it

    CHIPDB=.../xc7z010.bin sh build.sh        # in the openXC7 nix shell: about 90 s, build/s1.bit
    sh run_hw.sh build/s1.bit                 # load into the FPGA's volatile memory, run every test
    COUNT=20000 sh run_hw.sh - lockstep       # one test, FPGA already loaded

`run_hw.sh` needs `openFPGALoader` and `openocd`, and uses `sudo` for the USB cable. Nothing is written
to the board's flash; a power cycle brings back what was there.

## What it does not show

The FPGA checks the logic, the firmware, the host library and the calibration method with real,
uneven delays. Its delay lines are LUTs, not the IHP cells, so its picosecond numbers say nothing
about the ASIC's. Both engines share one clock, so clock recovery sees phase but no frequency error
except where a test sets one on purpose. Pads, pull-ups and outside devices are not involved.
