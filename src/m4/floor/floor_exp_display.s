@ floor_exp_display.s - EXP Display on the Helix Floor's Home screen (tools/patch_floor_exp_display.py; the HX Stomp's src/m4/exp_display.s):
@ the positions of one or two of EXP 1, EXP 2 and EXP 3 as bars at the screen's right edge, one above the other, each one's
@ name and 0..100 beside its lower end.
@   exp_drive     every value a controller drives its assignments with (the pedals, MIDI CC 1-3, the re-drive after a load under
@                 EXP Position Global): EXP 1..3's is kept, and that controller is live
@   exp_restore   a preset's controllers go to their stored values: EXP 1..3 are stale until they move, unless EXP Position is Global
@   exp_snapshot  a snapshot is recalled: the same for those whose EXP Position is Snapsht
@   exp_tick      before the short message's 100 Hz tick: every REQUEST_US a repaint of the Home view when a bar would draw something
@                 else. No setting's accessor, no float
@   exp_home      the Home view's paint: what the last paint had of ours goes black, the paint before ours, then the two bars
@ On Auto (sides) the two bars are EXP 1 over EXP 2, but with a pedal in the EXP 3 jack EXP 3 is the lower one and the upper one is the
@ controller the built-in pedal is not on: the stock's own display over the pedal shows the other. The tick follows the toe switch and the jack.
@ With one of them set to a pedal by hand, the one on Auto shows its own of that pair, and the pair's other one when its own is that pedal.
@ A stale controller's bar is an outline: what it moves is at the stored value, not where the pedal stands.
@ Each text, EXP2 over the number in the firmware's font, takes the first of its bar's places that no output's image and nothing of the
@ gain reduction meter touches (geometry), from the bar's lower end up; the upper one has a last place for the number alone. The meter's
@ bars count unlit too (gr_top): else the text would move at each start and end of a reduction.
@ Position independent. The build puts VIRTUAL_GET (patch_floor_virtual.head) in front.
.syntax unified
.thumb
.fpu fpv4-sp-d16

.equ DRIVE_REST, 0x280a7959         @ (ctx, controller, 0, float bits), behind its two pushes
.equ RESTORE_REST, 0x280aa841
.equ SNAPSHOT_REST, 0x280db1f5      @ (snapshots, index)
.equ SNAPSHOT_BUSY, 0x19b1          @ not 0: the recall returns at once
.equ HOME_VIEW, 0x2818c21c          @ its word 0 is 1 while the home view is the active screen
.equ REDRAW, 0x2808a061             @ (1, 0): a repaint of the home view's list
.equ CLOCK, 0x28156d11              @ () -> µs
.equ ONE_PATH, 0x28091ead           @ () -> 1 while Home shows a single path
.equ THE_PATH, 0x28091e89           @ () -> which
.equ TEXT, 0x2808c761               @ (frame, text, its size, x, y, font, 0xRRGGBB, anchor, 0 or 1: without its black)
.equ TEXT_SIZE, 0x2808c4d1          @ (out {width, height}, text, its size, font)
.equ STORE_VALUE, 0x284e80ac + 12   @ the main store's records, 40 bytes each
.equ EXP1_POSITION, 66              @ EXP Position of EXP 1, 2, 3: 0 Snapsht, 1 Preset, 2 Global
.equ EXP2_POSITION, 71
.equ EXP3_POSITION, 72
.equ GLOBAL, 2
.equ PEDAL3, 0x28175a14 + 2 * 20 + 18   @ the pedal task's records, 20 bytes each: whether a pedal is in EXP 3's jack
.equ ACTIVE, 0x281854a0 + 0x41      @ the toe switch: 1 the built-in pedal is EXP 1, 2 EXP 2, 0 it does not switch: EXP 1, EXP 2's jack has a pedal
.equ AUTO, 4                        @ the two settings: 0 Off, 1..3 EXP 1..3, 4

.equ OUTPUTS, 0xb14                 @ in the view: path 1's two output images, 0x4c apart, path 2's 0x98 behind them
.equ I_Y, 0x10                      @ an image: its picture at 0, its middle's row, whether it shows
.equ I_SHOWN, 0x1d
.equ TALL_FIRST, 0xa6               @ the pictures of an output to path 2: 66 rows high, every other input and output 38
.equ TALL_LAST, 0xb7

.equ REQUEST_US, 45000
.equ W, 800                         @ the frame: 800 x 480 RGB555, rows from the top
.equ BAR_X, 794
.equ BAR_Y, 84
.equ BAR_H, 108                     @ the lower one ends above METER_TOP
.equ BAR_STEP, 116                  @ from the upper bar to the lower one
.equ BAR_W, 6
.equ BOX_X, 755                     @ the texts' columns, 755..791
.equ BOX_W, 37
.equ NAME_X, BOX_X + 4
.equ L_FIRST, 0                     @ a place: its first row, its rows, the number's row in it (0: without the name)
.equ L_ROWS, 2
.equ L_NUMBER, 3
.equ L_SIZE, 4
.equ UPPERS, 6
.equ LOWERS, 4
.equ METER_TOP, 308                 @ the gain reduction meter at Middle, its numbers included, stays below this row (floor_gr.s: BOTTOM)
.equ CELL, 2
.equ NUMBER_Y, 11                   @ the number's row below its name's; its digits are rows 2..18 of the text
.equ FONT, 0                        @ 10_regularFont
.equ TRACK, 0x14a5
.equ MARK, 0x294a
.equ GREY, 0x666666

.equ D_VAL, 0                       @ exp_data: each controller's value (float bits | bit 31), 0 for none yet
.equ D_STALE, 12                    @ ... and a byte: stored values rule until it moves
.equ D_LAST, 16                     @ the clock at the last look
.equ D_SIDE, 20                     @ upper, lower: 0 or its controller at the last paint (sides)
.equ D_DRAWN, 28                    @ ... what it drew (state), 0 for nothing
.equ D_BOX, 36                      @ upper, lower: its text's first row and its rows (u16), 0 for none drawn
.equ D_SET, 44                      @ upper, lower: the setting as the last paint read it
.equ S_NUMBER, 0                    @ state: 0..100, the bar's lit rows from bit 8, stale, valid
.equ S_ROWS, 8
.equ S_STALE, 30
.equ S_VALID, 31

.thumb_func
.global exp_drive
exp_drive:                          @ (ctx, controller, 0, float bits)
    push {r4-r11, lr}
    vpush {d8-d10}
    subs r4, r1, #1
    cmp r4, #2
    bhi 1f
    adr.w r5, exp_data
    adds r6, r5, r4
    movs r7, #0
    strb r7, [r6, #D_STALE]
    orr r7, r3, #0x80000000
    str.w r7, [r5, r4, lsl #2]
1:  ldr.w pc, drive_rest

.thumb_func
.global exp_restore
exp_restore:
    push {r4-r11, lr}
    vpush {d8}
    adr.w r4, exp_data
    movs r5, #1
    strb r5, [r4, #D_STALE]
    strb r5, [r4, #D_STALE + 1]
    strb r5, [r4, #D_STALE + 2]
    ldr.w pc, restore_rest

.thumb_func
.global exp_snapshot
exp_snapshot:                       @ (snapshots, index)
    push {r4-r11, lr}
    vpush {d8}
    movw r4, #SNAPSHOT_BUSY
    ldrb r4, [r0, r4]
    cbnz r4, 3f
    adr.w r4, exp_data
    adr.w r5, positions
    movs r6, #0
1:  ldr.w r7, [r5, r6, lsl #2]
    ldr r7, [r7]
    cbnz r7, 2f
    adds r7, r4, r6
    mov.w r8, #1
    strb.w r8, [r7, #D_STALE]
2:  adds r6, #1
    cmp r6, #3
    bne 1b
3:  ldr.w pc, snapshot_rest

.thumb_func
.global exp_tick
exp_tick:                           @ the listener's arguments go on to the tick before ours
    push {r0-r7, lr}
    sub sp, #4
    adr.w r4, exp_data
    ldrd r0, r1, [r4, #D_SIDE]
    orrs r0, r1
    beq 9f                          @ both Off
    ldr r3, =CLOCK
    blx r3
    ldr r1, [r4, #D_LAST]
    subs r1, r0, r1
    ldr r2, =REQUEST_US
    cmp r1, r2
    blo 9f
    str r0, [r4, #D_LAST]
    ldr r0, =HOME_VIEW
    ldr r0, [r0]
    cmp r0, #1
    bne 9f
    ldrd r0, r1, [r4, #D_SET]
    bl sides
    ldrd r2, r3, [r4, #D_SIDE]
    cmp r0, r2
    it eq
    cmpeq r1, r3
    bne 2f                          @ Auto: another pedal's turn
    movs r5, #0
1:  add.w r6, r4, r5, lsl #2
    ldr r0, [r6, #D_SIDE]
    bl state
    ldr r1, [r6, #D_DRAWN]
    cmp r0, r1
    bne 2f
    adds r5, #1
    cmp r5, #2
    bne 1b
    b 9f
2:  movs r0, #1
    movs r1, #0
    ldr r3, =REDRAW
    blx r3
9:  add sp, #4
    pop {r0-r7, lr}
    ldr.w pc, exp_next_tick

sides:                              @ r0 upper, r1 lower: a setting each -> its controller, 0 Off; uses r2, r3
    movs r3, #2                     @ Auto's pair: r2 over r3
    ldr r2, =PEDAL3
    ldrb r2, [r2]
    cbz r2, 1f
    movs r3, #3
    ldr r2, =ACTIVE
    ldrb r2, [r2]
    cmp r2, #2
    it ne
    movne r2, #2
    bne 2f
1:  movs r2, #1
2:  cmp r0, #AUTO
    bne 3f
    mov r0, r2
    cmp r1, r2
    it eq
    moveq r0, r3                    @ the lower one is set to it: the pair's other one
3:  cmp r1, #AUTO
    bne 4f
    mov r1, r3
    cmp r0, r3
    it eq
    moveq r1, r2
4:  bx lr

state:                              @ r0 a bar's controller, 0 Off, r4 exp_data -> r0 what it draws, 0 for Off; keeps r4-r7
    cbz r0, 9f
    subs r0, #1
    ldr.w r1, [r4, r0, lsl #2]
    cbz r1, 8f                      @ no value yet: no pedal, or not its turn (EXP 2 on the built-in pedal)
    adds r2, r4, r0
    ldrb r2, [r2, #D_STALE]
    adr.w r3, positions
    ldr.w r3, [r3, r0, lsl #2]
    ldr r3, [r3]
    cmp r3, #GLOBAL
    it eq
    moveq r2, #0
    ubfx r0, r1, #23, #8            @ the float, 0..1, in 1/65536
    ubfx r1, r1, #0, #23
    orr r1, r1, #0x800000
    rsbs r0, r0, #134
    cmp r0, #7
    itt le
    movle r1, #0x10000              @ 1 or more
    ble 1f
    cmp r0, #31
    it hi
    movhi r0, #31
    lsrs r1, r0
1:  movs r0, #100
    mul r3, r1, r0
    add.w r3, r3, #0x8000
    lsrs r3, r3, #16
    movs r0, #BAR_H
    muls r0, r1, r0
    add.w r0, r0, #0x8000
    lsrs r0, r0, #16
    orr r0, r3, r0, lsl #S_ROWS
    cmp r2, #0
    it ne
    orrne r0, r0, #1 << S_STALE
    orr r0, r0, #1 << S_VALID
    bx lr
8:  movs r0, #255                   @ not 0, not valid
9:  bx lr

@ exp_home's frame: the text's arguments, then
.equ P_TEXT, 20
.equ P_SIZE, 28
.equ P_RESULT, 36
.equ P_PLACE, 40                    @ the text's place
.equ P_ROOM, 52

.thumb_func
.global exp_home
exp_home:                           @ (frame, view) -> the result of the paint before ours
    push {r4-r11, lr}
    sub sp, #P_ROOM
    mov r11, r0
    mov r8, r1
    adr.w r4, exp_data
    VIRTUAL_GET r0, r2, EXP_DISPLAY_UPPER
    VIRTUAL_GET r1, r2, EXP_DISPLAY_LOWER
    strd r0, r1, [r4, #D_SET]
    bl sides
    strd r0, r1, [r4, #D_SIDE]
    mov.w r10, #0
    movs r7, #0
2:  add.w r5, r4, r7, lsl #2
    ldrh r1, [r5, #D_BOX]
    cbz r1, 1f
    ldrh r3, [r5, #D_BOX + 2]
    str.w r10, [r5, #D_BOX]
    movw r0, #BOX_X
    movs r2, #BOX_W
    bl fill
1:  ldr r0, [r5, #D_DRAWN]
    cbz r0, 3f
    str.w r10, [r5, #D_DRAWN]
    ldr r0, [r5, #D_SIDE]
    cbnz r0, 3f
    bl bar                          @ Off now
    bl fill
3:  adds r7, #1
    cmp r7, #2
    bne 2b
    mov r0, r11
    mov r1, r8
    ldr.w r3, exp_next_home
    blx r3
    str r0, [sp, #P_RESULT]
    movs r7, #0
4:  add.w r5, r4, r7, lsl #2
    ldr r0, [r5, #D_SIDE]
    cbz r0, 5f
    bl geometry                     @ behind that paint: a place older than the images it drew would be wiped out of them next time
    str r0, [sp, #P_PLACE]
    ldrh r1, [r0, #L_FIRST]
    ldrb r2, [r0, #L_ROWS]
    strh r1, [r5, #D_BOX]
    strh r2, [r5, #D_BOX + 2]
    ldr r0, [r5, #D_SIDE]
    bl side
5:  adds r7, #1
    cmp r7, #2
    bne 4b
    ldr r0, [sp, #P_RESULT]
    add sp, #P_ROOM
    pop {r4-r11, pc}

bar:                                @ r7 0 the upper one, 1 the lower one -> its place for fill
    movs r1, #BAR_STEP
    muls r1, r7, r1
    adds r1, #BAR_Y
    movw r0, #BAR_X
    movs r2, #BAR_W
    movs r3, #BAR_H
    bx lr

geometry:                           @ r7 upper or lower, r8 the view, r11 the frame -> r0 its first free place, else its last one
    push {r4-r7, r9, lr}
    movw r5, #OUTPUTS
    add r5, r8
    movs r6, #4                     @ both paths' images
    ldr r3, =ONE_PATH
    blx r3
    cbz r0, 1f
    ldr r3, =THE_PATH
    blx r3
    movs r1, #0x98
    mla r5, r0, r1, r5
    movs r6, #2                     @ the shown path's
1:  adr.w r4, places
    cmp r7, #0
    itee eq
    moveq r7, #UPPERS - 1
    movne r7, #LOWERS - 1
    addne r4, #L_SIZE * UPPERS
2:  ldrh r1, [r4, #L_FIRST]
    ldrb r2, [r4, #L_ROWS]
    add r2, r1                      @ the row behind the place
    mov r9, r5
    mov r12, r6
3:  ldrb.w r0, [r9, #I_SHOWN]
    cbz r0, 4f
    ldr.w r0, [r9]
    subs r0, #TALL_FIRST
    cmp r0, #TALL_LAST - TALL_FIRST
    ite ls
    movls r0, #33                   @ half its height
    movhi r0, #19
    ldr.w r3, [r9, #I_Y]
    add.w lr, r3, r0                @ the row behind it
    subs r3, r3, r0
    cmp lr, r1
    ble 4f
    cmp r3, r2
    bge 4f
6:  cbz r7, 5f
    adds r4, #L_SIZE
    subs r7, #1
    b 2b
4:  add.w r9, r9, #0x4c
    subs.w r12, r12, #1
    bne 3b
    ldr.w r3, exp_gr_top
    cbz r3, 0f
    ldr r3, [r3]                    @ the meter's bars that reach under the texts, lit or not
    cbz r3, 0f
    cmp r3, r2
    blt 6b
0:  subs.w r2, r2, #METER_TOP       @ its rows among the meter's: free while they are black (its numbers)
    ble 5f
    ldr r3, =2 * (METER_TOP * W + BOX_X)
    add r3, r11
7:  movs r1, #BOX_W
8:  ldrh r0, [r3], #2
    cmp r0, #0
    bne 6b
    subs r1, #1
    bne 8b
    addw r3, r3, #2 * (W - BOX_W)
    subs r2, #1
    bne 7b
5:  mov r0, r4
    pop {r4-r7, r9, pc}

side:                               @ r0 its controller, r4 exp_data, r5 its words, r7 upper or lower, r11 the frame; the caller's P_..
    push {r5, r6, r8, r9, lr}
    mov r9, r0
    bl state
    str r0, [r5, #D_DRAWN]
    mov r6, r0
    movw r10, #TRACK
    bl bar
    bl fill
    movw r10, #MARK
    adds r1, #BAR_H / 2
    movs r3, #1
    bl fill
    adr.w r1, colours - 2
    ldrh.w r10, [r1, r9, lsl #1]
    cmp r6, #0
    bpl 3f                          @ no value
    bl bar
    adds r1, #BAR_H
    ubfx r3, r6, #S_ROWS, #8
    cbz r3, 3f
    subs r1, r1, r3
    bl fill
    tst r6, #1 << S_STALE
    beq 3f
    subs r3, #2
    ble 3f
    adds r0, #1                     @ stale: only its outline
    adds r1, #1
    movs r2, #BAR_W - 2
    movw r10, #TRACK
    bl fill
    adr.w r1, colours - 2
    ldrh.w r10, [r1, r9, lsl #1]

3:  ldr r5, [sp, #20 + P_PLACE]     @ the name, and the number under it
    ldrh.w r8, [r5, #L_FIRST]
    ldrb r0, [r5, #L_NUMBER]
    cbz r0, 4f
    movw r0, #NAME_X
    adr.w r5, name
    ldrh r1, [r5]
    bl glyph
    ldrh r1, [r5, #2]
    bl glyph
    ldrh r1, [r5, #4]
    bl glyph
    adr.w r5, digits
    ldrh.w r1, [r5, r9, lsl #1]
    bl glyph
    add.w r8, r8, #NUMBER_Y
4: add r3, sp, #20 + P_TEXT        @ the number, "--" without a value
    mvn r9, #0xff000000             @ white
    cmp r6, #0
    blt 6f
    movw r9, #GREY & 0xffff
    movt r9, #GREY >> 16
    movs r0, #'-'
    strb r0, [r3], #1
    strb r0, [r3], #1
    b 9f
6:  uxtb r0, r6
    movs r2, #10
    udiv r1, r0, r2                 @ the tens, 0..10
    mls r0, r1, r2, r0
    cbz r1, 8f
    cmp r1, #10
    bne 7f
    movs r1, #'1'
    strb r1, [r3], #1
    movs r1, #0
7:  adds r1, #'0'
    strb r1, [r3], #1
8:  adds r0, #'0'
    strb r0, [r3], #1
9:  movs r0, #0
    strb r0, [r3]
    add r0, sp, #20 + P_SIZE
    add r1, sp, #20 + P_TEXT
    movs r2, #8
    movs r3, #FONT
    ldr.w r12, =TEXT_SIZE
    blx r12
    ldr r0, [sp, #20 + P_SIZE]
    lsrs r0, r0, #1
    movw r3, #BOX_X + BOX_W / 2
    subs r3, r3, r0
    mov r0, r8
    movs r1, #FONT
    sub sp, #20
    strd r0, r1, [sp]
    movs r1, #0
    strd r9, r1, [sp, #8]
    movs r1, #1                     @ only the digits' own dots: their cells reach into the outputs
    str r1, [sp, #16]
    mov r0, r11
    add r1, sp, #40 + P_TEXT
    movs r2, #8
    ldr.w r12, =TEXT
    blx r12
    add sp, #20
    pop {r5, r6, r8, r9, pc}

glyph:                              @ r0 its left column, then the next one's, r1 its 15 cells, r8 the row, r10 the colour; keeps r1-r12
    push {r1-r7, r12, lr}
    lsls r5, r1, #17                @ from bit 31 on, row by row
    mov r1, r8
    movs r6, #5
    mov r4, r0
    movs r2, #CELL
    movs r3, #CELL
1:  movs r7, #3
    mov r0, r4
2:  lsls r5, r5, #1
    bcc 3f
    bl fill
3:  adds r0, #CELL
    subs r7, #1
    bne 2b
    adds r1, #CELL
    subs r6, #1
    bne 1b
    adds r0, #CELL
    pop {r1-r7, r12, pc}

fill:                               @ r0 x, r1 y, r2 width, r3 height, r10 the colour, r11 the frame; keeps r0-r3
    push {r3, r5, r7, lr}
    mov.w r12, #W
    mla r12, r1, r12, r0
    add.w r12, r11, r12, lsl #1
1:  mov r5, r12
    mov r7, r2
2:  strh r10, [r5], #2
    subs r7, #1
    bne 2b
    add.w r12, r12, #2 * W
    subs r3, #1
    bne 1b
    pop {r3, r5, r7, pc}

.ltorg
.balign 4
exp_next_tick: .word 0              @ tools/patch_floor_exp_display.py: what the two literals held
exp_next_home: .word 0
exp_gr_top: .word 0                 @ the GR Meter's gr_top, 0 without the meter
drive_rest: .word DRIVE_REST
restore_rest: .word RESTORE_REST
snapshot_rest: .word SNAPSHOT_REST
positions:                          @ where the store has each one's EXP Position
    .word STORE_VALUE + 40 * EXP1_POSITION, STORE_VALUE + 40 * EXP2_POSITION, STORE_VALUE + 40 * EXP3_POSITION
places:                             @ L_..; the outputs' images: 38 rows, 66 with an arrow to path 2
    .hword 166, 30 + (NUMBER_Y << 8)    @ the upper bar's: at its end
    .hword 183, 30 + (NUMBER_Y << 8)    @ between path 1's lower row and path 2's upper row
    .hword 149, 30 + (NUMBER_Y << 8)    @ a single path shown, not split
    .hword 134, 30 + (NUMBER_Y << 8)    @ ... its output to path 2
    .hword 93, 30 + (NUMBER_Y << 8)    @ ... split, its outputs to path 2
    .hword 195, 20 + (0 << 8)    @ under the arrow of path 1's lower row: only the number
    .hword 282, 30 + (NUMBER_Y << 8)    @ the lower bar's: at its end
    .hword 290, 30 + (NUMBER_Y << 8)    @ under path 2's output
    .hword 255, 30 + (NUMBER_Y << 8)    @ between path 2's rows, split
    .hword 221, 30 + (NUMBER_Y << 8)    @ over path 2's output: the gain reduction meter reaches up to the bar
name:                               @ 3 x 5 cells, bit 14 the top left one: E X P
    .hword 0x79e7, 0x5aad, 0x7be4
digits:                             @ 0..3
    .hword 0x7b6f, 0x2c97, 0x73e7, 0x73cf
colours:                            @ EXP 1 red, EXP 2 green, as the pedal's lights; EXP 3 cyan
    .hword 0x7c00, 0x23e8, 0x035e
.balign 4
exp_data:
    .space 52
.global exp_end
exp_end:
