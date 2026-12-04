#!/usr/bin/env python3
"""patch_diblend.py - DI Blend in the DSP: the unprocessed input added to the Main bus (docs/research/features/di-blend.md).

usage: patch_diblend.py <in .hxf | L6IA> <out .hxf | L6IA> [--fixed-db DB | --probe-knob hidden|shown] [--donor stock.hxf]

  Entry 2: src/sharc/di_blend.asm in Block 3 where tools/block3.py places it; USB out's writer 0x2aac arms the Input block's
           meters 0x2390, which capture (L + R) / 2, and the stereo bus reader 0x261a adds DB_GAIN times that to the Main bus.
           The process entries of 0x2aac and 0x2390 hand on to what the registry held before this step (stock, or USB
           monitoring's and Gate Sidechain's wrappers), so run it after tools/patch_usbmon.py and tools/patch_sidechain.py.
--fixed-db: DB_GAIN's start value in dB (default Off); a probe image without the knob plays the DI at this level.
--probe-knob: probe B, the knob alone (no DSP code): a fourth parameter on the Output block (Entry 3, slot 4, after the
           hidden `select`, which blob 1's map keeps at slot 3), a copy of Send's Dry Thru at -120 dB, and Entry 0's
           counts. hidden: shown 2, saved 2, all 4 (the knob neither shown nor saved: does a parameter the Output node
           does not know break the M4's batches for Pan and Level?). shown: 4, 4, 4, and the model's displayParamCount
           and presetParamCount 4 (the nameless `select` shows as knob 3).
"""
import argparse
import os
import struct

import block3
import nam_multi
import kit_patch_amp as kp
import patch_amp as pa
import patch_teemah
from patch_autogain import registry_row

ASM = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src', 'sharc', 'di_blend.asm')
FLAG = 'HX_DI_BLEND'
USB_OUT, USB_OUT_PROC = 0x2aac, 0x8ce11  # USB out's writer and its stock process code
METER, METER_PROC = 0x2390, 0x8da6a     # the meter and its stock process code
BUS, BUS_PROC = 0x261a, 0x8d88a         # the stereo bus reader and its stock process code
MODEL = 'HelixStomp_AppDSPFlowOutputMain'  # Output A (Main); blob 1's map 58 writes slots 1 Pan, 2 Level, 3 select
KNOB_SRC = ('HD2_SendMono1', 'DryThru')  # float -120..+6 dB, displayType db, "Dry Thru"
OFF_DB = -120.0


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def gain_word(db):
    """DB_GAIN's word for db (None: Off)."""
    return 0 if db is None else f2u(10.0 ** (db / 20.0))


def dsp_asm(dm, pm, next_2aac=USB_OUT_PROC, next_2390=METER_PROC, db=None):
    """di_blend.asm with its data at dm, its code at pm, handing 0x2aac's and 0x2390's calls on to next_2aac and next_2390."""
    src = open(ASM).read().replace('DB_DM_BASE', f'{dm:#x}').replace('DB_PM_BASE', f'{pm:#x}')
    for name, old, new in (('NEXT_2AAC', USB_OUT_PROC, next_2aac), ('NEXT_2390', METER_PROC, next_2390)):
        line = f'.equ {name}, {old:#x}'
        assert line in src, line
        src = src.replace(line, f'.equ {name}, {new:#x}')
    return src.replace('GAIN_INIT', f'{gain_word(db):#x}')


def dsp_size():
    """(data words, instructions) of di_blend.asm."""
    secs, _ = pa.sasm.assemble(dsp_asm(nam_multi.B3, nam_multi.NW3), 'di_blend.asm')
    pm = [s for s in secs if s.kind == 'pm']
    return sum(len(s.words) for s in secs if s.kind == 'dm'), max(s.addr + len(s.words) for s in pm) - min(s.addr for s in pm)


def dsp_place():
    """(DM base, PM base) of di_blend.asm (tools/block3.py)."""
    return block3.place(FLAG)


def patch_dsp(l6ia_bytes, db=None, log=print):
    """Entry 2: the DSP code at dsp_place(); the process entries of 0x2aac, 0x2390 and 0x261a entering it."""
    entries = pa.l6ia.parse(l6ia_bytes)
    e2 = l6ia_bytes[entries[2]['payload_off']: entries[2]['payload_off'] + entries[2]['payload_len']]
    rows = {rid: registry_row(e2, rid) for rid in (USB_OUT, METER, BUS)}
    if rows[BUS][1][5] != BUS_PROC:
        raise SystemExit(f'0x261a: process {rows[BUS][1][5]:#x}, not {BUS_PROC:#x}')
    dm, pm = dsp_place()
    secs, syms = pa.sasm.assemble(dsp_asm(dm, pm, rows[USB_OUT][1][5], rows[METER][1][5], db), 'di_blend.asm')
    ldr = []
    for sec in secs:
        ldr += (pa.pack_init_l48 if sec.kind == 'pm' else pa.pack_init_l32)(sec.addr, sec.words)
        log(f"[+] Entry 2: DI Blend {len(sec.words)} {'instructions' if sec.kind == 'pm' else 'words'} @ {sec.kind.upper()} {sec.addr:#x}")
    for rid, entry in ((USB_OUT, 'ENTRY_2AAC'), (METER, 'ENTRY_2390'), (BUS, 'ENTRY_261A')):
        addr, row = rows[rid]
        if row[5] == syms[entry]:
            raise SystemExit(f'{rid:#x}: entered by DI Blend already')
        log(f"[+] Entry 2: {rid:#x} now enters {syms[entry]:#x}, which hands on to {row[5]:#x}")
        ldr += pa.pack_init_l32(addr, row[:5] + [syms[entry]] + row[6:])
    log(f"[+] Entry 2: DI gain word DM {syms['DB_GAIN']:#x} = {gain_word(db):#x} ({'Off' if db is None else f'{db} dB'})")
    new, _, _ = pa.l6ia.rebuild_archive(l6ia_bytes, {2: pa.l6ia.swap32(pa.inject_sharc_ldr_blocks(e2, ldr))})
    return new


def e0_set_counts(e0, name_idx, old, new):
    """Entry 0 with the model's UI Model Info Table row (bytes 24..35: parameters shown, saved in a preset, all) changed
    from `old` to `new`, each a triple (patch_comp.e0_set_param_counts's row, any counts)."""
    e0 = bytearray(e0)
    segs = pa._parse_e0_segments(e0)
    A = pa.e0_device(segs)
    fo = lambda va, ln=4: pa._e0_vaddr_to_foff(segs, va, ln)
    tab = struct.unpack_from('<I', e0, fo(A.TAB2_BASE_PTR))[0]
    _, cnt = pa._decode_thumb_movw(e0[fo(A.TAB2_CNT_INSN): fo(A.TAB2_CNT_INSN) + 4])
    rows = [tab + 44 * i for i in range(cnt) if struct.unpack_from('<I', e0, fo(tab + 44 * i))[0] == name_idx]
    assert len(rows) == 1, f'{len(rows)} rows for string {name_idx} in the UI Model Info Table'
    r = fo(rows[0] + 24, 12)
    assert struct.unpack_from('<3I', e0, r) == tuple(old), f'row counts {struct.unpack_from("<3I", e0, r)}, not {old}'
    struct.pack_into('<3I', e0, r, *new)
    return bytes(e0)


def e3_set_meta(e3, model_name, values):
    """Entry 3 with the model's meta records `values` ({key: string}) pointing at those strings, which Entry 3 has."""
    e3 = bytearray(e3)
    _, _, _, S = patch_teemah.patch_comp.e3_strings(e3)
    info = kp.parse_entry3_full(bytes(e3))
    m = kp.find_model(info, model_name)
    assert sum(x['words'][1] == m['words'][1] for x in info['models']) == 1, f'{model_name} shares its meta'
    recs = {key: off for off, key, *_ in m['meta_recs']}
    for key, val in values.items():
        struct.pack_into('<I', e3, recs[key] + 8, S[val])
    return bytes(e3)


def patch_knob(l6ia_bytes, shown=False, log=print):
    """Probe B: Entry 3 and Entry 0 with the DI knob on the Output block, nothing else (see --probe-knob)."""
    e0, e3 = kp.get_entry_swapped(l6ia_bytes, 0), kp.get_entry_swapped(l6ia_bytes, 3)
    m = kp.find_model(kp.parse_entry3_full(e3), MODEL)
    assert [p['name'] for p in m['params']] == ['pan', 'gain', 'select'], m['params']
    assert m['meta']['displayParamCount'] == m['meta']['presetParamCount'] == '2', m['meta']
    e3, slot = patch_teemah.e3_add_param(e3, MODEL, *KNOB_SRC, OFF_DB)
    assert slot == 4
    counts = (4, 4, 4) if shown else (2, 2, 4)
    e0 = e0_set_counts(e0, m['words'][2], (2, 2, 3), counts)
    if shown:
        e3 = e3_set_meta(e3, MODEL, {'displayParamCount': '4', 'presetParamCount': '4'})
    log(f"[+] {MODEL}: slot 4 {KNOB_SRC[1]} ({OFF_DB:g} dB), Entry 0 counts (2, 2, 3) -> {counts}"
        + (', Entry 3 displayParamCount/presetParamCount 4' if shown else ''))
    new, _, _ = pa.l6ia.rebuild_archive(l6ia_bytes, {0: e0, 3: e3})
    return new


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', help='.hxf or L6IA')
    ap.add_argument('output')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--fixed-db', type=float, help="DB_GAIN's start value in dB (default Off)")
    g.add_argument('--probe-knob', choices=('hidden', 'shown'), help='probe B: the knob alone, no DSP code')
    ap.add_argument('--donor', help='Stock .hxf of the unit, when input is a raw L6IA and output a .hxf')
    a = ap.parse_args()
    data, is_hxf = pa.load_l6ia_from_any(a.input)
    new = patch_knob(data, a.probe_knob == 'shown') if a.probe_knob else patch_dsp(data, a.fixed_db)
    pa.save_l6ia_to_any(new, a.output, donor_hxf=a.input if is_hxf else a.donor)
    print(f'[+] Wrote {a.output}')


if __name__ == '__main__':
    main()
