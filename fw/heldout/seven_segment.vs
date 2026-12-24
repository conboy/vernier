; A seven-segment digit with its decimal point, driven by two engines: this program runs on both, each with half of
; the segments and its half of the font (32 words from byte address 1024 on; the second half has the point lit).
; Queue four characters, first one in [7:0], in engine 0; it passes them on. All eight lines change in the same cycle.
.def FIRST = 1                       ; 1 in engine 0
.def SHOW = 6000
.if FIRST
.pin o0 = uio0                       ; a b c d
.pin b1 = uio1
.pin b2 = uio2
.pin b3 = uio3
.else
.pin o0 = uio4                       ; e f g point
.pin b1 = uio5
.pin b2 = uio6
.pin b3 = uio7
.endif
    ldi p0, SHOW
    ctl w8 lsb x4
    ldi osr, 0
    at now out
    at +2 oe0=1
next:
    flag -f0
    pull block
    mov isr, osr
.if FIRST
    push isr peer
    sync
    at +60                           ; the other one is waiting by now
    flag +f0
.endif
    wait f0 high stamp               ; both see it in the same cycle
    ldi c, 3
digit:
    mov x, isr
    and x, 31
    shl x
    shl x
    add x, 1024
    shr isr
    shr isr
    shr isr
    shr isr
    shr isr
    shr isr
    shr isr
    shr isr
    ld
    at +p0 out loop digit
    jmp next
