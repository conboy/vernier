; A DSI dimmer: pushes every light level it hears.
.def TE = 50000                      ; half a bit
.pin i0 = uio0
    ldi p0, TE
    ctl w8 msb autopush
next:
    wait i0 fall stamp               ; the middle of the start bit
    at +p0/2
    ldi c, 7
bit:
    at +p0
    at +p0 in loop bit
    jmp next
