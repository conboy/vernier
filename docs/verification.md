# Verification

A programmable chip has to be right for programs that nobody has written yet. So most of the weight here is on
the instruction set, not on the protocols: every instruction is proven, and the protocols then test whether it
is the *right* instruction set.

| Method | Aimed at | How much |
|---|---|---|
| [Proof of the instruction set](#every-instruction) | an instruction that does not do what the manual says | every instruction, state and input |
| [Random programs in lockstep](#random-programs-on-both) | the same, and mistakes in the proof's set-up | 200 programs in simulation, 20,000 on the FPGA |
| [Proofs of all other modules](#every-other-module) | queues, host port, delay-line control, crossbar, registers | anything the engines and the host may do |
| [Planted faults](#do-the-proofs-see-anything) | proofs that prove too little | 1,379 faults |
| [Protocols](#protocols) | an instruction set that is not good enough | 56 protocols read by sigrok, 6 random ones, and models of the other side |
| [Time below the clock](#time-below-the-clock) | delay lines, calibration, time stamps | three corners in RTL, three with the delays of the layout, FPGA |
| [The final netlist](#the-final-netlist) | synthesis and layout | the same tests, without and with delays |
| [The layout](#the-layout) | timing, supply, manufacturing rules | sign-off and the Tiny Tapeout precheck |

At the end is a [table of the bugs](#bugs-and-what-found-them) with the method that found each one. The logs behind the
numbers are in [`results/`](../results).

## Every instruction

The instruction set exists as a program: [`sw/vernier/model.py`](../sw/vernier/model.py), plain Python, 400
lines, written from the manual and not from the Verilog. It is used three times:

1. **Random programs** run on the model and on the RTL.
2. **The same programs** run on the model and on the FPGA.
3. **A proof.** [`formal/isa2v.py`](../formal/isa2v.py) reads the source of the model's `step` function, runs it on
   symbols instead of numbers, and writes the result as Verilog: state and instruction in, new state out. Then
   SymbiYosys compares this block with the engine.

The proof takes only three clock cycles. In the first one, the engine is about to execute *any* instruction, in
*any* state, with *any* memory contents, pins, queues and flags. After it, there are two possibilities. Either
the instruction is done: then registers, pins, queues, flags and the memory access are what the model says. Or
it waits: then the engine is as it was. There is no program and no limit on time in this. What holds for one
instruction from any state holds for every instruction of every program.

"Any state" is a little too much: some combinations of internal registers never occur. The proof excludes three
kinds, for example a stored sum that does not belong to the instruction, and a second proof
([`engine_props.vh`](../formal/engine_props.vh)) shows by induction from reset that they never occur.

Four activities go on beside the instructions: autopull, `feed`, clock recovery, and the dragging of `T` in a
long wait. The proof specifies them by themselves and adds their effect to the model's answer.

The proof changed the design once and the model once ([below](#bugs-and-what-found-them)).

### Random programs on both

A proof is only as good as its set-up, so [`test_random.py`](../test/test_random.py) runs random programs on
both sides: loops, jumps, subroutines, memory accesses, all serial modes. In simulation it compares every pin
action (cycle, fraction, levels, directions), every word pushed, and all of data memory once the program has
halted. On the FPGA it compares the first words pushed, the flags and all of data memory.

| | Programs | Instructions | Differences |
|---|---|---|---|
| RTL simulation | 200 | 9,098 | none |
| FPGA | 20,000 | 915,234 | none |

## Every other module

| Proof | It holds for | What it says | What it takes for granted |
|---|---|---|---|
| Engine, all of time | every program, host and pin activity | No pin moves except through a timed instruction, a start or a stop. Never before the deadline. After it only with `late` set, and in strict mode not at all. Two pin actions are two cycles apart. A stopped engine drives nothing. An engine never takes from an empty queue, fetches outside its 256 instructions, or writes memory except in `st`. While it waits, the memory is free for others. Old time stamps are forgotten in time | the `epoch` pulse (proven at the top level) |
| [Output line](../formal/outline_props.vh) | every sequence of requests, any calibration | The select moves only together with a launch, and every launch is followed by a cycle of rest. The tap is the nearest one to the fraction | calibration stays constant |
| [Input line](../formal/inline_props.vh) | every sequence of pictures, any calibration | The sample is the nearest one to the instant. The time stamp is the exact quotient. No edge is lost or invented | the same |
| [Queue](../formal/fifo_props.vh) | every use | The count is right, and any word comes out once and in order | – |
| [Host port](../formal/spi_props.vh) | transactions of any length | Every word goes to and comes from the right address | the host holds each level of SCK for two clocks, and SCK is low while CS moves |
| [Top level](../formal/chip_props.vh) | whatever engines, lines and host port do | Registers read back as written. The engine gets the memory first and the host the first free cycle. Queues never overflow. Every pad is the wired AND of the pins that are mapped to it, with open drain. Setting a flag wins over clearing it | one memory request at a time from the host; no engine pushes into a full queue (proven above); one writer per queue |

All of them are inductive: they hold for ever, not for a number of cycles. Each has cover statements, so that
an impossible assumption would show. `sh formal/run.sh` runs all 18 in under a minute.

## Do the proofs see anything?

A proof that cannot fail shows nothing. [`formal/mutants.py`](../formal/mutants.py) makes one small change at a
time to the Verilog, wherever it can: it swaps an operator, moves a bit index, negates or drops a condition,
deletes an assignment, changes a constant. Then it runs the proofs and expects one of them to fail.

| Module | Faults | Caught by a proof | Only simulation can see it | Changes nothing | Not valid Verilog |
|---|---|---|---|---|---|
| Queue | 34 | 34 | | | |
| Host port | 103 | 103 | | | |
| Output line | 17 | 15 | | | 2 |
| Input line | 75 | 71 | | 3 | 1 |
| Top level | 203 | 197 | 4 | 2 | |
| Engine | 947 | 939 | | 8 | |
| **All** | **1,379** | **1,359** | **4** | **13** | **3** |

This is the last round. Earlier ones found **three holes in the proofs**: nothing had objected when the input
line's signal was inverted, when its first register was missing, or when a stored edge never grew old. Each got a
property. The four faults that only simulation sees are wrong connections of blocks which the top-level proof
cuts out; simulation fails at once with each. The 13 that change nothing are explained one by one in
[`harmless.txt`](../formal/harmless.txt).

What this does not measure: faults of other kinds, such as a feature that is missing altogether.

## Protocols

**sigrok as the judge.** 45 protocols that the chip was not designed for, and 11 that it was, in simulation and
on the FPGA; and 6 protocols drawn at random. This has [a page of its own](results.md).

**Our own models of the other side.** These cover the other role, and timing. They are written from the
specifications and are strict: a UART with its own baud clock, a CAN node that resynchronises, a USB host that
checks turnaround times. Every test also checks that no deadline was missed.

| Test | Role of the chip | Conditions |
|---|---|---|
| UART | both | receiver 2 % off; at 16 clocks per bit, start edges at 16 phases of the clock |
| SPI | controller, target | modes 0 to 3; an outside controller at 2.5 MHz |
| I2C | controller, EEPROM | 100 and 400 kHz, clock stretched by 3 µs, a device that is not there |
| JTAG, SWD | controller, host | IDCODE and scans; reads, writes, a FAULT |
| 1-Wire, WS2812, PS/2 | controller; controller; both ends | with and without a device |
| CAN 2.0A | a node on two engines | the other node's clock is 0.4 % off; 0 to 8 bytes both ways; arbitration lost and repeated |
| USB 1.1 | device | enumeration at low speed with the host ±1.5 % off, at full speed ±0.25 % |
| 10BASE-T | transmitter, receiver | frames up to 1,514 bytes, ±200 ppm, 4 to 6 ns of jitter |
| Two at once | Ethernet transmitter and I2C EEPROM | 752 µs with both active |

USB leaves a device 2 to 6.5 bit times to answer. This one takes 4.4 to 4.8 at low speed and 5.3 to 5.5 at full
speed.

## Time below the clock

The delay lines are the one part whose behaviour comes from real delays. In RTL simulation a tap has a fixed
delay: 0.415 ns, 0.63 ns or 0.30 ns, a little more for falling edges. The firmware is not told; it gets what the
chip's own calibration measures.

In the final netlist every cell and wire has the delay of the layout ([how](#the-final-netlist)). Peak to peak,
in ns, for the slow, typical and fast corner:

| | RTL | Layout | FPGA | On the clock grid |
|---|---|---|---|---|
| Jitter at a period of 10.629 clocks | 0.45 / 0.30 / 0.17 | 0.55 / 0.39 / 0.15 | | 14.6 |
| at 8.681 clocks | 0.63 / 0.36 / 0.27 | 0.97 / 0.64 / 0.29 | | 15.6 |
| at 5.031 clocks | 0.63 / 0.50 / 0.32 | 1.01 / 0.67 / 0.29 | | 16.2 |
| at 12.629, 17.031 and 23.457 clocks, both lines together | | | 1.0 to 1.6 | 14.3 to 16.2 |
| S/PDIF at 44.1 kHz (AES3 allows 4.1) | 1.24 / 0.80 / 0.80 | 1.55 / 1.03 / 0.65 | | |
| Time stamps, 239 random intervals: worst, rms | 0.82, 0.30 / 0.67, 0.24 / 0.47, 0.17 | 0.72, 0.27 / 0.62, 0.24 / 0.59, 0.25 | | |

Calibration, in taps per clock, against what the simulation really has:

| Output line, rising / falling | Slow | Typical | Fast |
|---|---|---|---|
| RTL: measured (true) | 26.3 / 25.0 (26.5 / 25.3) | 40.0 / 38.9 (40.2 / 38.8) | 56.2 / 54.4 (55.6 / 53.8) |
| Layout: measured (true) | 27.5 / 26.0 (27.5 / 26.2) | 43.1 / 41.9 (43.5 / 42.0) | 64.3 / 62.0 (63.8 / 62.4) |

And the chip as an instrument, on a flip-flop model beside it whose values are known:

| | True | RTL | Layout |
|---|---|---|---|
| Setup | 3.4 | 3.1-3.9 / 3.4-3.7 / 3.7-3.9 | 3.9-4.4 / 3.4-3.7 / 3.4-3.7 |
| Hold | 1.3 | 1.3-2.1 / 0.8-1.3 / 1.6-1.8 | 1.0-1.8 / 0.8-1.3 / 1.0-1.3 |
| Clock to output | 6.2 | 6.25 / 6.25 / 5.73 | 5.73 / 5.99 / 6.25 |

## The final netlist

**Without delays**, the netlist from the layout passes the same 24 tests as the RTL: UART to USB and Ethernet,
the crossbar, the four-bit mode, words between engines, and the memory port.

**With the delays of the layout**, the sub-clock tests above run on it once more. Icarus Verilog crashes when it
is given wire delays, and leaving them out would be wrong here: the lines are even only together with their
wires. So [`scripts/sdf_for_icarus.py`](../scripts/sdf_for_icarus.py) adds the delay of every wire to the
paths of the cell that it leads to, 70,334 wires in all. For logic that is exact. For a flip-flop the last piece of
wire into its data pin is lost, 1 to 4 ps at the samplers of the input lines.

These tests allow for one thing that the RTL does not have: on its way through the crossbar to a pad, a rising
edge takes up to 0.34 ns longer or shorter than a falling one (typical corner; it depends on the engine and the
pad). `trim` can even it out for one pad per engine. Test `edge_trim` checks it: a trim of 1.75 taps moves the edges
by 671 ps, where 668 are expected.

## The layout

* **Tiny Tapeout's precheck** passes, all ten checks, with the KLayout design rules of SG13CMOS5L.
* **Timing** is met at 60 MHz in all corners, for setup (+1.52 ns in the worst) and hold (+0.24 ns). No violation of
  slew or load. The delay lines are left out of this analysis on purpose, and checked tap by tap instead
  ([architecture.md](architecture.md#the-delay-lines-in-the-layout)).
* **LVS** finds no difference; no antenna or routing violations.
* **It is repeatable.** Tiny Tapeout's build on GitHub gives the same layout as three builds on our machine: the GDS
  files differ in nothing but dates ([log](../results/layout/repeat.txt)). So everything here holds for the official
  one, too.
* **Supply.** Every shape of both supply nets is connected, and each memory is fed through 16 to 19 of the 32 or 36
  shapes of each supply pin. With 14 mW, and a supply that reaches all points of the stripes, the voltage drops by
  0.3 mV at the worst cell. If every net changed in every second clock (48 mW at 1.32 V) and the supply came in at
  the ends of the stripes only, it would be 5.3 mV on VPWR and 5.1 mV on VGND
  ([`power_grid.tcl`](../scripts/power_grid.tcl)). Inside the flow, OpenROAD and Magic object to the stripes over the
  memories, because they see only an abstract view of them
  ([more](../results/README.md#three-entries-in-the-layouts-metrics-that-look-bad)).

## On the FPGA

The same Verilog runs on a small FPGA board at 60 MHz, with look-up tables as delay cells
([fpga/README.md](../fpga/README.md)). The protocols are in [results.md](results.md). Besides those:

| Test | Result |
|---|---|
| Random programs in lockstep | 20,000 programs, 915,234 instructions: no difference |
| Memories, host port | written and read back in full, 4 times |
| Calibration | repeatable, also when the host pauses for up to 6 ms |
| UART between the engines | 0.115 to 3.75 Mbit/s, receiver up to 2 % off |
| SPI, I2C, CAN, Ethernet between the engines | up to 2.5 MHz; 100, 400 and 1,000 kHz; 43 frames; 20 frames of 60 to 900 bytes |
| WS2812 pulses, timed by the other engine | 400.0 ns and 800.0 ns, wanted 400 and 800 (one step of the time stamps is 0.26 ns) |
| Motion sensor LSM9DS1, over I2C and SPI up to 10 MHz | reads 0.95 to 0.97 g at rest |
| The same sensor's data, clock to data | rises after 18.8 ns, falls after 21.9 ns; the data sheet allows 5 to 50 |
| A flip-flop, clock against data in steps of 0.26 ns, 4,096 tries per step | takes a new 1 from +1.7 ns on, a new 0 from +2.2 ns on (the FPGA's wiring included). An earlier run found 2.3 and 2.5: both edges are rounded to taps of 0.34 ns |

## Bugs and what found them

### In the design

| Bug | Found by |
|---|---|
| Status flags in the wrong bits. The host never saw `late`, so every early test of it passed for nothing | lockstep in simulation |
| A late action kept its old fraction | sub-clock tests |
| Time stamps one cycle off from what `in` sees | sub-clock tests |
| A late action in strict mode, on a direction, left pins driven | engine proof |
| A flag set by an engine was lost if the host wrote flags in the same cycle | review |
| After a timing fix, `feed` got no memory cycles in a loop of 3-cycle deadlines: Ethernet frames stopped after the preamble | Ethernet test |
| An `out` that waited for a word kept the memory port, so `feed` could not fetch that very word: a deadlock | lockstep **on the FPGA**; in simulation that test did not compare memory at the time |
| After clock recovery and a restart, `T` was corrected once with the old program's error | **instruction-set proof** |
| With three words waiting, a `push` right after an autopush to the *other* engine was refused, though there was room | **top-level proof** |
| Rising and falling edges leave the pad up to 0.7 ns apart in the first layout | simulation with the layout's delays; led to `trim` |
| At the fast corner the first input line was shorter than a clock | the same; led to 72 samples |
| One input line stretched over 850 µm, one tap off | static timing of every tap; led to placing the lines as blocks |

### In the manual and its model

| Bug | Found by |
|---|---|
| A deadline exactly 2^17 cycles ahead: the model took it for past, the engine waits for it | instruction-set proof |
| Five passages of the frozen manual ([list](results.md#errors-in-the-frozen-manual)) | writing the firmware of the held-out protocols; the fifth, other random data |

### In firmware and host software

| Bug | Found by |
|---|---|
| Programs that really were late at their start | the `late` flag, once it was visible |
| `calibrate()` returned nonsense when the host paused for more than a millisecond | the FPGA |
| `uart_rx` needs 16 clocks per bit, not 15: at half of all phases of the start edge the first sample came late | the FPGA, after a change of placement. The earlier measurement had seen one phase only |
| Autopull race at the start of S/PDIF; Ethernet transmitter that polled too slowly; CAN receiver that took the ACK slot for a start of frame; wrong start value of a reflected CRC | protocol models |
| `aud` relied on a fast host, `pwm` had a race between two words | the FPGA |
| USB host and device left out the stuff bit when a packet ended in six ones, as one in 128 does | other random data |
| Two of the twelve programs for random protocols after the freeze, four before it | the generator's own encoder and decoder |

### In the tests

| Bug | Found by |
|---|---|
| Three holes in the proofs | planted faults |
| SWD turnaround, CAN bit timing, USB host transitions in our models | disagreement with the design, settled by the specifications |
| Twelve errors in the scripts of the held-out test | the FPGA, and other random data |
| Five protocols failed with an older Verilator: the simulation wrapper depended on how a simulator treats time zero | a run of the CI job in a clean container |
| Two Ethernet tests failed with an older Icarus Verilog: our receiver model looked at two wires in the middle of their change | the same |

## What has not been checked

* **Silicon.** The FPGA shows the logic and the method, not the delays of the chip.
* **Supply noise and crosstalk.** Timing and voltage drop are analysed as static. The power behind the voltage drop,
  14 mW, is an estimate.
* **Metastability.** Two ranks of flip-flops stand between every asynchronous input and the logic. That is
  argued, not simulated.
* **Conformance** to any protocol standard, and electrical levels. USB: endpoint 0 only, and no check of a token's
  CRC5. CAN: no error frames, no extended identifiers. Ethernet: no collisions, no negotiation.
