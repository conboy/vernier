; Maple Bus, the controller ports of the Dreamcast, 2 Mbit/s on two lines that take turns as clock and data.
; The console (DEVICE = 0): put a frame at byte address 1024 (as it goes out: size, sender, recipient, command, data),
; queue its end address. Sends it with its checksum and pushes the end address of the answer, which begins at 1536 and
; has its checksum behind it; 0 if none came within a millisecond or its checksum is wrong.
; A controller (DEVICE = 1): answers a request for its description (command 1) with the frame at 1536, one for its state
; (command 9) with the frame at 1792. Their end addresses are at 1528 and 1532.
.def BIT = 30
.def DEVICE = 0
.def PORT = 0x20                     ; the controller's address
.pin o0 = net0                       ; not used: `out` only shifts and feeds the checksum
.pin o1 = uio0                       ; SDCKA
.pin o2 = uio1                       ; SDCKB
.pin i0 = uio0
.pin i1 = uio1
    ldi p0, BIT / 2
    ldi p1, 60000
    ldi polyh, 0x0100                ; x^8 + 1: the "CRC" is the XOR of all bytes
    ldi polyl, 0
main:
.if DEVICE
    ldi x, 1024
    jmp listen
none:
    jmp main
.else
    pull block
    mov y, osr
    ldi x, 1024
    jmp send
none:
    ldi x, 0
done:
    push x
    jmp main
.endif

send:                                ; from x to y, then the checksum
    ctl w8 msb crc
    ldi crc, 0
    at now o1=1 o2=1
    at +2 oe1=1 oe2=1
    at +p0 o1=0                      ; start: four pulses of B while A is low
    ldi c, 3
four:
    at +p0 o2=0
    at +p0 o2=1 loop four
    at +p0 o1=1
sbyte:
    ld inc
    call byte
    jmp !xy sbyte
    mov osr, crc
    call byte
    at +p0 o1=1                      ; end: two pulses of A while B is low
    at +p0 o1=0
    at +p0 o1=1
    at +p0 o1=0
    at +p0 o1=1
    at +p0 o2=1
    at +2 oe1=0 oe2=0
.if DEVICE
    jmp main
.else
    ldi x, 1536
.endif

listen:                              ; a frame into memory from x on
    ctl w8 msb crc on_in
    sync
idle:
.if DEVICE
    wait i0 fall stamp
.else
    wait i0 fall stamp else +p1 none
.endif
    ldi y, 0
pulses:
    either i0 rise / i1 fall -> pulse stamp
    sub y, 4
    jmp !yz idle                     ; some other pattern
    ldi crc, 0
rbyte:
    ldi c, 3
rpair:
    wait i0 fall stamp               ; A falls: the bit is on B
    at +4 in i1
    either i1 fall / i0 fall -> end stamp
    at +4 in i0 loop rpair           ; B falls: the bit is on A
    st inc
    jmp rbyte
pulse:
    add y, 1
    jmp pulses
end:                                 ; A fell twice
    mov isr, crc
    jne 0/0xff none
.if DEVICE
    ldi x, 1026
    ld inc
    mov isr, osr
    jne PORT/0xff none
    ld
    mov isr, osr
    ldi x, 1528
    ld word
    mov y, osr
    ldi x, 1536
    jeq 1/0xff answer
    ldi x, 1532
    ld word
    mov y, osr
    ldi x, 1792
    jne 9/0xff none
answer:
    ldi c, 40
    sync
pause:                               ; 10 us
    at +p0 loop pause
    jmp send
.else
    jmp done
.endif

byte:                                ; eight bits from osr
    ldi c, 3
pair:
    jmp ob high1
    at +p0 o1=1 o2=0
    jmp fall1
high1:
    at +p0 o1=1 o2=1
fall1:
    at +p0 o1=0 out                  ; A falls: the bit is on B
    jmp ob high2
    at +p0 o1=0 o2=1
    jmp fall2
high2:
    at +p0 o1=1 o2=1
fall2:
    at +p0 o2=0 out loop pair        ; B falls: the bit is on A
    ret
