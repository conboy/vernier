; AC'97, the link between a PC's audio controller and its codec: 12.288 MHz, frames of 256 bits with a tag, a register
; access and two samples of 20 bits. This program runs on both engines.
; CODEC = 0, the controller: sends SYNC and SDATA_OUT in step with BIT_CLK, whose edges it tracks.
; CODEC = 1, a codec: makes BIT_CLK and sends SDATA_IN. It counts its frames and does not look at SYNC.
; In memory, from byte address 1024 on, four words per frame: read << 7 | register, its data, left, right. Queue the
; number of frames, up to 20. They are laid out in memory first, then sent without a gap.
.def CODEC = 0
.def BIT = 60/12.288
.if CODEC
.pin o0 = uio3                       ; SDATA_IN
.pin o1 = uio1                       ; BIT_CLK
.else
.pin o0 = uio2                       ; SDATA_OUT
.pin o1 = uio0                       ; SYNC
.pin i0 = uio1                       ; BIT_CLK
.endif
    at now o0=0 o1=0
    at +2 oe0=1 oe1=1
next:
    ctl w32 lsb                      ; crc is a spare register here: it holds what is written only in lsb mode
    pull block
    shl osr
    shl osr
    shl osr
    shl osr
    mov y, osr
    ldi x, 1024
    mov p1, x                        ; p1: the next word to read
    add y, x
    mov p3, y                        ; p3: the end
    ldi x, 1344
    ldi isr, 0
    st word inc                      ; two empty words, for the codec's first clocks
    st word inc
    mov p2, x                        ; p2: the next word to write
frame:
    ldi isr, 0xf8                    ; tag: ready, slots 1 to 4 are valid
    ldi c, 15
tag8:
    shl isr
    at now loop tag8
    mov x, p1
    ld word inc
    or isr, osr
    ldi c, 7
tag0:
    shl isr
    at now loop tag0
    ld word inc                      ; data of the register
    mov p1, x
    mov x, p2
    st word inc                      ; tag, slot 1
    mov p2, x
    ldi c, 11
data:
    shl osr
    at now loop data
    mov isr, osr
    mov x, p1
    ld word inc                      ; left
    mov crc, osr
    ldi c, 11
top:
    shr osr
    at now loop top
    or isr, osr
    ld word inc                      ; right
    mov p1, x
    mov x, p2
    st word inc                      ; end of slot 1, slot 2, top of slot 3
    mov p2, x
    mov x, osr
    mov osr, crc
    ldi c, 19
low:
    shl osr
    at now loop low
    or osr, x
    mov isr, osr
    mov x, p2
    st word inc                      ; rest of slot 3, slot 4
    ldi isr, 0
    ldi c, 4
rest:
    st word inc                      ; slots 5 to 12
    at now loop rest
    mov p2, x
    mov x, p1
    mov y, p3
    jmp !xy frame
    sub y, 1024
    shr y                            ; eight words per frame
    ldi p0, 156/64                   ; half a bit; four of them are 625/64 cycles
.if CODEC
    ldi x, 1344
    add y, 2
    mov c, y
    shl c
    shl c
    shl c
    shl c
    sub c, 1
    ctl w32 msb feed
    pull block
    ctl w32 msb feed autopull fineout
    ldi p1, 157/64
    ldi p2, 1000                     ; the controller is listening by then
    sync
    at +p2
bits:
    at +p0 o1=1 out
    at +p0 o1=0
    at +p0 o1=1 out
    at +p1 o1=0 loop bits
    at +p0 o0=0
.else
    ldi x, 1352
    ldi p1, BIT
    ldi p2, 61*BIT + BIT/4           ; the first frame starts with clock 64; T is midway between two clock edges
    ctl w32 msb feed fineout finein
    pull block
    ldi c, 14
    wait i0 rise stamp
    ctl w32 msb feed autopull fineout finein track gain1
    at +p2
    at +p1 o1=1                      ; SYNC leads a frame by one bit
    jmp tag
sync:
    at +p1 o1=1 out                  ; 255
    ldi c, 14
tag:
    at +p1 out loop tag              ; 0-14
    at +p1 o1=0 out
    ldi c, 238
slots:
    at +p1 out loop slots            ; 16-254
    jmp !txe sync
    at +p1 out
    at +p1 o0=0
.endif
    jmp next
