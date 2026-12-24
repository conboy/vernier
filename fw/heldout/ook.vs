; On-off keying as in Oregon Scientific weather sensors, version 3: 1024 bit/s, Manchester code.
; Queue 15 nibbles in two words, nibble 0 in [3:0]: sensor type, channel, rolling code, readings.
; Preamble, sync and the checksum over the nibbles are made here.
.def BIT = 60e6 / 1024
.pin o0 = uio0
    ldi p0, BIT / 2
    ctl w32 lsb inv                  ; a 1 is on, then off
    at now o0=0
    at +4 oe0=1
next:
    ldi x, 1024
    pull block
    mov isr, osr
    st word inc
    pull block
    mov isr, osr
    st word
    ldi x, 1024
    ldi y, 0
sum:
    ld
    and osr, 15
    add y, osr
    ld inc
    shr osr
    shr osr
    shr osr
    shr osr
    add y, osr
    mov isr, x
    jne 1032/255 sum
    sync
    mov osr, -1
    ldi c, 23
    call bits
    ldi osr, 10
    ldi c, 3
    call bits
    ldi x, 1024
    ld word inc
    ldi c, 31
    call bits
    ld word
    ldi c, 27
    call bits
    mov osr, y
    ldi c, 7
    call bits
    at +p0 o0=0
    ldi c, 39                        ; twenty bit times of silence
quiet:
    at +p0 loop quiet
    jmp next

bits:                                ; c + 1 bits of OSR
    at +p0 outn
    at +p0 out loop bits
    ret
