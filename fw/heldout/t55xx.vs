; T5577 RFID tags, the writer: a 125 kHz field; how long it lasts between two gaps makes the bit.
; Queue opcode << 30 | lock << 29 | block << 26 | password follows, [the password,] the data.
.def HALF = 240                      ; half a cycle of the field
.pin o0 = uio0
    ldi p0, HALF
    ldi p1, 43 * HALF                ; a gap: 22 cycles
    ctl w32 msb
    at now o0=0
    at +2 oe0=1
next:
    pull block
    mov isr, osr
    ldi c, 199                       ; the tag wakes up
    sync
    call field
    at +p1
    at +p1/4                         ; the first gap is longer
    mov osr, isr
    ldi y, 2
    call bits
    jeq 0/1 plain
    pull block
    ldi y, 32
    call bits
plain:
    mov osr, isr
    shl osr
    shl osr
    ldi y, 1
    call bits
    pull block
    ldi y, 32
    call bits
    mov osr, isr
    shl osr
    shl osr
    shl osr
    ldi y, 3
    call bits
    ldi c, 699                       ; it needs the field for 5.6 ms to program itself
    call field
    at +p1
    at +p1
    jmp next

field:
    at +p0 o0=1
    at +p0 o0=0 loop field
    ret

bits:                                ; Y bits of OSR
    ldi c, 23                        ; a 0: 24 cycles
    jmp !ob burst
    ldi c, 53                        ; a 1: 54 cycles
burst:
    at +p0 o0=1
    at +p0 o0=0 loop burst
    shl osr
    sub y, 1
    at +p1
    jmp !yz bits
    ret
