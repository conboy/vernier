; RC-5 infrared remote control, the envelope as a receiver module puts it out (low = light).
; Queue two words per key: {~command[6], 0, address[4:0], command[5:0]} and how many frames.
; The start bit and the toggle bit, which changes with every key, are made here.
.def US = 60
.pin o0 = uio0
    ldi p0, US * 8000 / 9            ; half a bit: 32 periods of 36 kHz
    ctl w16 msb inv
    at now oe0=1
    ldi y, 0x2800
next:
    pull block
    xor y, 0x800
    mov isr, osr
    or isr, y
    pull block sync
    mov x, osr
frame:
    mov osr, isr                     ; 14 bits, to the top of the word
    shl osr
    shl osr
    ldi c, 13
bit:
    at +p0 outn
    at +p0 out loop bit
    at +p0 o0=1
    ldi c, 98                        ; one frame every 64 bit times
gap:
    at +p0 loop gap
    sub x, 1
    jmp !xz frame
    jmp next
