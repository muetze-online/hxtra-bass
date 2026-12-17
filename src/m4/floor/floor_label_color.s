@ floor_label_color.s - Helix Floor: HXtra's settings' labels in Global Settings in Teal, apart from the stock white ones
@ (tools/patch_floor_label_color.py; the HX Stomp's src/m4/label_color.s, its Global Settings half).
.syntax unified
.thumb
.equ LABEL_COLOUR, 0x280cd88d       @ (slot, 0xRRGGBB): the slot's label colour
.equ TEAL, 0x3cceb5                 @ tools/features/tap_color.py TEXTS[5], the Stomp's label Teal

.thumb_func
.global label_colour
label_colour:                       @ the section paint 0x280c2ee8's 0x280cd88c(slot, white), the slot's setting ID in r5
    adr.w r2, ids
label_next:
    ldrh r3, [r2], #2
    cbz r3, label_set
    cmp r3, r5
    bne label_next
    ldr r1, =TEAL
label_set:
    ldr r3, =LABEL_COLOUR
    bx r3

.ltorg
.balign 4
.global label_ids
label_ids:                          @ HXtra's setting IDs, 0-terminated: the patch fills them in
ids:
    .space 32
