; A rotary encoder with four tracks in Gray code. Queue how many positions to turn (negative: backwards).
.def STEP = 6000                     ; clocks from one position to the next
.pin o0 = uio0
.pin b1 = uio1
.pin b2 = uio2
.pin b3 = uio3
    ldi p0, STEP
    ctl w8 lsb x4
    ldi y, 0                         ; position
    ldi osr, 0
    at now out
    at +2 oe0=1
next:
    pull block
    mov x, osr
    sync
turn:
    jmp xz next
    jmp xn back
    sub x, 1
    add y, 1
    jmp show
back:
    add x, 1
    sub y, 1
show:
    mov isr, y                       ; four tracks repeat after 16 positions
    and isr, 15
    mov osr, isr
    shr osr
    xor osr, isr
    at +p0 out
    jmp turn
