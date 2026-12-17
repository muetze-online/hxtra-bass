#!/usr/bin/env python3
"""patch_floor_click.py - the Metronome block on the Helix Floor (floor_overlay feature click; stock base only), as the
HX Stomp's (tools/patch_click.py, its docstring has the model): Looper > Metronome > Metronome, a click on every beat of
the preset's tempo, with the same knobs, kernel and DSP cost. Its preset ID is 381, not the Stomp's 181: the Floor has
181 in use (one of its DSP flow I/O models, Adresskarte Stomp-Floor), 380..383 are free on both units.

  Entries 0, 4, 5  patch_click.click_model on kit_patch_amp's Floor branch (FLOOR_E0, FLOOR_DB): Table 1, Table 2 and the
                   browser lists moved into the unused Entry 2 copy at the start of segment 2 (from 0x28001000), the model
                   in Entry 4, its blob and a clone of the mono effect host's composite in Entry 5. Entry 4's string
                   section goes back home (patch_comp.e3_add_strings, home=True; on the Stomp a later build step does that), so the
                   entry grows by the model alone, and a later feature's strings (di_blend) grow it there in place; Entry 5
                   written compact (e4_compact), without the old copy of Blob 0 add-model leaves
  Entry 2          the Blob 0 buffer enlarged (patch_dist.floor_expand_blob0, as dist_mix does), src/sharc/click.asm right
                   under DI Blend's place in Block 3 (patch_floor_diblend.place(), taken or not), and primitive 0x0128's
                   registry row entering it. The row gets what kit_patch_amp.patch_kernel writes on the Stomp: the control
                   functions and instance sizes of primitive 0x822's row, here the Floor's own (read and checked below)

  Entry 0 M4   the Stomp's tools/features/metronome.py at the Floor's addresses (O4b): src/m4/floor/floor_metronome.s at the
               top of the unused Entry 2 copy (CODE_TOP; the relocated tables grow from its bottom; segment 0, where the
               other Floor modules go, is at 0x10000000, out of a bl's reach from the app at 0x28...), a bl from both of the signal flow's slot category loads (SLOTS) and from each
               Looper test (LOOPER_TESTS), the footswitch assign's block category call (ASSIGN), a b.w over the LED colour
               lookup's first two instructions (LED), and block category 0x19 (Unknown) renamed Metronome, teal, Icon_Tempo
               Its off picture is Icon_Tempo too, not dimmed as on the Stomp: a new image copies Entry 8's record table, and
               Entry 8 (60 104 B) would outgrow its 64 KiB partition (partition_guard)

The Stomp's Bypass Assign knob refresh (0x28dbbbf4) has no own function on the Floor: its code is in the redraw (0x2809e49c),
whose two Looper tests are here. The footswitch press tests the category on two paths (0x280b6402, 0x280b6558), the Stomp on
one. The model has no category meta, as on the Stomp. Sites found 2026-12-17 (Ghidra, Adresskarte Stomp-Floor). Image D had only the first slot load: on the unit the
slot kept Looper's picture, as a preset load rebuilds the path (0x280d1d38); that load and the footswitch LED's Looper test
(0x280b43aa) came from a scan of every caller of the block info reader 0x28148ccc that loads the category.
"""
import os
import struct

import block3
import e2_compact
import e4_compact
import kit_patch_amp as kit
import l6ia
import patch_click
import patch_comp
import patch_dist
import m4asm
import patch_amp as pa
import patch_floor_diblend
from patch_autogain import registry_row
from patch_floor_mirror import offset

PRESET_ID = 381
# Device block: Helix Floor 3.80.0. The primitive's registry row as stock, and 0x822's, whose words 1..4, 6 and 7 the
# Stomp's hook copies (the Stomp's 0x822 row: 0x611e90, 0, 0x611ef4, 0x611ddd, ..., 0x91, 0x0d).
PRIM_ROW = [0x0128, 0x60c266, 0, 0x60c2b1, 0x60c1f5, 0x8cf39, 0x09, 0x04]
TEMPLATE_ROW = [0x0822, 0x61343a, 0, 0x61349e, 0x613387, 0x8e01a, 0x91, 0x0d]

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_metronome.s')
# (site, its stock bytes, the module's entry, what the site is); each site's block info as the reader's record, category +0xc
SLOTS = (
    (0x280d2108, '9df82020', 'metronome_slot_r2_20', "the signal flow's slot category: one block changed"),
    (0x280d1de0, '9df84030', 'metronome_slot_r3_40', "the signal flow's slot category: a path rebuilt (preset load)"),
)
LOOPER_TESTS = (
    (0x2809e6f4, '9df85030', 'metronome_cat_r3_50', 'Bypass Assign redraw: the footswitch knob scale'),
    (0x2809eb56, '9df85030', 'metronome_cat_r3_50', 'Bypass Assign redraw: MIDI In shown'),
    (0x2809f360, '9df82830', 'metronome_cat_r3_28', 'Bypass Assign turn: a footswitch down'),
    (0x2809f446, '9df82830', 'metronome_cat_r3_28', 'Bypass Assign turn: a footswitch up'),
    (0x2809f4d0, '9df82830', 'metronome_cat_r3_28', 'Bypass Assign turn: past the last footswitch'),
    (0x280b6402, '9df82830', 'metronome_cat_r3_28', "a footswitch press: its blocks' toggle"),
    (0x280b6558, '9df82830', 'metronome_cat_r3_28', "a footswitch press: its blocks' toggle, the second path"),
    (0x280a875c, '9df83830', 'metronome_cat_r3_38', 'controller assign: a MIDI CC allowed'),
    (0x280a9e6a, '9df83420', 'metronome_cat_r2_34', "a block change: a looper's bypass assignments dropped"),
    (0x280b43aa, '9df84830', 'metronome_cat_r3_48', "a footswitch's LED and label: a looper's own"),
)
ASSIGN_TARGET = 0x28147968                 # the block category getter (model, preset ID, &category); the Stomp's 0x28e0f064
ASSIGN = (0x280be316, '89f027fb', 'metronome_assign_cat', "the footswitch assign's block category call (bl 0x28147968)")
LED = (0x2808ad58, '04381228', 'metronome_led_colour', "the footswitch LED's colour lookup: subs r0, #4; cmp r0, #0x12")
CATEGORIES, METRONOME = 0x280f835c, 0x19    # 0x2c-byte records {name[0x11], short[0xb], colour, dim colour, icon, icon off}
UNKNOWN_STOCK = bytes.fromhex('556e6b6f776e0000000000000000000000556e6b6f776e00000000008080800080808000d6010000d6010000')
BROWSER = 18                                # Looper (Image F); the Stomp lists it under Volume/Pan (patch_click.BROWSER)
NAME = b'Metronome'                         # patch_click.DISPLAY
COLOURS = (0x3cceb5, 0x21665d)              # Volume, Send, Return and FX Loop's
ICON, ICON_NAME = 0x202, b'Icon_Tempo'      # the Floor's image index (the Stomp's 0x181)
CODE_TOP = kit.FLOOR_E0.TABLE_HOME[2]      # the end of the unused Entry 2 copy, 0x2807bdc0


def place():
    """(PM base, PM end) of the kernel: right under DI Blend's data, from an even address."""
    n = patch_click.kernel_size()
    top = block3.pm_at(patch_floor_diblend.place()[0])
    return top - n - (n & 1), top


def cost():
    """The Block 3 words it takes (floor_budget.NEEDS)."""
    lo, top = place()
    return block3.nw(top) - block3.nw(lo)


def patch_dsp(l6ia_bytes, log=print):
    """Entry 2: Blob 0's buffer enlarged, the kernel, and the primitive's row entering it."""
    e = l6ia.parse(l6ia_bytes)[2]
    e2 = l6ia_bytes[e['payload_off']: e['payload_off'] + e['payload_len']]
    e2, _ = patch_dist.floor_expand_blob0(e2)
    pm, top = place()
    lo, hi = block3.nw(pm), block3.nw(top)
    assert lo >= patch_floor_diblend.BLOCK3[0]
    for tag, cnt, addr, _ in e2_compact.blocks(e2)[1]:
        a, b = (block3.nw(addr & ~1), block3.nw((addr + cnt + 1) & ~1)) if tag in (2, 5) else (addr, addr + cnt)
        if 0xe0000 <= addr < patch_floor_diblend.BLOCK3[1] and a < hi and b > lo:
            raise SystemExit(f'patch_floor_click.py: Block 3 {a:#x}..{b:#x} (LDR tag {tag}) overlaps {lo:#x}..{hi:#x}')
    at, row = registry_row(e2, PRIM_ROW[0])
    if row != PRIM_ROW:
        raise SystemExit(f'patch_floor_click.py: primitive {PRIM_ROW[0]:#x} has row {[hex(x) for x in row]}, not the stock one')
    if registry_row(e2, TEMPLATE_ROW[0])[1] != TEMPLATE_ROW:
        raise SystemExit(f'patch_floor_click.py: primitive {TEMPLATE_ROW[0]:#x} is not stock')
    secs, syms = kit.sasm.assemble(open(patch_click.ASM).read().replace('KIT_PM_BASE', f'{pm:#08x}'), 'click.asm')
    assert [(s.kind, s.addr) for s in secs] == [('pm', pm)] and pm + len(secs[0].words) <= top, secs
    entry = syms.get('CUSTOM_AMP_ENTRY', pm)
    ldr = kit.pack_init_l48(pm, secs[0].words)
    ldr += kit.pack_init_l32(at, [PRIM_ROW[0]] + TEMPLATE_ROW[1:5] + [entry] + TEMPLATE_ROW[6:])
    log(f'[+] Helix Floor: Metronome kernel, {len(secs[0].words)} instructions at PM {pm:#x} ({hi - lo} words of Block 3); '
        f'primitive {PRIM_ROW[0]:#06x} (row {at:#x}) enters {entry:#x}')
    return l6ia.swap32(kit.inject_sharc_ldr_blocks(e2, ldr))


def patch_m4(e0, stock_e0, log=print):
    """Entry 0 with the module at the top of the Entry 2 copy, its sites calling it and the Metronome's block category.
    stock_e0: Entry 0 before the feature, whose bytes the module's place must still have (no table reached it)."""
    for va, want, _, what in SLOTS + LOOPER_TESTS + (ASSIGN, LED):
        at = offset(e0, va, 4)
        if e0[at:at + 4].hex() != want:
            raise SystemExit(f'patch_floor_click.py: {va:#x} ({what}) is not stock: {e0[at:at + 4].hex()}')
    rec = CATEGORIES + 0x2c * METRONOME
    at = offset(e0, rec, 0x2c)
    if e0[at:at + 0x2c] != UNKNOWN_STOCK:
        raise SystemExit('patch_floor_click.py: block category 0x19 is not the stock Unknown')
    code, sym = m4asm.assemble_module(SRC)
    assert len(code) <= 0x100, 'tests/test_floor_click.py keeps the copy stock below the top 256 B'
    va = (CODE_TOP - len(code)) & ~3
    o = offset(e0, va, len(code))
    if e0[o:o + len(code)] != stock_e0[offset(stock_e0, va, len(code)):][:len(code)]:
        raise SystemExit(f'patch_floor_click.py: {va:#x}..{CODE_TOP:#x}, the top of the Entry 2 copy, is in use')
    e0 = bytearray(e0)
    e0[o:o + len(code)] = code
    for site, _, name, _ in SLOTS + LOOPER_TESTS + (ASSIGN,):
        hw1, hw2 = struct.unpack('<2H', pa.thumb_bw(site, va + sym[name]))
        o = offset(e0, site, 4)
        e0[o:o + 4] = struct.pack('<2H', hw1, hw2 | 0x4000)      # BL
    o = offset(e0, LED[0], 4)
    e0[o:o + 4] = pa.thumb_bw(LED[0], va + sym[LED[2]])
    o = offset(e0, rec, 0x2c)
    e0[o:o + 0x2c] = NAME.ljust(0x11, b'\0') + NAME.ljust(0xb, b'\0') + struct.pack('<4I', *COLOURS, ICON, ICON)
    log(f'[+] Helix Floor: Metronome block category, icon and {len(LOOPER_TESTS)} Looper tests, '
        f'{len(code)} B of M4 code at {va:#x}')
    return bytes(e0)


def patch(l6ia_bytes, log=print):
    """The feature: model, kernel, registry row, and how the block looks and assigns."""
    db = kit.FLOOR_DB
    e0, e3, e4, info = patch_click.click_model(l6ia_bytes, db, PRESET_ID, log, browser=BROWSER)
    e0 = patch_m4(e0, kit.get_entry_swapped(l6ia_bytes, 0), log)
    e3 = patch_comp.e3_add_strings(e3, (), home=True)[0]   # the string section back home over the stock table add-model left dead
    e4 = e4_compact.compact(e4)         # without Blob 0's old copy, as dist_mix writes Entry 5 (run on the unit)
    e2 = patch_dsp(l6ia_bytes, log)
    return l6ia.rebuild_archive(l6ia_bytes, {0: e0, 2: e2, db.META: e3, db.DB: e4})[0]


if __name__ == '__main__':
    raise SystemExit('patch_floor_click.py: run through tools/floor_overlay.py --features click')
