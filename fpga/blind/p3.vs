; Blind protocol 3, transmitter (spec3.txt).  Host: payload in data memory, then one word
; {byte address[31:16], address[15:4], length[3:0]}.  The engine first builds the frame in memory,
; one bit per byte, then sends it.
.def T = 5.758 * 60           ; clocks
.def BITS = 1100
.pin o0 = uio0
    ctl w32 lsb fineout
    at now o0=1
    at +4 oe0=1
next:
    pull block
    mov crc, osr             ; a spare register: the whole word
    ldi c, 15
ptr:
    shr osr
    at now loop ptr
    mov p1, osr              ; where the payload is
    ldi x, BITS
    mov osr, crc
    shr osr
    shr osr
    shr osr
    shr osr
    mov y, osr
    ldi c, 11
    call emit
    mov y, crc
    ldi c, 2
    call emit
    mov y, crc
    and y, 15
    mov p3, y                ; bytes left
byte:
    mov p2, x
    mov x, p1
    ld inc
    mov p1, x
    mov x, p2
    mov y, osr
    ldi c, 7
    call emit
    sub p3, 1 / 64           ; constants for p registers are in clocks
    mov isr, p3
    jne 0/255 byte
    mov y, x                 ; CRC-14, bit-reversed so that the bit to test is bit 0
    ldi x, BITS
    ldi osr, 0x3fff
    mov p1, osr
crcbit:
    ld inc
    xor osr, p1
    mov isr, osr
    shr p1
    jeq 0/1 noxor
    ldi osr, 0x3958
    xor p1, osr
noxor:
    jmp !xy crcbit
    ldi osr, 0x3fff
    xor osr, p1
    ldi c, 13
crcout:
    mov isr, osr
    and isr, 1
    st inc
    shr osr
    at now loop crcout
    mov y, x                 ; end of the frame
    ldi osr, 0x568           ; scrambler
    mov p1, osr
    ldi x, BITS
scramble:
    ld
    mov isr, osr
    xor isr, p1
    and isr, 1
    st inc
    mov p2, p1
    mov osr, p1
    shr osr
    shr osr
    shr osr
    shr osr
    shr osr
    xor p2, osr
    shr osr
    shr osr
    xor p2, osr
    shr osr
    xor p2, osr
    mov isr, p2
    shr p1
    jeq 0/1 nofb
    or p1, 0x400 / 64
nofb:
    jmp !xy scramble
    ldi x, BITS
    ldi p0, 0.625 * T
    ldi p1, 0.375 * T
    ldi p2, 3.5 * T
    ldi p3, 3.75 * T
    sync +20
    at +0 o0=0
    at +p2 o0=1
    ldi p2, 0.1875 * T
bit:
    ld inc
    mov isr, osr
    jeq 1/1 one
    at +p3 o0=0
    at +p0 o0=1
    mov p3, p1
    jmp sent
one:
    at +p3 o0=0
    at +p2 o0=1
    mov p3, p0
    add p3, p2
sent:
    jmp !xy bit
    ldi p0, 19.1 * T
    at +p3
    at +p0
    jmp next
emit:                        ; c+1 bits of y, bit 0 first
    mov isr, y
    and isr, 1
    st inc
    shr y
    at now loop emit
    ret
