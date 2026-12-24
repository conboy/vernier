; MDIO, the other end: a PHY with 32 registers, words from byte address 1024 on.
.def PHY = 1
.pin i0 = uio0                       ; MDC
.pin i1 = uio1                       ; MDIO
.pin o0 = uio1
idle:
    ctl w16 msb
    mov x, -32                       ; 32 ones come before a frame
ones:
    wait i0 rise stamp
    at +6 in i1
    jeq 0/1 zero
    add x, 1
    jmp ones
zero:
    jmp xn idle
    ldi isr, 0
    ldi c, 7
head:                                ; 1, operation, PHY
    wait i0 rise stamp
    at +6 in i1 loop head
    mov y, isr
    ldi isr, 0
    ldi c, 4
reg:
    wait i0 rise stamp
    at +6 in i1 loop reg
    mov x, isr
    shl x
    shl x
    add x, 1024
    mov isr, y
    jeq {0xA0 + PHY}/255 write
    jne {0xC0 + PHY}/255 idle
    ld word
    wait i0 rise stamp               ; turnaround: a 0, then the data, each after a rising edge
    at +8 o0=0
    at +2 oe0=1
    ldi c, 15
answer:
    wait i0 rise stamp
    at +8 out loop answer
    wait i0 rise stamp
    at +8 oe0=0
    jmp idle
write:
    ldi isr, 0
    ldi c, 17                        ; turnaround and data
data:
    wait i0 rise stamp
    at +6 in i1 loop data
    st word
    jmp idle
