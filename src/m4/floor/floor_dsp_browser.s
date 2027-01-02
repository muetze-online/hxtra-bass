@ floor_dsp_browser.s - Helix Floor: each model's DSP cost in the model browser, right-aligned at the end of its row
@ (tools/patch_floor_dsp_browser.py; the HX Stomp's src/m4/dsp_meter.s, its browser half).
@
@ The Floor's browser does not draw: it is lists of text widgets, which the firmware erases and draws itself. This module
@ keeps one more list of 8 rows beside the model list (browser + MODELS) and runs after the browser's stock paint, which
@ the boot registers from a literal (the patch points it at db_paint). Each paint it reads the shown models' costs, sets
@ a row's text, colour and visibility only where they changed (each set marks the row for repainting), then has the stock
@ list functions erase and draw its rows. A row shows when the model row beside it shows, the model has a cost and
@ Global Settings "DSP Meter / Blocks" (ID 74, dsp_meter's; stock default 1) is not 0. The costs are the firmware's own
@ declared ones (hundredths of a per cent), shown in whole per cent as the home view's block labels.
.syntax unified
.thumb
.equ STOCK_PAINT, 0x280cb84d        @ the browser's paint (frame, browser)
.equ BROWSER_LEVEL, 0x281043e9      @ (out byte): the level that picks the list, as the stock fill reads it
.equ BROWSER_COUNT, 0x2814781d      @ (category, subcategory) -> how many models, negative for none
.equ BROWSER_ITEM, 0x28126c71       @ (category, subcategory, index, &item) -> < 0 for none; item: kind, model, second model
.equ BROWSER_COST, 0x28134fb5       @ (item, &cost) -> < 0 for none; the second model's cost included
.equ GET_VALUE, 0x28150829          @ (id, out): a Global Setting, value at out + 4
.equ ID_BLOCKS, 74
.equ LIST_INIT, 0x2808e43d          @ (list): its labels and nodes from its fields
.equ LIST_TEXT, 0x2808e391          @ (list, row, text): copies it, marks the row
.equ LIST_SHOW, 0x2808e361          @ (list, row, on)
.equ LIST_COLOUR, 0x2808e3c5        @ (list, row, 0xRRGGBB)
.equ LABEL_MARK, 0x2808de25         @ (label): marks it for repainting, when visible
.equ LIST_ERASE, 0x2808e22d         @ (frame, frame, list): the marked rows' old places
.equ LIST_PAINT, 0x2808e27d         @ (frame, frame, list)
.equ WLOCK, 0x2808ee39              @ the widget lock (nests)
.equ WUNLOCK, 0x2808ee45
.equ MODELS, 0x13fc                 @ browser + this: the model list (8 rows, x 483, y 25, 39 apart)
.equ MODE, 0x43                     @ browser + this: which columns the stock shows (0x280c9acc's switch; 0 the cursor in the
                                    @ categories, 1 in the subcategories, 2 in the models)
.equ FIRST, 0x49                    @ browser + this: the first shown model's index (0 when the list has fewer than 8)
.equ CATEGORY, 0x4f                 @ browser + this + level: the category, + SUB the subcategory
.equ SUB, 0x51
.equ ROWS, 8
.equ RIGHT, 790                     @ the rows' right edge (anchor 2, top right); the longest stock name ends near x 670
.equ TEXT_LEN, 8
.equ L_TEXT, 0x24                   @ a label (0x30 B): its text buffer, colour, visible flag
.equ L_COLOUR, 0x1c
.equ L_SHOWN, 0x2a
.equ L_NODE, 0x2c                   @ its node in the draw list
.equ N_DIRTY, 0x24                  @ a node: 1 = to be painted

.thumb_func
.global db_paint
db_paint:                           @ r0 the frame, r1 the browser
    push {r4-r11, lr}
    sub sp, #48                     @ 0 the level, 4 an item / a cost, 8 the 8 costs (-1 none), 40 the setting's out
    mov r4, r0
    mov r5, r1
    ldr r3, =WLOCK                  @ rows the stock paint is about to draw again (the browser opened on the same list, after
    blx r3                          @ another view had the screen): ours beside them too, or they stay off the screen
    bl ensure
    movs r7, #0
mark_row:
    movs r1, #0x30
    movw r0, #MODELS
    add r0, r5
    ldr r0, [r0, #0x20]
    mla r0, r7, r1, r0
    ldr r0, [r0, #L_NODE]
    cbz r0, mark_next
    ldrb.w r0, [r0, #N_DIRTY]
    cmp r0, #1
    bne mark_next
    ldr r0, [r6, #0x20]
    mla r0, r7, r1, r0
    ldr r3, =LABEL_MARK
    blx r3
mark_next:
    adds r7, #1
    cmp r7, #ROWS
    bne mark_row
    ldr r3, =WUNLOCK
    blx r3
    mov r0, r4
    mov r1, r5
    ldr r3, =STOCK_PAINT
    blx r3
    movs r6, #0
    mvn r7, #0
fill_none:
    add r3, sp, #8
    str.w r7, [r3, r6, lsl #2]
    adds r6, #1
    cmp r6, #ROWS
    bne fill_none
    movs r0, #ID_BLOCKS
    add r1, sp, #40
    movs r2, #0
    str r2, [sp, #44]
    ldr r3, =GET_VALUE
    blx r3
    ldr r0, [sp, #44]
    cmp r0, #0
    beq show                        @ off: every row hides
    ldrb r0, [r5, #MODE]            @ the stock shows the model list in modes 2 (and above 7), 6 and 7, and in 3, a split's: four
                                    @ types, which the level's category does not name, so no costs there
    cmp r0, #2
    blo show
    beq models_drawn
    cmp r0, #6
    blo show
models_drawn:
    mov r0, sp
    ldr r3, =BROWSER_LEVEL
    blx r3
    ldrb r0, [sp]
    add r6, r5, r0
    ldrb r8, [r6, #CATEGORY]
    ldrb r9, [r6, #SUB]
    mov r0, r8
    mov r1, r9
    ldr r3, =BROWSER_COUNT
    blx r3
    mov r10, r0                     @ the count (negative: none)
    movs r11, #0                    @ the first shown index
    cmp r10, #ROWS
    blt costs
    ldrb r11, [r5, #FIRST]
costs:
    movs r6, #0
cost_row:
    add r2, r11, r6
    cmp r2, r10
    bge cost_next
    mov r0, r8
    mov r1, r9
    add r3, sp, #4
    ldr r12, =BROWSER_ITEM
    blx r12
    cmp r0, #0
    blt cost_next
    ldr r0, [sp, #4]
    add r1, sp, #4
    ldr r3, =BROWSER_COST
    blx r3
    cmp r0, #0
    blt cost_next
    ldr r0, [sp, #4]
    cmp r0, #0
    blt cost_next
    adds r0, #50
    movs r1, #100
    udiv r0, r0, r1                 @ whole per cent, rounded
    movw r1, #999                   @ three digits: the text's room on the stack
    cmp r0, r1
    it hi
    movhi r0, r1
    add r3, sp, #8
    str.w r0, [r3, r6, lsl #2]
cost_next:
    adds r6, #1
    cmp r6, #ROWS
    bne cost_row
show:
    ldr r3, =WLOCK
    blx r3
    bl ensure                       @ r6 our list
    movs r7, #0                     @ the row
row:
    ldr r0, [r6, #0x20]             @ our label of the row
    movs r1, #0x30
    mla r8, r7, r1, r0
    movw r0, #MODELS
    add r0, r5
    ldr r0, [r0, #0x20]
    mla r9, r7, r1, r0              @ the model row's label
    add r3, sp, #8
    ldr.w r10, [r3, r7, lsl #2]     @ the cost, -1 none
    ldrb r0, [r9, #L_SHOWN]
    cmp r0, #0
    it eq
    mvneq r10, #0
    cmp r10, #0
    blt row_hide
    mov r0, r10                     @ the text, where it changed
    add r1, sp, #4
    bl decimal
    ldr r0, [r8, #L_TEXT]
    add r1, sp, #4
    bl same
    cbnz r0, row_colour
    mov r0, r6
    mov r1, r7
    add r2, sp, #4
    ldr r3, =LIST_TEXT
    blx r3
row_colour:                         @ the model row's (white, grey where the model cannot load)
    ldr r2, [r9, #L_COLOUR]
    ldr r0, [r8, #L_COLOUR]
    cmp r0, r2
    beq row_on
    mov r0, r6
    mov r1, r7
    ldr r3, =LIST_COLOUR
    blx r3
row_on:
    ldrb r0, [r8, #L_SHOWN]
    cbnz r0, row_next
    mov r0, r6
    mov r1, r7
    movs r2, #1
    ldr r3, =LIST_SHOW
    blx r3
    b row_next
row_hide:
    ldrb r0, [r8, #L_SHOWN]
    cbz r0, row_next
    mov r0, r6
    mov r1, r7
    movs r2, #0
    ldr r3, =LIST_SHOW
    blx r3
row_next:
    adds r7, #1
    cmp r7, #ROWS
    bne row
    mov r0, r4
    mov r1, r4
    mov r2, r6
    ldr r3, =LIST_ERASE
    blx r3
    mov r0, r4
    mov r1, r4
    mov r2, r6
    ldr r3, =LIST_PAINT
    blx r3
    ldr r3, =WUNLOCK
    blx r3
    add sp, #48
    pop {r4-r11, pc}

ensure:                             @ -> r6 our list, its fields and labels set up the first time (under the widget lock)
    push {r0-r3, lr}
    adr.w r6, db_list
    ldr r0, [r6, #0x20]
    cbnz r0, ensure_done
    adr.w r0, db_labels
    str r0, [r6, #0x20]
    adr.w r0, db_nodes
    str r0, [r6, #0x24]
    adr.w r0, db_texts
    str r0, [r6, #0x28]
    adr.w r1, db_bufs
    movs r2, #0
ensure_text:
    str.w r1, [r0, r2, lsl #2]
    adds r1, #TEXT_LEN
    adds r2, #1
    cmp r2, #ROWS
    bne ensure_text
    mov r0, r6
    ldr r3, =LIST_INIT
    blx r3
    movs r1, #0                     @ hidden until a paint shows them (the init leaves the visible flag set)
ensure_hide:
    ldr r0, [r6, #0x20]
    movs r2, #0x30
    mla r0, r1, r2, r0
    movs r2, #0
    strb r2, [r0, #L_SHOWN]
    adds r1, #1
    cmp r1, #ROWS
    bne ensure_hide
ensure_done:
    pop {r0-r3, pc}

decimal:                            @ r0 a number 0..9999, r1 out: its digits, 0-terminated
    push {r4, lr}
    movs r2, #0                     @ the digits, reversed, on the stack
    movs r4, #10
decimal_div:
    udiv r3, r0, r4
    mls r12, r3, r4, r0
    add r12, #'0'
    push {r12}
    adds r2, #1
    mov r0, r3
    cmp r0, #0
    bne decimal_div
decimal_out:
    pop {r3}
    strb r3, [r1], #1
    subs r2, #1
    bne decimal_out
    strb r2, [r1]
    pop {r4, pc}

same:                               @ r0, r1 two texts -> r0 1 when equal
    ldrb r2, [r0], #1
    ldrb r3, [r1], #1
    cmp r2, r3
    bne same_no
    cmp r2, #0
    bne same
    movs r0, #1
    bx lr
same_no:
    movs r0, #0
    bx lr

.ltorg
.balign 4
db_list:                            @ the list's fields, as the stock model list's (constructor 0x280cc1bc)
    .word ROWS                      @ 0 rows
    .word 0xffffffff                @ 4 the selected row: none
    .word RIGHT                     @ 8 x
    .word 25                        @ 0xc y
    .word 39                        @ 0x10 the rows' pitch
    .byte 2, 0, 0, 0                @ 0x14 the anchor: top right
    .byte 3, 3, 0, 0                @ 0x18 the font, the selected row's (the model list's unselected)
    .word 0xffffff                  @ 0x1c the colour
    .word 0, 0, 0                   @ 0x20 labels, 0x24 nodes, 0x28 texts: set by ensure
    .word TEXT_LEN                  @ 0x2c a text's room
db_texts:
    .space ROWS * 4
db_bufs:
    .space ROWS * TEXT_LEN
db_labels:
    .space ROWS * 0x30
db_nodes:
    .space ROWS * 0x28
