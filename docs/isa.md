# Vernier instruction set

An engine runs one program of up to 256 words out of its own 512-word SRAM. Every instruction takes
two clock cycles, `ld` and `st` take three. Nothing about that count ever reaches a pin: pins move
only through `at`, and `at` fires on a deadline.

This page is the specification. [`sw/vernier/model.py`](../sw/vernier/model.py) says the same as a
short Python program, and the engine is proven to do what that program does, for every instruction
in every state ([verification.md](verification.md)). Where this text leaves a doubt, read the model.
Five passages were corrected after the design was frozen; [results.md](results.md#errors-in-the-frozen-manual)
lists them, and [`proto/frozen/isa.md`](../proto/frozen/isa.md) is the text before.

## Time

`T` is the engine's deadline register. It counts clock cycles with six fractional bits (18.6 bits, so
one step is 1/64 of a clock: 0.26 ns at 60 MHz). An `at` instruction first adds to `T`, then waits
until the clock reaches it, then acts. Deadlines add up, so a loop of `at +p0` with `p0 = 10.629`
never drifts: the fractions accumulate in `T` and not in your error budget.

| Time operand | Adds |
|---|---|
| `+N` | N cycles, 0 to 63 |
| `+N.F` | 0 to 7.875 cycles in eighths |
| `+pK` | period register K (K = 0 to 3), 16.6 bits |
| `+pK/S` | the period divided by S = 2, 4, ... 128 |
| `+pK+N`, `+pK-N` | the period plus -8 to +7 whole cycles |
| `now` | (`at` only) forget the old deadline: T = this very cycle |

**Where in the cycle.** With `ctl fineout` set, output `o0` is placed at the fractional instant
through the output delay line. Without it, and always for `o1` to `o3` and for pin directions, the
action lands on the whole cycle of `T`. With `ctl finein` set, `in` from `i0` looks at the wire at the
fractional instant through the input line; otherwise it uses the synchronised level of that cycle.

**One fixed offset.** `in` at time `T` reads the wire as it was three cycles (3.1, plus the delay of the
pads) before an edge with deadline `T` leaves the engine. **A program that reads back its own pin has to
wait that long**, or it sees the old level: this matters where others may hold a line low (I2C, CAN,
1-Wire). Event stamps use the same scale as `in`: an edge stamped `T` is exactly what `in` at `T` would
have hit. So `wait i0 fall stamp` followed by `at +p0/2 in` samples half a period after the edge, with no
correction. (The absolute offset, pads included, is what `calibrate()` in `sw/vernier/host.py` measures.)

After `wait ... stamp`, the earliest deadline that can still be met lies four cycles after the edge.

**Late.** If the deadline has already passed when `at` executes, it acts at once, at the start of the
cycle, and sets the sticky `late` flag. The deadline itself stays where it was, so the next one is
unaffected. With `ctl strict` a late action halts the engine and releases all its pins instead. With
`ctl track` (clock recovery) lateness is expected and is not flagged. Every test in this repository
checks that `late` is clear at the end.

**How far ahead.** A deadline can lie up to 2^17 cycles ahead (2.18 ms at 60 MHz); one that is further
away counts as passed. For longer times, count: `at +p0 loop here`. While an engine waits for an event,
`T` is kept from falling more than 2^16 cycles behind, so a wait may last for ever.

Two `at`s in a row need at least two cycles between their deadlines; each instruction in between
needs two more.

## Pins

An engine sees four logical outputs `o0`-`o3` and four logical inputs `i0`-`i3`. The host maps them to
pads (`.pin` lines in the source become that map):

| Names | Pads |
|---|---|
| `uio0`-`uio7` | bidirectional pads |
| `uo0`-`uo5` | output pads |
| `ui0`-`ui4` | input pads |
| `net0`-`net3` | wires inside the chip, from any engine's output to any engine's input |

An output marked `od` is open drain: it drives lows only. If several engines drive one pad, lows win.
After a start all directions are off and all levels are 1.

**Four bits at a time.** Three more outputs, the bus pins `b1`-`b3`, exist for `out` alone. With
`ctl x4`, every `out` moves four bits: the first on `o0`, the others on `b1` to `b3`, with the lowest
bit of the nibble on `o0` in either bit order, as on a quad SPI bus. The bus pins turn round together
with `o0` (`oe0`). `in` then takes four bits too, from `i0` to `i3`, so mapping both to the same four
pads makes a bidirectional bus. Two engines side by side drive eight bits.

## Registers

| Register | Bits | Use |
|---|---|---|
| `c` | 16 | loop counter of `loop` |
| `x`, `y` | 24 | general; `x` is also the byte address of `ld`/`st` |
| `osr` | 32 | output shift register |
| `isr` | 32 | input shift register |
| `p0`-`p3` | 16.6 | periods |
| `t` | 18.6 | the deadline |
| `crc`, `polyh`, `polyl` | 32, 16, 16 | CRC state and polynomial (polynomial is write only). `crc` reads back as a word of the length and bit order in `ctl`, ready to be sent; `w32` gives all of it |
| `ctl` | 24 | modes, below |
| `sticky` | 4 | write 1s to clear `late`, `stufferr`, `mismatch`, `overflow` (bits 0 to 3) |

Registers keep their values over a stop and restart, except `ctl`, which starts as 0, and `t`, which
starts as the current time.

## Timed pin actions

    at TIME [oN=v ...] [out | outn] [in [iN]] [loop LABEL]
    at TIME [oeN=v ...]          [in [iN]] [loop LABEL]

All parts happen together at the deadline.

* `oN=v` sets levels, `oeN=v` sets directions (1 drives). One instruction does one or the other.
* `out` puts the next bit of `osr` on `o0` and shifts, through the serial datapath (below).
* `outn` puts the complement of the next bit on `o0` without shifting: the first half of a Manchester
  cell, or the early phase of a bit whose real value follows.
* `in` samples a pin (`i0` unless named) into `isr`.
* `loop LABEL` jumps and decrements `c` unless `c` is 0. The body runs `c`+1 times. A stuff bit is not
  counted as a pass: while one is due, `loop` jumps without counting. **After a frame that ended with
  a stuff bit still due, a delay loop would therefore never end.** Switch stuffing off first (the
  assembler warns about a `loop` without `out` or `in` while `stuff` is on).
* **`out loop` and `in loop` end with the last data bit, even if a stuff bit is due after it.** Where the
  protocol wants that bit, as USB and CAN do, the program has to look: `jmp !due done`, then one more
  `at +p0 out` (or `in`), then `done:`.

This is what makes the two-cycle instruction enough for fast protocols. An SPI clock period is two
instructions, and the second one drops the clock, shifts out, samples and loops:

    bit: at +p0 o1=1
         at +p0 o1=0 out in loop bit

## The serial datapath

`ctl` selects what `out` and `in` do with a bit. `ctl` is written whole; flags not named are off.

| Flag | Effect |
|---|---|
| `w8` `w16` `w32` | word length for autopull, autopush, `push` from `in`, and left alignment |
| `lsb` `msb` | bit order |
| `nrzi` | 0 = toggle, 1 = hold, on both `out` and `in` |
| `inv` | invert the wire |
| `diff` | `o1` gets the complement of `o0` on `out` |
| `stuff` | bit stuffing. `out` inserts the stuff bit by itself (and `loop` does not count it); `in` drops it and sets `stufferr` if it is wrong |
| `ones` / `same` | stuff a 0 after a run of ones (USB, HDLC) / the complement after a run of equal bits (CAN) |
| `lim6` / `lim5` | length of that run |
| `crc` | run each data bit through the CRC; stuff bits are left out |
| `crcinv` | the CRC reads back complemented |
| `on_out` / `on_in` | which direction feeds the CRC and the run counter |
| `autopull` | refill `osr` from the TX queue when it has run empty. With nothing queued, `out` waits |
| `autopush` | push `isr` to the RX queue after every full word |
| `peer` | autopush goes to the other engine's TX queue instead |
| `x4` | `out` and `in` move four bits. Not together with `nrzi`, `stuff`, `crc`, `diff` or `usb` |
| `feed` | while an instruction waits, copy `y` words from memory at `x` into the TX queue |
| `fineout` `finein` | use the delay lines for `o0` / `i0` |
| `strict` | a late action halts and releases the pins |
| `track` | clock recovery, below |
| `gain0`-`gain3` | correction per edge: 1, 1/2, 1/4, 1/8 of the phase error |
| `usb` | `in` takes nothing while `i0` and `i1` are both low |

Bits arriving `lsb` enter at the top of the word length, so a full `w8` word sits in bits 7:0. With
`msb` they enter at bit 0.

**Clock recovery.** With `track` on, the engine expects edges of `i0` midway between two samples. For
each edge it takes the distance to the nearest such point modulo `p0` and moves `T` by the chosen part
of it. Turn `track` on only after `T` sits in the middle of a bit, normally
`wait i0 fall stamp` then `sync +p0/2`.

**Autopull and `pull`.** With `autopull` on, the word is fetched in the background as soon as `osr` is
empty. A `pull` right after turning it on therefore takes the *second* word. Use one or the other.

## Waiting and branching

| Instruction | Meaning |
|---|---|
| `wait E [stamp] [else TIME LABEL]` | wait for event E. `stamp` sets `T` to the instant of the event. With `else`, give up at the deadline and jump; `T` then is that deadline (*) |
| `either E1 / E2 -> LABEL [stamp]` | wait for whichever comes first; E2 jumps |
| `jmp [!]COND LABEL`, `jmp LABEL` | conditional jump, `!` inverts |
| `jeq V/M LABEL`, `jne V/M LABEL` | compare `isr[7:0]` with V under mask M |
| `call LABEL`, `ret` | one level of subroutine |
| `flag +fN -fM ...` | set and clear shared flags |
| `sync [TIME]` | `T` = now + TIME |
| `halt` | stop and release the pins |

(*) An edge that arrives in the very cycle in which the wait gives up lies before the new `T`, so the next
`wait` does not find it. Where that matters, look at the level after the jump, as `fw/heldout/cec.vs` does.

Events are `iN low`, `iN high`, `iN rise`, `iN fall`, `iN edge`, `fN low`, `fN high`. Edges are
kept for `i0` and `i1` only; `i2` and `i3` have levels. Levels look at
the pin now. Edges look at the newest edge of that pin *later than `T`*, so an edge that came while the
program was busy is still found, with its exact time, and one that was already handled is not found
twice. `f0`-`f3` are flags shared by all engines and the host.

Conditions: `cz` `xz` `yz` (register is 0), `i0`-`i3`, `f0`-`f3`, `txe` (TX queue empty), `rxf` (RX queue
full; with `ctl peer`, the other engine's TX queue), `crcok` (`isr` equals the CRC), `stufferr`, `late`,
`mismatch` (a sampled bit differed from the last bit sent: arbitration lost), `last` (last bit sampled),
`oe` (`osr` is empty), `ob` (the next bit to go out), `xy` (`x` and `y` agree in 16 bits), `xn` (`x` is
negative: bit 23), `due` (the next bit is a stuff bit), `se0` (`i0` and `i1` both low).

## Data

| Instruction | Meaning |
|---|---|
| `pull [block] [sync]` | TX queue to `osr`. Without `block`, an empty queue leaves `osr` as it is. `sync` sets `T` to now |
| `push R [clear] [peer]` | register to RX queue; `clear` zeroes `isr`. A full queue loses the word and sets `overflow`. With `peer` the word goes to the other engine's TX queue |
| `ldi R, N` | 22-bit constant; for `p0`-`p3` and `t`, N is in cycles and may have a fraction |
| `mov` `add` `sub` `and` `or` `xor` `R, R2` or `R, N` | N is 14 bits, sign extended. `add` and `sub` work on 24 bits |
| `shr R`, `shl R` | by one |
| `ctl FLAGS` | set the modes, start a new input word |
| `ldi crc, 0` / `ldi crc, 1` | start the CRC at all zeros / all ones (`msb`); with `lsb` the value itself |
| `ld [word] [inc]` | memory at byte address `x` to `osr` |
| `st [word] [inc]` | `isr` to memory at byte address `x` |

Program and data share the SRAM. The program counter reaches words 0 to 255; data may sit anywhere.

**From one engine to the other.** `push ... peer`, or autopush with `ctl peer`, puts a word where the
host's words arrive: in the other engine's TX queue. The two can so form a bridge between two protocols
that needs no host at all. A TX queue takes one word per cycle and should have one writer at a time:
the host, the other engine, or `feed`.

## Assembler

    from vernier.asm import assemble
    prog = assemble(source, pins={"uio0": "uo3"}, BIT=60e6/115200)

`.def NAME = expr` declares a constant that a keyword argument can override, `.pin` maps a pin,
`.if expr` / `.else` / `.endif` select code, and `{expr}` is replaced by its value anywhere in a line.
`python3 sw/vernier/asm.py FILE [NAME=value]` prints a listing, and
[`python3 proto/try.py FILE [NAME=value] --send WORD ...`](../proto/try.py) runs the program on the RTL and shows what
the pads did.

## Encoding

| Bits | `at` (bit 31 = 0) |
|---|---|
| 30 | 1: bits 21:14 are directions, 0: levels |
| 29:22 | time |
| 21:18, 17:14 | mask, values |
| 13, 12, 11:10 | `out`, `in`, input pin |
| 9, 8 | `loop`, `outn` |
| 7:0 | label |

Time field: `00 nnnnnn` cycles; `01 nnnnnn` eighths; `10 kk sss 0` period shifted right by s;
`10 000001` now; `11 kk oooo` period plus signed offset.

| 31:30 | 29:27 or 29:26 | Instruction | Other fields |
|---|---|---|---|
| 10 | 000 | `jmp` | 26:22 condition, 21 invert, 7:0 label |
| 10 | 001 | `wait` | 26:21 event, 20 stamp, 19 timeout, 18:11 time, 7:0 label |
| 10 | 010 | `either` | 26:21 and 20:15 events, 14 stamp, 7:0 label |
| 10 | 011 | `jeq` `jne` | 26:19 value, 18:11 mask, 10 invert, 7:0 label |
| 10 | 100, 101 | `call`, `ret` | 7:0 label |
| 10 | 110 | `flag` | 26:23 set, 22:19 clear |
| 10 | 111 | `halt`, `sync` | 26 selects `sync`, 18:11 time |
| 11 | 0000 | `pull` | 25 block, 24 sync |
| 11 | 0001 | `push` | 25 clear, 24 peer, 21:18 register |
| 11 | 0010 | `ldi` | 25:22 register, 21:0 value |
| 11 | 0011 | `mov` ... `shl` | 25:22 register, 17:15 operation, 14 immediate, 21:18 or 13:0 operand |
| 11 | 0100, 0101 | `ld`, `st` | 25 increment, 24 word |
| 11 | 0110 | `ctl` | 23:0 flags |

`ctl` bits, from bit 0: word length (two bits: 8, 16, 32), `msb`, `nrzi`, `inv`, `stuff`, `same`, `on_in`,
`crc`, `autopull`, `autopush`, `track`, `strict`, `crcinv`, `fineout`, `finein`, `diff`, gain (two bits),
`lim5`, `usb`, `feed`, `x4`, `peer`.
