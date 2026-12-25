@ unbound_info.s: editor command 0x4f ("which firmware am I") for HX Edit Unbound (env NAM_UNBOUND_INFO=1, unbound_info.py).
@
@ The reply's result is a MessagePack map the build writes after this code (ui_len, then the bytes): the NAM blocks' preset
@ ids and DSP costs, the optional features and a format number, so the editor can offer the blocks this image has and
@ declare their real loads. It is also HX Edit Unbound's identify query: before the reply begins, the manifest's 8 sectors
@ (auto/floor_manifest.py, at MFSEC) are read into MFBUF with the firmware's own eMMC read (as Focus View's, under the card's
@ mutex), and go out after the table as the value of its last key, "mf" (the table ends with the key and a bin 16 head of
@ 4096 bytes). Whatever the sectors hold goes out as it is: the PC checks the magic, the length and the CRC (a failed read
@ sends what the buffer held). Nothing on the unit changes.
@
@ ui_regall replaces the first 8 bytes of the editor's command registrations (0x280ee594, by a trampoline). It calls
@ ui_impl (the screen mirror's fm_regall when the mirror is built in, which runs the registrations and registers its own
@ commands; else ui_stock, which runs the registrations the same way), then registers CMD. So the mirror needs no change
@ and only one trampoline sits at 0x280ee594.
@
@ UI_MORE = 1 (the FN6c variant, m4/unbound_info_fn6c.bin; unbound_info.py assembles it with `.equ UI_MORE, 1` in front):
@ after CMD, ui_regall calls ui_more when the build set it (FN6c: the store's nc_register, command 0x13), and the reply's
@ table is read through ui_tabp (the build puts it elsewhere, so the module keeps the size of the image it replaces).
@ UI_MORE = 0 assembles to m4/unbound_info.bin, byte for byte.
.syntax unified
.thumb

.ifndef UI_MORE
.equ UI_MORE, 0
.endif

.equ LIMITS_AT, 0x2814ea2c         @ the settings module's trampoline (settings.py): ldr.w pc, [pc], fs_limits | 1
.equ LDR_PC, 0xf000f85f
.equ SETS, 0x53544553               @ its descriptor's first word, 12 bytes before fs_limits
.equ CMD, 0x4f                   @ not 0x53: that is a stock command, registered after ours at boot
.equ SERVICE, 6
.equ REGISTER, 0x280ee19d           @ (command, {handler, check, 0}): the editor's command table
.equ NO_PARAMS, 0x280f77fd          @ the check of commands without parameters (movs r0, #0; bx lr)
.equ REGALL_A, 0x280f0529           @ the registrations' first two calls, which the trampoline covers
.equ REGALL_B, 0x280f01a5
.equ REGALL_REST, 0x280ee59f        @ where the registrations go on
.equ WRITER, 0x280ed571             @ (service) -> {context, write(context, bytes, n)}
.equ PREFIX_LEN, 0x280ed595         @ (service) -> the word counting the prefix bytes
.equ PREFIX, 0x280ed5b9             @ (service) -> the prefix bytes
.equ PREFIX_RESET, 0x280ed5dd       @ (service): empties it
.equ REPLY_HEAD, 0x280ed621         @ (writer, seq, status): the reply map's head
.equ LOCK, 0x10089149               @ (stream - 8)
.equ UNLOCK, 0x10089169
.equ READ, 0x1000504d               @ (buffer, sector, count) -> < 0 on error: the firmware's eMMC read (as m4/focus_emmc.s)
.equ MFBUF, 0x29904000              @ free SDRAM between Focus View's scene table (0x29902000, 1 KB) and its picture cache
.equ MFSEC, 0x45fff0                @ the manifest: 8 sectors (4096 bytes) just below the scene table (0x45fffe)
.equ MFSIZE, 4096

ui_regall:                          @ the registrations (entered by the trampoline at REGALL), then CMD
    push {r4, lr}
    ldr r3, ui_impl
    blx r3
    bl ui_register
.if UI_MORE
    ldr r3, ui_more                 @ FN6c: one more registration, when the build set the word
    cbz r3, 1f
    blx r3
1:
.endif
    movs r0, #0
    pop {r4, pc}

ui_stock:                           @ the stock registrations as a function (fm_regall's frame trick, without its commands)
    push {r3, lr}                   @ the caller's frame, popped by ui_stock_after
    adr r4, ui_stock_after          @ (r4 is free: ui_regall saved it)
    adds r4, #1
    push {r3, r4}                   @ REGALL's own frame: its pop {r3, pc} comes back to ui_stock_after
    ldr r3, =REGALL_A
    blx r3
    ldr r3, =REGALL_B
    blx r3
    ldr r3, =REGALL_REST
    bx r3
.balign 4
ui_stock_after:
    movs r0, #0
    pop {r3, pc}

ui_register:
    push {r4, lr}
    sub sp, #16
    adr r0, ui_cmd
    adds r0, #1
    ldr r1, =NO_PARAMS
    movs r2, #0
    str r0, [sp, #4]
    str r1, [sp, #8]
    str r2, [sp, #12]
    movs r0, #CMD
    add r1, sp, #4
    ldr r3, =REGISTER
    blx r3
    add sp, #16
    pop {r4, pc}

ui_cmd:                             @ r0 the editor's stream, r1 the request -> r0 the stream's result
.ifdef UI_SET                       @ (a build with the settings module: the reply ends with its table, "set")
    push {r4-r10, lr}               @ reply {0x66: seq, 0x67: 0, 0x68: <the table's map>}, as the mirror's fm_input
    sub sp, #16
.else
    push {r4-r7, r10, lr}
    sub sp, #16
.endif
    mov r10, r0
    ldrh r4, [r1, #0xc]
.ifdef UI_SET
    bl ui_find                      @ r8 / r9 the settings' blob ("set" and its value) and its length (uses r0..r3)
.endif
    ldr r0, =MFBUF                  @ the manifest's sectors, before the reply begins
    ldr r1, =MFSEC
    movs r2, #(MFSIZE / 512)
    ldr r3, =READ
    blx r3
    movs r0, #SERVICE
    ldr r3, =WRITER
    blx r3
    mov r5, r0
    movs r0, #SERVICE
    ldr r3, =PREFIX_LEN
    blx r3
    mov r6, r0
    movs r0, #SERVICE
    ldr r3, =PREFIX
    blx r3
    mov r7, r0
    movs r0, #SERVICE
    ldr r3, =PREFIX_RESET
    blx r3
    mov r0, r5
    mov r1, r4
    movs r2, #0
    ldr r3, =REPLY_HEAD
    blx r3
    sub r0, r10, #8
    ldr r3, =LOCK
    blx r3
    movs r0, #0
    strh r0, [sp, #8]
    movs r0, #SERVICE
    strh r0, [sp, #10]
    ldr r0, [r6]
    ldr r1, ui_len
    add r0, r1
    add.w r0, r0, #MFSIZE
.ifdef UI_SET
    add r0, r9
.endif
    str r0, [sp, #12]               @ the message's length: the prefix (the map's head), the table, the manifest, "set"
    add r1, sp, #8
    movs r2, #8
    bl ui_write
    mov r1, r7
    ldr r2, [r6]
    bl ui_write
.if UI_MORE
    ldr r1, ui_tabp                 @ FN6c: the table where the build put it
.else
    adr r1, ui_table
.endif
    ldr r2, ui_len
    bl ui_write
    ldr r1, =MFBUF
    mov.w r2, #MFSIZE
    bl ui_write
.ifdef UI_SET
    mov r1, r8
    mov r2, r9
    bl ui_write
.endif
    mov r0, r10
    movs r1, #0
    ldr r3, [r10]
    ldr r3, [r3, #0xc]
    blx r3                          @ the message is complete
    mov r4, r0
    sub r0, r10, #8
    ldr r3, =UNLOCK
    blx r3
    mov r0, r4
    add sp, #16
.ifdef UI_SET
    pop {r4-r10, pc}

ui_find:                            @ -> r8 the settings module's blob for the editor, r9 its length (nil without one)
    ldr r3, =LIMITS_AT
    ldr r2, [r3]
    ldr r1, =LDR_PC
    cmp r2, r1
    bne 1f
    ldr r3, [r3, #4]                @ fs_limits | 1, right after the module's descriptor
    bic r3, r3, #1
    subs r3, #12
    ldr r2, [r3]
    ldr r1, =SETS
    cmp r2, r1
    bne 1f
    ldr r8, [r3, #4]
    add r8, r3
    ldr r9, [r3, #8]
    bx lr
1:  adr r8, ui_nil
    mov r9, #5
    bx lr
ui_nil:
    .byte 0xa3, 0x73, 0x65, 0x74, 0xc0  @ "set": nil
    .balign 2
.else
    pop {r4-r7, r10, pc}
.endif

ui_write:                           @ r1 bytes, r2 how many: to the stream r10
    mov r0, r10
    ldr r3, [r10]
    ldr r3, [r3, #4]
    bx r3

.ltorg
.balign 4
ui_impl:                            @ the build writes the mirror's fm_regall | 1 here, else ui_stock | 1 (its address)
    .word 0
ui_len:                             @ the table's length, then the table (written by the build)
    .word 0
.if UI_MORE
ui_more:                            @ FN6c: a function (| 1) ui_regall calls after CMD's registration; 0 = none
    .word 0
ui_tabp:                            @ FN6c: the table's address
    .word 0
.endif
ui_table:
