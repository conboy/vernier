; UART receiver, 8N1. Pushes one byte per word; a frame with a bad stop bit is dropped.
; Every sample is placed from the timestamp of the start edge, so nothing
; accumulates over the frame even when BIT is not a whole number of clocks.
; BIT must be at least 16 (3.75 Mbit/s at 60 MHz).  The program learns of the start edge 7 to 8
; cycles after it happened, depending on where in a clock cycle it fell; with less than half a
; bit to spare after that, the first sample can be a cycle late (and `late` says so).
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
