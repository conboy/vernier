# Verification

Five kinds of evidence, each aimed at a different way the design could be wrong:

| Check | What it catches | Where |
|---|---|---|
| Protocol tests against independent models | firmware and datapath that do not talk the protocol | `test/test.py`, `test/test_protocols.py`, `test/models.py` |
| Lockstep: random programs on RTL and on an ISA model | instructions that do not do what `docs/isa.md` says | `test/test_random.py`, `sw/vernier/model.py` |
| Formal proofs over every program | rare timing corners that tests never hit | `formal/` |
| Sub-clock measurements at three delay corners | the 1/64-clock claims | `test/test_subclock.py` |
| The same RTL on an FPGA board | what simulation is too slow, or its host too polite, to reach | [`fpga/`](../fpga) |

All but the FPGA runs in CI (`.github/workflows/test.yaml`) on every push.

## Running it

    cd test
    make                                         # test.py: UART, SPI, I2C, both roles
    COCOTB_TEST_MODULES=test_protocols make      # the other protocols
    COCOTB_TEST_MODULES=test_subclock make CORNER=slow   # typ (default), slow, fast
    SEED=1 COUNT=200 COCOTB_TEST_MODULES=test_random make
    GATES=yes make                               # gate level, after hardening (see below)
    sh ../formal/run.sh                          # needs SymbiYosys and boolector
    sh ../formal/mutate.sh                       # the proofs must catch planted bugs

Needs Icarus Verilog 12 or 13, Python 3.11 or newer, and `pip install -r test/requirements.txt`.

## 1. Protocols

Every protocol test loads the real firmware from `fw/`, drives it through the host SPI port the way
the demo board's processor would, and checks it against a behavioural model of the other side,
written from the protocol specification. The models are strict about timing: the UART model samples
at mid-bit with its own baud clock, the SPI device changes MISO a set time after the clock, the CAN
node does bit timing with resynchronisation, and the USB host checks turnaround times. At the end,
every test also checks that no engine ever missed a deadline (the sticky `late` flag).

| Test | Protocol, role | Conditions |
|---|---|---|
| `uart_tx`, `uart_rx` | UART, both directions | receiver with a 2 % fast clock |
| `spi_controller_all_modes` | SPI controller | modes 0 to 3 against a device model |
| `spi_target` | SPI target | an external controller at 2.5 MHz; MISO released after the frame |
| `i2c_controller` | I2C controller | 100 and 400 kHz, 3 µs clock stretching, NACK of a missing device |
| `i2c_target` | I2C target (EEPROM in engine memory) | random-address writes and reads, NACK of a wrong address |
| `jtag` | JTAG controller | TAP model: IDCODE, IR and DR scans |
| `swd` | SWD host | line reset, DPIDR, write and read back, FAULT |
| `ws2812` | WS2812 chain | timing checked per bit |
| `onewire` | 1-Wire controller | reset and presence, read and write slots; no device |
| `ps2` | PS/2 device and host at once | two engines |
| `can` | CAN 2.0A, both ends | a node model with a 0.4 % fast clock: 0 to 8 data bytes both ways, acknowledge, arbitration lost and retried |
| `usb_low_speed`, `usb_full_speed` | USB 1.1 device, endpoint 0 | enumeration to SET_ADDRESS; host clock off by ±1.5 % (low speed) and ±0.25 % (full speed) |
| `ethernet_tx`, `ethernet_rx` | 10BASE-T | TX 60 and 121 bytes; RX 60 to 1514 bytes at up to ±200 ppm with 4-6 ns edge jitter; link pulses ignored |
| `two_at_once` | Ethernet out and an I2C target together | 752 µs with both active, one host link |

Measured USB turnaround (device response after the host's end of packet, in bit times; the
specification allows 2 to 6.5):

| | -ppm | 0 | +ppm |
|---|---|---|---|
| low speed (±15000 ppm) | 4.73-4.84 | 4.61-4.63 | 4.43-4.52 |
| full speed (±2500 ppm) | 5.44-5.54 | 5.40-5.54 | 5.38-5.55 |

Not covered: USB endpoints other than 0, packets over 8 bytes, CRC5 checking of tokens; Ethernet
collisions (half duplex) and auto-negotiation; CAN error frames and extended identifiers.

## 2. Lockstep against the ISA model

`sw/vernier/model.py` executes the instruction set as `docs/isa.md` describes it, one instruction at
a time, with the cycle count of each. `test_random.py` generates random programs: straight code,
bounded loops, forward jumps, subroutines, memory, every serial mode (bit order, word length, NRZI,
both kinds of stuffing, CRC, inversion, differential, autopull, `feed`). Each program runs on the
RTL and on the model, and the test compares every pin action (cycle, fraction, levels, directions),
every word pushed, and the final `late` and halted state.

Result: **200 programs, 9,212 instructions, 5,648 pin actions, identical** (seeds 1-200). CI runs
150 more.

The model leaves out what depends on the outside world (waiting for pins, sampling, clock recovery);
the protocol tests cover those.

## 3. Formal proofs

SymbiYosys with k-induction proves these for **every** program, host command and pin activity:
memory contents, host writes, queue states and pins are all unconstrained inputs.

Engine (`formal/engine_props.vh`):
1. Pins change only through a timed instruction, a start or a stop.
2. A timed instruction never fires before its deadline.
3. If it fires after it, `late` is set; in strict mode the engine has halted with all pins released.
4. The fraction sent to the output line is the fraction of that deadline.
5. Pin actions are at least two cycles apart, which the output line depends on.
6. A stopped or halted engine releases every pin.
7. The engine never pops an empty queue.
8. Programs never fetch outside their 256 words.
9. Memory is written only by `st`.
10. An `out` that waits for a word leaves the memory port to the host and to `feed`.

Output line (`formal/outline_props.vh`): the tap select changes only together with a launch, a launch
is followed by a full cycle of rest, the launched level and tap are the ones requested, and a steady
request is honoured within two cycles. Together with (5) this is the argument that the selector never
switches while an edge is inside it.

Queues (`formal/fifo_props.vh`): count is exact, and any word the solver picks comes out once and in
order.

Each property has a cover check, so a vacuous proof would be noticed. `formal/mutate.sh` goes
further: it plants seven known bugs in a copy of the RTL and requires each proof to fail. The bugs
are a stopped engine that keeps driving, firing a cycle early, a late action not flagged, a fetch past
the program area, an early fetch skipped one cycle too soon, a starved instruction that keeps the
memory port, and a tap select that moves without a launch. All seven are caught.

## 4. Sub-clock behaviour

The delay taps are the one place where the design depends on analogue delay. In RTL simulation each
tap is a transport delay with separate rise and fall times. Three corners are used: typical
0.415/0.430 ns, slow 0.63/0.66 ns, fast 0.30/0.31 ns. Firmware never sees these numbers: it only gets
what the on-chip calibration measures through the host port, as on silicon.

| Measurement | typ | slow | fast |
|---|---|---|---|
| Calibration, out line taps/clock (rise/fall), simulated value in brackets | 40.00/38.91 (40.16/38.76) | 26.28/24.98 (26.45/25.25) | 56.15/54.44 (55.55/53.76) |
| Pad round trip measured by the chip (bench model: 7.00 ns) | 6.45/6.76 ns | 7.12/7.55 ns | 6.66/6.44 ns |
| Edge jitter p-p, period 10.629 clocks, fine / clock grid | 0.30 / 14.58 ns | 0.45 / 14.58 ns | 0.17 / 14.58 ns |
| ... period 8.6806 clocks | 0.36 / 15.62 ns | 0.63 / 15.62 ns | 0.27 / 15.62 ns |
| ... period 5.03125 clocks | 0.50 / 16.15 ns | 0.63 / 16.15 ns | 0.32 / 16.15 ns |
| Timestamp error, 239 random intervals: max / rms | 0.61 / 0.25 ns | 0.72 / 0.29 ns | 0.40 / 0.17 ns |
| S/PDIF 44.1 kHz cell jitter p-p (AES3 allows 4.1 ns) | 0.80 ns | 1.24 ns | 0.80 ns |
| Setup time of a flip-flop model on the pads (true 3.4 ns) | 3.39-3.65 ns | 3.12-3.91 ns | 3.65-3.91 ns |
| Hold time (true 1.3 ns) | 0.78-1.30 ns | 1.30-2.08 ns | 1.56-1.82 ns |
| Clock to output (true 6.2 ns) | 6.25 ns | 6.25 ns | 5.73 ns |

"Clock grid" is the same tone with the delay line off: what a design that places edges on clock
edges can do. The S/PDIF stream decodes bit-exactly, and its rate error is within 1 ppm.

What this does and does not show: it shows that the logic around the lines (calibration,
arithmetic, select timing, stamp alignment) is right, and that the method works for any tap delay in
that range. It does not show the delays of real cells. For those, see the gate-level and static
timing results below, and on silicon the chip measures them itself.

## 5. Implementation checks

All on the final layout (LibreLane 3.1.0rc1, IHP-Open-PDK `e73adb4`, Tiny Tapeout 8x4 tile, 60 MHz).
Hardening the same commit twice gives an identical DEF.

The starved-`out` fix (see the last section) came after the first final layout. The precheck, static
timing and `test.py` and `test_starved.py` at gate level below are for the layout with the fix. The
other gate-level protocol tests and everything measured with the layout's delays (SDF) are from the
layout before it, which differs in one term of the memory port's enable.

**Tiny Tapeout precheck** (`tt-support-tools/precheck`): passes, including the SG13CMOS5L KLayout
DRC, pin, boundary, layer and cell-name checks. Routing ends with 0 DRC violations; LVS is clean; no
antenna violations.

**Static timing**, setup and hold, multi-corner with parasitics:

| Corner | Setup slack | Hold slack |
|---|---|---|
| typical, 1.20 V, 25 °C | +6.33 ns | +0.20 ns |
| slow, 1.08 V, 125 °C | +0.32 ns | +0.39 ns |
| fast, 1.32 V, -40 °C | +9.82 ns | +0.09 ns |

The delay lines are excluded by `src/vernier.sdc` (they are sampled at all phases on purpose), and so
are the pad inputs, which all enter synchronisers or lines. The resizer leaves slew warnings: 172 pins at
the slow corner, 61 at typical and 45 at fast. None are in the delay lines. Most are high-fanout
control nets, and 63 are SRAM inputs, whose characterised limit is only 0.6 ns (the address pins
see up to 1.5 ns at the slow corner). Static timing computes with these slews, extrapolating the
macro's tables, and passes. On silicon that is a small risk at the slow corner only. Magic reports 88
"illegal overlaps" between the SRAM macros' Metal4 obstruction and the power straps' vias. They are
where the straps land on the macros' power pins: LVS confirms the connections.

**SRAM supply** (`scripts/check_sram_power.py`): every power pin of both macros (VDD!, VDDARRAY!,
VSS!) connects to the grid, on 15 to 19 of each pin's 32 or 36 shapes.

**Gate-level simulation** of the final netlist (no delays): `test.py` 7 of 7, `test_starved.py` 2 of 2 and `test_protocols.py` 11 of 11, Ethernet and full-speed USB included. CI runs
`test.py` at gate level again with Tiny Tapeout's own action.

**Delay lines in the layout** (`scripts/line_linearity.py`, cell and wire delays from the SDF):

| Corner | Tap delay, rise/fall | Input line spans | Output line spans | Worst DNL | Worst INL |
|---|---|---|---|---|---|
| typical | 0.37-0.39 / 0.38-0.40 ns | 1.40-1.50 clocks | 1.53-1.62 clocks | 0.39 tap | 0.30 tap |
| slow | 0.58-0.61 / 0.61-0.64 ns | 2.21-2.41 clocks | 2.43-2.58 clocks | 0.39 tap | 0.30 tap |
| fast | 0.25-0.26 / 0.26-0.27 ns | 0.96-1.01 clocks | 1.04-1.09 clocks | 0.37 tap | 0.28 tap |

The lines are linear to a third of a tap. Two things the uniform RTL model could not show:

* At the fast corner the 63-tap input line is slightly shorter than a clock. The 67-tap output line is
  not. Edges in the last 0.7 ns or less of a cycle then cannot get a fine stamp. Calibration used to
  divide by zero in that case. It now falls back to 64 taps per clock (a clock is at least 63 taps
  then) and reports it in `short_line`. On the demo board at nominal supply and room temperature the
  input line spans 1.4 clocks.
* The fixed path from the line to the pad is faster for falling edges than rising ones by 0.44-0.72
  ns at typical, 0.7-1.1 ns slow and 0.28-0.45 ns fast (`scripts/pad_skew.py`). It is identical for
  every tap, so it is a constant duty-cycle error, not a loss of resolution. The chip sees part of it
  itself: the pad round trip it measures differs by polarity. Trimming it per polarity is the
  obvious next feature.

**Gate-level simulation with the layout's delays** (`make GATES=yes SDF=...`, test_subclock):
cell delays from the SDF, for every standard cell. Wire delays are left out, because Icarus crashes
with `-ginterconnect`; static timing covers them, and in the lines they add 1 to 2 % to the tap delay. The tests allow
for the pad-path skew above, explicitly, and for nothing else.

| Measurement, layout delays | typ | slow | fast |
|---|---|---|---|
| Tests passed | 6 of 6 | 6 of 6 | 4 of 6 (`calibrate`, `spdif` fail) |
| Calibration, out line taps/clock (rise/fall), from the layout's cells in brackets | 42.95/41.36 (43.78/42.65) | 26.97/25.78 (27.68/26.61) | fails: 130/130 (64.22/63.49) |
| ... in line | 43.27/42.00 | 27.47/26.69 | 64/64, the fallback |
| Pad round trip measured by the chip (bench model: 7.00 ns) | 7.33/7.56 ns | 7.36/7.66 ns | - |
| Edge jitter p-p, period 10.629 clocks, fine / clock grid | 0.78 / 14.45 ns | 1.10 / 14.34 ns | 0.82 / 14.51 ns |
| ... period 8.6806 clocks | 0.95 / 15.49 ns | 1.34 / 15.38 ns | 0.81 / 15.55 ns |
| ... period 5.03125 clocks | 1.00 / 16.02 ns | 1.32 / 15.91 ns | 0.82 / 16.08 ns |
| Timestamp error, 239 random intervals: max / rms | 0.65 / 0.26 ns | 1.12 / 0.37 ns | 0.72 / 0.33 ns |
| S/PDIF 44.1 kHz cell jitter p-p (AES3 allows 4.1 ns) | 1.86 ns | 2.17 ns | 1.60 ns (test bound 1.37 ns) |
| Setup time of a flip-flop model on the pads (true 3.4 ns) | 3.12-3.65 ns | 3.65-4.17 ns | 3.12-3.39 ns |
| Hold time (true 1.3 ns) | 0.78-1.30 ns | 0.26-1.04 ns | 1.82-2.08 ns |
| Clock to output (true 6.2 ns) | 6.25 ns | 5.73 ns | 6.25 ns |

As in RTL, only `calibrate` runs the chip's own calibration; the other tests load what it should
find (here the layout's mean cell delay). Compared with the RTL table in section 4, edges are 0.5 to
0.7 ns less even. That is the pad-path skew above: rising and falling edges are each placed as
finely as before, but the two sets are offset from each other. Edges stay 11 to 19 times
finer than the clock grid, and S/PDIF stays within AES3 at every corner.

The fast corner (1.32 V, -40 °C) is where the layout falls short. The chip calibrates its output line
by timing it through its input line. With the input line shorter than a clock, that measurement
fails, so the chip cannot calibrate itself there. Given correct calibration, edge placement,
timestamps, sampling and the setup/hold measurement pass. S/PDIF misses the test's own bound (1.60
against 1.37 ns), although it is well inside the 4.1 ns that AES3 allows. Two remedies:
* Clocking a little faster: the line must be longer than a clock period, and the fast corner has
  9.7 ns of setup slack to spare. At 64 MHz the shortest input line spans 1.02 clocks. This
  follows from the numbers above; it has not been simulated.
* Lengthening the input line, in a later revision. The 8-bit calibration registers hold up to 63.75
  taps per clock today, so they would have to widen too.

## 6. On an FPGA

[`fpga/`](../fpga) runs the unmodified files of `src/` on a Zynq XC7Z007S at 60 MHz (72 MHz by static
timing at the slow corner), with the host library talking to the chip's own SPI port through JTAG and
the two engines wired to each other. Measured on the board:

| Test | Result |
|---|---|
| Lockstep: random programs against the ISA model, comparing the first four pushed words, flags and all 1 KB of data memory | **20,000 programs, 916,925 instructions: identical** |
| Host port | both memories written and read back in full, four times; clock 60.00 MHz |
| Calibration | 43 to 51 taps per clock (0.33 ns each), repeatable, also with a host that pauses for up to 6 ms |
| UART, engine to engine | 0.115 to 4 Mbit/s, receiver off by up to 2 % |
| UART receiver limit | no late deadline from 15 clocks per bit (4 Mbit/s); data still right at 8 (7.5 Mbit/s) |
| SPI controller to target | up to 2.5 MHz, full duplex |
| I2C controller to EEPROM target | 100, 400 and 1000 kHz, wrong address refused |
| PS/2 device to host; CAN (43 frames, CRC and stuffing, nobody to acknowledge) | good |
| 10BASE-T transmitter to receiver | 20 frames of 60 to 900 bytes, FCS good |
| WS2812 pulse widths, measured by the other engine | 400.5 and 800.5 ns (wanted 400 and 800) |
| Edge jitter p-p at periods of 12.629, 17.031 and 23.457 clocks, fine / clock grid | 0.8-2.1 / 14.3-16.7 ns |

The jitter includes both lines, the one that places the edge and the one that measures it. The FPGA's
taps are less even than the ASIC's, because their wiring goes through the routing fabric.

## Bugs found, and what found them

| Bug | Found by |
|---|---|
| Status flags in the wrong bits: the host could never see `late`, `stufferr`, `mismatch`, `overflow`. Every earlier "not late" check passed vacuously | lockstep test |
| Firmware with genuinely late start-up instructions (`at +0` straight after start); fixed with `at now` | the now-visible `late` flag in every test |
| A late action in strict mode on a direction instruction left pins driven | formal property 6 |
| A late action kept its old fraction | sub-clock tests |
| Edge stamps one cycle off from `in` sampling | sub-clock sampling test |
| A host flag write lost a flag set by an engine in the same cycle | review, then a test |
| 16-bit reflected CRC started from the wrong value | USB test |
| A register read through a Verilog function saw stale values in simulation only (simulation/synthesis mismatch) | protocol tests, then lint |
| Autopull race in S/PDIF start-up; Ethernet TX polling too slowly | sub-clock and Ethernet tests |
| CAN receiver took the ACK slot for a start of frame | CAN test |
| A timing fix (fetching ahead while a deadline is near) at first gave `feed` no memory slots in a loop of 3-cycle `at`s, so Ethernet frames stopped after the preamble | Ethernet tests, then a formal invariant and a mutation that pin the threshold down |
| An `out` waiting for a word with its deadline past read the next instruction in every cycle. The host could not reach that engine's memory, and `feed` could not fetch the word: a deadlock. The lockstep test passed in simulation because it never read the memory back | lockstep on the FPGA, comparing memory; now a test (`test_starved.py`), a formal property and a mutation |
| `calibrate()` gave garbage if the host paused for more than 1.1 ms in the wrong place: a waiting engine moves its `TIME` register along. `cal.vs` now pushes the deadline | repeated calibration on the FPGA; now a test with a slow host |
| Calibration divided by zero when the input line is shorter than a clock (fast corner of the real layout) | gate-level simulation with the layout's delays |
| Testbench still wired power pins that the IHP netlist does not have | first gate-level run |
| Model bugs (SWD turnaround, CAN bit timing and stuffing after CRC, USB host transitions) | disagreement between model and design, settled against the specifications |
