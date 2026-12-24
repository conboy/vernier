; Blind protocol 2, transmitter (spec2.txt).  Host: payload in data memory, then one word
; {byte address[31:16], address[15:4], length[3:0]}.  The engine first builds the frame in memory,
; one bit per byte, then sends it.
.def T = 6.583 * 60           ; clocks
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
    mov y, crc
    and y, 15
    sub y, 1
    shl y
    shl y
    shl y
    ldi c, 4
    call emit
    mov osr, crc
    shr osr
    shr osr
    shr osr
    shr osr
    mov p2, osr
    shr osr
    shr osr
    mov y, osr
    ldi c, 1
    call emit
    mov y, p2
    ldi c, 7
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
    mov y, x                 ; CRC-7, bit-reversed so that the bit to test is bit 0
    ldi x, BITS
    ldi osr, 0x7f
    mov p1, osr
crcbit:
    ld inc
    xor osr, p1
    mov isr, osr
    shr p1
    jeq 0/1 noxor
    ldi osr, 0x48
    xor p1, osr
noxor:
    jmp !xy crcbit
    ldi osr, 0x0
    xor osr, p1
    ldi c, 6
crcout:
    mov isr, osr
    and isr, 1
    st inc
    shr osr
    at now loop crcout
    mov y, x                 ; end of the frame
    ldi osr, 0x5c           ; scrambler
    mov p1, osr
    ldi x, BITS
scramble:
    ld
    mov isr, osr
    xor isr, p1
    and isr, 1
    st inc
    mov osr, p1
    shr osr
    xor osr, p1
    mov isr, osr
    shr p1
    jeq 0/1 nofb
    or p1, 0x80 / 64
nofb:
    jmp !xy scramble
    ldi x, BITS
    ldi p0, T / 2
    ldi p1, 7.75 * T
    ldi p2, 1.5 * T
    sync +20
    at +0 o0=0
    at +p1 o0=1
    at +p2                   ; half a T before the first slot
symbol:                      ; the bit count, 22 + 8 n, is always even: never a pad
    ld inc
    shl osr
    mov isr, osr
    ld inc
    or isr, osr
s0:
    jeq 0/3 a0
    at +p0 o0=1
    jmp s1
a0:
    at +p0 o0=0
s1:
    jeq 1/3 a1
    at +p0 o0=1
    jmp s2
a1:
    at +p0 o0=0
s2:
    jeq 2/3 a2
    at +p0 o0=1
    jmp s3
a2:
    at +p0 o0=0
s3:
    jeq 3/3 a3
    at +p0 o0=1
    jmp s4
a3:
    at +p0 o0=0
s4:
    jmp !xy symbol
    at +p0 o0=1
    ldi p0, 8.1 * T
    at +p0
    jmp next
emit:                        ; c+1 bits of y, bit 7 first
    mov isr, y
    and isr, 128
    jeq 0/255 zero
    mov isr, 1
zero:
    st inc
    shl y
    at now loop emit
    ret
