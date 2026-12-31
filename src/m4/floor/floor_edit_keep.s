@ floor_edit_keep.s - Helix Floor: the knobs HXtra adds to stock models keep their values when HX Edit writes the whole preset, for
@ tools/patch_floor_edit_keep.py; the HX Stomp's src/m4/edit_keep.s for the Floor's four rows of eight blocks.
@ HX Edit writes the edit buffer whole (editor command 0x15) when a drag makes another block change places, from its own copy,
@ in which a block has only the knobs HX Edit's model list gives it: its record's first list is shorter than the model's, and the
@ load leaves the knobs past it at their defaults.
@ ek_rebuild, at the entry of 0x15's rebuild of the preset (0x28106acc, its only caller): ek_arm, ek_match, the stock function,
@ ek_disarm.
@ ek_arm: for each block position of the two paths' two rows it notes the block's model and the values of its first list, read one
@ by one: as many as the block's info counts (+0x1c, the count a preset holds as the first list's). The read alone does not tell
@ where the list ends (docs/research/features/edit-keep.md): a note one value longer than the list makes a whole record look
@ short, and the loader drops the preset over the value put in. At an empty position the block's read gives 0 all the same, with
@ the model -1.
@ ek_record, at the entry of 0x28144f50(model, &{kind, path}, record), which applies one block's record: ek_apply, then the stock, or
@ the feature's entry whose jump was there before (NEXT, set by the patch tool).
@ ek_apply: while armed, an effect's record (type 6: the model's preset ID at +6, its values' count at +0x10, its first list's at
@ +0x11, the values as {u8 type, u32 value} from +0x12) whose first list is shorter than the one noted for the same model gets
@ the noted values past its own put in, its second list moved up, and both counts raised. Each noted block serves one record: the
@ one whose values it holds as far as the record's first list goes, so two blocks of one model keep their own values when they
@ trade places. A record no note holds is left alone.
@ ek_match: the notes hold only for a preset with the same blocks, moved: unless its effects' models are the noted ones, each as
@ often, it disarms, and another preset written whole keeps its own values. The other blocks of the looper's kind (type 7) may be
@ noted or not. The Floor parses and loads its paths one after the other (0x280fdeb4, path 2 first), so unlike the Stomp's it
@ reads the preset before the stock does, with the stock's parser and into its buffer, which the stock clears before each path.
@ With one path a preset (Preset Spillover) the stock loads the preset's first path into the one it plays: only that one's notes
@ count, what the other path holds is another preset's.
@ Position independent, behind segment 0, whose SRAM takes the notes; the two entries are 8-byte jumps.
.syntax unified
.thumb

.equ CONTEXT, 0x28114a1d            @ () -> the block model's context
.equ BLOCK_INFO, 0x28148ccd         @ (context, position, &info[0x34]): < 0 for no such position; the model's preset ID at info + 1, -1 for no block; its first list's count at info + 0x1c
.equ PARAM_READ, 0x2814a835         @ (context, position, &{-2, index, u8 list}, &{u8 type, u32 value}, [sp] 0, [sp + 4] 0)
.equ MEMSET, 0x28155f35             @ (dst, byte, count)
.equ OFFSETS, 0x280fdaa5            @ (stream + 10, size, &table[12]) -> 0: the preset's offsets, path 1's at +4, path 2's at +8, their end at +0xc
.equ PATH_PARSE, 0x28101609         @ (section, size, &at, buffer): a path's records; at stays 1 if it is none
.equ PATH_BUFFER, 0x281dd46c        @ the stock's own for it: u8 the path, then the records
.equ PATH_SIZE, 1 + 20 * RECORD
.equ RECORD, 0x122
.equ ONE_PATH, 0x28091ead           @ () -> 1 with one path a preset
.equ THE_PATH, 0x28091e89           @ () -> which it is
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
    bl ek_match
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
    ldr r8, [sp, #0x5c]             @ the first list's count (info + 0x1c), read before the request's memset reaches the info
    cmp r8, #FIRST
    it hi
    movhi r8, #FIRST
    movs r7, #0                     @ the value's index
2:  cmp r7, r8
    bhs 3f
    add r0, sp, #8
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
    b 2b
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

@ ek_match(stream, size)
.thumb_func
ek_match:
    push {r4-r11, lr}
    sub sp, #0x3c                   @ +0 the parser's place; +4 the offsets
    mov r4, r0
    ldrb r2, [r0]
    and r2, #0x1f
    cmp r2, #9                      @ the stock's own check of the preset's name
    bne 8f
    adds r0, #10
    add r2, sp, #4
    CALL OFFSETS
    cmp r0, #0
    bne 8f
    movs r5, #0                     @ effects
    movs r6, #0                     @ the looper's kind
    movs r7, #0                     @ the path
    CALL ONE_PATH
    mov r8, r0
    cbz r0, 1f
    CALL THE_PATH
    adr.w r3, ek_notes              @ the other path's notes go
    cmp r0, #0
    it eq
    addeq r3, #NOTE * NOTES / 2
    movs r1, #0
    movs r2, #NOTES / 2
7:  strh r1, [r3], #NOTE
    subs r2, #1
    bne 7b
1:  add r0, sp, #8
    add r0, r0, r7, lsl #2
    ldrd r9, r10, [r0]              @ the path's section and the next one's
    cmp r9, #0
    beq 5f                          @ none: the stock empties the path
    sub r10, r9
    add r9, r4
    ldrb.w r0, [r9, #1]             @ behind its key
    cmp r0, #0xda
    bne 2f
    ldrh.w r0, [r9, #2]             @ the records as they are
    movw r1, #(PATH_SIZE & 0xff) << 8 | PATH_SIZE >> 8
    cmp r0, r1
    bne 8f
    add.w r11, r9, #4
    b 3f
2:  ldr.w r11, =PATH_BUFFER
    mov r0, r11
    movs r1, #0
    movw r2, #PATH_SIZE
    CALL MEMSET
    movs r0, #1
    str r0, [sp]
    mov r0, r9
    mov r1, r10
    mov r2, sp
    mov r3, r11
    CALL PATH_PARSE
    ldr r0, [sp]
    cmp r0, #1
    beq 8f
3:  add.w r11, r11, #1
    movs r2, #20
4:  ldrb.w r0, [r11]
    cmp r0, #7
    it eq
    addeq r6, #1
    cmp r0, #6
    bne 6f
    adds r5, #1
    ldrh.w r0, [r11, #6]            @ a note of its model that no record before took
    ldrh.w r1, [r11, #8]
    cmp r1, #0
    bne 8f
    adr.w r3, ek_notes
    movs r1, #NOTES
9:  ldrh r12, [r3]
    cmp r12, r0
    bne 10f
    ldrb.w r12, [r3, #3]
    cmp r12, #0
    bne 10f
    movs r0, #1
    strb r0, [r3, #3]
    b 6f
10: adds r3, #NOTE
    subs r1, #1
    bne 9b
    b 8f                            @ a model the edit buffer did not have
6:  add.w r11, r11, #RECORD
    subs r2, #1
    bne 4b
5:  adds r7, #1
    cmp.w r8, #0
    bne 11f
    cmp r7, #2
    blo 1b
11: adr.w r3, ek_notes              @ and no block of the edit buffer is left out
    movs r2, #NOTES
    movs r1, #0
12: ldrh r0, [r3], #NOTE
    cmp r0, #0
    it ne
    addne r1, #1
    subs r2, #1
    bne 12b
    cmp r1, r5
    beq 13f
    add r5, r6                      @ the looper's kind may be noted too
    cmp r1, r5
    beq 13f
8:  bl ek_disarm
13: adr.w r3, ek_notes              @ ek_apply takes the notes anew, by their values
    movs r2, #NOTES
    movs r1, #0
14: strb r1, [r3, #3]
    adds r3, #NOTE
    subs r2, #1
    bne 14b
    add sp, #0x3c
    pop {r4-r11, pc}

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
