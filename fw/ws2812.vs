; WS2812 / NeoPixel string. Queue one word per pixel, GRB left-aligned (bits 31:8).
; The queue running empty latches the string.
.def CLK_HZ = 60e6
.def NS = CLK_HZ / 1e9
.pin o0 = uio6
    ctl w32 msb fineout
    ldi p1, 400 * NS         ; high for at least this long
    ldi p2, 400 * NS         ; then the data bit
    ldi p3, 450 * NS         ; then low
    at now o0=0
    at +4 oe0=1
start:
    pull block sync
pixel:
    ldi c, 23
bit:
    at +p3 o0=1
    at +p1 out
    at +p2 o0=0 loop bit
    jmp txe latch
    pull
    jmp pixel
latch:
    ldi p0, 60000 * NS       ; 300 us low
    ldi c, 4
hold:
    at +p0 loop hold
    jmp start
