# Architecture

![Block diagram: two engines with memory, queues and delay lines, a crossbar to the pads, an SPI port for the host](img/blocks.svg)

## The decisions that shaped it

| Decision | Why |
|---|---|
| A pin moves only when a deadline comes, never because an instruction happens to finish | Nobody has to count cycles, and "was the program fast enough?" becomes a flag that every test checks |
| Deadlines have a fraction below the clock, and delay lines carry it out | At 60 MHz a clock is 16.7 ns, too coarse for the bit rates of the real world |
| The datapath does what must be done to every bit (order, coding, stuffing, CRC); the program only says when | At five clocks per bit there is time for two instructions |
| Two cycles per instruction, one memory port | While an engine waits for its deadline, the port is free for the host and for streaming data |
| Two engines, each with its own memory | Protocols have two sides, or two things to watch. More engines did not route ([below](#area)) |

## Time

One free-running 18-bit counter serves both engines. Two engines that were started by one write to the `run`
register stay together to the cycle, for ever.

Each engine keeps its deadline in `T`: the same 18 bits and six more below the clock. `at +p0` adds a period
to `T`, waits until the counter reaches the whole part, and acts in that cycle. The fraction goes to the delay
line. An action that comes too late happens at once, sets `late`, and leaves `T` where it was, so the next
deadline is right again.

All of this works modulo 2^18 cycles (4.4 ms), so half of that range is "ahead" and half is "past". Two small
mechanisms keep the difference clear when nothing happens for long: a waiting engine drags `T` along, 2^16
cycles behind the clock, and an edge that nobody asks for is forgotten after 2^15 to 2^16 cycles.

## The delay lines

![How the output line and the input line work](img/lines.svg)

Both lines are chains of the library's delay cell (`sg13cmos5l_dlygate4sd3_1`), about 0.38 ns each at the
typical corner. That is the resolution of the chip. Deadlines count in finer steps, 1/64 clock or 0.26 ns, so
that rounding adds little and errors do not pile up.

**Output** (`vn_outline`). A flip-flop launches the edge in the cycle of the deadline. The edge runs down 67
cells, and a selector of 21 four-way multiplexers, three on every path, picks where it leaves:

    tap = fraction / 64 x taps per clock + trim, rounded to the nearest

The select inputs change together with the launch, while the line is still quiet. The first four cells are not
selectable; in the time that the edge takes to pass them, the selector settles. An engine cannot ask for two
edges less than two cycles apart, and the line enforces it as well, so there is never an edge under way when
the select inputs move.

**Input** (`vn_inline`). The wire runs down 71 cells, and every clock, 72 flip-flops take a picture of it. A
second rank gives them time to settle. From the picture come

* the level at any fraction of the last clock: one of the samples;
* the time of the last edge: the number of samples since then, divided by the taps per clock. This is a long
  division spread over two cycles. An edge gets a time stamp in 1/64ths of a clock on the same scale as `T`.

72 samples are more than one clock at every corner, so no edge can fall between two pictures.

Each engine has one line of each kind, for its pins `o0` and `i0`. The other outputs change with the clock.
The other inputs are read through two flip-flops, and their edges get the middle of the clock in which they
were seen.

### Calibration

Nobody knows how long a tap is until the chip runs: 0.26 ns at 1.32 V and -40 °C, 0.61 ns at 1.08 V and 125 °C.
But the chip has a clock to compare with. `Vernier.calibrate()` in the host library loads
[`fw/cal.vs`](../fw/cal.vs), which connects an engine's output line to its own input line inside the chip:

1. *Input line.* An edge that shows up in two pictures, one clock apart, has moved by exactly one clock. The
   difference between the two positions is the number of taps per clock.
2. *Output line.* The engine then launches edges at different taps and stamps them with the input line. The
   slope of arrival time against tap is what one tap is worth.

Rising and falling edges get values of their own, in quarter taps, because the cells are not equally fast in
both directions. If the loop goes through a pad and back (`VIA=1`), the difference is the delay of the pads.

The *trim* moves all rising or all falling edges by up to 3.75 taps in quarter steps. It evens out what comes
after the line: the way through the crossbar to the pad is not equally fast for both kinds of edges. (In our
first layout, that was the largest error left.) A fraction of a tap works on average, because deadlines fall
anywhere between two taps. At the fast corner they do not: a clock is almost exactly 64 taps there, so every
64th of it falls on a tap, and the trim moves edges by whole taps only.

Calibration in the simulated layout, with all its wire delays, gives 43.1 and 41.9 taps per clock for the
output line, where the layout has 43.5 and 42.0 ([verification.md](verification.md#the-final-netlist)).

## The engine

An instruction is fetched while the one before it finishes, and executed in the next cycle: two cycles each. A
timed instruction stays in its execute cycle until its deadline. `ld` and `st` need the memory port
themselves, and take three.

**Who gets the memory.** The engine has the port first. In every cycle that it leaves free, `feed` may copy
the next word of a buffer into the TX queue, or the host may read or write a word. This is how an Ethernet
frame leaves the engine's memory at 10 Mbit/s without help from the host.

**The serial datapath** is shared by `out` and `in`: two 32-bit shift registers, bit order and word length,
NRZI, bit stuffing after 5 or 6 bits, either after ones (USB, HDLC) or after equal bits (CAN), and a 32-bit CRC
with any polynomial in either order. A stuffed bit is inserted, checked and removed without the program
noticing; `loop` does not count it. `outn` sends the first half of a Manchester bit. With `x4`, `out` and `in`
move four bits at once.

**Clock recovery** (`track`). For each edge on `i0`, the engine takes the distance to the middle between two
sample points, modulo the period, and moves `T` by a part of it: all, 1/2, 1/4 or 1/8.

**Between engines** there are four flags, four nets that behave like pads, and `push ... peer`, which puts a
word into the other engine's TX queue. Two programs can so form a bridge that needs no host.

### Meeting 60 MHz

The slow corner (1.08 V, 125 °C) decides. All critical paths used to begin at `T`: is the deadline here? So is
the instruction done? So which address does the memory get, in the same cycle? They were cut without making
any instruction slower:

* What an instruction adds to `T` is worked out while it is fetched.
* The comparison with the clock uses carry-save and prefix adders instead of one carry chain after another.
* The memory port does not wait for the comparison. A flag, known one cycle earlier, says whether the deadline
  is at least two cycles away. If it is not, the next instruction is read in every cycle, and a read that came
  too early is simply repeated.
* A CRC step takes effect one cycle after it is decided. Whoever reads the CRC gets the pending step included.

Each of these shortcuts has a property that says why it is safe, and the proofs cover them.

## Host port

SPI mode 0, sampled with the chip's clock, so SCK must stay high and low for at least two clocks each. A
transfer is one bit for write, 15 bits of address, then 32-bit words. Reads have 16 more clocks after the
address. The address counts up with every word, except at the queues. `uo[6]` is high while a queue to the
host has a word.

| Address | Register |
|---|---|
| 0x0000 | ID: 0x56524E32, "VRN2" |
| 0x0001 | `run`, one bit per engine |
| 0x0002 | the clock counter |
| 0x0003 | flags; write bits 3:0 to set, 7:4 to clear |
| 0x0004 | levels of all input sources: `uio0-7`, `ui0-4`, three ones, `net0-3` |
| 0x0005-7 | scope: a 1 in bit 4 of register 5 arms it, and the next edge on engine 0's input line freezes the first 64 samples in 6 and 7 |
| 0x0010 (e + 1) + 0 | outputs `o0`-`o3`: a pad number of 5 bits each, open drain in 23:20 |
| + 1 | inputs `i0`-`i3`: 5 bits each |
| + 2 | status: 31 halted, 30:29 state, 22:20 words in RX, 18:16 words in TX, 12 last bit, 11 overflow, 10 mismatch, 9 stuffing error, 8 late, 7:0 program counter. Any write clears the queues and the sticky flags |
| + 3 | queue: write to TX, read from RX |
| + 4 | output line: 8:0 taps per clock for rising edges, 15:12 trim, 24:16 and 31:28 the same for falling edges; all in quarter taps |
| + 5 | position of the last edge in two successive pictures, for the calibration |
| + 6 | time stamp of the last edge on the input line |
| + 7 | input line: 8:0 taps per clock for rising edges, 24:16 for falling ones |
| + 8 | first instruction |
| + 9 | `T` |
| + 10 | bus pins `b1`-`b3`: 5 bits each |
| 0x2000 + 512 e + w | word w of engine e's memory |

Pad numbers: 0-7 are `uio0-7`, 8-13 `uo0-5` (as inputs, 8-12 are `ui0-4`), 16-19 the internal nets. 31 is none.

## The layout

8x4 tiles, 1,724 x 711 µm, hardened with LibreLane 3.1.0 and Tiny Tapeout's configuration for IHP SG13CMOS5L.

![Map of the layout: the memories in the bottom corners, the delay lines at the top](img/layout.png)

| | Slow: 1.08 V, 125 °C | Typical: 1.20 V, 25 °C | Fast: 1.32 V, -40 °C |
|---|---|---|---|
| Setup slack at 60 MHz | +1.52 ns | +7.01 ns | +10.24 ns |
| Hold slack | +0.74 ns | +0.42 ns | +0.24 ns |

No violation of slew, load, antenna or design rules, and the netlist matches the layout (LVS). Two nets have
more loads than the flow's soft limit asks for.

### The delay lines in the layout

A delay line is only as good as its evenness, and a placer does not know that. To the flow, the line is a
chain that is excluded from timing; anything else that is attached to it may pull it apart. In one of our
layouts, a register in the middle of the die (the scope) pulled on the samplers of one input line. The line
ended up 850 µm long, and its worst sample was a whole tap away from where it should be.

* The cells are instantiated by hand, and the flow may not resize or buffer them (`RSZ_DONT_TOUCH_RX`).
* Each input line is **placed as a block before global placement**: two cells per row in a snake, each beside
  the flip-flop that samples it ([`odb_input_lines.py`](../odb_input_lines.py)).
* The constraints leave the lines out of timing analysis ([`src/vernier.sdc`](../src/vernier.sdc)). Without
  that, hold repair puts buffers into them.
* **Static timing then measures every tap** with its wires: 64 paths through each output line and its selector
  to the pad, and for each input line the 72 arrivals of the signal minus those of the clock
  ([`scripts/line_linearity.py`](../scripts/line_linearity.py)).

![Distance of every tap from the best straight line, in three corners](img/linearity.svg)

| | One tap, slow / typical / fast | Line covers, in clocks | Worst tap is off by |
|---|---|---|---|
| Output lines | 0.61-0.64 / 0.39-0.40 / 0.26-0.27 ns | 2.3-2.4 / 1.5 / 1.00-1.02 | 0.19 taps |
| Input lines | 0.58-0.61 / 0.37-0.38 / 0.25-0.26 ns | 2.5-2.6 / 1.6 / 1.07-1.09 | 0.05 taps |

The slope of each line is what the chip calibrates. What it cannot see is the bend, at most a fifth of a tap.
The fast corner sets the length: 64 and 72 taps are just enough there.

### The wire model

Before routing there are no wires, so the tools estimate: length times capacitance per micron, from the
technology LEF. We compared that number with what extraction finds after routing, over 22,000 nets
([`scripts/wire_model.py`](../scripts/wire_model.py)):

| fF per µm | Metal2 | Metal3 | Metal4 |
|---|---|---|---|
| Technology LEF | 0.093 | 0.093 | 0.093 |
| Extracted | 0.150 | 0.194 | 0.142 |
| Extracted again, from the final layout | 0.150 | 0.195 | 0.150 |

With the LEF's numbers the flow finds nothing to repair at the slow corner, and sign-off then misses setup by
2.8 ns. With the fitted ones in `LAYERS_RC` it sees what needs repair while there is still room for it. Any
design on this process that is short of time can use them.

### The memories

The two SRAM macros sit in the bottom corners with their pins towards the logic. Two things needed care:

* *Their inputs want sharp edges*, faster than the drivers that the flow chooses give across a millimetre of
  wire. Every pin has an inverter of its own beside the macro. It must be an inverter: timing-driven placement
  begins by deleting all buffers.
* *Their supply pins* are connected by an extra step after the power grid is made. Because the flow's own check
  runs before that step, we look at the finished layout twice more: at the supply pins in the GDS
  ([`check_sram_power.py`](../scripts/check_sram_power.py)), and at the whole grid and the voltage it loses
  ([`power_grid.tcl`](../scripts/power_grid.tcl)).

### Area

32,312 standard cells and two SRAM macros fill 52 % of the core. The cells: 19,719 gates, 2,857 flip-flops,
1,121 inverters, 7,730 buffers that repair slew, load and hold, and 885 others (clock tree, other buffers,
antenna diodes). The summary that Tiny Tapeout's build prints has smaller numbers, 31,252 cells and 38 %: it leaves
out 959 cells that only make a constant 0 or 1 and 101 antenna diodes, and it takes the percentage from the
placement, without the macros and before the layout has added all its buffers.

Where the logic goes, from synthesis without flattening (22,676 cells, 0.355 mm², before the layout adds its
buffers):

| Block | Cells | Area | |
|---|---|---|---|
| Two engines | 2 x 6,817 | 53 % | sequencer, registers, serial datapath |
| Crossbar, registers, flags | 3,331 | 15 % | |
| Two input lines | 2 x 1,405 | 14 % | 144 flip-flops each for the two ranks, and the divider |
| Four queues | 4 x 331 | 12 % | 4 words of 32 bits each |
| Host port | 451 | 3 % | |
| Two output lines | 2 x 403 | 3 % | |
| Memory pins | 2 x 160 | 1 % | |

So the time below the clock costs about a sixth of the logic.

**Why not more?** Area was never the limit, wiring was. A tile gives signals three metal layers, only one of
them horizontal, and each SRAM blocks all three over its whole footprint.

| We tried | What happened |
|---|---|
| 4 engines, 512 words each | could not be placed |
| 4 engines, 256 words each | 67,000 routing violations when we stopped it |
| 3 engines, 512 words each | 88 % of the horizontal tracks taken; stuck at about 5,000 violations |
| 2 engines, 1,024 words each | did not route |
| **2 engines, 512 words each** | routes without a violation |

## What it cannot do

* **Speed.** An instruction takes two cycles, so nothing repeats faster than every 33 ns: 30 Mbit/s on one wire,
  120 Mbit/s on four. Reacting takes longer: the UART receiver, which waits for a new start bit every ten bits,
  needs 16 clocks per bit (3.75 Mbit/s). 100 Mbit Ethernet and high-speed USB are out of reach.
* **Fine edges on every pin.** Only `o0` and `i0` of each engine have delay lines, so two outputs with fine
  timing need two engines.
* **Many things at once.** Two engines are two programs. A protocol that wants a third (a carrier detector
  beside a transmitter and a receiver) needs help from the host or a second chip.
* **Long messages.** Data comes from the engine's own memory at full speed, or from the host at the speed of its
  SPI port.
* **Analog.** USB, Ethernet and RS-485 need their usual parts outside.
