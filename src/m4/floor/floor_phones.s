@ floor_phones.s - Phones Monitor's Dry and Input on the Helix Floor, for tools/patch_floor_phones.py: the setter of the I/O settings
@ (0x2814f448, for the unit's page, HX Edit and the saved settings at boot) sends each to the one DSP that has it, Phones Monitor
@ to DSP 1. The two feeds are on DSP 0, whose app has a parameter for them in slot PHONES_SLOT: it gets the value too.
@ Entered by a jump over the setter's send, with its registers: r4 the parameter context, r5 the ID, r6 and r3 {u8 type, u32 value},
@ r1 the app, r2 the slot. PHONES_MONITOR, PHONES_SLOT and SEND_BACK, the place behind the jump, are the build's.
.syntax unified
.thumb

.equ PARAM_SEND, 0x281167bd         @ (parameter context, app, slot, {u8 type, u32 value}), < 0 on error: queued for the app's DSP
.equ APP_OF, 0x28116711             @ (parameter context, DSP) -> its app

.text
.global ph_send
ph_send:
    mov r0, r4
    ldr r12, =PARAM_SEND
    blx r12
    cmp r5, #PHONES_MONITOR
    bne .Lback
    cmp r0, #0
    blt .Lback
    push {r0, r1}
    mov r0, r4
    movs r1, #0
    ldr r12, =APP_OF
    blx r12
    mov r1, r0
    mov r0, r4
    movs r2, #PHONES_SLOT
    mov r3, r6
    ldr r12, =PARAM_SEND
    blx r12
    pop {r0, r1}
.Lback:
    subs r4, r0, #0                 @ the setter's own, its flags read behind the jump
    ldr pc, =SEND_BACK
