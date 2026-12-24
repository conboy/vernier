; PS/2 host, receiving: samples DATA on each falling clock edge and pushes the
; 11 bits of a frame left-aligned in 16 bits. A frame that stalls is dropped.
; After each frame it holds the clock low for 100 us, as a PC does while it deals with the byte.
.def US = 60
.pin i0 = uio4               ; DATA
.pin i1 = uio5               ; CLK
.pin o0 = uio5 od
    ctl w16 lsb
    ldi p0, 1000 * US
    ldi p1, 100 * US
    at now oe0=1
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
    wait i1 high
    sync +p1/4
    at +0 o0=0
    at +p1 o0=1
    jmp next
