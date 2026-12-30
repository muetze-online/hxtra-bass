@ floor_edit_keep.s - Helix Floor: the knobs HXtra adds to stock models keep their values when HX Edit writes the whole preset, for
@ tools/patch_floor_edit_keep.py; the HX Stomp's src/m4/edit_keep.s for the Floor's four rows of eight blocks.
@ HX Edit writes the edit buffer whole (editor command 0x15) when a drag makes another block change places, from its own copy,
@ in which a block has only the knobs HX Edit's model list gives it: its record's first list is shorter than the model's, and the
@ load leaves the knobs past it at their defaults.
@ ek_rebuild, at the entry of 0x15's rebuild of the preset (0x28106acc, its only caller): ek_arm, the stock function, ek_disarm.
@ ek_arm: for each block position of the two paths' two rows it notes the block's model and the values of its first list, read one
@ by one until a read fails. At an empty position the block's read gives 0 all the same, with the model -1.
@ ek_record, at the entry of 0x28144f50(model, &{kind, path}, record), which applies one block's record: ek_apply, then the stock, or
@ the feature's entry whose jump was there before (NEXT, set by the patch tool).
@ ek_apply: while armed, an effect's record (type 6: the model's preset ID at +6, its values' count at +0x10, its first list's at
@ +0x11, the values as {u8 type, u32 value} from +0x12) whose first list is shorter than the one noted for the same model gets
@ the noted values past its own put in, its second list moved up, and both counts raised. Each noted block serves one record: the
@ one whose values it holds as far as the record's first list goes, so two blocks of one model keep their own values when they
@ trade places. A record no note holds is left alone. Unlike the Stomp's ek_match nothing tells another preset from this one in
@ another order: a preset written whole with a block of a noted model and the noted values in its short first list takes that
@ block's added knobs. The Floor parses and loads its paths one after the other (0x28146c14(model, path, records), path 2 first),
@ so no place has all the records before the first is applied.
@ Position independent, behind segment 0, whose SRAM takes the notes; the two entries are 8-byte jumps.
.syntax unified
.thumb

.equ CONTEXT, 0x28114a1d            @ () -> the block model's context
.equ BLOCK_INFO, 0x28148ccd         @ (context, position, &info[0x34]): < 0 for no such position; the model's preset ID at info + 1, -1 for no block
.equ PARAM_READ, 0x2814a835         @ (context, position, &{-2, index, u8 list}, &{u8 type, u32 value}, [sp] 0, [sp + 4] 0)
.equ MEMSET, 0x28155f35             @ (dst, byte, count)
.equ REBUILD_REST, 0x28106ad5       @ the rebuild past its first 8 bytes
.equ APPLY_REST, 0x28144f59         @ the record's apply past its first 8 bytes
.equ FIRST, 24                      @ the most values of a first list noted: an added knob past them keeps its default
.equ NOTE, 4 + 5 * FIRST            @ a note: u16 the preset ID, u8 its first list's count, u8 used, the values
.equ NOTES, 32
.equ MOST, 27                       @ the most values a record may hold after the change: its second model's starts at +0x99

.global ek_rebuild, ek_record

.thumb_func
ek_rebuild:                         @ (stream, size) as the stock function
    push {r0-r2, lr}
    bl ek_arm
    ldrd r0, r1, [sp]
    bl 1f
    str r0, [sp]
    bl ek_disarm
    pop {r0-r2, pc}
1:  push {r4, lr}                   @ the function's first 8 bytes
    sub sp, #8
    mov r4, r0
    str r1, [sp, #4]
    ldr pc, =REBUILD_REST

.thumb_func
ek_record:                          @ (model, &{kind, path}, record) as the stock function
    push {r0-r3, r12, lr}
    bl ek_apply
    pop.w {r0-r3, r12, lr}
.ifdef NEXT                         @ another feature's jump was there (DI Blend's): its target
    ldr pc, =NEXT
.else
    push.w {r4-r11, lr}             @ the function's first 8 bytes
    vpush {d8}
    ldr pc, =APPLY_REST
.endif

.macro CALL fn
    ldr r12, =\fn
    blx r12
.endm

.thumb_func
ek_arm:
    push {r4-r11, lr}
    sub sp, #0x8c                   @ +0, +4 the reads' stack arguments; +8 the request (0x30); +0x38 the value; +0x40 the info (0x34): each pass clears 0x40 from +8, the value and the info's first 8 bytes with the request
    adr.w r4, ek_notes
    movs r5, #0                     @ the note's number
1:  lsrs r6, r5, #3                 @ positions 1..8 and 11..18 (path 1's rows), 21..28 and 31..38 (path 2's)
    add r6, r5, r6, lsl #1
    adds r6, #1
    movs r0, #0
    strh r0, [r4]
    strb r0, [r4, #2]
    strb r0, [r4, #3]
    add r0, sp, #0x40
    movs r1, #0
    movs r2, #0x34
    CALL MEMSET
    CALL CONTEXT
    mov r1, r6
    add r2, sp, #0x40
    CALL BLOCK_INFO
    cmp r0, #0
    blt 4f
    ldrb.w r0, [sp, #0x41]
    ldrb.w r1, [sp, #0x42]
    orr r0, r0, r1, lsl #8
    movw r1, #0xffff
    cmp r0, r1
    beq 4f                          @ no block here
    strh r0, [r4]
    movs r7, #0                     @ the value's index
2:  add r0, sp, #8
    movs r1, #0
    movs r2, #0x40
    CALL MEMSET
    movs r0, #0
    str r0, [sp]
    str r0, [sp, #4]
    mvn r0, #1                      @ -2: a parameter by its index, in the first list
    str r0, [sp, #8]
    str r7, [sp, #12]
    CALL CONTEXT
    mov r1, r6
    add r2, sp, #8
    add r3, sp, #0x38
    CALL PARAM_READ
    cmp r0, #0
    blt 3f
    add r0, r7, r7, lsl #2
    adds r0, #4
    add r0, r4
    add r1, sp, #0x38
    ldr r2, [r1]                    @ the type and three bytes of the value
    str r2, [r0]
    ldrb r2, [r1, #4]
    strb r2, [r0, #4]
    adds r7, #1
    cmp r7, #FIRST
    blo 2b
3:  strb r7, [r4, #2]
4:  adds r4, #NOTE
    adds r5, #1
    cmp r5, #NOTES
    blo 1b
    adr.w r0, ek_armed
    movs r1, #1
    strb r1, [r0]
    add sp, #0x8c
    pop {r4-r11, pc}

.thumb_func
ek_disarm:
    adr.w r1, ek_armed
    movs r2, #0
    strb r2, [r1]
    bx lr

@ ek_apply(model, &{kind, path}, record): (clobbers r0-r3, r12)
.thumb_func
ek_apply:
    adr.w r3, ek_armed
    ldrb r3, [r3]
    cmp r3, #0
    it eq
    bxeq lr
    ldrb r3, [r2]
    cmp r3, #6
    it ne
    bxne lr
    push {r4-r8, lr}
    ldrb r0, [r2, #6]               @ the preset ID, unaligned
    ldrb r1, [r2, #7]
    orr r0, r0, r1, lsl #8
    ldrb r1, [r2, #8]
    ldrb r3, [r2, #9]
    orrs r1, r3
    bne 9f                          @ no model, or not one a note holds
    ldrb r6, [r2, #0x11]            @ the record's first list's count
    add r7, r6, r6, lsl #2          @ its bytes
    adr.w r4, ek_notes              @ an unused note of the model holding the record's values, as far as its first list goes
    movs r5, #NOTES
1:  ldrh r1, [r4]
    cmp r1, r0
    bne 2f
    ldrb r1, [r4, #3]
    cbnz r1, 2f
    ldrb r1, [r4, #2]
    cmp r1, r6
    blo 2f
    movs r1, #0
7:  cmp r1, r7
    bhs 3f
    add r3, r2, r1
    ldrb.w r12, [r3, #0x12]
    add r3, r4, r1
    ldrb r3, [r3, #4]
    adds r1, #1
    cmp r3, r12
    beq 7b
2:  adds r4, #NOTE
    subs r5, #1
    bne 1b
    b 9f
3:  movs r1, #1
    strb r1, [r4, #3]               @ used, whether it gives values or not
    ldrb r5, [r2, #0x10]            @ the record's values
    ldrb r6, [r2, #0x11]            @ its first list's
    ldrb r7, [r4, #2]               @ the noted first list's
    cmp r6, r5
    bhi 9f
    subs r8, r7, r6                 @ the values to put in
    ble 9f
    add r0, r5, r8
    cmp r0, #MOST
    bhi 9f
    add r3, r2, #0x12
    add r0, r5, r5, lsl #2
    add r0, r3                      @ the values' end
    add r1, r6, r6, lsl #2
    add r1, r3                      @ where the second list starts, and the new values go
    add r12, r8, r8, lsl #2         @ the bytes it moves up by
4:  cmp r0, r1
    bls 5f
    ldrb lr, [r0, #-1]!
    strb.w lr, [r0, r12]
    b 4b
5:  add r0, r6, r6, lsl #2
    adds r0, #4
    add r0, r4                      @ the noted values from the record's first count on
6:  ldrb lr, [r0], #1
    strb lr, [r1], #1
    subs r12, #1
    bne 6b
    add r5, r8
    strb r5, [r2, #0x10]
    strb r7, [r2, #0x11]
9:  pop {r4-r8, pc}

.ltorg
.balign 4
ek_armed:
    .byte 0
.balign 4
ek_notes:
    .space NOTE * NOTES
.balign 4
