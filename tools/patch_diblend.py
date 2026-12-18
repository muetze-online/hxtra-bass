#!/usr/bin/env python3
"""patch_diblend.py - DI Blend in the DSP: the unprocessed input added to the Main bus (docs/research/features/di-blend.md).

usage: patch_diblend.py <in .hxf | L6IA> <out .hxf | L6IA> [--fixed-db DB | --probe-knob hidden|shown | --before-select]
                       [--donor stock.hxf]

The M4 (src/m4/di_blend.s, tools/features/di_blend.py) sends the DI level, the DI Blend knob plus Output Level in dB, inside
USB Input Trim as 130000 + 100 * dB (100000: Off).
  Entry 2: src/sharc/di_blend.asm in Block 3 where tools/block3.py places it; USB out's writer 0x2aac arms the Input block's
           meters 0x2390, which capture (L + R) / 2, and the stereo bus reader 0x261a adds DB_GAIN times that to the Main bus;
           0x80's control function, outermost, takes the code into DB_GAIN and hands nothing of it on.
           DI Delay: the M4 sends 140000 + 10 * D (D samples, 0..960) in the same trim value, which the control function
           takes into DB_DELAY; the capture goes into a ring in DDR2 (ring(): free between NAM's tables and Heap 4, no stock
           code names it, tests/test_di_blend.py), zero-filled at boot by one LDR block, and the add reads it D samples back.
           The process entries of 0x2aac and 0x2390 and 0x80's control function hand on to what the registry held before
           this step (stock, or USB monitoring's, Gate Sidechain's and Auto-Gain's wrappers), so run it after
           tools/patch_usbmon.py, tools/patch_sidechain.py and tools/patch_autogain.py.
  Entry 3, Entry 0: the DI Blend knob on the Output block (patch_knob): slot 4, -120..+12 dB (KNOB_MAX), default Off (-120), shown and saved;
           DI Delay, slot 5, 0..20 ms (a copy of Glitz's Predelay, as tenths in ms), default 0, shown and saved; counts (5, 5, 5).
--fixed-db: DB_GAIN's start value in dB (default Off); a probe image without the knob plays the DI at this level.
--probe-knob: probe B, the knob alone (no DSP code): a fourth parameter on the Output block (Entry 3, slot 4, after the
           hidden `select`, which blob 1's map keeps at slot 3), a copy of Send's Dry Thru at -120 dB, and Entry 0's
           counts. hidden: shown 2, saved 2, all 4 (the knob neither shown nor saved: does a parameter the Output node
           does not know break the M4's batches for Pan and Level?). shown: 4, 4, 4, and the model's displayParamCount
           and presetParamCount 4 (the nameless `select` shows as knob 3).
"""
import argparse
import os
import re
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
GAIN, GAIN_CTRL = 0x80, 0x60f3e2        # the Level gain and its stock control function (patch_usbmon, patch_autogain)
MODEL = 'HelixStomp_AppDSPFlowOutputMain'  # Output A (Main); blob 1's map 58 writes slots 1 Pan, 2 Level, 3 select
KNOB_SRC = ('HD2_SendMono1', 'DryThru')  # float -120..+6 dB, displayType db, "Dry Thru"
OFF_DB = -120.0
KNOB_MAX = 12.0  # the named knob's top (bass, muetze 2026-12-05): Dry Thru's +6 dB raised; the M4 clamps at +40
KNOB_NAME, KNOB_LABEL = 'DIBlend', 'DI Blend'  # Entry 3 strings: the parameter (and its state, + 'State'), its display name
DELAY_SRC = ('HD2_ReverbGlitzMono', 'Predelay')  # float 0..0.2 s, displayType time (shown in ms), displayName and short name
DELAY_MAX = 20.0  # DI Delay's top, ms (muetze 2026-12-15); the M4 sends whole samples, round(48 * t)
DELAY_NAME, DELAY_LABEL, DELAY_SHORT = 'DIDelay', 'DI Delay', 'DI Dly'
DELAY_TYPE = 'tenths'  # 0.1 a click and 1 decimal everywhere (the Q knobs' type); the time types step 1 ms above 1 ms (time) or
# 5 ms (time_hi_res) and show whole ms from 10 ms (M4 0x28dfd4cc, 0x28dfe940; on the unit, M12d), so the value is in ms
DELAY_UNITS = 0xFFFF1063  # units: the formatter's " ms" case (0x28dff610); no Entry 3 string, the M4 only compares the number


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def gain_word(db):
    """DB_GAIN's word for db (None: Off)."""
    return 0 if db is None else f2u(10.0 ** (db / 20.0))


def dsp_asm(dm, pm, next_2aac=USB_OUT_PROC, next_2390=METER_PROC, db=None, next_ctrl=GAIN_CTRL):
    """di_blend.asm with its data at dm, its code at pm, handing 0x2aac's, 0x2390's and 0x80's control calls on to next_2aac,
    next_2390 and next_ctrl."""
    src = open(ASM).read().replace('DB_DM_BASE', f'{dm:#x}').replace('DB_PM_BASE', f'{pm:#x}')
    for name, old, new in (('NEXT_2AAC', USB_OUT_PROC, next_2aac), ('NEXT_2390', METER_PROC, next_2390),
                           ('NEXT_CTRL_80', GAIN_CTRL, next_ctrl)):
        line = f'.equ {name}, {old:#x}'
        assert line in src, line
        src = src.replace(line, f'.equ {name}, {new:#x}')
    return src.replace('GAIN_INIT', f'{gain_word(db):#x}')


def ring():
    """(DDR2 address, words) of di_blend.asm's delay ring."""
    src = open(ASM).read()
    return tuple(int(re.search(rf'^\.equ {k},\s*(\w+)', src, re.M).group(1), 0) for k in ('DB_RING', 'RING_N'))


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
    rows = {rid: registry_row(e2, rid) for rid in (USB_OUT, METER, BUS, GAIN)}
    if rows[BUS][1][5] != BUS_PROC:
        raise SystemExit(f'0x261a: process {rows[BUS][1][5]:#x}, not {BUS_PROC:#x}')
    dm, pm = dsp_place()
    secs, syms = pa.sasm.assemble(dsp_asm(dm, pm, rows[USB_OUT][1][5], rows[METER][1][5], db, rows[GAIN][1][4]),
                                  'di_blend.asm')
    ldr = []
    for sec in secs:
        ldr += (pa.pack_init_l48 if sec.kind == 'pm' else pa.pack_init_l32)(sec.addr, sec.words)
        log(f"[+] Entry 2: DI Blend {len(sec.words)} {'instructions' if sec.kind == 'pm' else 'words'} @ {sec.kind.upper()} {sec.addr:#x}")
    at, n = ring()
    ldr += pa.pack_init_l32(at, [0] * n)
    log(f"[+] Entry 2: DI Delay ring, {n} words zero-filled @ DDR2 {at:#x}")
    for rid, entry in ((USB_OUT, 'ENTRY_2AAC'), (METER, 'ENTRY_2390'), (BUS, 'ENTRY_261A')):
        addr, row = rows[rid]
        if row[5] == syms[entry]:
            raise SystemExit(f'{rid:#x}: entered by DI Blend already')
        log(f"[+] Entry 2: {rid:#x} now enters {syms[entry]:#x}, which hands on to {row[5]:#x}")
        ldr += pa.pack_init_l32(addr, row[:5] + [syms[entry]] + row[6:])
    addr, row = rows[GAIN]
    if row[4] == syms['CTRL_80']:
        raise SystemExit("0x80's control function is DI Blend's already")
    log(f"[+] Entry 2: 0x80's control function now {syms['CTRL_80']:#x}, which hands on to {row[4]:#x}")
    ldr += pa.pack_init_l32(addr, row[:4] + [syms['CTRL_80']] + row[5:])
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


def e3_rename(e3, S, k, name, labels):
    """Entry 3 with the model's parameter k (and its state) named `name` (`name` + 'State') and its meta values for the keys of
    `labels` the strings given (an int: that value as it is), each key once in its meta; the meta is copied past the end (the source's stays as it is)."""
    e3 = bytearray(e3)
    m = kp.find_model(kp.parse_entry3_full(bytes(e3)), MODEL)
    pr, sr = m['words'][11] + 32 * k, m['words'][10] + 20 * k
    prec, srec = list(struct.unpack_from('<8I', e3, pr)), list(struct.unpack_from('<5I', e3, sr))
    meta = [list(struct.unpack_from('<3I', e3, prec[1] + 12 * j)) for j in range(prec[0])]
    for key, label in labels.items():
        assert [t[0] for t in meta].count(S[key]) == 1, (key, meta)
        for t in meta:
            if t[0] == S[key]:
                t[2] = label if isinstance(label, int) else S[label]
    e3 += bytes((-len(e3)) % 4)
    prec[1], prec[2], srec[2] = len(e3), S[name], S[name + 'State']
    e3 += b''.join(struct.pack('<3I', *t) for t in meta)
    struct.pack_into('<8I', e3, pr, *prec)
    struct.pack_into('<5I', e3, sr, *srec)
    struct.pack_into('<I', e3, 8, len(e3))
    assert len(e3) <= kp.E3_MAX, f'Entry 3 {len(e3):#x} bytes > {kp.E3_MAX:#x}'
    return bytes(e3)


def patch_knob(l6ia_bytes, shown=False, named=False, before_select=False, log=print):
    """Entry 3 and Entry 0 with the DI knob on the Output block (slot 4, after the `select` blob 1's map 58 keeps at slot 3), a
    copy of Send's Dry Thru (-120..+6 dB, default Off at -120; named: top KNOB_MAX). Probe B (named False): the copy as it is, `hidden` counts (2, 2, 4)
    or `shown` (4, 4, 4) with the model's displayParamCount and presetParamCount 4. named: the feature's knob, named DI Blend
    (KNOB_NAME, its state KNOB_NAME + 'State', shown as KNOB_LABEL), shown and saved. before_select: its record before select's,
    counts (3, 3, 4), so the UI shows Pan, Level, DI Blend and hides select [hypothesis to test on the unit: the M4 indexes the
    Output node by slot, not by record; if by record, the knob would reach the node as select]."""
    assert not before_select or named
    e0, e3 = kp.get_entry_swapped(l6ia_bytes, 0), kp.get_entry_swapped(l6ia_bytes, 3)
    m = kp.find_model(kp.parse_entry3_full(e3), MODEL)
    assert [p['name'] for p in m['params']] == ['pan', 'gain', 'select'], m['params']
    assert m['meta']['displayParamCount'] == m['meta']['presetParamCount'] == '2', m['meta']
    name_idx = m['words'][2]
    delay = named and not before_select
    if named:
        e3, S = patch_teemah.patch_comp.e3_add_strings(e3, [KNOB_NAME, KNOB_NAME + 'State', KNOB_LABEL] + (
            [DELAY_NAME, DELAY_NAME + 'State', DELAY_LABEL, DELAY_SHORT] if delay else []))
    e3, slot = patch_teemah.e3_add_param(e3, MODEL, *KNOB_SRC, OFF_DB, top=KNOB_MAX if named else None)
    assert slot == 4
    if delay:
        e3, dslot = patch_teemah.e3_add_param(e3, MODEL, *DELAY_SRC, 0.0, top=DELAY_MAX)
        assert dslot == 5
    if named:
        e3 = e3_rename(e3, S, 3, KNOB_NAME, {'displayName': KNOB_LABEL})
        if delay:
            e3 = e3_rename(e3, S, 4, DELAY_NAME, {'displayName': DELAY_LABEL, 'displayNameShort': DELAY_SHORT,
                                                  'displayType': DELAY_TYPE, 'units': DELAY_UNITS})
        e3 = bytearray(e3)
        if before_select:
            po = kp.find_model(kp.parse_entry3_full(bytes(e3)), MODEL)['words'][11]
            sel, knob = bytes(e3[po + 64: po + 96]), bytes(e3[po + 96: po + 128])
            e3[po + 64: po + 128] = knob + sel
        struct.pack_into('<I', e3, 8, len(e3))
        assert len(e3) <= kp.E3_MAX, f'Entry 3 {len(e3):#x} bytes > {kp.E3_MAX:#x}'
        e3 = bytes(e3)
    n = 3 if before_select else 5 if delay else 4
    counts = (n, n, 5 if delay else 4) if shown or named else (2, 2, 4)
    e0 = e0_set_counts(e0, name_idx, (2, 2, 3), counts)
    if shown or named:
        e3 = e3_set_meta(e3, MODEL, {'displayParamCount': str(n), 'presetParamCount': str(n)})
    log(f"[+] {MODEL}: slot 4 {KNOB_LABEL if named else KNOB_SRC[1]} ({OFF_DB:g} dB"
        + (f'..{KNOB_MAX:+g}' if named else '') + ')'
        + (f', slot 5 {DELAY_LABEL} (0..{DELAY_MAX * 1000:g} ms)' if delay else '')
        + (', before select' if before_select else '') + f", Entry 0 counts (2, 2, 3) -> {counts}"
        + (f', Entry 3 displayParamCount/presetParamCount {n}' if shown or named else ''))
    new, _, _ = pa.l6ia.rebuild_archive(l6ia_bytes, {0: e0, 3: e3})
    return new


def patch(l6ia_bytes, db=None, before_select=False, log=print):
    """The feature: the DSP code (patch_dsp) and the DI Blend knob (patch_knob, named)."""
    return patch_knob(patch_dsp(l6ia_bytes, db, log), named=True, before_select=before_select, log=log)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', help='.hxf or L6IA')
    ap.add_argument('output')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--fixed-db', type=float, help="probe M2: DB_GAIN's start value in dB, the DSP code alone (no knob)")
    g.add_argument('--probe-knob', choices=('hidden', 'shown'), help='probe B: the knob alone, no DSP code')
    g.add_argument('--before-select', action='store_true', help="the feature with the knob's record before select's (a test)")
    ap.add_argument('--donor', help='Stock .hxf of the unit, when input is a raw L6IA and output a .hxf')
    a = ap.parse_args()
    data, is_hxf = pa.load_l6ia_from_any(a.input)
    if a.probe_knob:
        new = patch_knob(data, a.probe_knob == 'shown')
    elif a.fixed_db is not None:
        new = patch_dsp(data, a.fixed_db)
    else:
        new = patch(data, before_select=a.before_select)
    pa.save_l6ia_to_any(new, a.output, donor_hxf=a.input if is_hxf else a.donor)
    print(f'[+] Wrote {a.output}')


if __name__ == '__main__':
    main()
