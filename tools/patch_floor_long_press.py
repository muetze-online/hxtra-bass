#!/usr/bin/env python3
"""patch_floor_long_press.py - Long Press on the Helix Floor (floor_overlay feature long_press), the HX Stomp's
tools/features/long_press.py cut down to what the Floor has no switch of its own for: Global Settings > HXtra > Long Press, two
bindings "Long Press / Slot 1" and "Slot 2", each Off (the default) or a footswitch FS1..FS5, FS7..FS11 with an action, read
"FS5 SnpshtUp": Tuner, SnpshtUp, SnpshtDn, PresetUp, PresetDn.

A bound footswitch whose function is Stomp holds its press back: tapped, its blocks (or its Command Center command) toggle on the
release; held until the stock hold event (as TAP's hold for the tuner), the action runs and the blocks stay. Left as stock: a
footswitch in another function (Bank, Preset, Snapshot, Looper switches, the Up/Down pair in 8-switch mode), a momentary one, one
being customized, and one whose Command Center slot is a Snapshot or Looper command on Press/Hold (those have a stock hold). Not
ported from the Stomp, the Floor has switches of its own for them: FS4/FS5, the virtual FS6..FS10, FS Mode, Global EQ, Tap.

How: the footswitch handler 0x280b7fd8 (event, controller) is reached only through its vtable word (HANDLER_SLOT); that word goes
to lp_event, which passes everything but a bound footswitch's press, hold and release on to it (src/m4/floor/floor_long_press.s).
The actions are the stock code's: the TAP hold's tuner calls, the press handler's Snapshot and Preset Up/Down cases (0x280b7a04,
cases 7/8 and 5/6). The settings are the spare main-store IDs 61 and 62: patch_floor_menu gives them their range 0..50 and default
0 (RANGES) and leaves their value texts to this module (lp_text, chained at the value-text function as patch_floor_tuner's). So
the feature goes after the features with value texts and before menu and label_color, which colours their labels Teal.
The module sits in the unused Entry 2 copy under Preset Color's window (branch floor-presetcolor), which is stock bytes here.
Sites found 2026-12-21 (Ghidra and objdump on the stock image). Checked 2026-12-21: tests/test_floor_long_press.py (emulator, on
the built image). Not yet run on a unit."""
import hashlib
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_floor_tap_color as tc
from patch_floor_mirror import jump, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_long_press.s')

SWITCHES = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11)    # the footswitches a binding can name (not MODE, FS6, nor TAP, FS12)
ACTIONS = (b'Tuner', b'SnpshtUp', b'SnpshtDn', b'PresetUp', b'PresetDn')     # by action, as floor_long_press.s's names


def text(value):
    """A binding's value text: Off, or e.g. FS5 SnpshtUp."""
    if not 1 <= value <= len(SWITCHES) * len(ACTIONS):
        return b'Off'
    switch, action = divmod(value - 1, len(ACTIONS))
    return b'FS%d %s' % (SWITCHES[switch], ACTIONS[action])


# Device block: Helix Floor 3.80.0, Entry 0
SLOT1, SLOT2 = 61, 62                           # spare main-store IDs (patch_floor_menu.SPARE)
SETTINGS = ((SLOT1, b'Long Press\nSlot 1', len(SWITCHES) * len(ACTIONS), 0),
            (SLOT2, b'Long Press\nSlot 2', len(SWITCHES) * len(ACTIONS), 0))     # (ID, label, max, default)
LABELS, LABEL_LEN = tc.LABELS, tc.LABEL_LEN     # long and short labels, IDs 0..0x88
HANDLER, HANDLER_SLOT = 0x280b7fd8, 0x280b91bc  # the footswitch handler and its vtable word, its only reference
STOCK = (                                       # what the module calls or reads, by its first bytes or literals
    (HANDLER, bytes.fromhex('2de9f04f 0646 a3b0'), 'the footswitch handler: push {r4-r11, lr}; mov r6, r0; sub sp, #0x8c'),
    (0x280b7fe8, bytes.fromhex('7568 012d'), '... its event type at +4: ldr r5, [r6, #4]; cmp r5, #1'),
    (0x280928cc, bytes.fromhex('0048 7047') + struct.pack('<I', 0x28185324), 'the footswitch layout'),
    (0x280928d4, bytes.fromhex('0048 7047'), 'the footswitch state'),
    (0x280be1a8, bytes.fromhex('70b5 061d 0446 0d46'), 'the momentary test (state, k)'),
    (0x280928bc, bytes.fromhex('0048 7047'), 'the Command Center'),
    (0x28092920, bytes.fromhex('034b 1b78 181a'), 'the active view test'),
    (0x280b85c2, tc.bl(0x280b85c2, 0x280dd758) + b'\x06\x20' + tc.bl(0x280b85c8, 0x28092b54) + b'\x07\x20'
     + tc.bl(0x280b85ce, 0x28092bac), "the hold's TAP case: 0x280dd758(); 0x28092b54(6); 0x28092bac(7)"),
    (0x280b7e42, tc.bl(0x280b7e42, 0x280928c4) + tc.bl(0x280b7e46, 0x280dbbc0), "Snapshot Up: the snapshots' current one"),
    (0x280b7d54, bytes.fromhex('23f04aba'), '... set through b.w 0x280db1ec'),
    (0x280dbbc0, bytes.fromhex('00f58050 90f8d706'), 'the current snapshot: +0x16d7'),
    (0x280b7ef8, tc.bl(0x280b7ef8, 0x281043d4) + bytes.fromhex('461c 802e'), "Preset Up: the current preset, + 1, < 128"),
    (0x280b7f10, tc.bl(0x280b7f10, 0x281043c0), '... the presets'),
    (0x280b7e1e, bytes.fromhex('4cf031bb'), '... set through b.w 0x28104484'),
    (0x280b7dd8, bytes.fromhex('95f89730'), "Preset Up's busy test: ldrb.w r3, [r5, #0x97]"),
    (0x280b856c, tc.bl(0x280b856c, 0x280a2b6c), "the stock hold's Stomp case: the slot's command type (cc, k + 6) ..."),
    (0x280b858e, tc.bl(0x280b858e, 0x280a2c7c), '... on 15/16 its Behavior (cc, k + 6, 1), 1: Press/Hold'),
)
TEXT_FN, TEXT_STOCK = tc.TEXT_FN, tc.TEXT_STOCK
CODE_TOP = 0x28079460                           # under Preset Color's window 0x28079460..0x28079a60 (branch floor-presetcolor)
ROOM = 0x400                                    # the module's window below CODE_TOP
ROOM_MD5 = 'a58fabac01580e561662be8e1360f7f3'   # its stock bytes (Entry 2's, as the copy has them)


def patch(l6ia_bytes, log=print):
    """The image with Long Press in Entry 0 (and nothing else)."""
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new
    for va, want, what in STOCK:
        if rd(va, len(want)) != want:
            raise SystemExit(f'patch_floor_long_press.py: {va:#x} ({what}) is not stock: {rd(va, len(want)).hex()}')
    if rd(HANDLER_SLOT, 4) != struct.pack('<I', HANDLER | 1):
        raise SystemExit(f'patch_floor_long_press.py: {HANDLER_SLOT:#x} is not the footswitch handler: {rd(HANDLER_SLOT, 4).hex()}')
    for sid, label, _, _ in SETTINGS:
        for table in LABELS:
            if rd(table + LABEL_LEN * sid, LABEL_LEN) != bytes(LABEL_LEN) or len(label) >= LABEL_LEN:
                raise SystemExit(f'patch_floor_long_press.py: setting {sid} has a label')
    text_fn = rd(TEXT_FN, 8)
    if text_fn == TEXT_STOCK:
        before = 0
    elif text_fn[:4] == jump(0)[:4]:            # another feature's value texts
        before = struct.unpack('<I', text_fn[4:])[0]
    else:
        raise SystemExit(f'patch_floor_long_press.py: the value-text function is neither stock nor a jump: {text_fn.hex()}')
    if hashlib.md5(rd(CODE_TOP - ROOM, ROOM)).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_long_press.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')

    code, sym = m4asm.assemble_module(SRC)
    code = bytearray(code)
    assert len(code) <= ROOM and code[sym['lp_else']:sym['lp_else'] + 4] == bytes(4)
    struct.pack_into('<I', code, sym['lp_else'], before)
    va = (CODE_TOP - len(code)) & ~7
    put(va, bytes(code))
    put(HANDLER_SLOT, struct.pack('<I', (va + sym['lp_event']) | 1))
    for sid, label, _, _ in SETTINGS:
        for table in LABELS:
            put(table + LABEL_LEN * sid, label.ljust(LABEL_LEN, b'\0'))
    put(TEXT_FN, jump(va + sym['lp_text']))
    log(f'[+] Helix Floor: Long Press (Global Settings {SLOT1}, {SLOT2}), {len(code)} B of M4 code at {va:#x}; '
        f'value text {"before " + hex(before) if before else "jump"}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
