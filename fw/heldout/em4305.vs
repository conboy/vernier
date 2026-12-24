; EM4305 RFID tags, the writer: a 125 kHz field; a 1 is 32 cycles of it, a 0 is 18 cycles and a gap.
; Queue command (first bit in [0]) | address << 4, then the word or the password. All parity bits are made here.
.def HALF = 240                      ; half a cycle of the field
.pin o0 = uio0
    ldi p0, HALF
    ldi p1, 31 * HALF                ; a gap: 16 cycles
    ctl w32 lsb
    at now o0=0
    at +2 oe0=1
next:
    pull block
    mov isr, osr
    ldi c, 399                       ; the tag wakes up
    sync
    call field
    at +p1                           ; off for 48 cycles
    at +p1
    at +p1
    ldi osr, 0
    ldi x, 0
    ldi y, 1
    call bits
    mov osr, isr
    ldi y, 3
    call row
    jeq 4/7 data                     ; a login has no address
    mov osr, isr
    shr osr
    shr osr
    shr osr
    shr osr
    ldi y, 6                         ; the address and two zeros
    call row
data:
    pull block
    ldi p3, 0                        ; column parity
    xor p3, osr
    ldi y, 8
    call row
    xor p3, osr
    ldi y, 8
    call row
    xor p3, osr
    ldi y, 8
    call row
    xor p3, osr
    ldi y, 8
    call row
    mov osr, p3
    and osr, 255
    ldi x, 0
    ldi y, 9                         ; column parity and a 0
    call bits
    ldi c, 999                       ; it needs the field to program itself
    call field
    at +p1
    at +p1
    jmp next

field:
    at +p0 o0=1
    at +p0 o0=0 loop field
    ret

row:                                 ; Y bits of OSR and their parity
    ldi x, 1
bits:                                ; the same without parity, if X is 0
    ldi p2, 0
bit:
    jmp ob one
    ldi c, 17
zero:
    at +p0 o0=1
    at +p0 o0=0 loop zero
    at +p1
    jmp sent
one:
    add p2, 1 / 64
    ldi c, 31
burst:
    at +p0 o0=1
    at +p0 o0=0 loop burst
sent:
    shr osr
    sub y, 1
    jmp !yz bit
    jmp xz done
    jmp xn restore
    mov crc, osr                     ; the rest of the word waits in the CRC register
    mov osr, p2
    mov x, -1
    ldi y, 1
    jmp bit
restore:
    mov osr, crc
done:
    ret
