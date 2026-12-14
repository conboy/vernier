; SPI target, mode 0, MSB first. Replies with queued bytes (zeros when none are
; waiting) and pushes every byte it receives.
.pin o0 = uio3               ; MISO
.pin i0 = uio0               ; MOSI
.pin i1 = uio1               ; SCK
.pin i2 = uio2               ; CS_N
    ctl w8 msb autopush
idle:
    at now oe0=0              ; not selected: let go of MISO
    wait i2 high
    wait i2 low stamp
    ldi osr, 0
    pull
    ldi isr, 0               ; drop any partial byte
    at +12 out
    sync +4
    at +2 oe0=1
byte:
    ldi c, 7
bit:
    either i1 rise / i2 high -> done stamp
    at +6 in
    either i1 fall / i2 high -> done stamp
    jmp !cz next
    pull
next:
    at +8 out loop bit
    jmp byte
done:
    sync
    jmp idle
