@ floor_label_param.s - Helix Floor: the Edit view's labels of the block parameters HXtra adds in Teal, apart from the stock
@ white ones (tools/patch_floor_label_color.py; the HX Stomp's src/m4/label_color.s, its Edit view half).
.syntax unified
.thumb
.equ LABEL_COLOUR, 0x280cd88d       @ (slot, 0xRRGGBB): the slot's label colour
.equ LABEL_TEXT, 0x280cd809         @ (slot 0..5, text): the slot's label, past the test the jump to label_text stands in for
.equ LABELS, 0x281b8acc + 3 * 0x30  @ the six slots' label objects, 0x30 each
.equ COLOUR, 0x1c                   @ ... their colour
.equ TEAL, 0x3cceb4                 @ floor_label_color.s's but for blue's last bit: tells this module's labels from the settings',
                                    @ which their paint colours before it writes the text
.equ TABLE, 0x7ab1e7ab              @ label_table's address: the patch fills it in
.equ SECOND_MODEL, 0x1b             @ in the knob drawer 0x280ad17c's frame: 1 for a block's second model (an Amp+Cab's Cab)
.equ PARAM_INDEX, 0xa4              @ ... the parameter's index within the model, as 0x280926dc leaves it

.thumb_func
.global label_text
label_text:                         @ 0x280cd804, every label text: a Teal left by a block's parameter goes back to white
label_any:
    cmp r0, #5
    bhi label_none
    add.w r2, r0, r0, lsl #1
    ldr r3, =LABELS + COLOUR
    add.w r2, r3, r2, lsl #4
    ldr r2, [r2]
    ldr r3, =TEAL
    cmp r2, r3
    bne label_write
    push {r0, r1, r4, lr}
    mvn r1, #0xff000000
    ldr r3, =LABEL_COLOUR
    blx r3
    pop {r0, r1, r4, lr}
label_write:
    ldr r3, =LABEL_TEXT
    bx r3
label_none:
    bx lr

.thumb_func
.global label_param
label_param:                        @ the knob drawer's 0x280cd804(slot, name), its block info in r5
    ldrb.w r2, [sp, #SECOND_MODEL]
    cmp r2, #0
    ite eq
    ldreq.w r3, [r5, #1]            @ the model's preset ID
    ldrne.w r3, [r5, #5]
    ldrb.w r2, [sp, #PARAM_INDEX]
    push {r0, r1, r4, lr}
    ldr r1, =TABLE
label_find:
    ldrh r4, [r1], #4
    cbz r4, label_stock
    cmp r4, r3
    bne label_find
    ldrb r4, [r1, #-2]
    cmp r2, r4
    blo label_find
    ldr r1, =TEAL
    ldr r3, =LABEL_COLOUR
    blx r3
    pop {r0, r1, r4, lr}
    b label_write
label_stock:
    pop {r0, r1, r4, lr}
    b label_any

.ltorg
.balign 4
.global label_table
label_table:                        @ u16 preset ID, u8 the first HXtra parameter's index, u8 0; a zero word ends it: the patch appends it
