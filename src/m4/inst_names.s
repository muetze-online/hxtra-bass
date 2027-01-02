@ inst_names.s - Instrument Level's names (tools/features/inst_level.py): a press on Active Instr. opens the stock name editor (the
@ one of presets, favorites, switches and snapshots) in a mode of its own, 4, for the picked instrument, as on the Floor. The names are the texts of
@ Active Instr. itself, written in place. They are kept in the main settings store, in the records of twelve IDs which the stock
@ store write refuses and the HX Stomp neither uses nor saves in a preset (setting_ids.INST_NAMES), so the stock Globals file
@ holds them: 60 characters in base 81, five to a record, the last four a check. in_save writes them right before each save of
@ that store, so nothing that changed the records in between counts (a preset from a Helix can); a set that checks out and that
@ this unit did not write, from a backup restored bit for bit, is taken over instead. Stock HX Edit's restore is none: it sends four of the
@ twelve as a bool or a float, so the set fails and the unit keeps its names (inst-level.md). The Global Settings window of a patched
@ HX Edit reads and sets them with a command of ours, for its name fields and its backups (inst_names_usb.inc).
.syntax unified
.thumb
.include "hxtra.inc"
.include "inst_names.inc"           @ the firmware's functions, NAMES (the texts of Active Instr.) and RECORDS_FIRST
.equ INSTRUMENTS, 7
.equ NAME_MAX, 8
.equ TEXT_STRIDE, 20                @ a value's text (VALUE_LEN)
.equ CHARS, INSTRUMENTS * NAME_MAX  @ and CHECK_CHARS for the check
.equ CHECK_CHARS, 4
.equ RECORD_COUNT, (CHARS + CHECK_CHARS) / 5
.equ RECORD, 40
.equ BASE, 81                       @ the editor's characters
.equ INT, 2
.equ CHECK_START, 0x494c31          @ this layout's: another one checks out differently
.equ MODE, 4                        @ the editor's mode at +0x24: the stock has 0..3
.equ ED_MODE, 0x24
.equ ED_INDEX, 0x28
.equ ED_CURSOR, 0x2c
.equ ED_OLD, 0x38                   @ the name it opened with, 16 characters
.equ ED_TITLE, 0x4c                 @ the title's text widget
.equ ED_CHARS, 0xa4                 @ and the 16 characters', 0x30 each
.equ ED_NAME, 0x624                 @ the name as edited
.equ ED_LEN, 16
.equ IN_TITLE_LEN, 17
.equ GLOBAL_VIEW, 3
.equ GLOBAL_PANEL, 9
.equ EDITOR_VIEW, 4
.equ EDITOR_PANEL, 6

.thumb_func
in_click:                           @ owns a knob's press in Global Settings (view, slot): Active Instr. opens the editor, with no reset
    push {r0, r1, r4, lr}
    ldr r3, =SLOT_ID
    blx r3
    cmp r0, #SETTING_INST_LEVEL_INSTRUMENT
    pop {r0, r1, r4, lr}
    beq 1f
    ldr r12, =CLICK_STOCK
    bx r12
1:  push {r4-r7, lr}
    sub sp, #4
    movs r0, #SETTING_INST_LEVEL_INSTRUMENT
    movs r1, #SETTING_INST_LEVEL_INSTRUMENT_MAX
    movs r2, #SETTING_INST_LEVEL_INSTRUMENT_DEFAULT
    bl hxtra_setting_get
    mov r5, r0
    ldr r3, =EDITOR
    blx r3
    mov r4, r0
    movs r1, #MODE
    strb r1, [r4, #ED_MODE]
    str r5, [r4, #ED_INDEX]
    ldr r6, =NAMES
    movs r1, #TEXT_STRIDE
    mla r6, r5, r1, r6
    movs r2, #0                     @ the name, spaces after it up to its length, nothing past that
    movs r5, #0
1:  cmp r5, #NAME_MAX
    bhs 2f
    ldrb r1, [r6, r5]
    cmp r2, #0
    it eq
    cmpeq r1, #0
    bne 3f
    movs r2, #1
3:  cmp r2, #0
    it ne
    movne r1, #' '
    b 4f
2:  movs r1, #0
4:  adds r3, r4, r5
    strb.w r1, [r3, #ED_OLD]
    strb.w r1, [r3, #ED_NAME]
    adds r5, #1
    cmp r5, #ED_LEN
    blo 1b
    add r0, r4, #ED_TITLE
    adr r1, in_title
    movs r2, #IN_TITLE_LEN
    ldr r3, =SET_TEXT
    blx r3
    movs r5, #0
    add r6, r4, #ED_CHARS
5:  adds r3, r4, r5
    ldrb.w r2, [r3, #ED_NAME]
    str r2, [sp]                    @ the character and its end
    cmp r2, #0
    it ne
    movne r2, #1
    mov r0, r6
    mov r1, sp
    ldr r3, =SET_TEXT
    blx r3
    adds r6, #0x30
    adds r5, #1
    cmp r5, #ED_LEN
    blo 5b
    movs r0, #EDITOR_VIEW
    movs r1, #EDITOR_PANEL
    bl show
    add sp, #4
    pop {r4-r7, pc}

.thumb_func
in_key:                             @ owns the editor panel's buttons (event, panel): Save and Cancel of a mode 4 editor are here
    ldr r2, [r0, #4]
    cmp r2, #1                      @ a press
    bne 9f
    ldrb r2, [r1, #10]              @ the panel's page with Save and Cancel
    cbnz r2, 9f
    ldr r3, [r1]
    ldrb.w r2, [r3, #ED_MODE]
    cmp r2, #MODE
    bne 9f
    ldrb r2, [r0, #1]
    cbz r2, 1f                      @ Cancel
    cmp r2, #2
    bne 9f
    push {r3, lr}
    mov r0, r3
    bl take
    pop {r3, lr}
1:  movs r0, #GLOBAL_VIEW
    movs r1, #GLOBAL_PANEL
    b show
9:  ldr r12, =KEY_STOCK
    bx r12

.thumb_func
in_cursor:                          @ owns the editor's cursor move (editor, place): mode 4 has NAME_MAX places
    ldrb.w r2, [r0, #ED_MODE]
    cmp r2, #MODE
    bne 1f
    cmp r1, #NAME_MAX - 1
    it hi
    movhi r1, #NAME_MAX - 1
1:  ldr r12, =CURSOR_STOCK
    bx r12

show:                               @ (view, panel)
    push {r4, lr}
    mov r4, r1
    ldr r3, =SHOW_VIEW
    blx r3
    mov r0, r4
    pop {r4, lr}
    ldr r3, =SHOW_PANEL
    bx r3

take:                               @ (editor): its name to the instrument's text; an empty one is the default again
    addw r1, r0, #ED_NAME
    ldr r0, [r0, #ED_INDEX]
    cmp r0, #INSTRUMENTS
    blo nu_put
    bx lr

nu_put:                             @ (instrument, NAME_MAX characters): a new name, from the unit's editor or the computer
    push {r4, lr}
    movs r2, #1
    adr r3, in_named
    strb r2, [r3]
    strb r2, [r3, #1]               @ in_edited: before the text, so a save meanwhile does not take the old names back
    bl put_name
    adr r3, in_named
    movs r2, #1
    strb r2, [r3, #1]               @ and after it: a save in between took the mark with the old name
    ldr r3, =UNSAVED
    movs r2, #1
    strb r2, [r3]                   @ the save worker writes the main store, and in_save the names before it
    pop {r4, pc}

nu_get:                             @ (instrument, out NAME_MAX + 1 bytes): its name, 0s behind it
    ldr r3, =NAMES
    movs r2, #TEXT_STRIDE
    mla r3, r0, r2, r3
    movs r2, #0
    str r2, [r1]
    str r2, [r1, #4]
    strb r2, [r1, #NAME_MAX]
1:  ldrb r0, [r3, r2]
    cbz r0, 2f
    strb r0, [r1, r2]
    adds r2, #1
    cmp r2, #NAME_MAX
    blo 1b
2:  bx lr

put_name:                           @ (instrument, NAME_MAX characters): its text, without the spaces after it
    push {r4, r5, lr}
    ldr r3, =NAMES
    movs r2, #TEXT_STRIDE
    mla r3, r0, r2, r3
    mov r4, r0
    movs r2, #0                     @ the length without them
    movs r5, #0
1:  ldrb r0, [r1, r5]
    cmp r0, #' '
    it ls
    movls r0, #' '
    strb r0, [r3, r5]
    adds r5, #1
    cmp r0, #' '
    it ne
    movne r2, r5
    cmp r5, #NAME_MAX
    blo 1b
    movs r0, #0
    strb r0, [r3, r2]
    cbnz r2, 2f
    ldr r0, in_default              @ 'Inst'
    str r0, [r3]
    ldr r0, in_default + 4          @ ' 1', and its end
    adds r0, r0, r4, lsl #8
    str r0, [r3, #4]
    strb r2, [r3, #8]
2:  pop {r4, r5, pc}

.thumb_func
in_loaded:                          @ after the boot's load of the main store
    push {r3, lr}
    movs r0, #1
    bl decode
    pop {r3, pc}

.thumb_func
in_save:                            @ before the save worker writes the main store
    push {r4, lr}
    adr r4, in_named
    ldrb r0, [r4, #1]
    cbnz r0, 1f
    bl decode                       @ (0) nothing renamed since the last save: the records' names, if they are a set
    cbnz r0, 2f
    ldrb r0, [r4]
    cbz r0, 2f                      @ never named: the records stay the stock ones
1:  movs r0, #0
    strb r0, [r4, #1]
    bl encode
2:  pop {r4, pc}

.thumb_func
in_restored:                        @ after HX Edit's Global Settings write: the names it brought, at once
    push {r3, lr}
    movs r0, #1
    bl decode
    cbz r0, 1f                      @ no set of names: the unit keeps its own
    adr r1, in_named
    movs r0, #0
    strb r0, [r1, #1]
1:  pop {r3, pc}

.thumb_func
in_reset:                           @ after the Global Settings reset, which put the records back to the stock ones
    push {r4, lr}
    adr r1, in_named
    movs r0, #0
    strh r0, [r1]
    movs r4, #0
1:  mov r0, r4
    adr r1, in_blank
    bl put_name
    adds r4, #1
    cmp r4, #INSTRUMENTS
    blo 1b
    pop {r4, pc}

encode:                             @ the names to the records
    push {r4-r8, lr}
    sub sp, #64
    mov r4, sp
    ldr r5, =NAMES
    movs r6, #INSTRUMENTS
1:  movs r7, #0
    movs r1, #0                     @ past the text's end
2:  ldrb r0, [r5, r7]
    cmp r0, #0
    it eq
    moveq r1, #1
    cmp r1, #0
    it ne
    movne r0, #' '
    bl digit
    strb r0, [r4], #1
    adds r7, #1
    cmp r7, #NAME_MAX
    blo 2b
    adds r5, #TEXT_STRIDE
    subs r6, #1
    bne 1b
    mov r0, sp
    bl check
    movs r2, #CHECK_CHARS
    movs r3, #BASE
3:  udiv r1, r0, r3
    mls r0, r1, r3, r0
    strb r0, [r4], #1
    mov r0, r1
    subs r2, #1
    bne 3b
    mov r4, sp
    ldr r5, =RECORDS_FIRST
    movs r6, #RECORD_COUNT
4:  movs r0, #0
    movs r7, #5
5:  ldrb r1, [r4], #1
    mla r0, r0, r3, r1
    subs r7, #1
    bne 5b
    movs r1, #INT
    str r1, [r5]
    str r0, [r5, #4]
    adds r5, #RECORD
    subs r6, #1
    bne 4b
    add sp, #64
    pop {r4-r8, pc}

decode:                             @ (over a rename not saved yet, too) -> r0 1 when the records hold a set of names, which are the texts then
    push {r4-r8, lr}
    sub sp, #80
    str r0, [sp, #72]
    mov r4, sp
    ldr r5, =RECORDS_FIRST
    movs r6, #RECORD_COUNT
    movs r3, #BASE
1:  ldrb r0, [r5]
    cmp r0, #INT
    bne 8f
    ldr r0, [r5, #4]
    movs r7, #5
2:  udiv r1, r0, r3                 @ the last of the five first
    mls r0, r1, r3, r0
    subs r7, #1
    strb r0, [r4, r7]
    mov r0, r1
    cmp r7, #0
    bne 2b
    cbnz r0, 8f                     @ more than five characters hold
    adds r4, #5
    adds r5, #RECORD
    subs r6, #1
    bne 1b
    mov r0, sp
    bl check
    mov r4, r0
    add r5, sp, #CHARS + CHECK_CHARS
    movs r0, #0
    movs r7, #CHECK_CHARS
4:  ldrb r1, [r5, #-1]!
    mla r0, r0, r3, r1
    subs r7, #1
    bne 4b
    cmp r0, r4
    bne 8f
    mrs r4, primask                 @ no rename comes between the look at its mark and the last text (a few microseconds)
    cpsid i
    ldr r0, [sp, #72]
    cbnz r0, 3f
    adr r1, in_named
    ldrb r0, [r1, #1]
    cbnz r0, 7f                     @ renamed since in_save looked: that name counts, in_save writes it
3:  movs r6, #0
    mov r5, sp
5:  add r8, sp, #64
    movs r7, #0
    ldr r3, =CHAR_SET
6:  ldrb r1, [r5], #1
    ldrb r1, [r3, r1]
    strb r1, [r8, r7]
    adds r7, #1
    cmp r7, #NAME_MAX
    blo 6b
    mov r0, r6
    mov r1, r8
    bl put_name
    adds r6, #1
    cmp r6, #INSTRUMENTS
    blo 5b
    msr primask, r4
    adr r1, in_named
    movs r0, #1
    strb r0, [r1]
    b 9f
7:  msr primask, r4
8:  movs r0, #0
9:  add sp, #80
    pop {r4-r8, pc}

digit:                              @ (character) -> r0 its place in the editor's set, 0 (a space) when it has none; keeps r1
    push {r1, r2, r3, lr}
    ldr r2, =CHAR_SET
    movs r3, #0
1:  ldrb r1, [r2, r3]
    cmp r1, r0
    beq 2f
    adds r3, #1
    cmp r3, #BASE
    blo 1b
    movs r3, #0
2:  mov r0, r3
    pop {r1, r2, r3, pc}

check:                              @ (CHARS digits) -> r0 their check, below BASE^CHECK_CHARS; keeps r3
    push {r3, r4, lr}
    ldr r1, =CHECK_START
    movs r2, #0
    movs r4, #31
1:  ldrb r3, [r0, r2]
    mla r1, r1, r4, r3
    adds r2, #1
    cmp r2, #CHARS
    blo 1b
    ldr r2, =BASE * BASE * BASE * BASE
    udiv r3, r1, r2
    mls r0, r3, r2, r1
    pop {r3, r4, pc}

.include "inst_names_usb.inc"       @ the command that reads and sets them from the computer

HXTRA_SETTING_GET
.ltorg
.balign 4
in_default:
    .ascii "Inst 1\0\0"
in_blank:
    .ascii "        "
in_title:
    .asciz "Rename Instrument"
.balign 4
in_named:                           @ whether any name was ever given
    .byte 0
in_edited:                          @ whether one was since the last save
    .byte 0
.balign 4
