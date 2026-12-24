# The held-out test: rules, written before any of its firmware

The claim to test is that this chip can be reprogrammed for protocols it was not designed for. A
list of protocols that we pick ourselves after the fact proves little, so the list and the judges come
from other people: **the protocol decoders of sigrok** (libsigrokdecode 0.5.3), each written from a
specification or from real captures. 60 of them look at pins; 51 more read the output of those.

This file is committed together with the frozen design, before the first line of firmware for any
protocol of the held-out list. The commit that contains it is the freeze. What is frozen: the
Verilog in `src/`, `docs/isa.md`, `sw/vernier/model.py`, `sw/vernier/asm.py`, and the bitstream built from
them. `frozen.sha256` has the hashes, and `run.py` complains when one of them no longer fits.

## The list

| | Decoders |
|---|---|
| Designed with (11) | can i2c jtag onewire_link ps2 rgb_led_ws281x spdif spi swd uart usb_signalling |
| Not a protocol (4) | counter guess_bitrate jitter timing |
| **Held out (45)** | ac97 am230x aud avr_pdi cec dali dcf77 dmx512 dsi em4100 em4305 flexray gpib graycode i2s iec ieee488 ir_nec ir_rc5 ir_rc6 lpc maple_bus mcs48 mdio microwire miller morse ook parallel pwm qi rc_encode sda2506 sdcard_sd seven_segment signature st7735 stepper_motor swim t55xx tdm_audio tlc5620 usb_power_delivery wiegand z80 |

Two of the 45 were not quite unknown to us. The four-bit mode `x4` was added with quad SPI, LPC and
character displays in mind, so `lpc` and `parallel` had a hand in the design. And a DALI transmitter
existed for the first revision of the chip. They stay in the list and are marked in the results.

Decoders that are stacked on others (LIN, MIDI, Modbus, EEPROMs, clocks, displays...) are run as well
where they fit, and counted apart.

## What counts

1. **Firmware only.** Nothing that is frozen changes. If the assembler or the manual turns out to be
   wrong, that is written down with the results.
2. One chip: two engines, 256 instructions each, the pads it has. Several programs may share the
   work, but host software may not take part in anything that is timed.
3. The host hands over the bytes of the message, not a picture of the wire: line code, framing,
   checksums and timing are the firmware's work. Where the host has to help, the results say so.
4. The data is random. It comes from a generator seeded with the hash of the freeze commit. Where a
   decoder only understands certain messages, their fields are random.
5. The judge reads the pads, not the chip: sigrok gets a record of the wires and must report exactly
   what was sent, nothing missing and nothing extra. A decoder that needs a hint (a trigger, an
   option) gets it in the script, for everybody to see.
6. The same script runs twice, on the RTL in Verilator and on the FPGA. Both must pass, and no engine
   may have missed a deadline.
7. Where a receiver makes sense, the other engine receives too. That is a second result, with our own
   judge, and is counted apart.
8. Every protocol of the list gets a line in the results: number of instructions, what was sent, what
   happened. **What does not work stays in the list**, with the reason.

## Protocols nobody chose

sigrok's list has one weakness: we know these protocols, and so did the people who shaped this kind of
chip. [`fpga/blind/blind.py`](../fpga/blind/blind.py) draws protocols at random instead: line code,
bit rate, framing, polynomial, scrambler, stuffing, polarity. It prints a specification, and judges
firmware on the FPGA with an encoder of its own; `blind_rx.py` does the same for receivers, with
damaged frames and a sender whose clock is off. Three were done on the first revision of the chip
(seeds 1 to 3). Three more follow, with the seeds `<hash>-1` to `<hash>-3`, where `<hash>` stands for
the first 12 digits of the freeze commit, so that nobody could have known them while designing.
Whatever comes out is implemented, transmitter and receiver, and every run is kept in `log.txt`.

## What we expect

Before trying: pins are the tightest resource. Each engine drives seven, so buses with 8 data lines
need both engines in step (gpib, ieee488, mcs48, parallel, z80), and a Z80 cannot have its 16 address
lines; its decoder does not ask for them. Of the rest we worry most about `dsi`, `usb_power_delivery` (4b5b and a
CRC-32 whose bits go out in an unusual order), `flexray` (two CRCs in one frame) and `aud` (a fast parallel bus).
