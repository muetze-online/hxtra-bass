@ floor_metronome.s - the Metronome block on the Helix Floor, for tools/patch_floor_click.py: the Floor's src/m4/metronome.s.
@ Listed under Volume/Pan, as on the HX Stomp, it takes that category's teal pictures in the signal flow; added from the browser,
@ it stays off the EXP toe switch a Volume/Pan block gets; its footswitch assign and LED read it as Volume.
@ Its preset ID is 381 (0x17d), not the Stomp's 181: it takes the block info's two ID bytes (+1, +2) and cannot be an immediate.
.syntax unified
.thumb
.equ PRESET_ID, 381                 @ tools/patch_floor_click.py PRESET_ID
.equ PLAIN, 5                       @ Modulation, the Tremolo it is copied from: outside the add switch's 8..0x11
.equ BLOCK_CATEGORY, 0x28147969     @ (model, preset ID, &category) -> <0 on error; 0x19 for a model without Entry 4's category
.equ VOLUME, 0x0e                   @ Volume's block category, teal like the Metronome's
.equ METRONOME, 0x19                @ the Metronome's block category: tools/patch_floor_click.py METRONOME
.equ LED_REST, 0x2808ad5d           @ the colour lookup after its first two instructions (bhi, tbb), Thumb

.global metronome_add_cat, metronome_assign_cat, metronome_led_colour

@ A block added from the browser to a slot with no assignment: by its browser category, a Wah or Volume/Pan block goes on the
@ EXP toe switch (footswitch 0xc), as on the Stomp's FS5. The Metronome is no pedal's: the switch reads it as a plain effect.
metronome_add_cat:                  @ at 0x28090602, for ldrb.w r3, [sp, #0x28]: the block info at sp+0x1c, its ID at +1
    ldrh.w r3, [sp, #0x1d]
    subw r3, r3, #PRESET_ID
    cmp r3, #0
    ldrb.w r3, [sp, #0x28]
    it eq
    moveq r3, #PLAIN                @ the site's next instruction, subs r3, #8, sets the flags again
    bx lr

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
