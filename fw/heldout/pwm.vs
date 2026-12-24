; Pulse-width modulation with edges on the delay line. Queue two words per cycle, high time and
; low time in 1/64 clock; without new words the last cycle repeats. The words of a pair may come at any time:
; both are used from the first cycle on that begins after the second one.
.pin o0 = uio0
    ctl w32 lsb
    flag -f0                         ; f0: a high time waits for its low time
    at now o0=0
    at +4 oe0=1
    pull block
    mov p2, osr
    pull block sync
    mov p3, osr
    ctl w32 lsb fineout
    at +40 o0=1
cycle:
    jmp txe same
    pull
    jmp f0 pair
    mov p0, osr
    flag +f0
    jmp same
pair:
    mov p2, p0
    mov p3, osr
    flag -f0
same:
    at +p2 o0=0
    at +p3 o0=1
    jmp cycle
