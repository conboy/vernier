; Setup and hold margin of a flip-flop outside the chip, D side. Runs with
; fw/margin_clk.vs on another engine: both lines place edges in 1/64 clock, so D
; can move any amount before or after CLK. Queue the delay of the D edge, set f3.
;   HOLD = 0: D goes 0 -> 1 near the clock edge    HOLD = 1: 1 -> 0
; The engine's STAMP register keeps the time D really moved at the pad.
.def HOLD = 0
.pin o0 = uio0               ; D
.pin i0 = uio0
    ctl fineout finein
    at now o0=0
    at +2 oe0=1
shot:
    pull block
    wait f3 high             ; both engines leave this in the same clock
    sync +8
    at +0 o0=0               ; a 0 is clocked in first
    at +40 o0={HOLD}
    add t, osr
    at +32 o0={1 - HOLD}     ; the edge under test
    wait f3 low
    jmp shot
