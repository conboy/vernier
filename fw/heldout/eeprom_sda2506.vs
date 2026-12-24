; The SDA 2506 itself: 128 bytes, one in each word from byte address 1024 on.
.pin i0 = uio0                       ; CLK
.pin i1 = uio2                       ; CE
.pin i2 = uio1                       ; D
.pin o0 = uio1
idle:
    at now oe0=0
    ctl w16 lsb
    wait i1 high
bit:                                 ; the last 16 bits count: data, address, 1 to program
    either i0 rise / i1 fall -> act stamp
    at +6 in i2
    jmp bit
act:
    mov osr, isr
    mov y, isr
    ldi c, 7
high:
    shr isr
    at now loop high
    mov x, isr
    and x, 127
    shl x
    shl x
    add x, 1024
    jeq 0x80/0x80 program
    ld word
    wait i0 fall stamp
    at +10 out
    at +2 oe0=1
    ldi c, 6
data:
    either i0 fall / i1 rise -> idle stamp
    at +10 out loop data
    wait i1 high
    jmp idle
program:
    mov isr, y
    jmp !i2 store
    ldi isr, 255
store:
    st
    wait i1 high
    jmp idle
