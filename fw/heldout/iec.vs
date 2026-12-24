; Commodore's serial bus (IEC), the computer: commands under ATN, then data as the talker.
; Bytes from byte address 1024 on: first the commands, then the data. Queue the number of commands and of data bytes.
.def US = 60
.pin o0 = uio0 od                    ; DATA
.pin i0 = uio0
.pin o1 = uio1 od                    ; CLK
.pin o2 = uio2 od                    ; ATN
    ldi p0, 20*US
    ldi p1, 40*US
    ctl w8 lsb
    at now
    at +2 oe0=1 oe1=1 oe2=1
next:
    flag -f1
    ldi x, 1024
    pull block
    mov y, osr
    add y, x
    pull block
    mov isr, osr
    at now o1=0 o2=0                 ; attention
    wait i0 low                      ; somebody is there
commands:
    call send
    jmp !xy commands
    sync
    at +p0 o2=1
    add y, isr
    jmp xy done
    sub y, 1
data:
    jmp xy last
    call send
    jmp data
last:
    flag +f1
    call send
done:
    sync
    at +p0 o1=1
    jmp next
send:                                ; CLK is low, and the listener holds DATA low
    ld inc
    sync
    at +p1 o1=1                      ; ready to send
    wait i0 high stamp               ; ready for data
    jmp !f1 go
    wait i0 low                      ; the last byte: keep quiet until the listener has noticed
    wait i0 high stamp
go:
    at +p1 o1=0
    ldi c, 7
bit:
    at +20 out
    at +p0 o1=1
    at +p0 o1=0 loop bit
    at +20 o0=1
    at +60
    wait i0 low                      ; the listener has it
    ret
