; 1-Wire controller (DS18B20 and friends), standard speed. Queue words:
;   bit 8 set: reset; pushes 0 in bit 7 when a device answered with a presence pulse
;   otherwise: one byte, LSB first; pushes the byte seen on the wire (send 0xff to read)
.def US = 60                 ; clock cycles per microsecond
.pin o0 = uio7 od
.pin i0 = uio7
    ctl w8 lsb
    ldi p0, 6 * US
    ldi p1, 60 * US
    ldi p2, 500 * US
    at now oe0=1
next:
    pull block sync
    mov x, osr
    and x, 256
    ldi isr, 0
    jmp !xz reset
    ldi c, 7
    sync
bit:
    at +4 o0=0               ; slot starts
    at +p0 out               ; 1: let go after 6 us, 0: hold
    at +p0 in                ; sample at 12 us
    at +p1 o0=1              ; 72 us slot
    at +p0 loop bit
    push isr
    jmp next
reset:
    sync
    at +4 o0=0
    at +p2 o0=1              ; 500 us low (at least 480)
    at +p1
    at +p0 in                ; presence at 66 us
    at +p2
    push isr
    jmp next
