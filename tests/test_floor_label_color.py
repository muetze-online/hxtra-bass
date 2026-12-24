"""floor_overlay feature label_color (tools/patch_floor_label_color.py, src/m4/floor/floor_label_color.s and floor_label_param.s)
on the stock Floor base (HELIX_FLOOR_HXF), behind each feature with settings and behind those with block parameters, built
through floor_overlay's main. The image: both calls' bl on their modules, the modules in their windows of the Entry 2 copy, the IDs
those with a label the stock image has empty, the parameters those the stock image's models have not. The M4, in the emulator
with the stock functions stubbed: Teal for HXtra's settings and parameters, white for the others, a Teal left over taken back.
Without a feature that has either the build refuses. Not covered: the paints on the unit."""
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import m4asm  # noqa: E402
import patch_dist  # noqa: E402
import patch_floor_label_color as lc  # noqa: E402
import patch_floor_menu as menu  # noqa: E402
import patch_floor_virtual as vs  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
VIRTUAL = tuple(s[0] for s in vs.BPM)      # the module knows these by their range
LABEL_COLOUR, WHITE, TEAL = 0x280cd88c, 0xffffff, 0x3cceb5
PARAMS = 'click,dist_mix,di_blend,fx_gate,gate_sidechain,gr,label_color'
CASES = {'dsp_meter,label_color': (74, 122), 'dist_mix,auto_gain,dsp_meter,label_color': (74, 118, 122),
         'tap_color,label_color': (121,), 'bpm,label_color': (), 'tuner,label_color': (125, 129),
         'breathing_line,label_color': (58, 59, 60, 131), PARAMS: (119, 132),
         'dist_mix,auto_gain,dsp_meter,tap_color,bpm,tuner,breathing_line,label_color': (58, 59, 60, 74, 118, 121, 122, 125, 129, 131)}


def build(stock, path, names):
    argv, sys.argv = sys.argv, ['floor_overlay.py', stock, '-o', path, '--features', names]
    try:
        fo.main()
    finally:
        sys.argv = argv
    return entries(path)


def entries(path):
    l6 = kp.load_l6ia_from_any(path)[0]
    META[(e0 := bytes(kp.get_entry_swapped(l6, 0)))] = kp.get_entry_swapped(l6, 4)
    return e0


META = {}               # Entry 0 -> the same image's Entry 4


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """{features: Entry 0}, stock under ''"""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    out = {'': entries(stock)}
    for names in CASES:
        out[names] = build(stock, str(tmp_path_factory.mktemp('floor') / 'out.hxf'), names)
    return out


def rd(e0, va, n):
    at = fm.offset(e0, va, n)
    return bytes(e0[at:at + n])


def bl_target(e0, site):
    hw1, hw2 = struct.unpack('<2H', rd(e0, site, 4))
    assert hw1 >> 11 == 0x1e and hw2 >> 14 == 3 and hw2 & 0x1000, f'{site:#x} is no BL: {hw1:04x} {hw2:04x}'
    s = (hw1 >> 10) & 1
    i1, i2 = ~((hw2 >> 13) & 1 ^ s) & 1, ~((hw2 >> 11) & 1 ^ s) & 1
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((hw1 & 0x3ff) << 12) | ((hw2 & 0x7ff) << 1)
    return site + 4 + off - (1 << 25 if s else 0)


def test_site_and_module(images):
    assert bl_target(images[''], lc.SITE) == LABEL_COLOUR
    code, sym = m4asm.assemble_module(lc.SRC)
    for names, ids in CASES.items():
        e0 = images[names]
        va = bl_target(e0, lc.SITE) - sym['label_colour']
        assert lc.CODE_TOP - lc.ROOM <= va and va + len(code) <= lc.CODE_TOP
        assert rd(e0, lc.SITE - 4, 4) == rd(images[''], lc.SITE - 4, 4)             # mvn r1, #0xff000000 stays
        bits = int.from_bytes(rd(e0, va + sym['label_bits'], lc.BITS // 8), 'little')
        assert tuple(lc.FIRST + k for k in range(lc.BITS) if bits >> k & 1) == ids


def test_every_spare_id(m4emu, images):
    """All 19 spare IDs at once (more than the 15 the old ID list held): Teal for each, white next to them."""
    names = 'dsp_meter,label_color'
    m, e0 = machine(m4emu, images[names]), images[names]
    _, sym = m4asm.assemble_module(lc.SRC)
    va = bl_target(e0, lc.SITE) - sym['label_colour']
    bits = sum(1 << (sid - lc.FIRST) for sid in menu.SPARE)
    m.write(va + sym['label_bits'], bits.to_bytes(lc.BITS // 8, 'little'))
    m.stub(LABEL_COLOUR)
    for sid in range(0, 140):
        m.call(va + sym['label_colour'] | 1, 3, WHITE, regs={'r5': sid})
        assert m.calls(LABEL_COLOUR)[-1][:2] == (3, TEAL if sid in menu.SPARE else WHITE), sid


@pytest.mark.parametrize('names', list(CASES))
def test_colours(m4emu, images, names):
    m = machine(m4emu, images[names])
    m.stub(LABEL_COLOUR)
    fn = bl_target(images[names], lc.SITE)
    for sid in (*CASES[names], 127, 136, 0x17e, 103, 0, 7, 25, 26, 102, 126, 57, 63, 137, 138, 0xffff):
        m.call(fn | 1, 3, WHITE, regs={'r5': sid})
        want = TEAL if sid in CASES[names] else WHITE
        assert m.calls(LABEL_COLOUR)[-1][:2] == (3, want), sid
    for sid in VIRTUAL if 'bpm' in names else ():
        m.call(fn | 1, 3, WHITE, regs={'r5': sid})
        assert m.calls(LABEL_COLOUR)[-1][:2] == (3, TEAL), sid


def ours(images, names):
    """{preset ID: (parameters, index of the first the stock model has not)}"""
    stock = {m['name']: [p['name'] for p in m['params']] for m in kp.parse_entry3_full(META[images['']])['models']}
    e0 = images[names]
    fo_, t1, n, _, _ = patch_dist.e0_tables(e0)
    pid = dict(struct.unpack_from('<IH', e0, fo_(t1 + 12 * i)) for i in range(n))
    out = {}
    for m in kp.parse_entry3_full(META[e0])['models']:
        have, was = [p['name'] for p in m['params']], stock.get(m['name'], [])
        if have != was:
            out[pid[m['words'][2]]] = len(have), next(i for i, name in enumerate(have) if was[i:i + 1] != [name])
    return out


def test_param_table(images):
    assert lc.hxtra_params(images[''], META[images['']]) == []
    sizes = {}
    for names in CASES:
        want = sorted((pid, first) for pid, (_, first) in ours(images, names).items())
        assert lc.hxtra_params(images[names], META[images[names]]) == want
        e0, sizes[names] = images[names], len(want)
        if want:
            code, sym = m4asm.assemble_module(lc.PARAM_SRC)
            va = bl_target(e0, lc.PARAM_SITE) - sym['label_param']
            end = va + len(code) + 4 * len(want) + 4
            assert end == menu.CODE_TOP - menu.ROOM and va >= end - lc.PARAM_ROOM
            assert rd(e0, va + sym['label_table'], 4 * len(want) + 4) == b''.join(struct.pack('<HBB', *w, 0) for w in want) + bytes(4)
        else:
            assert rd(e0, lc.PARAM_SITE, 4) == rd(images[''], lc.PARAM_SITE, 4) and rd(e0, lc.TEXT_FN, 8) == rd(images[''], lc.TEXT_FN, 8)
    assert sizes[PARAMS] == 88 and sizes['dsp_meter,label_color'] == 0


def test_param_labels(m4emu, images):
    """The knob drawer's label call, with its frame: every model of HXtra's at each index, a stock model, a block's second model;
    then a label text of another painter. The label function's stock code past the jump runs, its widget calls stubbed."""
    e0, text, info = images[PARAMS], 0x28fe0000, 0x28fe1000
    m = machine(m4emu, e0)
    objects = m.u32(0x280cd8a4) + 3 * 0x30                              # 0x280cd88c's own literal
    m.stub(LABEL_COLOUR, lambda m: m.u32(objects + 0x30 * m.reg('r0') + 0x1c, m.reg('r1')))
    for fn in (0x2808e008, 0x2808e0b0, 0x2808df40, 0x281563d8):         # place, lines, text; strchr
        m.stub(fn)
    param = bl_target(e0, lc.PARAM_SITE)

    def label(slot, pid, index, second=0):
        m.log.clear()
        m.write(info, struct.pack('<BII', 0, *((0x1234, pid) if second else (pid, 0x1234))))
        m.write(m4emu.STACK_TOP, bytes(0xd4))
        m.u8(m4emu.STACK_TOP + 0x1b, second)
        m.u8(m4emu.STACK_TOP + 0xa4, index)
        m.call(param | 1, slot, text, regs={'r5': info})
        assert [c[:2] for c in m.calls(0x2808df40)] == [(objects + 0x30 * slot, text)]
        return m.u32(objects + 0x30 * slot + 0x1c)
    for slot in range(6):
        m.u32(objects + 0x30 * slot + 0x1c, WHITE)
    models = ours(images, PARAMS)
    for k, (pid, (n, first)) in enumerate(models.items()):
        for second in (0, 1):
            for index in (*range(first, n), *range(first)):             # a stock label right after one of HXtra's, on the same slot
                assert label(k % 6, pid, index, second) == (TEAL - 1 if index >= first else WHITE), (pid, index)
    stock = next(pid for pid in range(1, 800) if pid not in models)
    for before, after in ((TEAL - 1, WHITE), (TEAL, TEAL), (0x808080, 0x808080)):      # the settings' Teal and the stock's gray stay
        m.u32(objects + 0x30 * 2 + 0x1c, before)
        assert label(2, stock, 9) == after
    label(4, *next((pid, first) for pid, (_, first) in models.items()))
    m.log.clear()
    m.call(lc.TEXT_FN | 1, 4, text)
    assert m.u32(objects + 0x30 * 4 + 0x1c) == WHITE and len(m.calls(0x2808df40)) == 1
    m.log.clear()
    m.call(lc.TEXT_FN | 1, 6, text)                                     # no such slot: nothing, as the stock
    assert m.log == []


def test_needs_a_feature_with_settings(tmp_path):
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    with pytest.raises(SystemExit, match='nothing to colour'):
        build(stock, str(tmp_path / 'out.hxf'), 'label_color')
