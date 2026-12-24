<!---
This file is the project's page in the Tiny Tapeout datasheet.
-->

## How it works

Vernier is a chip that speaks whatever serial protocol you program into it. It has two small engines, and a
protocol is a program of a few dozen instructions for one of them or both. UART, SPI, I2C, JTAG, SWD, 1-Wire,
PS/2, WS2812, CAN, S/PDIF, a USB 1.1 device and 10BASE-T Ethernet were in mind when it was designed. Programs
for 45 more, from HDMI CEC to USB Power Delivery, were written after the design was finished.

Its programs do not count cycles. They say *when* a pin changes: `at +520.83 o0=1` waits until 520.83 clocks after
the last deadline, then acts. Deadlines are kept in 1/64ths of a clock. Output `o0` of each engine leaves through
a delay line that puts the edge at that fraction of the cycle, about 0.4 ns from one step to the next. Input
`i0` enters through a second line that gives every edge a time stamp just as fine. The chip measures both
lines against its own clock.

Each engine has 512 words of memory for program and data (256 of them can be program) and a queue of four words
to the host and back. Its datapath does what has to be done to every bit: bit order, NRZI, bit stuffing, CRC,
Manchester code, one or four bits at a time.

Every engine has four outputs and four inputs, and registers say which pads they are. Any output can go to any
of the `uio` pads or to `uo[0]` to `uo[5]`, push-pull or open drain, or to one of four nets inside the chip that
the other engine can read. For four-bit buses each engine has three more data lines.

The manual of the instruction set is `docs/isa.md` in the project's repository, and `docs/architecture.md`
explains the hardware.

## How to test

The host is an SPI controller, mode 0, up to 10 MHz at a clock of 60 MHz. On the demo board this is the
microcontroller.

| Pin | Signal |
|---|---|
| `ui[5]`, `ui[6]`, `ui[7]` | SCK, CS_N, MOSI |
| `uo[7]` | MISO |
| `uo[6]` | high while an engine has words for the host |

A transfer is one bit for write (1) or read (0), 15 bits of address, for a read 16 clocks to wait, then 32-bit
words, most significant bit first.

**On the demo board**, `sw/demoboard/vernier_board.py` does all of the following in MicroPython. What it does, step by
step:

**Is it alive?** Read address 0. It returns `0x56524E32`, "VRN2" in ASCII.

**First protocol, no wires needed.** Let engine 0 send with 115,200 baud on `uio[0]`, and engine 1 receive from
the same pad. `sw/vernier/host.py` does the transfers. It wants an object `link` with one coroutine,
`xfer(bytes) -> bytes`, that makes one SPI transfer.

    from vernier.asm import assemble
    from vernier.host import Vernier

    def program(name, **settings):
        return assemble(open(f"fw/{name}.vs").read(), **settings)

    async def hello(link):
        v = Vernier(link)
        await v.load(0, program("uart_tx", BIT=60e6 / 115200))
        await v.load(1, program("uart_rx", BIT=60e6 / 115200,
                            pins={"uio1": "uio0"}))
        await v.start(0, 1)
        await v.send(0, *b"Hi!")
        print(bytes(await v.recv(1, 3)))

It prints `b'Hi!'`. A serial adapter on `uio[0]` reads the same text.

**Use the delay lines.** `await v.calibrate(0, program("cal"))` measures the lines of engine 0. It returns the
steps per clock of each line, for rising and falling edges, and sets the engine up with them. At 60 MHz, 1.2 V
and room temperature expect 42 to 46.

## External hardware

None for the test above. Otherwise, whatever speaks the protocol. Open-drain buses (I2C, 1-Wire, PS/2, CEC)
need their pull-up resistors, CAN a transceiver, 10BASE-T a transformer and a few resistors, USB series resistors
and a 1.5 kOhm pull-up on D- (low speed) or D+ (full speed).
