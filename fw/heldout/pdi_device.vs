; The program and debug interface of AVR XMEGA parts, the device's side: LDS STS LD ST LDCS STCS REPEAT KEY.
; 256 bytes of memory at byte address 1024 (only the low byte of an address counts), registers in front of it.
; The host puts the key at 992, and 128 64 32 16 8 4 2 0 at 1000: the guard time that the ctrl register asks for.
.def MEM = 1024
.def CTRL = 960                      ; 16 control and status registers
.def PTR = 976                       ; the pointer
.def SPOT = 980                      ; operands on their way
.def KEY = 984                       ; the key received, and behind it the right one
.def GUARD = 1000
.pin i0 = uio1                       ; PDI_CLK
.pin i1 = uio0                       ; PDI_DATA
.pin o0 = uio0
    ldi polyh, 0
    ldi polyl, 1                     ; even parity, lsb first
    ldi p0, 0
    ldi x, MEM
    mov p0, x                        ; p0: the pointer as an address in this memory
    ldi y, 1
    mov p2, y                        ; p2: how often the next LD or ST is done
next:
    ctl w8 lsb crc on_in
    ldi x, SPOT
    ldi y, 1
    call take
    mov p3, isr                      ; the instruction
    mov y, isr
    jeq 0x00/0xa0 direct
    and y, 3
    add y, 1                         ; bytes of an item
    mov p1, y
    jeq 0x60/0xe0 store
    jeq 0xe0/0xe0 key
    jeq 0xa0/0xe0 repeat
    jeq 0x20/0xe0 load
    ldi y, 1                         ; LDCS, STCS
    mov x, isr
    and x, 15
    add x, CTRL
    jeq 0x80/0xe0 last
    call take
    jmp next
direct:                              ; LDS, STS: an address of 1 to 4 bytes comes first
    shr y
    shr y
    and y, 3
    add y, 1
    ldi x, SPOT
    call take
    ldi x, SPOT
    ld
    mov x, osr
    add x, MEM
    mov isr, p3
    mov y, isr
    and y, 3
    add y, 1
    jeq 0/0x40 last
    call take
    jmp next
repeat:
    ldi x, SPOT
    call take
    ldi x, SPOT
    ld                               ; up to 256 times
    mov y, osr
    add y, 1
    mov p2, y
    jmp next
key:
    ldi x, KEY
    ldi y, 8
    call take
    ctl w32 lsb
    ldi x, KEY
    ld word
    mov isr, osr
    add x, 8
    ld word
    mov crc, osr
    jmp !crcok next
    sub x, 4
    ld word
    mov isr, osr
    add x, 8
    ld word
    mov crc, osr
    jmp !crcok next
    ldi x, CTRL
    ldi isr, 2                       ; status: the memory is open
    st
    jmp next
store:
    jeq 0x08/0x0c point
item:
    mov x, p0
    mov y, p1
    call take
    mov isr, p3
    jeq 0/0x0c stay                  ; *(ptr) stays, *(ptr++) moves on
    mov p0, x
stay:
    mov y, p2
    sub y, 1
    mov p2, y
    jmp !yz item
    jmp moved
point:
    ldi x, PTR
    call take
    ldi x, PTR
    ld
    mov x, osr
    add x, MEM
    mov p0, x
    jmp next
load:
    jeq 0x08/0x0c tell
    call guard
again:
    mov x, p0
    mov y, p1
    call give
    mov isr, p3
    jeq 0/0x0c still
    mov p0, x
still:
    mov y, p2
    sub y, 1
    mov p2, y
    jmp !yz again
    sync
    wait i0 fall stamp
    at +4 oe0=0
moved:                               ; the pointer's low byte, for the next LD ptr
    ldi y, 1
    mov p2, y
    mov isr, p0
    ldi x, PTR
    st
    jmp next
tell:
    ldi x, PTR
last:                                ; y bytes from x, and nothing else
    mov p1, y
    mov p3, x
    call guard
    mov x, p3
    mov y, p1
    call give
    sync
    wait i0 fall stamp
    at +4 oe0=0
    jmp next
guard:                               ; takes the line after as many idle bits as the ctrl register asks for
    ldi x, CTRL + 2
    ld
    and osr, 7
    mov x, osr
    add x, GUARD
    ld
    mov c, osr
    ctl w8 lsb crc
    sync
idle:
    wait i0 fall stamp
    at +4 loop idle
    wait i0 fall stamp
    at +4 oe0=1
    ret
take:                                ; stores y bytes from the line at x; the last one stays in isr
    sync
    wait i0 rise stamp
    at +4 in i1
    jmp last take                    ; no start bit yet
    ldi c, 7
    ldi crc, 0
tbit:
    wait i0 rise stamp
    at +4 in i1 loop tbit
    mov osr, isr
    wait i0 rise stamp
    at +4 in i1
    mov isr, crc
    jne 0/1 next                     ; wrong parity: forget the instruction
    mov isr, osr
    st inc
    sub y, 1
    jmp !yz take
    ret
give:                                ; sends y bytes from x on
    ld inc
    ldi crc, 0
    ldi c, 7
    sync
    wait i0 fall stamp
    at +4 o0=0
gbit:
    wait i0 fall stamp
    at +4 out loop gbit
    mov osr, crc
    wait i0 fall stamp
    at +4 out                        ; parity
    wait i0 fall stamp
    at +4 o0=1                       ; two stop bits
    wait i0 fall stamp
    at +4
    sub y, 1
    jmp !yz give
    ret
