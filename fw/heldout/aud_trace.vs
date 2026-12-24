; The front of the AUD port: takes branch addresses from its memory (byte address 1024 on; queue the end address) and
; passes on what has to be sent: only the digits up to the highest one that differs from the last address, rounded up to
; 1, 2, 4 or 8.
    ctl w32 lsb peer
    ldi crc, 0                       ; the last address; the listener starts with 0 as well
    ldi x, 1024
main:
    mov p1, x
    pull block
    mov p2, osr
next:
    mov x, p1
    mov y, p2
    jmp xy main
    ld word inc
    mov p1, x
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
