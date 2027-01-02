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
@ ek_record, at the entry of 0x28144f50(model, &{kind, cell}, record), which applies one block's record: ek_apply, then the stock, or
@ the feature's entry whose jump was there before (NEXT, set by the patch tool).
@ ek_plan, for each effect's record (type 6: the model's preset ID at +6, its values' count at +0x10, its first list's at +0x11, the
@ values as {u8 type, u32 value} from +0x12) of the preset about to come in, in the cells' order (path 1's rows, then path 2's): the
@ record's cell gets the first note of its model that no cell has yet and whose values are the record's as far as the record's
@ first list goes. So a block keeps its own values wherever it went, and blocks of one model with the same stock values keep theirs
@ in their order. The stock loads path 2 first: taking the notes as the records came gave path 2's block the added knobs of its
@ twin on path 1, and the other way round (hxtra #488, found on the HX Stomp; by-cell notes after hxtra #551, julianoAffonso).
@ A record no note holds gets none and is left alone.
@ ek_apply: while armed, a record whose first list is shorter than its cell's note gets the noted values past its own put in, its
@ second list moved up, and both counts raised.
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
.equ NOTES, 32                      @ a note for each cell
.equ PLACES, 20                     @ a path's records
.equ NONE, 0xff
.equ LIVE, 0x34                     @ in ek_match's frame: with one path a preset the path that plays, else 0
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
    str r0, [sp, #LIVE]
    adr.w r3, ek_cells              @ no cell has a note yet
    movs r1, #NONE
    movs r2, #NOTES
15: strb r1, [r3], #1
    subs r2, #1
    bne 15b
    movs r5, #0                     @ effects
    movs r6, #0                     @ the looper's kind
    movs r7, #0                     @ the path
    CALL ONE_PATH
    mov r8, r0
    cbz r0, 1f
    CALL THE_PATH
    adr.w r3, ek_notes              @ the other path's notes go
    cmp r0, #0
    it ne
    movne r0, #1
    str r0, [sp, #LIVE]             @ the path the preset's first goes to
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
    ldr r0, [sp, #LIVE]
    add r0, r7
    adr.w r3, ek_records            @ the stock applies the records from there
    str.w r11, [r3, r0, lsl #2]
    movs r2, #PLACES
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
    bl ek_plan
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
13: add sp, #0x3c
    pop {r4-r11, pc}

@ ek_plan: r11 an effect's record of the preset coming in, PLACES - r2 its place in its path, r7 + [sp, #LIVE] the path: its cell
@ gets the first note of its model that no cell has yet and whose values are the record's as far as the record's first list goes.
@ (keeps all but r0, r1, r3, r12)
.thumb_func
ek_plan:
    ldr r0, [sp, #LIVE]
    add r0, r7
    push {r2, r4-r8, lr}
    rsb r4, r2, #PLACES             @ 1..8 the first row's, 11..18 the second's
    subs r4, #1
    cmp r4, #8
    blo 1f
    subs r4, #2
    cmp r4, #8
    blo 9f                          @ no block's place
    cmp r4, #16
    bhs 9f
1:  add r4, r4, r0, lsl #4          @ the cell
    ldrh.w r5, [r11, #6]
    ldrb.w r6, [r11, #0x11]         @ the record's first list's count
    add r7, r6, r6, lsl #2          @ its bytes
    adr.w r8, ek_notes
    movs r2, #0                     @ the note's number
2:  ldrh.w r0, [r8]
    cmp r0, r5
    bne 4f
    ldrb.w r0, [r8, #2]
    cmp r0, r6
    blo 4f
    adr.w r3, ek_cells              @ another cell's?
    movs r1, #NOTES
5:  ldrb r0, [r3], #1
    cmp r0, r2
    beq 4f
    subs r1, #1
    bne 5b
3:  cmp r1, r7
    bhs 6f
    add.w r3, r11, r1
    ldrb.w r12, [r3, #0x12]
    add.w r3, r8, r1
    ldrb r0, [r3, #4]
    adds r1, #1
    cmp r0, r12
    beq 3b
4:  add.w r8, r8, #NOTE
    adds r2, #1
    cmp r2, #NOTES
    blo 2b
    b 9f
6:  adr.w r3, ek_cells
    strb r2, [r3, r4]
9:  pop {r2, r4-r8, pc}

@ ek_apply(model, &{u8 kind, u32 cell}, record): (clobbers r0-r3, r12)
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
    ldrb r3, [r1]
    cmp r3, #6                      @ an effect's cell: 0..15 path 1's two rows, 16..31 path 2's
    it ne
    bxne lr
    ldr r3, [r1, #4]
    cmp r3, #NOTES
    it hs
    bxhs lr
    and r0, r3, #15                 @ its place in the path
    cmp r0, #8
    ite lo
    addlo r0, #1
    addhs r0, #3
    movw r1, #RECORD
    mul r0, r0, r1
    adr.w r12, ek_records
    lsrs r1, r3, #4
    ldr.w r1, [r12, r1, lsl #2]
    add r0, r1
    cmp r0, r2                      @ the preset's record of this cell, the one its note was given to: the stock applies a second
    it ne                           @ row's record at its column's first-row cell too, inside its own apply (0x28144bc0)
    bxne lr
    adr.w r1, ek_cells
    ldrb r1, [r1, r3]
    cmp r1, #NONE
    it eq
    bxeq lr
    push {r4-r8, lr}
    movs r0, #NOTE
    adr.w r4, ek_notes
    mla r4, r1, r0, r4              @ the cell's note
    ldrh.w r0, [r2, #6]
    ldrh r1, [r4]
    cmp r0, r1
    bne 9f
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
ek_records:                         @ for each path, where its records start
    .space 8
ek_cells:                           @ for each cell, the number of the note its record takes values from, or NONE
    .space NOTES, NONE
ek_notes:
    .space NOTE * NOTES
.balign 4
