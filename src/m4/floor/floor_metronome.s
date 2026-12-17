@ floor_metronome.s - the Metronome block on the Helix Floor, for tools/patch_floor_click.py: the Floor's src/m4/metronome.s.
@ In the signal flow it takes Volume/Pan's teal pictures, with on/off, instead of Looper's grey ones; and it is a plain effect,
@ not a looper, wherever the firmware tests a block's browser category for Looper.
@ Its preset ID is 381 (0x17d), not the Stomp's 181: it takes the block info's two ID bytes (+1, +2) and cannot be an immediate.
@ Each site's block info is the block reader's 0x34-byte record, category at +0xc, preset model ID (u16) at +1.
.syntax unified
.thumb
.equ PRESET_ID, 381                 @ tools/patch_floor_click.py PRESET_ID
.equ TEAL, 0x10                     @ Volume/Pan's browser category
.equ NOT_LOOPER, 5                  @ Modulation, the Tremolo it is copied from: no Looper test site treats it specially
.equ BLOCK_CATEGORY, 0x28147969     @ (model, preset ID, &category) -> <0 on error; 0x19 for a model without Entry 4's category
.equ VOLUME, 0x0e                   @ Volume's block category, teal like the Metronome's
.equ METRONOME, 0x19                @ the Metronome's block category: tools/patch_floor_click.py METRONOME
.equ LED_REST, 0x2808ad5d           @ the colour lookup after its first two instructions (bhi, tbb), Thumb

.global metronome_assign_cat, metronome_led_colour

@ In place of a slot category load, ldrb.w reg, [sp, #off]: the block info at sp+off-0xc, its ID at sp+off-0xb.
@ The signal flow caches each slot's browser category twice: when one block changes (0x280d2108) and when a path is rebuilt,
@ at preset load among others (0x280d1de0). The flags set here are not read at either site.
.macro slot_load name, reg, off
.global \name
\name:
    ldrh.w \reg, [sp, #(\off - 0xb)]
    subw \reg, \reg, #PRESET_ID
    cmp \reg, #0
    ldrb.w \reg, [sp, #\off]
    it eq
    moveq \reg, #TEAL
    bx lr
.endm

slot_load metronome_slot_r2_20, r2, 0x20
slot_load metronome_slot_r3_40, r3, 0x40

@ In place of a site's ldrb.w reg, [sp, #off] of the block info's category (+0xc); the preset ID is at info+1, so sp+off-0xb.
@ Every site's next instruction is cmp reg, #0x12: the flags set here are not read.
.macro category_load name, reg, off
.global \name
\name:
    ldrh.w \reg, [sp, #(\off - 0xb)]
    subw \reg, \reg, #PRESET_ID
    cmp \reg, #0
    ldrb.w \reg, [sp, #\off]
    it eq
    moveq \reg, #NOT_LOOPER
    bx lr
.endm

category_load metronome_cat_r3_28, r3, 0x28
category_load metronome_cat_r3_38, r3, 0x38
category_load metronome_cat_r3_50, r3, 0x50
category_load metronome_cat_r2_34, r2, 0x34
category_load metronome_cat_r3_48, r3, 0x48

@ The footswitch assign clears a block of category None or Unknown (0x18, 0x19) instead, and the Metronome's block category is 0x19.
metronome_assign_cat:               @ in place of its call of BLOCK_CATEGORY at 0x280be316
    push {r1, r2, r4, lr}
    ldr r4, =BLOCK_CATEGORY
    blx r4
    pop {r1, r2}
    movw r3, #PRESET_ID             @ r3 is the callee's to clobber
    cmp r1, r3
    itt eq
    moveq r1, #VOLUME
    strbeq r1, [r2]
    pop {r4, pc}

@ Its footswitch's LED would be white at every other call, preset load among them: the colour lookup has no colour for 0x19.
metronome_led_colour:               @ a b.w at 0x2808ad58 over subs r0, #4; cmp r0, #0x12 (r0 block category, r1 on)
    cmp r0, #METRONOME
    it eq
    moveq r0, #VOLUME
    subs r0, #4
    cmp r0, #0x12
    ldr r12, =LED_REST              @ r12 is scratch at a function's entry; neither sets the flags the bhi there reads
    bx r12
.ltorg
