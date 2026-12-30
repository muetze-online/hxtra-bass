#!/usr/bin/env python3
"""patch_floor_auto_gain.py - Global Setting Auto-Gain on the Helix Floor (floor_overlay feature auto_gain; needs dist_mix):
Global Settings > LoXtra (tools/patch_floor_menu.py) > "Dist Mix / Auto-Gain" Off (the default) or On, as Global Settings > Distortion
on the HX Stomp (tools/features/dist_xover.py).

The Stomp's way (the setting inside USB Input Trim, split and posted by DSP code) reaches only the DSP with the USB input. The
Floor runs blocks on two, so here the M4 sets a hidden parameter in each block (patch_dist.AG_PARAM, which patch_dist's
hidden_ag adds): src/m4/floor/floor_auto_gain.s, behind Entry 0's segment 0 (patch_floor_mirror.add_code). No DSP code.

The setting is a virtual one (patch_floor_virtual, 'auto_gain.switch'), so a record no build has written reads as Off. It was the
spare ID 118 until 2026-12-28, whose stock default is 1 and saved on every unit: it would read On after an install. The spare ID
left, 130, has the stock default 8 (0..9). The menu shows the label and the texts, so this feature goes after virtual.
Checked 2026-12-13: tests/test_floor_auto_gain.py (emulator, on the built image). On a unit 2026-12-29 (beside
NAM): Off from the factory, and the level between Off and On as meant on both paths."""
import os
import struct

import floor_setting_ids as ids
import kit_patch_amp as kp
import l6ia
import m4asm
import patch_comp
import patch_dist
import patch_floor_inst_level as il
import patch_floor_virtual as vs
from patch_floor_mirror import add_code, assemble, jump, offset

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_auto_gain.s')

# Device block: Helix Floor 3.80.0, Entry 0
(ID, LABEL, _, _), = vs.AUTO_GAIN
JUMPS = (                                       # a firmware function's start, its first bytes, our entry
    (0x2811f2cc, '2de9f04f0d46afb0', 'ag_model', "a model into a block's node"),
    (0x2814f448, '2de9f04f0d468db0', 'ag_set', "the Global Settings' setter"),
    (0x28150efc, 'f8b50f480f4c05f0', 'ag_reset', 'every Global Setting to its default'),
)
STOCK = (                                       # what the module calls or reads, by its first bytes
    (0x28150f04, '6dfc', "the reset's first call"),
    (0x28150f3c, '98804e28ac804e28', "the reset's literals: the settings' mutex and store"),
    (0x28125f98, '014b18687047', "the DSP model's context"),
    (0x2811d67c, '2de9f0414568dff86080', "the DSP model's lock"),
    (0x2811d750, '38b5446804f11005', "the DSP model's unlock"),
    (0x2811672c, '084640f087b8', "an instance's parameter count"),
    (0x28116734, '084611461a4640f029b9', "an instance's parameter by index"),
    (0x281167bc, '084611461a4640f0edb9', 'a parameter to the DSP'),
)


def reset_else(e0, got):
    """The address of il_reset_else, where Instrument Level's reset goes on to; got: the jump at the reset's start. It has to stay the
    first: it tells the reset to factory settings, which clears the instruments' names, from a restore by its caller (lr)."""
    code, sym = m4asm.assemble_module(il.SRC)
    base = (struct.unpack('<I', got[4:])[0] & ~1) - sym['il_reset']
    at, word = offset(e0, base + sym['il_reset'], 16), offset(e0, base + sym['il_reset_else'], 4)
    if bytes(e0[at:at + 16]) != bytes(code[sym['il_reset']:sym['il_reset'] + 16]) or any(e0[word:word + 4]):
        raise SystemExit(f"patch_floor_auto_gain.py: the reset is neither stock nor Instrument Level's: {got.hex()}")
    return base + sym['il_reset_else']


def patch(l6ia_bytes, log=print):
    """The image with the setting in Entry 0 (and nothing else); patch_dist must have added AG_PARAM before."""
    e0, e3 = (kp.get_entry_swapped(l6ia_bytes, i) for i in (0, patch_dist.FLOOR_DEV['META']))
    models = [m['name'] for m in kp.parse_entry3_full(e3)['models']
              if m['params'] and m['params'][-1]['name'] == patch_dist.AG_PARAM]
    if not models:
        raise SystemExit(f'patch_floor_auto_gain.py: no model has the parameter {patch_dist.AG_PARAM} (feature dist_mix)')
    for va, want, what in STOCK:
        at = offset(e0, va, len(want) // 2)
        if e0[at:at + len(want) // 2].hex() != want:
            raise SystemExit(f'patch_floor_auto_gain.py: {va:#x} ({what}) is not stock: {e0[at:at + len(want) // 2].hex()}')
    if ID not in vs.installed(lambda va, n: e0[offset(e0, va, n):offset(e0, va, n) + n]):
        raise SystemExit('patch_floor_auto_gain.py: the image has no virtual setting for it (feature virtual goes before)')
    container = ids.field('auto_gain.switch')[1]
    code, sym = assemble(SRC, vs.head('auto_gain.switch') + f'.equ AUTO_GAIN_SWITCH_ID, {ID:#x}\n'
                         f'.equ AUTO_GAIN_SWITCH_CONTAINER, {container}\n')
    code = bytearray(code)
    after = None                                # il_reset_else's address, with inst_level in the image
    for va, want, name, what in JUMPS:
        at = offset(e0, va, 8)
        got = bytes(e0[at:at + 8])
        if name == 'ag_set' and got[:4] == jump(0)[:4]:
            code[sym['ag_set_else']:sym['ag_set_else'] + 4] = got[4:]       # virtual's vs_set
        elif name == 'ag_reset' and got[:4] == jump(0)[:4]:
            after = reset_else(e0, got)
        elif name == 'ag_set' or got.hex() != want:
            raise SystemExit(f'patch_floor_auto_gain.py: {va:#x} ({what}) is not as expected: {got.hex()}')
    assert code[sym['ag_name']:sym['ag_name'] + 4] == bytes(4)
    struct.pack_into('<I', code, sym['ag_name'], patch_comp.e3_strings(e3)[3][patch_dist.AG_PARAM])
    e0, va = add_code(e0, bytes(code))
    e0 = bytearray(e0)

    def put(at, new):
        o = offset(e0, at, len(new))
        e0[o:o + len(new)] = new
    for at, _, name, _ in JUMPS:
        if name == 'ag_reset' and after:
            put(after, struct.pack('<I', (va + sym[name]) | 1))
        else:
            put(at, jump(va + sym[name]))
    log(f'[+] Helix Floor: Auto-Gain (Global Setting {ID:#x}), {len(code)} B at '
        f'{va:#x}, for {len(models)} distortions')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
