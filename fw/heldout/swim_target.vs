; The STM8's end of SWIM. The 1024 bytes from byte address 1024 on stand for its memory; addresses count modulo 1024.
.pin o0 = uio0 od
.pin i0 = uio0
    ldi p0, 15
    ldi p1, 135
    ldi p2, 82.5
    ctl w8 msb
    at now o0=1
    at +2 oe0=1
asleep:                              ; until nine rising edges came, none more than 1.1 ms after the last
    ldi p3, 65500
    ldi c, 7
    wait i0 rise stamp
edge:
    wait i0 rise stamp else +p3 asleep
    at +10 loop edge
    ldi p3, 960
    at +p3 o0=0                      ; 128 clocks low: this is how fast mine runs
    at +p3 o0=1
command:
    ldi c, 4
    call receive
    jeq 0/7 command                  ; a reset
    mov crc, isr
    ldi c, 9
    call receive
    mov y, isr                       ; how many bytes
    ldi c, 9
    call receive                     ; bits 23 to 16 of the address
    ldi c, 9
    call receive
    mov x, isr
    ldi c, 9
    call receive
    and x, 3
    shl x
    shl x
    shl x
    shl x
    shl x
    shl x
    shl x
    shl x
    mov osr, isr
    add x, osr
    add x, 1024
    mov isr, crc
    jeq 1/1 give
take:
    ldi c, 9
    call receive
    st inc
    sub y, 1
    jmp !yz take
    jmp command
give:
    ld inc
    ldi c, 7
    ldi p3, 0
    sync
    at +p0 o0=0                      ; a 1 from the target
    at +p0 o0=1
    at +p1
bit:
    at +p0 o0=0
    jmp !ob zero
    add p3, 1 / 64
zero:
    at +p0 out
    at +p1 o0=1 loop bit
    mov isr, p3
    at +p0 o0=0
    jeq 0/1 even
    at +p0 o0=1
    at +p1
    jmp sent
even:
    at +p0
    at +p1 o0=1
sent:
    wait i0 fall stamp               ; the programmer acknowledges
    at +p2
    at +p2
    sub y, 1
    jmp !yz give
    jmp command

receive:                             ; c + 1 bits, the last one parity (not checked); acknowledge
    ldi isr, 0
rbit:
    wait i0 fall stamp
    at +p2 in loop rbit
    at +p2
    at +p0 o0=0
    at +p0 o0=1
    at +p1
    shr isr
    ret
