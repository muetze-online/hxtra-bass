#!/usr/bin/env python3
"""patch_floor_inst_level.py - Instrument Level on the Helix Floor (floor_overlay feature inst_level), as the HX Stomp's
HX_INST_LEVEL (tools/features/inst_level.py): Global Settings > HXtra > Instrument has "Active Instr." (seven instruments) and
"Instr. Level" (-15..+15 dB in 0.5 dB steps, each instrument's own), and a preset's Guitar Pad (Input block) can hold a level,
-12..+12 dB, instead of the pad. The sum, at most +20 dB, goes to inputGain.0 / .1 of the paths whose source is Guitar or Multi
(with Multi also Aux and Variax: the DSP has one gain a path); every other source stays at 0 dB. No DSP code.

M4 only: src/m4/floor/floor_inst_level.s, behind Entry 0's segment 0 (patch_floor_mirror.add_code). The settings are two spare IDs of
the firmware's own store, 63 and 120, so the unit saves them with the others; seven levels do not fit in two plain values, so
they are packed (each value XOR the stock's default, which every unit has saved), and the module turns, clears, paints and names them itself. The instruments have fixed names here (no Rename: the
store has no room for them). The Guitar Pad's preset numbers are the Stomp's.
After auto_gain (setter, reset) and every feature with value texts, before menu, which gives the IDs their ranges and page.
Checked 2026-12-22: tests/test_floor_inst_level.py (emulator, on the built image), and on a Helix Floor from RAM: the
levels and the Guitar Pad's on both paths within 0.02 dB, USB as the source unchanged."""
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_comp
from patch_floor_mirror import add_code, jump, offset

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_inst_level.s')
GAINS = ('inputGain.0', 'inputGain.1')

# Device block: Helix Floor 3.80.0, Entries 0 and 4 (the model definitions)
META = 4
ACTIVE, LEVEL, PAD = 63, 120, 0x86
SETTINGS = ((ACTIVE, b'Active\nInstr.', 100, 100), (LEVEL, b'Instr.\nLevel', 60, 1))  # ID, label, top, default: the stock's, Inst 1 and 0 dB
PAD_TOP = 50                                    # the Guitar Pad's last value, +12 dB
LABELS, LABEL_LEN = (0x28097c58, 0x28098acc), 27    # long and short labels, IDs 0..0x88
JUMPS = (                                       # a firmware function's start, its first bytes, our entry, where one before us goes
    (0x28118c88, '2de9f04184b01646', 'il_select', None, "a path's source to the app"),
    (0x2814f448, '2de9f04f0d468db0', 'il_set', 'il_set_else', "the Global Settings' setter"),
    (0x28150efc, 'f8b50f480f4c05f0', 'il_reset', 'il_reset_else', 'every Global Setting to its default'),
    (0x28150cb0, '2de9f04196b00e46', 'il_turn', None, "a setting's knob"),
    (0x28150930, '10b5882982b01346', 'il_click', None, 'a setting to its default'),
    (0x280c2da4, '30b5202293b00446', 'il_paint', None, "a knob's slot in Global Settings"),
    (0x280941c0, '2de9f0432ded028b', 'il_text', 'il_text_else', "a setting's value text"),
)
STOCK = (                                       # what the module calls or reads, by its first bytes
    (0x28150f04, '6dfc', "the reset's first call"),
    (0x28150f3c, '98804e28ac804e28', "the reset's literals: the settings' mutex and store"),
    (0x28125f98, '014b18687047', "the DSP model's context"),
    (0x280cd8c4, '052800d97047034b', "a slot's ring"),
    (0x280cde30, '052800d97047044b', "a slot's text"),
    (0x281167bc, '084611461a4640f0edb9', 'a parameter to the DSP'),
)


def patch(l6ia_bytes, log=print):
    """The image with the feature in Entry 0."""
    e0, e3 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0)), kp.get_entry_swapped(l6ia_bytes, META)

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])
    for va, want, what in STOCK:
        if rd(va, len(want) // 2).hex() != want:
            raise SystemExit(f'patch_floor_inst_level.py: {va:#x} ({what}) is not stock: {rd(va, len(want) // 2).hex()}')
    code, sym = m4asm.assemble_module(SRC)
    code = bytearray(code)
    strings = patch_comp.e3_strings(e3)[3]
    struct.pack_into('<2I', code, sym['il_names'], *(strings[name] for name in GAINS))
    for va, want, _, before, what in JUMPS:
        got = rd(va, 8)
        if got.hex() == want:
            continue
        if not before or got[:4] != jump(0)[:4]:
            raise SystemExit(f'patch_floor_inst_level.py: {va:#x} ({what}) is not stock: {got.hex()}')
        code[sym[before]:sym[before] + 4] = got[4:]     # another feature's, which goes on to the stock one
    out, at = add_code(bytes(e0), bytes(code))
    e0 = bytearray(out)

    def put(va, new):
        o = offset(e0, va, len(new))
        e0[o:o + len(new)] = new
    for sid, label, _, _ in SETTINGS:
        for table in LABELS:
            if rd(table + LABEL_LEN * sid, LABEL_LEN) != bytes(LABEL_LEN) or len(label) >= LABEL_LEN:
                raise SystemExit(f'patch_floor_inst_level.py: setting {sid} has a label')
            put(table + LABEL_LEN * sid, label)
    for va, _, name, _, _ in JUMPS:
        put(va, jump(at + sym[name]))
    log(f'[+] Helix Floor: Instrument Level (Global Settings {ACTIVE}, {LEVEL}; Guitar Pad to {PAD_TOP}), {len(code)} B of M4 code at {at:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
