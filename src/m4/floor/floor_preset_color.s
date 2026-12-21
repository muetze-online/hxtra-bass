@ floor_preset_color.s - Helix Floor: in Preset footswitch mode the current preset's ring in the colour Global Settings > HXtra >
@ Preset LED Color picks (tools/patch_floor_preset_color.py; the HX Stomp's src/m4/preset_color.s, its global half). The stock
@ preset LEDs function 0x280b3970 lights the current preset's ring, then gives every preset ring of the bank the red and turns the
@ others off; that colour call comes here. Default Red, the stock colour.
@   pc_led    the colour call (led, red) in the function's loop: r8 the switch's ring word, r10 the current preset's
@             (callee-saved in the stock function, so read here): the current ring gets the setting's colour, the others red
@   pc_paint  the Home view's paint (frame, view), after what was there: a changed setting recolours the ring it lit, as long
@             as the LED still shows that colour (Snapshot and Stomp mode light the rings their own way; then nothing)
@ The setting's range and value texts are Global Settings > HXtra's (tools/patch_floor_menu.py INTS).
.syntax unified
.thumb

.equ ID, 123                        @ Preset LED Color: a spare ID of the main store, range 0..9 from patch_floor_menu
.equ ID_VALUE, 0x284e80ac + 40 * ID @ its record: the value's type at +8 (0 until the boot fills the store), the value at +12
.equ LED_COLOUR, 0x2808a17d         @ (led < 12, 0xBBGGRR): the colour an LED shows while it is on
.equ LED_STATE, 0x281751c0          @ the LED driver's state, 12 B an LED: the colour's low half at +8, its high byte at +10
.equ LEDS, 12
.equ COLOURS, 10
.equ NONE, 0xff

.thumb_func
.global pc_led
pc_led:                             @ (led, red): the current preset's ring in the setting's colour, the others as stock
    cmp r8, r10
    itt ne
    ldrne r3, =LED_COLOUR
    bxne r3
    push {r4, lr}
    mov r4, r0
    bl pc_colour
    adr.w r3, pc_shown
    strb r4, [r3]                   @ the ring
    strb r0, [r3, #1]               @ and the setting it shows
    mov r0, r4
    pop {r4, lr}
    ldr r3, =LED_COLOUR
    bx r3

.thumb_func
.global pc_paint
pc_paint:                           @ (frame, view): the paint that was there, then a changed setting to the ring
    push {r4, r5, r6, lr}
    ldr r3, else_paint
    blx r3
    adr.w r4, pc_shown
    ldrb r5, [r4]
    cmp r5, #LEDS
    bhs pc_paint_done
    bl pc_colour                    @ r0 the setting, r1 its colour
    ldrb r2, [r4, #1]
    cmp r0, r2
    beq pc_paint_done
    adr.w r3, leds                  @ the colour lit, and what the LED shows now
    ldr.w r2, [r3, r2, lsl #2]
    ldr r3, =LED_STATE
    add.w r12, r5, r5, lsl #1
    add.w r3, r3, r12, lsl #2
    ldrh r6, [r3, #8]
    ldrb r12, [r3, #10]
    orr r6, r6, r12, lsl #16
    cmp r6, r2
    itt ne
    movne r0, #NONE                 @ another mode lit the ring: not ours any more
    strbne r0, [r4]
    bne pc_paint_done
    strb r0, [r4, #1]
    mov r0, r5
    ldr r3, =LED_COLOUR
    blx r3
pc_paint_done:
    pop {r4, r5, r6, pc}

pc_colour:                          @ -> r0 Preset LED Color (0, Red, before the boot has filled the store or out of range), r1 its colour
    ldr r3, =ID_VALUE
    ldrb r0, [r3, #8]
    cbz r0, 1f
    ldr r0, [r3, #12]
    cmp r0, #COLOURS
    it hs
    movhs r0, #0
1:  adr.w r1, leds
    ldr.w r1, [r1, r0, lsl #2]
    bx lr

.ltorg
.balign 4
.global pc_else
pc_else:
else_paint:                         @ the Home view's paint that was there (Thumb): the build writes it
    .word 0
pc_shown:                           @ the ring last lit in the setting's colour (NONE: none yet) and that setting
    .byte NONE, 0, 0, 0
.global pc_leds
pc_leds:
leds:                               @ the LED driver's lit colours by value (tools/features/tap_color.py LEDS): the build writes them
    .space 4 * COLOURS
.global pc_end
pc_end:
