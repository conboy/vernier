; SPI controller, modes 0-3, MSB first, full duplex.
; Queue words {last, byte[7:0]}: `last` raises chip select after the byte.
; Pushes the byte received for each byte sent.
.def CPOL = 0
.def CPHA = 0
.def HALF = 6                ; half an SCK period, in clock cycles
.pin o0 = uio0               ; MOSI
.pin o1 = uio1               ; SCK
.pin o2 = uio2               ; CS_N
.pin i0 = uio3               ; MISO
    ctl w8 msb autopush
    ldi p0, HALF
    at now o1={CPOL} o2=1
    at now oe0=1 oe1=1 oe2=1
frame:
    pull block sync
    at +6 o2=0               ; select
byte:                        ; the clock rests between bytes while the next one is set up
    mov x, osr
    and x, 256
    ldi c, 6
    sync
.if CPHA == 0
    at +p0 out
bit:
    at +p0 o1={1-CPOL}
    at +p0 o1={CPOL} out in loop bit   ; `in` reads the wire just before this edge
    at +p0 o1={1-CPOL}
    at +p0 o1={CPOL} in
.else
    at +p0 o1={1-CPOL} out
bit:
    at +p0 o1={CPOL}
    at +p0 o1={1-CPOL} out in loop bit
    at +p0 o1={CPOL}
    at +p0 in
.endif
    jmp !xz last_byte
    pull block
    jmp byte
last_byte:
    at +p0+2 o2=1
    at +p0
    jmp frame
