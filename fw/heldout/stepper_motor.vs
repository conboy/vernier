; Step and direction for a motor driver, with a speed ramp: the interval between steps starts at SLOW, shrinks by
; DELTA with every step down to FAST, and grows again in time for the end. Queue the steps to go; negative: backwards.
.def SLOW = 60000
.def FAST = 6000
.def DELTA = 1500
.def PULSE = 300
.pin o0 = uio0                       ; step
.pin o1 = uio1                       ; direction
    ldi p1, PULSE
    ldi p2, DELTA
    at now o0=0 o1=1
    at +2 oe0=1 oe1=1
next:
    pull block
    ldi p0, SLOW - PULSE
    ldi y, 0                         ; how many steps up the ramp
    mov x, osr
    jmp xn back
    at now o1=1
    jmp step
back:
    ldi x, 0
    sub x, osr
    at now o1=0
step:                                ; X steps to go
    jmp xz next
    at +p0 o0=1
    at +p1 o0=0
    sub x, 1
    sub x, y
    jmp xz brake
    jmp xn brake
    add x, y
    mov isr, y
    jeq {round((SLOW - FAST) / DELTA)}/255 step
    sub p0, p2
    add y, 1
    jmp step
brake:
    add x, y
    jmp yz step
    add p0, p2
    sub y, 1
    jmp step
