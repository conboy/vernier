; 10BASE-T receiver behind a line receiver on uio2. Finds the start delimiter,
; then writes the frame into data memory from byte address BUF, 32 bits at a time,
; while the bits arrive. Needs fw/eth_carrier.vs on another engine, which raises
; f1 when the edges stop. Pushes the byte address after the last word, which may
; hold a few bits from after the frame; sw/vernier/eth.py finds the end by the FCS.
.def HALF = 3
.def BUF = 256
.pin i0 = uio2
    ldi p0, HALF             ; every edge falls on a multiple of half a bit
    ldi p1, 2 * HALF
    ldi p2, 8.5 * HALF
idle:
    ctl w8 lsb finein
    ldi isr, 0
    ldi x, BUF
    wait f1 low              ; carrier
    wait i0 edge stamp       ; alternating preamble: edges only in mid-bit
    at +p2                   ; so this is the second half of a bit
    ctl w8 lsb finein track gain2
hunt:
    at +p1 in
    jne 0xD5 hunt            ; start frame delimiter
    ctl w32 lsb finein track gain2
    at +p1 in
    ldi c, 30
first:
    at +p1 in loop first
word:
    st word inc
    at +p1 in
    jmp f1 end
    at +p1 in
    ldi c, 27
bits:
    at +p1 in loop bits
    at +p1 in
    ldi c, 1
    at +p1 in loop word
end:
    st word inc
    push x
    jmp idle
