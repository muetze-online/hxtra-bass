#!/usr/bin/env python3
"""patch_floor_inst_level.py - Instrument Level on the Helix Floor (floor_overlay feature inst_level), as the HX Stomp's
HX_INST_LEVEL (tools/features/inst_level.py): Global Settings > LoXtra has "Active Instr." (seven instruments) and
"Instr. Level" (-15..+15 dB in 0.5 dB steps, each instrument's own), and a preset's Guitar Pad (Input block) can hold a level,
-12..+12 dB, instead of the pad. The sum, at most +20 dB, goes to inputGain.0 / .1 of the paths whose source is Guitar or Multi
(with Multi also Aux and Variax: the DSP has one gain a path); every other source stays at 0 dB. No DSP code.

M4 only: src/m4/floor/floor_inst_level.s, behind Entry 0's segment 0 (patch_floor_mirror.add_code). The settings are two spare IDs of
the firmware's own store, 63 and 120, so the unit saves them with the others; seven levels do not fit in two plain values, so
they are packed (each value XOR the stock's default, which every unit has saved), and the module turns, clears, paints and names
them itself. The Guitar Pad's preset numbers are the Stomp's.
A press on "Active Instr." opens the stock's name editor on the picked instrument's name, eight characters. The store has no room
for names (the Stomp keeps them in IDs that are the Variax's here), so they are in files of their own beside the settings', numbers
6 and 7 of the partition's eight, which no stock code opens: the same in both, written with the settings and read once at the boot. A backup by HX Edit does not hold
them, its restore leaves them, a reset to factory settings clears them. The HX Stomp's command reads and sets them over USB
(src/m4/inst_names_usb.inc), for the Global Settings window of a patched HX Edit and its backups.
After every feature with value texts, before virtual (setter, knob), auto_gain (reset) and menu, which gives the IDs their ranges and page.
Checked 2026-12-23: tests/test_floor_inst_level.py (emulator, on the built image). On a Helix Floor from RAM 2026-12-22: the
levels and the Guitar Pad's on both paths within 0.02 dB, USB as the source unchanged.
2026-12-23: the name editor (save, cancel, Home), the name on the page and both files written and read back; flashed, two names, the
picked instrument and its level are kept over a power-cycle. Eight of the widest letters (WMWMWMWM) lose the edge of the first on the page."""
import os
import shutil
import struct
import tempfile

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_comp
import usb_commands
from patch_floor_mirror import add_code, jump, offset

M4 = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4')
SRC = os.path.join(M4, 'floor', 'floor_inst_level.s')
REGISTERED = 0x280ee622              # the end of the boot's registrations of HX Edit's editor commands, not its start: the mirror's place
GAINS = ('inputGain.0', 'inputGain.1')

# Device block: Helix Floor 3.80.0, Entries 0 and 4 (the model definitions)
META = 4
ACTIVE, LEVEL, PAD = 63, 120, 0x86
SETTINGS = ((ACTIVE, b'Active\nInstr.', 100, 100), (LEVEL, b'Instr.\nLevel', 60, 1))  # ID, label, top, default: the stock's, Inst 1 and 0 dB
PAD_TOP = 50                                    # the Guitar Pad's last value, +12 dB
LABELS, LABEL_LEN = (0x28097c58, 0x28098acc), 27    # long and short labels, IDs 0..0x88
JUMPS = (                                       # a firmware function's start, its first bytes, our entry, where one before us goes
    (0x28118c88, '2de9f04184b01646', 'il_select', None, "a path's source to the app"),
    (0x2814f448, '2de9f04f0d468db0', 'il_set', None, "the Global Settings' setter"),
    (0x28150efc, 'f8b50f480f4c05f0', 'il_reset', 'il_reset_else', 'every Global Setting to its default'),
    (0x28150cb0, '2de9f04196b00e46', 'il_turn', None, "a setting's knob"),
    (0x28150930, '10b5882982b01346', 'il_click', None, 'a setting to its default'),
    (0x280c2da4, '30b5202293b00446', 'il_paint', None, "a knob's slot in Global Settings"),
    (0x280941c0, '2de9f0432ded028b', 'il_text', 'il_text_else', "a setting's value text"),
    (0x280cfc64, '2de9f8430e461546', 'il_draw', None, "the name editor's page"),
    (0x280cf024, '4368022b00d07047', 'il_key', None, "the name editor's buttons"),
    (0x280fa738, '0120fff7c7be00bf', 'il_save', None, "the settings' save"),
    (0x280faa4c, 'f0b583b02bf0a2fa', 'il_load', None, 'the saved settings at the boot'),
)
STOCK = (                                       # what the module calls or reads, by its first bytes
    (0x28150f04, '6dfc', "the reset's first call"),
    (0x28150f3c, '98804e28ac804e28', "the reset's literals: the settings' mutex and store"),
    (0x28125f98, '014b18687047', "the DSP model's context"),
    (0x280cd8c4, '052800d97047034b', "a slot's ring"),
    (0x280cde30, '052800d97047044b', "a slot's text"),
    (0x281167bc, '084611461a4640f0edb9', 'a parameter to the DSP'),
    (0x2809286c, '00487047', 'the name editor'),
    (0x2808df40, '70b5044684b00d46', "a text widget's text"),
    (0x28092b54, '104b10b51870c3f0', 'the view'),
    (0x28092bac, '104b10b51870c3f0', 'the panel'),
    (0x2808a060, '70b50e4e05463046', 'the redraw'),
    (0x280fa034, '30b50a4d0a4b83b0', "the settings' partition"),
    (0x281121e8, '10b582b001240094', "a file's opening"),
    (0x28112338, '002847d02de9f041', "a file's reading"),
    (0x28112498, 'f8b590f82030002b', "a file's writing"),
    (0x28112290, '002843d070b590f8', "a file's closing"),
    (0x280ee19c, '7b28', "the editor command table's setter"),
    (0x280f77fc, '00207047', 'the check of a command without parameters'),
    (0x280ed960, '2de9f04fb0f80075', "a command's reply"),
    (REGISTERED, '02f065f8002008bd00bf', "the last registration of the editor's commands, the return and a nop"),
    (0x280c394e, '8df0d5fa', "Global Settings' reset to factory settings"),
)


def assemble():
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, 'usb.inc'), 'w') as f:
            f.write(usb_commands.inc('inst_level'))
        shutil.copy(os.path.join(M4, 'inst_names_usb.inc'), d)          # alone: the code of a release is kept by what its sources include
        return m4asm.assemble_module(SRC, include=(d,))


def patch(l6ia_bytes, log=print):
    """The image with the feature in Entry 0."""
    e0, e3 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0)), kp.get_entry_swapped(l6ia_bytes, META)

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])
    for va, want, what in STOCK:
        if rd(va, len(want) // 2).hex() != want:
            raise SystemExit(f'patch_floor_inst_level.py: {va:#x} ({what}) is not stock: {rd(va, len(want) // 2).hex()}')
    code, sym = assemble()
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
    put(REGISTERED, bytes.fromhex('dff804f0'))                                      # ldr.w pc, [pc, #4]: not 4-byte aligned, so the
    put(REGISTERED + 6, struct.pack('<I', at + sym['il_registered'] | 1))           # address comes after the next two bytes
    log(f'[+] Helix Floor: Instrument Level (Global Settings {ACTIVE}, {LEVEL}; Guitar Pad to {PAD_TOP}), {len(code)} B of M4 code at {at:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
