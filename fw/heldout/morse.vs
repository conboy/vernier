; Morse key. Queue characters (ASCII, upper case); 32 is the space between words.
; Memory from byte address 1024 on holds the alphabet, one byte per code from 0 to 95:
; the elements, first one in bit 0, dash = 1, with a 1 above the last one.
.def UNIT_MS = 60            ; 20 words per minute
.def MS = 60000
.pin o0 = uio0
    ldi p0, MS
    ctl w8 lsb
    at now o0=0
    at +4 oe0=1
next:
    pull block sync
    mov x, osr
    mov isr, osr
    jeq 32 space
    add x, 1024
    ld
    mov y, osr
element:
    at +20 o0=1
    ldi c, UNIT_MS - 2
    jmp !ob key
    ldi c, 3 * UNIT_MS - 2
key:
    at +p0 loop key
    at +p0 o0=0
    ldi c, UNIT_MS - 1
gap:
    at +p0 loop gap
    shr y
    mov osr, y
    mov isr, y
    jne 1 element
    ldi c, 2 * UNIT_MS - 1   ; three units between letters
    jmp rest
space:
    ldi c, 4 * UNIT_MS - 1   ; seven between words
rest:
    at +p0 loop rest
    jmp next
