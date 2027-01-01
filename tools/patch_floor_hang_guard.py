#!/usr/bin/env python3
"""patch_floor_hang_guard.py - Hang Guard on the Helix Floor (floor_overlay feature hang_guard; the HX Stomp's
tools/features/hang_guard.py): after a crash the unit restarts by itself, instead of answering nothing until it is switched off.

A fault of the M4, and each of the stock's asserts (cpsid i; bkpt #0; b ., 17 of them: a task's stack run over, no room for a task, a
lock given back twice), ends in the HardFault handler, which copies the registers and stays in a b . (0x28109d4c). Here the HardFault
vector and every vector the stock app leaves on a bkpt go to src/m4/floor/floor_hang_guard.s: the same core reset as the stock's own
restart (0x28114d88). The third crash in a row within 60 s of its boot stops the unit as stock does.

The task that carries out USB requests ("Requests", made at 0x280eb534) has 4 KB of stack, as on the HX Stomp, and a preset selected over
USB within a minute of the start can take more: on the unit it wrote below its stack and the scheduler's check stopped the M4
(2026-12-31). It gets STACK bytes behind the module.

The notify builder (0x280eb4c0) asks for a block (0x280e9724) for a message the pool may not have given: with every message waiting for
a host that does not read notify, the allocator read the pool through address 0, which faults. The allocator, which
only the builder calls, now answers no message as it answers no block (-1), and the event is kept for later.

The M4 writes each message to a DSP in two or more writes, and two tasks at once could mix theirs: the DSP then reads data as a command
and the M4 stops at an assert. The methods are the HX Stomp's (28, one table at 0x1000f1c8 for both DSPs' links), and so is the lock that
stock takes only around its batched sends, one for both links. The 26 that write go through hg_link_send, which holds it.

Not here: the HX Stomp's key queue. Its put, which stops the unit when the queue is full, has no counterpart (the Floor's
0x2808b668 calls the listeners itself, and none of its bkpts is outside an assert). docs/research/features/hang-guard.md.

M4 only: one module behind Entry 0's segment 0 (patch_floor_mirror.add_code) and the vectors. No setting; both bases.
Checked 2026-12-31: tests/test_floor_hang_guard.py (emulator, on the built image). Run on a unit from RAM beside NAM: restarts after a
crash, the stop at the third in a row, 4116 B of the larger stack used."""
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
from patch_floor_mirror import add_code, offset

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_hang_guard.s')

# Device block: Helix Floor 3.80.0, Entry 0
VECTORS, VECTORS_END = 0x10000008, 0x100000e4       # the RAM vector table from NMI (VTOR 0x10000000), as on the HX Stomp
HARDFAULT = 0x1000000c, 0x100001c1                  # its vector and the stock handler
BKPTS = 0x100001bd, 0x100001d3, 0x100001d7, 0x100001db      # bkpt #0; b . of the vectors the app does not use; MemManage, BusFault, UsageFault
STACK = 0x2000                                      # 8 KB, as on the HX Stomp
STACK_LIT = 0x280eb584                              # the literal of the Requests task's stack in its set-up (0x281c56d0)
STACK_MOV, STACK_TO = 0x280eb536, '4ff40052'        # there: mov.w r2, #0x1000 (its size), and it with #0x2000
SUM = 0x1000001c                                    # the word after them in the table, reserved: it makes the first eight add up to SUM_IS
SUM_IS = 0x1fffffff
CLOCK = 0x10086200                                  # the SysTick's count (the module's CLOCK)
NOTIFY_BLOCKS = 0x280e9724                          # the notify builder's block allocator (message, bytes), in place, up to its literal:
NOTIFY_STOCK, NOTIFY_TO = (                         # with no pool or, in the second, no message -> -1, else 0x280e9554(message, bytes, 0)
    '044b 1b68 5a1c 02d0 0022 fff711bf 1846 7047 00bf',
    '044b 1b68 5a1c 03d0 0022 08b1 fff710bf d043 7047')     # cbz r0 before the jump, both to mvns r0, r2 (r2 is 0); bx lr
LINK_TABLE, LINK_METHODS, LINK_NO_WRITE = 0x1000f1c8, 28, (14, 21)      # the DSP links' class; 14 reads a message and 21 holds the stream
STOCK = (                                           # what the module relies on, by its bytes
    (0x100001bc, '00befee7', "the unused vectors' bkpt"),
    (0x100001c0, '1ef0040f0cbfeff30880eff3098011f0dfba', 'the HardFault handler'),
    (0x100001d2, '00befee700befee700befee7', "the other faults' bkpts"),
    (0x28109d4c, 'fee7', "the HardFault handler's end"),
    (0x28114d92, '054b0122c3f80021fee7', 'the stock restart'),
    (0x28114da8, '00300540', "the stock restart's reset generator"),
    (0x1000003c, '21950810', 'the SysTick vector'),
    (0x10089526, '1f4c', "the SysTick's load of its count"),
    (0x10089538, '013145f1000521606560', "the SysTick's count"),
    (0x100895a4, '00620810', "the SysTick's count's address"),
    (0x280eb534, '13494ff480521823', "the Requests task's set-up"),
    (STACK_LIT, 'd0561c28', "the Requests task's stack"),
    (0x280eb4c0, '70b50c4682b015461e46224600230146', 'the notify builder'),
    (NOTIFY_BLOCKS, NOTIFY_STOCK.replace(' ', ''), 'the block allocator'),
    (0x1000cfd0, '206d1528', "the links' lock"),
    (0x10089148, '08b500f04df800b9', 'the lock of a mutex'),
    (0x10089168, '08b500f097f80020', 'the unlock of a mutex'),
    (LINK_TABLE, '11e60010ede50010cde5001049e8001085eb001095ea0010b1f0001069ef001035e900100deb0010c5ee0010a9e900101dea00105de70010'
                 '95e30010e9e60010c1e800100df00010d5e7001021ee001075e6001025e3001031e60010a5e50010fdeb0010f5ec001079ec001079ed0010',
     "the links' methods"),
)


def words(e0, va, n):
    at = offset(e0, va, 4 * n)
    return list(struct.unpack_from(f'<{n}I', e0, at))


def patch(l6ia_bytes, log=print):
    """The image with the restart in Entry 0."""
    e0 = kp.get_entry_swapped(l6ia_bytes, 0)
    for va, want, what in STOCK:
        at = offset(e0, va, len(want) // 2)
        got = bytes(e0[at:at + len(want) // 2]).hex()
        if got != want:
            raise SystemExit(f'patch_floor_hang_guard.py: {va:#x} ({what}) is not stock: {got}')
    if words(e0, HARDFAULT[0], 1) != [HARDFAULT[1]] or sum(words(e0, 0x10000000, 8)) & 0xffffffff != SUM_IS:
        raise SystemExit('patch_floor_hang_guard.py: the vector table is not stock')
    code, sym = m4asm.assemble_module(SRC)
    out, base = add_code(bytes(e0), bytes(code) + bytes(STACK + 4))     # 4 more: the module is word aligned, a stack 8
    e0 = bytearray(out)
    stack = base + len(code) + 7 & ~7
    struct.pack_into('<I', e0, offset(e0, STACK_LIT, 4), stack)
    at = offset(e0, STACK_MOV, 4)
    e0[at:at + 4] = bytes.fromhex(STACK_TO)
    to = bytes.fromhex(NOTIFY_TO)
    at = offset(e0, NOTIFY_BLOCKS, len(to))
    e0[at:at + len(to)] = to
    for k, i in enumerate(i for i in range(LINK_METHODS) if i not in LINK_NO_WRITE):
        struct.pack_into('<I', e0, offset(e0, LINK_TABLE + 4 * i, 4), base + sym['hg_links'] + 12 * k | 1)
    n = 0
    for va in range(VECTORS, VECTORS_END, 4):
        if words(e0, va, 1)[0] in (HARDFAULT[1], *BKPTS):
            struct.pack_into('<I', e0, offset(e0, va, 4), base + sym['hg_restart'] | 1)
            n += 1
    struct.pack_into('<I', e0, offset(e0, SUM, 4), SUM_IS - sum(words(e0, 0x10000000, 7)) & 0xffffffff)
    log(f'[+] Helix Floor: a crash restarts the unit, the third in a row stops it, {len(code)} B of M4 code at {base:#x}, {n} vectors; '
        f'the USB requests\' task has {STACK} B of stack at {stack:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
