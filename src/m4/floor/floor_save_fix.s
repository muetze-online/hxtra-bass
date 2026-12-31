@ floor_save_fix.s - Helix Floor: a save no longer writes a preset that is one byte short, for tools/patch_floor_save_fix.py; the
@ HX Stomp's src/m4/save_fix.s at the Floor's addresses. Before a save stores a preset the stock code copies the live value of each
@ of the current snapshot's controllers into its record, through a read that can fail without writing its result; the record then
@ takes what the stack held, and a type the value writer does not know is written as nothing. Each of the two reads is called
@ through one of these, which sets its result to nil first; a failed read leaves that. Both go on into the read with its arguments
@ and its return address as they came.
.syntax unified
.thumb

.equ READ_VALUE, 0x2813aab9         @ (model, block, param, &out {u8 type, u32}): a block parameter's live value
.equ READ_SETTING, 0x28150829       @ (id, &value {u8 type, pad, u32}): a setting's value

.global sf_value, sf_setting
.balign 4
.thumb_func
sf_value:                           @ out is the caller's sp + 0x20
    mov.w r12, #0
    str.w r12, [r3]
    strb.w r12, [r3, #4]
    ldr pc, =READ_VALUE

.balign 4
.thumb_func
sf_setting:                         @ value is the caller's sp + 0x38
    mov.w r12, #0
    str.w r12, [r1]
    str.w r12, [r1, #4]
    ldr pc, =READ_SETTING
.ltorg
