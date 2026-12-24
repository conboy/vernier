; I2S receiver; clock and word select come from outside. Samples go to memory from byte address 1024 on.
.pin i0 = uio0                       ; SCK
.pin i1 = uio1                       ; WS
.pin i2 = uio2                       ; SD
    ctl w32 msb
    ldi x, 1024
    wait i1 fall stamp
    wait i0 rise stamp               ; the last bit of the frame before
frame:
    ldi c, 31
bit:
    wait i0 rise stamp
    at +8 in i2 loop bit
    st word inc
    jmp frame
