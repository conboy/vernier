; MDIO, IEEE 802.3 clause 22, the station's side, 2.5 MHz.
; Queue op << 30 | phy << 25 | register << 20 | data, op = 1 to write, 2 to read.
; A read pushes the register; bit 16 is set if nobody answered.
.def HALF = 12
.pin o0 = uio1                       ; MDIO
.pin i0 = uio1
.pin o1 = uio0                       ; MDC
    ldi p0, HALF
    at now o1=0
    at +2 oe1=1
next:
    pull block
    mov isr, osr
    ctl w32 msb
    ldi y, 0
    jmp !ob preamble
    ldi y, 1                         ; it is a read
preamble:
    mov osr, -1
    ldi c, 31
    sync
    at +4 oe0=1
ones:
    at +p0 o1=0 out
    at +p0 o1=1 loop ones
    at +p0 o1=0 o0=0                 ; start: 0 1
    at +p0 o1=1
    at +p0 o1=0 o0=1
    mov osr, isr
    ldi c, 11
    at +p0 o1=1
head:                                ; operation, PHY, register
    at +p0 o1=0 out
    at +p0 o1=1 loop head
    jmp !yz read
    at +p0 o1=0 o0=1                 ; turnaround: 1 0
    mov osr, isr
    ctl w16 msb
    at +p0 o1=1
    at +p0 o1=0 o0=0
    ldi c, 15
    at +p0 o1=1
data:
    at +p0 o1=0 out
    at +p0 o1=1 loop data
    at +p0 o1=0
    at +p0 oe0=0
    jmp next
read:
    at +p0 o1=0
    at +2 oe0=0                      ; turnaround: let go, then the PHY drives a 0
    ldi isr, 0
    ldi c, 16
    at +p0-2 o1=1
bit:
    at +p0 o1=0
    at +p0 o1=1 in loop bit
    push isr
    at +p0 o1=0
    jmp next
