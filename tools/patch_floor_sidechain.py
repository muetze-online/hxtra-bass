#!/usr/bin/env python3
"""patch_floor_sidechain.py - Input Sidechain on the Helix Floor's Noise Gate block (floor_overlay feature gate_sidechain;
beside the Unbound base's NAM as tools/floor_sharc.py says), as the HX Stomp's (tools/patch_sidechain.py, HX_GATE_SC): one knob after the block's own, Input Sidechain (Off by default,
the Floor Input block's noiseGate record with the Stomp's names). On, the gate opens and closes on what the Input block's gate gets
while it still gates the signal reaching it, so a gate after drive follows the clean input.

Which input: each DSP keys its own Noise Gates by its Input block A (src/sharc/floor_gate_sc.asm says why): Input 1A on DSP 0
(paths 1A, 1B), Input 2A on DSP 1 (paths 2A, 2B), each the input as selected (Multi, Guitar, Aux, Variax, Returns, USB, ...;
on 2A plus path 1's output when path 1 feeds it), (L + R) / 2, before its gate, Input Gate on or off. The two DSPs do not share
memory, so a gate on path 2 cannot follow Input 1A.

  Entry 2  src/sharc/floor_gate_sc.asm right under the FX Loop gate's place in Block 3 (patch_floor_gate.place(), taken or not);
           the gate core 0x2720's process code and control function, the mono bus writer 0x25e6's and the meter 0x2390's process
           code enter it, and it hands on to what they entered before (DI Blend's wrappers around 0x25e6 and 0x2390, or stock)
  Entry 4  the knob's parameter and state records on Noise Gate Mono and Stereo (patch_gate.e3_add_gate), the state record's
           second word the Floor's (patch_floor_gate.state_tags)
  Entry 5  each model's blob with the knob's input node, a root default and a writer to each core as pid SC_PID
           (patch_gate.blob_add_gate)
  Entry 0  each model's Table 2 counts +1 and its Table 1 cost + SC_COST a core
No M4 code: the Floor shows, saves and assigns a block's parameters by its Table 2 counts (as fx_gate).

Addresses: the registry rows of 0x2720 (control 0x616135, process 0x8e9e7; the Stomp's 0x614b8b, 0x8e8f2), 0x25e6 (0x8dc1f) and
0x2390 (0x8db5f), read 2026-12-17 from the stock image (patch_autogain.registry_row); the gate core reads its key at I1 + 16
(visa_dis of 0x8e9e7). The root graphs' order (bus 8 then Input 1A's two meters on DSP 0, bus 7 then Input 2A's four on DSP 1)
is checked in tests/test_floor_sidechain.py on the image. Checked 2026-12-17: tests/test_floor_sidechain.py (ssim on the built
image's Entry 2)."""
import os
import struct

import block3
import e2_compact
import floor_sharc
import kit_patch_amp as kp
import l6ia
import patch_amp as pa
import patch_comp
import patch_dist
import patch_floor_gate
import patch_gate
import patch_sidechain
from patch_autogain import registry_row

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASM = os.path.join(ROOT, 'src', 'sharc', 'floor_gate_sc.asm')

# Device block: Helix Floor 3.80.0
CORE = 0x2720                                    # the gate core
ROWS = (                                         # registry id, its row's word (4 control, 5 process), stock, NEXT_*, our entry
    (CORE, 5, 0x8e9e7, 'NEXT_2720', 'ENTRY_2720'),
    (CORE, 4, 0x616135, 'NEXT_CTRL_2720', 'CTRL_2720'),
    (0x25e6, 5, 0x8dc1f, 'NEXT_25E6', 'ENTRY_25E6'),
    (0x2390, 5, 0x8db5f, 'NEXT_2390', 'ENTRY_2390'),
)
ARM = {0: 8, 1: 7}                               # DSP -> the bus written right before its Input A (floor_gate_sc.asm's ARM_A, B)
METERS = {0: 2, 1: 4}                            # DSP -> its Input A's meters
INPUT_MODEL = patch_floor_gate.INPUT_MODEL       # the knob's source: HD2_AppDSPFlow1Input's noiseGate
MODELS = patch_sidechain.MODELS                  # HD2_GateNoiseGateMono, HD2_GateNoiseGateStereo: the Floor has both
SC_PID, SC_COST = patch_sidechain.SC_PID, patch_sidechain.SC_COST
KNOB, META = patch_sidechain.KNOB, patch_sidechain.META
BLOCK3 = patch_floor_gate.BLOCK3


def dsp_asm(dm, pm, nexts=None):
    """floor_gate_sc.asm with its data at dm, its code at pm, handing on to nexts ({NEXT_*: address}, default stock)."""
    src = open(ASM).read().replace('SC_DM_BASE', f'{dm:#x}').replace('SC_PM_BASE', f'{pm:#x}')
    for _, _, stock, name, _ in ROWS:
        line = f'.equ {name}, {stock:#x}'
        assert src.count(line) == 1, line
        src = src.replace(line, f'.equ {name}, {(nexts or {}).get(name, stock):#x}')
    return src


def nam_asm(dm, pm, nexts=None):
    """dsp_asm() with its guards beside NAM (floor_sharc.py): on while a tracked core's Input Sidechain is."""
    any_on = """    R0 = 0;
    I4 = SC_TAB + 1;
    R2 = N_INST;
sc_any:
    R1 = DM(0, I4);
    R0 = R0 OR R1;
    MODIFY(I4, ENT);
    R2 = R2 - 1;
    IF NE JUMP sc_any;
"""
    return floor_sharc.guarded('gate_sidechain', dsp_asm(dm, pm, nexts), [(r[4], r[3]) for r in ROWS if r[1] == 5],
                               'sc_set:\n    DM(1, I4) = R8;\n', any_on)


def dsp_size():
    """(data words, instructions) of floor_gate_sc.asm."""
    secs, _ = pa.sasm.assemble(dsp_asm(BLOCK3[0], block3.pm_at(BLOCK3[0])), 'floor_gate_sc.asm')
    return tuple(sum(len(s.words) for s in secs if s.kind == k) for k in ('dm', 'pm'))


def place():
    """(DM base, PM base): the code right under the FX Loop gate's data from an even address, its data right under it."""
    n_dm, n_pm = dsp_size()
    pm = block3.pm_at(patch_floor_gate.place()[0]) - n_pm - (n_pm & 1)
    return block3.nw(pm) - n_dm, pm


def cost():
    """The Block 3 words it takes (floor_budget.NEEDS): from its data up to the FX Loop gate's."""
    return patch_floor_gate.place()[0] - place()[0]


def patch_dsp(l6ia_bytes, log=print):
    """Entry 2 with the code in Block 3 and the four rows entering it."""
    e = l6ia.parse(l6ia_bytes)[2]
    e2 = l6ia_bytes[e['payload_off']: e['payload_off'] + e['payload_len']]
    nam = floor_sharc.nam(e2)
    dm, pm = floor_sharc.place('gate_sidechain') if nam else place()
    lo, hi = (0, 0) if nam else (dm, patch_floor_gate.place()[0])
    assert nam or lo >= BLOCK3[0]
    for tag, cnt, addr, _ in e2_compact.blocks(e2)[1]:
        a, b = (block3.nw(addr & ~1), block3.nw((addr + cnt + 1) & ~1)) if tag in (2, 5) else (addr, addr + cnt)
        if 0xe0000 <= addr < BLOCK3[1] and a < hi and b > lo:
            raise SystemExit(f'patch_floor_sidechain.py: Block 3 {a:#x}..{b:#x} (LDR tag {tag}) overlaps {lo:#x}..{hi:#x}')
    rows = {rid: registry_row(e2, rid) for rid in {r[0] for r in ROWS}}
    nexts, w3 = {}, (block3.pm_at(BLOCK3[0]), block3.pm_at(BLOCK3[1]))
    for rid, k, stock, name, _ in ROWS:
        got = rows[rid][1][k]
        ours = floor_sharc.is_code(got) if nam else w3[0] <= got < w3[1]
        if got != stock and not (k == 5 and rid != CORE and ours):
            raise SystemExit(f'patch_floor_sidechain.py: {rid:#x} word {k} is {got:#x}, neither {stock:#x} nor a wrapper of ours')
        nexts[name] = got
    secs, syms = pa.sasm.assemble((nam_asm if nam else dsp_asm)(dm, pm, nexts), 'floor_gate_sc.asm')
    e2, ldr = floor_sharc.install(e2, 'gate_sidechain', secs) if nam else (e2, [x for sec in secs for x in floor_sharc.pack(sec)])
    for rid in rows:
        addr, row = rows[rid]
        row = list(row)
        for r, k, _, _, entry in ROWS:
            if r == rid:
                row[k] = syms.get('G_' + entry, syms[entry])
        ldr += pa.pack_init_l32(addr, row)
    log(f'[+] Helix Floor: Input Sidechain, DSP code at PM {pm:#x}, data at DM {dm:#x}: {'in DDR2' if nam else f'{hi - lo} words of Block 3'}; '
        + ', '.join(f'{n[5:].lower()} -> {v:#x}' for n, v in nexts.items()))
    return l6ia.rebuild_archive(l6ia_bytes, {2: l6ia.swap32(pa.inject_sharc_ldr_blocks(e2, ldr))})[0]


def knob_record(info):
    """(name, None, the Floor Input block's noiseGate record with META for its names), as patch_gate.e3_add_gate takes it."""
    src = next(p for p in kp.find_model(info, INPUT_MODEL)['params'] if p['name'] == 'noiseGate')
    return KNOB, None, dict(src, meta=dict(META))


def patch_meta(e0, e3, e4, models=MODELS, log=print):
    """(Entry 0, Entry 4, Entry 5) with the knob on each model (patch_sidechain.patch_sidechain's steps at the Floor's entries)."""
    before, before_e3 = kp.parse_entry3_full(e3), e3
    knob = knob_record(before)
    e3, S = patch_comp.e3_add_strings(e3, [KNOB, KNOB + 'State'] + [s for kv in META.items() for s in kv])
    assert patch_comp.models_view(before) == patch_comp.models_view(kp.parse_entry3_full(e3)), 'the string move changed a model'
    assert patch_comp.slot_lists(before_e3) == patch_comp.slot_lists(e3), 'the string move changed a slot list'
    default = [(KNOB, None, knob[2]['default'], knob[2]['type'])]
    b0 = pa.entry4_blob.blob(struct.unpack('<%dI' % (len(e4) // 4), e4), 0)
    for name in models:
        m = kp.find_model(kp.parse_entry3_full(e3), name)
        assert m['name'] == name, name
        b = pa.entry4_blob.blob(struct.unpack('<%dI' % (len(e4) // 4), e4), m['blob_index'])
        cores = patch_sidechain.core_slots(b0, pa.entry4_blob.top_type(b))
        assert len(cores) == (2 if 'Stereo' in name else 1), (name, cores)
        e3, first, old = patch_gate.e3_add_gate(e3, name, S, [knob])
        e3 = patch_floor_gate.state_tags(e3, m['idx'], old)
        e4 = patch_comp.e4_replace_blob(e4, m['blob_index'], patch_gate.blob_add_gate(b, first, cores, default, pid=SC_PID))
        e0 = patch_dist.e0_set_param_counts(e0, m['words'][2], old, old + 1)
        e0, cost_ = patch_floor_gate.e0_add_cost(e0, m['words'][2], SC_COST * len(cores))
        chk = kp.parse_entry3_full(e3)['models'][m['idx']]
        assert [p['slot'] for p in chk['params']] == list(range(1, old + 2))
        assert not pa.pmap_slots_without_param(e4, m['blob_index'], chk['params'])
        log(f'[+] Helix Floor: {name}: Input Sidechain on slot {first} to {len(cores)} core(s), '
            f'DSP cost {cost_} -> {cost_ + SC_COST * len(cores)}')
    return e0, e3, e4


def patch(l6ia_bytes, log=print):
    """The feature: DSP code, then the knob."""
    l6ia_bytes = patch_dsp(l6ia_bytes, log)
    i_meta, i_db = patch_dist.FLOOR_DEV['META'], patch_dist.FLOOR_DEV['DB']
    e0, e3, e4 = (kp.get_entry_swapped(l6ia_bytes, i) for i in (0, i_meta, i_db))
    e0, e3, e4 = patch_meta(e0, e3, e4, log=log)
    return l6ia.rebuild_archive(l6ia_bytes, {0: e0, i_meta: e3, i_db: e4})[0]
