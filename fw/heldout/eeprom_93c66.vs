; A 93C66 EEPROM: 256 words of 16 bits, kept as words from byte address 1024 on.
; READ, WRITE, ERASE, EWEN and EWDS; not the two that change the whole memory.
.def BUSY = 60 * 50                  ; how long it programs (a real one: milliseconds)
.pin i0 = uio1                       ; SK
.pin i1 = uio0                       ; CS
.pin i2 = uio2                       ; SI
.pin o0 = uio3                       ; SO
    ctl w16 msb
    ldi p1, BUSY
    ldi p2, 0                        ; writing is off after power-up
idle:
    at now oe0=0
    wait i1 low
    wait i1 high
start:                               ; the first 1
    either i0 rise / i1 fall -> idle stamp
    at +6 in i2
    jeq 0/1 start
    ldi isr, 0
    ldi c, 1
op:
    either i0 rise / i1 fall -> idle stamp
    at +6 in i2 loop op
    mov y, isr
    ldi isr, 0
    ldi c, 7
address:
    either i0 rise / i1 fall -> idle stamp
    at +6 in i2 loop address
    mov x, isr
    shl x
    shl x
    add x, 1024
    mov isr, y
    jeq 2/3 read
    jeq 0/3 enable
    jeq 3/3 erase
    ldi isr, 0
    ldi c, 15
data:
    either i0 rise / i1 fall -> idle stamp
    at +6 in i2 loop data
store:
    mov y, p2
    jmp yz idle
    st word
    wait i1 fall stamp               ; programming begins when CS falls
    wait i1 rise else +p1 idle
    sync
    at +4 o0=0
    at +2 oe0=1                      ; busy
    at +p1 o0=1                      ; ready
    wait i1 low
    jmp idle
erase:
    ldi isr, 0xffff
    jmp store
enable:                              ; address 11xxxxxx: on, 00xxxxxx: off
    ldi p2, 0
    sub x, 1792
    jmp xn idle
    ldi p2, 1
    jmp idle
read:
    ld word
    sync
    at +4 o0=0                       ; a 0 comes before the word
    at +2 oe0=1
    ldi c, 15
bit:
    either i0 rise / i1 fall -> idle stamp
    at +8 out loop bit
    wait i1 low
    jmp idle
