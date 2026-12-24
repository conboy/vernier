; USB 1.1 host port, one transaction at a time, full speed (BIT = 5) or low speed
; (BIT = 40, swap D+ and D-) at 60 MHz: the other end of fw/usb_device.vs.
;
; The host processor writes the packets of a transaction to this engine's memory at byte
; address 1024 and queues the number of words (sw/vernier/usb.py). Each packet is
;   {another packet follows[7], bits - 1[6:0]}, then SYNC to CRC in 32-bit words.
; The engine sends them with NRZI, bit stuffing and end of packet, waits for the answer,
; acknowledges good data, sets flag f1 and has pushed
;   0: no answer         PID: a handshake
;   payload and CRC, then {bytes with CRC[15:8], PID >> 1[7:0]}: data.  A wrong CRC adds
;   0x10000, and such a packet is not acknowledged.
; Queue 0 for a bus reset.
.def BIT = 5
.def RESET = 600000          ; 10 ms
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
next:
    ctl w32 lsb
    pull block sync
    ldi x, 1024
    mov y, osr
    jmp yz reset
    ctl w32 lsb feed
    pull block sync
packet:
    mov isr, osr
    mov c, osr
    and c, 127
    pull block
    ctl w32 lsb nrzi stuff diff autopull feed
    at +p2 o0=1 o1=0
    at +2 oe0=1 oe1=1
    call tx
    jeq 0x80/0x80 packet     ; its first word is in OSR already: a token fills its 32 bits
    ctl w8 lsb
    ctl w8 lsb nrzi stuff on_in finein usb
    ldi crc, 0xFFFF
    ldi x, 0
    ldi y, 4
    ldi isr, 0
    ldi c, 7
first:                       ; 25 bit times without an answer: give up
    wait i0 fall stamp else +p2 late
    at +p1
    ctl w8 lsb nrzi stuff on_in finein usb track gain1  ; from here T sits in the middle of a bit
    at +p0
sync1:
    at +p0 in
    jne 0x80 sync1
pid:
    at +p0 in loop pid
    ctl w32 lsb nrzi stuff on_in track gain1 finein usb crc autopush
d0:
    at +p0 in loop d0
    mov y, isr               ; after a data bit, seven bits of the PID are left
    jmp !se0 d1
    push y                   ; a handshake ends here
done:
    flag +f1
    jmp next
byte:
    at +p0 in loop byte
    jmp se0 end
d1:
    at +p0 in loop d1
    ldi c, 4
d2:
    at +p0 in loop d2
    add x, 0x100
d7:
    at +p0 in loop d7
    jmp byte
end:
    push isr
    ctl w16 lsb
    and y, 127
    or x, y
    mov c, crc
    xor c, p3
    jmp !cz damaged
    ldi osr, 0xD280          ; SYNC, ACK, five bit times after the end of the data
    ctl w16 lsb nrzi stuff diff
    ldi c, 15
    at +p2 o0=1 o1=0
    at +2 oe0=1 oe1=1
    call tx
    push x
    jmp done
damaged:
    ldi y, 0x10000
    or x, y
    push x
    jmp done
late:
    sub y, 1
    jmp !yz first
    push x
    jmp done

tx:                          ; the packet in OSR, then the end of packet
    at +p0 out loop tx
    jmp !due eop
    at +p0 out               ; a packet that ends in six ones has a stuff bit after the last
eop:
    at +p0 o0=0 o1=0
    at +p0
    at +p0 o0=1
    at +p0 oe0=0 oe1=0
    ret

reset:
    ctl w32 lsb
    ldi p1, RESET / 100
    ldi c, 99
    at +20 o0=0 o1=0
    at +20 oe0=1 oe1=1
low:
    at +p1 loop low
    at +20 oe0=0 oe1=0
    ldi p1, BIT * 2.5
    jmp done
