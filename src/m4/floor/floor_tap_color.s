@ floor_tap_color.s - Helix Floor: the TAP footswitch's ring in the colour Global Settings > Displays > Tap LED Color picks
@ (tools/patch_floor_tap_color.py; the HX Stomp's src/m4/tap_color.s, its ring half). Rainbow moves the ring a small step
@ round the colour wheel at each beat, Random lights it a random colour of the palette at each beat. The stock code lights
@ the ring red (LED 11) at three places: the beat task as it turns the ring on, the refresh, the tap; each calls
@ LED_COLOUR(11, red), and that bl comes here. The external clock's blue calls beside them stay stock, so does the stock
@ Tap Tempo LED (Off stops the blink, as before).
@   tc_led        the beat's call: the setting's colour, Rainbow's next step, Random's next colour
@   tc_led_again  the refresh's and the tap's: the setting's colour, Rainbow and Random keep the colour the beat lit
@   tc_text       the setting's value text, before the other value texts (tc_else) and the stock one
.syntax unified
.thumb
.fpu fpv4-sp-d16

.equ ID, 121                        @ the setting: a spare ID of the main store, stock limits int 0..14 (the patch: 0..11), default 0
.equ ID_VALUE, 0x284e80ac + 40 * ID @ its record: the value's type at +8 (0 until the boot fills the store), the value at +12
.equ LED_COLOUR, 0x2808a17d         @ (led < 12, 0xBBGGRR): the colour an LED shows while it is on
.equ CLOCK, 0x28156d11              @ () -> µs, as the beat task reads it (the thunk to 0x10009bcc)
.equ TEXT_REST, 0x280941c9          @ (ID, {type, value}, out, size): a setting's value text, after its first 8 bytes
.equ COLOURS, 10
.equ RAINBOW, 10                    @ then Random: the values that change colour at each beat
.equ RANDOM, 11
.equ COUNT, 12
.equ STEPS, 42                      @ Rainbow's colours (tools/features/tap_color.py rainbow(); the patch checks the count)

.thumb_func
.global tc_led
tc_led:                             @ (led, its red): the ring in our colour, Rainbow's and Random's next
    push {r4, lr}
    mov r4, r0
    bl tc_setting
    cmp r0, #RAINBOW
    beq tc_led_rainbow
    cmp r0, #RANDOM
    it eq
    bleq tc_random
tc_led_palette:
    adr.w r1, leds
    ldr.w r1, [r1, r0, lsl #2]
tc_led_send:                        @ r1 the ring's colour
    adr.w r3, tc_ring
    str r1, [r3]
    mov r0, r4
    pop {r4, lr}
    ldr r3, =LED_COLOUR
    bx r3
tc_led_rainbow:
    adr.w r3, tc_step
    ldr r0, [r3]
    adds r0, #1
    cmp r0, #STEPS
    it hs
    movhs r0, #0
    str r0, [r3]
    adr.w r1, rainbow
    ldr.w r1, [r1, r0, lsl #2]
    b tc_led_send

.thumb_func
.global tc_led_again
tc_led_again:                       @ (led, its red), outside the beat: Rainbow and Random keep their colour
    push {r4, lr}
    mov r4, r0
    bl tc_setting
    cmp r0, #RAINBOW
    blo tc_led_palette
    adr.w r1, tc_ring
    ldr r1, [r1]
    b tc_led_send

tc_setting:                         @ -> r0 Tap LED Color, 0 (Red) before the boot has filled the store or out of range
    ldr r3, =ID_VALUE
    ldrb r0, [r3, #8]
    cbz r0, 1f
    ldr r0, [r3, #12]
    cmp r0, #COUNT
    it hs
    movhs r0, #0
1:  bx lr

tc_random:                          @ -> r0 a colour of the palette, never the last one: xorshift32, seeded from the µs clock
    push {r4, lr}
    adr.w r4, tc_seed
    ldr r0, [r4]
    cbnz r0, 1f
    ldr r3, =CLOCK
    blx r3
    orr r0, r0, #1                  @ xorshift sticks at 0
1:  eor r0, r0, r0, lsl #13
    eor r0, r0, r0, lsr #17
    eor r0, r0, r0, lsl #5
    str r0, [r4]
    movs r1, #COLOURS - 1
    udiv r2, r0, r1
    mls r0, r2, r1, r0              @ 0..8, then past the last one: each other colour as likely
    ldrb r1, [r4, #4]
    cmp r0, r1
    it hs
    addhs r0, #1
    strb r0, [r4, #4]
    pop {r4, pc}

.thumb_func
.global tc_text
tc_text:                            @ (ID, {type, value}, out, size) -> 0: the value text
    cmp r0, #ID
    beq tc_text_ours
    ldr r12, else_text                @ another feature's value texts, which go on to the stock one
    cmp r12, #0
    it ne
    bxne r12
    push.w {r4-r9, lr}
    vpush {d8}
    ldr r12, =TEXT_REST
    bx r12
tc_text_ours:
    ldr r1, [r1, #4]
    cmp r1, #COUNT
    it hs
    movhs r1, #0
    adr r0, tc_names
tc_text_find:                       @ past r1 names
    cmp r1, #0
    beq tc_text_next
1:  ldrb r12, [r0], #1
    cmp r12, #0
    bne 1b
    subs r1, #1
    b tc_text_find
tc_text_next:                       @ r0 the text: at most size - 1 characters and a NUL
    subs r3, #1
    blt tc_text_out
    ite eq
    moveq r1, #0
    ldrbne r1, [r0], #1
    strb r1, [r2], #1
    cmp r1, #0
    bne tc_text_next
tc_text_out:
    movs r0, #0
    bx lr

.ltorg
.balign 4
tc_names:                           @ by value, the stock palette's names as the Floor's own colour lists have them
    .asciz "Red", "Dark Orange", "Light Orange", "Yellow", "Green", "Turquoise", "Blue", "Violet", "Pink", "White"
    .asciz "Rainbow", "Random"
.balign 4
.global tc_else
tc_else:
else_text:                          @ 0, or the build writes the value-text function that was there before (Thumb)
    .word 0
tc_ring:                            @ the ring's colour last lit
    .word 0x0300ff
tc_step:                            @ Rainbow's colour last lit: the first beat lights red
    .word STEPS - 1
tc_seed:                            @ the random state, then the last colour Random lit
    .word 0, 0
.global tc_leds
tc_leds:
leds:                               @ the LED driver's lit colours by value (tools/features/tap_color.py LEDS): the build writes them
    .space 4 * COLOURS
.global tc_rainbow
tc_rainbow:
rainbow:                            @ Rainbow's colours (tap_color.py rainbow(), the ring's): the build writes them
    .space 4 * STEPS
.global tc_end
tc_end:
