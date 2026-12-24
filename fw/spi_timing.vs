; Reads one register of an SPI part for ever (mode 3), to time the part. SCK falls at the pushed time plus an odd
; number of HALFs, always; the other engine stamps the edges the part makes (fpga/measure.py). Starts with f3.
.def HALF = 30
.def READ = 0x8F             ; the command byte: read register 0x0F
.pin o0 = uio0               ; MOSI
.pin o1 = uio1               ; SCK
.pin o2 = uio2               ; CS_N
    ctl w8 msb
    ldi p0, HALF
    at now o0=1 o1=1 o2=1
    at +2 oe0=1 oe1=1 oe2=1
    wait f3 high stamp
    at +20
    push t
frame:                       ; 36 HALFs
    ldi osr, READ
    at +p0 o2=0
    at +p0
    ldi c, 7
command:
    at +p0 o1=0 out
    at +p0 o1=1 loop command
    ldi c, 7
data:
    at +p0 o1=0
    at +p0 o1=1 loop data
    at +p0
    at +p0 o2=1
    jmp frame
