; USB Power Delivery on the CC line: 300 kbit/s biphase mark, 4b5b symbols, CRC-32. One port, source or sink.
; To send: header at byte address 1026, data objects from 1028 on, then queue the end address.
; Every good message from the other port is stored at 1152 (header, data objects, CRC) and its header is pushed. All but
; GoodCRC are answered with GoodCRC at once.
; The host loads the tables: at 1280 sixteen words, the symbols of 0 to 15 as ten half bits (0: an edge, first in bit 0);
; at 1344 thirty-two bytes, the values of the symbols (0x16: end of packet, 0x10: none); at 1376 the word 0xDEBB20E3,
; which is what a right CRC leaves behind.
.def HALF = 100                      ; half a bit
.def ROLE = 0x160                    ; in the headers of its own GoodCRCs: revision 2.0, source, DFP. Sink, UFP: 0x040
.def RX = 1152
.def ENC = 1280
.def DEC = 1344
.def RIGHT = 1376
.def ANSWER = 1386
.pin o0 = uio0                       ; CC
.pin i0 = uio0
    ldi p0, HALF
    ldi p2, 12 * HALF
    ldi p3, 1.5 * HALF
    ldi polyh, 0xEDB8
    ldi polyl, 0x8320
listen:
    ctl w16 lsb nrzi
    ldi y, 0x8E31                    ; the last 16 of SOP's 20 bits
    sync
hunt:
    wait i0 edge stamp else +p2 poll
    at +p3 in                        ; three quarters into a bit: same level as in the last one means 1
    mov x, isr
    jmp !xy hunt
    ctl w8 lsb nrzi
    ldi x, RX
byte:
    mov p1, x
    call symbol
    mov isr, osr
    jeq 0x10/0x10 last
    mov y, osr
    call symbol
    shl osr
    shl osr
    shl osr
    shl osr
    or osr, y
    mov isr, osr
    mov x, p1
    st inc
    jmp byte
symbol:                              ; five bits from the line: their value to osr
    ldi c, 4
five:
    wait i0 edge stamp else +p2 poll
    at +p3 in loop five
    mov x, isr
    shr x
    shr x
    shr x
    and x, 31
    add x, DEC
    ld
    ret
last:
    jne 0x16/0xff listen
    mov y, p1
    ldi x, RX
    call sum
    ctl w32 lsb
    ldi x, RIGHT
    ld word
    mov isr, osr
    jmp !crcok listen
    ldi x, RX
    ld word
    mov isr, osr
    ldi x, 0xffff
    and isr, x
    push isr
    mov y, isr
    ldi x, 0x701f                    ; number of data objects and type
    and y, x
    sub y, 1
    jmp yz listen                    ; GoodCRC
    and isr, 0x0e00                  ; the number of the message it answers
    or isr, ROLE | 1
    ldi x, ANSWER
    st inc
    ldi c, 7
high:
    shr isr
    at now loop high
    st inc
    mov y, x
    ldi x, ANSWER
    jmp transmit
poll:
    jmp txe listen
    pull
    mov y, osr
    ldi x, 1026
transmit:                            ; the message from x to y
    mov p1, x
    call sum
    ctl w32 lsb crcinv
    mov isr, crc
    st word inc
    mov y, x
    ldi c, 17
    sync
gap:                                 ; 30 us between two messages
    at +p0 loop gap
    ctl w32 lsb nrzi
    at +p0 o0=1
    at +2 oe0=1
    ldi c, 31
preamble:
    ldi osr, 2                       ; half bits of a 0 and a 1
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 out loop preamble
    ldi osr, 0x2A | 0x2A << 10       ; Sync-1, Sync-1
    ldi c, 19
    call cells
    ldi osr, 0x2A | 0xA8 << 10       ; Sync-1, Sync-2
    ldi c, 19
    call cells
    mov x, p1
send:
    ld inc
    mov p1, x
    mov isr, osr
    mov x, osr
    and x, 15
    call nibble
    mov x, isr
    shr x
    shr x
    shr x
    shr x
    call nibble
    mov x, p1
    jmp !xy send
    ldi osr, 0x208                   ; end of packet, and the edge that ends its last bit
    ldi c, 10
    call cells
    at +p0
    jmp !i0 low
    at +p0                           ; the line is left low
    at +2 o0=0
    at +p0
low:
    at +4 oe0=0
    jmp listen
nibble:
    shl x
    shl x
    add x, ENC
    ld word
    ldi c, 9
cells:                               ; c + 1 half bits
    at +p0 out loop cells
    ret
sum:                                 ; CRC of the bytes from x to y; the pin is not driven meanwhile
    ctl w8 lsb crc
    mov isr, -1
    mov crc, isr
sbyte:
    ld inc
    ldi c, 7
sbit:
    at now out loop sbit
    jmp !xy sbyte
    ret
