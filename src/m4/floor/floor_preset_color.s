@ floor_preset_color.s - Helix Floor: in Preset footswitch mode each preset's ring in its colour, as the HX Stomp's
@ src/m4/preset_color.s (tools/patch_floor_preset_color.py). Global Settings > Displays > This Preset gives the current preset a
@ colour of its own, kept in its file as key 0x65 (src/m4/preset_keys.s writes and finds it): lit while the preset is selected,
@ dimmed while another one of the bank is. A preset without one is lit in Preset LED Color's colour and off while not selected,
@ as stock lights it red. The stock preset LEDs function 0x280b3970 lights the current preset's ring, then gives every preset ring
@ of the bank the red and turns the others off; both calls come here:
@   pc_led    the colour call (led, red) in the function's loop: r8 the switch's ring word, r10 the current preset's
@             (callee-saved in the stock function, so read here): the current ring gets its colour, the others red
@   pc_off    the call that turns a ring that is not the current one off (led, 0), r5 its preset's slot: a coloured preset's
@             ring stays on in its dim colour
@   pc_paint  the Home view's paint (frame, view), after what was there: a changed setting recolours the ring it lit, as long
@             as the footswitches still show presets and the LED that colour (the other modes light the rings their own way, maybe
@             in the same colour; then nothing)
@ The settings' ranges and value texts are the menu's (tools/patch_floor_menu.py INTS).
.syntax unified
.thumb

.equ ID, 123                        @ Preset LED Color: a spare ID of the main store, range 0..9 from patch_floor_menu
.equ THIS, 124                      @ This Preset: 0 None, 1 Red .. 10 White
.equ STORE, 0x284e80ac              @ the main store's records, 40 B each: the value's type at +8 (0 until the boot fills it),
                                    @ the value at +12
.equ INT, 2                         @ the type of an int value
.equ LED_COLOUR, 0x2808a17d         @ (led < 12, 0xBBGGRR): the colour an LED shows while it is on
.equ LED_MODE, 0x2808a1d9           @ (led, mode): 0 off, 1 on
.equ LED_STATE, 0x281751c0          @ the LED driver's state, 12 B an LED: the colour's low half at +8, its high byte at +10
.equ CUR_REF, 0x281043b5            @ (ref) -> ref {setlist, slot} of the current preset
.equ DIR, 0x281048cd                @ (ref, out): the directory entry {file id, name}, 0x24 bytes
.equ H_INIT, 0x28103875             @ (id, name, handle): a preset file handle, 0x188 bytes
.equ H_OPEN, 0x28104165             @ (handle) -> < 0 failed
.equ H_CLOSE, 0x28103eed            @ (handle)
.equ FS_SEEK, 0x281123ed            @ (file, offset, 0): from the start
.equ FS_READ, 0x28112339            @ (file, buffer, n) -> bytes read
.equ FS_SIZE, 0x28112565            @ (file) -> its length
.equ H_FILE, 0x18                   @ in a handle: the store file
.equ FS_MODE, 0x40                   @ in the footswitch view (the preset LEDs function's): 0 Stomp, 1 Preset, 2 Snapshot, 3 Looper
.equ FS_PRESET, 1
.equ FS_LAYOUT, 0xba                @ Preset mode's rows: 0 8 presets, 1..4 presets and stomps or snapshots, 5..7 no presets
.equ FS_NO_PRESETS, 5
.equ LEDS, 12
.equ COLOURS, 10
.equ NONE, 0xff
.equ PRESET_KEY, 0x65
.equ PRESET_MAGIC, 0x43505848       @ "HXPC", little-endian

.thumb_func
.global pc_led
pc_led:                             @ (led, red), r6 the footswitch view: the current preset's ring in its colour, the others as stock
    cmp r8, r10
    itt ne
    ldrne r3, =LED_COLOUR
    bxne r3
    push {r4, lr}
    mov r4, r0
    bl pc_colour
    adr.w r3, pc_shown
    strb r4, [r3]                   @ the ring
    strb r0, [r3, #1]               @ and the colour it shows
    str r6, [r3, #4]
    mov r0, r4
    pop {r4, lr}
    ldr r3, =LED_COLOUR
    bx r3

.thumb_func
.global pc_off
pc_off:                             @ (led, 0), r5 the ring's preset: a coloured preset's ring on in its dim colour, else off
    push {r4, r6, r7, lr}
    mov r4, r0
    mov r0, r5
    bl pc_colour_of
    cbz r0, pc_off_stock
    adr.w r1, dims
    subs r0, #1
    ldr.w r1, [r1, r0, lsl #2]
    mov r0, r4
    ldr r3, =LED_COLOUR             @ the colour first: the ring holds the red the loop gave it
    blx r3
    mov r0, r4
    movs r1, #1
    ldr r3, =LED_MODE
    blx r3
    pop {r4, r6, r7, pc}
pc_off_stock:
    mov r0, r4
    movs r1, #0
    pop {r4, r6, r7, lr}
    ldr r3, =LED_MODE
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
    ldr r3, [r4, #4]                @ the footswitch view: not the Home view this paint gets
    ldrb.w r0, [r3, #FS_MODE]
    cmp r0, #FS_PRESET
    bne pc_paint_done
    ldrb.w r0, [r3, #FS_LAYOUT]
    cmp r0, #FS_NO_PRESETS
    bhs pc_paint_done
    bl pc_colour                    @ r0 the colour, r1 its LED value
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

pc_colour:                          @ -> r0 the current preset's colour (0 Red .. 9 White): This Preset's, else Preset LED Color
    push {r3, lr}                   @ (Red before the boot has filled the store or out of range); r1 its LED value
    movs r0, #THIS
    movs r1, #COLOURS
    bl pc_setting
    subs r0, #1
    bpl 1f
    movs r0, #ID
    movs r1, #COLOURS - 1
    bl pc_setting
1:  adr.w r1, leds
    ldr.w r1, [r1, r0, lsl #2]
    pop {r3, pc}

pc_setting:                         @ (ID, max) -> r0 its value, 0 when unset or past max
    ldr r2, =STORE
    movs r3, #40
    mla r2, r0, r3, r2
    ldrb r0, [r2, #8]
    cbz r0, 1f
    ldr r0, [r2, #12]
    cmp r0, r1
    it hi
    movhi r0, #0
1:  bx lr

pc_colour_of:                       @ (slot) -> r0 that preset's colour in its file, 1 Red .. 10 White, or 0: its last 8 bytes
    push {r4-r6, lr}
    sub sp, #0x1c8                  @ ref 8, directory entry 0x24, the tail 8, the handle 0x188 at 0x40
    mov r4, r0
    mov r0, sp
    ldr r3, =CUR_REF
    blx r3
    str r4, [sp, #4]                @ the current setlist, this slot
    mov r0, sp
    add r1, sp, #8
    ldr r3, =DIR
    blx r3
    add r6, sp, #0x40
    ldr r0, [sp, #8]
    add r1, sp, #12
    mov r2, r6
    ldr r3, =H_INIT
    blx r3
    mov r0, r6
    ldr r3, =H_OPEN
    blx r3
    movs r5, #0
    cmp r0, #0
    blt pc_colour_of_done
    add.w r0, r6, #H_FILE
    ldr r3, =FS_SIZE
    blx r3
    subs r1, r0, #8
    add.w r0, r6, #H_FILE
    movs r2, #0
    ldr r3, =FS_SEEK
    blx r3
    add.w r0, r6, #H_FILE
    add r1, sp, #0x2c
    movs r2, #8
    ldr r3, =FS_READ
    blx r3
    mov r4, r0
    mov r0, r6
    ldr r3, =H_CLOSE
    blx r3
    cmp r4, #8
    bne pc_colour_of_done
    ldr r0, [sp, #0x2c]             @ 65 c4 05 'H', then 'X' 'P' 'C' and the colour
    ldr r1, =PRESET_KEY | 0xc4 << 8 | 5 << 16 | 0x48 << 24
    cmp r0, r1
    bne pc_colour_of_done
    ldr r0, [sp, #0x30]
    bic r1, r0, #0xff000000
    ldr r2, =PRESET_MAGIC >> 8
    cmp r1, r2
    bne pc_colour_of_done
    lsrs r0, r0, #24
    cmp r0, #COLOURS
    it ls
    movls r5, r0
pc_colour_of_done:
    mov r0, r5
    add sp, #0x1c8
    pop {r4-r6, pc}

.thumb_func
.global pc_key_write
pc_key_write:                       @ src/m4/preset_keys.s's writer (stream): This Preset as key 0x65, none for None; -> keys written
    push {r4, lr}
    mov r4, r0
    movs r0, #THIS
    movs r1, #COLOURS
    bl pc_setting
    cbz r0, pc_key_written
    adr.w r1, pc_key_head
    strb r0, [r1, #7]
    movs r2, #8
    ldr r0, [r4]
    ldr r3, [r4, #4]
    blx r3
    movs r0, #1
pc_key_written:
    pop {r4, pc}

.thumb_func
.global pc_key_found
pc_key_found:                       @ src/m4/preset_keys.s's finder (key, data, length): This Preset from the file, None at START;
    cmn r0, #1                      @ KEEP (HX Edit's set edit buffer without our keys) and other keys leave it
    beq pc_key_none
    cmp r0, #PRESET_KEY
    it ne
    bxne lr
    cmp r2, #5
    it ne
    bxne lr
    ldr r0, [r1]
    ldr r3, =PRESET_MAGIC
    cmp r0, r3
    it ne
    bxne lr
    ldrb r1, [r1, #4]
    cmp r1, #COLOURS
    it hi
    bxhi lr
    b pc_this_set
pc_key_none:
    movs r1, #0
pc_this_set:                        @ (_, value): This Preset's record, an int
    ldr r2, =STORE + 40 * THIS
    movs r3, #INT
    strd r3, r1, [r2, #8]
    bx lr

.ltorg
.balign 4
.global pc_else
pc_else:
else_paint:                         @ the Home view's paint that was there (Thumb): the build writes it
    .word 0
pc_shown:                           @ the ring last lit in the current preset's colour (NONE: none yet) and that colour
    .byte NONE, 0, 0, 0
    .word 0                         @ and the footswitch view that lit it
pc_key_head:                        @ key 0x65, bin8 of 5: "HXPC" and the colour (1 Red .. 10 White)
    .byte PRESET_KEY, 0xc4, 5, 'H', 'X', 'P', 'C', 0
.global pc_leds
pc_leds:
leds:                               @ the LED driver's lit colours by value (tools/features/tap_color.py LEDS): the build writes them
    .space 4 * COLOURS
.global pc_dims
pc_dims:
dims:                               @ and its dim ones, from the driver's own (lit, dim) pairs: the build writes them
    .space 4 * COLOURS
.global pc_end
pc_end:
