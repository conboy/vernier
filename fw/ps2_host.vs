; PS/2 host, receiving: samples DATA on each falling clock edge and pushes the
; 11 bits of a frame left-aligned in 16 bits. A frame that stalls is dropped.
.def US = 60
.pin i0 = uio4               ; DATA
.pin i1 = uio5               ; CLK
    ctl w16 lsb
    ldi p0, 1000 * US
next:
    ldi c, 10
    ldi isr, 0
    wait i1 fall stamp
    jmp take
bit:
    wait i1 fall stamp else +p0 next
take:
    at +8 in loop bit
    push isr
    jmp next
