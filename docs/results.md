# Results: protocols the chip was not designed for

"Can the chip be reprogrammed to support protocols it wasn't designed for?" We treated this question as
one would in machine learning, with a held-out test set:

1. **The list and the judge come from other people.** [sigrok](https://sigrok.org) is an open-source logic
   analyser with decoders for about a hundred protocols, written from specifications and real captures.
   60 of its decoders look at pins. 11 are protocols that Vernier was designed with, 4 are no protocols
   (a counter, for example). The other **45 are the held-out test**: all of them, the awkward ones too.
2. **The design was frozen first**: Verilog, instruction set, assembler, manual and FPGA bitstream, in
   commit `c0042597`, together with the [rules of the test](../proto/HELDOUT.md). `proto/run.py` compares
   the hashes in every run.
3. **Then came firmware only.** It is loaded over the host port and runs on the two engines. The host hands
   over the bytes of a message, not a picture of the wire. The bytes are random, seeded with the hash of
   the freeze.
4. **sigrok reads the pads** and must report exactly what was sent: nothing missing, nothing extra. No
   engine may have missed a deadline.

The same script drives the RTL in Verilator and the FPGA.

<!-- score -->
<!-- /score -->

<!-- size -->
<!-- /size -->

What ran:

<!-- stamp -->
<!-- /stamp -->

## What went wrong on the way

* **The first run on the FPGA passed 38 of the 45.** All had passed in simulation, where each program was
  debugged. Six of the seven failures were errors in the test script: the logic analyser was full because
  a clock never stops (`t55xx`, `em4305`, `avr_pdi`), the record grew while it was being read (`z80`,
  `ac97`), or it began in the wrong place for the decoder (`dmx512`). One was the firmware: `aud` waited
  for addresses from the host, and the host's link to the board is slow. They now come from the engine's
  memory.
* **A later run found a race in the firmware of `pwm`.** If the host paused between the two words of a
  pair, the engine missed a deadline, and its `late` flag said so. `run.py --lazy US` now plays a slow
  host in simulation. With pauses of up to 400 µs between any two words everything passes but `ws2812`,
  whose pixels take any pause over 50 µs for the end of the picture. There the host has to keep up.
* **Other random data found five more errors, all in the scripts**: values that the decoder or the
  protocol does not allow (`em4305`, `swim`, `can`), a decoder's habit described wrongly (`ir_rc6`), and a
  full analyser once more (`avr_pdi`).
* **The frozen manual has four errors** ([below](#errors-in-the-frozen-manual)). We found them while
  writing the firmware. No bug of the design or the assembler came up.

Nothing that is frozen was changed.

## The 45 held-out protocols

† not quite unknown before the freeze: the four-bit mode was added with LPC and parallel displays in mind,
and a DALI transmitter existed for the first revision of the chip.
‡N: in simulation the time constants of the firmware are divided by N, because the protocol takes seconds.
On the FPGA everything runs in real time.
"Instructions" counts one engine + the other.

<!-- held -->
<!-- /held -->

`ieee488` is sigrok's second decoder for the buses of `gpib` and `iec`; it uses their firmware.

## The 11 protocols it was designed with

<!-- designed -->
<!-- /designed -->

10BASE-T Ethernet has no decoder in sigrok. It is tested against our own receiver model in simulation and
engine to engine on the FPGA ([verification.md](verification.md)).

## Protocols nobody chose

sigrok's list has a weakness: we know these protocols, and so did the people whose chips shaped this one.
So [`fpga/blind/blind.py`](../fpga/blind/blind.py) draws protocols at random: line code, bit time, sync
pattern, field order, CRC width and polynomial, scrambler, bit stuffing, polarity. It writes a
specification in plain words ([an example](../fpga/blind/spec4.txt)), and judges the firmware on the FPGA
with an encoder of its own; `blind_rx.py` does the same for receivers, with damaged frames mixed in and a
sender whose clock is off by up to 1 %.

Six were drawn, and whatever came out was implemented, transmitter and receiver. **All twelve programs
pass on the FPGA.** The seeds of the last three contain the hash of the freeze commit, so nobody could have
known them while designing.

| Seed | What was drawn | Transmitter | Receiver | First try |
|---|---|---|---|---|
| 1 | [spec1](../fpga/blind/spec1.txt) | 103 instructions | 65 | neither |
| 2 | [spec2](../fpga/blind/spec2.txt) | 125 | 112 | receiver |
| 3 | [spec3](../fpga/blind/spec3.txt) | 113 | 92 | receiver |
| `c00425979cdf-1` | [pulse-width code, stuffing after 7 equal bits, CRC-9](../fpga/blind/spec4.txt) | 75 | 70 | both |
| `c00425979cdf-2` | [level toggles for 0, stuffing after 4, CRC-10](../fpga/blind/spec5.txt) | 78 | 93 | transmitter |
| `c00425979cdf-3` | [biphase code, no stuffing, CRC-15](../fpga/blind/spec6.txt) | 60 | 45 | receiver |

Each of the last three transmitters then sent 1,040 frames without an error, and each receiver got 2,000
frames: all 4,003 good ones were taken and all 1,997 damaged ones refused.
[`log.txt`](../fpga/blind/log.txt) has every run, failures included. The two failures of the last three
were bugs in the firmware: one program read its own pin too soon after driving it, one receiver missed a
good frame that came right after a broken one.

What to keep in mind: the draw is blind, but the generator was written before the freeze, so the family of
protocols was known. The instruction set was not shaped by it: the last instructions were added 40 minutes
before the first protocol was drawn.

## What this test does not show

* **Conformance.** Passing means that a decoder understood random messages, not that every corner of a
  standard is covered. Some protocols on the list are easy (`pwm`, `morse`), some are not (`flexray`,
  `usb_power_delivery`, `sdcard_sd`).
* **Electrical behaviour.** On the FPGA the pads end on wires inside the device, with pull-ups or
  pull-downs modelled in logic. RS-485 drivers, coils and magnetics are not part of the test. The one real
  part on the board is the motion sensor ([fpga/README.md](../fpga/README.md)).
* **The layout.** The FPGA runs the same Verilog, but its delay lines are made of look-up tables. For the
  layout see [verification.md](verification.md).

## Errors in the frozen manual

[`docs/isa.md`](isa.md) is corrected; [`proto/frozen/isa.md`](../proto/frozen/isa.md) is the text as it was
frozen, so `diff` shows the changes.

1. It says that `in` at time `T` reads the wire as it was *one* cycle before an edge with deadline `T`
   leaves the engine. It is *three* cycles, plus the pads. A program that reads back its own pin has to
   wait that long.
2. It does not say that a `wait ... else` which gives up in the very cycle in which an edge arrives loses
   that edge.
3. It does not say that reading `crc` returns only as many bits as the word length in `ctl`.
4. It does not say how soon after an edge a deadline can be met: four cycles after the stamp.

## What sigrok was asked

<details><summary>Decoders, options and hints for all 56 protocols</summary>

<!-- asked -->
<!-- /asked -->

</details>

Habits of the decoders that the scripts allow for:

| Decoder | |
|---|---|
| `ir_rc6` | reports the header twice when there is an edge right behind the toggle bit |
| `dmx512` | takes whatever comes before the first edge for a break |
| `em4305` | gives up on nine 1s in a row, parity bits included; the script draws other data then |
| `ook` | adds a bit after a closing 0 |
| `z80`, `parallel`, `st7735`, `stepper_motor`, `gpib` | show an item only when the next one begins |
| `sdcard_sd` | shows long registers bit by bit, annotates CMD10 as CMD9, does not check CRCs (the script does) |
| `usb_power_delivery` | decodes a packet only after more than 5 µs of silence |
| `avr_pdi` | cannot follow a BREAK |
| `lpc` | knows reads only (the script checks writes in the device's memory), and no wait states |
| `swim` | takes the opening 16 µs of low level for a synchronisation frame |
| `dsi` | wants the half-bit rate as its bit rate, and the opposite polarity |

## Do it again

    python3 proto/run.py                          # all 56 in simulation: Verilator 5, sigrok-cli; a few minutes
    python3 proto/run.py --seed anything flexray  # other random data, one protocol
    python3 proto/run.py --board FILE.bit         # on the FPGA board, see fpga/README.md
    python3 proto/replay.py                       # no chip needed: sigrok reads the pads as the FPGA drove them

The records of the FPGA's pads are ordinary VCD files in
[`proto/results/records/`](../proto/results/records) (compressed), with every decoder's output in
[`proto/results/board.json`](../proto/results/board.json).
