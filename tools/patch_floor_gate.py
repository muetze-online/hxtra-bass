#!/usr/bin/env python3
"""patch_floor_gate.py - the FX Loop gate on the Helix Floor (floor_overlay feature fx_gate): a noise gate in the
FX Loop and Return blocks, as the HX Stomp's (tools/patch_gate.py, HX_FX_GATE; the knobs Gate (Off by default), Threshold and
Decay after the block's own, copied from the Input block's noiseGate, threshold and decay). The Floor has the Stomp's twelve
models (FX Loop and Return, Mono 1..4, Stereo 1/2 and 3/4) with the same composites: one return reader (primitive 0x2618) a mono
block, two a stereo one; each reader gates what it brings in, before the block's Return level and Mix.

  Entry 2  src/sharc/fx_gate.asm right under the Metronome's place in Block 3 (patch_floor_click.place(), taken or not), its
           ORIG the process code 0x2618's registry row enters before (the stock reader, or DI Blend's wrapper around it: the gate
           runs both and gates what they leave), ORIG_CTRL_2618 the Floor's stock control function. It returns as the stock
           reader does (RTS (LR)); the Stomp's returns with a plain RTS.
           On the Unbound base its slot beside NAM (floor_sharc.py): code in DDR2, data in Block 0, a guard on-chip
  Entry 4  the knobs' parameter and state records (patch_gate.e3_add_gate), from the Floor's Input model HD2_AppDSPFlow1Input;
           the state records' second word the Floor's (STATE_TAG: all 7 077 stock ones have it), not the Stomp's
  Entry 5  each model's blob with an input node per knob, a root default each and writers to each reader as pids 100..102
           (patch_gate.blob_add_gate)
  Entry 0  each model's Table 2 counts +3 and its Table 1 cost + GATE_COST a reader (patch_dist.e0_tables: wherever
           click moved the tables)
No M4 code: the Floor shows, saves and assigns a block's parameters by its Table 2 counts, as the Stomp does.

The Floor's 0x2618 is the Stomp's: its control function (0x610f15, VISA) is the Stomp's 0x60f99a instruction for instruction but
its own return addresses, its process code (0x8d93b) the Stomp's 0x8d872 but its data addresses (checked 2026-12-17 with
visa_dis on both stock images). Checked 2026-12-17: tests/test_floor_gate.py (ssim on the built image's Entry 2)."""
import re
import struct

import block3
import e2_compact
import floor_sharc
import kit_patch_amp as kp
import l6ia
import patch_amp as pa
import patch_comp
import patch_dist
import patch_floor_click
import patch_gate
from patch_autogain import registry_row

# Device block: Helix Floor 3.80.0
READER, ROW_CTRL, ROW_PROC = 0x2618, 4, 5        # the return reader, its registry row's control and process words
STOCK_PROC, STOCK_CTRL = 0x8d93b, 0x610f15       # their stock values (the Stomp's 0x8d872, 0x60f99a)
INPUT_MODEL = 'HD2_AppDSPFlow1Input'             # the knobs' source (the Stomp's HelixStomp_AppDSPFlowInput)
BLOCK3 = 0xe729a, 0xe8000                        # the SHARC's free Block 3, as patch_floor_diblend.BLOCK3
MODELS = patch_gate.MODELS                       # the same twelve names on the Floor
STATE_TAG, STOMP_STATE_TAG = 0x81d8c, 0x80b98    # word 1 of every state record in Entry 4 (Floor; the Stomp's Entry 3)
ORIG_LINE = r'(\.equ ORIG,\s*)0x8d872'
CTRL_LINE = r'(\.equ ORIG_CTRL_2618,\s*)0x60f99a'
RET = '    RTS;\n\nCTRL_2618:'


def dsp_asm(dm, pm, orig=STOCK_PROC, ctrl=STOCK_CTRL):
    """fx_gate.asm with its data at dm, its code at pm, running orig as the reader and handing other pids to ctrl."""
    src = patch_gate.dsp_asm(dm, pm)
    for pat, val in ((ORIG_LINE, orig), (CTRL_LINE, ctrl)):
        src, n = re.subn(pat, r'\g<1>%#x' % val, src)
        assert n == 1, pat
    assert src.count(RET) == 1, 'fx_gate.asm: the reader wrapper\'s return is not where it was'
    return src.replace(RET, '    RTS (LR);                           // as the stock reader returns\n\nCTRL_2618:')


def nam_asm(dm, pm, orig=STOCK_PROC, ctrl=STOCK_CTRL):
    """dsp_asm() with its guard beside NAM (floor_sharc.py): on while a tracked reader's Gate is."""
    any_on = """    R0 = 0;
    I4 = G_TAB + 1;
    R2 = N_INST;
gc_any:
    R1 = DM(0, I4);
    R0 = R0 OR R1;
    MODIFY(I4, ENT);
    R2 = R2 - 1;
    IF NE JUMP gc_any;
"""
    return floor_sharc.guarded('fx_gate', dsp_asm(dm, pm, orig, ctrl), [('ENTRY_2618', 'ORIG')], 'gc_ret:\n', any_on)


def dsp_size():
    """(data words, instructions) of the Floor's fx_gate.asm."""
    secs, _ = pa.sasm.assemble(dsp_asm(BLOCK3[0], block3.pm_at(BLOCK3[0])), 'fx_gate.asm')
    return tuple(sum(len(s.words) for s in secs if s.kind == k) for k in ('dm', 'pm'))


def place():
    """(DM base, PM base): the code right under the Metronome's kernel from an even address, its data right under it."""
    n_dm, n_pm = dsp_size()
    pm = patch_floor_click.place()[0] - n_pm - (n_pm & 1)
    return block3.nw(pm) - n_dm, pm


def cost():
    """The Block 3 words it takes (floor_budget.NEEDS): from its data up to the Metronome's kernel."""
    return block3.nw(patch_floor_click.place()[0]) - place()[0]


def patch_dsp(l6ia_bytes, log=print):
    """Entry 2 with the gate in Block 3 and 0x2618's row entering it."""
    e = l6ia.parse(l6ia_bytes)[2]
    e2 = l6ia_bytes[e['payload_off']: e['payload_off'] + e['payload_len']]
    nam = floor_sharc.nam(e2)
    dm, pm = floor_sharc.place('fx_gate') if nam else place()
    lo, hi = (0, 0) if nam else (dm, block3.nw(patch_floor_click.place()[0]))
    assert nam or lo >= BLOCK3[0]
    for tag, cnt, addr, _ in e2_compact.blocks(e2)[1]:
        a, b = (block3.nw(addr & ~1), block3.nw((addr + cnt + 1) & ~1)) if tag in (2, 5) else (addr, addr + cnt)
        if 0xe0000 <= addr < BLOCK3[1] and a < hi and b > lo:
            raise SystemExit(f'patch_floor_gate.py: Block 3 {a:#x}..{b:#x} (LDR tag {tag}) overlaps {lo:#x}..{hi:#x}')
    at, row = registry_row(e2, READER)
    if row[ROW_CTRL] != STOCK_CTRL:
        raise SystemExit(f'patch_floor_gate.py: {READER:#x}\'s control function is {row[ROW_CTRL]:#x}, not {STOCK_CTRL:#x}')
    orig = row[ROW_PROC]
    ours = floor_sharc.is_code(orig) if nam else block3.pm_at(BLOCK3[0]) <= orig < block3.pm_at(BLOCK3[1])
    if orig != STOCK_PROC and not ours:
        raise SystemExit(f'patch_floor_gate.py: {READER:#x} enters {orig:#x}, neither the stock reader nor a wrapper of ours')
    secs, syms = pa.sasm.assemble((nam_asm if nam else dsp_asm)(dm, pm, orig), 'fx_gate.asm')
    e2, ldr = floor_sharc.install(e2, 'fx_gate', secs) if nam else (e2, [x for sec in secs for x in floor_sharc.pack(sec)])
    new = list(row)
    new[ROW_PROC], new[ROW_CTRL] = syms.get('G_ENTRY_2618', syms['ENTRY_2618']), syms['CTRL_2618']
    ldr += pa.pack_init_l32(at, new)
    log(f'[+] Helix Floor: FX Loop gate, DSP code at PM {pm:#x}, data at DM {dm:#x}: {'in DDR2' if nam else f'{hi - lo} words of Block 3'}; '
        f'{READER:#x} enters it, then {orig:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {2: l6ia.swap32(pa.inject_sharc_ldr_blocks(e2, ldr))})[0]


def knob_records(info):
    """(name, displayName or None, the Floor Input block's parameter record) of each knob."""
    src = {p['name']: p for p in kp.find_model(info, INPUT_MODEL)['params']}
    return [(name, disp, src[base]) for name, base, disp in patch_gate.KNOBS]


def e0_add_cost(e0, name_idx, cost):
    """Entry 0 with the model's Table 1 (Static Model Table) cost raised by cost. Returns (Entry 0, old cost)."""
    e0 = bytearray(e0)
    fo, t1, n1, _, _ = patch_dist.e0_tables(e0)
    rows = [t1 + 12 * i for i in range(n1) if struct.unpack_from('<I', e0, fo(t1 + 12 * i))[0] == name_idx]
    assert len(rows) == 1, f'{len(rows)} rows for string {name_idx} in Table 1'
    r = fo(rows[0] + 8)
    old = struct.unpack_from('<I', e0, r)[0]
    struct.pack_into('<I', e0, r, old + cost)
    return bytes(e0), old


def state_tags(e3, idx, old):
    """Entry 4 with the model's new state records (from old on) carrying the Floor's state word, not the Stomp's that
    patch_gate.e3_add_gate writes."""
    e3 = bytearray(e3)
    m = kp.parse_entry3_full(bytes(e3))['models'][idx]
    tags = [struct.unpack_from('<I', e3, m['words'][10] + 20 * k + 4)[0] for k in range(m['words'][6])]
    assert tags == [STATE_TAG] * old + [STOMP_STATE_TAG] * (len(tags) - old), [hex(t) for t in tags]
    for k in range(old, len(tags)):
        struct.pack_into('<I', e3, m['words'][10] + 20 * k + 4, STATE_TAG)
    return bytes(e3)


def patch_meta(e0, e3, e4, models=MODELS, log=print):
    """(Entry 0, Entry 4, Entry 5) with the knobs on each model (patch_gate.patch_gate's steps at the Floor's entries)."""
    before, before_e3 = kp.parse_entry3_full(e3), e3
    knobs = knob_records(before)
    wanted = [k[0] for k in knobs] + [k[0] + 'State' for k in knobs] + [d for _, d, _ in knobs if d] + \
             [s for _, _, src in knobs for kv in src['meta'].items() for s in kv]
    e3, S = patch_comp.e3_add_strings(e3, wanted)
    assert patch_comp.models_view(before) == patch_comp.models_view(kp.parse_entry3_full(e3)), 'the string move changed a model'
    assert patch_comp.slot_lists(before_e3) == patch_comp.slot_lists(e3), 'the string move changed a slot list'
    defaults = [(name, disp, src['default'], src['type']) for name, disp, src in knobs]
    w0 = struct.unpack('<%dI' % (len(e4) // 4), e4)
    b0 = pa.entry4_blob.blob(w0, 0)
    for name in models:
        m = kp.find_model(kp.parse_entry3_full(e3), name)
        assert m['name'] == name, name
        w4 = struct.unpack('<%dI' % (len(e4) // 4), e4)
        b = pa.entry4_blob.blob(w4, m['blob_index'])
        readers = patch_gate.reader_slots(b, b0)
        assert readers and len(readers) == (2 if 'Stereo' in name else 1), (name, readers)
        e3, first, old = patch_gate.e3_add_gate(e3, name, S, knobs)
        e3 = state_tags(e3, m['idx'], old)
        e4 =patch_comp.e4_replace_blob(e4, m['blob_index'], patch_gate.blob_add_gate(b, first, readers, defaults))
        e0 = patch_dist.e0_set_param_counts(e0, m['words'][2], old, old + len(knobs))
        e0, cost = e0_add_cost(e0, m['words'][2], patch_gate.GATE_COST * len(readers))
        chk = kp.parse_entry3_full(e3)['models'][m['idx']]
        assert [p['slot'] for p in chk['params']] == list(range(1, old + 1 + len(knobs)))
        assert not pa.pmap_slots_without_param(e4, m['blob_index'], chk['params'])
        log(f'[+] Helix Floor: {name}: Gate, Threshold, Decay on slots {first}..{first + len(knobs) - 1} to '
            f'{len(readers)} reader(s), DSP cost {cost} -> {cost + patch_gate.GATE_COST * len(readers)}')
    return e0, e3, e4


def patch(l6ia_bytes, log=print):
    """The feature: DSP code, then the knobs."""
    l6ia_bytes = patch_dsp(l6ia_bytes, log)
    i_meta, i_db = patch_dist.FLOOR_DEV['META'], patch_dist.FLOOR_DEV['DB']
    e0, e3, e4 = (kp.get_entry_swapped(l6ia_bytes, i) for i in (0, i_meta, i_db))
    e0, e3, e4 = patch_meta(e0, e3, e4, log=log)
    return l6ia.rebuild_archive(l6ia_bytes, {0: e0, i_meta: e3, i_db: e4})[0]
