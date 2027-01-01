@ hxedit_snapshots_writer.s - a stand-in for the stock snapshot writer (manager, stream {context, write}, flag), for
@ tests/test_hxedit_snapshots.py: the same shape as stock's bytes, a head whose length follows its three values, three entries of
@ varying length and a tail of 24 bytes, written in calls that straddle the head's end and the tail's start.
@ Head: 86 06 cur 07 switches 08 controllers 09 14 0a 93. Entry: 85 00 valid 03 [record byte 0] 04 name 0e renamed 0c colour.
@ Tail: 0d dc 00 14 and the manager's 20 flags as bools.
@ Stock's entry is longer, a map of 8 with the footswitches, controllers and blocks (keys 1-3) and the tempo (5), and its name ends
@ with a 0: tests/test_hxedit_snapshots_stock.py holds the head, list and tail and the keys above against stock's own writer.
.syntax unified
.thumb
.equ REC, 0x260
.equ RECS, 0xc
.equ VALID, 0x24b
.equ RENAMED, 0x24c
.equ COLOUR, 0x254
.equ NAME, 0x255
.equ FLAGS, 0x72c
.equ CONTROLLERS, 0x741
.equ SWITCHES, 0x742
.equ CUR, 0x743

.thumb_func
.global writer
writer:
    push {r4-r9, lr}
    sub sp, #36
    mov r4, r0
    mov r5, r1
    mov r6, sp
    movs r0, #0x86
    bl put
    movs r0, #6
    bl put
    ldrb.w r0, [r4, #CUR]
    bl enc
    movs r0, #7
    bl put
    ldrb.w r0, [r4, #SWITCHES]
    bl enc
    movs r0, #8
    bl put
    ldrb.w r0, [r4, #CONTROLLERS]
    bl enc
    movs r0, #9
    bl put
    movs r0, #0x14
    bl put
    movs r0, #10
    bl put
    bl flush
    movs r0, #0x93                  @ with entry 1's first byte, in one call
    bl put
    add.w r7, r4, #RECS
    movs r8, #0
entry:
    movs r0, #0x85
    bl put
    bl flush
    movs r0, #0
    bl put
    ldrb.w r0, [r7, #VALID]
    bl bool
    movs r0, #3
    bl put
    ldrb r0, [r7]
    bl enc
    bl flush
    movs r0, #4
    bl put
    addw r9, r7, #NAME
    movs r2, #0
length:
    ldrb.w r3, [r9, r2]
    cbz r3, name
    adds r2, #1
    cmp r2, #10
    blo length
name:
    orr r0, r2, #0xa0
    mov r9, r2
    bl put
    bl flush
    cmp.w r9, #0
    beq renamed
    addw r1, r7, #NAME
    mov r2, r9
    ldr r0, [r5]
    ldr r3, [r5, #4]
    blx r3
renamed:
    movs r0, #0x0e
    bl put
    ldrb.w r0, [r7, #RENAMED]
    bl bool
    movs r0, #0x0c
    bl put
    ldrb.w r0, [r7, #COLOUR]
    bl enc
    add.w r7, r7, #REC
    add.w r8, r8, #1
    cmp.w r8, #3
    beq tail
    bl flush
    b entry
tail:
    movs r0, #0x0d                  @ with entry 3's last bytes, in one call
    bl put
    bl flush
    movs r0, #0xdc
    bl put
    movs r0, #0
    bl put
    movs r0, #0x14
    bl put
    bl flush
    movs r8, #0
flag:
    addw r0, r4, #FLAGS
    ldrb.w r0, [r0, r8]
    bl bool
    add.w r8, r8, #1
    cmp.w r8, #20
    bne flag
    bl flush
    add sp, #36
    pop {r4-r9, pc}

bool:
    cmp r0, #0
    ite eq
    moveq r0, #0xc2
    movne r0, #0xc3
    b put
enc:
    cmp r0, #0x80
    blo put
    movs r1, #0xcc
    strb r1, [r6], #1
put:
    strb r0, [r6], #1
    bx lr
flush:
    push {r4, lr}
    mov r1, sp
    adds r1, #8
    subs r2, r6, r1
    mov r6, r1
    ldr r0, [r5]
    ldr r3, [r5, #4]
    blx r3
    pop {r4, pc}
