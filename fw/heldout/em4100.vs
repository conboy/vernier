; An EM4100 RFID tag in a 125 kHz field: 64 periods per bit, Manchester code, over and over.
; Queue the five bytes of the tag, version byte first: four in one word (first in [7:0]), then one.
; Header, row and column parities and the stop bit are made here.
.def BIT = 60 * 512
.pin o0 = uio0
    ldi p0, BIT / 2
    at now o0=0
    at +4 oe0=1
    ldi x, 1024
    pull block
    mov isr, osr
    st word inc
    pull block sync
    mov isr, osr
    st word
    ctl w8 msb inv                   ; a 1 is high, then low
frame:
    ldi c, 8
header:                              ; nine ones
    at +p0 o0=1
    at +p0 o0=0 loop header
    ldi x, 1024
    ldi y, 0                         ; column parities
byte:
    ld
    mov isr, osr
    shr isr
    shr isr
    shr isr
    shr isr
    call nibble
    ld inc
    mov isr, osr
    call nibble
    mov isr, x
    jne 1029/255 byte
    mov osr, y                       ; four column parities and a 0
    shl osr
    shl osr
    shl osr
    shl osr
    ldi c, 4
last:
    at +p0 outn
    at +p0 out loop last
    jmp frame

nibble:                              ; the low four bits of ISR and their parity
    and isr, 15
    xor y, isr
    mov p1, isr
    mov osr, isr
    shr osr
    xor osr, p1
    mov p1, osr
    shr osr
    shr osr
    xor osr, p1
    and osr, 1
    shl isr
    or osr, isr
    shl osr
    shl osr
    shl osr
    ldi c, 4
row:
    at +p0 outn
    at +p0 out loop row
    ret
