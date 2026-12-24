; Blind protocol 2, receiver (spec2.txt).  Pushes {payload address[31:16], address[15:4],
; length[3:0]} for every frame with a good CRC and nothing for any other.
.def T = 6.583 * 60           ; clocks
.pin i0 = uio0
    ldi p3, 1024 / 64        ; payload buffer (p registers hold 1/64ths)
.def BITS = 1100
idle:
    ctl w8 msb finein
    ldi p0, T / 2            ; one slot
    ldi p1, 5 * T
hunt:
    wait i0 fall stamp
    wait i0 rise else +p1 sync
    jmp hunt
sync:
    wait i0 rise stamp
    ldi p1, 1.75 * T         ; one slot before the middle of the first
    at +p1
    ctl w8 msb finein track gain1
    ldi osr, 0x7f            ; CRC-7, bit-reversed
    mov p1, osr
    ldi osr, 0x5c            ; scrambler
    mov p2, osr
    ldi x, BITS
slots:
    ldi c, 3
slot:
    at +p0 in loop slot
    jeq 7/15 v0
    jeq 11/15 v1
    jeq 13/15 v2
    jeq 14/15 v3
    jeq 15/15 done           ; no pulse: the frame is over
    jmp idle
v0:
    ldi y, 0
    jmp symbol
v1:
    ldi y, 1
    jmp symbol
v2:
    ldi y, 2
    jmp symbol
v3:
    ldi y, 3
symbol:
    mov isr, y
    shr isr
    call bit
    mov isr, y
    call bit
    mov y, BITS + 72
    jmp !xy slots
    jmp idle                 ; too long
done:
    ctl w8 msb finein
    mov y, p1
    jmp !yz idle             ; CRC over everything leaves 0
    mov p1, x
    ldi x, BITS
    mov y, 0
    ldi c, 4
    call gather
    mov p2, y                ; length - 1
    mov y, 0
    ldi c, 9
    call gather
    shl y
    shl y
    shl y
    shl y
    or y, p2
    add y, 1
    mov p0, x
    mov x, p2                ; does the length agree with what came?
    shl x
    shl x
    shl x
    add x, BITS + 30
    mov p2, y
    mov y, p1
    jmp !xy idle
    mov x, p0
    mov y, p2
    and y, 15
    mov p0, y
    mov p1, p3
byte:
    mov y, 0
    ldi c, 7
    call gather
    mov isr, y
    mov osr, x
    mov x, p1
    st inc
    mov p1, x
    mov x, osr
    sub p0, 1 / 64
    mov isr, p0
    jne 0/255 byte
report:                      ; {payload address, address, length}
    mov osr, p3
    ldi c, 15
up:
    shl osr
    at now loop up
    or osr, p2
    push osr
    xor p3, 8 / 64           ; two buffers in turn
    jmp idle
gather:                      ; c+1 stored bits into y
    ld inc
    shl y
    or y, osr
    at now loop gather
    ret
bit:                         ; descramble isr[0], store it, run the CRC
    xor isr, p2
    and isr, 1
    st inc
    xor isr, p1
    shr p1
    jeq 0/1 noxor
    ldi osr, 0x48
    xor p1, osr
noxor:
    mov osr, p2
    shr osr
    xor osr, p2
    mov isr, osr
    shr p2
    jeq 0/1 nofb
    or p2, 0x80 / 64
nofb:
    ret
