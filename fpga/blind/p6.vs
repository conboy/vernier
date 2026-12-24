; Blind protocol 6, transmitter (spec6.txt, seed c00425979cdf-3).  Host: payload in data memory, then one word
; {byte address[31:16], address[15:4], length[3:0]}.
; Biphase mark: at the start of a bit the program looks at its own pin and drives the opposite; in the middle `out`
; puts the bit there, inverted if the line is high, so that it changes for a 1.
.def T = 13.285 * 60                 ; clocks
.pin o0 = uio0
.pin i0 = uio0
    ldi polyh, 0xCB4A                ; CRC-15 0x65A5, left-aligned
    ldi polyl, 0
    ctl w8 msb fineout
    ldi p0, T / 2 - 40
    ldi p3, T / 2
    at now o0=0
    at +4 oe0=1
next:
    pull block
    ldi crc, 0
    mov isr, osr
    ldi c, 15
ptr:
    shr osr
    at now loop ptr
    mov x, osr                       ; where the payload is
    mov y, isr
    and y, 15                        ; bytes left
    mov osr, isr                     ; {address, length} in bits 9 to 0
    shr osr
    shr osr
    ldi p1, 2.75 * T
    ldi p2, 3.25 * T
    sync +20
    at +0 o0=1
    at +p1 o0=0
    at +p2                           ; and the half bit that each bit has in front
    ldi c, 7
    call send
    mov osr, isr
    shl osr
    shl osr
    shl osr
    shl osr
    shl osr
    shl osr
    ldi c, 1
    call send
byte:
    ld inc
    ldi c, 7
    call send
    sub y, 1
    jmp !yz byte
    mov osr, crc                     ; the CRC, fed with itself, moves up: the next eight bits are always on top
    ldi c, 7
    call send
    mov osr, crc
    ldi c, 6
    call send
    ldi p2, 26.1 * T
    at +p3 o0=0                      ; the end of the last bit
    at +p2
    jmp next
send:                                ; c + 1 bits from osr
    at +40                           ; the pin shows a level a few cycles after it was driven
    jmp i0 high
    at +p0 o0=1
    ctl w8 msb crc fineout inv
    jmp middle
high:
    at +p0 o0=0
    ctl w8 msb crc fineout
middle:
    at +p3 out loop send
    ret
