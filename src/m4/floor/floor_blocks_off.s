@ floor_blocks_off.s - Helix Floor: the Metronome loads off and is left alone by snapshots, for tools/patch_floor_blocks_off.py; the
@ HX Stomp's src/m4/blocks_off.s at the Floor's addresses, for its one block. A preset saved with it on comes up with the block off
@ and its footswitch unlit, as a press that turned it off would leave them; snapshot select leaves its on/off as it is; and its
@ menu shows no Snapshot Bypass, as the Output block's. Each entry stands in a stock bl.
@   bo_apply   a preset load's apply of a block record (0x28146dec)
@   bo_node    its footswitch section putting each node it loaded in its list: of a preset sent over USB (0x280c1c54), and of a stored
@              one, whose footswitches are packed records (0x280c21fc)
@   bo_select  snapshot select's on/off of a block (0x280db338)
@   bo_hidden  the Output test of the Snapshot Bypass item's paint (0x280aced2) and turn (0x280ae842)
.syntax unified
.thumb

.equ PRESET_ID, 381                 @ the Metronome's (tools/patch_floor_click.py PRESET_ID)
.equ APPLY, 0x28144f51              @ (model, &{kind, path}, record)
.equ LIST_ADD, 0x28107ba9           @ (list, node)
.equ SET_BYPASS, 0x281483d1         @ (graph, block, on, source)
.equ IS_OUTPUT, 0x28148549          @ (block, path)
.equ GRAPH, 0x28114a1d              @ () -> the signal flow's model
.equ BLOCK_INFO, 0x28148ccd         @ (graph, block, &info): < 0 for none
.equ BYPASSED, 0x2813a7ed           @ (graph, block, &bypassed)
.equ COLOUR, 0x28147a15             @ (graph, block, 1, &block category)
.equ RGB, 0x2808ad59                @ (block category, on) -> its footswitch colour
.equ MEMSET, 0x28155f35
.equ REC_FX, 6                      @ a block record's type for an effect
.equ REC_ID, 6                      @ in a block record: its model's preset ID, u32, unaligned
.equ REC_ON, 0xf                    @ in a block record: on (1) or off (0)
.equ NODE_TYPE, 9                   @ in a footswitch node: 1 when it turns a block on and off
.equ NODE_BLOCK, 0xc
.equ NODE_LIT, 0x20
.equ NODE_RGB, 0x21
.equ INFO, 0x34

.global bo_apply, bo_node, bo_select, bo_hidden

.thumb_func
bo_apply:
    ldrb r3, [r2]
    cmp r3, #REC_FX
    bne 1f
    ldr.w r3, [r2, #REC_ID]
    movw r12, #PRESET_ID
    cmp r3, r12
    bne 1f
    movs r3, #0
    strb r3, [r2, #REC_ON]
1:  ldr pc, =APPLY

.thumb_func
bo_node:
    push {r0, r1, r4, lr}
    mov r4, r1
    bl unlit
    pop {r0, r1, r4, lr}
    ldr pc, =LIST_ADD

unlit:                              @ (r4 the node)
    ldrb r3, [r4, #NODE_TYPE]
    cmp r3, #1
    bne 9f
    ldrb.w r3, [r4, #NODE_LIT]
    cbz r3, 9f
    push {r2, r3, r5, lr}           @ a byte at sp
    ldr r0, [r4, #NODE_BLOCK]
    bl metronome
    cbz r0, 8f
    movs r3, #0
    str r3, [sp]
    ldr r3, =GRAPH
    blx r3
    mov r2, sp
    ldr r1, [r4, #NODE_BLOCK]
    ldr r3, =BYPASSED
    blx r3
    cmp r0, #0
    blt 8f
    ldrb.w r3, [sp]
    cbz r3, 8f                      @ the block is on: the LED as saved
    movs r3, #0
    strb.w r3, [r4, #NODE_LIT]
    ldr r3, =GRAPH
    blx r3
    mov r3, sp
    movs r2, #1
    ldr r1, [r4, #NODE_BLOCK]
    ldr r12, =COLOUR
    blx r12
    ldrb.w r0, [sp]
    movs r1, #0
    ldr r3, =RGB
    blx r3
    ldrh r3, [r0]
    ldrb r2, [r0, #2]
    strb.w r2, [r4, #NODE_RGB + 2]
    strh.w r3, [r4, #NODE_RGB]
8:  pop {r2, r3, r5, pc}
9:  bx lr

.thumb_func
bo_select:
    push {r0-r4, lr}
    mov r0, r1
    bl metronome
    mov r4, r0
    pop {r0-r3}
    cbnz r4, 1f
    pop {r4, lr}
    ldr pc, =SET_BYPASS
1:  movs r0, #0                     @ done: select goes on to the next block
    pop {r4, pc}

.thumb_func
bo_hidden:
    push {r4, lr}
    mov r4, r0
    ldr r3, =IS_OUTPUT
    blx r3
    cbnz r0, 1f
    mov r0, r4
    bl metronome
1:  pop {r4, pc}

.thumb_func
metronome:                          @ (block) -> 1 when its model is the Metronome, else 0 (for an unknown block too)
    push {r4, lr}
    sub sp, #INFO + 4
    mov r4, r0
    mov r0, sp
    movs r1, #0
    movs r2, #INFO
    ldr r3, =MEMSET
    blx r3
    ldr r3, =GRAPH
    blx r3
    mov r2, sp
    mov r1, r4
    ldr r3, =BLOCK_INFO
    blx r3
    cmp r0, #0
    blt 1f
    ldr.w r0, [sp, #1]
    movw r1, #PRESET_ID
    cmp r0, r1
    bne 1f
    movs r0, #1
    b 2f
1:  movs r0, #0
2:  add sp, #INFO + 4
    pop {r4, pc}
.ltorg
