; DSI, the lighting bus before DALI, the controller: 1200 half bits per second, Manchester code (a 1 rises in the
; middle of its bit), a start bit 0, eight bits, four stop bits.
; Queue the light level, 0 to 255.
.def TE = 50000                      ; half a bit
.pin o0 = uio0 od
    ldi p0, TE
    ctl w8 msb
    at now o0=1
    at +2 oe0=1
next:
    pull block
    ldi c, 7
    sync
    at +p0                           ; start bit, a 0: high like the line before it, then low
    at +p0 o0=0
bit:
    at +p0 outn
    at +p0 out loop bit
    ldi c, 8
stop:
    at +p0 o0=1 loop stop
    jmp next
