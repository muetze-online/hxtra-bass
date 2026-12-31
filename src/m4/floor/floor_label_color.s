@ floor_label_color.s - Helix Floor: HXtra's settings' labels in Global Settings in Teal, apart from the stock white ones
@ (tools/patch_floor_label_color.py; the HX Stomp's src/m4/label_color.s, its Global Settings half).
.syntax unified
.thumb
.equ LABEL_COLOUR, 0x280cd88d       @ (slot, 0xRRGGBB): the slot's label colour
.equ TEAL, 0x3cceb5                 @ tools/features/tap_color.py TEXTS[5], the Stomp's label Teal
.equ FIRST, 58                      @ bit 0 of label_bits: patch_floor_menu.SPARE's lowest ID
.equ BITS, 80                       @ IDs FIRST..FIRST+79, every spare one (the patch checks)
.equ VIRTUAL, 0xcc                  @ floor_setting_ids.VIRTUAL_IDS: all of them HXtra's
.equ VIRTUAL_COUNT, 0xfa - VIRTUAL

.thumb_func
.global label_colour
label_colour:                       @ the section paint 0x280c2ee8's 0x280cd88c(slot, white), the slot's setting ID in r5
    sub.w r3, r5, #VIRTUAL
    cmp r3, #VIRTUAL_COUNT
    blo label_teal
    sub.w r3, r5, #FIRST
    cmp r3, #BITS
    bhs label_set                   @ below FIRST too (unsigned)
    adr r2, bits
    lsr.w r12, r3, #5
    ldr.w r2, [r2, r12, lsl #2]
    rors r2, r3                     @ by the ID's bit in the word (modulo 32)
    lsls r2, r2, #31
    beq label_set
label_teal:
    ldr r1, =TEAL
label_set:
    ldr r3, =LABEL_COLOUR
    bx r3

.ltorg
.balign 4
.global label_bits
label_bits:                         @ HXtra's setting IDs, bit (ID - FIRST): the patch sets them
bits:
    .space (BITS + 31) / 32 * 4
