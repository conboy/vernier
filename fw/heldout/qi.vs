; Qi wireless power, the receiver's messages to the charger: 2 kbit/s, differential bi-phase.
; Bytes of a packet (header, message) from byte address 1024 on; queue their end address.
; Preamble, start, parity and stop bits and the checksum are made here.
.def HALF = 15000
.pin o0 = uio0
    ldi p0, HALF
    ctl w32 lsb nrzi                 ; OSR stays 0, so that every `out` is an edge
    at now o0=0
    at +2 oe0=1
next:
    pull block
    mov y, osr
    ldi x, 1024
    ldi p1, 0                        ; checksum
    ldi osr, 0
    ldi c, 13
    sync
preamble:
    at +p0 out
    at +p0 out loop preamble
byte:
    ldi p2, 1 / 64                   ; odd parity
    ldi c, 7
    jmp xy sum
    ld inc
    mov isr, osr
    xor p1, osr
send:
    ldi osr, 0
    at +p0 out                       ; start bit, a 0: one edge
    at +p0
bit:
    at +p0 out
    jeq 1/1 one
    shr isr
    at +p0 loop bit
    jmp parity
one:
    shr isr
    add p2, 1 / 64
    at +p0 out loop bit
parity:
    mov isr, p2
    at +p0 out
    jeq 1/1 odd
    at +p0
    jmp stop
odd:
    at +p0 out
stop:
    at +p0 out                       ; a 1: two edges
    at +p0 out
    jmp !yz byte
    at +p0 out                       ; the end of the last bit
    jmp next
sum:
    mov isr, p1
    ldi y, 0
    jmp send
