; NEC infrared remote control, with its 38 kHz carrier, as it drives the LED.
; Queue {repeats[23:16], command[15:8], address[7:0]}. The complements are made here; repeat
; codes follow every 110 ms.
.def US = 60
.pin o0 = uio0
    ldi p0, US * 1000 / 38 / 3       ; carrier: a third of the time on
    ldi p1, US * 1000 / 38 * 2 / 3
    ldi p2, US * (1125 - 21000 / 38) ; from the end of a burst of 21 cycles to the next one
    ldi p3, US * 562.5
    ctl w8 lsb
    at now o0=0
    at +4 oe0=1
next:
    pull block
    mov isr, osr
    ldi x, 1024
    st word                          ; to get at its bytes
    sync
    ldi c, 341                       ; 9 ms on
leader:
    at +p1 o0=1
    at +p0 o0=0 loop leader
    ldi c, 7                         ; 4.5 ms off
space:
    at +p3 loop space
    ld
    call byte
    ld inc
    xor osr, -1
    call byte
    ld
    call byte
    ld inc
    xor osr, -1
    call byte
    ldi c, 20
stop:
    at +p1 o0=1
    at +p0 o0=0 loop stop
    ld
    mov y, osr
    ldi c, 73                        ; until 110.25 ms after the leader began
repeat:
    jmp yz next
    sub y, 1
    at +p2
gap:
    at +p3 loop gap
    ldi c, 341
again:
    at +p1 o0=1
    at +p0 o0=0 loop again
    ldi c, 3                         ; 2.25 ms off
short:
    at +p3 loop short
    ldi c, 20
end:
    at +p1 o0=1
    at +p0 o0=0 loop end
    ldi c, 173
    jmp repeat

byte:                                ; eight bits of OSR, bit 0 first
    ldi y, 8
bit:
    ldi c, 20
burst:
    at +p1 o0=1
    at +p0 o0=0 loop burst
    at +p2
    jmp !ob zero
    at +p3
    at +p3
zero:
    shr osr
    sub y, 1
    jmp !yz bit
    ret
