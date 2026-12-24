; HDMI CEC, a complete node: sends frames, and takes and acknowledges those for ADDRESS (and broadcasts).
; To send: bytes, header first, from byte address 1024 on; queue their end address. The answer is 0x10000 when every
; byte was acknowledged, else 0x20000. What comes in is pushed as byte << 1 | end of message.
.def ADDRESS = 0
.def MS = 60000
.pin o0 = uio0 od
.pin i0 = uio0
    ldi p0, 0.6 * MS
    ldi p1, 0.9 * MS
    ctl w8 msb
    at now o0=1
    at +2 oe0=1
idle:
    sync
watch:
    jmp !txe claim
    wait i0 fall stamp else +p0 watch
start:
    ldi isr, 0
    at +p0
    at +p1
    at +p1
    at +p1 in
    jeq 1/1 idle                     ; not low for 3.3 ms: no start bit
    ldi x, 0                         ; 0: the header is next; 1: for this node; negative: not
    ldi y, 0                         ; 1: acknowledge
byte:
    ldi isr, 0
    ldi c, 8
bit:                                 ; eight bits and end-of-message
    wait i0 fall stamp else +p1 late
here:
    at +p0
    at +p1/2 in loop bit             ; 1.05 ms after the edge
    jmp !xz known
    mov x, -1
    jeq 0x1E/0x1E all
    jne {ADDRESS << 1}/0x1E known
    ldi y, 1
all:
    ldi x, 1
known:
    jmp xn ack
    push isr
ack:
    wait i0 fall stamp
    jmp yz silent
    at +20 o0=0
silent:
    at +p0
    at +p1 o0=1
    jeq 1/1 idle
    jmp byte
late:
    jmp !i0 seen                     ; an edge in the very cycle of the timeout lies before T and is not found again
    wait i0 fall stamp else +p1 idle ; no bit for so long: the sender has given up
    jmp here
seen:
    sync
    jmp here

claim:                               ; send, once the line has been quiet for five bits
    ldi c, 19
quiet:
    wait i0 fall stamp else +p0 still
    jmp start                        ; somebody else was first
still:
    at +10 loop quiet
    pull block
    mov y, osr
    ldi x, 1024
    at +p0 o0=0
    at +p1
    at +p1
    at +p1
    at +p1 o0=1
    ld
    mov isr, osr
    ldi p3, 0
    jne 15/15 send
    ldi p3, 1 / 64                   ; a broadcast is acknowledged by a 1
send:
    ld inc
    ldi c, 7
sbit:
    at +p1 o0=0
    at +p0 out
    at +p1 o0=1 loop sbit
    ldi osr, 0
    jmp !xy eom
    ldi osr, 128
eom:
    at +p1 o0=0
    at +p0 out
    at +p1 o0=1
    ldi isr, 0
    at +p1 o0=0
    at +p0 o0=1
    at +p1/2 in
    at +p1/2
    mov osr, p3
    xor isr, osr
    jeq 1/1 refused
    jmp !xy send
    ldi isr, 0x10000
    push isr
    jmp idle
refused:
    ldi isr, 0x20000
    push isr
    jmp idle
