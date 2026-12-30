#!/usr/bin/env python3
"""patch_floor_exp_display.py - EXP Display on the Helix Floor (floor_overlay feature exp_display; the HX Stomp's
tools/features/exp_display.py): the positions of one or two of EXP 1, EXP 2 and EXP 3 on the Home screen, two bars at the right edge,
one above the other, each with the pedal's name and 0..100 beside its lower end.
The stock shows only the built-in pedal's, over the pedal. Global Settings > LoXtra > EXP Display: Home EXP Upper and Home EXP Lower (Off, EXP 1, EXP 2,
EXP 3, Auto), both Off by default. Both on Auto: EXP 1 over EXP 2; with a pedal in the EXP 3 jack EXP 3 below, and above it the one of EXP 1
and EXP 2 the built-in pedal is not on.

What it shows is the controller's value, not a jack's: with the toe switch on EXP 2 the built-in pedal moves EXP 2, and MIDI CC 1-3
move EXP 1-3. After a preset, and with EXP Position Snapsht after a snapshot too, the assigned parameters stand at stored values until
the pedal moves: the bar is an outline till then. With EXP Position Global they follow the pedal at once, so it stays filled.

  Entry 0  src/m4/floor/floor_exp_display.s behind segment 0 (patch_floor_mirror.add_code), entered through three functions' first
           instructions (HOOKS, which it replays) and two literals (LITERALS)
  the two settings are virtual (patch_floor_virtual, floor_setting_ids)

How the firmware runs the pedals (stock 3.80.0, from its code): the pedal task 0x2808b8c0 reads three records of 20 B from 0x28175a14
and posts {6, k, 0, x} for a change, k 0..2 for EXP 1..3 (the built-in pedal's is 1 while the toe switch is on EXP 2); a MIDI CC 1-3
posts the same (0x2808c140). The listener 0x280900d8 drives controller k + 1's assignments (DRIVE), unless Learn takes the event. A
preset's load restores the controllers' stored values (RESTORE) and under EXP Position Global drives them again; a snapshot's recall
is SNAPSHOT. EXP Position is the settings 66, 71, 72 (0 Snapsht, 1 Preset, 2 Global). A record's byte 18 is 1 while a pedal is in the jack
of EXP 2 or 3 (30 readings of 10 ms under 1000 set it, one from 1000 up clears it); the toe switch's state is byte 0x41 of 0x281854a0 (1 EXP 1,
2 EXP 2; the task makes it 0 when a pedal comes into EXP 2's jack).

After long_press, which checks DRIVE's first bytes, and every feature on the Home paint; before virtual and menu. Both bases, no DSP code.
Checked in the emulator: tests/test_floor_exp_display.py. Run on a unit 2026-12-28 (NAM base, started from RAM);
the stock base ran 2026-12-27 with the first arrangement, a bar at each edge."""
import hashlib
import os
import struct

import kit_patch_amp as kp
import l6ia
import patch_floor_gr
import patch_floor_virtual
from patch_floor_iometer import OURS
from patch_floor_mirror import add_code, assemble, jump, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_exp_display.s')
NAME = 'exp_display'
D_SIDE = 20                                          # in exp_data: the two bars' controllers at the last paint, 0 for Off (floor_exp_display.s)

# Device block: Helix Floor 3.80.0, Entry 0
DRIVE, RESTORE, SNAPSHOT = 0x280a7950, 0x280aa838, 0x280db1ec
HOOKS = (                                           # a function's start, its first two instructions, our entry, what
    (DRIVE, '2de9f04f2ded068b', 'exp_drive', "the drive of a controller's assignments"),
    (RESTORE, '2de9f04f2ded028b', 'exp_restore', "a preset's controllers to their stored values"),
    (SNAPSHOT, '2de9f04f2ded028b', 'exp_snapshot', "a snapshot's recall"),
)
LITERALS = (                                        # a function pointer's address, its stock value, our entry, the word that goes on, what
    (0x280ce554, 0x280cc74d, 'exp_tick', 'exp_next_tick', "the short message's tick"),
    (0x2809372c, 0x280d6be9, 'exp_home', 'exp_next_home', "the Home view's paint"),
)
STOCK = (                                           # what the module calls or goes on to, by its first bytes
    (0x280a7958, '0e469db0', 'DRIVE behind its pushes: mov r6, r1; sub sp, #116'),
    (0x280aa840, 'a3b00446', 'RESTORE behind its pushes'),
    (0x280db1f4, '00f58056a5b096f8b149', 'SNAPSHOT behind its pushes, its busy byte'),
    (0x2808a060, '70b50e4e05463046', 'the redraw request'),
    (0x28091eac, '014b18787047', 'whether Home shows a single path'),
    (0x28091e88, '014b18787047', '... which'),
    (0x28092844, '00487047a0541828', "where the toe switch's state is"),
    (0x280b407e, '90f8410008bd', '... its byte'),
    (0x2808c028, '145a1728', "the pedals' records"),
)


def module():
    """(code, symbols)"""
    return assemble(SRC, patch_floor_virtual.head(f'{NAME}.upper', f'{NAME}.lower'))


def gr_word(rd):
    """The address of the GR Meter's gr_exp, None without the meter: at Right it leaves the display its columns. The word before it is
    gr_top, the first row of the meter's bars that reach under the display's lower text."""
    if hashlib.md5(rd(patch_floor_gr.ENTRIES, patch_floor_gr.ENTRIES_LEN)).hexdigest() == patch_floor_gr.ENTRIES_MD5:
        return None
    covered, = struct.unpack('<I', rd(patch_floor_gr.ENTRIES + 16, 4))
    if not any(lo <= covered < hi for lo, hi in OURS) or rd(covered - 8, 12) != bytes(12):
        raise SystemExit(f'patch_floor_exp_display.py: no GR Meter at {covered:#x}')
    return covered - 4


def patch(l6ia_bytes, log=print):
    """The image with the display in Entry 0 (and nothing else)."""
    e0 = kp.get_entry_swapped(l6ia_bytes, 0)

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])
    for va, want, what in STOCK + tuple((va, want, what) for va, want, _, what in HOOKS):
        if rd(va, len(want) // 2).hex() != want:
            raise SystemExit(f'patch_floor_exp_display.py: {va:#x} ({what}) is not stock: {rd(va, len(want) // 2).hex()}')
    code, sym = module()
    code = bytearray(code)
    for va, stock, _, goes_on, what in LITERALS:
        got, = struct.unpack('<I', rd(va, 4))
        if got != stock and not (got & 1 and any(lo <= got < hi for lo, hi in OURS)):
            raise SystemExit(f'patch_floor_exp_display.py: {va:#x} ({what}) is {got:#x}, not {stock:#x}')
        assert code[sym[goes_on]:sym[goes_on] + 4] == bytes(4)
        struct.pack_into('<I', code, sym[goes_on], got)
    word = gr_word(rd)
    if word:
        assert code[sym['exp_gr_top']:sym['exp_gr_top'] + 4] == bytes(4)
        struct.pack_into('<I', code, sym['exp_gr_top'], word - 4)
    e0, va = add_code(e0, bytes(code))
    e0 = bytearray(e0)
    for at, _, entry, _, _ in LITERALS:
        struct.pack_into('<I', e0, offset(e0, at, 4), va + sym[entry] | 1)
    for at, _, entry, _ in HOOKS:
        k = offset(e0, at, 8)
        e0[k:k + 8] = jump(va + sym[entry])
    if word:
        struct.pack_into('<I', e0, offset(e0, word, 4), va + sym['exp_data'] + D_SIDE)
    log(f'[+] Helix Floor: EXP Display, {len(code)} B at {va:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
