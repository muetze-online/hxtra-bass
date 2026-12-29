#!/usr/bin/env python3
"""patch_floor_click.py - the Metronome block on the Helix Floor (floor_overlay feature click), as the
HX Stomp's (tools/patch_click.py, its docstring has the model): Volume/Pan > Metronome > Metronome, a click on every beat of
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
                   functions and instance sizes of primitive 0x822's row, here the Floor's own (read and checked below).
                   On the Unbound base: the kernel in DDR2 (floor_sharc.py), primitive 0x0838 (its NAM has 0x0128)

  Entry 0 M4   the Stomp's tools/features/metronome.py at the Floor's addresses: src/m4/floor/floor_metronome.s at the
               top of the unused Entry 2 copy (CODE_TOP; the relocated tables grow from its bottom; segment 0, where the
               other Floor modules go, is at 0x10000000, out of a bl's reach from the app at 0x28...), a bl from the block
               add's browser category load (ADD_SWITCH), the footswitch assign's block category call (ASSIGN), a b.w over
               the LED colour lookup's first two instructions (LED), and block category 0x19 (Unknown) renamed Metronome,
               teal, Icon_Tempo. Its off picture is Icon_Tempo too, not dimmed as on the Stomp: a new image copies Entry 8's
               record table, and Entry 8 (60 104 B) would outgrow its 64 KiB partition (partition_guard)

Listed under Volume/Pan (muetze 2026-12-18, as upstream's HX Stomp), it takes that category's teal pictures in the signal
flow and no Looper test sees it, so the Looper-era hooks (two slot category loads, ten Looper tests; Images D to F) are gone.
The add switch (0x28090602, the Stomp's 0x28d952d0) is the same code as the Stomp's: category 8 (four Wah IDs) and 10 to the
EXP toe switch 0xc on, 0x10 (Volume/Pan) to it off; the Metronome goes on as a plain effect. The block category getter has a
second caller (0x2807ce70), as on the Stomp (0x28d9013a), which upstream leaves alone. Sites found 2026-12-18 (Ghidra).
"""
import os
import struct

import block3
import e2_compact
import e4_compact
import floor_block
import floor_sharc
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
# On the Unbound base 0x0128 is its NAM's; there another unused primitive (kit_patch_amp.UNUSED_SHARC_PRIMS; 0x012e is the Hold
# Sustain's on the Stomp, 0x0100's code the Input Sidechain's there), its row as stock on both bases
NAM_PRIM, NAM_PRIM_ROW = (0x0838, 0x2000b0), [0x0838, 0x60d1bc, 0, 0, 0x60d0f6, 0x8d0dd, 0x08, 0x04]
TEMPLATE_ROW = [0x0822, 0x61343a, 0, 0x61349e, 0x613387, 0x8e01a, 0x91, 0x0d]

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_metronome.s')
# (site, its stock bytes, the module's entry, what the site is)
ADD_SWITCH = (0x28090602, '9df82830', 'metronome_add_cat', "a block add's browser category load: ldrb.w r3, [sp, #0x28]")
ASSIGN_TARGET = 0x28147968                 # the block category getter (model, preset ID, &category); the Stomp's 0x28e0f064
ASSIGN = (0x280be316, '89f027fb', 'metronome_assign_cat', "the footswitch assign's block category call (bl 0x28147968)")
LED = (0x2808ad58, '04381228', 'metronome_led_colour', "the footswitch LED's colour lookup: subs r0, #4; cmp r0, #0x12")
CATEGORIES, METRONOME = 0x280f835c, 0x19    # 0x2c-byte records {name[0x11], short[0xb], colour, dim colour, icon, icon off}
UNKNOWN_STOCK = bytes.fromhex('556e6b6f776e0000000000000000000000556e6b6f776e00000000008080800080808000d6010000d6010000')
BROWSER = 16                                # Volume/Pan, as the Stomp (patch_click.BROWSER; Images D to F: 18, Looper)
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
    nam, n = floor_sharc.nam(e2), patch_click.kernel_size()
    pm, top = (floor_sharc.place('click')[1], floor_sharc.place('click')[1] + 3 * n) if nam else place()
    lo, hi = (0, 0) if nam else (block3.nw(pm), block3.nw(top))
    assert nam or lo >= patch_floor_diblend.BLOCK3[0]
    for tag, cnt, addr, _ in e2_compact.blocks(e2)[1]:
        a, b = (block3.nw(addr & ~1), block3.nw((addr + cnt + 1) & ~1)) if tag in (2, 5) else (addr, addr + cnt)
        if 0xe0000 <= addr < patch_floor_diblend.BLOCK3[1] and a < hi and b > lo:
            raise SystemExit(f'patch_floor_click.py: Block 3 {a:#x}..{b:#x} (LDR tag {tag}) overlaps {lo:#x}..{hi:#x}')
    want = NAM_PRIM_ROW if nam else PRIM_ROW
    at, row = registry_row(e2, want[0])
    if row != want:
        raise SystemExit(f'patch_floor_click.py: primitive {want[0]:#x} has row {[hex(x) for x in row]}, not the stock one')
    if registry_row(e2, TEMPLATE_ROW[0])[1] != TEMPLATE_ROW:
        raise SystemExit(f'patch_floor_click.py: primitive {TEMPLATE_ROW[0]:#x} is not stock')
    secs, syms = kit.sasm.assemble(open(patch_click.ASM).read().replace('KIT_PM_BASE', f'{pm:#08x}'), 'click.asm')
    assert [(s.kind, s.addr) for s in secs] == [('pm', pm)] and pm + secs[0].unit * len(secs[0].words) <= top, secs
    entry = syms.get('CUSTOM_AMP_ENTRY', pm)
    ldr = floor_sharc.install(e2, 'click', secs)[1] if nam else floor_sharc.pack(secs[0])
    ldr += kit.pack_init_l32(at, [want[0]] + TEMPLATE_ROW[1:5] + [entry] + TEMPLATE_ROW[6:])
    log(f'[+] Helix Floor: Metronome kernel, {len(secs[0].words)} instructions at PM {pm:#x} ({'DDR2' if nam else f'{hi - lo} words of Block 3'}); '
        f'primitive {want[0]:#06x} (row {at:#x}) enters {entry:#x}')
    return l6ia.swap32(kit.inject_sharc_ldr_blocks(e2, ldr))


def patch_m4(e0, stock_e0, log=print):
    """Entry 0 with the module at the top of the Entry 2 copy, its sites calling it and the Metronome's block category.
    stock_e0: Entry 0 before the feature, whose bytes the module's place must still have (no table reached it)."""
    for va, want, _, what in (ADD_SWITCH, ASSIGN, LED):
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
    for site, _, name, _ in (ADD_SWITCH, ASSIGN):
        hw1, hw2 = struct.unpack('<2H', pa.thumb_bw(site, va + sym[name]))
        o = offset(e0, site, 4)
        e0[o:o + 4] = struct.pack('<2H', hw1, hw2 | 0x4000)      # BL
    o = offset(e0, LED[0], 4)
    e0[o:o + 4] = pa.thumb_bw(LED[0], va + sym[LED[2]])
    o = offset(e0, rec, 0x2c)
    e0[o:o + 0x2c] = NAME.ljust(0x11, b'\0') + NAME.ljust(0xb, b'\0') + struct.pack('<4I', *COLOURS, ICON, ICON)
    log(f'[+] Helix Floor: Metronome block category, icon, add switch, assign and LED, {len(code)} B of M4 code at {va:#x}')
    return bytes(e0)


def patch(l6ia_bytes, log=print):
    """The feature: model, kernel, registry row, and how the block looks and assigns."""
    db = kit.FLOOR_DB
    prim = patch_click.PRIM             # upstream's file: the model's member is the primitive it names
    if floor_sharc.nam(floor_sharc.entry2(l6ia_bytes)):
        patch_click.PRIM = NAM_PRIM
    try:
        e0, e3, e4, info = patch_click.click_model(l6ia_bytes, db, PRESET_ID, log, browser=BROWSER)
    finally:
        patch_click.PRIM = prim
    e0 = patch_m4(e0, kit.get_entry_swapped(l6ia_bytes, 0), log)
    e3 = floor_block.state_tags(e3, info['model_id'])       # upstream's model step writes the Stomp's state word
    e3 = patch_comp.e3_add_strings(e3, (), home=True)[0]   # the string section back home over the stock table add-model left dead
    e4 = e4_compact.compact(e4)         # without Blob 0's old copy, as dist_mix writes Entry 5 (run on the unit)
    e2 = patch_dsp(l6ia_bytes, log)
    return l6ia.rebuild_archive(l6ia_bytes, {0: e0, 2: e2, db.META: e3, db.DB: e4})[0]


if __name__ == '__main__':
    raise SystemExit('patch_floor_click.py: run through tools/floor_overlay.py --features click')
