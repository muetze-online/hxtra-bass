#!/usr/bin/env python3
"""patch_floor_long_press.py - Long Press on the Helix Floor (floor_overlay feature long_press), the HX Stomp's
tools/features/long_press.py on the Floor's switches. Global Settings > Footswitches:
- Long Press FS1-FS5 and FS7-FS11: a Hold action for each footswitch, Off by default: Tuner; FS13..FS17, a press of that virtual
  footswitch; PresetUp, PresetDn, SnpshtUp, SnpshtDn, FS Mode, GlobalEQ. Hold Time 0.4..1.0 s, for every footswitch's hold, the stock
  ones too (TAP's tuner, the looper's undo, a Command Center Press/Hold).
- Virtual FS13-FS17: what each does (Function), Stomp by default: it toggles the blocks assigned to MIDI CC 20..24, which Bypass Assign
  shows as FS13..FS17 under "FootswIn". A MIDI CC 20..24 presses it once per message, whatever the value.

A footswitch with a Hold whose function is Stomp holds its press back: tapped, its blocks (or its Command Center command) toggle
on the release; held for Hold Time, the action runs, the blocks stay and the lit ring blinks twice. Left as stock: a footswitch in another
function, a momentary one, one being customized, one with a looper, and one whose Command Center command is Tap, or Snapshot or
Looper on Press/Hold (those have a stock hold). Not here: the Stomp's Hold values FS4/FS5, footswitches the Floor has, and
its Function AllBypas, which the Floor's firmware has no code for. Unlike the Stomp's, a footswitch does not leave Global EQ, a second
GlobalEQ does: the Floor's footswitches stay in use beside it.

How: src/m4/floor/floor_long_press.s, behind Entry 0's segment 0 or in the Unbound base's hole (patch_floor_mirror.add_code), out of
a bl's reach: the footswitch handler's vtable word (HANDLER_SLOT, its only reference) goes to it, the other sites (HOOKS) through
jumps in the module's old window of the unused Entry 2 copy. The actions are the stock code's: the TAP hold's tuner calls and the
press handler's cases (0x280b7a04). The settings are virtual (patch_floor_virtual.HOLDS, FUNCTIONS, HOLD_TIME).
Sites found 2026-12-21 and 2026-12-23/24 (Ghidra and disassembly of the stock image). Checked 2026-12-24:
tests/test_floor_long_press.py (emulator, on the built images of both bases). On a unit since 2026-12-22; 2026-12-30: a
footswitch held into another mode does nothing there."""
import hashlib
import os
import struct

import floor_setting_ids as ids
import kit_patch_amp as kp
import l6ia
import patch_floor_tap_color as tc
from patch_floor_mirror import add_code, assemble, jump, offset

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_long_press.s')
HEAD = ''.join(f'.equ {name}, {ids.field("long_press." + key)[0]:#x}\n'
               for name, key in (('ID_HOLD', 'fs1'), ('ID_FUNCTION', 'fs13'), ('ID_TIME', 'time')))

# Device block: Helix Floor 3.80.0, Entry 0
HANDLER, HANDLER_SLOT = 0x280b7fd8, 0x280b91bc  # the footswitch handler and its vtable word, its only reference
HOOKS = (                                       # a 4-byte site, its stock bytes, our entry, what it is
    (0x2808b7f2, bytes.fromhex('dff8c490'), 'lp_hold_tick', "the footswitch loop's hold limit: ldr.w r9, =999999"),
    (0x280c879e, tc.bl(0x280c879e, 0x280a7950), 'lp_midi_cc', "the MIDI receive's drive of a CC's assignments"),
    (0x280c7ade, tc.bl(0x280c7ade, 0x2809290c), 'lp_presses', "the UI task's view test for a press from MIDI"),
    (0x2809ebca, tc.bl(0x2809ebca, 0x28156970), 'lp_cc_text', "Bypass Assign's CC number"),
    (0x2807cc32, tc.bl(0x2807cc32, 0x28156970), 'lp_cc_text', "Controller Assign's CC number"),
    (0x2809ebda, tc.bl(0x2809ebda, 0x280cd804), 'lp_label', "Bypass Assign's label of the MIDI In knob"),
)
FIRST_CC = 0x2809f53c, bytes.fromhex('0422'), bytes.fromhex('1422')     # MIDI In turned up from Off: movs r2, #4; now CC 20, FS13
STOCK = (                                       # what the module calls or reads, by its first bytes or literals
    (HANDLER, bytes.fromhex('2de9f04f 0646 a3b0'), 'the footswitch handler: push {r4-r11, lr}; mov r6, r0; sub sp, #0x8c'),
    (0x280b7fe8, bytes.fromhex('7568 012d'), '... its event type at +4: ldr r5, [r6, #4]; cmp r5, #1'),
    (0x280928cc, bytes.fromhex('0048 7047') + struct.pack('<I', 0x28185324), 'the footswitch layout'),
    (0x280928d4, bytes.fromhex('0048 7047'), 'the footswitch state'),
    (0x280be1a8, bytes.fromhex('70b5 061d 0446 0d46'), 'the momentary test (state, k)'),
    (0x280928bc, bytes.fromhex('0048 7047'), 'the Command Center'),
    (0x280b85c2, tc.bl(0x280b85c2, 0x280dd758) + b'\x06\x20' + tc.bl(0x280b85c8, 0x28092b54) + b'\x07\x20'
     + tc.bl(0x280b85ce, 0x28092bac), "the hold's TAP case: 0x280dd758(); view 6; panel 7"),
    (0x280b7e42, tc.bl(0x280b7e42, 0x280928c4) + tc.bl(0x280b7e46, 0x280dbbc0), "Snapshot Up: the snapshots' current one"),
    (0x280b7d54, bytes.fromhex('23f04aba'), '... set through b.w 0x280db1ec'),
    (0x280dbbc0, bytes.fromhex('00f58050 90f8d706'), 'the current snapshot: +0x16d7'),
    (0x280b7ef8, tc.bl(0x280b7ef8, 0x281043d4) + bytes.fromhex('461c 802e'), "Preset Up: the current preset, + 1, < 128"),
    (0x280b7f10, tc.bl(0x280b7f10, 0x281043c0), '... the presets'),
    (0x280b7e1e, bytes.fromhex('4cf031bb'), '... set through b.w 0x28104484'),
    (0x280b7dd8, bytes.fromhex('95f89730'), "Preset Up's busy test: ldrb.w r3, [r5, #0x97]"),
    (0x280b856c, tc.bl(0x280b856c, 0x280a2b6c), "the stock hold's Stomp case: the slot's command type (cc, k + 6) ..."),
    (0x280b858e, tc.bl(0x280b858e, 0x280a2c7c), '... on 15/16 its Behavior (cc, k + 6, 1), 1: Press/Hold'),
    (0x280b7a04, bytes.fromhex('f0b5 87b0 0c46 0546'), "the press handler's frame: push {r4-r7, lr}; sub sp, #0x1c; mov r4, r1; mov r5, r0"),
    (0x280b7b94, bytes.fromhex('2b19 93f86b20 002a'), '... its FS Mode case: the switch released?'),
    (0x280c7ae2, bytes.fromhex('58bb 0020'), "the UI task's presses from MIDI: after the view test"),
    (0x280c7aec, bytes.fromhex('2b78 0133'), '... the next one: ldrb r3, [r5]; adds r3, #1'),
    (0x280c7bd8, struct.pack('<3I', 0x281b87c0, 0x281b87c1, 0x281b8780), '... their indices, read and write, and entries'),
    (0x2809290c, bytes.fromhex('034b 1b78 181a'), 'the view test'),
    (0x280a7950, bytes.fromhex('2de9f04f'), "the drive of a controller's assignments"),
    (0x280b6850, bytes.fromhex('f0b5 90f8bb30'), 'Bank Up'), (0x280b6c78, bytes.fromhex('70b5 90f8bb30'), 'Bank Down'),
    (0x280b4e44, bytes.fromhex('f0b5 85b0 0023 0c46'), 'EXP 1/2 switched (controller, 1 or 2)'),
    (0x280c677c, bytes.fromhex('a0f5fc70'), 'the test for the 1 Switch Looper: subs r0, #504'),
    (0x2813a7ec, bytes.fromhex('f0b5 83b0 0446 0f46'), "a block's bypass (tone, block, out)"),
    (0x28148ccc, bytes.fromhex('f0b5 0646 97b0 0846'), "a block's info (tone, block, out)"),
    (0x28114a1c, bytes.fromhex('32f050bd'), 'the tone: b.w 0x281474c0'),
    (0x2808ee38, bytes.fromhex('0148'), "the widgets' lock"),
    (0x2808a1d8, bytes.fromhex('0b28 00d9 7047'), "a ring's mode"),
    (0x2808a130, bytes.fromhex('0b28 00d9 7047'), "a ring's period"),
    (0x28092dec, bytes.fromhex('70b5'), 'the tuner opened or closed'),
    (0x28092fac, bytes.fromhex('38b5 0446'), "a work item for the UI task"),
)
CODE_TOP = 0x28079460                           # under Preset Color's window
ROOM = 0x400                                    # the jumps' window below CODE_TOP
ROOM_MD5 = 'a58fabac01580e561662be8e1360f7f3'   # its stock bytes (Entry 2's, as the copy has them)


def patch(l6ia_bytes, log=print):
    """The image with Long Press in Entry 0 (and nothing else)."""
    e0 = bytes(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def need(va, want, what):
        if rd(va, len(want)) != want:
            raise SystemExit(f'patch_floor_long_press.py: {va:#x} ({what}) is not stock: {rd(va, len(want)).hex()}')
    for va, want, what in STOCK:
        need(va, want, what)
    for va, want, _, what in HOOKS:
        need(va, want, what)
    need(*FIRST_CC[:2], "Bypass Assign's first CC")
    need(HANDLER_SLOT, struct.pack('<I', HANDLER | 1), "the footswitch handler's vtable word")
    if hashlib.md5(rd(CODE_TOP - ROOM, ROOM)).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_long_press.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')
    code, sym = assemble(SRC, HEAD)
    e0, at = add_code(e0, code)
    e0 = bytearray(e0)

    def put(va, new):
        where = offset(e0, va, len(new))
        e0[where:where + len(new)] = new
    names = sorted({name for _, _, name, _ in HOOKS})
    jumps = {name: CODE_TOP - 8 * len(names) + 8 * i for i, name in enumerate(names)}
    for name, va in jumps.items():
        put(va, jump(at + sym[name]))
    for va, _, name, _ in HOOKS:
        put(va, tc.bl(va, jumps[name]))
    put(FIRST_CC[0], FIRST_CC[2])
    put(HANDLER_SLOT, struct.pack('<I', (at + sym['lp_event']) | 1))
    log(f'[+] Helix Floor: Long Press, {len(code)} B of M4 code at {at:#x}, jumps to it at {min(jumps.values()):#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
