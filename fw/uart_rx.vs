; UART receiver, 8N1. Pushes one byte per word; a frame with a bad stop bit is dropped.
; Every sample is placed from the timestamp of the start edge, so nothing
; accumulates over the frame even when BIT is not a whole number of clocks.
.def BIT = 520.8333
.pin i0 = uio1
    ctl w8 lsb finein
    ldi p0, BIT
idle:
    wait i0 fall stamp
    at +p0/2 in              ; still low in the middle of the start bit?
    jmp last idle
    ldi c, 7
bit:
    at +p0 in loop bit
    at +p0
    jmp !i0 break
    push isr
    jmp idle
break:
    wait i0 high
    jmp idle
