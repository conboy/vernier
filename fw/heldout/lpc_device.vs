; An LPC device: 256 bytes, both as I/O ports and as memory (from byte address 1024 on), no wait states. It has only the
; four LAD wires: START is their first change, and from there it counts the host's clocks, 12 cycles each.
.pin o0 = uio0
.pin b1 = uio1
.pin b2 = uio2
.pin b3 = uio3
.pin i0 = uio0
.pin i1 = uio1
.pin i2 = uio2
.pin i3 = uio3
next:
    ctl w32 msb x4
    ldi osr, 0
    at now out                       ; SYNC will be 0000: ready, but the outputs are off
    wait i0 fall stamp
    at +6 in                         ; START
    ldi c, 7
    at +12 in                         ; cycle type
    mov y, isr
    jeq 4/4 address
    ldi c, 3
address:
    at +12 in loop address
    and y, 2
    jmp !yz write
    mov x, isr
    and x, 255
    add x, 1024
    ld
    or osr, 0xf00                    ; after the data 1111, to turn the bus round
    ctl w32 lsb x4
    at +27 oe0=1                     ; SYNC
    at +12 out
    at +12 out
    at +12 out
    at +12 oe0=0
    jmp next
write:
    mov x, isr
    ctl w8 lsb x4
    at +12 in
    and x, 255
    add x, 1024
    at +12 in
    st
    mov osr, -1
    at +27 oe0=1                     ; SYNC
    at +12 out
    at +12 oe0=0
    jmp next
