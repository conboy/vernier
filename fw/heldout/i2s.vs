; I2S, controller and transmitter: 48 kHz, 16 bits a channel, SCK 1.536 MHz.
; Samples (left in [31:16], right in [15:0]) wait from byte address 1024 on; queue their number.
.def RATE = 48000
.pin o0 = uio2                       ; SD
.pin o1 = uio0                       ; SCK
.pin o2 = uio1                       ; WS, low for left; it changes one clock before the first bit
    ldi p0, 60e6 / RATE / 64
    at now o1=0 o2=1
    at +2 oe0=1 oe1=1 oe2=1
next:
    ctl w32 msb
    pull block
    mov y, osr
    ldi x, 1024
    ctl w32 msb feed
    pull block
    ctl w32 msb feed autopull fineout
    ldi c, 14
    sync
    at +20 o1=0 o2=0
    at +p0 o1=1
left:                                ; the last right bit, then 15 left ones
    at +p0 o1=0 o2=0 out
    at +p0 o1=1 loop left
    ldi c, 15
right:
    at +p0 o1=0 o2=1 out
    at +p0 o1=1 loop right
    ldi c, 15
    jmp !txe left
    at +p0 o1=0 o2=0 out             ; the very last bit
    at +p0 o1=1
    at +p0 o1=0
    jmp next
