; DALI, the other end: a lamp with a short address. It takes a level, OFF and RECALL MAX LEVEL, one to all lamps
; as well, and answers QUERY ACTUAL LEVEL.
.def ADDRESS = 0
.def TE = 25000
.pin o0 = uio0 od
.pin i0 = uio0
    ldi p0, TE
    ldi p1, 2 * TE
    ctl w8 msb
    ldi y, 0                         ; the level
    at now o0=1
    at +2 oe0=1
idle:
    sync
    wait i0 fall stamp
    at +p0/2
    at +p0                           ; the second half of the start bit
    ldi isr, 0
    ldi c, 7
address:
    at +p1 in loop address
    mov x, isr
    ldi isr, 0
    ldi c, 7
command:
    at +p1 in loop command
    mov osr, isr
    mov isr, x
    at +p1
    jeq 0xFE/0xFE mine
    jne {ADDRESS << 1}/0xFE idle
mine:
    jeq 0/1 level
    mov isr, osr
    jeq 0/255 off
    jeq 0xA0/255 query
    jne 5/255 idle
    ldi y, 254
    jmp idle
off:
    ldi y, 0
    jmp idle
level:
    mov isr, osr
    jeq 255/255 idle                 ; 255: leave it
    mov y, osr
    jmp idle
query:
    ldi c, 9
pause:
    at +p0 loop pause
    mov osr, y
    ldi c, 7
    at +p0 o0=0
    at +p0 o0=1
bit:
    at +p0 outn
    at +p0 out loop bit
    at +p0 o0=1
    jmp idle
