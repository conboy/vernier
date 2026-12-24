; DMX512-A transmitter: 250 kbit/s, 8 data bits, 2 stop bits, 1 us of mark between slots.
; Slots, start code first, as bytes in this engine's memory from byte address 1024 on.
; Queue the number of slots to send a packet: break, mark, slots.
.def BIT = 240
.pin o0 = uio0
    ctl w32 lsb
    ldi p0, BIT
    ldi p1, 25 * BIT         ; 100 us of break (at least 92)
    ldi p2, 3 * BIT          ; and 16 us of mark (at least 12), with the bit time before a slot
    at now oe0=1
next:
    pull block
    mov c, osr
    sub c, 1
    mov y, osr               ; four slots per word
    add y, 3
    shr y
    shr y
    ldi x, 1024
    ctl w32 lsb feed
    pull block
    ctl w32 lsb feed autopull
    sync
    at +4 o0=0
    at +p1 o0=1
    at +p2
slot:
    at +p0 o0=0
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 out
    at +p0 o0=1
    at +p0
    at +p0/4 loop slot
    ctl w32 lsb
    jmp next
