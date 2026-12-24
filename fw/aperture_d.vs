; A flip-flop outside the chip, measured without the host: the data side. Runs in step with aperture_clk.vs.
; Every 256 clocks D goes to NEW at the same instant, and back again half way to the next one.
.def NEW = 1
.pin o0 = uio0               ; D
    ctl fineout
    ldi p0, 128
    at now o0={1 - NEW}
    at +2 oe0=1
    wait f3 high stamp       ; both engines take the same instant from this
shot:
    at +p0 o0={1 - NEW}
    at +p0 o0={NEW}          ; the edge under test
    jmp shot
