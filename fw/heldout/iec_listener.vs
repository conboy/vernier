; Commodore's serial bus (IEC): a device that listens to everything. Pushes byte | EOI << 8 | command << 9.
.def US = 60
.pin o0 = uio0 od                    ; DATA
.pin i0 = uio1                       ; CLK
.pin i1 = uio2                       ; ATN
.pin i2 = uio0
    ldi p0, 20*US
    ldi p1, 200*US
    ldi p2, 60*US
    at now
    at +2 oe0=1
idle:
    wait i1 fall stamp
    at +p0 o0=0                      ; here I am
byte:
    wait i0 high stamp               ; the talker is ready
    at +p0 o0=1                      ; so are we
    ldi y, 0
    wait i0 low stamp else +p1 last
    jmp bits
last:
    at +p0 o0=0                      ; 200 us of silence: noted
    at +p2 o0=1
    ldi y, 0x100
    wait i0 low stamp
bits:
    ctl w8 lsb
    ldi c, 7
bit:
    wait i0 rise stamp
    at +p0/2 in i2 loop bit
    wait i0 low stamp
    jmp i1 data
    or y, 0x200
data:
    at +p0 o0=0                      ; got it
    or isr, y
    push isr
    jmp i1 more
    jne 0x3f/0xff byte
    wait i1 high stamp               ; UNLISTEN
    at +p0 o0=1
    jmp idle
more:
    jmp yz byte
    at +p2 o0=1                      ; that was the last one
    jmp idle
