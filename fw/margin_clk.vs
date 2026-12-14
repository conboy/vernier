; Clock side of fw/margin_d.vs. Queue the delay of the clock edge; pushes 1 if
; the part took a 1, that is if it was given enough setup or hold time.
.pin o0 = uio1               ; CLK
.pin i0 = uio1
.pin i1 = uio2               ; Q
    ctl fineout finein msb
    at now o0=0
    at +2 oe0=1
shot:
    pull block
    ldi isr, 0
    wait f3 high
    sync +8
    at +0 o0=0
    at +20 o0=1
    at +20 o0=0
    add t, osr
    at +32 o0=1
    at +16 in i1
    push isr
    wait f3 low
    jmp shot
