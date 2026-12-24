; Blind protocol 1, receiver (spec1.txt).  Pushes {payload address[31:16], address[15:4],
; length[3:0]} for every frame with a good CRC and nothing for any other.
.def T = 5.604 * 60           ; clocks
.pin i0 = uio0
    ldi p3, 1024 / 64        ; payload buffer (p registers hold 1/64ths)
    ldi polyh, 0xdea0        ; CRC-11 0x6F5, left aligned
    ldi polyl, 0
idle:
    ctl w16 msb finein       ; stuffing off: the run counter starts again
    ldi p0, 0.59375 * T      ; between the rises of a 1 and a 0
    ldi p1, 4 * T
hunt:
    wait i0 rise stamp
    wait i0 fall else +p1 sync
    jmp hunt
sync:
    wait i0 fall stamp
    ldi crc, 0
    ldi sticky, 2
    ctl w16 msb finein on_in crc stuff same lim6
    mov x, p3
    ldi c, 8
    call bits                ; address, length - 1
    jeq 8/8 idle
    jeq 6/14 idle
    mov y, isr
    and y, 0x1ff
    add y, 1
    mov p2, y
    and y, 15
byte:
    ldi c, 7
    call bits
    st inc
    sub y, 1
    jmp !yz byte
    ldi c, 9
    call bits                ; the CRC but for its last bit
; No pulse closes the frame, so the last bit is seen only if a stuff bit follows it; otherwise it
; reads as 0.  After five equal bits, a sixth would bring a stuff bit and the opposite would not,
; which settles its value.  y: 0 not settled, 1 after five 0s, 2 after five 1s.
    ctl w16 msb finein on_in crc stuff same lim5
    jmp !due mid
    add y, 1
    jmp !last mid
    add y, 1
mid:
    ctl w16 msb finein on_in crc stuff same lim6
    ldi c, 0
    call bits
    jmp stufferr idle
    mov x, crc
    mov isr, y
    jeq 0/255 either
    wait i0 fall else +p1 alone
    jmp asread
alone:
    jeq 1/255 one            ; not a 0, or a stuff bit would have come
asread:
    ldi y, 0x9200            ; what an inverted CRC-11 always leaves
    jmp xy report
    jmp idle
either:
    ldi y, 0x9200
    jmp xy report
one:
    jmp last idle
    ldi y, 0x4ca0            ; a 1 that was read as 0: off by the polynomial
    jmp !xy idle
report:                      ; {payload address, address, length}
    ctl w16 msb finein       ; with a stuff bit due, `loop` would never count
    mov osr, p3
    ldi c, 15
up:
    shl osr
    at now loop up
    or osr, p2
    push osr
    xor p3, 8 / 64           ; two buffers in turn
    jmp idle
bits:                        ; c+1 bits
    wait i0 fall stamp else +p1 idle
    at +p0 in loop bits
    ret
