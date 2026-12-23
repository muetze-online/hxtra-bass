@ floor_store_repair.s - Helix Floor: a store file opened while another task writes it keeps what is being written
@ (tools/patch_floor_store_repair.py). Both entries are jumped to from the function that opens a store file, 0x28111dac:
@   r5 the sector handle, r6 the store, r7 the good header (12 bytes: size, sequence, check), r8 the bad one; both in RAM
@   sr_start   before the two headers are read: keeps the store's count of open writers in the frame's unused first word
@   sr_repair  one header is bad. Without a writer, at the start and now, the stock repair goes on. With one it is the file
@              being written, not a broken one: nothing is written, and the bad header counts as empty for this open, which
@              then takes the good copy
.syntax unified
.thumb

.equ WRITERS, 0x78                  @ in a store: its files open for writing, up to and with the new header's write
.equ COPY, 0x281564a5               @ (to, from, n)
.equ READ_ON, 0x28111de1            @ the headers' read
.equ REPAIR_ON, 0x28111e8b          @ the repair after its header copy in RAM
.equ DONE, 0x28111f6d               @ return 0

.thumb_func
.global sr_start
sr_start:
    ldr r3, [r6, #WRITERS]
    str r3, [sp]
    ldr r3, [r5]                    @ what the jump replaced
    movs r2, #0x18
    ldr r3, [r3]
    add r1, sp, #0x20
    ldr pc, =READ_ON

.thumb_func
.global sr_repair
sr_repair:
    ldr r3, [r6, #WRITERS]
    ldr r2, [sp]
    orrs r3, r2
    bne 1f
    movs r2, #12
    mov r1, r7
    mov r0, r8
    ldr r3, =COPY
    blx r3
    ldr pc, =REPAIR_ON
1:  movs r3, #0
    str.w r3, [r8]
    str.w r3, [r8, #4]
    str.w r3, [r8, #8]
    ldr pc, =DONE

.ltorg
