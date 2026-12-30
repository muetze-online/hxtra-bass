#!/usr/bin/env python3
"""patch_floor_diblend.py - DI Blend on the Helix Floor (floor_overlay feature di_blend): a DI Blend knob on each
of the four Output blocks (path 1A, 1B, 2A, 2B), as the HX Stomp's on its one (tools/patch_diblend.py; -120..+12 dB, Off at the
bottom, the default). It adds the unprocessed Input 1A, (L + R) / 2 before the input's gate, to what that block sends on, at the
knob plus Output Level, wherever the block sends to (Multi, path 2, XLR, 1/4", Send, Digital, USB).

  Entry 2  src/sharc/floor_di_blend.asm at the top of the SHARC's free Block 3 (place()), beside NAM in DDR2 (tools/floor_sharc.py).
           Both DSPs boot it, only DSP 0 captures
           and adds (its docstring says how). 0x25e6, 0x2390, 0x261a and 0x2618 enter it with their process code, 0x80 with
           its control function; it hands on to what they entered before. DI Delay's ring in DDR2, the HX Stomp's
           (patch_diblend.ring(): same address and size, free on the Floor too between Heap 6's end and Heap c), zero-filled
           by one LDR block.
  Entry 0  src/m4/floor/floor_di_blend.s behind segment 0 (patch_floor_mirror.add_code), entered from four firmware functions
           (JUMPS), and the Output model's counts (2, 2, 4) -> (4, 4, 6)
  Entry 4  the knobs (patch_diblend's, same names, ranges and display) as the Output model's third and fourth record, DI Blend on
           slot 4, DI Delay (0..20 ms, tenths, " ms": the Floor's formatter has the HX Stomp's units case 0xFFFF1063, 0x28123884)
           on slot 5, before the hidden select: a block holds, shows and saves its model's first values by record (stock: Pan and
           Level), so a saved preset, turning, Snapshots and Controller Assign take them as they are. Only the Output view's first
           page counts a fixed two knobs, on the Home screen and in Pedal Edit mode: UI makes it four. Stock presets have two values
           and load as before, the knobs Off and 0 ms; presets with DI Blend alone (three values) load with 0 ms.

Known limit (inferred from the code, not tried): a preset saved with this has four values for each Output block. The stock firmware
takes only the first two for paths 1A and 2A, but every one for 1B and 2B, where it knows two: it would stop loading such a preset.
The addresses are our own (Entwicklungsweg Floor 8c); the DSP's graph: src/sharc/floor_di_blend.asm.
Checked 2026-12-13: tests/test_floor_di_blend.py (both emulators, on the built image). On a unit 2026-12-14: level, gate and
targets measured; with UI poked in, the knob shows, turns, is assigned and follows Snapshots on all four blocks. 2026-12-30: after
Off and On the DI Delay starts with silence."""
import os
import re
import struct

import block3
import e2_compact
import floor_sharc
import kit_patch_amp as kp
import l6ia
import m4asm
import patch_amp as pa
import patch_comp
import patch_diblend
import patch_dist
from patch_autogain import registry_row
from patch_diblend import (DELAY_LABEL, DELAY_MAX, DELAY_NAME, DELAY_SHORT, DELAY_SRC, DELAY_TYPE, DELAY_UNITS, KNOB_LABEL,
                           KNOB_MAX, KNOB_NAME, KNOB_SRC, OFF_DB)
from patch_floor_mirror import add_code, jump, offset


def f2u(x):
    """A float's float32 bits (patch_diblend had it before next's version)."""
    return struct.unpack('<I', struct.pack('<f', x))[0]


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASM = os.path.join(ROOT, 'src', 'sharc', 'floor_di_blend.asm')
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_di_blend.s')

# Device block: Helix Floor 3.80.0
MODEL, TRIM = 'HD2_AppDSPFlowOutput', 'usbInGain0_1'
KNOB_AT, KNOB_SLOT = 2, 4                     # DI Blend: the Output model's third record, slot 4 (floor_di_blend.s KNOB)
DELAY_AT, DELAY_SLOT = 3, 5                   # DI Delay: its fourth, slot 5 (floor_di_blend.s DELAY); the hidden select follows
BLOCK3 = 0xe729a, 0xe8000                       # the SHARC's free Block 3 (normal words), as floor_overlay.BASES' block3
ROWS = (                                        # registry id, its row's word (4 control, 5 process), stock, name, our entry
    (0x25e6, 5, 0x8dc1f, 'NEXT_25E6', 'ENTRY_25E6'),
    (0x2390, 5, 0x8db5f, 'NEXT_2390', 'ENTRY_2390'),
    (0x261a, 5, 0x8d953, 'NEXT_261A', 'ENTRY_261A'),
    (0x2618, 5, 0x8d93b, 'NEXT_2618', 'ENTRY_2618'),
    (0x80, 4, 0x61095d, 'NEXT_CTRL_80', 'CTRL_80'),
)
JUMPS = (                                       # a firmware function's start, its first bytes, the module's entry over them
    (0x28120b24, '2de9f0418ab0cde90623', 'db_set', 'a value to a block'),
    (0x28118dcc, '2de9f04184b01546', 'db_target', "an Output block's target"),
    (0x28116ce8, '2de9f0470d46904601f12c0240f69e71', 'db_init', "an Output block's defaults (replaced whole)"),
    (0x28144f50, '2de9f04f2ded028b0b78', 'db_entry', "a preset's entry to its block"),
)
UI = (                                          # the Output view's first page (movs #knobs, cmp #last): address, stock, ours, what
    (0x280ad6c0, '0227', '0427', 'Home, a target with one page: knobs drawn'),
    (0x280ad8aa, '0227', '0427', 'Home, a target with Powercab and DT pages: knobs drawn'),
    (0x280ba4c4, '0226', '0426', 'Pedal Edit, a target with one page: knobs drawn'),
    (0x280ba6d2, '0226', '0426', 'Pedal Edit, a target with Powercab and DT pages: knobs drawn'),
    (0x280ba3e0, '012e', '032e', 'Pedal Edit: the last knob a footswitch may pick'),
)
STOCK = (                                       # what the module calls, by its first bytes
    (0x281245c0, '08461146bbf706be', "the Model Info Table's reader"),
    (0x28116734, '084611461a4640f029b9', "an instance's parameter by index"),
    (0x28116768, '084611461a4640f043ba', "an instance's parameter by name"),
    (0x281167bc, '084611461a4640f0edb9', 'a parameter to the DSP'),
    (0x2814fa98, 'fc664e28', "the I/O settings' records, in their setter"),
    (0x2811d67c, '2de9f0414568dff86080', "the DSP model's lock"),
    (0x2811d750, '38b5446804f11005', "the DSP model's unlock"),
)


def ring_equs():
    """{DB_RING, RING_N, DL_MAX} of the HX Stomp's di_blend.asm: the Floor's ring is the same."""
    src = open(patch_diblend.ASM).read()
    return {k: int(re.search(rf'^\.equ {k},\s*(\w+)', src, re.M).group(1), 0) for k in ('DB_RING', 'RING_N', 'DL_MAX')}


def dsp_asm(dm, pm, nexts=None):
    """floor_di_blend.asm with its data at dm, its code at pm, handing on to nexts ({NEXT_*: address}, default stock)."""
    src = open(ASM).read().replace('DB_DM_BASE', f'{dm:#x}').replace('DB_PM_BASE', f'{pm:#x}')
    for k, v in ring_equs().items():
        m = re.search(rf'^\.equ {k},\s*(\w+)', src, re.M)
        assert m and int(m.group(1), 0) == v, f'floor_di_blend.asm: {k} is not the HX Stomp\'s {v:#x}'
    for _, _, stock, name, _ in ROWS:
        line = f'.equ {name}, {stock:#x}'
        assert line in src, line
        src = src.replace(line, f'.equ {name}, {(nexts or {}).get(name, stock):#x}')
    return src


# The guards beside NAM (floor_sharc.py), on chip: only bus 8's writer (bit 3: buses 8 and up), a meter while armed and the readers of
# buses an Output block's DI goes to enter the code in DDR2. In SIMD mode a jump needs both halves: a needless entry is possible, a missed
# one isn't (S0 and S1 may come back changed, the process code takes nothing in them)
GUARD = {
    'ENTRY_25E6': ('DM(DB_SAVE) = R0;', 'R0 = DM(0, I0);', 'BTST R0 BY 3;', 'R0 = DM(DB_SAVE);', 'IF SZ JUMP {idle};'),
    'ENTRY_2390': ('DM(DB_SAVE) = R0;', 'R0 = DM(DB_ARM);', 'R0 = PASS R0;', 'R0 = DM(DB_SAVE);', 'IF EQ JUMP {idle};'),
    'ENTRY_261A': ('DM(DB_SAVE) = R0;', 'DM(DB_SAVE + 2) = R1;', 'R1 = DM(0, I0);', 'R0 = DM(DB_ON);', 'BTST R0 BY R1;',
                   'R0 = DM(DB_SAVE);', 'R1 = DM(DB_SAVE + 2);', 'IF SZ JUMP {idle};'),
    'ENTRY_2618': ('DM(DB_SAVE) = R0;', 'DM(DB_SAVE + 2) = R1;', 'R1 = DM(0, I0);', 'R0 = DM(DB_ON);', 'R0 = LSHIFT R0 BY -10;',
                   'BTST R0 BY R1;', 'R0 = DM(DB_SAVE);', 'R1 = DM(DB_SAVE + 2);', 'IF SZ JUMP {idle};'),
}


def nam_asm(dm, pm, nexts=None):
    """dsp_asm() with its guards beside NAM."""
    src = dsp_asm(dm, pm, nexts) + f'\n.section pm {floor_sharc.SLOTS["di_blend"].guard:#x}\n'
    for _, _, _, idle, entry in ROWS[:4]:
        src += f'G_{entry}:\n' + ''.join(f'    {x.format(idle=idle)}\n' for x in GUARD[entry]) + f'    JUMP {entry};\n'
    return src


def dsp_size():
    """(data words, instructions) of floor_di_blend.asm."""
    secs, _ = pa.sasm.assemble(dsp_asm(BLOCK3[0], block3.pm_at(BLOCK3[0])), 'floor_di_blend.asm')
    return tuple(sum(len(s.words) for s in secs if s.kind == k) for k in ('dm', 'pm'))


def place():
    """(DM base, PM base): the code up to the top of Block 3 from an even address, its data right under it."""
    n_dm, n_pm = dsp_size()
    pm = block3.pm_at(BLOCK3[1]) - n_pm - (n_pm & 1)
    return block3.nw(pm) - n_dm, pm


def cost():
    """The Block 3 words it takes (floor_budget.NEEDS)."""
    return BLOCK3[1] - place()[0]


def patch_dsp(l6ia_bytes, log=print):
    """Entry 2 with the DSP code and the five registry rows entering it."""
    e = l6ia.parse(l6ia_bytes)[2]
    e2 = l6ia_bytes[e['payload_off']: e['payload_off'] + e['payload_len']]
    nam = floor_sharc.nam(e2)
    dm, pm = floor_sharc.place('di_blend') if nam else place()
    assert nam or dm >= BLOCK3[0]
    for tag, cnt, addr, _ in e2_compact.blocks(e2)[1]:
        lo, hi = (block3.nw(addr & ~1), block3.nw((addr + cnt + 1) & ~1)) if tag in (2, 5) else (addr, addr + cnt)
        if not nam and 0xe0000 <= addr < BLOCK3[1] and hi > dm:
            raise SystemExit(f'patch_floor_diblend.py: Block 3 is taken up to {hi:#x} (LDR tag {tag}), {dm:#x} is needed')
    rows = {rid: registry_row(e2, rid) for rid, *_ in ROWS}
    for rid, k, stock, *_ in ROWS:
        if rows[rid][1][k] != stock:
            raise SystemExit(f'patch_floor_diblend.py: {rid:#x} enters {rows[rid][1][k]:#x}, not {stock:#x}')
    secs, syms = pa.sasm.assemble((nam_asm if nam else dsp_asm)(dm, pm), 'floor_di_blend.asm')
    e2, ldr = floor_sharc.install(e2, 'di_blend', secs) if nam else (e2, [x for sec in secs for x in floor_sharc.pack(sec)])
    at, n = patch_diblend.ring()
    ldr += pa.pack_init_l32(at, [0] * n)
    for rid, k, _, _, entry in ROWS:
        addr, row = rows[rid]
        ldr += pa.pack_init_l32(addr, row[:k] + [syms.get('G_' + entry, syms[entry])] + row[k + 1:])
    where = 'in DDR2' if nam else f'{BLOCK3[1] - dm} words of Block 3'
    log(f'[+] Helix Floor: DI Blend, DSP code at PM {pm:#x}, data at DM {dm:#x}: {where}; '
        f'{", ".join(f"{r[0]:#x}" for r in ROWS)} enter it; DI Delay ring, {n} words zero-filled @ DDR2 {at:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {2: l6ia.swap32(pa.inject_sharc_ldr_blocks(e2, ldr))})[0]


def insert_param(e3, S, src_model, src_param, at, slot, top, default, name, labels):
    """Entry 4 with a copy of src_model's float parameter src_param as the Output model's record `at` (the records from `at` on
    move one up), on slot `slot`, its range's top and default changed, named `name` (state `name` + 'State', appended to the
    states) and its meta values for the keys of `labels` the strings given (an int: that value as it is); the model's parameter
    and state tables and the meta are copied past the end (the source's stay as they are)."""
    e3 = bytearray(e3)
    info = kp.parse_entry3_full(bytes(e3))
    m, src = kp.find_model(info, MODEL), kp.find_model(info, src_model)
    k = [p['name'] for p in src['params']].index(src_param)
    d = list(m['words'])
    n_st, n_par = d[6], d[7]
    prec = list(struct.unpack_from('<8I', e3, src['words'][11] + 32 * k))
    srec = list(struct.unpack_from('<5I', e3, src['words'][10] + 20 * k))
    assert prec[3] == 3 and srec[3] == 3 and srec[4] == k, f'{src_model}.{src_param} is not a float of state {k}'
    meta = [list(struct.unpack_from('<3I', e3, prec[1] + 12 * i)) for i in range(prec[0])]
    for key, label in labels.items():
        assert [t[0] for t in meta].count(S[key]) == 1, (key, meta)
        for t in meta:
            if t[0] == S[key]:
                t[2] = label if isinstance(label, int) else S[label]
    e3 += bytes(-len(e3) & 3)
    prec[1], prec[2], prec[4], prec[6], prec[7] = len(e3), S[name], slot, f2u(top), f2u(default)
    srec[2], srec[4] = S[name + 'State'], n_st
    e3 += b''.join(struct.pack('<3I', *t) for t in meta)
    d[6], d[7] = n_st + 1, n_par + 1
    d[10] = len(e3)
    e3 += bytes(e3[m['words'][10]: m['words'][10] + 20 * n_st]) + struct.pack('<5I', *srec)
    d[11] = len(e3)
    old = bytes(e3[m['words'][11]: m['words'][11] + 32 * n_par])
    e3 += old[:32 * at] + struct.pack('<8I', *prec) + old[32 * at:]
    struct.pack_into('<14I', e3, m['off'], *d)
    struct.pack_into('<I', e3, 8, len(e3))
    return bytes(e3)


def meta_with_knobs(e3):
    """(Entry 4 with DI Blend and DI Delay, the trim's string index, the model's name index)."""
    m = kp.find_model(kp.parse_entry3_full(e3), MODEL)
    assert m['name'] == MODEL and [(p['name'], p['slot']) for p in m['params']][:3] == [('pan', 1), ('gain', 2), ('select', 3)] \
        and m['words'][6] == 3, (m['params'], m['words'])
    assert m['meta']['displayParamCount'] == m['meta']['presetParamCount'] == '2', m['meta']
    e3, S = patch_comp.e3_add_strings(e3, [KNOB_NAME, KNOB_NAME + 'State', KNOB_LABEL,
                                           DELAY_NAME, DELAY_NAME + 'State', DELAY_LABEL, DELAY_SHORT])
    e3 = insert_param(e3, S, *KNOB_SRC, KNOB_AT, KNOB_SLOT, KNOB_MAX, OFF_DB, KNOB_NAME, {'displayName': KNOB_LABEL})
    e3 = insert_param(e3, S, *DELAY_SRC, DELAY_AT, DELAY_SLOT, DELAY_MAX, 0.0, DELAY_NAME,
                      {'displayName': DELAY_LABEL, 'displayNameShort': DELAY_SHORT, 'displayType': DELAY_TYPE,
                       'units': DELAY_UNITS})
    e3 = patch_diblend.e3_set_meta(e3, MODEL, {'displayParamCount': '4', 'presetParamCount': '4'})
    return e3, S[TRIM], m['words'][2]


def set_counts(e0, name_idx, old, new):
    """Entry 0 with the model's Table 2 counts (shown, saved, all) old -> new."""
    e0 = bytearray(e0)
    fo, _, _, tab, cnt = patch_dist.e0_tables(e0)
    rows = [tab + 44 * i for i in range(cnt) if struct.unpack_from('<I', e0, fo(tab + 44 * i))[0] == name_idx]
    assert len(rows) == 1, f'{len(rows)} rows for string {name_idx} in the UI Model Info Table'
    r = fo(rows[0] + 24, 12)
    assert struct.unpack_from('<3I', e0, r) == old, struct.unpack_from('<3I', e0, r)
    struct.pack_into('<3I', e0, r, *new)
    return bytes(e0)


def patch(l6ia_bytes, log=print):
    """The feature: DSP code, knob and M4 code."""
    i_meta = patch_dist.FLOOR_DEV['META']
    e0, e3 = (kp.get_entry_swapped(l6ia_bytes, i) for i in (0, i_meta))
    for va, want, what in [(va, b, what) for va, b, _, what in JUMPS + UI] + list(STOCK):
        at = offset(e0, va, len(want) // 2)
        if e0[at:at + len(want) // 2].hex() != want:
            raise SystemExit(f'patch_floor_diblend.py: {va:#x} ({what}) is not stock: {e0[at:at + len(want) // 2].hex()}')
    l6ia_bytes = patch_dsp(l6ia_bytes, log)
    e3, trim, name_idx = meta_with_knobs(e3)
    e0 = set_counts(e0, name_idx, (2, 2, 4), (4, 4, 6))
    code, sym = m4asm.assemble_module(SRC)
    code = bytearray(code)
    assert code[sym['db_trim']:sym['db_trim'] + 4] == bytes(4)
    struct.pack_into('<I', code, sym['db_trim'], trim)
    e0, va = add_code(e0, bytes(code))
    e0 = bytearray(e0)
    for at, _, name, _ in JUMPS:
        o = offset(e0, at, 8)
        e0[o:o + 8] = jump(va + sym[name])
    for at, _, new, _ in UI:
        o = offset(e0, at, 2)
        e0[o:o + 2] = bytes.fromhex(new)
    log(f'[+] Helix Floor: DI Blend, {KNOB_LABEL} ({OFF_DB:g}..{KNOB_MAX:+g} dB) and {DELAY_LABEL} (0..{DELAY_MAX:g} ms) on the four Output blocks,'
        f' {len(code)} B of M4 code at {va:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0), i_meta: e3})[0]
