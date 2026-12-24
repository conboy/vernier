; FlexRay, a receiver, 10 Mbit/s. Stores each frame at byte address 1024: header, payload, CRC.
; Pushes its end address, or 0 if one of the two CRCs is wrong.
.def BIT = 6
.def INIT = 0xFEDCBA
.pin i0 = uio0
.pin o0 = net1                       ; not used: `out` feeds the header to the CRC once more
    ldi p0, BIT
    ldi isr, INIT >> 2
    ldi c, 9
left:
    shl isr
    at now loop left
    or isr, (INIT & 3) << 8
    ldi x, 2044
    st word
    ldi isr, 0x01A << 13
    ldi c, 7
left2:
    shl isr
    at now loop left2
    ldi x, 2040
    st word
next:
    ldi x, 2044
    ld word
    ctl w32 lsb
    mov crc, osr
    ldi polyh, 0x5D6D
    ldi polyl, 0xCB00
    ctl w8 msb crc on_in
    ldi x, 1024
    sync
    wait i0 fall stamp               ; transmission start sequence
    wait i0 rise stamp
byte:
    wait i0 fall stamp               ; the 1 and the 0 in front of every byte
    ldi c, 6
    at +9 in
bit:
    at +p0 in loop bit
    st inc
    at +5
    jmp i0 byte                      ; a 0 here: that was the last one
    ctl w32 msb
    ldi isr, 0
    jmp !crcok verdict               ; over everything and itself a CRC leaves 0
    mov p1, x
    ldi x, 2040                      ; the header's: 20 bits, then the 11 of the CRC
    ld word
    ctl w32 lsb
    mov crc, osr
    ldi polyh, 0x70A0
    ldi polyl, 0
    ctl w8 msb crc
    ldi x, 1024
    ld inc
    shl osr
    shl osr
    shl osr
    ldi c, 4
    ldi y, 4
head:
    at now out loop head
    ld inc
    ldi c, 7
    sub y, 1
    jmp !yz head
    at now out
    at now out
    ctl w32 msb
    jmp !crcok verdict
    mov isr, p1
verdict:
    push isr
    jmp next
