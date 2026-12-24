; PT2262 remote control encoder. Queue {frames[31:24], twelve trits of two bits, A0 in [23:22]}:
; 00 for 0, 11 for 1, 01 for an open pin.
.def UNIT = 350 * 60                 ; four oscillator periods
.pin o0 = net0                       ; the code word leaves here unseen
.pin o1 = uio0
    ldi p0, UNIT
    ldi p1, 3 * UNIT
    ldi p2, 31 * UNIT / 11           ; the pause of the sync bit, in eleven pieces
    ctl w32 msb
    at now o1=0
    at +4 oe1=1
next:
    pull block sync
    mov y, osr                       ; the trits
    ldi c, 23
count:
    shr osr
    at now loop count
    mov x, osr
frame:
    mov osr, y
    shl osr
    shl osr
    shl osr
    shl osr
    shl osr
    shl osr
    shl osr
    shl osr
    ldi c, 23
    at +60 o1=1
bit:
    jmp ob one
    at +p0 o1=0                      ; short, long
    at +p1 o1=1 out loop bit
    jmp sync
one:
    at +p1 o1=0                      ; long, short
    at +p0 o1=1 out loop bit
sync:                                ; its pulse has begun already
    at +p0 o1=0
    ldi c, 10
pause:
    at +p2 loop pause
    sub x, 1
    jmp !xz frame
    jmp next
