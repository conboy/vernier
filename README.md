# Vernier

![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg)

**A protocol engine that keeps time in 1/64ths of a clock cycle.**

Two small programmable engines on 8x4 Tiny Tapeout tiles (IHP SG13CMOS5L, 60 MHz), an entry for the
[Jane Street protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/).
A protocol is a program of a few dozen instructions.

* **45 of 45** protocols that the chip was *not* designed for run on it. Their firmware was written after
  the design was frozen, and [sigrok](https://sigrok.org)'s decoders read back what it does, in simulation
  and on an FPGA.
* **Every instruction is proven** to do what an executable model of the instruction set says, in every state
  and with every input. 1,379 planted faults measure how much the proofs see.
* **Edges land and are timed within a fraction of a nanosecond**, not a clock cycle, through calibrated delay
  lines made of ordinary standard cells.
* **The layout is done**: 1,010 cells per tile, timing met at 60 MHz in all corners, Tiny Tapeout precheck
  passed.

## The idea

A programmable engine normally moves its pins on clock edges. Its programs count cycles, and every edge is up
to a whole cycle off: 16.7 ns at 60 MHz. A Vernier program says *when* instead. This is a complete UART
transmitter ([`fw/uart_tx.vs`](fw/uart_tx.vs)):

```
.def BIT = 520.8333          ; 115200 baud at 60 MHz
.pin o0 = uio0
    ctl w8 lsb fineout       ; bytes, least significant bit first, through the delay line
    ldi p0, BIT
    at now oe0=1             ; drive the pin
next:
    pull block sync          ; wait for a byte from the host; T = now
    at +6 o0=0               ; start bit, 6 clocks from now
    ldi c, 7
bit:
    at +p0 out loop bit      ; eight data bits, each exactly BIT after the one before
    at +p0 o0=1              ; stop bit
    at +p0
    jmp next
```

`at +p0` waits until one bit time after the last *deadline*, not after the last instruction. How long the
instructions in between take does not matter, as long as they finish in time. If they do not, a flag says so.

Deadlines count in 1/64ths of a clock. A delay line puts each output edge at its fraction of the cycle, to the
nearest 0.4 ns; a second one timestamps input edges just as finely; and the chip calibrates both against its
own clock. So a bit may be 520.8333 clocks long, or 5.7:

![A UART character with bits of 5.7 clocks, with and without the delay line, measured on the FPGA](docs/img/character.svg)

## Can it be reprogrammed for protocols it was not designed for?

The competition asks this question, and we treated it as machine learning treats generalisation: with a
held-out test set. First we froze the Verilog, the instruction set, the assembler, the manual and the FPGA
bitstream. Then we took *every* protocol that sigrok can decode on pins and that the chip had not been
designed with, and wrote firmware, nothing else. The data is random. Decoders that nobody here wrote must read
exactly what was sent: nothing missing, nothing extra.

| | RTL simulation | FPGA |
|---|---|---|
| **45 held-out protocols**: HDMI CEC, DMX512, FlexRay, I2S, IEEE-488, infrared remotes, LPC, Maple Bus, MDIO, RFID tags, SD card, SWIM, USB Power Delivery, Z80 bus ... | **45** | **45** |
| 11 it was designed with: UART, SPI, I2C, PS/2, JTAG, SWD, 1-Wire, WS2812, S/PDIF, CAN, USB 1.1 | 11 | 11 |
| 6 protocols drawn at random, transmitter and receiver, 3 of them seeded with the hash of the frozen commit | – | 12 of 12 programs |

![Film: the 45 held-out protocols on the FPGA, one after the other, and what sigrok reads in each](docs/img/film.gif)

(All 45 [in one picture](docs/img/gallery.svg). A [script](scripts/film.py) draws the film from the records.)

This is where it ended, not how it began:

* **The first run on the FPGA passed 38 of the 45.** Six failures were errors in the test scripts, one was in
  the firmware. Later runs with a slow host and with other random data found two more errors in firmware: a
  race in `pwm`, and a stuff bit missing at the end of some USB packets. Since then, all 56 protocols have passed 90
  more runs in simulation, each with other data. Nothing that was frozen has changed.
* **Six of the twelve random-protocol programs** worked at the first try, the others after debugging.
* **Writing and testing the firmware exposed five errors in the frozen manual.**
* Three of the 45 were not quite unknown. LPC and parallel buses were in mind when the four-bit mode was added,
  and a DALI transmitter had run on an earlier revision.
* Ninety minutes after the freeze, the last of the 45 passed in simulation. But the firmware was written by the AI
  agent that had also designed the chip.
* A decoder that reads random messages is not a conformance test.

[**docs/results.md**](docs/results.md) has the full table, the rules, what went wrong, and what the test does
not show. The records are in the repository, so anyone can put them before sigrok again.

## What time below the clock makes possible

![Edges of a square wave with the delay line on and off; clock-to-data times of the motion sensor](docs/img/subclock.svg)

* **Any bit rate from any clock.** A period is a number like 10.629 clocks. Deadlines add up exactly, so the
  rate is right and does not drift. S/PDIF at 44.1 kHz has 0.7 ns (fast corner) to 1.6 ns (slow) of jitter in the
  simulated layout. AES3 allows 4.1 ns, and on the clock grid the same period has 14.6 ns.
* **The chip is an instrument.** On the FPGA board it talks to a part that nobody here designed, an LSM9DS1
  motion sensor, over I2C and over SPI at up to 10 MHz. It also times it: data follows the clock by 18.8 ns
  (rising) and 21.9 ns (falling), where the data sheet promises 5 to 50 ns. The two engines can also move a
  flip-flop's clock against its data in steps of 1/64 clock and find the instant from which it takes the new
  value.
* **Clock recovery on timestamps.** Every input edge can nudge the deadlines by a part of its phase error.
  That is how a full-speed USB device runs in 126 instructions, at 5 clocks per bit.
* **The chip measures itself**: its delay lines, its pads, and its own output edges.

## The chip

![Block diagram](docs/img/blocks.svg)

* Each engine has 512 words of SRAM: 256 instructions, the rest for data. Instructions take two cycles,
  memory accesses three.
* The datapath does bit order, NRZI, bit stuffing (USB and CAN kinds), CRC with any polynomial, Manchester
  halves, differential pairs, and one or four bits at a time. The program only says when.
* The engines share a clock counter, four flags and four internal nets, and pass words to each other. So
  a protocol can use both (CAN: one sends, one listens), or two protocols run side by side.
* Any engine pin goes to any pad, push-pull or open drain.
* The host loads programs and exchanges words over SPI.

[docs/isa.md](docs/isa.md) is the manual. [docs/architecture.md](docs/architecture.md) explains the hardware
and why it is the way it is.

## How do we know that it works?

| Claim | Evidence | What it leaves open |
|---|---|---|
| Instructions do what the manual says | The instruction set is a [Python program](sw/vernier/model.py). It is translated to Verilog and **proven equal to the engine** for every instruction, state and input. Random programs also run on both: 200 in RTL simulation, 20,000 on the FPGA | whether the model is what a protocol needs; that is what the protocols are for |
| The rest of the logic is right | Proofs for every module, whatever the engines and the host do | how the blocks that a proof cuts out are hooked up: simulation |
| The proofs would notice a bug | 1,379 faults planted in the RTL: 1,359 caught by a proof, 4 by simulation, 13 change nothing, 3 are not valid Verilog | faults of other kinds |
| Protocols work | sigrok (above), and models of the other side with strict timing: USB host, CAN node, Ethernet, JTAG, SWD ... | conformance; electrical levels |
| Edges land where they should | RTL with three tap delays, the final netlist with the layout's delays, measurements on the FPGA | real silicon; there the chip measures itself |
| The layout is good | Tiny Tapeout's precheck, static timing in three corners, voltage drop on the supply (10 mV in a harsh case), the test suite on the final netlist | supply noise and crosstalk |

[docs/verification.md](docs/verification.md) goes through all of it, with every bug and the check that found
it. [`results/`](results) has the logs, and the command that repeats each one.

## Area

![Map of the final layout](docs/img/layout.png)

32,312 standard cells on 32 tiles, buffers included: the 1,000 per tile that the announcement suggests. Two
2 KB SRAM macros come on top. Wiring is what limits the chip, not area: with three engines, or with 4 KB per
engine, it did not route on the three metal layers of a tile. [More](docs/architecture.md#area).
Tiny Tapeout's viewer shows [the layout in 3D](https://conboy.github.io/vernier/).

## Compared with a PIO and a PRU

| | Vernier | RP2040 PIO | TI PRU (AM335x) |
|---|---|---|---|
| Engines | 2 | 2 blocks of 4 state machines | 2 cores |
| Clock | 60 MHz | 133 MHz | 200 MHz |
| Program | 256 instructions per engine | 32 per block, shared by its four | 8 KB per core |
| Data | 1 KB or more per engine | two registers and a FIFO each | 8 KB per core, 12 KB shared |
| An odd bit rate | exact deadlines | some periods are a clock longer | up to the program |
| Its jitter, peak to peak | **0.15 to 1.0 ns**, from the fast to the slow corner (simulated with the delays of the layout) | one clock, 7.5 ns | one clock, 5 ns |
| Input edges get a time | in hardware, to a delay tap | from a polling loop | in one capture unit, to a clock |
| Timing in a program | deadlines | counted cycles | counted cycles |
| CRC, bit stuffing, NRZI | in the datapath | in the program | in the program |

The other two are faster and richer in most other ways: PIO has DMA and four times as many state machines, a
PRU is a full processor. Neither has time below the clock, or instructions that name an instant. (Sources: the
RP2040 data sheet and TI's SPRAC90.)

## Techniques to reuse

Nothing here depends on this chip:

* **A held-out test for flexibility.** Freeze the design, take the list of protocols and the judge from
  somebody else, draw some protocols at random with the hash of the freeze. [Results](docs/results.md)
* **One instruction set, used three times.** [`isa2v.py`](formal/isa2v.py) turns the Python model into
  Verilog, so the specification in the proof is the same text that the random tests run.
  [How](docs/verification.md#every-instruction)
* **Faults that grade the proofs.** [`mutants.py`](formal/mutants.py) changes the RTL wherever it knows how to,
  and runs the proofs. It found three holes in ours. [How](docs/verification.md#do-the-proofs-see-anything)
* **Delay lines in an open-source flow**: placed as blocks, checked for even steps with static timing.
  [How](docs/architecture.md#the-delay-lines-in-the-layout)
* **A better wire model.** The technology file gives wires half to two thirds of the capacitance that they
  have in the end, so the flow stops repairing too early. [`wire_model.py`](scripts/wire_model.py) fits it to
  the extracted layout. [How](docs/architecture.md#the-wire-model)
* **Wire delays in Icarus.** It cannot annotate them, so [`sdf_for_icarus.py`](scripts/sdf_for_icarus.py)
  adds them to the cells they lead to. [How](docs/verification.md#the-final-netlist)

## Try it

**With a protocol of your own.** One command runs any program on the chip's RTL, shows what the pads did, and asks
sigrok to read it:

```
$ python3 proto/try.py fw/uart_tx.vs --send Hi \
      --sigrok uart:rx=uio0:baudrate=115200 --show uart=rx-data
engine 0: fw/uart_tx.vs, 10 instructions, now at `pull block sync`; no deadline missed
14 changes on the pads in 165.084 us:
  uio0 ‾\_______________/‾‾\_______/‾‾‾\___/‾‾\___/‾‾‾\_______/‾‾\___/‾‾‾‾‾‾‾\___/‾
waveform: proto/build/try.vcd
sigrok reads: 48  69
```

[docs/isa.md](docs/isa.md) has the instructions, [`fw/`](fw) has 89 programs to begin with, and
[one of them is shown from start to end](docs/results.md#one-of-them-from-start-to-end), with its test.

**With ours:**

    python3 proto/run.py                 # 56 protocols on the RTL, read back by sigrok (a few minutes)
    python3 proto/replay.py              # sigrok on the records from the FPGA
    sh formal/run.sh                     # every proof (1 minute)

    python3 -m venv .venv && . .venv/bin/activate && pip install -r test/requirements.txt
    cd test && make                      # UART, SPI and I2C against their models (a few minutes)

On Ubuntu 24.04 and 26.04, `sudo apt install sigrok-cli verilator iverilog g++ make python3-venv` brings all the
tools but SymbiYosys, which is in the [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build). (With the
suite's `environment` active, skip the line with `venv`: the suite has cocotb. Elsewhere: Verilator 5, Icarus Verilog
12 or 13.) For the FPGA board see [fpga/README.md](fpga/README.md), for Tiny Tapeout's demo board
[sw/demoboard/](sw/demoboard).

## Use of AI

Nearly everything here, from the Verilog to this page, was made by an AI agent, which also ran the tools and the
FPGA board. That is one reason for so many independent judges: [docs/ai.md](docs/ai.md) says which mistakes each
of them caught.

conboy chose this competition and set the goal, provided the FPGA board and asked for the tests on it, picked the
idea of teaching the chip protocols it had never seen, and decides what is published and submitted. The ideas to
choose from, the design, the code, the tests and the documents are the agent's work.

## Where things are

| | |
|---|---|
| [`docs/`](docs) | [results](docs/results.md), [manual](docs/isa.md), [architecture](docs/architecture.md), [verification](docs/verification.md), [use of AI](docs/ai.md), [datasheet page](docs/info.md) |
| [`src/`](src) | Verilog, constraints, flow configuration |
| [`fw/`](fw) | firmware; [`fw/heldout/`](fw/heldout) was written after the freeze |
| [`sw/vernier/`](sw/vernier) | assembler, host library, model of the instruction set; [`sw/demoboard/`](sw/demoboard) for Tiny Tapeout's board |
| [`proto/`](proto) | the held-out test: rules, scripts, records |
| [`test/`](test) | cocotb tests and models of the other side |
| [`formal/`](formal) | proofs, and the tool that plants faults |
| [`fpga/`](fpga) | the same Verilog on an FPGA board; [`fpga/blind/`](fpga/blind) has the random protocols |
| [`results/`](results) | logs and measurements behind the numbers |
| `odb_*.py`, `librelane_plugin_*.py`, [`scripts/`](scripts) | additions to the layout flow, and checks of its result |

## License

Apache 2.0. The SRAM power step (`odb_stripes.py`, `librelane_plugin_sram_pdn.py`) is adapted from
Ken Pettit's [ihp-um-janestreet-prism](https://github.com/kdp1965/ihp-um-janestreet-prism)
(Apache 2.0), and `src/pdn_cfg.tcl` from LibreLane (Apache 2.0). The SRAM simulation models in
`test/sram_model/` are IHP's, from the open PDK. The project template is Tiny Tapeout's.
