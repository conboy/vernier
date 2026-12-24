; Blind protocol 5, receiver (spec5.txt).  Pushes {payload address[31:16], address[15:4],
; length[3:0]} for every frame with a good CRC and nothing for any other.
; NRZI and clock recovery are the hardware's.  It unstuffs after five or six equal bits; here it is four, so the
; program counts them, and takes the stuff bit with the CRC switched off (NRZI has to see it).
.def T = 5.218 * 60                  ; clocks
.pin i0 = uio0
    ldi p3, 1024 / 64                ; payload buffer (p registers hold 1/64ths)
    ldi polyh, 0x7840                ; CRC-10 0x1E1, left-aligned
    ldi polyl, 0
    ldi p0, T
    jmp idle
still:                               ; five bits without an edge: the frame broke off, and most of the pause is over
    ctl w16 msb
    ldi p1, T
    sync
    wait i0 edge stamp else +p1 quiet
idle:
    ctl w16 msb
    ldi p1, 6 * T
    sync
hunt:                                ; bits can look like a sync, but not like the pause in front of one
    wait i0 edge stamp else +p1 quiet
    jmp hunt
quiet:
    jmp i0 idle
    ctl w32 lsb
    ldi isr, 0x3FF                   ; the CRC starts with ten 1s
    ldi c, 21
up:
    shl isr
    at now loop up
    mov crc, isr
    flag +f1                         ; f1: the last bit
    ldi y, 4                         ; equal bits still allowed
    ldi p1, 5 * T
    ldi p2, 3.5 * T
    ctl w16 msb nrzi
    wait i0 rise stamp
    wait i0 fall stamp else +p1 idle
    at +p2 in                        ; one bit early: NRZI starts from the idle level
    ctl w16 msb nrzi track crc on_in
    ldi c, 8
    call bits
    jeq 0xC0/0xC0 idle               ; more than six bytes
    mov osr, isr
    shr osr
    shr osr
    shr osr
    shr osr
    shr osr
    and osr, 7
    add osr, 1                       ; length
    and isr, 31
    shl isr
    shl isr
    shl isr
    shl isr
    or isr, osr
    mov p2, isr                      ; {address, length}
    mov x, p3
byte:
    ldi c, 8
    call bits
    st inc
    sub osr, 1
    mov isr, osr
    jne 0/255 byte
    ldi c, 10
    call bits                        ; the CRC, and the stuff bit that may follow it
    ctl w16 msb
    mov x, crc
    ldi y, 0xB1C0                    ; what an inverted CRC always leaves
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
    at +p0 in
    jmp last one
    jmp !f1 same
    flag -f1
    jmp new
one:
    jmp f1 same
    flag +f1
new:
    ldi y, 4
same:
    sub y, 1
    jmp !yz next
    ctl w16 msb nrzi track           ; four in a row: the opposite must follow
    at +p0 in
    shr isr
    ctl w16 msb nrzi track crc on_in
    ldi y, 3
    jmp f1 was1
    jmp !last idle
    flag +f1
    jmp next
was1:
    jmp last still
    flag -f1
next:
    sub c, 1
    jmp !cz bits
    ret
