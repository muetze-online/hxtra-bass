@ floor_menu.s - Helix Floor: HXtra's settings in Global Settings: pages behind the stock one of Footswitches, EXP Pedals and
@ Displays, and a category of their own, the seventh icon (tools/patch_floor_menu.py). The category half is HX Unbound Floor's helix-floor/floor/m4/settings.s at a8e57c1
@ (github.com/Suddl3/hx-unbound-floor, by headnoodle, GPL-3.0), its names and texts changed; its carrying of values over an
@ install (fs_keep, fs_saved) is left out: an install sets HXtra's settings to their defaults, as before.
@
@ Trampolines (8 bytes each, ldr.w pc, [pc]) enter here:
@ - mn_limits over the limits function 0x2814ea2c (r0 = a 40-byte Global Settings record, ID at +4), which the firmware calls for
@   every record at boot and on "Restore Global Settings". For the IDs in mn_tab it writes the record as the stock code writes an
@   int setting - {type 2, u32} pairs at +8 value, +0x10 min, +0x18 max, +0x20 default, value = default - and returns 0. Other
@   IDs go on to the stock code (its first two instructions replayed), where the older features have their own limits cases.
@ - mn_text over the value-text function 0x280941c0 (r0 ID, r1 -> {type, -, -, -, u32 value}, r2 out, r3 size): for the IDs in
@   mn_tab with texts the choice's string, the value clamped to the range, at most size - 1 characters and a NUL; returns 0. An ID
@   with text offset 0 (a range only) and other IDs go to
@   mn_next (the other features' value texts) or to the stock code.
@ - The stock grid code is patched in place for a 4 x 2 grid (the patch); these hooks handle category 6:
@   mn_hilite replaces the grid's highlight block: dim / lit image and grey / white label for the old and new category, with
@   category 6's widgets (mn_w7) outside the packed menu block; mn_init7 / mn_paint7 / mn_show7 create, paint and invalidate
@   them at the ends of the menu's init, paint and show handler;
@   mn_slot (slot -> setting ID's default case), mn_turn / mn_press (knob turn / press switches), mn_repaint (the
@   changed-setting repaint switch) give category 6 HXtra's page table and pass 0..5 on to the stock cases, which read the page
@   tables the patch re-points to longer ones. Only the repaint's cases for categories 3..5 know no page (they have one in the
@   stock): for a later page there mn_repaint goes over the slots as for category 6;
@   mn_title sets the knob panel's title for each HXtra page, else the stock title.
@ The 7-entry arrays the stock code reads through re-pointed literals (page counts, titles, icons) are here too.
@
@ Position independent. The patch puts the table in a place of its own (its address at mn_tab): u32 count, then per ID 12 bytes {u16 id, u16 max, u16 default,
@ u16 0, u32 offset of its first string from the table, or 0: its texts are its feature's}, then the strings (16 bytes per choice), the page table and the titles.
.syntax unified
.thumb
.fpu fpv4-sp-d16                    @ (the replayed vpush {d8})

.equ LIMITS_REST, 0x2814ea37        @ the limits function after its first two instructions
.equ LIMITS_ERR, 0x2814f0f1         @ its out-of-range path (the bge.w the trampoline covers half of)
.equ TEXT_REST, 0x280941c9          @ the value-text function after its first two instructions
.equ E_SIZE, 12
.equ LOCK, 0x2808ee39               @ the GUI widget lock / unlock
.equ UNLOCK, 0x2808ee45
.equ SET_IMAGE, 0x2808e605          @ (image widget, picture index)
.equ SET_COLOUR, 0x2808e081         @ (label, rgb24)
.equ ERASE_IMAGE, 0x2808e4e1        @ (target, target, widget)
.equ ERASE_LABEL, 0x2808de51
.equ PAINT_IMAGE, 0x2808e56d
.equ PAINT_LABEL, 0x2808de85
.equ INVAL_IMAGE, 0x2808e4c5        @ (widget)
.equ INVAL_LABEL, 0x2808de25
.equ IMAGE_INIT, 0x2808e78d         @ (widget, its dirty object)
.equ IMAGE_POS, 0x2808e679          @ (widget, x, y)
.equ IMAGE_ANCHOR, 0x2808e6f5
.equ LABEL_INIT, 0x2808e201
.equ LABEL_POS, 0x2808e009
.equ LABEL_FONT, 0x2808e0b1
.equ LABEL_ANCHOR, 0x2808e141
.equ LABEL_BUFFER, 0x2808e199       @ (label, buffer, length)
.equ SET_TEXT, 0x2808df41           @ (label, text, length)
.equ SLOT_PAINT, 0x280c2da5         @ (knob panel, slot)
.equ SET_TITLE, 0x280cd275          @ (text): the knob panel's title
.equ STOCK_TITLES, 0x280c3ebc       @ u32[6]: the stock categories' title strings
.equ HILITE_DONE, 0x280c3f83        @ the grid's move after its highlight block
.equ REDRAW, 0x2808a061
.equ TURN_JOIN, 0x280c3b49          @ knob turn with r4 = the ID
.equ TURN_NONE, 0x280c3b35
.equ PRESS_JOIN, 0x280c375f         @ knob press with r5 = the ID
.equ PRESS_NONE, 0x280c3791
.equ REPAINT_DONE, 0x280c3231
.equ REPAINT_NONE, 0x280c3561
.equ TITLE_BACK, 0x280c2f5f
.equ COLOUR_DIM, 0x666666           @ an unselected category's label
.equ HX, 6                          @ HXtra's category
.equ ONE_PAGE, 3                    @ from here to HX the stock categories have one page, and the patch's behind it
.equ PAGE_ID, 0x280c2cd9            @ (knob panel, slot) -> the ID there, for any category and page
.equ W7_LABEL, 0x50                 @ mn_w7: image widget +0 (dirty +0x24), label +0x50 (dirty +0x80, buffer +0xa8)
.equ GRID_X, 490                    @ HXtra's cell (column 2, row 1 of the 4 x 2 grid) as the init makes it
.equ GRID_Y, 249
.equ LABEL_Y, 283
.equ MENU, 0x2818884c               @ the menu's widgets: pictures +0xfc (0x24 apart: +0xc x, +0x10 y), labels +0x2c4
.equ PICTURES, 0xfc                 @ (0x30 apart: +8 x, +0xc y), by category
.equ LABELS, 0x2c4
.equ DIM_ICON, 690
.equ VIRTUAL, 0xcc                  @ floor_setting_ids.VIRTUAL_IDS: a change of one is told as its container's
.equ VIRTUAL_COUNT, 0xfa - VIRTUAL
.equ HX_NAME_LENGTH, 6              @ of hx_name, without its 0


.thumb_func
.global mn_limits
mn_limits:                          @ r0 the record; lr the caller
    push {r4, lr}
    ldr r3, [r0, #4]
    bl find
    cbz r1, lim_stock
    movs r2, #2                     @ an int
    strb r2, [r0, #8]
    strb r2, [r0, #0x10]
    strb r2, [r0, #0x18]
    strb r2, [r0, #0x20]
    movs r2, #0
    str r2, [r0, #0x14]
    ldrh r2, [r1, #2]
    str r2, [r0, #0x1c]
    ldrh r2, [r1, #4]
    str r2, [r0, #0x24]
    str r2, [r0, #0xc]
    movs r0, #0
    pop {r4, pc}
lim_stock:
    pop {r4, lr}
    ldr r3, [r0, #4]                @ the two instructions the trampoline covers
    cmp.w r3, #0x17e
    bge lim_err
    ldr pc, =LIMITS_REST
lim_err:
    ldr pc, =LIMITS_ERR

find:                               @ r3 an ID -> r1 its entry, or 0; uses r2, r12
    ldr r1, tab_at
    ldr r2, [r1], #4
find_next:
    cbz r2, find_none
    ldrh r12, [r1]
    cmp r12, r3
    it eq
    bxeq lr
    adds r1, #E_SIZE
    subs r2, #1
    b find_next
find_none:
    movs r1, #0
    bx lr

.thumb_func
.global mn_text
mn_text:                            @ r0 ID, r1 -> value, r2 out, r3 size
    push {r1, r2, r3, lr}
    mov r3, r0
    bl find
    cbz r1, text_else
    ldr r12, [r1, #8]               @ offset 0: a range only, the feature has the texts
    cmp.w r12, #0
    bne text_ours
text_else:
    pop {r1, r2, r3, lr}
    ldr r12, next
    cmp r12, #0
    it ne
    bxne r12                        @ the other features' value texts
    push.w {r4, r5, r6, r7, r8, r9, lr}  @ the two instructions the trampoline covers
    vpush {d8}
    ldr pc, =TEXT_REST
text_ours:                          @ the stack: r1 (+0), r2 out (+4), r3 size (+8), lr
    ldr r0, [sp]
    ldr r0, [r0, #4]                @ the value; past the range the default
    ldrh r2, [r1, #2]
    cmp r0, r2
    it hi
    ldrhhi r0, [r1, #4]
    ldr r2, [r1, #8]
    ldr r12, tab_at
    add r12, r2
    add.w r12, r12, r0, lsl #4
    ldr r2, [sp, #4]
    ldr r3, [sp, #8]
    subs r3, #1
    blt text_done
text_char:
    cbz r3, text_end
    ldrb r0, [r12], #1
    cbz r0, text_end
    strb r0, [r2], #1
    subs r3, #1
    b text_char
text_end:
    movs r0, #0
    strb r0, [r2]
text_done:
    movs r0, #0
    pop {r1, r2, r3, pc}

@ ---- HXtra's category ----------------------------------------------------------------------------------------

.thumb_func
.global mn_hilite
mn_hilite:                          @ 0x280c3f2c: r4 the menu data, r6 the old category, r5 the new one
    ldr r3, =LOCK
    blx r3
    mov r0, r6
    movs r1, #0
    bl hl_one
    mov r0, r5
    movs r1, #1
    bl hl_one
    ldr r3, =UNLOCK
    blx r3
    ldr pc, =HILITE_DONE

hl_one:                             @ r0 a category, r1 1 lit / 0 dim (r7, r8 are free in the grid's move)
    push {r7, lr}
    mov r7, r0
    mov r8, r1
    cmp r7, #HX
    beq hl_own
    movs r2, #0x24
    mla r0, r7, r2, r4
    adds r0, #0xfc
    b hl_image
hl_own:
    adr.w r0, w7
hl_image:
    adr.w r2, dim7
    cmp.w r8, #0
    it ne
    addne r2, #28                   @ mn_lit7
    ldr.w r1, [r2, r7, lsl #2]
    ldr r3, =SET_IMAGE
    blx r3
    cmp r7, #HX
    beq hl_ownl
    movs r2, #0x30
    mla r0, r7, r2, r4
    add.w r0, r0, #0x2c4
    b hl_colour
hl_ownl:
    adr.w r0, w7
    adds r0, #W7_LABEL
hl_colour:
    cmp.w r8, #0
    ite eq
    ldreq r1, =COLOUR_DIM
    mvnne r1, #0xff000000           @ white
    ldr r3, =SET_COLOUR
    blx r3
    pop {r7, pc}

.thumb_func
.global mn_init7
mn_init7:                           @ 0x280c4420, the menu's init end: r0-r2 the last label's set-text arguments
    pop.w {r4, r5, r6, r7, r8, r9, r10, r11, lr}   @ the replay
    push {r0, r1, r2, r4, r5, r6, r7, lr}
    bl make7
    pop {r0, r1, r2, r4, r5, r6, r7, lr}
    ldr pc, =SET_TEXT               @ the replayed tail call

.thumb_func
.global mn_make7
mn_make7:                           @ HXtra's cell's widgets, as the stock init makes the others (callable on its own)
make7:
    push {r4, r5, r6, lr}
    adr.w r4, w7
    movs r0, #0                     @ cleared first, as the stock init clears its block
    movs r1, #0
clear7:
    str r0, [r4, r1]
    adds r1, #4
    cmp r1, #0xc0
    bne clear7
    add r5, r4, #W7_LABEL
    mov r0, r4
    add r1, r4, #0x24
    ldr r3, =IMAGE_INIT
    blx r3
    mov r0, r4
    movw r1, #GRID_X
    movs r2, #GRID_Y
    ldr r3, =IMAGE_POS
    blx r3
    mov r0, r4
    movs r1, #4                     @ centred, as the stock icons
    ldr r3, =IMAGE_ANCHOR
    blx r3
    mov r0, r4
    movw r1, #DIM_ICON
    ldr r3, =SET_IMAGE
    blx r3
    mov r0, r5
    add r1, r5, #0x30
    ldr r3, =LABEL_INIT
    blx r3
    mov r0, r5
    movw r1, #GRID_X
    movw r2, #LABEL_Y
    ldr r3, =LABEL_POS
    blx r3
    mov r0, r5
    movs r1, #0                     @ the stock labels' font
    ldr r3, =LABEL_FONT
    blx r3
    mov r0, r5
    ldr r1, =COLOUR_DIM
    ldr r3, =SET_COLOUR
    blx r3
    mov r0, r5
    movs r1, #1                     @ top centre
    ldr r3, =LABEL_ANCHOR
    blx r3
    mov r0, r5
    add r1, r5, #0x58
    movs r2, #0
    ldr r3, =LABEL_BUFFER
    blx r3
    mov r0, r5
    adr.w r1, hx_name
    movs r2, #HX_NAME_LENGTH
    ldr r3, =SET_TEXT
    blx r3
    pop {r4, r5, r6, pc}

.thumb_func
.global mn_paint7
mn_paint7:                          @ 0x280c4128, the menu's paint end: r4 its target (r5-sl free before the replay)
    adr.w r6, w7
    add r7, r6, #W7_LABEL
    mov r0, r4
    mov r1, r4
    mov r2, r6
    ldr r3, =ERASE_IMAGE
    blx r3
    mov r0, r4
    mov r1, r4
    mov r2, r7
    ldr r3, =ERASE_LABEL
    blx r3
    mov r0, r4
    mov r1, r4
    mov r2, r6
    ldr r3, =PAINT_IMAGE
    blx r3
    mov r0, r4
    mov r1, r4
    mov r2, r7
    ldr r3, =PAINT_LABEL
    blx r3
    pop.w {r4, r5, r6, r7, r8, r9, r10, lr}        @ the replay
    ldr pc, =UNLOCK

.thumb_func
.global mn_show7
mn_show7:                           @ 0x280c41f0, the menu's show handler end (r1 = 1; r4-r6 the replay pops)
    ldr r4, =MENU                   @ placed as its neighbours are: column 2 (category 2), row 1 (category 4)
    adr.w r5, w7
    ldr.w r1, [r4, #PICTURES + 2 * 0x24 + 0xc]
    ldr.w r2, [r4, #PICTURES + 4 * 0x24 + 0x10]
    ldr r0, [r5, #0xc]
    ldr r3, [r5, #0x10]
    cmp r0, r1
    it eq
    cmpeq r3, r2
    beq show_label
    mov r0, r5
    ldr r3, =IMAGE_POS
    blx r3
show_label:
    adds r5, #W7_LABEL
    ldr.w r1, [r4, #LABELS + 2 * 0x30 + 8]
    ldr.w r2, [r4, #LABELS + 4 * 0x30 + 0xc]
    ldr r0, [r5, #8]
    ldr r3, [r5, #0xc]
    cmp r0, r1
    it eq
    cmpeq r3, r2
    beq show_inval
    mov r0, r5
    ldr r3, =LABEL_POS
    blx r3
show_inval:
    adr.w r0, w7
    ldr r3, =INVAL_IMAGE
    blx r3
    adr.w r0, w7
    adds r0, #W7_LABEL
    ldr r3, =INVAL_LABEL
    blx r3
    movs r0, #1                     @ the replay: mov r0, r1; add sp, #8; pop.w {r4-r6, lr}; b.w redraw
    movs r1, #1
    add sp, #8
    pop.w {r4, r5, r6, lr}
    ldr pc, =REDRAW

.thumb_func
.global mn_slot
mn_slot:                            @ 0x280c2d54, slot -> ID for a category past the stock ones: r0 panel, r1 slot, r3 category
slot_id:
    cmp r3, #HX
    bne slot_none
    ldrb r3, [r0, #0xb]             @ the page
    ldr r2, hx_n
    cmp r3, r2
    bhs slot_none
    add.w r3, r3, r3, lsl #1
    add.w r1, r1, r3, lsl #1        @ page * 6 + slot
    ldr r2, hx_ids
    ldrh.w r0, [r2, r1, lsl #1]
    bx lr
slot_none:
    mov.w r0, #0x17e
    bx lr

.thumb_func
.global mn_turn
mn_turn:                            @ 0x280c3b1c, knob turn: r0 the event, r1 the panel, r2 the category, r3 the knob
    cmp r2, #HX
    beq turn_hx
    bhi turn_none
    adr.w r12, turn_cases
    ldr.w pc, [r12, r2, lsl #2]
turn_none:
    ldr pc, =TURN_NONE
turn_hx:
    mov r12, r0
    mov r0, r1
    mov r1, r3
    movs r3, #HX
    bl slot_id
    mov r4, r0
    mov r0, r12
    ldr pc, =TURN_JOIN

.thumb_func
.global mn_press
mn_press:                           @ 0x280c3740, knob press (reset to default): r0 = r4 the panel, r1 the slot, r3 the category
    cmp r3, #HX
    beq press_hx
    bhi press_none
    adr.w r12, press_cases
    ldr.w pc, [r12, r3, lsl #2]
press_none:
    ldr pc, =PRESS_NONE
press_hx:
    bl slot_id
    mov r5, r0
    ldr pc, =PRESS_JOIN

.thumb_func
.global mn_repaint
mn_repaint:                         @ 0x280c3200, a setting changed: r3 the category, r4 the panel, r5 the ID
    cmp r3, #HX
    beq rep_hx
    bhi rep_none
    cmp r3, #ONE_PAGE
    blo rep_stock
    ldrb.w r12, [r4, #0xb]          @ the page
    cmp.w r12, #0
    bne rep_hx
rep_stock:
    adr.w r12, repaint_cases
    ldr.w pc, [r12, r3, lsl #2]
rep_none:
    ldr pc, =REPAINT_NONE
rep_hx:
    push {r6, lr}
    movs r6, #0
rep_slot:                           @ every slot showing the ID, or a virtual setting (its container changed, or not): repainted as the stock cases do
    mov r0, r4
    mov r1, r6
    ldr r3, =PAGE_ID
    blx r3
    cmp r0, r5
    beq rep_paint
    subs r0, #VIRTUAL
    cmp r0, #VIRTUAL_COUNT
    bhs rep_next
rep_paint:
    ldr r3, =LOCK
    blx r3
    mov r0, r4
    mov r1, r6
    ldr r3, =SLOT_PAINT
    blx r3
    ldr r3, =UNLOCK
    blx r3
rep_next:
    adds r6, #1
    cmp r6, #6
    bne rep_slot
    pop {r6, lr}
    ldr pc, =REPAINT_DONE

.thumb_func
.global mn_title
mn_title:                           @ 0x280c2f54, the knob panel's title: r2 the category, r6 the panel
    cmp r2, #HX
    bne title_stock
    ldrb r3, [r6, #0xb]
    ldr r1, hx_n
    cmp r3, r1
    it hs
    movhs r3, #0
    ldr r1, hx_titles
    ldr.w r0, [r1, r3, lsl #2]
    b title_set
title_stock:
    ldr r3, =STOCK_TITLES
    ldr.w r0, [r3, r2, lsl #2]
title_set:
    ldr r3, =SET_TITLE
    blx r3
    ldr pc, =TITLE_BACK

    .ltorg
    .align 2
turn_cases:                         @ the stock switches' cases for categories 0..5 (their tbb tables)
    .word 0x280c3bb7, 0x280c3ba5, 0x280c3b93, 0x280c3b81, 0x280c3b6f, 0x280c3b39
press_cases:
    .word 0x280c3795, 0x280c37a7, 0x280c37b9, 0x280c37cb, 0x280c37dd, 0x280c374f
repaint_cases:
    .word 0x280c323d, 0x280c327d, 0x280c32eb, 0x280c328b, 0x280c32bb, 0x280c3211
.global mn_dim7
mn_dim7:                            @ the grid pictures: dim, then lit (28 bytes on), by category
dim7:
    .word 682, 694, 692, 688, 686, 684, 690
.global mn_lit7
mn_lit7:
    .word 683, 695, 693, 689, 687, 685, 691
.global mn_icons7
mn_icons7:                          @ the knob panel's pictures by category (literals re-pointed here)
    .word 381, 477, 447, 427, 418, 397, 435
.global mn_titles7
mn_titles7:                         @ the patch: the stock title pointers and mn_hx_name's address (literal re-pointed)
    .space 28
.global mn_counts7
mn_counts7:                         @ the patch: page counts by category (literals re-pointed)
    .space 28
.global mn_hx_n
mn_hx_n:                            @ the patch: its pages
hx_n:
    .word 0
.global mn_hx_ids
mn_hx_ids:                          @ the patch: address of their IDs (u16, 6 a page)
hx_ids:
    .word 0
.global mn_hx_titles
mn_hx_titles:                       @ the patch: address of their titles (a pointer a page)
hx_titles:
    .word 0
.global mn_hx_name
mn_hx_name:
hx_name:
    .asciz "LoXtra"
.if . - hx_name - 1 - HX_NAME_LENGTH
.error "HX_NAME_LENGTH is not the name's length"
.endif
    .align 3
.global mn_w7
mn_w7:                              @ HXtra's cell's image and label widgets
w7:
    .space 0xc0
    .align 2
.global mn_next
mn_next:                            @ where other IDs' value text goes (| 1), or 0: the stock code
next:
    .word 0
.global mn_tab
mn_tab:                             @ the patch: the table's address
tab_at:
    .word 0
