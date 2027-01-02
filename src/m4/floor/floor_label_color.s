@ floor_label_color.s - Helix Floor: HXtra's settings' labels in Global Settings in Label Color's colour, apart from the stock white
@ ones (tools/patch_floor_label_color.py; the HX Stomp's src/m4/label_color.s, its Global Settings half).
@ The patch puts its own lines before these: VIRTUAL_GET, LABEL_CONTAINER, COLOURS (a colour for each value of Label Color).
.syntax unified
.thumb
.equ LABEL_COLOUR, 0x280cd88d       @ (slot, 0xRRGGBB): the slot's label colour
.equ PAGE_PAINT, 0x280c2ee9         @ (panel): the page shown, its labels' colours too; takes the widgets' lock and redraws
.equ FIRST, 58                      @ bit 0 of label_bits: patch_floor_menu.SPARE's lowest ID
.equ BITS, 80                       @ IDs FIRST..FIRST+79, every spare one (the patch checks)
.equ VIRTUAL, 0xcc                  @ floor_setting_ids.VIRTUAL_IDS: all of them HXtra's
.equ VIRTUAL_COUNT, 0xfa - VIRTUAL

.thumb_func
.global label_colour
label_colour:                       @ the section paint 0x280c2ee8's 0x280cd88c(slot, white), the slot's setting ID in r5
    sub.w r3, r5, #VIRTUAL
    cmp r3, #VIRTUAL_COUNT
    blo label_ours
    sub.w r3, r5, #FIRST
    cmp r3, #BITS
    bhs label_set                   @ below FIRST too (unsigned)
    adr r2, bits
    lsr.w r12, r3, #5
    ldr.w r2, [r2, r12, lsl #2]
    rors r2, r3                     @ by the ID's bit in the word (modulo 32)
    lsls r2, r2, #31
    beq label_set
label_ours:
    VIRTUAL_GET r1, r2, LABEL_COLOR_COLOR
    adr r2, colours
    ldr.w r1, [r2, r1, lsl #2]      @ White's is the stock labels' white
label_set:
    ldr r3, =LABEL_COLOUR
    bx r3

.thumb_func
.global label_changed
label_changed:                      @ 0x280c3200, a setting changed (the container's ID for a virtual one): r3 the category, r4 the panel,
                                    @ r5 the ID, {r3, r4, r5, lr} on the stack. Label Color: the page again, so every label takes the colour
    cmp r5, #LABEL_CONTAINER
    bne label_else
    mov r0, r4
    ldr r3, =PAGE_PAINT
    blx r3
    pop {r3, r4, r5, pc}
label_else:
    ldr.w pc, menu_repaint

.ltorg
.balign 4
.global label_menu
label_menu:                         @ where the menu's jump went, mn_repaint (| 1): the patch sets it
menu_repaint:
    .word 0
.global label_bits
label_bits:                         @ HXtra's setting IDs, bit (ID - FIRST): the patch sets them
bits:
    .space (BITS + 31) / 32 * 4
colours:
    COLOURS
