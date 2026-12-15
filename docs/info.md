<!---
This file is the project's page in the Tiny Tapeout datasheet.
-->

## How it works

Vernier is three small programmable protocol engines that keep time in 1/64ths of a clock cycle.
Each engine has its own 2 KB SRAM for program and data, a four-word queue each way to the host, and a
serial datapath that does bit order, NRZI, bit stuffing (USB and CAN kinds), CRC, Manchester halves and
differential pairs. Its program decides every edge: UART, SPI, I2C, JTAG, SWD, 1-Wire, PS/2, WS2812,
CAN, USB 1.1 device and 10BASE-T Ethernet are all firmware in `fw/`, in either role where that
makes sense.

The instruction set has no cycle counting. Pins move only through `at +time ...`, which waits for a
deadline held to 1/64 of a clock and then acts. Deadlines add up, so a period like 10.629 clocks
(S/PDIF at 44.1 kHz from 60 MHz) is exact on average and never drifts. Output `o0` of each engine
goes through a 64-tap delay line that places its edge at the fractional instant. Input `i0` goes
through a matching line that snapshots the last clock period of the wire, 64 samples at a time, so
edges get 1/64-clock timestamps and `in` can sample at any fraction. The engines calibrate the lines
against the clock themselves, and the chip measures its own pad round trip.

Engine outputs reach the pads through a crossbar: any engine pin to any `uio`/`uo` pad, or to one of
four internal nets that another engine can read. Four flags shared by all engines and the host
synchronise them. All three can start in the same clock cycle.

See `docs/isa.md` for the instruction set and `docs/architecture.md` for the hardware.

## How to test

The host talks SPI mode 0 on `ui[5]` (SCK), `ui[6]` (CS_N), `ui[7]` (MOSI) and `uo[7]` (MISO), up
to about 10 MHz with the default 60 MHz clock. `uo[6]` is high while any engine has received data waiting.

1. Read address 0: it returns `0x56524E31` ("VRN1").
2. Assemble a program and load it with `sw/vernier/host.py`:

       from vernier.asm import assemble
       from vernier.host import Vernier
       v = Vernier(link)                      # link.xfer(bytes) -> bytes, one chip select per call
       await v.load(0, assemble(open("fw/uart_tx.vs").read(), BIT=60e6 / 115200))
       await v.start(0)
       await v.send(0, *b"hello")             # 115200 baud 8N1 on uio0

3. Optionally run `v.calibrate(0, ...)` with `fw/cal.vs` to measure the delay lines (taps per clock
   for each edge direction), then copy the result to the other engines with `set_cal`.

## External hardware

Nothing special: whatever the chosen protocol talks to (a UART adapter, an SPI flash, an I2C EEPROM,
a JTAG target...). USB needs the usual series resistors and a 1.5 kOhm pull-up on D- (low speed) or
D+ (full speed). 10BASE-T needs a transformer (magnetics) and a few resistors. Open-drain buses (I2C,
1-Wire, PS/2) need their pull-ups.
