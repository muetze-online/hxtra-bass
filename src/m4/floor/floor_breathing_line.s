@ floor_breathing_line.s - Helix Floor: the Home screen's divider animated (tools/patch_floor_breathing_line.py; the HX Stomp's
@ src/m4/breathing_line.s). The divider is the block parameter panel's page indicator at y 350: a 1 px track and a 2 px thumb
@ in the selected block's colour (rect widgets TRACK and THUMB, drawn by the panel paint 0x280cc764). Global Settings > LoXtra >
@ Breathing Line: Type (Off, the default, then the Stomp's), Color (Block, the thumb's colour, the default, then the Stomp's),
@ Speed (the Stomp's) and Size (Normal, then 2 px more above the line for each step). After each panel paint on the home view
@ the line is filled straight into the frame in 80 strips of 10 px over the track and the thumb, each as tall as the stock one
@ and skipped where it is hidden; the beat task's 1 ms tick asks for a repaint of the panel every FRAME_MS while it runs.
@ Size's rows above the line are drawn on black pixels only, with bit 15 set, which no stock colour (RGB555) has: so the next
@ paint finds them and clears them before anything else is drawn, and what the signal flow has there stays.
@   bl_tick    the tick before (bl_else_tick: Home Screen BPM's, else the stock sleep), then the repaint requests
@   bl_paint   at the panel paint's call of 0x280cc764 (bl_else_paint): the last paint's rows above the line off, that paint,
@              then the strips
@ bl_level, bl_colour, bl_shade, bl_mix, bl_hue, bl_tempo_rate, bl_get and the tables are the Stomp's, line for line
@ (tests/test_floor_drift.py checks). The settings' limits and value texts: src/m4/floor/floor_menu.s.
.syntax unified
.thumb

.equ STORE, 0x284e80ac              @ the settings' records, 40 B each: the value's type at +8 (0 until the boot fills the store),
.equ TYPE, STORE + 40 * 131         @ the value at +12
.equ COLOR, STORE + 40 * 58
.equ SPEED, STORE + 40 * 59
.equ SIZE, STORE + 40 * 60
.equ TYPES, 7                       @ Off, Steady, Breathe, Cylon, Comet, Heart, Sparkle
.equ COLORS, 12                     @ Block, then the Stomp's eleven: a value less 1 is the Stomp's Color, -1 Block (bl_block)
.equ SPEEDS, 11                     @ 1..10, Tempo
.equ SIZES, 5                       @ Normal, S, M, L, XL
.equ RAINBOW, 10                    @ the Stomp's Color without a row in bl_schemes
.equ TEMPO, 10                      @ the Speed without a row in bl_rates
.equ SPEED_DEFAULT, 3
.equ TRACK, 0x281b8914              @ the divider's track: a rect widget (+0 colour 0xRRGGBB, +4 x, +8 y, +12 w, +16 h,
.equ THUMB, 0x281b8930              @ +20 anchor, +21 shown, +24 its node), and its thumb, the selected block's colour
.equ DIRTY, 0x2808ee29              @ (node): marks a widget's node for its next draw
.equ WLOCK, 0x2808ee39              @ the widget lock, as the stock setters take it
.equ WUNLOCK, 0x2808ee45
.equ HOME_VIEW, 0x2818c21c          @ its word 0 is 1 while the home view is the active screen
.equ REDRAW, 0x2808a061             @ (a, b): the render task's request; b: the panel list, whose paint draws the divider
.equ CLOCK, 0x28156d11              @ the µs clock (the thunk to 0x10009bcc), as the beat task reads it
.equ LINE_GET, 0x28150829           @ GET_VALUE(id, out): a Global Setting, its type at out, its value at out + 4
.equ W, 800                         @ the frame: 800 x 480 RGB555, rows from the top
.equ H, 480
.equ STRIP, 10                      @ px
.equ STRIPS, 80
.equ MARK, 0x8000                   @ bit 15 of a pixel above the line that is ours
.equ FRAME_MS, 40                   @ 25 paints a second (the Stomp's 25 ms: a third less load on the Floor's larger panel)
.equ HOME_GONE_MS, 1000             @ no panel paint on the home view for this long: no more repaint requests
.equ START_MS, 2000                 @ after the first panel paint on the home view
.equ CENTRE, 632                    @ the line's middle, strip 39.5, in 1/16 strips as every distance below
.equ EYE_CORE, 4 * 16               @ Cylon's eye: full on this far either side of its centre
.equ EYE_FRONT, 24                  @ and fading over this ahead of the core
.equ TRAIL_MIN, 32                  @ Cylon's trail at the ends, where the eye stops to turn
.equ GLOW, 16                       @ Comet's glow ahead of its head
.equ TAIL, 20 * 16                  @ Comet's tail
.equ SPARKS, 3                      @ Sparkle: strips that flash in a quarter cycle of each layer, in 16

.thumb_func
.global bl_tick
bl_tick:                            @ (1000): the tick before, then a repaint every FRAME_MS while the line runs on the home view
    push {r4, lr}
    ldr r3, else_tick
    blx r3
    adr.w r0, bl_data
    ldr r3, =HOME_VIEW
    ldr r3, [r3]
    ldr r2, [r0, #28]
    str r3, [r0, #28]
    cmp r3, #1
    bne bl_ticked                   @ another screen: no repaints
    cmp r2, #1
    beq bl_home
    movs r2, #0                     @ back on the home view: its panel paints counted afresh,
    str r2, [r0, #4]
    ldr r1, [r0, #24]
    movw r2, #START_MS
    cmp r1, r2
    bhi bl_redraw                   @ and once started, a paint to run or stop the line as the setting now says
bl_home:
    ldr r1, [r0, #24]
    cbz r1, bl_ticked
    movw r2, #START_MS
    cmp r1, r2
    bhi bl_started
    adds r1, #1
    str r1, [r0, #24]
    cmp r1, r2
    bhi bl_redraw                   @ START_MS since the first panel paint: a paint to start the line
    b bl_ticked
bl_started:
    ldr r1, [r0]
    cbz r1, bl_ticked
    ldr r1, [r0, #4]
    movw r2, #HOME_GONE_MS
    cmp r1, r2
    bhs bl_ticked
    adds r1, #1
    str r1, [r0, #4]
    ldr r1, [r0, #8]
    adds r1, #1
    cmp r1, #FRAME_MS
    blo bl_frame
    movs r1, #0
    str r1, [r0, #8]
bl_redraw:
    movs r0, #0
    movs r1, #1
    ldr r3, =REDRAW
    blx r3
    pop {r4, pc}
bl_frame:
    str r1, [r0, #8]
bl_ticked:
    pop {r4, pc}

.thumb_func
.global bl_paint
bl_paint:                           @ (frame, frame): the panel's paint, then on the home view the strips
    push {r4-r11, lr}
    sub sp, #4
    mov r4, r0
    bl bl_clear
    mov r0, r4
    mov r1, r4
    ldr r3, else_paint
    blx r3
    ldr r3, =HOME_VIEW
    ldr r3, [r3]
    cmp r3, #1
    bne bl_painted
    adr.w r9, bl_data
    movs r0, #0
    str r0, [r9, #4]
    ldr r0, [r9, #24]
    cbnz r0, bl_booting
    movs r0, #1
    str r0, [r9, #24]
bl_booting:
    ldr r0, =TYPE
    movs r1, #TYPES
    movs r2, #0
    bl bl_setting
    mov r6, r0
    ldr r1, [r9, #24]
    movw r2, #START_MS
    cmp r1, r2
    it ls
    movls r6, #0                    @ too soon after boot: the line holds still, as at Off
.ifdef GR_COVERED                   @ the address of the GR Meter's gr_covered, when the image has it (the patch's text head)
    ldr r1, =GR_COVERED
    ldr r1, [r1]
    cmp r1, #0
    it ne
    movne r6, #0                    @ its lights cover the line: still as well
.endif
    cmp r6, #0
    bne bl_animate
    ldr r5, [r9]
    cmp r5, #1
    bne bl_stopped
    bl bl_restore
    movs r6, #2                     @ the stock rects are dirty: one more paint draws them
bl_stopped:
    cmp r5, #0
    it ne
    strne r6, [r9]                  @ 1 -> 2 (restoring), 2 -> 0 (stock again)
    b bl_painted
bl_animate:
    movs r0, #1
    str r0, [r9]
    ldr r0, =COLOR
    movs r1, #COLORS
    movs r2, #0
    bl bl_setting
    subs r7, r0, #1                 @ the Stomp's Color, or -1
    ldr r0, =THUMB
    ldr r0, [r0]                    @ Block: the thumb's colour, the selected block's, as a scheme of its own
    bic r0, r0, #0xff000000
    adr.w r1, bl_block
    str r0, [r1]
    str r0, [r1, #4]
    str r0, [r1, #8]
    ldr r0, =SPEED
    movs r1, #SPEEDS
    movs r2, #SPEED_DEFAULT
    bl bl_setting
    cmp r0, #TEMPO
    bne bl_speed
    mov r0, r6
    bl bl_tempo_rate
    cmp r0, #0
    bne bl_rated
    movs r0, #SPEED_DEFAULT         @ no tempo to follow
bl_speed:
    adr.w r1, bl_rates
    ldr.w r0, [r1, r0, lsl #2]
bl_rated:
    mov r10, r0
    ldr r3, =CLOCK
    blx r3
    ldr r1, [r9, #12]
    str r0, [r9, #12]
    subs r0, r0, r1
    ldr r1, [r9, #16]
    mla r2, r0, r10, r1             @ wraps a whole cycle at 2^32, so the clock's own wrap is harmless
    str r2, [r9, #16]
    cmp r2, r1
    bhs bl_same_cycle
    ldr r3, [r9, #20]
    adds r3, #1
    str r3, [r9, #20]
bl_same_cycle:
    lsr.w r8, r2, #16
    adr.w r11, bl_colours
    movs r5, #0
bl_strip:                           @ each strip's colour, as RGB555
    mov r0, r6
    mov r1, r5
    mov r2, r8
    bl bl_level
    mov r3, r0
    mov r0, r7
    mov r1, r5
    mov r2, r8
    bl bl_colour
    ubfx r1, r0, #3, #5
    ubfx r2, r0, #11, #5
    ubfx r3, r0, #19, #5
    orr r1, r1, r2, lsl #5
    orr r1, r1, r3, lsl #10
    strh.w r1, [r11, r5, lsl #1]
    adds r5, #1
    cmp r5, #STRIPS
    bne bl_strip
    ldr r3, =WLOCK
    blx r3
    ldr r0, =TRACK
    bl bl_rect
    ldr r0, =THUMB
    bl bl_rect
    bl bl_above
    ldr r3, =WUNLOCK
    blx r3
bl_painted:
    add sp, #4
    pop {r4-r11, pc}

bl_rect:                            @ r0 a rect widget, r4 the frame, r11 the colours: its part of each strip, where it is shown
    push {r4-r8, lr}
    ldrb r1, [r0, #0x15]
    cbz r1, bl_rect_done            @ hidden
    ldrb r1, [r0, #0x14]
    cbnz r1, bl_rect_done           @ not anchored top left, as the stock places the line
    ldr r1, [r0, #4]
    ldr r2, [r0, #12]
    add r2, r1                      @ x .. r2
    bic r1, r1, r1, asr #31
    cmp r2, #W
    it gt
    movgt r2, #W
    ldr r3, [r0, #8]
    ldr r5, [r0, #16]
    add r5, r3                      @ y .. r5
    bic r3, r3, r3, asr #31
    cmp r5, #H
    it gt
    movgt r5, #H
    movs r6, #STRIP
    cmp r1, r2
    bge bl_rect_done
bl_rect_row:
    cmp r3, r5
    bge bl_rect_done
    mov.w r12, #W
    mla r12, r3, r12, r1
    add.w r12, r4, r12, lsl #1
    mov r7, r1
bl_rect_px:
    udiv r8, r7, r6
    ldrh.w r8, [r11, r8, lsl #1]
    strh r8, [r12], #2
    adds r7, #1
    cmp r7, r2
    blt bl_rect_px
    adds r3, #1
    b bl_rect_row
bl_rect_done:
    pop {r4-r8, pc}

bl_restore:                         @ Off again: the stock rects marked for their next draw, as their setters mark them
    push {r4, lr}
    ldr r3, =WLOCK
    blx r3
    ldr r0, =TRACK
    ldr r0, [r0, #0x18]
    ldr r3, =DIRTY
    blx r3
    ldr r0, =THUMB
    ldr r0, [r0, #0x18]
    ldr r3, =DIRTY
    blx r3
    ldr r3, =WUNLOCK
    blx r3
    pop {r4, pc}

bl_above:                           @ r4 the frame, r11 the colours: Size's rows above the track, on black pixels, marked
    push {r5-r8, lr}
    ldr r0, =SIZE
    movs r1, #SIZES
    movs r2, #0
    bl bl_setting
    lsls r5, r0, #1                 @ rows
    beq bl_above_done
    ldr r0, =TRACK
    ldrb r1, [r0, #0x15]
    cbz r1, bl_above_done
    ldrb r1, [r0, #0x14]
    cbnz r1, bl_above_done
    ldr r6, [r0, #8]
    subs r6, r6, r5                 @ the first row
    blt bl_above_done
    adds r0, r6, r5
    cmp r0, #H
    bgt bl_above_done
    adr.w r0, bl_rows
    str r5, [r0]
    str r6, [r0, #4]
    movw r0, #W * 2
    mla r0, r0, r6, r4
bl_above_row:
    movs r1, #0                     @ the strip
bl_above_strip:
    ldrh.w r2, [r11, r1, lsl #1]
    orr r2, r2, #MARK
    movs r3, #STRIP
bl_above_px:
    ldrh r7, [r0]
    cbnz r7, bl_above_next
    strh r2, [r0]
bl_above_next:
    adds r0, #2
    subs r3, #1
    bne bl_above_px
    adds r1, #1
    cmp r1, #STRIPS
    bne bl_above_strip
    subs r5, #1
    bne bl_above_row
bl_above_done:
    pop {r5-r8, pc}

bl_clear:                           @ r4 the frame: the rows above the line the last paint drew off again, where they are still ours
    adr.w r0, bl_rows
    ldr r1, [r0]
    cbz r1, bl_cleared
    ldr r2, [r0, #4]
    movs r3, #0
    str r3, [r0]
    movw r0, #W * 2
    mla r0, r0, r2, r4
    mov.w r2, #W
    muls r1, r2, r1
bl_clear_px:
    ldrsh r2, [r0], #2
    cmp r2, #0
    it lt
    strhlt r3, [r0, #-2]
    subs r1, #1
    bne bl_clear_px
bl_cleared:
    bx lr

bl_setting:                         @ r0 a record, r1 how many values, r2 the default -> r0 the value: the default before the boot fills
    ldrb r3, [r0, #8]               @ the store and past the limits
    cbz r3, 1f
    ldr r0, [r0, #12]
    cmp r0, r1
    blo 2f
1:  mov r0, r2
2:  bx lr

bl_tempo_rate:                      @ r0 Type -> r0 the rate for bl_beats of its beats a cycle at the tempo, 0 if there is none
    push {r4, lr}
    adr.w r1, bl_beats
    ldrb r4, [r1, r0]
    movs r0, #14                    @ Tempo Select: Global BPM when Global, else Preset BPM, as bpm.s picks
    bl bl_get
    cmp r0, #2
    ite eq
    moveq r0, #15
    movne r0, #16
    bl bl_get
    ubfx r2, r0, #23, #8
    subs r2, #127
    cmp r2, #9
    bhi bl_untimed                  @ not 1..1023 BPM
    vmov s15, r0
    ldr r1, =0x476a6000             @ 60000.0f: the beat in whole ms, as the stock beat and bpm.s work it out
    vmov s14, r1
    vdiv.f32 s15, s14, s15
    vcvt.u32.f32 s15, s15
    vmov r0, s15
    cbz r0, bl_untimed
    movw r1, #1000
    muls r0, r1, r0
    muls r0, r4, r0                 @ the cycle in µs
    mov.w r1, #-1
    udiv r2, r1, r0
    mls r1, r2, r0, r1
    cmp.w r1, r0, lsr #1
    it hs
    addhs r2, #1                    @ 2^32 / the cycle, rounded
    mov r0, r2
    pop {r4, pc}
bl_untimed:
    movs r0, #0
    pop {r4, pc}

bl_get:                             @ r0 a stock setting ID -> r0 its value as stored (a float for the BPM), -1 if it has none
    push {r4, lr}
    sub sp, #8
    mov r1, sp
    ldr r3, =LINE_GET               @ GET_VALUE(id, out): the value at out + 4
    blx r3
    cmp r0, #0
    ldr r0, [sp, #4]
    it lt
    movlt r0, #-1
    add sp, #8
    pop {r4, pc}

bl_colour:                          @ r0 Color, r1 a strip, r2 the phase, r3 a level -> r0 0xRRGGBB
    push {r4-r6, lr}
    mov r6, r3
    lsls r1, #4
    movs r3, #5
    udiv r1, r1, r3
    add.w r1, r1, r2, lsr #8
    uxtb r4, r1                     @ the colours run once across the line, moving left a cycle
    cmp r0, #RAINBOW
    bne bl_palette
    mov r0, r4
    bl bl_hue
    b bl_shade
bl_palette:                         @ around three stops: back from the third to the first, so the line has no seam
    adr.w r5, bl_schemes
    add.w r0, r0, r0, lsl #1
    add.w r5, r5, r0, lsl #2
    add.w r4, r4, r4, lsl #1
    lsrs r3, r4, #8
    uxtb r2, r4
    ldr.w r0, [r5, r3, lsl #2]
    adds r3, #1
    cmp r3, #3
    it eq
    moveq r3, #0
    ldr.w r1, [r5, r3, lsl #2]
    bl bl_mix
bl_shade:                           @ the level eased out, from a quarter of the colour: 3/16 and a straight level were too dim on the unit
    mov r1, r0
    ldr r3, =0x3f3f3f
    and.w r0, r3, r1, lsr #2
    rsb r2, r6, #255
    muls r2, r2, r2
    adds r2, #255
    lsrs r2, #8
    rsb r2, r2, #255
    bl bl_mix
    pop {r4-r6, pc}

bl_mix:                             @ r0, r1 two colours, r2 0..255 -> r0 each channel from r0's at 0 to r1's at 255
    push {r4, r5, lr}
    add.w r2, r2, r2, lsr #7
    mov r3, r0
    movs r0, #0
    movs r4, #16
bl_channel:
    lsr.w r5, r3, r4
    uxtb r5, r5
    lsr.w r12, r1, r4
    uxtb r12, r12
    sub.w r12, r12, r5
    mul r12, r12, r2
    add.w r5, r5, r12, asr #8
    lsl.w r5, r5, r4
    orrs r0, r5
    subs r4, #8
    bpl bl_channel
    pop {r4, r5, pc}

bl_hue:                             @ r0 a hue 0..255 -> r0 0xRRGGBB at full saturation and value; uses r1-r3
    movs r1, #43
    udiv r2, r0, r1
    mls r0, r2, r1, r0
    add.w r0, r0, r0, lsl #1
    lsls r0, #1                     @ rising, 0..252
    rsb r1, r0, #255                @ falling
    tbb [pc, r2]
bl_hues:
    .byte (bl_hue0 - bl_hues) / 2, (bl_hue1 - bl_hues) / 2, (bl_hue2 - bl_hues) / 2
    .byte (bl_hue3 - bl_hues) / 2, (bl_hue4 - bl_hues) / 2, (bl_hue5 - bl_hues) / 2
.balign 2
bl_hue0:                            @ red, green rising
    lsls r0, #8
    orr r0, r0, #0xff0000
    bx lr
bl_hue1:                            @ green, red falling
    lsls r0, r1, #16
    orr r0, r0, #0xff00
    bx lr
bl_hue2:                            @ green, blue rising
    orr r0, r0, #0xff00
    bx lr
bl_hue3:                            @ blue, green falling
    lsls r0, r1, #8
    orr r0, r0, #0xff
    bx lr
bl_hue4:                            @ blue, red rising
    lsls r0, #16
    orr r0, r0, #0xff
    bx lr
bl_hue5:                            @ red, blue falling
    orr r0, r1, #0xff0000
    bx lr

bl_level:                           @ r0 Type, r1 a strip, r2 the phase (2^16 a cycle) -> r0 the strip's level 0..255
    push {r4-r6, lr}
    lsrs r3, r2, #8
    lsls r4, r1, #4
    adr.w r12, bl_sine
    tbb [pc, r0]
bl_levels:
    .byte (bl_steady - bl_levels) / 2, (bl_steady - bl_levels) / 2, (bl_breathe - bl_levels) / 2, (bl_cylon - bl_levels) / 2
    .byte (bl_comet - bl_levels) / 2, (bl_heart - bl_levels) / 2, (bl_sparkle - bl_levels) / 2
.balign 2
bl_steady:
    movs r0, #255
    pop {r4-r6, pc}
bl_breathe:                         @ a raised cosine from 0, squared to rest longer near the bottom
    adds r3, #192
    uxtb r3, r3
    ldrb r0, [r12, r3]
    muls r0, r0, r0
    adds r0, #255
    lsrs r0, #8
    pop {r4-r6, pc}
bl_cylon:                           @ an eye easing from end to end and back, its trail as long as it is fast
    adds r0, r3, #192
    uxtb r0, r0
    ldrb r0, [r12, r0]
    movw r5, #(STRIPS - 1) * 16
    muls r0, r5, r0
    movs r5, #255
    udiv r0, r0, r5
    ldrb r5, [r12, r3]              @ the speed is |sine(t) - 128|, as the position follows the raised cosine
    subs r5, #128
    it mi
    rsbmi r5, r5, #0
    lsls r5, #1
    adds r5, #TRAIL_MIN
    cmp r3, #128
    ite lo
    sublo r0, r0, r4
    subhs r0, r4, r0                @ behind the eye, whichever way it moves
    cmp r0, #0
    blt bl_cylon_ahead
    subs r0, #EYE_CORE
    it mi
    movmi r0, #0
    mov r1, r5
    bl bl_fall2
    pop {r4-r6, pc}
bl_cylon_ahead:
    rsbs r0, r0, #0
    subs r0, #EYE_CORE
    it mi
    movmi r0, #0
    movs r1, #EYE_FRONT
    bl bl_fall
    pop {r4-r6, pc}
bl_comet:                           @ a head moving right with a soft tail, off the end before it starts again
    movw r5, #STRIPS * 16 + TAIL
    mul r0, r2, r5
    lsrs r0, #16
    subs r0, r0, r4
    bmi bl_comet_ahead
    movw r1, #TAIL
    bl bl_fall2
    pop {r4-r6, pc}
bl_comet_ahead:
    rsbs r0, r0, #0
    movs r1, #GLOW
    bl bl_fall
    pop {r4-r6, pc}
bl_heart:                           @ lub-dub, then a rest, brightest in the middle
    mov r5, r3
    mov r0, r3
    bl bl_beat
    mov r6, r0
    subs r0, r5, #48
    bl bl_beat
    add.w r0, r0, r0, lsl #1
    lsrs r0, #2                     @ the dub at 3/4
    cmp r0, r6
    it lo
    movlo r0, r6
    movw r5, #CENTRE
    subs r1, r4, r5
    it mi
    rsbmi r1, r1, #0
    movs r2, #150
    muls r1, r2, r1
    udiv r1, r1, r5
    rsb r1, r1, #255                @ 255 in the middle, 105 at the ends
    muls r0, r1, r0
    lsrs r0, #8
    pop {r4-r6, pc}
bl_sparkle:                         @ strips flash at random, chosen afresh every cycle: two layers half a quarter apart, so it never goes dark
    mov r4, r3
    mov r6, r1
    adr.w r5, bl_data
    ldr r5, [r5, #20]
    lsls r5, #3                     @ eight quarters a cycle, four for each layer
    mov r0, r3
    mov r2, r5
    bl bl_spark
    mov r1, r6
    mov r6, r0
    adds r0, r4, #32
    uxtb r0, r0
    adds r2, r5, #4
    bl bl_spark
    cmp r0, r6
    it lo
    movlo r0, r6
    pop {r4-r6, pc}

bl_spark:                           @ r0 a phase 0..255, r1 a strip, r2 a seed -> r0 the strip's flash in that quarter of the phase
    push {r4, lr}
    mov r4, r0
    add.w r0, r2, r0, lsr #6
    movs r3, #STRIPS
    mla r0, r0, r3, r1
    ldr r3, =0x9e3779b1
    muls r0, r3, r0
    eor.w r0, r0, r0, lsr #15
    ldr r3, =0x85ebca6b
    muls r0, r3, r0
    eor.w r0, r0, r0, lsr #13
    lsrs r3, r0, #28
    cmp r3, #SPARKS
    bhs bl_unlit
    ubfx r3, r0, #8, #5             @ when in the quarter it flashes
    and r0, r4, #63
    subs r0, r0, r3
    bmi bl_unlit
    cmp r0, #2
    bhs bl_spark_fade
    movs r3, #127
    muls r0, r3, r0
    adds r0, #128
    pop {r4, pc}
bl_spark_fade:
    subs r0, #2
    movs r1, #30
    bl bl_fall2
    pop {r4, pc}
bl_unlit:
    movs r0, #0
    pop {r4, pc}

bl_beat:                            @ r0 a phase 0..255 (unsigned) -> r0 up in 6, a soft fall over 50, then 0
    cmp r0, #56
    bhs bl_beat_none
    cmp r0, #6
    bhs bl_beat_fall
    rsb.w r0, r0, r0, lsl #8
    movs r1, #6
    udiv r0, r0, r1
    bx lr
bl_beat_fall:
    subs r0, #6
    movs r1, #50
    b bl_fall2
bl_beat_none:
    movs r0, #0
    bx lr

bl_fall:                            @ r0 a distance (unsigned), r1 a width -> r0 255 at 0, straight down to 0 at the width and beyond
    cmp r0, r1
    bhs bl_fall_none
    rsb.w r0, r0, r0, lsl #8
    udiv r0, r0, r1
    rsb r0, r0, #255
    bx lr
bl_fall_none:
    movs r0, #0
    bx lr

bl_fall2:                           @ bl_fall squared: a softer tail
    push {r3, lr}
    bl bl_fall
    muls r0, r0, r0
    adds r0, #255
    lsrs r0, #8
    pop {r3, pc}

.ltorg
.balign 4
.global bl_else_tick
bl_else_tick:                       @ the tick that was at the beat task's sleep call (Thumb): the build writes it, BPM's or the sleep
else_tick:
    .word 0x28156af1
.global bl_else_paint
bl_else_paint:                      @ the call that was at the panel paint's site (Thumb): the build writes it, the stock 0x280cc764
else_paint:
    .word 0x280cc765
bl_data:                            @ 0 running (0 no, 1 yes, 2 one more paint for the stock line), 4 ms since the last home panel
    .word 0, 0, 0, 0, 0, 0, 0, 0    @ paint, 8 ms into the frame, 12 the clock at the last paint (µs), 16 the phase (2^32 a cycle),
                                    @ 20 cycles, 24 1 + ms since the first home panel paint, up to START_MS + 1 (0 before it),
                                    @ 28 the home view's word at the last tick
bl_rows:                            @ the rows above the line the last paint drew, and the first of them
    .word 0, 0
bl_colours:                         @ the strips' colours (RGB555) of the paint
    .space 2 * STRIPS
bl_rates:                           @ Speed 1..10: 2^32 / the cycle in µs, for cycles of 8, 6, 4.8, 4, 3.2, 2.5, 2, 1.5, 1.1 and 0.8 s
    .word 537, 716, 895, 1074, 1342, 1718, 2147, 2863, 3905, 5369
bl_beats:                           @ Speed Tempo: beats a cycle for each Type (Off, Steady, Breathe, Cylon, Comet, Heart, Sparkle)
    .byte 1, 4, 2, 2, 2, 1, 8
.balign 4
bl_block:                           @ Color Block: the paint writes the thumb's colour, a scheme at -1 of the Stomp's
    .word 0, 0, 0
bl_schemes:                         @ Color's three stops but Rainbow's; a plain colour repeats its one
    .word 0xffffff, 0xffffff, 0xffffff  @ White
    .word 0xff0000, 0xff0000, 0xff0000  @ Red
    .word 0x00ff00, 0x00ff00, 0x00ff00  @ Green
    .word 0x0060ff, 0x0060ff, 0x0060ff  @ Blue
    .word 0xff1800, 0xff7000, 0xffc800  @ Fire: red, orange, yellow
    .word 0x0050ff, 0x00d0ff, 0xd0f8ff  @ Ice: blue, cyan, white
    .word 0x9000ff, 0xff2a7a, 0xff8a00  @ Sunset: purple, pink, orange
    .word 0x0018ff, 0x0090ff, 0x00ffd0  @ Ocean: deep blue, blue, aqua
    .word 0x00ff70, 0x00b0ff, 0x9a00ff  @ Aurora: green, sky blue, violet
    .word 0xff00d0, 0x5000ff, 0x00f0ff  @ Neon: magenta, indigo, cyan
.balign 4
bl_sine:                            @ 128 + 127.5 sin(2 pi i / 256), rounded
    .byte 128, 131, 134, 137, 140, 143, 146, 149, 152, 155, 158, 162, 165, 167, 170, 173
    .byte 176, 179, 182, 185, 188, 190, 193, 196, 198, 201, 203, 206, 208, 211, 213, 215
    .byte 218, 220, 222, 224, 226, 228, 230, 232, 234, 235, 237, 238, 240, 241, 243, 244
    .byte 245, 246, 248, 249, 250, 250, 251, 252, 253, 253, 254, 254, 254, 255, 255, 255
    .byte 255, 255, 255, 255, 254, 254, 254, 253, 253, 252, 251, 250, 250, 249, 248, 246
    .byte 245, 244, 243, 241, 240, 238, 237, 235, 234, 232, 230, 228, 226, 224, 222, 220
    .byte 218, 215, 213, 211, 208, 206, 203, 201, 198, 196, 193, 190, 188, 185, 182, 179
    .byte 176, 173, 170, 167, 165, 162, 158, 155, 152, 149, 146, 143, 140, 137, 134, 131
    .byte 128, 124, 121, 118, 115, 112, 109, 106, 103, 100, 97, 93, 90, 88, 85, 82
    .byte 79, 76, 73, 70, 67, 65, 62, 59, 57, 54, 52, 49, 47, 44, 42, 40
    .byte 37, 35, 33, 31, 29, 27, 25, 23, 21, 20, 18, 17, 15, 14, 12, 11
    .byte 10, 9, 7, 6, 5, 5, 4, 3, 2, 2, 1, 1, 1, 0, 0, 0
    .byte 0, 0, 0, 0, 1, 1, 1, 2, 2, 3, 4, 5, 5, 6, 7, 9
    .byte 10, 11, 12, 14, 15, 17, 18, 20, 21, 23, 25, 27, 29, 31, 33, 35
    .byte 37, 40, 42, 44, 47, 49, 52, 54, 57, 59, 62, 65, 67, 70, 73, 76
    .byte 79, 82, 85, 88, 90, 93, 97, 100, 103, 106, 109, 112, 115, 118, 121, 124

.balign 4
bl_end:
