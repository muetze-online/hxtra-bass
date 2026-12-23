@ floor_virtual.s - virtual Global Settings on the Helix Floor, for tools/patch_floor_virtual.py (the HX Stomp's
@ src/m4/virtual_settings.s): settings with IDs no stock table holds, each a few bits of the record of a container, a setting the
@ stock saves and never uses. The firmware's own accessors serve them, so the menu's pages, knobs and texts, the value over USB
@ and any feature that asks for a setting work as with a stock one:
@   vs_get, vs_get2  (ID, {u8 type, u32 value}): the value, twice in the stock (2: the setter's and the knob's own)
@   vs_limits  (ID, 40-byte record): type, value, lowest, highest, default
@   vs_class   (ID, u8): 0, as the main store's
@   vs_label, vs_short  (ID, to, size): the long and the short label, one here
@   vs_set     (ctx, ID, {type, value}, source): the bits, past the highest the highest; saved with the container's record
@   vs_turn    (ID, clicks, source) -> 1 changed: the knob; vs_click (ctx, ID, source): its press, the default
@ The bits hold the value XOR the setting's default, over the record XOR the stock's default of the container: a record never
@ written, or reset, reads as every setting's default. Bits past the highest (a build with more choices wrote them) read as the default.
@ A change is told to the listeners as one of the container, a setting they know. That is done after the store's mutex is
@ released, as the stock does: they paint, and a paint holds the display's lock while it waits for the store's.
@ Each enters through an 8-byte jump over a firmware function's first instructions, which are replayed here; vs_set, vs_turn and
@ vs_click go on to the feature that had the place before (vs_*_else: the build writes them).
@ The build appends the table at vs_table: u32 count, then per setting 40 bytes: u8 ID, u8 container, u8 first bit, u8 bits,
@ u16 highest, u16 default, u32 the container's stock default, 28 bytes of label.
.syntax unified
.thumb

.equ FIRST, 0xcc
.equ COUNT, 0xfa - FIRST
.equ STORE, 0x284e80ac              @ the main store: 40 bytes a setting, {u8 type, u32 value} at +8
.equ RECORD, 40
.equ STORE_MUTEX, 0x284e8098
.equ UNSAVED, 0x284e80a5            @ 1: the main store is to be saved
.equ MUTEX_LOCK, 0x281567e1
.equ MUTEX_UNLOCK, 0x281569f9
.equ MEMCPY, 0x281564a5
.equ NOTIFY, 0x2813b361             @ (0, ID, {type, value}): the setter's word to its listeners
.equ CTX, 0x28125f99
.equ STEP, 0x28122a49               @ (ctx, limits, {type, value}, clicks, out, 0, source): a knob's next value
.equ SETTER, 0x2814f449
.equ GET_ERR_LIT, 0x281508f8        @ the literal of the instruction the jump covers
.equ GET2_LIT, 0x2814f364
.equ INT, 2
.equ UI, 1
.equ E_ID, 0
.equ E_CONTAINER, 1
.equ E_BIT, 2
.equ E_BITS, 3
.equ E_MAX, 4
.equ E_DEFAULT, 6
.equ E_STOCK, 8
.equ E_LABEL, 12
.equ E_SIZE, 40
.equ LABEL_SIZE, 28

.macro GO address                   @ on in the stock code, with every register but r12 and the flags as they are
    ldr r12, =\address
    bx r12
.endm

.macro ENTER else                   @ r12 -> the ID's entry, r4 and lr saved; not ours: as it came, at else
    push {r4, lr}
    bl find
    beq \else
    mov r4, r12
.endm

.thumb_func
.global vs_get
vs_get:
    ENTER 1f
get_ours:
    push {r1, r2}
    bl value
    pop {r1, r2}
    movs r3, #INT
    strb r3, [r1]
    str r0, [r1, #4]
    movs r0, #0
    pop {r4, pc}
1:  pop {r4, lr}
    cmp.w r0, #0x17e
    bhs 2f
    GO 0x2815083d
2:  ldr r1, =GET_ERR_LIT
    ldr r1, [r1]
    GO 0x28150831

.thumb_func
.global vs_get2
vs_get2:
    ENTER 1f
    b get_ours
1:  pop {r4, lr}
    push {r3, r4, r5, lr}
    mov r4, r0
    ldr r0, =GET2_LIT
    ldr r0, [r0]
    mov r5, r1
    GO 0x2814f2b1

.thumb_func
.global vs_limits
vs_limits:
    ENTER 1f
    bl limits
    movs r0, #0
    pop {r4, pc}
1:  pop {r4, lr}
    cmp r0, #0xcb
    push {r4, lr}
    mov r4, r1
    bls 2f
    GO 0x28150bf1
2:  GO 0x28150c37

.thumb_func
.global vs_class
vs_class:
    ENTER 1f
    movs r0, #0
    strb r0, [r1]
    pop {r4, pc}
1:  pop {r4, lr}
    cmp r0, #0xcb
    bls 2f
    subs r0, #0xfa
    cmp r0, #0x83
    GO 0x28150bb5
2:  GO 0x28150bcd

.thumb_func
.global vs_label
vs_label:
    ENTER 1f
label_ours:
    mov r0, r1
    add.w r1, r4, #E_LABEL
    cmp r2, #LABEL_SIZE
    it hi
    movhi r2, #LABEL_SIZE
    ldr r3, =MEMCPY
    blx r3
    movs r0, #0
    pop {r4, pc}
1:  pop {r4, lr}
    push {r4, r5, r6, lr}
    sub.w r3, r0, #0xbe
    mov r5, r1
    GO 0x28094029

.thumb_func
.global vs_short
vs_short:
    ENTER 1f
    b label_ours
1:  pop {r4, lr}
    push {r4, r5, r6, lr}
    sub.w r3, r0, #0xbe
    mov r5, r1
    GO 0x280940ed

.thumb_func
.global vs_turn
vs_turn:
    ENTER 1f
    push {r1, r2, r5, r6}
    sub sp, #72                     @ STEP's stack arguments at sp, the value at 16, the new one at 24, the limits at 32
    add r1, sp, #32
    bl limits
    ldr r5, [sp, #32 + 0xc]
    movs r6, #INT
    strd r6, r5, [sp, #16]
    strd r6, r5, [sp, #24]
    ldr r3, =CTX
    blx r3
    add r1, sp, #24
    movs r2, #0
    strd r1, r2, [sp]
    ldr r3, [sp, #72 + 4]
    str r3, [sp, #8]
    add r1, sp, #32
    add r2, sp, #16
    ldr r3, [sp, #72]
    ldr r6, =STEP
    blx r6
    mov r1, r0
    movs r0, #0
    cmp r1, #0
    blt 3f
    ldr r1, [sp, #28]
    cmp r1, r5
    beq 3f
    ldr r3, =CTX
    blx r3
    ldrb r1, [r4, #E_ID]
    add r2, sp, #24
    movs r3, #UI
    ldr r6, =SETTER
    blx r6
    movs r0, #1
3:  add sp, #72 + 8
    pop {r5, r6}
    pop {r4, pc}
1:  pop {r4, lr}
    ldr r12, vs_turn_else
    cmp.w r12, #0
    it ne
    bxne r12
    push.w {r4-r8, lr}
    sub sp, #0x58
    mov r6, r1
    add r1, sp, #0x30
    GO 0x28150cb9

.thumb_func
.global vs_click
vs_click:
    push {r0, lr}
    mov r0, r1
    bl find
    pop {r0, lr}
    beq 1f
    push {r4, lr}
    sub sp, #8
    mov r3, r2
    ldrh r4, [r12, #E_DEFAULT]
    movs r2, #INT
    strd r2, r4, [sp]
    mov r2, sp
    ldr r12, =SETTER
    blx r12
    add sp, #8
    pop {r4, pc}
1:  ldr r12, vs_click_else
    cmp.w r12, #0
    it ne
    bxne r12
    push {r4, lr}
    cmp r1, #0x88
    sub sp, #8
    mov r3, r2
    GO 0x28150939

.thumb_func
.global vs_set
vs_set:
    push {r0, lr}
    mov r0, r1
    bl find
    pop {r0, lr}
    bne set_ours
    ldr r12, vs_set_else
    cmp.w r12, #0
    it ne
    bxne r12
    push.w {r4-r11, lr}
    mov r5, r1
    sub sp, #0x34
    GO 0x2814f451

set_ours:                           @ r2 {type, value}, r12 the entry
    push {r4, r5, r6, r7, lr}
    sub sp, #12
    mov r4, r12
    ldrb r0, [r2]
    subs r0, #1
    cmp r0, #INT - 1
    bhi set_bad                     @ a float or a string, for a list of choices
    ldr r5, [r2, #4]
    ldrh r0, [r4, #E_MAX]
    cmp r5, r0
    it hi
    movhi r5, r0
    ldrh r0, [r4, #E_DEFAULT]
    eors r5, r0
    ldr r0, =STORE_MUTEX
    ldr r3, =MUTEX_LOCK
    blx r3
    bl record
    mov r6, r0
    ldr r7, [r6, #12]
    ldr r0, [r4, #E_STOCK]
    eor r1, r7, r0
    ldrb r2, [r4, #E_BIT]
    bl mask
    lsls r5, r2
    lsls r3, r2
    bics r1, r3
    orrs r1, r5
    eors r1, r0
    cmp r1, r7
    beq set_same
    str r1, [r6, #12]
    movs r0, #INT
    strb r0, [r6, #8]
    strd r0, r1, [sp]
    ldr r2, =UNSAVED
    movs r0, #1
    strb r0, [r2]
    bl unlock
    movs r0, #0
    ldrb r1, [r4, #E_CONTAINER]
    mov r2, sp
    ldr r3, =NOTIFY
    blx r3
    b set_done
set_same:
    bl unlock
    movs r0, #0
set_done:
    add sp, #12
    pop {r4, r5, r6, r7, pc}
set_bad:
    mvn r0, #2                      @ the stock's own error for it
    b set_done

unlock:
    ldr r0, =STORE_MUTEX
    ldr r3, =MUTEX_UNLOCK
    bx r3

find:                               @ r0 an ID -> r12 its entry, Z clear; or Z set. No other register
    sub.w r12, r0, #FIRST
    cmp.w r12, #COUNT
    bhs 3f
    push {r3, r4}
    adr.w r12, table
    ldr r3, [r12], #4
1:  cbz r3, 2f
    ldrb r4, [r12, #E_ID]
    cmp r4, r0
    beq 4f
    add.w r12, r12, #E_SIZE
    subs r3, #1
    b 1b
2:  pop {r3, r4}
3:  mov.w r12, #0
    cmp.w r12, #0
    bx lr
4:  pop {r3, r4}
    cmp.w r12, #0
    bx lr

record:                             @ r4 an entry -> r0 its container's record
    ldrb r0, [r4, #E_CONTAINER]
    movs r1, #RECORD
    muls r0, r1
    ldr r1, =STORE
    add r0, r1
    bx lr

mask:                               @ r4 an entry -> r3 its bits, at bit 0
    push {r2}
    ldrb r2, [r4, #E_BITS]
    movs r3, #1
    lsls r3, r2                     @ 32: 0
    subs r3, #1
    pop {r2}
    bx lr

value:                              @ r4 an entry -> r0 its value; r1-r3 used
    push {lr}
    bl record
    ldr r0, [r0, #12]               @ one word: no lock
    ldr r1, [r4, #E_STOCK]
    eors r0, r1
    ldrb r1, [r4, #E_BIT]
    lsrs r0, r1
    bl mask
    ands r0, r3
    ldrh r1, [r4, #E_DEFAULT]
    eors r0, r1
    ldrh r2, [r4, #E_MAX]
    cmp r0, r2
    it hi
    movhi r0, r1
    pop {pc}

limits:                             @ r4 an entry, r1 -> the record of 40 bytes, as the main store's
    push {r5, lr}
    mov r5, r1
    bl value
    ldrb r2, [r4, #E_ID]
    movs r1, #0
    strd r1, r2, [r5]
    movs r3, #INT
    strd r3, r0, [r5, #8]
    strd r3, r1, [r5, #0x10]
    ldrh r2, [r4, #E_MAX]
    strd r3, r2, [r5, #0x18]
    ldrh r2, [r4, #E_DEFAULT]
    strd r3, r2, [r5, #0x20]
    pop {r5, pc}

    .ltorg
    .balign 4
vs_set_else:                        @ the build: where another feature had the place (| 1), or 0: the stock code
    .word 0
vs_turn_else:
    .word 0
vs_click_else:
    .word 0
vs_table:                           @ the build appends the table here
table:
