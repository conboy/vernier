; Blind protocol 6, receiver (spec6.txt).  Pushes {payload address[31:16], address[15:4],
; length[3:0]} for every frame with a good CRC and nothing for any other.
; Biphase mark, sampled once per bit in its second half: the same level there as in the bit before means a 1, and
; that is what NRZI decodes.
.def T = 13.285 * 60                 ; clocks
.pin i0 = uio0
    ldi p3, 1024 / 64                ; payload buffer (p registers hold 1/64ths)
    ldi polyh, 0xCB4A                ; CRC-15 0x65A5, left-aligned
    ldi polyl, 0
    ldi p0, 0.75 * T
idle:
    ctl w16 msb
    ldi p1, 2 * T
hunt:                                ; only the sync is active for so long
    wait i0 rise stamp
    wait i0 fall else +p1 sync
    jmp hunt
sync:
    wait i0 fall stamp
    ldi crc, 0
    ldi isr, 0
    ldi p1, 3.5 * T
    ctl w16 msb nrzi
    at +p0 in                        ; NRZI starts from the idle level
    ctl w16 msb nrzi crc on_in
    ldi c, 9
    call bits                        ; {address, length}
    jeq 0/15 idle                    ; no payload, or more than six bytes
    jeq 8/8 idle
    jeq 7/7 idle
    mov p2, isr
    mov y, isr
    and y, 15
    mov x, p3
byte:
    ldi c, 7
    call bits
    st inc
    sub y, 1
    jmp !yz byte
    ldi c, 14
    call bits
    mov x, crc
    jmp !xz idle                     ; a good frame leaves 0
    mov osr, p3                      ; {payload address, address, length}
    ldi c, 15
ptr:
    shl osr
    at now loop ptr
    or osr, p2
    push osr
    xor p3, 8 / 64                   ; two buffers in turn
    jmp idle
bits:                                ; c + 1 bits into isr
    wait i0 edge stamp else +p1 idle
    at +p0 in loop bits
    ret
