; DALI lighting bus, the controller: 1200 bit/s, Manchester code.
; Queue address << 8 | command. Pushes the answer, or 256 if none begins within 22 half bits.
.def TE = 25000                      ; half a bit
.pin o0 = uio0 od
.pin i0 = uio0
    ldi p0, TE
    ldi p1, 2 * TE
    ctl w16 msb
    at now o0=1
    at +2 oe0=1
next:
    pull block
    ldi c, 15
    sync
    at +p0 o0=0                      ; start bit, a 1: low, then high
    at +p0 o0=1
bit:
    at +p0 outn
    at +p0 out loop bit
    at +p0 o0=1
    ldi c, 12                        ; the stop bits and the time for an answer
quiet:
    wait i0 fall stamp else +p1 still
    at +p0/2
    at +p0
    ldi isr, 0
    ldi c, 7
answer:
    at +p1 in loop answer            ; in the second halves
    push isr
    ldi c, 13
settle:
    at +p1 loop settle
    jmp next
still:
    at +4 loop quiet
    ldi isr, 256
    push isr
    jmp next
