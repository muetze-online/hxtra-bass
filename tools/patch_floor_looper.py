#!/usr/bin/env python3
"""patch_floor_looper.py - the 1 Switch Looper's footswitch on the Helix Floor (floor_overlay feature looper), the HX Stomp's
tools/features/looper.py: two settings in Global Settings > LoXtra > General.

Looper Stop>Ply (Press, Release) says when a press on a stopped loop starts it. Press, the default, is stock: it plays at once, so a hold
to clear the loop plays it for a second first. Release plays it as the footswitch comes up; a hold clears it without playing.
Looper DblPress (Release, Stock) says when the double-press window closes. Stock, the default, closes it 20 ticks after the first press
while the overdub armed by a press on a playing loop starts 21 ticks after its release; Release keeps it open until then, so every second
press before the overdub stops the loop. The Floor's Looper footswitch mode (a switch for each function), the Shuffling Looper, MIDI
CC 60..66 and the Command Center's Looper commands stay stock: the stock firmware has neither setting.

How: the footswitch's state machine (MACHINE; its only calls are the footswitch handler's press, hold and release) starts with a jump to
src/m4/floor/floor_looper.s, behind Entry 0's segment 0 or in the Unbound base's hole (patch_floor_mirror.add_code). It, the looper's
tick and the object's fields are the Stomp's code (compared 2026-12-24). The settings are virtual (patch_floor_virtual.LOOPER).
Checked 2026-12-24: tests/test_floor_looper.py (emulator, on the built images of both bases). On a unit 2026-12-25 (beside
NAM): the footswitch with Press/Stock and with Release/Release, pressed over USB, not by foot."""
import os

import kit_patch_amp as kp
import l6ia
import patch_floor_tap_color as tc
from patch_floor_mirror import add_code, assemble, jump, offset
from patch_floor_virtual import head

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_looper.s')

# Device block: Helix Floor 3.80.0, Entry 0
MACHINE, LOOPER, PLAY = 0x2807eba4, 0x2809289c, 0x280c6c80
STOCK = (
    (MACHINE, bytes.fromhex('38b5 0d46') + tc.bl(MACHINE + 4, LOOPER), 'the state machine (switch, event): push {r3-r5, lr}; mov r5, r1; the looper'),
    (MACHINE + 8, bytes.fromhex('012d 0446'), '... cmp r5, #1; mov r4, r0'),
    (0x280b6582, tc.bl(0x280b6582, MACHINE), "the footswitch handler's press"),
    (0x280b8136, tc.bl(0x280b8136, MACHINE), '... release'),
    (0x280b8e30, tc.bl(0x280b8e30, MACHINE), '... hold'),
)


def patch(l6ia_bytes, log=print):
    """The image with the looper's footswitch in Entry 0 (and nothing else)."""
    e0 = bytes(kp.get_entry_swapped(l6ia_bytes, 0))
    for va, want, what in STOCK:
        at = offset(e0, va, len(want))
        if e0[at:at + len(want)] != want:
            raise SystemExit(f'patch_floor_looper.py: {va:#x} ({what}) is not stock: {e0[at:at + len(want)].hex()}')
    code, sym = assemble(SRC, head('looper.stop_play', 'looper.dbl_press'))
    e0, va = add_code(e0, code)
    e0 = bytearray(e0)
    at = offset(e0, MACHINE, 8)
    e0[at:at + 8] = jump(va + sym['lo_event'])
    log(f'[+] Helix Floor: Looper Stop>Ply and DblPress, {len(code)} B of M4 code at {va:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
