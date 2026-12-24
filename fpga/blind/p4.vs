; Blind protocol 4, transmitter (spec4.txt, seed c00425979cdf-1).  Host: payload in data memory, then one word
; {byte address[31:16], address[15:4], length[3:0]}.
; A bit is active, takes its value after 0.1875 T (a 1 is idle from there on) and is idle after 0.625 T.
; The hardware stuffs after five or six equal bits; here it is seven, so the program counts them.
.def T = 4.329 * 60                  ; clocks
.pin o0 = uio0
    ldi polyh, 0xF380                ; CRC-9 0x1E7, left-aligned
    ldi polyl, 0
    ctl w32 lsb fineout
    at now o0=1
    at +4 oe0=1
next:
    pull block
    ctl w32 lsb fineout
    ldi isr, 0x1FF                   ; the CRC starts with nine 1s
    ldi c, 22
up:
    shl isr
    at now loop up
    mov crc, isr
    mov isr, osr
    ldi c, 15
ptr:
    shr osr
    at now loop ptr
    mov x, osr                       ; where the payload is
    mov osr, isr
    sub osr, 1
    shl osr                          ; {address, length - 1} in bits 15 to 1
    and isr, 15                      ; bytes left
    flag +f0                         ; f0: the last bit
    ldi y, 7                         ; equal bits still allowed
    ctl w16 msb crc fineout
    ldi p2, T / 2
    ldi c, 3
    sync +20
pulses:
    at +p2 o0=0
    at +p2 o0=1 loop pulses
    at +p2 o0=0
    ldi p2, 7.5 * T
    ldi p0, 0.1875 * T
    ldi p1, 0.4375 * T
    ldi p3, 0.375 * T
    at +p2 o0=1
    ldi p2, 0.875 * T                ; and the 0.375 T that each bit has in front
    at +p2
    ldi c, 14
    call send
    ctl w8 msb crc fineout
byte:
    ld inc
    ldi c, 7
    call send
    sub isr, 1
    jne 0/15 byte
    ctl w16 msb crcinv fineout
    mov osr, crc
    ldi c, 8
    call send
    ldi p2, 20.1 * T
    at +p3                           ; the end of the last bit
    at +p2
    jmp next
send:                                ; c + 1 bits from osr
    at +p3 o0=0
    jmp ob one
    jmp !f0 same
    flag -f0
    jmp new
one:
    jmp f0 same
    flag +f0
new:
    ldi y, 7
same:
    sub y, 1
    at +p0 out
    jmp !yz plain
    at +p1 o0=1                      ; seven in a row: the opposite follows
    at +p3 o0=0
    ldi y, 6
    jmp !f0 stuff1
    flag -f0
    at +p0
    jmp plain
stuff1:
    flag +f0
    at +p0 o0=1
plain:
    at +p1 o0=1 loop send
    ret
