# Verification

Four kinds of evidence, each aimed at a different way the design could be wrong:

| Check | What it catches | Where |
|---|---|---|
| Protocol tests against independent models | firmware and datapath that do not talk the protocol | `test/test.py`, `test/test_protocols.py`, `test/models.py` |
| Lockstep: random programs on RTL and on an ISA model | instructions that do not do what `docs/isa.md` says | `test/test_random.py`, `sw/vernier/model.py` |
| Formal proofs over every program | rare timing corners that tests never hit | `formal/` |
| Sub-clock measurements at three delay corners | the 1/64-clock claims | `test/test_subclock.py` |

All of it runs in CI (`.github/workflows/test.yaml`) on every push.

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

Output line (`formal/outline_props.vh`): the tap select changes only together with a launch, a launch
is followed by a full cycle of rest, the launched level and tap are the ones requested, and a steady
request is honoured within two cycles. Together with (5) this is the argument that the selector never
switches while an edge is inside it.

Queues (`formal/fifo_props.vh`): count is exact, and any word the solver picks comes out once and in
order.

Each property has a cover check, so a vacuous proof would be noticed. `formal/mutate.sh` goes
further: it plants six known bugs in a copy of the RTL and requires each proof to fail. The bugs
are a stopped engine that keeps driving, firing a cycle early, a late action not flagged, a fetch past
the program area, an early fetch skipped one cycle too soon, and a tap select that moves without a
launch. All six are caught.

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

*To be completed when the layout routes cleanly:* precheck, static timing at the three corners,
gate-level simulation with SDF, linearity of the delay line on the extracted netlist, and the SRAM
supply check (`scripts/check_sram_power.py`).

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
| Testbench still wired power pins that the IHP netlist does not have | first gate-level run |
| Model bugs (SWD turnaround, CAN bit timing and stuffing after CRC, USB host transitions) | disagreement between model and design, settled against the specifications |
