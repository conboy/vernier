; Wiegand, 26 bits, card reader. Queue facility << 24 | card << 8; the two parity bits are made here.
.def PULSE = 3000                    ; 50 us
.def GAP = 57000                     ; 1 ms from bit to bit
.pin o0 = uio0                       ; D0
.pin o1 = uio1                       ; D1
    ldi p0, GAP
    ldi p1, PULSE
    at now o0=1 o1=1
    at +2 oe0=1 oe1=1
next:
    ctl w32 msb
    pull block
    mov isr, osr
    ldi y, 0                         ; even parity over the first twelve bits
    ldi c, 11
count:
    jmp !ob zero
    add y, 1
zero:
    shl osr
    at now loop count
    sync
    ctl w8 lsb
    mov osr, y
    ldi c, 0
    call bits
    ctl w32 msb
    mov osr, isr
    ldi c, 11
    call bits
    ldi y, 1                         ; odd parity over the rest
    ldi c, 11
    call bits
    ctl w8 lsb
    mov osr, y
    ldi c, 0
    call bits
    ldi c, 9                         ; a pause between cards
pause:
    at +p0 loop pause
    jmp next

bits:                                ; c + 1 bits of OSR; counts ones in Y
    jmp ob one
    shl osr
    at +p0 o0=0
    at +p1 o0=1 loop bits
    ret
one:
    shl osr
    add y, 1
    at +p0 o1=0
    at +p1 o1=1 loop bits
    ret
