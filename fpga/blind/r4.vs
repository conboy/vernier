; Blind protocol 4, receiver (spec4.txt).  Pushes {payload address[31:16], address[15:4],
; length[3:0]} for every frame with a good CRC and nothing for any other.
; The hardware unstuffs after five or six equal bits; here it is seven, so the program counts them.
.def T = 4.329 * 60                  ; clocks
.pin i0 = uio0
    ldi p3, 1024 / 64                ; payload buffer (p registers hold 1/64ths)
    ldi polyh, 0xF380                ; CRC-9 0x1E7, left-aligned
    ldi polyl, 0
    ldi p0, 0.40625 * T              ; between the ends of a 1 and a 0
    ldi p1, 1.5 * T
idle:
    ldi p2, 4 * T
hunt:                                ; only the sync is active for so long
    wait i0 fall stamp
    wait i0 rise else +p2 sync
    jmp hunt
sync:
    ctl w32 lsb
    ldi isr, 0x1FF                   ; the CRC starts with nine 1s
    ldi c, 22
up:
    shl isr
    at now loop up
    mov crc, isr
    ldi isr, 0
    ctl w16 msb crc on_in
    flag +f1                         ; f1: the last bit
    ldi y, 7                         ; equal bits still allowed
    wait i0 rise stamp
    ldi c, 15
    call bits                        ; address, length - 1
    jeq 8/8 idle                     ; more than six bytes
    jeq 6/6 idle
    mov osr, isr
    add osr, 1
    mov p2, osr                      ; {address, length}
    mov x, p3
byte:
    ldi c, 8
    call bits
    st inc
    sub osr, 1
    mov isr, osr
    jne 0/15 byte
    ldi c, 9
    call bits                        ; the CRC, and the stuff bit that may follow it
    mov x, crc
    ldi y, 0xFB00                    ; what an inverted CRC always leaves
    jmp !xy idle
    mov osr, p3                      ; {payload address, address, length}
    ldi c, 15
ptr:
    shl osr
    at now loop ptr
    or osr, p2
    push osr
    xor p3, 8 / 64                   ; two buffers in turn
    jmp idle
bits:                                ; c bits into isr; stuff bits are checked and left out
    wait i0 fall stamp else +p1 idle
    at +p0 in
    jmp last one
    jmp !f1 same
    flag -f1
    jmp new
one:
    jmp f1 same
    flag +f1
new:
    ldi y, 7
same:
    sub y, 1
    jmp !yz next
    wait i0 fall stamp else +p1 idle ; seven in a row: the opposite must follow
    at +p0
    ldi y, 6
    jmp f1 was1
    jmp !i0 idle
    flag +f1
    jmp next
was1:
    jmp i0 idle
    flag -f1
next:
    sub c, 1
    jmp !cz bits
    ret
