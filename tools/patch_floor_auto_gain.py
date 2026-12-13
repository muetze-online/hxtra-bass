#!/usr/bin/env python3
"""patch_floor_auto_gain.py - Global Setting Auto-Gain on the Helix Floor (floor_overlay feature auto_gain; needs dist_mix):
Global Settings > Preferences, page 2, "Dist Mix / Auto-Gain" On (the default) or Off, as Global Settings > Distortion on the HX
Stomp (tools/features/auto_gain.py).

The Stomp's way (the setting inside USB Input Trim, split and posted by DSP code) reaches only the DSP with the USB input. The
Floor runs blocks on two, so here the M4 sets a hidden parameter in each block (patch_dist.AG_PARAM, which patch_dist's
hidden_ag adds): src/m4/floor/floor_auto_gain.s, behind Entry 0's segment 0 (patch_floor_mirror.add_code). No DSP code.

The setting is a spare ID of the firmware's own store (118; HX Unbound Floor takes 74 and 122), so the unit saves it with the
others; its row goes on the first empty place of Preferences page 2, after the Unbound base's own. Addresses of the setting's page, labels
and value text: HX Unbound Floor's helix-floor/docs/FINDINGS.md and floor/dsp_meter.py (GPL-3.0, addresses only).
Checked 2026-12-13: tests/test_floor_auto_gain.py (emulator, on the built image). Not yet run on a unit."""
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_comp
import patch_dist
from patch_floor_mirror import add_code, jump, offset

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_auto_gain.s')

# Device block: Helix Floor 3.80.0, Entry 0
ID, LABEL = 118, b'Dist Mix\nAuto-Gain'         # the last line shows on top
LABELS, LABEL_LEN = (0x28097c58, 0x28098acc), 27    # long and short labels, IDs 0..0x88
PAGE2, EMPTY = 0x280c3e98, 0x17e                # Preferences page 2's six IDs (u16)
PAGE2_STOCK = (127, 136)                        # Auto Impedance, Link Dual Cabs
JUMPS = (                                       # a firmware function's start, its first bytes, the module's entry over them
    (0x2811f2cc, '2de9f04f0d46afb0', 'ag_model', "a model into a block's node"),
    (0x2814f448, '2de9f04f0d468db0', 'ag_set', "the Global Settings' setter"),
    (0x28150efc, 'f8b50f480f4c05f06dfc', 'ag_reset', 'every Global Setting to its default'),
    (0x280941c0, '2de9f0432ded028b', 'ag_text', "a setting's value text"),
)
STOCK = (                                       # what the module calls or reads, by its first bytes
    (0x28150f3c, '98804e28ac804e28', "the reset's literals: the settings' mutex and store"),
    (0x28125f98, '014b18687047', "the DSP model's context"),
    (0x2811d67c, '2de9f0414568dff86080', "the DSP model's lock"),
    (0x2811d750, '38b5446804f11005', "the DSP model's unlock"),
    (0x2811672c, '084640f087b8', "an instance's parameter count"),
    (0x28116734, '084611461a4640f029b9', "an instance's parameter by index"),
    (0x281167bc, '084611461a4640f0edb9', 'a parameter to the DSP'),
)


def patch(l6ia_bytes, log=print):
    """The image with the setting in Entry 0 (and nothing else); patch_dist must have added AG_PARAM before."""
    e0, e3 = (kp.get_entry_swapped(l6ia_bytes, i) for i in (0, patch_dist.FLOOR_DEV['META']))
    models = [m['name'] for m in kp.parse_entry3_full(e3)['models']
              if m['params'] and m['params'][-1]['name'] == patch_dist.AG_PARAM]
    if not models:
        raise SystemExit(f'patch_floor_auto_gain.py: no model has the parameter {patch_dist.AG_PARAM} (feature dist_mix)')
    for va, want, what in [(va, b, what) for va, b, _, what in JUMPS] + list(STOCK):
        at = offset(e0, va, len(want) // 2)
        if e0[at:at + len(want) // 2].hex() != want:
            raise SystemExit(f'patch_floor_auto_gain.py: {va:#x} ({what}) is not stock: {e0[at:at + len(want) // 2].hex()}')
    page = struct.unpack_from('<6H', e0, offset(e0, PAGE2, 12))
    if page[:2] != PAGE2_STOCK or EMPTY not in page:
        raise SystemExit(f'patch_floor_auto_gain.py: Preferences page 2 is {page}')
    code, sym = m4asm.assemble_module(SRC)
    code = bytearray(code)
    assert code[sym['ag_name']:sym['ag_name'] + 4] == bytes(4)
    struct.pack_into('<I', code, sym['ag_name'], patch_comp.e3_strings(e3)[3][patch_dist.AG_PARAM])
    e0, va = add_code(e0, bytes(code))
    e0 = bytearray(e0)

    def put(at, new):
        o = offset(e0, at, len(new))
        e0[o:o + len(new)] = new
    for table in LABELS:
        o = offset(e0, table + LABEL_LEN * ID, LABEL_LEN)
        assert e0[o:o + LABEL_LEN] == bytes(LABEL_LEN) and len(LABEL) < LABEL_LEN, f'setting {ID} has a label'
        put(table + LABEL_LEN * ID, LABEL)
    put(PAGE2 + 2 * page.index(EMPTY), struct.pack('<H', ID))
    for at, _, name, _ in JUMPS:
        put(at, jump(va + sym[name]))
    log(f'[+] Helix Floor: Auto-Gain (Global Setting {ID}, Preferences page 2, place {page.index(EMPTY) + 1}), {len(code)} B at '
        f'{va:#x}, for {len(models)} distortions')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
