; USB 1.1 device, control endpoint 0, full speed (BIT = 5) or low speed
; (BIT = 40, swap D+ and D-) at 60 MHz. Handles sync, PIDs, NRZI, bit stuffing,
; CRC16, handshakes and turnaround times; the host processor does the
; standard requests (sw/vernier/usb.py).
;
; Pushed for SETUP or OUT data: payload and CRC in 32-bit words, then a status word
;   {tag 1 for SETUP / 2 for OUT, 0, 8 * (bytes + 2)}. DATA1 packets have bit 2 set.
; Queued for IN: {bits - 1}, then the packet as it goes on the wire, SYNC to CRC16.
; With bMaxPacketSize0 = 8 (legal at both speeds) that is four words, one queue
; full. The host sets flag f0 when they are in; until then IN is
; answered with NAK. After the packet, 0x10000 is pushed when the host acknowledged and 0x20000
; when it did not. A bus reset pushes 0x30000.
.def BIT = 5
.def ADDR = 0                ; the host rewrites the two words at `myaddr` (patch_address)
.pin o0 = uio0               ; D+ (low speed: D-)
.pin o1 = uio1               ; D-
.pin i0 = uio0
.pin i1 = uio1
    ldi p0, BIT
    ldi p1, BIT * 2.5
    ldi p2, BIT * 5
    ldi p3, 0xB001 / 64      ; no time: the CRC residue, to compare with
    ldi polyh, 0
    ldi polyl, 0xA001        ; x^16+x^15+x^2+1, reflected
idle:
    wait i0 high             ; line idle: edges before this moment no longer count
    sync
    ctl w8 lsb
    ctl w8 lsb nrzi stuff on_in finein usb
    ldi isr, 0
    ldi c, 7
    wait i0 fall stamp
    at +p1
    jmp se0 reset
    ctl w8 lsb nrzi stuff on_in finein usb track gain1  ; from here T sits in the middle of a bit
    at +p0
sync1:
    at +p0 in
    jne 0x80 sync1
pid1:
    at +p0 in loop pid1
    mov y, isr
t1:
    at +p0 in loop t1        ; c = 0: one data bit, plus a stuff bit if there is one
    ldi c, 6
t2:
    at +p0 in loop t2
myaddr:
    jne ADDR other
t3:
    at +p0 in loop t3
    ldi c, 6
t4:
    at +p0 in loop t4
    at +p0                   ; middle of the first SE0 bit
    mov isr, y
    jeq 0x69 send            ; IN
    ldi x, 0x10000
    jeq 0x2D data            ; SETUP
    ldi x, 0x20000
    jeq 0xE1 data            ; OUT
other:                       ; not for us: the next packet starts after SE0
    jmp se0 idle
    jmp other

reset:
    ldi x, 0x30000
    push x
    jmp idle

data:                        ; data stage of SETUP or OUT
    wait i0 high
    sync
    ctl w8 lsb
    ctl w8 lsb nrzi stuff on_in finein usb
    ldi crc, 0xFFFF
    ldi isr, 0
    ldi c, 7
    ldi y, 4
first2:
    wait i0 fall stamp else +p2 late2
    at +p1
    jmp se0 idle
    ctl w8 lsb nrzi stuff on_in finein usb track gain1  ; from here T sits in the middle of a bit
    at +p0
sync2:
    at +p0 in
    jne 0x80 sync2
pid2:
    at +p0 in loop pid2
    ctl w32 lsb nrzi stuff on_in track gain1 finein usb crc autopush
d0:
    at +p0 in loop d0
    mov y, isr               ; seven PID bits are still there
    jmp d1
byte:
    at +p0 in loop byte
    jmp se0 eop
d1:
    at +p0 in loop d1
    ldi c, 4
d2:
    at +p0 in loop d2
    add x, 8
d7:
    at +p0 in loop d7
    jmp byte
eop:
    push isr
    ctl w16 lsb
    mov c, crc
    xor c, p3
    jmp !cz idle             ; no handshake for a damaged packet
    ldi osr, 0xD280          ; SYNC, ACK
    call shake
    and y, 4
    or x, y
    push x
    jmp idle
late2:
    sub y, 1
    jmp !yz first2
    jmp idle

shake:                       ; send the 16 bits in OSR, five bit times after SE0 was seen
    ctl w16 lsb nrzi stuff diff
    ldi c, 15
    at +p2 o0=1 o1=0
    at +2 oe0=1 oe1=1
tx:                          ; the packet in OSR, then the end of packet
    at +p0 out loop tx
    jmp !due tail
    at +p0 out               ; a packet that ends in six ones has a stuff bit after the last
tail:
    at +p0 o0=0 o1=0
    at +p0
    at +p0 o0=1
    at +p0 oe0=0 oe1=0
    ret

send:
    jmp f0 ready
    ldi osr, 0x5A80          ; SYNC, NAK
    call shake
    jmp idle
ready:
    flag -f0
    pull
    mov c, osr
    ctl w32 lsb nrzi stuff diff autopull
    pull
    at +p2 o0=1 o1=0
    at +2 oe0=1 oe1=1
    call tx
    ctl w8 lsb
    ctl w8 lsb nrzi stuff on_in finein usb
    ldi isr, 0
    ldi c, 7
    ldi x, 0x20000
    ldi y, 4
first3:
    wait i0 fall stamp else +p2 late3
    at +p1
    ctl w8 lsb nrzi stuff on_in finein usb track gain1  ; from here T sits in the middle of a bit
    at +p0
sync3:
    at +p0 in
    jne 0x80 sync3
pid3:
    at +p0 in loop pid3
    jne 0xD2 report
    ldi x, 0x10000
report:
    push x
    jmp idle
late3:
    sub y, 1
    jmp !yz first3
    jmp report
