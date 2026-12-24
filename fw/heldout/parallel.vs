; Eight data lines and a clock out of two engines, 10 MByte/s. This program runs on both, and each owns half of the lines.
; Both hold the same bytes (from byte address 1024 on). Each puts its half of a byte on its pads and lets the other half
; pass by while the clock is not looking. Data is stable from two cycles before the rising clock edge to two after it.
; Queue the number of words in engine 0.
.def FIRST = 1                       ; 1 in engine 0
.if FIRST
.pin o0 = uio0
.pin b1 = uio1
.pin b2 = uio2
.pin b3 = uio3
.pin o1 = uo0                        ; clock
.else
.pin o0 = uio4
.pin b1 = uio5
.pin b2 = uio6
.pin b3 = uio7
.endif
    ctl w32 lsb x4
    at now o1=0
    at +2 oe0=1 oe1=1
next:
    flag -f0
    ctl w32 lsb x4
    pull block
    mov y, osr
.if FIRST
    push y peer
.endif
    mov c, y                         ; four bytes per word
    shl c
    shl c
    sub c, 1
    ldi x, 1024
    ctl w32 lsb x4 feed
    pull block
    ctl w32 lsb x4 feed autopull
.if FIRST
    sync
    at +60                           ; the other one is waiting by now
    flag +f0
.endif
    wait f0 high stamp               ; both see it in the same cycle
.if FIRST
    at +10
byte:
    at +2 o1=0 out                   ; 12: low half
    at +2 o1=1
    at +2 out loop byte              ; the high half passes by
    at +2 o1=0
.else
    at +6
byte:
    at +4 out                        ; the low half passes by
    at +2 out loop byte              ; 12: high half
.endif
    jmp next
