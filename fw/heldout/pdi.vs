; The program and debug interface of AVR XMEGA parts, the programmer's side, 2.5 MHz. The clock never stops.
; Put the bytes to send at byte address 1024, then queue how many bytes come back, then how many go out.
; The answer is stored behind them. Pushes how many of its bytes are missing (0: it is complete; a wrong parity or stop
; bit ends it, and so do 256 clocks without a start bit).
.def HALF = 12
.pin o0 = uio0                       ; PDI_DATA
.pin i0 = uio0
.pin o1 = uio1                       ; PDI_CLK, on the RESET pin
    ldi p0, HALF
    ldi polyh, 0
    ldi polyl, 1                     ; even parity, lsb first
    at now oe0=1 oe1=1
main:
    call get
    mov p1, osr                      ; bytes to come back
    call get
    mov y, osr                       ; bytes to send
    ldi x, 1024
    at +p0 o1=0
    ctl w8 lsb crc
    at +p0 o1=1
byte:
    ld inc
    ldi crc, 0
    ldi c, 7
    at +p0 o1=0 o0=0                 ; start bit
    at +p0 o1=1
bit:
    at +p0 o1=0 out
    at +p0 o1=1 loop bit
    mov osr, crc
    at +p0 o1=0 out                  ; parity
    at +p0 o1=1
    at +p0 o1=0 o0=1                 ; two stop bits
    at +p0 o1=1
    at +p0 o1=0
    sub y, 1
    at +p0 o1=1
    jmp !yz byte
    mov y, p1
    jmp yz none
    at +p0 o1=0
    ctl w8 lsb crc on_in
    at +p0 o1=1
    at +2 oe0=0
    at +p0-2 o1=0
answer:
    ldi c, 255
hunt:                                ; the start bit comes after the device's guard time
    ldi crc, 0
    at +p0 o1=1
    at +2 in
    jmp !last begin
    at +p0-2 o1=0 loop hunt
    jmp over
begin:
    ldi c, 7
ibit:
    at +p0-2 o1=0
    at +p0 o1=1
    at +2 in loop ibit
    st inc
    at +p0-2 o1=0
    at +p0 o1=1
    at +2 in                         ; parity: the sum of all nine bits is even
    mov isr, crc
    at +p0-2 o1=0
    jne 0/1 over
    at +p0 o1=1
    at +2 in                         ; first stop bit
    at +p0-2 o1=0
    jmp !last over
    at +p0 o1=1                      ; second stop bit
    at +p0 o1=0
    sub y, 1
    jmp !yz answer
over:
    at +p0 o1=1
    push y
    at +p0 o1=0
    at +2 oe0=1
    at +p0-2 o1=1
    jmp main
none:
    push y
    at +p0 o1=0
    at +p0 o1=1
    jmp main
get:                                 ; the next word, while the clock goes on
    at +p0 o1=0
    at +p0 o1=1
    jmp txe get
    pull
    ret
