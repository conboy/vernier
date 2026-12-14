; CAN 2.0A/B transmitter, for a transceiver's TXD/RXD pins.
; The host writes the frame, start-of-frame to end of data, left-aligned into
; data memory and queues {byte address[23:8], bits - 1[7:0]}. This engine adds
; bit stuffing and the CRC, arbitrates, retries until it wins, and pushes
;   1: sent and acknowledged   2: nobody acknowledged   3: bit error
; Flag f0 is set while it owns the bus, so that fw/can_rx.vs on the next
; engine does not acknowledge its own node.
.def BIT = 120               ; 500 kbit/s at 60 MHz
.pin o0 = uio0               ; TXD
.pin i0 = uio1               ; RXD
    ldi p0, BIT
    ldi p1, BIT * 3 / 4      ; sample point
    ldi p2, BIT / 4
    ldi p3, BIT * 11
    ldi polyh, 0x8B32        ; x^15+x^14+x^10+x^8+x^7+x^4+x^3+1, left-aligned
    ldi polyl, 0
    at now oe0=1
next:
    pull block
    mov y, osr
busy:
    wait i0 high
    sync
    wait i0 low else +p3 go  ; eleven recessive bits: the bus is free
    jmp busy
go:
    flag +f0
    mov c, y
    and c, 255
    mov x, y
    shr x
    shr x
    shr x
    shr x
    shr x
    shr x
    shr x
    shr x
    ctl w32 msb same lim5    ; stuffing off: forget the last run
    ldi crc, 0
    ldi sticky, 4            ; clear `mismatch`
    ctl w32 msb same lim5 stuff crc
    ld word inc
    sync +4
bit:
    jmp mismatch lost
    jmp !oe full
    ld word inc
full:
    at +p2 out
    at +p1 in loop bit       ; a stuff bit does not count as a pass
    mov osr, crc
    ctl w32 msb same lim5 stuff
    ldi c, 14
crcbit:
    jmp mismatch error
    at +p2 out
    at +p1 in loop crcbit
    ctl w32 msb
    at +p2 o0=1              ; CRC delimiter
    at +p1
    at +p2
    at +p1 in                ; ACK slot
    flag -f0
    ldi isr, 1
    jmp !last report
    ldi isr, 2
report:
    push isr
    jmp next
lost:                        ; sent recessive, saw dominant: somebody else has priority
    at now o0=1
    flag -f0
    jmp !last busy
error:
    at now o0=1
    flag -f0
    ldi isr, 3
    jmp report
