@ hxedit_snapshots_librarian.s - stand-ins for the librarian's read preset and write preset, for tests/test_hxedit_snapshot_files.py:
@ the shape of stock's, with the calls src/m4/hxedit_snapshots.s takes over going to its handlers, which lib.inc names. The state is
@ stock's block: 1 for a read or 2 for a write at its start, the file's handle at +0xc, its length at +0x60, the bytes passed at
@ +0x64 and the sender's 0x200 bytes at +0x68.
@ get (stream, request): the file's length, then its bytes 0x200 at most at a time, each read handed to SEND (bytes, n); all in one
@ call, as stock's. put (stream with total at +0x20, bytes, n): one request's bytes of a file of total, which the first request gives; CLOSE after the
@ last, ABORT (result) after a write that fails.
@ tests/test_hxedit_snapshots_stock.py runs stock's own write preset with the module: a file's length from its first request, the
@ error and the abort after a write that is refused. Not held against stock there: read preset's sender, and the words to HX Edit that
@ a write is done. Those two ran on an HX Stomp only (2026-12-29 and 2026-12-30: exports, imports, setlists and backups with the copy).
.syntax unified
.thumb
.include "lib.inc"                  @ SF_LENGTH, SF_READ, SF_WRITE, SEND, CLOSE, ABORT
.equ LIB, 0x28458018
.equ HANDLE, LIB + 0xc
.equ TOTAL, 0x60
.equ DONE, 0x64
.equ CHUNK, 0x68

.thumb_func
.global get
get:
    push {r4, r5, r6, lr}
    ldr r5, [r0, #0x18]             @ the command the handler runs for, kept for the test
    str r5, [r0, #0x1c]
    ldr r4, =LIB
    movs r0, #1
    strb r0, [r4]
    ldr r0, =HANDLE
    ldr r3, =SF_LENGTH
    blx r3
    str r0, [r4, #TOTAL]
    movs r0, #0
    str r0, [r4, #DONE]
get_more:
    ldr r2, [r4, #TOTAL]
    ldr r0, [r4, #DONE]
    cmp r0, r2
    bhs get_done
    cmp.w r2, #0x200
    it hs
    movhs.w r2, #0x200
    ldr r0, =HANDLE
    add.w r1, r4, #CHUNK
    ldr r3, =SF_READ
    blx r3
    subs r5, r0, #0
    ble get_done
    add.w r0, r4, #CHUNK
    mov r1, r5
    ldr r3, =SEND
    blx r3
    ldr r0, [r4, #DONE]
    add r0, r5
    str r0, [r4, #DONE]
    b get_more
get_done:
    movs r0, #0
    strb r0, [r4]
    pop {r4, r5, r6, pc}

.thumb_func
.global put
put:
    push {r4, r5, r6, lr}
    ldr r4, =LIB
    ldr r5, [r0, #0x18]
    str r5, [r0, #0x1c]
    ldr r3, [r0, #0x20]             @ the file's length, which stock has from the request
    mov r5, r1
    mov r6, r2
    ldrb r0, [r4]
    cbnz r0, put_write
    movs r0, #2
    strb r0, [r4]
    str r3, [r4, #TOTAL]
    movs r0, #0
    str r0, [r4, #DONE]
put_write:
    ldr r0, [r4, #TOTAL]
    ldr r1, [r4, #DONE]
    subs r0, r0, r1
    cmp r6, r0
    it hi
    movhi r6, r0
    ldr r0, =HANDLE
    mov r1, r5
    mov r2, r6
    ldr r3, =SF_WRITE
    blx r3
    cmp r0, #0
    blt put_abort
    ldr r1, [r4, #DONE]
    add r1, r6
    str r1, [r4, #DONE]
    ldr r0, [r4, #TOTAL]
    cmp r1, r0
    blo put_more
    movs r0, #0
    strb r0, [r4]
    ldr r3, =CLOSE
    blx r3
put_more:
    movs r0, #0
    pop {r4, r5, r6, pc}
put_abort:
    mov r5, r0
    movs r1, #0
    strb r1, [r4]
    ldr r3, =ABORT
    blx r3
    mov r0, r5
    pop {r4, r5, r6, pc}
