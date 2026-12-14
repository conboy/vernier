; PS/2 device (keyboard side), device to host. Queue 11-bit frames as the wire
; carries them, LSB first: start 0, data, odd parity, stop 1.
; The host may hold the clock low to inhibit; the frame waits for it.
.def US = 60
.pin o0 = uio4 od            ; DATA
.pin o1 = uio5 od            ; CLK
.pin i0 = uio5
    ctl w16 lsb
    ldi p0, 20 * US          ; a quarter of an 80 us bit (12.5 kHz)
    at now oe0=1 oe1=1
next:
    pull block
    ldi c, 10
ready:
    wait i0 high
    sync
    wait i0 low else +p0 bit ; idle for 20 us?
    jmp ready
bit:
    at +p0 out
    at +p0 o1=0
    at +p0
    at +p0 o1=1 loop bit
    at +p0 o0=1
    jmp next
