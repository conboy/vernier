; Blind protocol 3, receiver (spec3.txt).  Pushes {payload address[31:16], address[15:4],
; length[3:0]} for every frame with a good CRC and nothing for any other.
.def T = 5.758 * 60           ; clocks
.pin i0 = uio0
    ldi p3, 1024 / 64        ; payload buffer (p registers hold 1/64ths)
    ldi polyh, 0             ; CRC-14 0x6A7, bit-reversed: the data comes LSB first
    ldi polyl, 0x3958
idle:
    ctl w16 lsb finein
    ldi p0, 0.40625 * T      ; between the ends of a 1 and a 0
    ldi p1, 5 * T
    ldi p2, 2 * T
hunt:
    wait i0 fall stamp
    wait i0 rise else +p2 sync
    jmp hunt
sync:
    wait i0 rise stamp
    ldi crc, 0x3fff
    ctl w16 lsb finein on_in crc
    ldi c, 14
    call bits                ; address, length: isr[15:1]
    mov y, isr
    shr y
    ldi osr, 0x6568         ; the scrambler's first 15 bits are always these
    xor y, osr
    mov osr, y
    and y, 0xfff
    shl y
    shl y
    shl y
    shl y
    ldi c, 11
length:
    shr osr
    at now loop length
    and osr, 7
    mov isr, osr
    jeq 0/7 idle
    jeq 7/7 idle
    or y, osr
    mov p2, y
    mov y, osr
    mov x, p3
    ctl w8 lsb finein on_in crc
byte:
    ldi c, 7
    call bits
    st inc                   ; still scrambled
    sub y, 1
    jmp !yz byte
    ldi c, 13
    call bits
    ctl w16 lsb finein
    mov y, p2                ; the CRC ran over scrambled bits, so what a good frame
    and y, 15                ; leaves depends on its length: the table has it
    shl y
    shl y
    mov x, y
    add x, 4 * table - 4
    ld word
    ldi c, 7
residue:
    shr osr
    at now loop residue
    ldi x, 0x3fff
    and osr, x
    mov x, osr
    mov y, crc
    jmp !xy idle
    ldi p0, 4 * table / 64   ; descramble in place
    mov p1, p3
    mov y, p2
    and y, 15
plain:
    mov x, p0
    ld word inc
    mov p0, x
    mov isr, osr
    mov x, p1
    ld
    xor isr, osr
    st inc
    mov p1, x
    sub y, 1
    jmp !yz plain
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
bits:                        ; c+1 bits
    wait i0 fall stamp else +p1 idle
    at +p0 in loop bits
    ret
table:                       ; data: scrambler byte i | CRC residue for i+1 bytes << 8
    ldi osr, 0x220fe
    ldi osr, 0x3165d9
    ldi osr, 0x16fd42
    ldi osr, 0x3eed00
    ldi osr, 0x2bf132
    ldi osr, 0x2c588e
