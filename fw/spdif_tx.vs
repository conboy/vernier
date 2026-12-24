; S/PDIF at 44.1 kHz from a 60 MHz clock: cells of 10.62925 clocks, one tap
; (about 0.4 ns) from where they belong. A period register counts in 1/64 clock,
; which is 400 ppm too coarse here, so three cells in eleven are one unit longer:
;   (8 * 680 + 3 * 681) / 11 = 680.2727 units,  wanted 680.2721.
; Queue NRZI cells, 32 per word, LSB first: a 0 is an edge (sw/vernier/spdif.py).
; With WORDS > 0 they come from this engine's own memory, byte address 1024 on.
.def WORDS = 0
.pin o0 = uio0
    ctl w32 lsb
    ldi p0, 680 / 64
    ldi p1, 681 / 64
    at now oe0=1
.if WORDS
    ldi x, 1024
    ldi y, WORDS
    ctl w32 lsb feed
.endif
    pull block sync
    ctl w32 lsb nrzi fineout autopull {"feed" if WORDS else ""}   ; after the first pull, which it would race
    at +20
cell:
    at +p0 out
    at +p0 out
    at +p1 out
    at +p0 out
    at +p0 out
    at +p0 out
    at +p1 out
    at +p0 out
    at +p0 out
    at +p0 out
    at +p1 out
    jmp cell
