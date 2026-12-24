; The clock side of fw/aperture_d.vs. Moves the clock edge across the data edge in steps of 1/64 clock and counts,
; for each step, in how many of SHOTS trials the part took the new value. The counts go to memory, from byte
; address 1024 on; pushes the end address when it is done.
.def FROM = -32              ; the first step: clock edge minus data edge, in 1/64 clock
.def STEPS = 96
.def SHOTS = 4096
.pin o0 = uio1               ; CLK
.pin i1 = uio2               ; Q
    ctl fineout msb
    ldi x, 1024
    ldi p1, 108
    ldi p3, 8 + FROM / 64
    at now o0=0
    at +2 oe0=1
    wait f3 high stamp
    at +52                   ; the times below count from the last data edge
step:
    ldi y, 0
    ldi c, SHOTS - 1
shot:
    at +p1 o0=1              ; 160: the old value is clocked in
    at +40 o0=0
    at +48                   ; 248
    add t, p3
    at +0 o0=1               ; the edge under test, near 256
    sub t, p3
    at +40 in i1             ; 288: what did it take?
    jmp last new
    jmp old
new:
    add y, 1
old:
    at +20 o0=0 loop shot    ; 308 = 52
    mov isr, y
    st word inc
    add p3, 1 / 64
    mov y, 1024 + 4 * STEPS
    jmp !xy step
    push x
wait:
    jmp wait
