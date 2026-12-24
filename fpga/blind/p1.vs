; Blind protocol 1, transmitter (spec1.txt).  Host: payload in data memory, then one word
; {byte address[31:16], address[15:4], length[3:0]}.  The engine first builds the frame in memory,
; one bit per byte, then sends it.
.def T = 5.604 * 60           ; clocks
.def BITS = 1100
.pin o0 = uio0
    ctl w32 lsb fineout
    at now o0=0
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
    mov p2, crc
    sub p2, 1 / 64           ; {address, length - 1}: nine bits
    mov y, p2
    shr y
    ldi c, 0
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
    mov y, x                 ; CRC-11, bit-reversed so that the bit to test is bit 0
    ldi x, BITS
    ldi osr, 0x0
    mov p1, osr
crcbit:
    ld inc
    xor osr, p1
    mov isr, osr
    shr p1
    jeq 0/1 noxor
    ldi osr, 0x57b
    xor p1, osr
noxor:
    jmp !xy crcbit
    ldi osr, 0x7ff
    xor osr, p1
    ldi c, 10
crcout:
    mov isr, osr
    and isr, 1
    st inc
    shr osr
    at now loop crcout
    mov y, x                 ; end of the frame
    ldi x, BITS
    ld inc
    mov isr, osr             ; the bit to send
    ldi c, 5                 ; equal bits still allowed after it
    ldi p0, T / 2
    ldi p1, 5.75 * T
    ldi p3, T
    sync +20
    at +0 o0=1
    at +p0 o0=0
    at +p0 o0=1
    at +p0 o0=0
    at +p0 o0=1
    at +p1 o0=0
    ldi p0, T / 4
    ldi p1, 0.625 * T
    ldi p2, 0.5625 * T
bit:
    at +p3 o0=1
    at +p0 o0=0
    mov p3, p1
    jeq 0/1 sent
    mov p3, p2
sent:
    jmp !cz data
    xor isr, 1               ; stuff
    ldi c, 5
    jmp bit
data:
    jmp xy end
    mov crc, isr
    ld inc
    mov isr, osr
    xor isr, crc
    jeq 1/1 differ
    sub c, 1
    jmp same
differ:
    ldi c, 5
same:
    mov isr, osr
    jmp bit
end:
    ldi p0, 10.1 * T
    at +p3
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
