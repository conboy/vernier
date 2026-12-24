; RC-6 (mode 0) infrared remote control, the envelope as a receiver module puts it out (low = light).
; Queue two words per key: {address[15:8], command[7:0]} and how many frames.
.def US = 60
.pin o0 = uio0
    ldi p0, US * 4000 / 9            ; the unit: 16 periods of 36 kHz
    ldi p1, US * 8000 / 9
    ctl w16 msb
    at now oe0=1
    ldi y, 0                         ; toggle bit
next:
    pull block
    mov isr, osr
    xor y, -1
    pull block sync
    mov x, osr
frame:
    ldi c, 4
    at +20 o0=0                      ; leader: six units of light, two without
leader:
    at +p0 loop leader
    at +p0 o0=1
    ldi osr, 0x8000                  ; start bit 1, mode 000
    at +p1 outn
    at +p0 out
    ldi c, 2
mode:
    at +p0 outn
    at +p0 out loop mode
    mov osr, y                       ; the toggle bit is twice as long
    at +p0 outn
    at +p1 out
    mov osr, isr
    at +p1 outn
    at +p0 out
    ldi c, 14
bit:
    at +p0 outn
    at +p0 out loop bit
    at +p0 o0=1
    ldi c, 193                       ; about 106 ms per frame
gap:
    at +p0 loop gap
    sub x, 1
    jmp !xz frame
    jmp next
