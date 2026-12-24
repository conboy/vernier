; Blind protocol 5, transmitter (spec5.txt, seed c00425979cdf-2).  Host: payload in data memory, then one word
; {byte address[31:16], address[15:4], length[3:0]}.
; NRZI as the hardware does it, but stuffing after four equal bits: the program counts them.  A stuffed 1 leaves the
; line alone; for a stuffed 0 the program looks at its own pin and drives the opposite.
.def T = 5.218 * 60                  ; clocks
.pin o0 = uio0
.pin i0 = uio0
    ldi polyh, 0x7840                ; CRC-10 0x1E1, left-aligned
    ldi polyl, 0
    ctl w32 lsb fineout
    ldi p0, T / 2
    at now o0=0
    at +4 oe0=1
next:
    pull block
    ctl w32 lsb fineout
    ldi isr, 0x3FF                   ; the CRC starts with ten 1s
    ldi c, 21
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
    shr osr
    shr osr
    shr osr
    shr osr
    and osr, 31                      ; the address
    and isr, 15                      ; bytes
    mov y, isr
    sub y, 1
    ldi c, 4
len:
    shl y
    at now loop len
    or osr, y                        ; {length - 1, address}
    flag +f0                         ; f0: the last bit
    ldi y, 4                         ; equal bits still allowed
    ldi p1, 4.25 * T
    ldi p2, 3.5 * T
    ctl w8 msb crc nrzi fineout
    sync +20
    at +0 o0=1
    at +p1 o0=0
    at +p2                           ; and the half bit that each bit has in front
    ldi c, 7
    call send
byte:
    ld inc
    ldi c, 7
    call send
    sub isr, 1
    jne 0/15 byte
    ctl w16 msb crcinv nrzi fineout
    mov osr, crc
    ldi c, 9
    call send
    ldi p2, 14.1 * T
    at +p0 o0=0                      ; the end of the last bit
    at +p2
    jmp next
send:                                ; c + 1 bits from osr
    jmp ob one
    jmp !f0 same
    flag -f0
    jmp new
one:
    jmp f0 same
    flag +f0
new:
    ldi y, 4
same:
    sub y, 1
    at +p0 out
    jmp !yz plain
    ldi y, 3                         ; four in a row: the opposite follows
    at +p0
    jmp f0 stuff0
    flag +f0
    at +p0
    jmp plain
stuff0:
    flag -f0
    jmp i0 high
    at +p0 o0=1
    jmp plain
high:
    at +p0 o0=0
plain:
    at +p0 loop send                 ; the middle of the bit
    ret
