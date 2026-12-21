#!/usr/bin/env python3
"""patch_transient_shaper.py - the Transient Shaper in the browser: Dynamics > Mono and Dynamics > Stereo (build.py step with
HX_TRANSIENT_SHAPER=1; tools/features/transient_shaper.py).

    patch_transient_shaper.py <in .hxf|.l6ia> <out .hxf|.l6ia> [--donor <stock .hxf>]

The stock firmware 3.80.0 has the Transient Shaper's code, knobs and DSP cost (preset IDs 586 mono and 587 stereo, in
Table 1), but no browser item for it. The preset load takes a block's kind only from a table the boot builds out of the
browser lists (or from the legacy models' table), so a preset with the model is dropped as a whole, and HX Edit hides it
(its catalog marks it hidden: tools/hxedit_patch.py shows it for an image that lists it). This step appends one item per
model to its Dynamics list, a copy of the Autoswell's item in the same list (block kind, -1, preset ID, the model's name
from Table 1 and the UI model table), and moves the two lists to free room as add-model does
(patch_amp.add_model_entry0 step 4): the end of segment 6 on the HX Stomp and XL, the relocated tables' home on a unit that
has one (kit_patch_amp's Helix Floor branch, A.TABLE_HOME). Entry 0 data only, no code; the names come from the image.

Knobs (Entry 3, stock): Attack and Sustain -30..+30 dB, Gain +-12 dB, Sensitivity 0..1, Mix 0..1, Level -60..+6 dB.
"""
import argparse
import struct

import l6ia
import patch_amp as pa

# (preset ID, browser list = 4 * category + folder, preset ID of the item it copies there); the same on HX Stomp, XL and
# Helix Floor 3.80.0 (each has both IDs in Table 1 and in no browser list)
MODELS = ((586, 12, 361),           # Transient Shaper (mono)   -> Dynamics > Mono,   as Autoswell (mono)
          (587, 13, 362))           # Transient Shaper (stereo) -> Dynamics > Stereo, as Autoswell (stereo)
KIND = 1                            # the block kind the Dynamics items have (copied from the template item, checked)
ITEM = 48                           # a browser item: u32 kind, u32 name index, i32 -1, u16 preset ID @12, char[26] name @14
NAME = 26
UI_ROW = 44                         # a UI model table row: u32 name index, char[16] short name @4


class _E0:
    def __init__(self, e0, amp):
        self.e0, self.amp = bytearray(e0), amp
        self.segs = amp._parse_e0_segments(self.e0)
        self.A = amp.e0_device(self.segs)

    def rd(self, va, n):
        o = self.amp._e0_vaddr_to_foff(self.segs, va, n)
        return bytes(self.e0[o:o + n])

    def wr(self, va, data):
        o = self.amp._e0_vaddr_to_foff(self.segs, va, len(data))
        self.e0[o:o + len(data)] = data

    def u32(self, va):
        return struct.unpack('<I', self.rd(va, 4))[0]

    def count(self, insn):
        return self.amp._decode_thumb_movw(self.rd(insn, 4))[1]

    def table1(self):
        base = self.u32(self.A.TAB1_BASE_PTRS[0])
        return {pid: ni for ni, pid, _, _ in (struct.unpack('<IHHI', self.rd(base + 12 * i, 12))
                                              for i in range(self.count(self.A.TAB1_CNT_INSN)))}

    def short_name(self, name_idx):
        base = self.u32(self.A.TAB2_BASE_PTR)
        for i in range(self.count(self.A.TAB2_CNT_INSN)):
            row = self.rd(base + UI_ROW * i, UI_ROW)
            if struct.unpack_from('<I', row)[0] == name_idx:
                return row[4:20].split(b'\0')[0]
        raise SystemExit(f'patch_transient_shaper: name index {name_idx:#x} is not in the UI model table')

    def blist(self, slot):
        p, n = self.u32(self.A.BLIST_PTR_TAB + 4 * slot), self.u32(self.A.BLIST_CNT_TAB + 4 * slot)
        return (self.rd(p, ITEM * n) if p and n else b'')

    def listed(self):
        return {struct.unpack_from('<H', raw, ITEM * k + 12)[0]
                for raw in map(self.blist, range(self.amp.E0_BLIST_SLOTS)) for k in range(len(raw) // ITEM)}


def items(e0, amp=pa):
    """{browser list: [(kind, name index, preset ID, name)]} of an Entry 0."""
    E = _E0(e0, amp)
    out = {}
    for slot in range(amp.E0_BLIST_SLOTS):
        raw = E.blist(slot)
        for k in range(len(raw) // ITEM):
            kind, ni, _, pid = struct.unpack_from('<IIiH', raw, ITEM * k)
            out.setdefault(slot, []).append((kind, ni, pid, raw[ITEM * k + 14:ITEM * k + 14 + NAME].split(b'\0')[0]))
    return out


def patch_e0(e0, models=MODELS, amp=pa):
    """Entry 0 with a browser item for each of models -> (new Entry 0, report lines)."""
    E = _E0(e0, amp)
    t1, listed = E.table1(), E.listed()
    lists, report = {}, []
    for pid, slot, template in models:
        if pid not in t1:
            raise SystemExit(f'patch_transient_shaper: preset ID {pid} is not in Table 1')
        if pid in listed:
            raise SystemExit(f'patch_transient_shaper: preset ID {pid} is in a browser list already')
        raw = lists.setdefault(slot, bytearray(E.blist(slot)))
        tpl = [bytearray(raw[ITEM * k:ITEM * (k + 1)]) for k in range(len(raw) // ITEM)
               if struct.unpack_from('<iH', raw, ITEM * k + 8) == (-1, template)]
        if len(tpl) != 1:
            raise SystemExit(f'patch_transient_shaper: preset ID {template} is {len(tpl)} times in browser list {slot}')
        item = tpl[0]
        kind = struct.unpack_from('<I', item)[0]
        if kind != KIND:
            raise SystemExit(f'patch_transient_shaper: list {slot} holds block kind {kind}, not {KIND}')
        name = E.short_name(t1[pid])
        struct.pack_into('<IIiH', item, 0, kind, t1[pid], -1, pid)
        item[14:14 + NAME] = name[:NAME - 1].ljust(NAME, b'\0')
        raw += item
        report.append(f'preset ID {pid}: list {slot} item {len(raw) // ITEM - 1}, "{name.decode("latin1")}"')
    home = getattr(E.A, 'TABLE_HOME', None)
    if home is None:
        hdr, poff, slen, dst, nxt = E.segs[6]
        assert slen % 4 == 0 and nxt == poff + slen
        va = dst + slen
    else:
        va = amp.floor_table_home(E.e0, E.segs, E.A, E.u32(E.A.TAB1_BASE_PTRS[0]), E.u32(E.A.TAB2_BASE_PTR),
                                  E.count(E.A.TAB2_CNT_INSN))
    moved = bytearray()
    if home is not None and va + sum(map(len, lists.values())) > E.A.TABLES_TOP[0]:
        raise SystemExit(f'patch_transient_shaper: the two lists would run past {E.A.TABLES_TOP[0]:#x} (the M4 modules\' windows)')
    for slot, raw in sorted(lists.items()):
        E.wr(E.A.BLIST_PTR_TAB + 4 * slot, struct.pack('<I', va + len(moved)))
        E.wr(E.A.BLIST_CNT_TAB + 4 * slot, struct.pack('<I', len(raw) // ITEM))
        report.append(f'list {slot}: {len(raw) // ITEM} items at {va + len(moved):#x}')
        moved += raw
    if home is None:
        out = bytearray(E.e0[:nxt]) + moved
        out += b'\0' * (-len(out) & 3)
        struct.pack_into('<3I', out, hdr, slen + len(moved), dst, poff + slen + len(moved))
        struct.pack_into('<I', out, 4, len(out))
    else:
        if va + len(moved) > home[2]:
            raise SystemExit(f'patch_transient_shaper: the lists end at {va + len(moved):#x}, past the tables\' home')
        E.wr(va, bytes(moved))
        out = E.e0
    out = bytes(l6ia.fix_internal_crcs(out))
    if len(out) > amp.E0_MAX:
        raise SystemExit(f'patch_transient_shaper: Entry 0 would be {len(out):#x} bytes; its partition holds {amp.E0_MAX:#x}')
    return out, report


def patch(l6ia_bytes, amp=pa, log=print):
    e0, report = patch_e0(amp.get_entry_swapped(l6ia_bytes, 0), amp=amp)
    for line in report:
        log(f'[+] {line}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: e0})[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', help='.hxf or L6IA')
    ap.add_argument('output')
    ap.add_argument('--donor', help='Stock .hxf of the unit, when input is a raw L6IA and output a .hxf')
    a = ap.parse_args()
    data, is_hxf = pa.load_l6ia_from_any(a.input)
    pa.save_l6ia_to_any(patch(data), a.output, donor_hxf=a.input if is_hxf else a.donor)
    print(f'[+] Wrote {a.output}')


if __name__ == '__main__':
    main()
