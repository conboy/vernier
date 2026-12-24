; The command line of an SD card, the host's side. For each command queue its argument, then one word:
; first byte << 24 | half a clock period in cycles << 6 | the reply that will come (0: none, 1: 48 bits, 2: 136 bits).
; Pushes the reply's first byte and its argument, or the four words of the long register; then 1 if the CRC was right.
; Pushes 0xffffffff if nothing has come within 64 clocks.
.pin o0 = uio0                       ; CMD
.pin i0 = uio0
.pin o1 = uio1                       ; CLK
    ldi polyh, 0x1200                ; x^7 + x^3 + 1
    ldi polyl, 0
    at now o1=0
    at +2 oe0=1 oe1=1
next:
    pull block
    mov isr, osr
    pull block
    mov p0, osr                      ; (the reply's two bits are 1/32 of a cycle here)
    mov x, osr
    and x, 3
    ctl w32 msb crc
    ldi crc, 0
    ldi c, 7
    sync
    at +p0
head:
    at +p0 o1=0 out
    at +p0 o1=1 loop head
    mov osr, isr                     ; the argument
    ldi c, 31
arg:
    at +p0 o1=0 out
    at +p0 o1=1 loop arg
    mov osr, crc
    ldi c, 6
check:
    at +p0 o1=0 out
    at +p0 o1=1 loop check
    at +p0 o1=0 o0=1                 ; end bit
    at +p0 o1=1
    at +p0 o1=0
    jmp xz done
    at +4 oe0=0
    ctl w32 msb crc on_in
    ldi c, 63
    sync
hunt:                                ; the reply starts with a 0
    at +p0 o1=1
    at +2 in
    jmp !last reply
    at +p0-2 o1=0 loop hunt
    mov isr, -1
    push isr
    jmp done
reply:
    at +p0-2 o1=0
    ldi crc, 0
    ldi isr, 0
    ldi c, 6
    call bits
    sub x, 1
    jmp !xz long
    push isr
    ldi c, 31
    call bits
    push isr
    ldi c, 7
    call bits
    jmp verdict
long:
    ldi crc, 0                       ; it covers the register alone
    ldi y, 4
word:
    ldi c, 31
    call bits
full:
    jmp rxf full                     ; the clock simply stops until there is room
    push isr
    sub y, 1
    jmp !yz word
verdict:
    ctl w8 msb
    mov isr, crc
    ldi y, 1
    jeq 0x12/0xff right              ; what a right CRC and the end bit leave behind
    ldi y, 0
right:
    jmp rxf right
    push y
done:
    ctl w32 msb
    ldi c, 7
    call bits                        ; eight clocks before the next command
    sync
    at +p0 oe0=1
    jmp next
bits:                                ; c + 1 bits, the clock is low before and after
    sync
bit:
    at +p0 o1=1
    at +2 in                         ; the wire just before the clock edge
    at +p0-2 o1=0 loop bit
    ret
