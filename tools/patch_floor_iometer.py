#!/usr/bin/env python3
"""patch_floor_iometer.py - I/O Meters on the Helix Floor (floor_overlay feature io_meter; the HX Stomp's tools/patch_iometer.py and
tools/features/io_meter.py): two bars on the Home screen between the title bar and the paths, the peak of Input 1A as selected (left)
and of one output (right), in 32 segments of 2.5 dB up to 0 dBFS, and as numbers beside them their momentary loudness in LUFS (BS.1770,
400 ms), live or the loudest of the last 10 s. Global Settings > Displays: I/O Meter Source (Off, 1/4", XLR, Digital, USB: the output
measured), I/O Meter Number (Off, Live, Max 10s); both Off by default. The number needs the bars, as on the HX Stomp.

  Entry 2  src/sharc/floor_io_meter.asm, entered from four registry rows (ROWS): DSP 0 measures the input, DSP 1 the output, each
           sends its own words in its frames to the M4. The fourth row is the control function that takes the output's bus. Stock base: under the Overload Guard's place in Block 3. Beside NAM: in
           seven pieces over dead stock code on chip and in DDR2 (NAM_PIECES, floor_sharc.DEAD), its words in what is free on chip and
           two in DDR2. The rows change in place, so Entry 2 grows by nothing there
  Entry 0  src/m4/floor/floor_io_meter.s behind segment 0 (patch_floor_mirror.add_code), entered through three literals (LITERALS):
           the DSP streams' receive callback and the short message's tick, as the Overload Guard's, and the Home view's paint
  Entry 5  one integer parameter (slot SLOT) in both DSP apps' blobs, wired to the bus as control BUS_PID of the member READER
           (app_blobs); the M4 sets it from I/O Meter Source. Bus 0 is Off: neither DSP measures
  the two settings are virtual (patch_floor_virtual, floor_setting_ids)

What it measures: the input ahead of Instrument Level (its gain comes right after the stock input meter this enters), so the M4 adds that
level. The output at its stereo bus (OUTPUTS), where the Output blocks of both paths are summed, each behind its Level; one set to Multi
feeds every bus, one set to XLR alone only that one. What follows the bus is not in the reading: VOLUME, Global EQ (1/4", XLR), the
digital output's level, and behind the DSP Mic/Line and Instrument/Line.
After di_blend, gate_sidechain and overload_guard (rows, Block 3), after every feature on the Home paint (dsp_meter, bpm, gr, preset_color)
and after inst_level, whose level function it finds; before virtual and menu.
Checked 2026-12-26: tests/test_floor_io_meter.py (both emulators, on the built images of both bases). A Helix Floor
boots its Entry 2 beside NAM (from RAM). Checked on a unit 2026-12-30, from RAM: a clipped Guitar In fills the IN bar to its
red top at Instrument Level 0, -3, -6 and -12 dB."""
import hashlib
import math
import os
import re
import struct

import block3
import e2_compact
import floor_block
import floor_sharc
import kit_patch_amp as kp
import l6ia
import m4asm
import patch_amp as pa
import patch_floor_gr
import patch_floor_inst_level
import patch_floor_overload
import patch_floor_virtual
from patch_autogain import registry_row
from patch_floor_mirror import add_code, assemble, jump, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASM = os.path.join(ROOT, 'src', 'sharc', 'floor_io_meter.asm')
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_io_meter.s')
NAME = 'io_meter'
D_MODE = 12                                         # in io_data: the setting as this paint read it (floor_io_meter.s)
BLOCK3 = patch_floor_overload.BLOCK3

# Device block: Helix Floor 3.80.0
PROCESS, CONTROL = 5, 4                             # words of a registry row: the primitive's process code and its control function
ROWS = (                                            # registry id, the row's word, stock, NEXT_*, our entry
    (0x25e6, PROCESS, 0x8dc1f, 'NEXT_25E6', 'ENTRY_25E6'),
    (0x2390, PROCESS, 0x8db5f, 'NEXT_2390', 'ENTRY_2390'),
    (0x261a, PROCESS, 0x8d953, 'NEXT_261A', 'ENTRY_261A'),
    (0x261a, CONTROL, 0x610f4f, 'NEXT_CTRL_261A', 'ENTRY_CTRL_261A'),
)
DATA = (('IO_K', 8), ('IO_SUM', 1), ('IO_ARM', 1), ('IO_BUS', 1), ('IO_CNT', 1), ('IO_PEAK', 1), ('IO_I2', 1))
NAM_DATA = dict(IO_K=0x9ba56, IO_SUM=0x9ba5e, IO_ARM=0xe6748, IO_BUS=0xe6749, IO_PEAK=0x326e00, IO_I2=0x326e01, IO_CNT=0x326e02)   # floor_sharc's free words
OUTPUTS = (('Off', 0), ('1/4"', 2), ('XLR', 3), ('Digital', 4), ('USB', 7))    # I/O Meter Source: its values, the stereo bus of each (src/sharc/floor_di_blend.asm)
APPS = (('HD2_AppDSP0', 0x600000), ('HD2_AppDSP1', 0x600001))   # each DSP's app and root composite
BLOB_MAX = 0xd4fb                                   # words the DSP takes in a blob (compared at 0x17897e; the stock's largest is 29,118)
READER, READER_BUS, BUS_PID, SLOT = 0x261a, 2, 100, 65          # the member that gets the bus as its control BUS_PID; the parameter's slot (Phones has 64)
NAM_PIECES = 'head', 'entry', 'window', 'frame', 'kw', 'kw_end', 'ctrl'       # the source's //@ lines, 'head' before the first; DEAD's order
LITERALS = (                                        # a function pointer's address, its stock value, our entry, the word that goes on, what
    (0x100031e4, 0x10002c7d, 'io_frame', 'io_next_frame', "the DSP streams' receive callback"),
    (0x280ce554, 0x280cc74d, 'io_tick', 'io_next_tick', "the short message's tick"),
    (0x2809372c, 0x280d6be9, 'io_home', 'io_next_home', "the Home view's paint"),
)
OURS = (0x10011870, 0x1001ff84), (0x28001000, 0x2807bdc0)       # where a feature's M4 code lies: behind segment 0, in the unused Entry 2 copy
STOCK = (                                           # what the module calls, by its first bytes
    (0x2808a060, '70b50e4e05463046', 'the redraw request'),
    (0x28125f98, '014b18687047', "the DSP model's context"),
)

# The measures, as the HX Stomp's tools/features/io_meter.py
WINDOW = 1200                                       # samples a window at 48 kHz: 25 ms, 16 to the 400 ms of momentary loudness
SHELF = (1.53512485958697, -2.69169618940638, 1.19839281085285, -1.69065929318241, 0.73248077421585)    # BS.1770-4 Annex 1: b0..b2, a1, a2
RLB = (-1.99004745483398, 0.99007225036621)         # its high-pass's a1, a2 (b: 1, -2, 1)
SEGMENTS = 32
DB = tuple(2.5 * (k - SEGMENTS + 1) for k in range(SEGMENTS))    # segment k lights from DB[k] dBFS up: the top one is 0 dBFS, clip
LG = (1.33062122e-03, 1.41350816, -0.567784445, 0.153924649)    # log2(1 + t), t in [0, 1): within 0.0014 (0.004 dB), least squares


def f32(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def threshold(db):
    """The float bits of the linear peak at db dBFS: positive floats order as their bits do."""
    return f32(10.0 ** (db / 20.0))


def kw_constants():
    """The K filter as floor_io_meter.asm runs it: the shelf over b0, so a window's sums come out over b0 squared."""
    b0, b1, b2, a1, a2 = SHELF
    return {'KW_NA1': -a1, 'KW_NA2': -a2, 'KW_G1': b1 / b0 - a1, 'KW_G2': b2 / b0 - a2, 'KW_NC1': -RLB[0], 'KW_NC2': -RLB[1]}


def offset_tenths():
    """Tenths of a LU to add to 100 log10(2) log2(sum): the sums come over b0 squared, and 16 windows hold 19,200 samples."""
    return 10 * (10 * math.log10(SHELF[0] ** 2 / (16 * WINDOW)) - 0.691)


def dsp_asm(dm, pm, nexts=None):
    """floor_io_meter.asm with its code at pm, its data at dm or, dm None, in NAM_DATA, handing on to nexts ({NEXT_*: address})."""
    src = open(ASM).read().replace('IO_PM_BASE', f'{pm:#x}')
    marks = re.findall(r'^//@ (\w+)(?: from (\w+))?$', src, re.M)
    assert ('head', *(m for m, _ in marks)) == NAM_PIECES
    if dm is None:                                  # a section each
        for (name, label), (at, *_) in zip(marks, floor_sharc.DEAD[NAME][1:]):
            line = f'//@ {name}' + (f' from {label}' if label else '')
            src = src.replace(line + '\n', (f'    JUMP {label};\n' if label else '') + f'.section pm {at:#x}\n')
    for _, _, stock, name, _ in ROWS:
        line = f'.equ {name}, {stock:#x}'
        assert src.count(line) == 1, line
        src = src.replace(line, f'.equ {name}, {(nexts or {}).get(name, stock):#x}')
    head = ''.join(f'.equ {k}, {f32(v):#x}\n' for k, v in kw_constants().items())
    if dm is None:
        return head + ''.join(f'.equ {name}, {at:#x}\n' for name, at in NAM_DATA.items()) + src
    return head + f'.section dm {dm:#x}\n' + ''.join(f'{name}: .space {n}\n' for name, n in DATA) + src


def assembled(dm, pm, nexts=None):
    return pa.sasm.assemble(dsp_asm(dm, pm, nexts), 'floor_io_meter.asm')


def dsp_size():
    """(data words, instructions)"""
    secs, _ = assembled(BLOCK3[0], block3.pm_at(BLOCK3[0]))
    return tuple(sum(len(s.words) for s in secs if s.kind == k) for k in ('dm', 'pm'))


def place(nam=False):
    """(DM base, code address): in Block 3 right under the Overload Guard's data, from an even address, or beside NAM (its data:
    NAM_DATA)."""
    if nam:
        return None, floor_sharc.DEAD[NAME][0][0]
    n_dm, n_pm = dsp_size()
    pm = (block3.pm_at(patch_floor_overload.place()[0]) - n_pm) & ~1
    return block3.nw(pm) - n_dm, pm


def cost():
    """The Block 3 words it takes (floor_budget.NEEDS): from its data up to the Overload Guard's."""
    return patch_floor_overload.place()[0] - place()[0]


def set_row(e2, rid, k, value):
    """Entry 2 (raw) with word k of id rid's registry row changed where the boot loads it last: no byte more."""
    addr, _ = registry_row(e2, rid)
    at = [d + addr + k - a for tag, cnt, a, d in e2_compact.blocks(e2)[1] if tag == 4 and a <= addr + k < a + cnt][-1]
    return e2[:4 * at] + struct.pack('<I', value) + e2[4 * at + 4:]


def patch_dsp(l6ia_bytes, log=print):
    """Entry 2 with the code, and the rows entering it."""
    e2 = floor_sharc.entry2(l6ia_bytes)
    nam = floor_sharc.nam(e2)
    dm, pm = place(nam)
    nexts, w3 = {}, (block3.pm_at(BLOCK3[0]), block3.pm_at(BLOCK3[1]))
    for rid, word, stock, name, _ in ROWS:
        got = registry_row(e2, rid)[1][word]
        if got != stock and not (floor_sharc.is_code(got) if nam else w3[0] <= got < w3[1]):
            raise SystemExit(f'patch_floor_iometer.py: {rid:#x} word {word} is {got:#x}, neither {stock:#x} nor a wrapper of ours')
        nexts[name] = got
    assert [name for name, _ in OUTPUTS] == [t.decode() for t in patch_floor_virtual.IO_SETTINGS[0][2]]
    secs, syms = assembled(dm, pm, nexts)
    if nam:
        e2, ldr = floor_sharc.over_dead(e2, NAME, secs), []
    else:
        lo, hi = dm, dm + cost()
        assert lo >= BLOCK3[0]
        floor_sharc.block3_free(e2, lo, hi, 'patch_floor_iometer.py')
        ldr = [x for sec in secs for x in floor_sharc.pack(sec)]
    for rid, word, _, _, entry in ROWS:
        e2 = set_row(e2, rid, word, syms[entry])
    if ldr:
        e2 = pa.inject_sharc_ldr_blocks(e2, ldr)
    log(f"[+] Helix Floor: I/O Meters, {sum(len(s.words) for s in secs if s.kind == 'pm')} instructions at {pm:#x}{' and six other places' if nam else ''}; "
        + ', '.join(f'{n[5:].lower()} -> {v:#x}' for n, v in nexts.items()))
    return l6ia.rebuild_archive(l6ia_bytes, {2: l6ia.swap32(e2)})[0]


def reader(b0, comp):
    """The path of root composite comp's member that reads bus READER_BUS."""
    _, _, count, at, *_ = b0[b0[0x10] + 7 * (comp - 0x600000):][:7]
    records = [b0[at + 20 * k:][:20] for k in range(count)]
    hit = [k for k, r in enumerate(records) if r[6] == READER and b0[r[12]:][:2 * r[11]] == [1, READER_BUS]]
    if len(hit) != 1:
        raise SystemExit(f'patch_floor_iometer.py: {len(hit)} readers of bus {READER_BUS} in {comp:#x}')
    return hit[0] + 1,


def app_blobs(l6ia_bytes):
    """{index: blob}, for Entry 5: both apps' with parameter SLOT, the bus to measure, 0 (Off) until the M4 sends one."""
    info, e5 = kp.parse_entry3_full(kp.get_entry_swapped(l6ia_bytes, kp.FLOOR_DB.META)), kp.get_entry_swapped(l6ia_bytes, kp.FLOOR_DB.DB)
    b0, words, out = floor_block.blob0(e5), struct.unpack('<%dI' % (len(e5) // 4), e5), {}
    for name, comp in APPS:
        k = kp.find_model(info, name)['blob_index']
        blob = floor_block.add_int(list(kp.entry4_blob.blob(words, k)), SLOT, 0, controls=[(reader(b0, comp), BUS_PID)])
        if len(blob) > BLOB_MAX:
            raise SystemExit(f'patch_floor_iometer.py: {name} has {len(blob)} words, the DSP takes {BLOB_MAX}')
        out[k] = blob
    return out


def gr_covered(rd, who):
    """The address of the GR Meter's gr_covered, None without the meter. Before it lie the words the features behind it fill or read:
    gr_io (this one's setting: at Top the meter's number is where the strip is not), gr_top and gr_exp (EXP Display's)."""
    if hashlib.md5(rd(patch_floor_gr.ENTRIES, patch_floor_gr.ENTRIES_LEN)).hexdigest() == patch_floor_gr.ENTRIES_MD5:
        return None
    covered, = struct.unpack('<I', rd(patch_floor_gr.ENTRIES + 16, 4))
    if not any(lo <= covered < hi for lo, hi in OURS) or rd(covered - 8, 12) != bytes(12):
        raise SystemExit(f'{who}: no GR Meter at {covered:#x}')
    return covered


def head():
    """What goes before floor_io_meter.s."""
    values = {'STEP_DOWN': f32(10 ** (-1 / 40)), 'STEP_UP': f32(10 ** (1 / 40)), 'TENTHS': f32(100 * math.log10(2)),
              'OFFSET': f32(offset_tenths()), 'BUS_SLOT': SLOT, **{f'LG{k}': f32(v) for k, v in enumerate(LG)}}
    return patch_floor_virtual.head(f'{NAME}.show', f'{NAME}.number') + ''.join(f'.equ {k}, {v:#x}\n' for k, v in values.items()) \
        + '.macro THRESHOLDS\n    .word ' + ', '.join(f'{threshold(d):#x}' for d in DB) + '\n.endm\n' \
        + '.macro BUSES\n    .byte ' + ', '.join(str(b) for b in [bus for _, bus in OUTPUTS] + [0] * (8 - len(OUTPUTS))) + '\n.endm\n'


def module():
    """(code, symbols)"""
    return assemble(SRC, head())


def level_function(rd):
    """Instrument Level's `total` (Thumb) in this image, 0 without the feature; by the jump at its settings' slot."""
    il = patch_floor_inst_level
    site, stock, entry, _, _ = next(j for j in il.JUMPS if j[2] == 'il_paint')
    got = rd(site, 8)
    if got[:4] != jump(0)[:4]:
        return 0
    code, sym = m4asm.assemble_module(il.SRC)
    base = (struct.unpack('<I', got[4:])[0] & ~1) - sym[entry]
    if rd(base + sym['level'], sym['put'] - sym['level']) != code[sym['level']:sym['put']]:
        raise SystemExit(f'patch_floor_iometer.py: {site:#x} jumps to {base + sym[entry]:#x}, not Instrument Level')
    return base + sym['total'] | 1


def patch(l6ia_bytes, log=print):
    """The feature: DSP code and display."""
    e0 = kp.get_entry_swapped(l6ia_bytes, 0)

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])
    for va, want, what in STOCK:
        if rd(va, len(want) // 2).hex() != want:
            raise SystemExit(f'patch_floor_iometer.py: {va:#x} ({what}) is not stock: {rd(va, len(want) // 2).hex()}')
    l6ia_bytes = patch_dsp(l6ia_bytes, log)
    e5, _ = floor_block.add_blob(kp.get_entry_swapped(l6ia_bytes, kp.FLOOR_DB.DB), new=app_blobs(l6ia_bytes))
    code, sym = module()
    code = bytearray(code)
    for va, stock, _, goes_on, what in LITERALS:
        got, = struct.unpack('<I', rd(va, 4))
        if got != stock and not (got & 1 and any(lo <= got < hi for lo, hi in OURS)):
            raise SystemExit(f'patch_floor_iometer.py: {va:#x} ({what}) is {got:#x}, not {stock:#x}')
        assert code[sym[goes_on]:sym[goes_on] + 4] == bytes(4)
        struct.pack_into('<I', code, sym[goes_on], got)
    level = level_function(rd)
    struct.pack_into('<I', code, sym['io_total'], level)
    covered = gr_covered(rd, 'patch_floor_iometer.py')
    e0, va = add_code(e0, bytes(code))
    e0 = bytearray(e0)
    if covered:
        at = offset(e0, covered - 12, 4)
        assert e0[at:at + 4] == bytes(4)
        struct.pack_into('<I', e0, at, va + sym['io_data'] + D_MODE)
    for at, _, entry, _, _ in LITERALS:
        struct.pack_into('<I', e0, offset(e0, at, 4), va + sym[entry] | 1)
    log(f"[+] Helix Floor: I/O Meters, {len(code)} B of M4 code at {va:#x}{', with Instrument Level' if level else ''}")
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0), kp.FLOOR_DB.DB: e5})[0]
