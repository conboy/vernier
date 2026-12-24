; A signature analyser (HP 5004A): a 16-bit shift register, fed back from stages 7, 9, 12 and 16, runs from START to
; STOP on falling edges of CLOCK. Pushes its content.
.pin i0 = uio2                       ; CLOCK
.pin i1 = uio0                       ; START
.pin i2 = uio1                       ; STOP
.pin i3 = uio3                       ; DATA
    ctl w8 msb
    ldi p3, 65536 / 64
armed:
    wait i0 fall stamp
    jmp i1 armed
    ldi y, 0
closed:
    wait i0 fall stamp
    jmp !i1 closed
bit:
    ldi isr, 0
    at +16 in i3
    xor isr, y
    mov osr, y
    shr osr
    shr osr
    shr osr
    shr osr
    xor isr, osr
    shr osr
    shr osr
    shr osr
    xor isr, osr
    shr osr
    shr osr
    xor isr, osr
    jeq 0/1 zero
    add y, p3
zero:
    shr y
    wait i0 fall stamp
    jmp !i2 bit
    push y
    jmp armed
