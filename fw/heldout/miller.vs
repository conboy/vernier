; ISO 14443 type A, reader to card, 106 kbit/s: modified Miller code, the pauses of the field as
; low pulses of 2.5 us. Bytes from byte address 1024 on; queue their number.
; Start bit, a parity bit after every byte, CRC_A and the end of the frame are made here.
.def BIT = 60 * 128 / 13.56
.pin o0 = net0                       ; bits on their way through the CRC, not for the world
.pin o1 = uio0
    ldi p0, BIT
    ldi p1, 150                      ; the pause
    ldi p2, BIT / 2 - 150
    ldi polyl, 0x8408
    at now oe1=1
next:
    pull block
    mov y, osr
    add y, 1024
    ldi x, 1024
    ctl w8 lsb crc
    ldi crc, 0x6363
sum:
    ld inc
    ldi c, 7
shift:
    at now out loop shift
    jmp !xy sum
    ctl w16 lsb                      ; the CRC goes behind the data, low byte first
    mov isr, crc
    st inc
    ldi c, 7
high:
    shr isr
    at now loop high
    st inc
    mov y, x
    ldi x, 1024
    ctl w8 lsb
    ldi isr, 0                       ; the bit before
    sync
    at +p2 o1=0                      ; start bit. From here T is p2 before the next bit begins
    at +p1 o1=1
    at +p0/2
byte:
    ld inc
    ldi p3, 1 / 64                   ; odd parity
    ldi c, 7
bit:
    jmp ob one
    jeq 1 after
    at +p2 o1=0                      ; 0 after 0: a pause at the start
    at +p1 o1=1
    at +p0/2 out loop bit
    jmp parity
after:
    ldi isr, 0                       ; 0 after 1: nothing
    at +p0 out loop bit
    jmp parity
one:
    add p3, 1 / 64
    ldi isr, 1
    at +p0/2                         ; 1: a pause in the middle
    at +p2 o1=0
    at +p1 o1=1 out loop bit
parity:
    jmp !oe done                     ; that was it already
    mov osr, p3
    jmp bit
done:
    jmp !xy byte
    jeq 1 quiet                      ; the end: a 0 and a bit time without anything
    at +p2 o1=0
    at +p1 o1=1
quiet:
    at +p0
    at +p0
    at +p0
    jmp next
