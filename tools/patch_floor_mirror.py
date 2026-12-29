#!/usr/bin/env python3
"""patch_floor_mirror.py - the Helix Floor's screen on a computer, remote input and live poke (floor_overlay feature
screen_mirror; a development aid: nothing changes on the unit's screen or sound until a command comes).

HX Edit's editor service gets three more commands, on numbers stock leaves free (src/m4/floor/floor_mirror.s, from HX
Unbound Floor, GPL-3.0, the same code byte for byte):
  0x52  the LCD rows that changed since the last reply
  0x51  a key press or knob turn, posted to the UI as the front panel would
  0x50  the live poke: writes RAM and calls code there, gone at the next start. With it, M4 code can be tried on the
        unit without a flash (a flash with the start after it takes about 35 minutes)
The code goes behind Entry 0's segment 0 (add_code, also every other feature's; on the Unbound base into HOLE); the editor's command registrations, called once at boot, get an
8-byte jump to fm_regall, which runs them and then registers the three.

Host tools: Unbound's helix-floor/floor/auto (floor_mirror.py, floor_input.py, floor_poke.py, floor_peek.py), with
HX_LIVE_JSON set to the <out>.live.json floor_overlay writes beside the image: the poke's bulk write needs fm_ptr's address.
HX Edit must be closed. A bad write can freeze the unit until a power cycle.

Only for the stock base: the Unbound base has the same module already (NAM_SCREEN_MIRROR=1), so the check of the
registrations' stock bytes refuses it.
Checked 2026-12-13: tests/test_floor_mirror.py (emulator, on the built image). Not yet run on a unit on the stock base."""
import os
import struct
import tempfile

import kit_patch_amp as kp
import l6ia
import m4asm
import partition_guard

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_mirror.s')

# Device block: Helix Floor 3.80.0, Entry 0
SEG0, CAVE_END = 0x10000000, 0x1001ff84     # local SRAM; the end is as far as code booted on a unit (floor_overlay.BASES)
# The Unbound base's segment 0 carries zeros here, between its patch and its next module: 0x10011870 is the end of the stock
# segment 0, and its Table 1 and 2, there until NAM_TABLES_SDRAM moved them, ran on a unit up to 0x1001f1b4 (the
# base pinned before), as HXtra's modules do on the stock base from 0x10011870 on: the M4 keeps no data of its own there
HOLE = 0x100119a4, 0x1001f1b4
REGALL = 0x280ee594                         # the editor's command registrations: the jump's site (4-byte aligned)
# The firmware functions floor_mirror.s calls, by their first bytes (Unbound's screen_mirror.py STOCK)
STOCK = (
    (0x280ee594, '08b501f0c7ff01f003fe', "the editor's command registrations (push {r3, lr}; both replayed calls)"),
    (0x280ee59e, '01f013fe', 'where they go on after the jump'),
    (0x280f0528, '034b044a', "the registrations' first call"),
    (0x280f01a4, '10b584b0', "the registrations' second call"),
    (0x280ee19c, '7b280dd8', "the editor's command table setter (cmp r0, #0x7b; bhi)"),
    (0x280f77fc, '00207047', 'the no-parameter check'),
    (0x280ed570, '022807d0054ba3f1', 'the reply writer getter'),
    (0x280ed594, '022807d0054ba3f1', 'the reply prefix length getter'),
    (0x280ed5b8, '022807d0054ba3f1', 'the reply prefix getter'),
    (0x280ed5dc, '02280c4b4ff0', 'the reply prefix reset'),
    (0x280ed620, '70b582b08323', "the reply map's head"),
    (0x10089148, '08b500f04df800b9', 'the stream lock'),
    (0x10089168, '08b500f097f80020', 'the stream unlock'),
    (0x10009bcc, '0120fff77fbf', 'the microsecond clock'),
    (0x1008971c, '09300928', 'the task sleep'),
    (0x2808b668, 'f8b505461148124e', "the UI's event post"),
)


def offset(e0, va, n):
    """The file offset of va..va + n in Entry 0."""
    for p, ln, dst in partition_guard._segments(e0):
        if dst <= va and va + n <= dst + ln:
            return p + va - dst
    raise SystemExit(f'patch_floor_mirror.py: {va:#x} is in no segment of Entry 0')


def hole(e0):
    """(HOLE's start, the end of its free part) in an Entry 0 whose segment 0 runs past it (the Unbound base's), else None.
    Modules fill it from the top down, so its free part is the zeros up to the lowest one's first word. The stock base's
    segment 0 ends at or before HOLE's end: add_code appends no further."""
    n, dst, _ = struct.unpack_from('<3I', e0, 0x34)
    lo, hi = HOLE
    if dst != SEG0 or dst + n <= hi:
        return None
    at = offset(e0, lo, hi - lo)
    room = e0[at:at + hi - lo]
    return lo, lo + (len(room) - len(room.lstrip(b'\0')) & ~3)


def add_code(e0, code):
    """(Entry 0 with code added to segment 0, word aligned, its address). Unbound base: under the last module in HOLE, no
    byte moves. Stock base: appended, segment 0 grows and the later ones move in the file."""
    hdr = struct.unpack_from('<3I', e0, 0x34)
    n, dst, nxt = hdr
    if dst != SEG0 or nxt != 0x34 + 12 + n:
        raise SystemExit(f'patch_floor_mirror.py: segment 0 at {dst:#x}, {n:#x} bytes: not the Helix Floor\'s')
    free = hole(e0)
    if free:
        if not any(code[:4]):
            raise SystemExit('patch_floor_mirror.py: a module in the hole must not start with a zero word (hole() finds it by it)')
        va = free[1] - (len(code) + 3 & ~3)
        if va < free[0]:
            raise SystemExit(f'patch_floor_mirror.py: {len(code)} B under {free[1]:#x} run past {free[0]:#x}')
        at = offset(e0, va, len(code))
        return bytes(e0[:at]) + bytes(code) + bytes(e0[at + len(code):]), va
    add = bytes(-n & 3) + code + bytes(-len(code) & 3)
    va = dst + n + (-n & 3)
    if va + len(code) > HOLE[1]:    # not up to CAVE_END: past the hole's end hole() would take the segment for Unbound's
        raise SystemExit(f'patch_floor_mirror.py: {len(code)} B at {va:#x} run past {HOLE[1]:#x}')
    out = bytearray(e0[:nxt]) + add + e0[nxt:]
    struct.pack_into('<3I', out, 0x34, n + len(add), dst, nxt + len(add))
    at = nxt
    for _ in range(struct.unpack_from('<I', e0, 16)[0] - 1):
        ln, d, following = struct.unpack_from('<3I', e0, at)
        struct.pack_into('<3I', out, at + len(add), ln, d, following + len(add))
        at = following
    struct.pack_into('<I', out, 4, len(out))
    return bytes(out), va


def assemble(src, head):
    """m4asm.assemble_module of src with head's lines before its own."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, os.path.basename(src))
        with open(path, 'w') as f:
            f.write(head + open(src).read())
        return m4asm.assemble_module(path)


ADDRESS = 0x5eedc0df                # stands for an address while a module is assembled: no source here has this word


def assemble_at(src, name, address):
    """assemble() with name (.equ) = address, a word the module loads once with ldr =name. The module is assembled with ADDRESS
    and the word set after, so its code is the same text for every image (the setup page has no clang: tools/floor_cache.py)."""
    code, sym = assemble(src, f'.equ {name}, {ADDRESS:#x}\n')
    code, word = bytearray(code), struct.pack('<I', ADDRESS)
    at = code.find(word)
    if at < 0 or at & 3 or code.count(word) != 1:
        raise SystemExit(f'patch_floor_mirror.py: {os.path.basename(src)} does not hold {name} once, as a word of its own')
    code[at:at + 4] = struct.pack('<I', address)
    return bytes(code), sym


def jump(target):
    """ldr.w pc, [pc]; .word target | 1 (at a 4-byte aligned address)"""
    return bytes.fromhex('5ff800f0') + struct.pack('<I', target | 1)


def patch(l6ia_bytes, log=print):
    """(the image with the module in Entry 0, {'mirror': its address, 'fm_ptr': the poke pointer's}). Entry 1, the second
    copy of the main program, stays as it is, as with every feature here."""
    e0 = kp.get_entry_swapped(l6ia_bytes, 0)
    for va, want, what in STOCK:
        n = len(want) // 2
        at = offset(e0, va, n)
        if e0[at:at + n].hex() != want:
            raise SystemExit(f'patch_floor_mirror.py: {va:#x} ({what}) is not stock: {e0[at:at + n].hex()}'
                             + (' (the Unbound base has this module already)' if va == REGALL else ''))
    code, sym = m4asm.assemble_module(SRC)
    e0, va = add_code(e0, code)
    e0 = bytearray(e0)
    at = offset(e0, REGALL, 8)
    e0[at:at + 8] = jump(va + sym['fm_regall'])
    log(f'[+] Helix Floor: screen mirror, input and live poke, {len(code)} B at {va:#x}; {REGALL:#x} jumps there')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0], {'mirror': va, 'fm_ptr': va + sym['fm_ptr']}
