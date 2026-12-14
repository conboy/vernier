; CAN 2.0A receiver: hard sync on start-of-frame, resynchronisation on every
; edge, destuffing, CRC check and acknowledge. Pushes the 19 header bits
; {SOF, ID[10:0], RTR, IDE, r0, DLC[3:0]}, the data in 32-bit words
; (a shorter last one right-aligned), then a status: 1 good, 2 CRC or stuffing error.
.def BIT = 120
.pin o0 = uio0               ; TXD, shared with fw/can_tx.vs (lows win)
.pin i0 = uio1               ; RXD
    ldi p0, BIT
    ldi p3, BIT * 11
    ldi polyh, 0x8B32
    ldi polyl, 0
    at now oe0=1
quiet:
    ctl w32 msb
    wait i0 high
    sync
    wait i0 low else +p3 idle
    jmp quiet
idle:
    ctl w32 msb finein same lim5
    wait i0 fall stamp
    ldi crc, 0
    ldi isr, 0
    ldi sticky, 2
    ldi c, 17
    ctl w32 msb finein same lim5 stuff crc on_in track gain2
    at +p0/2 in
head:
    at +p0 in loop head
    push isr
    mov x, isr
    and x, 15
    ldi isr, 0
    jmp xz check
    shl x
    shl x
    shl x
    mov y, x
    and y, 31
    sub x, 1
    mov c, x
    ctl w32 msb finein same lim5 stuff crc on_in track gain2 autopush
data:
    at +p0 in loop data
    jmp yz check             ; whole words have gone already
    push isr
check:
    ldi isr, 0
    ldi c, 14
crcbit:
    at +p0 in loop crcbit
    jmp !due nostuff
    at +p0 in                ; a stuff bit may follow the last CRC bit
nostuff:
    ctl w16 msb finein track gain2
    jmp stufferr bad
    mov x, crc               ; zero when the CRC matched
    jmp !xz bad
    at +p0                   ; CRC delimiter
    jmp f0 own
    at +p0/2 o0=0            ; ACK slot
    at +p0 o0=1
    at +p0/2                 ; ACK delimiter
    jmp good
own:
    at +p0                   ; somebody else's acknowledge
    at +p0
good:
    ldi isr, 1
    push isr
    jmp idle
bad:
    ldi isr, 2
    push isr
    jmp quiet
