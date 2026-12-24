; The front of the AUD port: takes branch addresses and passes on what has to be sent: only the digits up to the highest
; one that differs from the last address, rounded up to 1, 2, 4 or 8.
    ctl w32 lsb peer
    ldi crc, 0                       ; the last address; the listener starts with 0 as well
next:
    pull block
    mov isr, osr
    xor isr, crc
    mov crc, osr
    mov osr, isr
    ldi c, 15
half:
    shr osr
    at now loop half
    ldi y, 0x7b
    mov x, osr
    jmp !xz send
    ldi y, 0x3a
    mov x, isr
    and x, -256
    jmp !xz send
    ldi y, 0x19
    mov x, isr
    and x, 0xf0
    jmp !xz send
    ldi y, 0x08
send:
    jmp rxf send                     ; the port's queue is full
    push y peer
more:
    jmp rxf more
    push crc peer
    jmp next
