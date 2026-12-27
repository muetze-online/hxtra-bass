@ floor_nam_title.s - Helix Floor with NAM: the NAM block's panel title says "NAM", in the Amp blocks' colour and icon
@ (tools/patch_floor_nam_title.py). Both entries are jumped to from the Unbound base's title patch, before its own code:
@   nt_title   in the title's painter 0x280abe2c, after it copied the category's name to sp + 0x50. r6 the block
@   nt_knob    at the end of the knobs' painter 0x280ad17c, which paints the title again. r5 the block, sp + 0xa4 the knob,
@              sp + 0x74 room for a title style. The base sends the NAM block to the IR's branch there, with the IR's style
@ A block: its preset ID in the word at + 1, its category at + 12.
.syntax unified
.thumb

.equ ID, 1
.equ CATEGORY, 12
.equ AMP, 12
.equ NAM, 380
.equ NAME, 0x50
.equ KNOB, 0xa4
.equ STYLE, 0x74
.equ AMP_STYLE, 16                  @ in the stock table of title styles; 19 is the IR's
.equ GET_STYLE, 0x280f8251          @ (style, to)
.equ TITLE, 0x280abe2d              @ (block, style's copy)
.equ KNOB_DONE, 0x280ad383          @ the knobs' painter returns
.equ TITLE_ON, 0x1001f1b5           @ the base's own code for the two places
.equ KNOB_ON, 0x1001f1d7

.thumb_func
.global nt_title
nt_title:
    ldrb r3, [r6, #CATEGORY]
    cmp r3, #AMP
    bne 1f
    ldr.w r3, [r6, #ID]
    cmp.w r3, #NAM
    bne 1f
    ldr r3, =0x004d414e             @ "NAM"
    str r3, [sp, #NAME]
1:  ldr pc, =TITLE_ON

.thumb_func
.global nt_knob
nt_knob:
    ldrb r3, [r5, #CATEGORY]
    cmp r3, #AMP
    bne 1f
    ldr.w r3, [r5, #ID]
    cmp.w r3, #NAM
    bne 1f
    ldr r3, [sp, #KNOB]
    cbnz r3, 2f
    add r1, sp, #STYLE
    movs r0, #AMP_STYLE
    ldr r3, =GET_STYLE
    blx r3
    add r1, sp, #STYLE
    mov r0, r5
    ldr r3, =TITLE
    blx r3
2:  ldr pc, =KNOB_DONE
1:  ldr pc, =KNOB_ON

.ltorg
