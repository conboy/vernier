; TLC5620, four 8-bit DACs, 1 MHz. Queue dac << 10 | range << 9 | value << 1 | update;
; `update` lets all four outputs change together.
.def HALF = 30
.pin o0 = uio1                       ; DATA
.pin o1 = uio0                       ; CLK: the chip takes a bit on its falling edge
.pin o2 = uio2                       ; LOAD
.pin o3 = uio3                       ; LDAC
    ctl w16 msb
    ldi p0, HALF
    at now o1=0 o2=1 o3=1
    at +2 oe0=1 oe1=1 oe2=1 oe3=1
next:
    pull block
    shl osr
    shl osr
    shl osr
    shl osr
    ldi c, 10
    sync
    at +10
bit:
    at +p0 o1=1 out
    at +p0 o1=0 loop bit
    at +p0 o2=0
    at +p0 o2=1
    jmp !ob next
    at +p0 o3=0
    at +p0 o3=1
    jmp next
