; LPC bus, the host's side: I/O and memory cycles of one byte, 5 MHz. The clock runs while there is something to do.
; Queue cycle type (0 I/O read, 2 I/O write, 4 memory read, 6 memory write) | data << 8, then the address.
; Pushes the device's SYNC digit << 4 (0: ready, 0xf0: nobody there), then the byte read (0xff after a write).
.def HALF = 6
.pin o0 = uio0                       ; LAD0-3
.pin b1 = uio1
.pin b2 = uio2
.pin b3 = uio3
.pin i0 = uio0
.pin i1 = uio1
.pin i2 = uio2
.pin i3 = uio3
.pin o1 = uo0                        ; LCLK
.pin o2 = uo1                        ; LFRAME#
    ldi p0, HALF
    at now o1=0
    at +2 oe1=1 oe2=1
next:
    pull block
    mov isr, osr
    mov y, osr
    ldi c, 7
down:
    shr y
    at now loop down
    or y, 0xf00                      ; a write: two digits of data, then 1111 to turn the bus round
    ldi x, 2
    jeq 2/2 write
    ldi y, 15                        ; a read: only the 1111
    ldi x, 0
write:
    pull block
    ldi c, 6                         ; memory: 8 digits of address
    jeq 4/4 memory
    ldi c, 15
up:
    shl osr
    at now loop up
    ldi c, 2                         ; I/O: 4 digits
memory:
    mov crc, osr
    mov osr, isr
    shl osr
    shl osr
    shl osr
    shl osr
    ctl w32 lsb x4                   ; (also decides how much of crc can be read back)
    sync
    at +10 oe0=1
    at +p0 o1=0 o2=0 out             ; START
    at +p0 o1=1
    at +2 o2=1                       ; LFRAME# has been seen
    at +p0-2 o1=0 out                ; cycle type
    mov osr, crc
    at +p0 o1=1
    ctl w32 msb x4
addr:
    at +p0 o1=0 out
    at +p0 o1=1 loop addr
    mov c, x
    at +p0 o1=0 out                  ; last digit of the address
    mov osr, y
    at +p0 o1=1
    ctl w32 lsb x4
tail:
    at +p0 o1=0 out
    at +p0 o1=1 loop tail
    at +p0 o1=0                      ; turnaround: let go
    at +2 oe0=0
    ctl w8 lsb x4
    at +p0-2 o1=1
    at +2
ready:
    at +p0-2 o1=0
    at +p0 o1=1
    at +2 in                         ; what was on the wires just before the clock edge
    jeq 0x40/0xc0 ready              ; 01xx: the device needs more time
    at +p0-2 o1=0
    push isr
    at +p0 o1=1
    at +2 in
    at +p0-2 o1=0
    at +p0 o1=1
    at +2 in
    push isr
    at +p0-2 o1=0                    ; the device turns the bus round
    at +p0 o1=1
    at +p0 o1=0
    at +p0 o1=1
    at +p0 o1=0
    jmp next
