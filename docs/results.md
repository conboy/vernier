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
   engine may have missed a deadline. In the FPGA, the chip's pads are nets, and a logic analyser beside the chip
   records them.

The same script drives the RTL in Verilator and the FPGA.

<!-- score -->
| | Simulation of the RTL | FPGA |
|---|---|---|
| Held-out protocols | **45 of 45** | **45 of 45** |
| Protocols it was designed with | 11 of 11 | 11 of 11 |
<!-- /score -->

<!-- size -->
The largest program of each held-out protocol has between 14 and 177 instructions, half of them at most 45; an engine holds 256. For 20 of the 45 the other engine plays the other end, and the script checks what arrived there as well.
<!-- /size -->

What ran:

<!-- stamp -->
| | Simulation | Board |
|---|---|---|
| Chip | RTL in Verilator | FPGA |
| Run at | 2026-12-25 00:07 UTC | 2026-12-25 00:03 UTC |
| Commit | `cadfbef158ea` | `a4140bebc3e0` |
| Changed since the freeze | nothing | nothing |
| Bitstream, SHA-256 | – | `60cfb0e812ff1192…` |
| Seed of the random data | `c00425979cdf…` | `c00425979cdf…` |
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
* **Other random data found a gap in the firmware of `usb`.** One packet in 128 ends in six ones. USB wants
  a stuff bit even there, before the end of packet, and our host and device left it out. The test now has
  such a packet in each direction, every time.
* **It also found six more errors in the scripts**: values that the decoder or the protocol does not allow
  (`em4305`, `swim`, `can`), a decoder's habit described wrongly (`ir_rc6`), a full analyser once more
  (`avr_pdi`), and seven ones in the place of a CRC, which are the right CRC once in 128 (`sdcard_sd`).
* **The frozen manual has five errors** ([below](#errors-in-the-frozen-manual)). We found four of them while
  writing the firmware, the fifth with that USB packet. No bug of the design or the assembler came up.

Nothing that is frozen was changed. After these repairs we ran all 56 protocols a hundred times more in simulation,
with other random data each time. In 90 runs all 56 passed. In the other ten the host paused for up to 400 µs between
words: `ws2812` failed in six of them, and nothing else did ([log](../results/protocols/other_data.txt)).

## One of them, from start to end

DMX512 is the bus of stage lights. A packet is a break of at least 92 µs, a mark of at least 12 µs and up to 513
slots at 250 kbit/s, each a start bit, eight data bits and two stop bits. This is the whole program
([`fw/heldout/dmx512.vs`](../fw/heldout/dmx512.vs)):

```
; DMX512-A transmitter: 250 kbit/s, 8 data bits, 2 stop bits, 1 us of mark between slots.
; Slots, start code first, as bytes in this engine's memory from byte address 1024 on.
; Queue the number of slots to send a packet: break, mark, slots.
.def BIT = 240
.pin o0 = uio0
    ctl w32 lsb
    ldi p0, BIT
    ldi p1, 25 * BIT         ; 100 us of break (at least 92)
    ldi p2, 3 * BIT          ; and 16 us of mark (at least 12), with the bit time before a slot
    at now oe0=1
next:
    pull block
    mov c, osr
    sub c, 1
    mov y, osr               ; four slots per word
    add y, 3
    shr y
    shr y
    ldi x, 1024
    ctl w32 lsb feed
    pull block
    ctl w32 lsb feed autopull
    sync
    at +4 o0=0
    at +p1 o0=1
    at +p2
slot:
    at +p0 o0=0
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 o0=1
    at +p0
    at +p0/4 loop slot
    ctl w32 lsb
    jmp next
```

`feed` and `autopull` fetch the slots from memory; the program only says when each bit goes out. And this is the
whole test ([`proto/heldout.py`](../proto/heldout.py)). `want` is what sigrok's decoder must say, in its own words,
about 513 slots of random data:

```python
@protocol
async def dmx512(b):
    """DMX512-A: a full universe of 512 channels, 250 kbit/s"""
    d = [0] + b.bytes(512)
    await b.load(0, "heldout/dmx512")
    await b.v.data(0, 256, *pack(d))
    await b.start(0)
    await b.record()
    await b.send(0, len(d))
    await b.wait(24.5e-3)
    want = ["Break"]
    for i, x in enumerate(d):
        want += [f"Channel {i}" if i else "Start code", f"{x} / 0x{x:x}"]
    await b.reads("dmx512:dmx=uio0", show="dmx512=break:startcode:channel:data:error", want=want, unit=100, trigger="uio0")
```

## The 45 held-out protocols

![A piece of the recorded waveform of each of the 45 held-out protocols](img/gallery.svg)

* "Instructions" counts one engine + the other.
* † marks the three that were not quite unknown before the freeze: the four-bit mode was added with LPC and
  parallel displays in mind, and a DALI transmitter existed for the first revision of the chip.
* ‡N: this protocol takes seconds, so in simulation the time constants of its firmware are divided by N. On the
  FPGA everything runs in real time.

<!-- held -->
| Protocol, and what is on the wires | Instructions | Items sigrok read | Simulation | FPGA | The other engine, checked too |
|---|---|---|---|---|---|
| `ac97`<br>AC'97 at 12.288 MHz: 20 frames of register accesses and samples each way, the codec on the other engine | 90 + 90 | 320 | pass | pass |  |
| `am230x`<br>AM2302/DHT22 humidity sensor, both ends of the wire | 45 + 41 | 22 | pass | pass | host: reads humidity and temperature, checksum checked |
| `aud`<br>AUD trace port at 7.5 MHz: 60 branch addresses, compressed to the digits that changed | 21 + 35 | 60 | pass | pass |  |
| `avr_pdi`<br>AVR PDI at 2.5 MHz: control registers, key, direct, pointer and block accesses, with a device on the other engine | 76 + 177 | 38 | pass | pass | XMEGA device: memory, pointer, key, repeat |
| `cec`<br>HDMI CEC: two complete nodes, a television and a player | 84 + 84 | 5 | pass ‡20 | pass | a second complete node: receives and acknowledges |
| `dali` †<br>DALI lighting: a controller and a lamp | 28 + 45 | 17 | pass ‡10 | pass | lamp: takes levels, answers queries |
| `dcf77`<br>DCF77: one minute of the time signal | 48 | 17 | pass ‡2000 | pass |  |
| `dmx512`<br>DMX512-A: a full universe of 512 channels, 250 kbit/s | 34 | 1,027 | pass | pass |  |
| `dsi`<br>DSI lighting: ten light levels, a dimmer on the other engine | 14 + 8 | 30 | pass ‡10 | pass | dimmer: receives the levels |
| `em4100`<br>EM4100 RFID tag, 125 kHz, Manchester | 57 | 7 | pass ‡20 | pass |  |
| `em4305`<br>EM4305 RFID tags: the writer | 79 | 42 | pass ‡5 | pass |  |
| `flexray`<br>FlexRay at 10 Mbit/s: frames of 0 to 254 bytes with both CRCs, and a receiver on the other engine | 105 + 62 | 368 | pass | pass | receiver: both CRCs checked |
| `gpib`<br>IEEE-488 with its three-wire handshake: commands under ATN, 40 bytes of data with EOI | 38 + 27 | 88 | pass | pass |  |
| `graycode`<br>Gray code: a rotary encoder with four tracks, and its reader | 23 + 25 | 123 | pass | pass | reader: keeps count |
| `i2s`<br>I2S audio, controller and receiver, 48 kHz stereo | 25 + 9 | 96 | pass | pass | receiver: stores the samples |
| `iec`<br>Commodore serial bus: opens a file on drive 8, a device listens on the other engine | 45 + 34 | 22 | pass | pass | listener: receives every byte with EOI |
| `ieee488`<br>The other decoder for both buses: IEEE-488 in parallel (gpib.vs), then Commodore's serial kind (iec.vs) | 38 + 27, 45 + 34 | 55 | pass | pass | the same listener |
| `ir_nec`<br>NEC infrared remote with its 38 kHz carrier, and repeat codes | 59 | 7 | pass ‡20 | pass |  |
| `ir_rc5`<br>RC-5 infrared remote: two keys, extended commands | 22 | 20 | pass ‡100 | pass |  |
| `ir_rc6`<br>RC-6 infrared remote, mode 0: two keys | 35 | 40 | pass ‡100 | pass |  |
| `lpc` †<br>LPC at 5 MHz: I/O and memory reads, the device on the other engine (writes checked in its memory) | 69 + 37 | 108 | pass | pass | device: stores writes, answers reads |
| `maple_bus`<br>Maple Bus (Dreamcast), 2 Mbit/s: a console port asks, a controller on the other engine answers | 65 + 80 | 273 | pass | pass | controller: answers requests |
| `mcs48`<br>MCS-48 external program memory: 100 code bytes fetched across a page boundary, both ends of the bus | 44 + 52 | 100 | pass | pass |  |
| `mdio`<br>MDIO, clause 22: a station, and a PHY with 32 registers | 46 + 40 | 12 | pass | pass | PHY with 32 registers |
| `microwire`<br>Microwire: a controller, and a 93C66 EEPROM | 44 + 57 | 315 | pass | pass | 93C66 EEPROM: write, erase, read back |
| `miller`<br>ISO 14443 A, reader to card: modified Miller code at 106 kbit/s | 58 | 3 | pass | pass |  |
| `morse`<br>Morse code: letters and digits, 20 words per minute | 28 | 18 | pass ‡1000 | pass |  |
| `ook`<br>On-off keying: an Oregon Scientific v3 weather sensor | 48 | 118 | pass ‡20 | pass |  |
| `parallel` †<br>Eight parallel data lines and a clock from two engines, 10 MByte/s: 1,024 bytes | 26 + 20 | 1,027 | pass | pass |  |
| `pwm`<br>PWM: random periods and duty cycles, edges to 1/64 clock | 22 | 66 | pass | pass |  |
| `qi`<br>Qi wireless charging: what the phone tells the charger | 44 | 40 | pass ‡20 | pass |  |
| `rc_encode`<br>PT2262 remote control encoder: twelve random trits, three frames | 35 | 78 | pass ‡8 | pass |  |
| `sda2506`<br>SDA 2506: a controller, and the EEPROM itself | 36 + 32 | 31 | pass | pass | the EEPROM: write, read back |
| `sdcard_sd`<br>SD card, command line: identification at 400 kHz, then 5 MHz, with a card on the other engine | 80 + 94 | 2,328 | pass | pass | the card: answers with registers and status |
| `seven_segment`<br>Seven-segment display: eight lines from two engines, changing in the same cycle | 30 + 26 | 40 | pass | pass |  |
| `signature`<br>Signature analysis: a circuit under test, and the analyser | 21 + 30 | 3 | pass | pass | the signature analyser itself |
| `st7735`<br>ST7735 display: start-up and a window of pixels, 15 MHz | 33 | 267 | pass | pass |  |
| `stepper_motor`<br>Stepper motor: step and direction with speed ramps | 32 | 378 | pass | pass |  |
| `swim`<br>SWIM: an STM8 programmer and its target | 96 + 83 | 60 | pass | pass | STM8 target: write, read back |
| `t55xx`<br>T55xx RFID tags: the writer | 51 | 13 | pass ‡10 | pass |  |
| `tdm_audio`<br>TDM audio: eight channels, 48 kHz | 19 | 240 | pass | pass |  |
| `tlc5620`<br>TLC5620: four digital-to-analogue converters | 20 | 51 | pass | pass |  |
| `usb_power_delivery`<br>USB PD: a source and a sink negotiate a contract; every message is answered with GoodCRC by the other engine | 139 + 139 | 98 | pass | pass | the other port: receives, answers with GoodCRC |
| `wiegand`<br>Wiegand: a card reader and the panel | 42 + 11 | 4 | pass ‡20 | pass | panel: receives the card number |
| `z80`<br>Z80 bus at 1.774 MHz: 60 instructions, all five kinds of bus cycle, both ends of the bus | 63 + 59 | 279 | pass | pass |  |
<!-- /held -->

`ieee488` is sigrok's second decoder for the buses of `gpib` and `iec`; it uses their firmware.

## The 11 protocols it was designed with

<!-- designed -->
| Protocol, and what is on the wires | Instructions | Items sigrok read | Simulation | FPGA | The other engine, checked too |
|---|---|---|---|---|---|
| `uart`<br>UART 8N1, 115200 baud | 10 + 13 | 24 | pass | pass | receives the bytes |
| `spi`<br>SPI, all four modes, full duplex | 21 + 20 | 40 | pass | pass | target: full duplex in modes 0 and 3 |
| `i2c`<br>I2C, 400 kHz: controller against an EEPROM target, read by sigrok's EEPROM decoder | 52 + 28 | 12 | pass | pass | EEPROM: stores and returns the bytes |
| `ps2`<br>PS/2, 12.5 kHz: keyboard to host | 15 + 16 | 4 | pass | pass | host: receives the keys |
| `jtag`<br>JTAG, 5 MHz: reset, then random scans of the instruction and data registers | 20 | 4 | pass | pass |  |
| `swd`<br>SWD, 3 MHz: line reset, switch from JTAG, a read nobody answers | 68 | 4 | pass | pass |  |
| `onewire`<br>1-Wire: reset, ROM command, random bytes | 27 | 34 | pass | pass |  |
| `ws2812`<br>WS2812 pixels, 800 kbit/s | 18 | 6 | pass | pass |  |
| `spdif`<br>S/PDIF, 44.1 kHz stereo, 24 bits, from the engine's own memory | 22 | 237 | pass | pass |  |
| `can`<br>CAN 2.0A, 500 kbit/s, by one node on two engines (so nobody acknowledges) | 60 + 58 | 37 | pass | pass | receives the frames, CRC checked |
| `usb`<br>USB 1.1, full and low speed: a host asks a device for its descriptor and gives it an address | 126 + 91 + 91 | 42 | pass | pass | host: enumerates the device |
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

After that, each of the six transmitters sent 1,000 more frames on the final chip without an error, and each
receiver got 2,000: all 7,979 good ones were taken and all 4,020 damaged ones refused. (One frame was damaged so
that its CRC was right again.) [`log.txt`](../fpga/blind/log.txt) has every run, failures included. The two failures of the last three
were bugs in the firmware: one program read its own pin too soon after driving it, one receiver missed a
good frame that came right after a broken one.

What to keep in mind: the first three were drawn while the chip was still in its first revision. Their firmware
runs unchanged on the final one. The last three draws are blind, but the generator was there before the freeze,
so the family of protocols was known. The instruction set was not shaped by it: the last instructions were
added 40 minutes before the first protocol was drawn.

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
5. It says that `out` inserts stuff bits by itself. It does not say that a loop of `out` ends with the last data
   bit, so a stuff bit that is due after that one needs an `out` of its own. This is what was wrong in `usb`.

## What sigrok was asked

<details><summary>Decoders, options and hints for all 56 protocols</summary>

<!-- asked -->
| Protocol | Decoders and their options | What was compared | Hints |
|---|---|---|---|
| uart | `uart:rx=uio0:baudrate=115200` | `uart=rx-data` |  |
| spi | `spi:clk=uio1:mosi=uio0:miso=uio3:cs=uio2:cpol=0:cpha=0` | `spi=mosi-data` |  |
|  | `spi:clk=uio1:mosi=uio0:miso=uio3:cs=uio2:cpol=0:cpha=0` | `spi=miso-data` |  |
|  | `spi:clk=uio1:mosi=uio0:miso=uio3:cs=uio2:cpol=0:cpha=1` | `spi=mosi-data` |  |
|  | `spi:clk=uio1:mosi=uio0:miso=uio3:cs=uio2:cpol=1:cpha=0` | `spi=mosi-data` |  |
|  | `spi:clk=uio1:mosi=uio0:miso=uio3:cs=uio2:cpol=1:cpha=1` | `spi=mosi-data` |  |
| i2c | `i2c:scl=uio5:sda=uio4` | `i2c=data-write` |  |
|  | `i2c:scl=uio5:sda=uio4` | `i2c=data-read` |  |
|  | `i2c:scl=uio5:sda=uio4`<br>`eeprom24xx` | `eeprom24xx=page-write:seq-random-read` |  |
| ps2 | `ps2:clk=uio5:data=uio4` | `ps2=word` |  |
| jtag | `jtag:tdi=uio0:tdo=uio3:tck=uio1:tms=uio2` | `jtag=bitstring-tdi` |  |
| swd | `swd:swclk=uio5:swdio=uio4` | `swd` |  |
| onewire | `onewire_link:owr=uio7` | `onewire_link` |  |
| ws2812 | `rgb_led_ws281x:din=uio6` | `rgb_led_ws281x=rgb` |  |
| spdif | `spdif:data=uio0` | `spdif=preamble:samples:parity` | record starts at the first edge of uio0 |
| can | `can:can_rx=uio0:nominal_bitrate=500000` | `can=id:data:dlc:crc-sequence:warnings` |  |
| usb | `usb_signalling:dp=uio0:dm=uio1:signalling=full-speed`<br>`usb_packet:signalling=full-speed` | `usb_packet=sync-err:crc5-err:crc16-err:packet-setup:packet-in:packet-out:packet-sof:packet-data0:packet-data1:packet-data2:packet-ack:packet-nak:packet-stall:packet-invalid` |  |
|  | `usb_signalling:dp=uio0:dm=uio1:signalling=low-speed`<br>`usb_packet:signalling=low-speed` | `usb_packet=sync-err:crc5-err:crc16-err:packet-setup:packet-in:packet-out:packet-sof:packet-data0:packet-data1:packet-data2:packet-ack:packet-nak:packet-stall:packet-invalid` |  |
| ac97 | `ac97:sync=uio0:clk=uio1:out=uio2:in=uio3` | `ac97=slot-out-tag:slot-out-cmd-addr:slot-out-cmd-data:slot-out-03:slot-out-04` |  |
|  | `ac97:sync=uio0:clk=uio1:out=uio2:in=uio3` | `ac97=slot-in-tag:slot-in-sts-addr:slot-in-sts-data:slot-in-03:slot-in-04` |  |
|  | `ac97:sync=uio0:clk=uio1:out=uio2:in=uio3` | `ac97=warning:error` |  |
| am230x | `am230x:sda=uio0` | `am230x=start:response:byte:humidity:temperature:checksum:end` |  |
| aud | `aud:audck=uo0:naudsync=uo1:audata0=uio0:audata1=uio1:audata2=uio2:audata3=uio3` | `aud` |  |
| avr_pdi | `avr_pdi:reset=uio1:data=uio0` | `avr_pdi=cmd-data:parity-err:stop-err:break` |  |
| cec | `cec:cec=uio0` | `cec=sections:warnings` |  |
| dali | `dali:dali=uio0` | `dali=address:command:reply` |  |
| dcf77 | `dcf77:data=uio0` | `dcf77=start-of-minute:special-bits:call-bit:summer-time:cest:cet:leap-second:start-of-time:minute:minute-parity:hour:hour-parity:day:day-of-week:month:year:date-parity:unknown-bits:warnings` |  |
| dmx512 | `dmx512:dmx=uio0` | `dmx512=break:startcode:channel:data:error` | record starts at the first edge of uio0 |
| dsi | `dsi:dsi=uio0:polarity=active-low` | `dsi=raw:level` |  |
| em4100 | `em4100:data=uio0` | `em4100=header:tag:rowparity-err:colparity-err` |  |
| em4305 | `em4305:data=uio0` | `em4305=opcode:address` |  |
| flexray | `flexray:channel=uio0` | `flexray=tss:fss:reserved-bit:ppi:null-frame:sync-frame:startup-frame:id:length:header-crc:cycle:data-byte:frame-crc:cid-delimiter:warnings:cid:dts:cas` |  |
| gpib | `gpib:dio1=uio0:dio2=uio1:dio3=uio2:dio4=uio3:dio5=uio4:dio6=uio5:dio7=uio6:dio8=uio7:dav=uo0:eoi=uo1:atn=uo2:nrfd=uo3:ndac=uo4:ren=uo5:srq=uo5:ifc=uo5` | `gpib=gpib` |  |
|  | `gpib:dio1=uio0:dio2=uio1:dio3=uio2:dio4=uio3:dio5=uio4:dio6=uio5:dio7=uio6:dio8=uio7:dav=uo0:eoi=uo1:atn=uo2:nrfd=uo3:ndac=uo4:ren=uo5:srq=uo5:ifc=uo5` | `gpib=eoi` |  |
| graycode | `graycode:d0=uio0:d1=uio1:d2=uio2:d3=uio3` | `graycode=count` |  |
| i2s | `i2s:sck=uio0:ws=uio1:sd=uio2` | `i2s=left:right:warnings` |  |
| iec | `iec:data=uio0:clk=uio1:atn=uio2` | `iec=gpib` |  |
|  | `iec:data=uio0:clk=uio1:atn=uio2` | `iec=eoi` |  |
| ieee488 | `ieee488:dio1=uio0:dio2=uio1:dio3=uio2:dio4=uio3:dio5=uio4:dio6=uio5:dio7=uio6:dio8=uio7:dav=uo0:eoi=uo1:atn=uo2:nrfd=uo3:ndac=uo4` | `ieee488=raw` |  |
|  | `ieee488:dio1=uio0:dio2=uio1:dio3=uio2:dio4=uio3:dio5=uio4:dio6=uio5:dio7=uio6:dio8=uio7:dav=uo0:eoi=uo1:atn=uo2:nrfd=uo3:ndac=uo4` | `ieee488=cmd:laddr:taddr:saddr:text:eoi:warn` |  |
|  | `ieee488:dio1=uio0:clk=uio1:atn=uio2:iec_periph=yes` | `ieee488=raw` |  |
|  | `ieee488:dio1=uio0:clk=uio1:atn=uio2:iec_periph=yes` | `ieee488=cmd:laddr:text:eoi:periph:warn` |  |
| ir_nec | `ir_nec:ir=uio0:polarity=active-high:cd_freq=38000` | `ir_nec=leader-code:addr:addr-inv:cmd:cmd-inv:repeat-code:warnings` |  |
| ir_rc5 | `ir_rc5:ir=uio0:protocol=extended` | `ir_rc5=startbit1:startbit2:togglebit-0:togglebit-1:address:command` |  |
| ir_rc6 | `ir_rc6:ir=uio0` | `ir_rc6=sync:startbit:field:togglebit:address:command` |  |
| lpc | `lpc:lclk=uo0:lframe=uo1:lad0=uio0:lad1=uio1:lad2=uio2:lad3=uio3` | `lpc` |  |
| maple_bus | `maple_bus:sdcka=uio0:sdckb=uio1` | `maple_bus=start:end:start-with-crc:occupancy:reset:size:source:dest:command:data:checksum:frame-error:checksum-error:size-error` |  |
| mcs48 | `mcs48:ale=uo0:psen=uo1:d0=uio0:d1=uio1:d2=uio2:d3=uio3:d4=uio4:d5=uio5:d6=uio6:d7=uio7:a8=uo2:a9=uo3:a10=uo4:a11=uo5` | `mcs48` |  |
| mdio | `mdio:mdc=uio0:mdio=uio1` | `mdio=decode:frame-error` |  |
| microwire | `microwire:cs=uio0:sk=uio1:si=uio2:so=uio3` | `microwire=start-bit:si-bit:status-check-ready:status-check-busy:warning` |  |
|  | `microwire:cs=uio0:sk=uio1:si=uio2:so=uio3`<br>`eeprom93xx` | `eeprom93xx` |  |
| miller | `miller:data=uio0:baudrate=105938` | `miller=bitstring` |  |
| morse | `morse:data=uio0:timeunit=0.06` | `morse=letter:word` |  |
| ook | `ook:data=uio0` | `ook=1111` |  |
|  | `ook:data=uio0`<br>`ook_oregon` | `ook_oregon` |  |
| parallel | `parallel:clk=uo0:d0=uio0:d1=uio1:d2=uio2:d3=uio3:d4=uio4:d5=uio5:d6=uio6:d7=uio7` | `parallel=items` |  |
| pwm | `pwm:data=uio0` | `pwm=duty-cycle:period` |  |
| qi | `qi:qi=uio0` | `qi=packets-data:packets-checksum-ok:packets-checksum-err` |  |
|  | `qi:qi=uio0` | `qi=bytes-data:bytes-errors` |  |
| rc_encode | `rc_encode:data=uio0` | `rc_encode=bit-0:bit-1:bit-f:bit-U:bit-sync` |  |
| sda2506 | `sda2506:clk=uio0:d=uio1:ce=uio2` | `sda2506=cmd:data:warnings` |  |
| sdcard_sd | `sdcard_sd:cmd=uio0:clk=uio1` | `sdcard_sd=field-transmission:field-cmd:field-arg:field-crc:cmd0:cmd1:cmd2:cmd3:cmd4:cmd5:cmd6:cmd7:cmd8:cmd9:cmd10:cmd11:cmd12:cmd13:cmd14:cmd15:cmd16:cmd17:cmd18:cmd19:cmd20:cmd21:cmd22:cmd23:cmd24:cmd25:cmd26:cmd27:cmd28:cmd29:cmd30:cmd31:cmd32:cmd33:cmd34:cmd35:cmd36:cmd37:cmd38:cmd39:cmd40:cmd41:cmd42:cmd43:cmd44:cmd45:cmd46:cmd47:cmd48:cmd49:cmd50:cmd51:cmd52:cmd53:cmd54:cmd55:cmd56:cmd57:cmd58:cmd59:cmd60:cmd61:cmd62:cmd63:acmd0:acmd1:acmd2:acmd3:acmd4:acmd5:acmd6:acmd7:acmd8:acmd9:acmd10:acmd11:acmd12:acmd13:acmd14:acmd15:acmd16:acmd17:acmd18:acmd19:acmd20:acmd21:acmd22:acmd23:acmd24:acmd25:acmd26:acmd27:acmd28:acmd29:acmd30:acmd31:acmd32:acmd33:acmd34:acmd35:acmd36:acmd37:acmd38:acmd39:acmd40:acmd41:acmd42:acmd43:acmd44:acmd45:acmd46:acmd47:acmd48:acmd49:acmd50:acmd51:acmd52:acmd53:acmd54:acmd55:acmd56:acmd57:acmd58:acmd59:acmd60:acmd61:acmd62:acmd63` |  |
|  | `sdcard_sd:cmd=uio0:clk=uio1` | `sdcard_sd=bits` |  |
| seven_segment | `seven_segment:a=uio0:b=uio1:c=uio2:d=uio3:e=uio4:f=uio5:g=uio6:dp=uio7` | `seven_segment` |  |
| signature | `signature:start=uio0:stop=uio1:clk=uio2:data=uio3` | `signature=sig` |  |
| st7735 | `st7735:cs=uio0:clk=uio1:mosi=uio2:dc=uio3` | `st7735=command:data` |  |
|  | `st7735:cs=uio0:clk=uio1:mosi=uio2:dc=uio3` | `st7735=description` |  |
| stepper_motor | `stepper_motor:step=uio0:dir=uio1` | `stepper_motor=position` |  |
|  | `stepper_motor:step=uio0:dir=uio1` | `stepper_motor=speed` |  |
| swim | `swim:swim=uio0` | `swim=enterseq:cmd:bytes:address:data-write:data-read:nack:cmd-unknown` | file converted to sigrok's own format first |
| t55xx | `t55xx:data=uio0` | `t55xx=opcode:lock:data:password:address` |  |
| tdm_audio | `tdm_audio:clock=uio0:frame=uio1:data=uio2` | `tdm_audio` |  |
| tlc5620 | `tlc5620:clk=uio0:data=uio1:load=uio2:ldac=uio3` | `tlc5620=dac-select:gain:value:reg-write:voltage-update:voltage-update-all:invalid-cmd` |  |
| usb_power_delivery | `usb_power_delivery:cc1=uio0` | `usb_power_delivery=sop:header:src:snk:data:crc:eop:warnings` |  |
| wiegand | `wiegand:d0=uio0:d1=uio1` | `wiegand=state` |  |
| z80 | `z80:d0=uio0:d1=uio1:d2=uio2:d3=uio3:d4=uio4:d5=uio5:d6=uio6:d7=uio7:m1=uo0:rd=uo1:wr=uo2:mreq=uo3:iorq=uo4` | `z80=instr:rop:wop:warn` |  |
|  | `z80:d0=uio0:d1=uio1:d2=uio2:d3=uio3:d4=uio4:d5=uio5:d6=uio6:d7=uio7:m1=uo0:rd=uo1:wr=uo2:mreq=uo3:iorq=uo4` | `z80=memrd` |  |
|  | `z80:d0=uio0:d1=uio1:d2=uio2:d3=uio3:d4=uio4:d5=uio5:d6=uio6:d7=uio7:m1=uo0:rd=uo1:wr=uo2:mreq=uo3:iorq=uo4` | `z80=memwr` |  |
|  | `z80:d0=uio0:d1=uio1:d2=uio2:d3=uio3:d4=uio4:d5=uio5:d6=uio6:d7=uio7:m1=uo0:rd=uo1:wr=uo2:mreq=uo3:iorq=uo4` | `z80=iord` |  |
|  | `z80:d0=uio0:d1=uio1:d2=uio2:d3=uio3:d4=uio4:d5=uio5:d6=uio6:d7=uio7:m1=uo0:rd=uo1:wr=uo2:mreq=uo3:iorq=uo4` | `z80=iowr` |  |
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

    python3 proto/try.py FILE.vs --send 0x55      # any program, yours for example: what do the pads do?
    python3 proto/run.py                          # all 56 in simulation: Verilator 5, sigrok-cli; a few minutes
    python3 proto/run.py --seed anything flexray  # other random data, one protocol
    python3 proto/run.py --board FILE.bit         # on the FPGA board, see fpga/README.md
    python3 proto/replay.py                       # no chip needed: sigrok reads the records from the FPGA

The records from the FPGA are ordinary VCD files in
[`proto/results/records/`](../proto/results/records) (compressed), with every decoder's output in
[`proto/results/board.json`](../proto/results/board.json).
