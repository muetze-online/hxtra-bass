#!/usr/bin/env python3
"""patch_floor_tuner.py - Tuner Activation and Lock Tuner Settings on the Helix Floor (floor_overlay feature tuner), as the HX
Stomp's tools/features/tuner.py: Global Settings > Ins/Outs, page 4, "Tuner / Activation" Hold (the default, stock) or Press, and
"Lock Tuner / Settings" Off (the default) or On.

Activation Press: a press of TAP opens the tuner at once instead of tapping the tempo; the hold opens it as before. The stock
press handler 0x280b7a04 taps in its TAP case with a bl to the tap core (TAP_SITE); that bl goes to tu_tap, which in Press mode
does what the stock hold does (the hold handler 0x280b7fd8, event 5, TAP case: 0x280dd758(), 0x28092b54(6), 0x28092bac(7); view 7
is the tuner: the UI task 0x2808f724 takes it from the table slot 0x2818f738, which the boot fills with the view whose show is
0x280dea61, the tuner's) unless the tuner is the active view already (0x28092920(7), as the Stomp's guard), and leaves through
the handler's epilogue. Lock On: the tuner settings' knob handler 0x280de9d0 (turns, events 0..5) and the tuner view's press
handler 0x280de930 (knob presses, events 0xc..0x11, reset to default) end as the stock does for an event they do not take
(0x2808a060(1, 1)); the page buttons stay. HX Edit's tuner settings are not locked, as on the Stomp.

What the Floor has of its own: the TAP switch (hold for the tuner, "HOLD FOR TUNER" on its scribble strip), the tuner's Output
(Mute, Multi, the outputs) and Input, Reference, Type, Trails, Offsets on two pages of six knobs. Those pages are full (layout
0x280dee8c: twelve items, no empty knob), so the two settings go to Global Settings, unlike the Stomp's fifth tuner page: the
first two empty places of Ins/Outs page 4 (after Sample Rate), the spare main-store IDs 125 and 129 (no stock reader, empty
labels; stock limits bool 0..1, default 0, a case shared with eleven other IDs, so no limits patch). Their value texts go before
the others: TEXT_FN's jump goes to tu_text, which goes on to what was there (BPM's, Tap LED Color's, Auto-Gain's, the meter's,
else the stock function) through its word tu_else. So the feature goes after those and before label_color, which colours its
labels Teal. The module sits in the unused Entry 2 copy right under Home Screen BPM's window.
Sites found 2026-12-17 (fdis, Ghidra on the stock image). Checked 2026-12-17: tests/test_floor_tuner.py (emulator, on the built
image). Not yet run on a unit."""
import hashlib
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_amp as pa
import patch_floor_bpm as bpm
import patch_floor_tap_color as tc
from patch_floor_mirror import jump, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_tuner.s')

# Device block: Helix Floor 3.80.0, Entry 0
ACTIVATE, LOCK = 125, 129                       # spare main-store IDs, stock bool 0..1, default 0
SETTINGS = ((ACTIVATE, b'Tuner\nActivation', (b'Hold', b'Press')), (LOCK, b'Lock Tuner\nSettings', (b'Off', b'On')))
LIMIT_CASE = 0x2814edfa                         # their case: movs r3, #1 (bool); movs r2, #0; ... str r2, [r0, #0x24] (default)
LIMIT_STOCK = bytes.fromhex('0123 0022 0372 c260 80f8 2030 4262')
LABELS, LABEL_LEN = tc.LABELS, tc.LABEL_LEN     # long and short labels, IDs 0..0x88
INS_OUTS4, EMPTY = 0x280c3e50, 0x17e            # Ins/Outs page 4's six IDs (u16)
INS_OUTS4_STOCK = (7, EMPTY, EMPTY, EMPTY, EMPTY, EMPTY)    # Sample Rate
TAP_SITE, TAP_CORE = 0x280b7c38, 0x280dd7c8     # the press handler's TAP case: bl TAP_CORE, after its pressed test
TAP_BEFORE = bytes.fromhex('2b19 93f8 6b30 002b ced0')      # adds r3, r5, r4; ldrb.w r3, [r3, #0x6b]; cmp r3, #0; beq
TURN_FN, TURN_STOCK = 0x280de9d0, bytes.fromhex('91f8 3c30 53b1')   # ldrb.w r3, [r1, #0x3c]; cbz r3, +0x14
PRESS_FN, PRESS_STOCK = 0x280de930, bytes.fromhex('38b5 4368 012b')  # push {r3-r5, lr}; ldr r3, [r0, #4]; cmp r3, #1
HOLD_TAP = 0x280b85c2                           # the stock hold's TAP case, which tu_tap does in Press mode
STOCK = (                                       # what the module calls or reads, by its first bytes or literals
    (0x280b7a04, bytes.fromhex('f0b5 87b0'), 'the press handler: push {r4-r7, lr}; sub sp, #0x1c'),
    (0x280b7a60, bytes.fromhex('07b0 f0bd'), "the press handler's epilogue: add sp, #0x1c; pop {r4-r7, pc}"),
    (HOLD_TAP, tc.bl(HOLD_TAP, 0x280dd758) + b'\x06\x20' + tc.bl(HOLD_TAP + 6, 0x28092b54) + b'\x07\x20'
     + tc.bl(HOLD_TAP + 12, 0x28092bac), "the hold's TAP case: 0x280dd758(); 0x28092b54(6); 0x28092bac(7)"),
    (0x2808fe1c, struct.pack('<I', 0x2818f738), "the UI task's slot of view 7"),
    (0x280937b8, struct.pack('<2I', 0x280dea61, 0x2818f738), "the boot's view 7: the tuner's show, into that slot"),
    (0x28092920, bytes.fromhex('034b 1b78 181a'), '0x28092920: the active view test'),
    (0x28092930, struct.pack('<I', 0x28185240), '... of the active view byte'),
    (0x280dd758, bytes.fromhex('10b4 094a'), 'the tap count reset: push {r4}; ldr r2'),
    (0x280de954, bytes.fromhex('0121 bde8 3840 0846'), "the press handler's end: movs r1, #1; pop; mov r0, r1 (b.w 0x2808a060)"),
    (0x280de9e0, bytes.fromhex('0121 bde8 7040 0846'), "the knob handler's end for other events, the same"),
)
TEXT_FN, TEXT_STOCK = tc.TEXT_FN, tc.TEXT_STOCK
CODE_TOP = bpm.CODE_TOP - bpm.ROOM              # under Home Screen BPM's window
ROOM = 0x200                                    # the module's window below CODE_TOP
ROOM_MD5 = '25b982e5d90aee0d9369d8b2eddcf3c6'   # its stock bytes (Entry 2's, as the copy has them)


def patch(l6ia_bytes, log=print):
    """The image with Tuner Activation and Lock Tuner Settings in Entry 0 (and nothing else)."""
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new
    for va, want, what in STOCK:
        if rd(va, len(want)) != want:
            raise SystemExit(f'patch_floor_tuner.py: {va:#x} ({what}) is not stock: {rd(va, len(want)).hex()}')
    if rd(TAP_SITE, 4) != tc.bl(TAP_SITE, TAP_CORE) or rd(TAP_SITE - 10, 10) != TAP_BEFORE:
        raise SystemExit(f"patch_floor_tuner.py: {TAP_SITE:#x} is not the TAP press's tap: {rd(TAP_SITE - 10, 14).hex()}")
    for va, want, what in ((TURN_FN, TURN_STOCK, "the tuner settings' knob handler"),
                           (PRESS_FN, PRESS_STOCK, "the tuner view's press handler")):
        if rd(va, len(want)) != want:
            raise SystemExit(f'patch_floor_tuner.py: {va:#x} ({what}) is not stock: {rd(va, len(want)).hex()}')
    if rd(LIMIT_CASE, len(LIMIT_STOCK)) != LIMIT_STOCK or not {ACTIVATE, LOCK} <= set(bpm.limit_ids(rd, LIMIT_CASE)):
        raise SystemExit(f'patch_floor_tuner.py: {LIMIT_CASE:#x} is not the bool limits case of {ACTIVATE} and {LOCK}')
    page = struct.unpack('<6H', rd(INS_OUTS4, 12))
    if page != INS_OUTS4_STOCK:
        raise SystemExit(f'patch_floor_tuner.py: Ins/Outs page 4 is {page}')
    for sid, label, _ in SETTINGS:
        for table in LABELS:
            if rd(table + LABEL_LEN * sid, LABEL_LEN) != bytes(LABEL_LEN) or len(label) >= LABEL_LEN:
                raise SystemExit(f'patch_floor_tuner.py: setting {sid} has a label')
    text = rd(TEXT_FN, 8)
    if text == TEXT_STOCK:
        before = 0
    elif text[:4] == jump(0)[:4]:               # another feature's value texts (bpm_text, tc_text, ag_text, dm_text)
        before = struct.unpack('<I', text[4:])[0]
    else:
        raise SystemExit(f'patch_floor_tuner.py: the value-text function is neither stock nor a jump: {text.hex()}')
    if hashlib.md5(rd(CODE_TOP - ROOM, ROOM)).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_tuner.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')

    code, sym = m4asm.assemble_module(SRC)
    code = bytearray(code)
    assert len(code) <= ROOM and code[sym['tu_else']:sym['tu_else'] + 4] == bytes(4)
    struct.pack_into('<I', code, sym['tu_else'], before)
    va = (CODE_TOP - len(code)) & ~3
    put(va, bytes(code))
    put(TAP_SITE, tc.bl(TAP_SITE, va + sym['tu_tap']))
    put(TURN_FN, pa.thumb_bw(TURN_FN, va + sym['tu_turn']))
    put(PRESS_FN, pa.thumb_bw(PRESS_FN, va + sym['tu_press']))
    for k, (sid, label, _) in enumerate(SETTINGS):
        for table in LABELS:
            put(table + LABEL_LEN * sid, label.ljust(LABEL_LEN, b'\0'))
        put(INS_OUTS4 + 2 * (1 + k), struct.pack('<H', sid))
    put(TEXT_FN, jump(va + sym['tu_text']))
    log(f'[+] Helix Floor: Tuner Activation and Lock Tuner Settings (Global Settings {ACTIVATE}, {LOCK}, Ins/Outs page 4, places '
        f'2, 3), {len(code)} B of M4 code at {va:#x}; value text {"before " + hex(before) if before else "jump"}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
