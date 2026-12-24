; FlexRay, a sender on one channel, 10 Mbit/s: six clock cycles per bit, two CRCs per frame.
; Put the payload at byte address 1024. For each frame queue its end address, then the header:
; five indicator bits, frame ID (11), payload length in 16-bit words (7), three zeros, cycle (6).
.def BIT = 6
.def INIT = 0xFEDCBA                 ; what the frame CRC starts from on channel A; on channel B it is 0xABCDEF
.def TSS = 10
.pin o0 = uio0                       ; the bus is idle (high) while nobody drives it
    ldi p0, BIT
    ldi isr, INIT >> 2               ; both start values, left-aligned, into memory
    ldi c, 9
left:
    shl isr
    at now loop left
    or isr, (INIT & 3) << 8
    ldi x, 2044
    st word
    ldi isr, 0x01A << 13             ; the one of the header CRC
    ldi c, 7
left2:
    shl isr
    at now loop left2
    ldi x, 2040
    st word
next:
    pull block
    mov p1, osr
    pull block
    mov isr, osr
    ldi x, 2036
    st word
    mov y, osr
    and y, 63
    ldi c, 14
left3:
    shl y                            ; the cycle, to go out right behind eleven bits of CRC
    at now loop left3
    ldi x, 2040                      ; header CRC: a dry run over 20 bits, the pin is not driven
    ld word
    ctl w32 lsb
    mov crc, osr
    ldi polyh, 0x70A0                ; 0x385
    ldi polyl, 0
    mov osr, isr
    shl osr
    shl osr
    shl osr
    ctl w32 msb crc
    ldi c, 19
dry:
    at now out loop dry
    mov isr, crc
    or isr, y
    ldi x, 2044
    ld word
    ctl w32 lsb
    mov crc, osr
    ldi polyh, 0x5D6D                ; 0x5D6DCB
    ldi polyl, 0xCB00
    ldi x, 2036
    ld word
    mov y, p1
    ldi x, 1024
    ctl w32 msb crc
    ldi c, TSS - 1
    at now o0=0                      ; transmission start sequence
    at +2 oe0=1
tss:
    at +p0 loop tss
    at +p0 o0=1                      ; frame start sequence
    at +p0 o0=1                      ; every byte has a 1 and a 0 in front
    at +p0 o0=0
    ldi c, 7
h0:
    at +p0 out loop h0
    at +p0 o0=1
    at +p0 o0=0
    ldi c, 7
h1:
    at +p0 out loop h1
    at +p0 o0=1
    at +p0 o0=0
    ldi c, 6
h2:
    at +p0 out loop h2
    mov osr, isr                     ; header CRC and cycle
    at +p0 out
    at +p0 o0=1
    at +p0 o0=0
    ldi c, 7
h3:
    at +p0 out loop h3
    at +p0 o0=1
    at +p0 o0=0
    ldi c, 7
h4:
    at +p0 out loop h4
    ctl w8 msb crc
    jmp xy trailer
byte:
    at +p0 o0=1
    ld inc
    at +p0 o0=0
    ldi c, 7
bit:
    at +p0 out loop bit
    jmp !xy byte
trailer:
    at +p0 o0=1
    ctl w32 msb
    mov osr, crc
    at +p0 o0=0
    ldi x, 3
cbyte:
    ldi c, 7
cbit:
    at +p0 out loop cbit
    sub x, 1
    jmp xz fes
    at +p0 o0=1
    at +p0 o0=0
    jmp cbyte
fes:
    at +p0 o0=0                      ; frame end sequence
    at +p0 o0=1
    at +p0
    at +2 oe0=0
    ldi c, 11
idle:
    at +p0 loop idle                 ; the channel is idle after eleven bits
    jmp next
