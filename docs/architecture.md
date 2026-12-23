# Vernier architecture

```
              host SPI (ui5-7, uo7)            uo6: data waiting
                     |
        +------------+-------------------------------+
        | host port: registers, memories, queues     |
        +---+------------------------------------+---+
            |                                    |
     +------+------+                      +------+------+
     |  engine 0   |   flags f0-f3,       |  engine 1   |
     | 512x32 SRAM |<----- shared ------->| 512x32 SRAM |
     | TX/RX queue |                      | TX/RX queue |
     | out line o0 |                      | out line o0 |
     | in line  i0 |                      | in line  i0 |
     +--+---+---+--+                      +--+---+---+--+
        |   |   |                            |   |   |
     +--+---+---+----------------------------+---+---+--+
     |  crossbar: any engine pin to any pad or net       |
     |  (lows win; open drain per pin)                   |
     +--+--------------+--------------+--------------+---+
     uio0-7 (in/out)  uo0-5 (out)   ui0-4 (in)   net0-3 (inside)
```

## Time base

A free-running 18-bit counter `now` is shared by all engines, so engines started together stay
aligned to the cycle forever. Each engine's deadline `T` has six more bits below the cycle. The
engine compares the whole part of `T` with `now` and acts in that cycle, then hands the six-bit
fraction to the output line.

## Output line (`vn_outline` in `src/vn_lines.v`)

A launch flop toggles on the clock edge of the cycle the engine fired in. Its output runs down 67
delay cells (`sg13cmos5l_dlygate4sd3_1`, about 0.41 ns each at the typical corner). A balanced 64:1
selector built from 21 `mux4` cells picks tap `4 + k`. Here `k = frac * N / 64`, and N is the number
of taps per clock that calibration measured for that edge direction. Rising and falling edges have
separate values because the cells are not symmetric. The four guard taps give the selector one tap
of time after the select changes, before the edge arrives. Edges are at least two cycles apart, so
the line is quiet whenever the select moves.

The line covers 64 taps. That is a little more than one clock at the slow corner (64 x 0.63 = 40 ns
against 16.7 ns), so every fraction is reachable at every corner. Output `o0` passes either through
the line (`ctl fineout`) or straight from the launch flop. `o1`-`o3` and pin directions go through
one flop, so all pins share the same whole-cycle latency.

## Input line (`vn_inline`)

The raw pad (or internal net) runs down 63 delay cells. Every clock, 64 flops capture the whole
line: a picture of the last clock period of the wire. A second rank of flops resolves metastability;
only it is used. From the picture come:

* the level at any 1/64-clock instant inside the previous cycle (for `in` with `finein`), by
  indexing the picture at `(64 - frac) * N / 64`;
* a timestamp for every edge: how many taps back from the newest sample the edge lies, divided by N
  (a 7-step long division) and subtracted from the cycle number.

Edges of the other inputs, which have no line, get the middle of the cycle in which a two-flop
synchroniser saw them. That is coarse but on the same 18.6 scale.

## Calibration

`Vernier.calibrate()` with `fw/cal.vs` connects an engine's output line to its own input line through
internal net 0.

* *Input line*: one edge seen in two consecutive pictures moves by exactly one clock period, so the
  difference of its two tap positions is N. The firmware places edges at every fraction, and the
  average is taken for each direction.
* *Output line*: with the input line now known, the engine places edges at taps 0, 5, ... 55 and
  stamps them. The slope of arrival time against tap number gives N for the output line.

Running the same loop through pad `uio0` and back (`VIA=1`) and comparing gives the pad round trip,
which the Tiny Tapeout FAQ can only estimate today (about 10 ns).

## Engine (`vn_engine`)

Four states: fetch, execute, memory (for `ld`/`st`), halted. One instruction is fetched while the
previous one finishes, so most take two cycles. Timed instructions stay in execute until their
deadline. While they wait, the memory port is free: the host uses it, and so does `ctl feed`, which
streams a buffer into the TX queue (that is how a 1514-byte Ethernet frame leaves a 2 KB memory
without the host keeping up at 10 Mbit/s).

The serial datapath is shared by `out` and `in`: shift registers with word length and bit order,
NRZI, a stuffing run counter (ones-type for USB and HDLC, same-type for CAN, after 5 or 6 bits), a
32-bit CRC with a programmable polynomial and either bit order, and Manchester halves through `outn`.
Stuff bits are inserted and removed by the datapath without the program seeing them, and `loop` does
not count them.

### Meeting 60 MHz at the slow corner

The hardest corner is 1.08 V and 125 °C, where a cell is about twice as slow as at typical. The
critical paths all started at `T`: deadline arithmetic decided whether the instruction finished,
which decided the next memory address, which had to reach the SRAM in the same cycle. The first
routed two-engine layout, which already decoded each instruction's delta while fetching it, missed by
3.35 ns there. These changes brought it to +0.32 ns without making any instruction slower:

* `T + delta` and its comparison with `now` use carry-save and prefix adders.
* The memory port no longer waits for the comparison. A flag registered a cycle earlier (`far_q`)
  says whether the deadline is at least two cycles away. While it is not, the next instruction is
  read every cycle (a read that turns out early is repeated), and while it is, `feed` and the host
  have the port. An `out` that waits for a word never reads ahead, so `feed` can fetch that word. Right after an `at` that fired on time, the flag comes from the next instruction's
  delta alone (3 cycles or more), so a stream of `at`s keeps `feed` going. Two formal properties
  state what the flags mean, and the induction proof covers them. For untimed instructions the port
  uses a copy of the completion logic written without the deadline terms; a third property proves
  the two equal.
* Whether a stored edge is newer than `T` (which ends a `wait`, and so picks the next address) takes
  its sign from a prefix adder and its zero test from a direct comparison, in parallel.
* A CRC step is applied one cycle after it is decided, so the deadline logic no longer drives 32
  flip-flops through the feedback bit. Reads see the pending step, so programs see the same values in
  the same cycles.
* Placement is timing-driven at 60 % target density, and the resizer runs once more after global
  routing.

Clock recovery (`ctl track`) is a phase detector on the timestamps of `i0`. Each edge's distance from
the middle between two sample points, taken modulo `p0`, nudges `T` by a fraction set by `gain`.
Because the timestamps come from the input line, the correction is accurate to a tap and not to a
clock. With full-speed USB at 5 clocks per bit, that is the difference between working and not.

## Host port

SPI mode 0, oversampled by the system clock. A transfer is `{write, address[14:0]}`, then 32-bit
words. Reads have 16 dummy clocks after the header. The address advances by one per word, except on
queue registers.

| Address | Register |
|---|---|
| 0x0000 | ID, "VRN1" |
| 0x0001 | run: one bit per engine; one write starts or stops several engines in the same cycle |
| 0x0002 | `now` |
| 0x0003 | flags: read; write bits 3:0 to set, 7:4 to clear |
| 0x0004 | synchronised level of every input source |
| 0x0005-7 | scope: write bit 4 to arm; the next edge on engine 0's input line freezes the 64-tap picture in 6 and 7 |
| 0x0010 x (e+1) + 0 | output map: 5-bit pad per pin, open-drain bits 23:20 |
| + 1 | input map |
| + 2 | status: halted, RX count, TX count, overflow, mismatch, stuff error, late, pc. Writing clears queues and sticky flags |
| + 3 | queue: write to TX, read from RX |
| + 4 | calibration: taps per clock x 4 for out rise, out fall, in rise, in fall |
| + 5 | raw tap positions of the last edge (calibration) |
| + 6 | timestamp of the last edge on the input line |
| + 8 | entry point |
| + 9 | `T` |
| 0x2000 + 512 x e + w | engine e's SRAM, word w |

## Why two engines

The tile routes signals on Metal2 to Metal4 only, and Metal3 is the only horizontal layer. Area was
never the limit; wiring was. Each SRAM macro also blocks Metal2 and Metal3 over its whole footprint.

| Configuration | Global routing demand on Metal3 | Result |
|---|---|---|
| 4 engines, 512 words each | not reached | placement could not legalise |
| 4 engines, 256 words each | not recorded | detailed routing still at 67,000 violations, stopped |
| 3 engines, 512 words each | 88 %, 8,300 overflowing points | detailed routing stalled at about 5,000 violations |
| 2 engines, 512 words each | 52 %, no overflow | routes cleanly |

Two engines with a full 2 KB each keep every protocol in this repository, including 1514-byte
Ethernet frames, and leave margin for timing and for the hold fixes of the fast corner.
