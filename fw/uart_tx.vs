; UART transmitter, 8N1. Queue one byte per word.
; BIT is the bit time in clock cycles and need not be a whole number.
.def BIT = 520.8333          ; 115200 baud at 60 MHz
.pin o0 = uio0
    ctl w8 lsb fineout
    ldi p0, BIT
    at now oe0=1
next:
    pull block sync
    at +6 o0=0               ; start bit
    ldi c, 7
bit:
    at +p0 out loop bit
    at +p0 o0=1              ; stop bit
    at +p0
    jmp next
