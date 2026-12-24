; ST7735 display controller: SPI at 15 MHz with a line that tells commands from data.
; From byte address 1024 on, for each command: the command, n, n bytes of data. Queue the end address.
.def HALF = 2
.pin o0 = uio2                       ; MOSI
.pin o1 = uio1                       ; CLK
.pin o2 = uio3                       ; D/C
.pin o3 = uio0                       ; CS#
    ctl w8 msb
    ldi p0, HALF
    at now o1=0 o3=1
    at +2 oe0=1 oe1=1 oe2=1 oe3=1
next:
    pull block
    mov y, osr
    ldi x, 1024
    sync
    at +6 o3=0
command:
    ld inc
    ldi c, 7
    sync
    at +2 o2=0
cbit:
    at +p0 o1=0 out
    at +p0 o1=1 loop cbit
    at +p0 o1=0
    ld inc
    mov isr, osr
    jmp count
data:
    ld inc
    ldi c, 7
    sync
    at +2 o2=1
dbit:
    at +p0 o1=0 out
    at +p0 o1=1 loop dbit
    at +p0 o1=0
    sub isr, 1
count:
    jne 0/255 data
    jmp !xy command
    sync
    at +4 o3=1
    at +10
    jmp next
