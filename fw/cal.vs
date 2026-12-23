; Calibration: the output line feeds the input line through an internal net.
; Each queued word t places one edge (falling, then rising, ...) t/64 cycles
; after a whole cycle, and pushes the edge's exact deadline: the TIME register moves
; on by itself when the host takes more than a millisecond to read it.
; Used by Vernier.calibrate().
.def VIA = 0                 ; 0: internal net, 1: out through pad uio0 and back
.if VIA
.pin o0 = uio0
.pin i0 = uio0
.else
.pin o0 = net0
.pin i0 = net0
.endif
    ctl fineout finein
    at now oe0=1
loop:
    pull block
    sync +16
    add t, osr
    at +0 o0=0
    push t
    pull block
    sync +16
    add t, osr
    at +0 o0=1
    push t
    jmp loop
