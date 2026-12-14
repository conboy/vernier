; Setup and hold margin of a flip-flop outside the chip (D on uio0, CLK on uio1,
; Q on uio2). One shot per queued word f = 0..63; pushes 1 if Q took the 1.
;   HOLD = 0: D rises, CLK rises f/64 cycles later
;   HOLD = 1: CLK rises, D falls f/64 cycles later
; One instruction moves both pins: o0 goes through the output line, o1 stays on
; the clock grid. Which pad gets the line is only a matter of the pin map.
.def HOLD = 0
.if HOLD
.pin o0 = uio0
.pin o1 = uio1
.else
.pin o0 = uio1
.pin o1 = uio0
.endif
.pin i0 = uio2
    ctl fineout
    at +0 o0=0 o1=0
    at +2 oe0=1 oe1=1
shot:
    pull block
    ldi isr, 0
    sync +8
    at +0 o0=0 o1=0          ; clock in a 0 first
.if HOLD
    at +16 o1=1
    at +16 o1=0
    at +16 o0=1
    add t, osr
    at +16 o1=1 o0=0
.else
    at +16 o0=1
    at +16 o0=0
    add t, osr
    at +16 o0=1 o1=1
.endif
    at +16 in
    push isr
    jmp shot
