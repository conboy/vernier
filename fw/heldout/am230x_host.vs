; The host's side of the AM2302/DHT22 link. Queue any word for a reading; pushes
; {humidity, temperature} and 1 if the checksum is right, else 0; only 2 if nobody answers.
.def US = 60
.pin o0 = uio0 od
.pin i0 = uio0
    ldi p0, 200 * US
    ldi p2, 50 * US
    ldi p3, 45 * US                  ; between 26 us (0) and 70 us (1)
    at now oe0=1
next:
    pull block sync
    ctl w32 msb
    at +20 o0=0
    ldi c, 19
low:
    at +p2 loop low
    at +20 o0=1
    wait i0 fall stamp else +p0 nobody
    wait i0 rise stamp else +p0 nobody
    wait i0 fall stamp else +p0 nobody
    ldi c, 31
word:
    wait i0 rise stamp else +p0 nobody
    at +p3 in loop word
    push isr
    ldi x, 1024
    st word
    ldi y, 0
    ld inc
    add y, osr
    ld inc
    add y, osr
    ld inc
    add y, osr
    ld inc
    add y, osr
    ctl w8 msb
    ldi c, 7
sum:
    wait i0 rise stamp else +p0 nobody
    at +p3 in loop sum
    ldi x, 1
    xor isr, y
    jeq 0 good
    ldi x, 0
good:
    push x
    jmp next
nobody:
    ldi x, 2
    push x
    jmp next
