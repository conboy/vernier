; TDM audio, eight channels of 16 bits at 48 kHz: BCLK 6.144 MHz. FSYNC is high in the last bit of a frame.
; Samples wait from byte address 1024 on, channel 1 in [31:16], channel 2 in [15:0] and so on; queue the number of words.
.pin o0 = uio2                       ; data
.pin o1 = uio0                       ; BCLK
.pin o2 = uio1                       ; FSYNC
    ldi p0, 312 / 64                 ; a bit is 625 / 64 clocks
    ldi p1, 313 / 64
    at now o1=0 o2=0
    at +2 oe0=1 oe1=1 oe2=1
    pull block
    mov y, osr
    ldi x, 1024
    ctl w32 msb feed
    pull block
    ctl w32 msb feed autopull fineout
    ldi c, 127
    sync
    at +20 o1=0 o2=1
    at +p1 o1=1 loop bit
bit:
    at +p0 o1=0 o2=0 out
    at +p1 o1=1 loop bit
    at +p0 o1=0 o2=1 out
    ldi c, 127
    at +p1 o1=1 loop bit
