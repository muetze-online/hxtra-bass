#!/usr/bin/env python3
"""patch_floor_click.py - the Metronome block on the Helix Floor (floor_overlay feature click; stock base only), as the
HX Stomp's (tools/patch_click.py, its docstring has the model): Looper > Metronome > Metronome, a click on every beat of
the preset's tempo, with the same knobs, kernel and DSP cost. Its preset ID is 381, not the Stomp's 181: the Floor has
181 in use (one of its DSP flow I/O models, Adresskarte Stomp-Floor), 380..383 are free on both units.

  Entries 0, 4, 5  patch_click.click_model on kit_patch_amp's Floor branch (FLOOR_E0, FLOOR_DB): Table 1, Table 2 and the
                   browser lists moved into the unused Entry 2 copy at the start of segment 2 (from 0x28001000), the model
                   in Entry 4, its blob and a clone of the mono effect host's composite in Entry 5. Entry 4's string
                   section goes back home (patch_comp.e3_reclaim; on the Stomp a later build step does that), so the
                   entry grows by the model alone, and a later feature's strings (di_blend) grow it there in place; Entry 5
                   written compact (e4_compact), without the old copy of Blob 0 add-model leaves
  Entry 2          the Blob 0 buffer enlarged (patch_dist.floor_expand_blob0, as dist_mix does), src/sharc/click.asm right
                   under DI Blend's place in Block 3 (patch_floor_diblend.place(), taken or not), and primitive 0x0128's
                   registry row entering it. The row gets what kit_patch_amp.patch_kernel writes on the Stomp: the control
                   functions and instance sizes of primitive 0x822's row, here the Floor's own (read and checked below)

Not here (Entwicklungsweg Floor O4b): the Stomp's tools/features/metronome.py (the block's category and icon, the
Looper's tests, LED colour, footswitch assignment). The model has no category meta, as on the Stomp.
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
import patch_floor_diblend
from patch_autogain import registry_row

PRESET_ID = 381
# Device block: Helix Floor 3.80.0. The primitive's registry row as stock, and 0x822's, whose words 1..4, 6 and 7 the
# Stomp's hook copies (the Stomp's 0x822 row: 0x611e90, 0, 0x611ef4, 0x611ddd, ..., 0x91, 0x0d).
PRIM_ROW = [0x0128, 0x60c266, 0, 0x60c2b1, 0x60c1f5, 0x8cf39, 0x09, 0x04]
TEMPLATE_ROW = [0x0822, 0x61343a, 0, 0x61349e, 0x613387, 0x8e01a, 0x91, 0x0d]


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


def patch(l6ia_bytes, log=print):
    """The feature: model, kernel, registry row."""
    db = kit.FLOOR_DB
    e0, e3, e4, info = patch_click.click_model(l6ia_bytes, db, PRESET_ID, log)
    e3 = patch_comp.e3_reclaim(e3)      # the string section back home over the stock table add-model left dead
    e4 = e4_compact.compact(e4)         # without Blob 0's old copy, as dist_mix writes Entry 5 (run on the unit)
    e2 = patch_dsp(l6ia_bytes, log)
    return l6ia.rebuild_archive(l6ia_bytes, {0: e0, 2: e2, db.META: e3, db.DB: e4})[0]


if __name__ == '__main__':
    raise SystemExit('patch_floor_click.py: run through tools/floor_overlay.py --features click')
