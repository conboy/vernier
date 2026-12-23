# Vernier

**A protocol engine that keeps time in 1/64ths of a clock.**

Vernier is an entry for the [Jane Street protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/),
for Tiny Tapeout on IHP SG13CMOS5L (8x4 tiles). It has two programmable engines. Each has its own
2 KB SRAM and a small instruction set built around one idea: **a pin changes only at a deadline, and
deadlines are kept to 1/64 of a clock cycle.**

At 60 MHz a clock cycle is 16.7 ns. Any design that changes pins on clock edges has 16.7 ns of
quantisation in every edge it makes and every edge it measures. Vernier places output edges through
a 64-tap delay line, and samples and timestamps inputs through another. Both are calibrated by the
chip itself against its clock. In simulation over three delay corners, edges land within 0.2-0.6 ns
of where they belong, and timestamps of random input edges are good to 0.25 ns rms.

That makes some things possible that a clock-grid engine cannot do:

* **Any bit rate from any clock.** `ldi p0, 10.629` is a valid period. S/PDIF at 44.1 kHz from 60 MHz
  has 0.8 ns peak-to-peak jitter (AES3 allows 4.1 ns) and a rate error under 1 ppm. A clock-grid
  design shows 14.6 ns.
* **Full-speed USB at 5 clocks per bit.** Clock recovery runs on tap-accurate timestamps, not on
  which clock cycle saw the edge.
* **The chip as an instrument.** Two engines sweep a clock edge against a data edge on an external
  flip-flop in 1/64-clock steps and find its setup and hold times to about half a nanosecond. A third
  engine timestamps its output for clock-to-output. The chip also measures its own pad round trip,
  which the Tiny Tapeout FAQ can only estimate for this process.
* **No cycle counting.** Deadlines add up exactly, so a program never has to account for how long its
  own instructions take. An instruction can be late; if it is, a sticky flag says so, and strict mode
  stops the engine.

## What it speaks

All of these are firmware in [`fw/`](fw), tested against independent models of the other side
([verification](docs/verification.md)):

| Protocol | Roles | Words of program |
|---|---|---|
| UART | TX, RX | 10, 13 |
| SPI | controller (modes 0-3), target | 21, 20 |
| I2C | controller (stretching), target (EEPROM in engine memory) | 28, 52 |
| JTAG | controller | 20 |
| SWD | host | 68 |
| 1-Wire | controller | 27 |
| PS/2 | device, host | 15, 10 |
| WS2812 | controller | 18 |
| CAN 2.0A | node on two engines: arbitration, stuffing, CRC, ACK | 60 + 58 |
| USB 1.1 | device, endpoint 0, low and full speed | 125 |
| 10BASE-T Ethernet | TX (frames streamed from memory), RX (into memory) | 38, 28 + 9 |
| S/PDIF | TX | 19 |
| Setup/hold/clock-to-output measurement | instrument | 12 + 16 + 4 |

Both engines run at once, on any pads. The test `two_at_once` runs an Ethernet transmitter and an
I2C target together over one host link. Protocols that need two state machines, such as CAN (one
sends, one listens) or Ethernet receive (one takes bits, one watches for the carrier), use both.

## A taste of the instruction set

```
; UART transmitter, 8N1. BIT need not be a whole number of clocks.
.def BIT = 520.8333          ; 115200 baud at 60 MHz
.pin o0 = uio0
    ctl w8 lsb fineout
    ldi p0, BIT
    at now oe0=1
next:
    pull block sync          ; wait for a byte from the host; T = now
    at +6 o0=0               ; start bit
    ldi c, 7
bit:
    at +p0 out loop bit      ; eight data bits, each exactly BIT after the last
    at +p0 o0=1              ; stop bit
    at +p0
    jmp next
```

`at +p0 out loop bit` waits for the next deadline, puts the next data bit on the pin at the right
fraction of a cycle, and loops. Inside the deadline register the fractions add up: 520.8333 clocks
per bit, and never a clock's worth of drift.

The serial datapath does bit order, word length, NRZI, bit stuffing (USB style and CAN style), CRC
with any polynomial, Manchester halves and differential outputs. Each of these is a `ctl` flag, so
the program only says *when*. Everything is in [`docs/isa.md`](docs/isa.md).

## Documents

* [`docs/isa.md`](docs/isa.md): instruction set, encoding, assembler
* [`docs/architecture.md`](docs/architecture.md): engines, delay lines, calibration, host port
* [`docs/verification.md`](docs/verification.md): what was checked, how, and the numbers
* [`docs/info.md`](docs/info.md): Tiny Tapeout datasheet page, pinout and how to test
* [`docs/ai.md`](docs/ai.md): how AI was used

## Layout of the repository

| | |
|---|---|
| `src/` | RTL, constraints (`vernier.sdc`), flow configuration |
| `fw/` | firmware |
| `sw/vernier/` | assembler (`asm.py`), host library (`host.py`), ISA model (`model.py`), USB, Ethernet and S/PDIF helpers |
| `test/` | cocotb benches, protocol models, sub-clock measurements, random lockstep test |
| `formal/` | SymbiYosys proofs |
| `fpga/` | the same RTL on an FPGA board, tested over its USB cable |
| `odb_stripes.py`, `librelane_plugin_sram_pdn.py`, `scripts/` | SRAM power hookup for the IHP flow, and its check |

## Status

* RTL: all protocol, sub-clock and lockstep tests pass. The formal proofs pass, and they catch six
  planted bugs.
* Layout: the Tiny Tapeout precheck passes. Timing is met at 60 MHz at all three corners (worst setup
  slack +0.32 ns at 1.08 V/125 °C), with 0 DRC, clean LVS and no antenna violations. The gate-level
  netlist passes every test. With the layout's cell delays, the sub-clock tests pass at the typical
  and slow corners. The delay lines in the layout are linear to a third of a tap. What the layout
  showed is in `docs/verification.md`, section 5: a 0.3-1.1 ns rise/fall skew in the pad path, and at
  the fast corner (1.32 V, -40 °C) an input line just short of one clock, where the chip cannot
  calibrate itself at 60 MHz.
* Not run on an FPGA or on silicon. On silicon, the chip measures its own lines.

## License

Apache 2.0. The SRAM power step (`odb_stripes.py`, `librelane_plugin_sram_pdn.py`) is adapted from
Ken Pettit's [ihp-um-janestreet-prism](https://github.com/kdp1965/ihp-um-janestreet-prism)
(Apache 2.0), and `src/pdn_cfg.tcl` from LibreLane (Apache 2.0). The SRAM simulation models in
`test/sram_model/` are IHP's, from the open PDK. The project template is Tiny Tapeout's.
