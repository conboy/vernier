; I2C controller with clock stretching.
; Queue words {byte[7:0], ack, 00000, stop, start}: nine bits go out MSB first.
;   write: byte, ack=1 (released, the target pulls it low)
;   read:  byte=0xff, ack=0 to continue or 1 for the last byte
; Pushes the nine bits seen on the wire: {byte, ack}.
.def SCL_HZ = 400e3
.def CLK_HZ = 60e6
.def HALF = CLK_HZ / SCL_HZ / 2
.pin o0 = uio4 od            ; SDA
.pin o1 = uio5 od            ; SCL
.pin i0 = uio4
.pin i1 = uio5
    ctl w16 msb
    ldi p0, HALF
    at now oe0=1 oe1=1
next:
    pull block sync
    mov y, osr
    mov x, osr
    and x, 1
    jmp xz bits
    at +12 o0=1              ; start, or repeated start
    at +p0 o1=1
    wait i1 high stamp
    at +p0 o0=0
    at +p0 o1=0
bits:
    ldi isr, 0
    ldi c, 8
bit:
    at +p0/2 out
    at +p0/2 o1=1
    wait i1 high stamp       ; a target may stretch: the high time starts when SCL is high
    at +p0 o1=0 in loop bit
    push isr
    and y, 2
    jmp yz next
    at +p0/2 o0=0            ; stop
    at +p0/2 o1=1
    wait i1 high stamp
    at +p0 o0=1
    at +p0
    jmp next
