; The command line of an SD card, the card's side: takes commands with a right CRC and answers from a table at byte
; address 1024: two words for each of 64 commands, then the same for the 64 application commands (those after CMD55).
; First word: first byte of the reply << 24 | 1 (no reply) | 2 (repeat the argument, for CMD8) | 4 (a long register)
; | 8 (ones instead of a CRC). Second word: the argument of the reply, or the byte address of the register's four words.
.pin i0 = uio1                       ; CLK
.pin i1 = uio0                       ; CMD
.pin o0 = uio0
    ldi polyh, 0x1200                ; x^7 + x^3 + 1
    ldi polyl, 0
    flag -f2                         ; f2: the next one is an application command
next:
    ctl w32 msb crc on_in
    sync
start:
    wait i0 rise stamp
    at +4 in i1
    jmp last start
    ldi crc, 0
    ldi c, 6
index:
    wait i0 rise stamp
    at +4 in i1 loop index
    mov y, isr
    ldi c, 31
arg:
    wait i0 rise stamp
    at +4 in i1 loop arg
    mov osr, isr
    ldi c, 7
tail:
    wait i0 rise stamp
    at +4 in i1 loop tail
    ctl w8 msb
    mov isr, crc
    jne 0x12/0xff next               ; what a right CRC and the end bit leave behind
    and y, 63
    jmp !f2 plain
    or y, 64
plain:
    flag -f2
    mov isr, y
    jne 55/0xff look
    flag +f2
look:
    mov x, y
    shl x
    shl x
    shl x
    add x, 1024
    ctl w32 msb
    mov y, osr                       ; the argument, as far as CMD8 uses it
    ld word inc
    mov isr, osr
    jeq 1/1 next
    jeq 4/4 long
    jne 2/2 short
    mov isr, y
    st word
short:
    ld word
    mov isr, osr
    sub x, 4
    ld word
    mov y, osr
    and y, 8
    ctl w32 msb
    ldi crc, 1                       ; all ones, and they stay: no CRC
    jmp !yz reply
    ctl w32 msb crc
    ldi crc, 0
reply:
    sync
    wait i0 rise stamp               ; half a period after the clock's rising edge everything moves
    at +4 oe0=1
    ldi c, 7
rhead:
    wait i0 rise stamp
    at +4 out loop rhead
    mov osr, isr
    ldi c, 31
rarg:
    wait i0 rise stamp
    at +4 out loop rarg
check:
    mov osr, crc
    ldi c, 6
rcrc:
    wait i0 rise stamp
    at +4 out loop rcrc
    wait i0 rise stamp
    at +4 o0=1                       ; end bit
    wait i0 rise stamp
    at +4 oe0=0
    jmp next
long:
    ld word                          ; where the register is
    mov y, osr
    sub x, 4
    ld word
    mov x, y
    ldi y, 4
    ldi crc, 0
    ctl w32 msb feed
    sync
    wait i0 rise stamp
    at +4 oe0=1
    ldi c, 7
lhead:
    wait i0 rise stamp
    at +4 out loop lhead
    pull
    ctl w32 msb crc feed autopull
    ldi c, 119
long120:
    wait i0 rise stamp
    at +4 out loop long120
    jmp check
