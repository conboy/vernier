; DCF77 time signal, as a receiver module puts it out: one bit per second, a pulse of
; 100 ms for 0 and 200 ms for 1, none in second 59.
; Queue four words per minute, BCD as in a clock chip, bit 0 first:
;   {leap, CET, CEST, change, call, weather[13:0]}, minutes, hours, {year, month, weekday, day}.
; Start bits and the three parities are made here.
.def MS = 60000
.pin o0 = uio0
    ldi p0, MS
    ctl w32 lsb
    at now o0=0
    at +4 oe0=1
minute:
    pull block sync
    shl osr                  ; second 0 is a 0
    ldi x, 20
    call field
    ldi osr, 1               ; second 20 is a 1
    ldi x, 1
    call field
    pull block
    ldi x, 7
    call field
    mov osr, y
    ldi x, 1
    call field
    pull block
    ldi x, 6
    call field
    mov osr, y
    ldi x, 1
    call field
    pull block
    ldi x, 22
    call field
    mov osr, y
    ldi x, 1
    call field
    ldi c, 999               ; second 59
gap:
    at +p0 loop gap
    jmp minute

field:                       ; x bits of OSR; their parity ends up in y
    ldi y, 0
second:
    ldi c, 98
    jmp !ob mark
    ldi c, 198
    add y, 1
mark:
    at +p0 o0=1
high:
    at +p0 loop high
    at +p0 o0=0
    ldi c, 898
    jmp !ob low
    ldi c, 798
low:
    at +p0 loop low
    shr osr
    sub x, 1
    jmp !xz second
    ret
