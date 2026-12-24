; Pulse-width modulation with edges on the delay line. Queue two words per cycle, high time and
; low time in 1/64 clock; without new words the last cycle repeats.
.pin o0 = uio0
    ctl w32 lsb
    at now o0=0
    at +4 oe0=1
    pull block
    mov p0, osr
    pull block sync
    mov p1, osr
    ctl w32 lsb fineout
    at +40 o0=1
cycle:
    mov p2, p0
    mov p3, p1
    jmp txe same
    pull
    mov p0, osr
    pull block
    mov p1, osr
same:
    at +p2 o0=0
    at +p3 o0=1
    jmp cycle
