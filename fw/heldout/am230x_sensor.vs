; The sensor's side of the AM2302/DHT22 one-wire link. Queue {humidity[31:16], temperature[15:0]}
; for every reading. Answers a start pulse of at least 0.5 ms; the checksum is made here.
.def US = 60
.pin o0 = uio0 od
.pin i0 = uio0
    ldi p0, 80 * US
    ldi p1, 26 * US
    ldi p2, 50 * US
    ldi p3, 44 * US                  ; a 1 is this much longer
    at now oe0=1
next:
    pull block
    mov isr, osr
    ldi x, 1024
    st word
    ldi y, 0                         ; add up its bytes
    ld inc
    add y, osr
    ld inc
    add y, osr
    ld inc
    add y, osr
    ld
    add y, osr
    ctl w32 msb
    ldi x, 1024
    ld word
start:
    sync
    wait i0 fall stamp               ; the host pulls for a millisecond
    ldi c, 9
low:
    at +p2 loop low
    jmp i0 start                     ; too short
    wait i0 rise stamp
    at +p1                           ; 26 us later the answer
    at +20 o0=0
    at +p0 o0=1
    at +p0 o0=0
    ldi c, 31
    call bits
    ctl w8 msb
    mov osr, y
    ldi c, 7
    call bits
    at +p2 o0=1
    jmp next

bits:                                ; c + 1 bits; the line is low already
    at +p2 o0=1
    jmp !ob zero
    at +p3
zero:
    shl osr
    at +p1 o0=0 loop bits
    ret
