@ preset_color_hxedit.s - This Preset through HX Edit's .hlx files, which carry only stock settings: the colour is kept a second time in
@ the preset's six Variax string tunings, which HX Edit exports and imports and the HX Stomp, without a Variax input, never uses.
@ Colour c (1 Red .. 10 White) is c, -c, c, -c, c, -c semitones, no tuning anyone plays. Custom Tuning goes off with it, so a Helix
@ with a Variax doesn't retune the guitar for such a file; -c, c, -c, c, -c, c says it was off before. Tunings that are neither all 0
@ nor such a colour are the user's: they stay, and that preset's colour is in its file's key 0x65 only.
@ tools/features/preset_color.py places the hooks.
.syntax unified
.thumb
.include "hxtra.inc"
.include "preset_color_hxedit.inc"  @ RECORDS, the main settings store's records
.equ RECORD, 40
.equ TYPE, 8                        @ in a record: its value's type, then the value
.equ VALUE, 0xc
.equ INT, 2
.equ CUSTOM, RECORDS + 49 * RECORD  @ variax_customtuning: 0 Don't Force, 1 Custom
.equ STRINGS, RECORDS + 50 * RECORD @ variax_str1tuning .. str6tuning
.equ MAX, SETTING_PRESET_COLOR_THIS_MAX

.thumb_func
.global tuning_save
tuning_save:                        @ before a preset is written, to a file or to HX Edit: the tunings say what This Preset does
    push {r4, lr}
    bl preset_this
    mov r4, r0
    bl tuning_read
    cbz r0, tuning_save_plain
    cbz r4, tuning_save_clear
    cmp r0, #0
    it lt
    rsblt r4, r4, #0
    b tuning_save_write
tuning_save_clear:
    bl tuning_clear
    pop {r4, pc}
tuning_save_plain:
    cbz r4, tuning_save_done        @ no colour, no tuning of ours: nothing changes
    cbnz r1, tuning_save_done       @ the user's tunings
    ldr r1, =CUSTOM
    ldr r0, [r1, #VALUE]
    cmp r0, #0
    it eq
    rsbeq r4, r4, #0
    movs r0, #0
    str r0, [r1, #VALUE]
tuning_save_write:
    mov r0, r4
    bl tuning_write
tuning_save_done:
    pop {r4, pc}

.thumb_func
.global tuning_load_start
tuning_load_start:                  @ before a file's settings: the preset before leaves no colour, should the file have no tunings
    push {r3, lr}
    bl tuning_read
    cbz r0, 1f
    bl tuning_clear
1:  pop {r3, pc}

.thumb_func
.global tuning_loaded
tuning_loaded:                      @ after a file's settings, its key 0x65 already read: without one, the colour the tunings say
    push {r3, lr}
    bl preset_this
    cbnz r0, 1f
    bl tuning_read
    cbz r0, 1f
    cmp r0, #0
    it lt
    rsblt r0, r0, #0
    mov r1, r0
    movs r0, #SETTING_PRESET_COLOR_THIS
    bl hxtra_setting_set
1:  pop {r3, pc}

tuning_read:                        @ -> r0 the colour in the tunings, below 0 with Custom Tuning off before, or 0; r1 then: 0 all are 0
    push {r4, lr}
    ldr r3, =STRINGS + VALUE
    ldr r0, [r3]
    mov r4, r0                      @ what the next one must be
    movs r1, #0                     @ every value's bits
    movs r2, #6
1:  ldr r12, [r3], #RECORD
    orr r1, r1, r12
    cmp r12, r4
    it ne
    movne r0, #0
    rsb r4, r4, #0
    subs r2, #1
    bne 1b
    add r2, r0, #MAX
    cmp r2, #2 * MAX
    it hi
    movhi r0, #0
    pop {r4, pc}

tuning_clear:                       @ (the colour in the tunings): all 0 again, and Custom Tuning as it was
    ldr r1, =CUSTOM
    cmp r0, #0
    ite gt
    movgt r0, #1
    movle r0, #0
    str r0, [r1, #VALUE]
    movs r0, #0                     @ and on into tuning_write

tuning_write:                       @ (v): v, -v, v, -v, v, -v
    ldr r3, =STRINGS
    movs r2, #6
    movs r1, #INT
1:  strb r1, [r3, #TYPE]
    str r0, [r3, #VALUE]
    adds r3, #RECORD
    rsb r0, r0, #0
    subs r2, #1
    bne 1b
    bx lr

preset_this:                        @ -> r0 This Preset: 0 None, 1 Red .. 10 White
    movs r0, #SETTING_PRESET_COLOR_THIS
    movs r1, #SETTING_PRESET_COLOR_THIS_MAX
    movs r2, #SETTING_PRESET_COLOR_THIS_DEFAULT
    b hxtra_setting_get

HXTRA_SETTING_GET
HXTRA_SETTING_SET
.ltorg
