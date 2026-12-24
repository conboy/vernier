; SWIM, the debug wire of STM8 microcontrollers, the programmer: low speed, SWIM clock 8 MHz.
; Queue 0 to wake the target up. Or queue 1 (read) or 2 (write), the number of bytes, and address << 8; the data
; is in memory from byte address 1024 on. Pushes 1 when it is done, 0 if the target did not acknowledge.
.pin o0 = uio0 od
.pin i0 = uio0
    ldi p0, 15                       ; 2 clocks: low this long is a 1
    ldi p1, 135                      ; 18 clocks
    ldi p2, 82.5                     ; the middle of a bit
    at now o0=1
    at +2 oe0=1
next:
    pull block
    mov crc, osr
    mov y, osr
    jmp !yz access
    ldi p3, 960                      ; 16 us low, then four periods of 1 ms and four of 0.5 ms
    sync
    at +20 o0=0
    at +p3 o0=1
    ldi p3, 30000
    ldi c, 3
slow:
    at +p3 o0=0
    at +p3 o0=1 loop slow
    ldi p3, 15000
    ldi c, 3
fast:
    at +p3 o0=0
    at +p3 o0=1 loop fast
    wait i0 fall stamp else +p3 failed
    wait i0 rise stamp               ; the target has answered
    jmp done
access:
    ctl w8 msb
    shl osr                          ; the command has three bits
    shl osr
    shl osr
    shl osr
    shl osr
    ldi c, 2
    call send
    pull block
    mov y, osr
    ldi c, 7
    call send
    ctl w32 msb
    pull block
    ldi c, 7
    call send
    ldi c, 7
    call send
    ldi c, 7
    call send
    ctl w8 msb
    ldi x, 1024
    mov isr, crc
    jeq 1/1 read
write:
    ld inc
    ldi c, 7
    call send
    sub y, 1
    jmp !yz write
done:
    ldi isr, 1
    push isr
    jmp next
read:
    ldi isr, 0
    ldi c, 9
rbit:                                ; a 1, eight bits, parity
    wait i0 fall stamp
    at +p2 in loop rbit
    at +p2
    at +p0 o0=0                      ; acknowledge
    at +p0 o0=1
    at +p1
    shr isr
    st inc
    sub y, 1
    jmp !yz read
    jmp done

send:                                ; a 0, c + 1 bits of OSR, parity; then the target acknowledges
    ldi p3, 0
    sync
    at +p0 o0=0
    at +p0
    at +p1 o0=1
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
    ldi isr, 0
    wait i0 fall stamp else +p1 failed
    at +p2 in
    jeq 0/1 failed
    at +p2
    ret
failed:
    ldi isr, 0
    push isr
    jmp next
