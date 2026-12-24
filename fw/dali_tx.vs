; DALI control device: sends forward frames of any length (16 bits: DALI, 24 bits: DALI-2).
; Queue one word per frame: {start bit 1, frame} left-aligned, number of frame bits in 4:0.
; Manchester at 1200 bit/s, MSB first; a 1 is low then high, and the idle bus is high.
; o0 is the level of the bus: a transceiver that inverts needs the pin inverted.
.def CLK_HZ = 60e6
.def TE = CLK_HZ / 2400      ; half a bit, 416.67 us
.def GAP = 4 + 22            ; two stop bits, then 22 TE before another forward frame
.pin o0 = uio0
    ctl w32 msb fineout
    ldi p0, TE
    at now oe0=1             ; the level is already 1
next:
    pull block sync
    mov c, osr
    and c, 31                ; the start bit makes it one pass more than the frame has bits
bit:
    at +p0 outn              ; first half: the complement
    at +p0 out loop bit      ; second half: the bit
    at +p0 o0=1              ; stop bits: idle
    ldi c, GAP - 1
gap:
    at +p0 loop gap
    jmp next
