"""floor_overlay feature label_color (tools/patch_floor_label_color.py, src/m4/floor/floor_label_color.s) on the stock Floor
base (HELIX_FLOOR_HXF), behind dsp_meter alone and behind auto_gain and dsp_meter, built through floor_overlay's main.
The image: the settings label colour call's bl on the module, the module under the Metronome's in the Entry 2 copy, its IDs
those of Preferences page 2 and Displays that are not stock. The M4: the bl's target in the emulator, the stock colour stubbed: Teal for
HXtra's IDs, white for the others. Without a feature that fills page 2 the build refuses.
Not covered: the paint on the unit."""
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
import patch_floor_label_color as lc  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
LABEL_COLOUR, WHITE, TEAL = 0x280cd88c, 0xffffff, 0x3cceb5
CASES = {'dsp_meter,label_color': (74, 122), 'dist_mix,auto_gain,dsp_meter,label_color': (118, 74, 122),
         'tap_color,label_color': (121,), 'bpm,label_color': (130,), 'tuner,label_color': (125, 129),
         'breathing_line,label_color': (131,),
         'dist_mix,auto_gain,dsp_meter,tap_color,bpm,tuner,breathing_line,label_color': (118, 74, 122, 131, 121, 130, 125, 129)}


def build(stock, path, names):
    argv, sys.argv = sys.argv, ['floor_overlay.py', stock, '-o', path, '--features', names]
    try:
        fo.main()
    finally:
        sys.argv = argv
    return kp.get_entry_swapped(kp.load_l6ia_from_any(path)[0], 0)


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """{features: Entry 0}, stock under ''"""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    out = {'': kp.get_entry_swapped(kp.load_l6ia_from_any(stock)[0], 0)}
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
        got = struct.unpack('<16H', rd(e0, va + sym['label_ids'], 32))
        assert got == ids + (0,) * (16 - len(ids))


@pytest.mark.parametrize('names', list(CASES))
def test_colours(m4emu, images, names):
    m = machine(m4emu, images[names])
    m.stub(LABEL_COLOUR)
    fn = bl_target(images[names], lc.SITE)
    for sid in (*CASES[names], 127, 136, lc.EMPTY, 103, 0, 7, 25, 26, 102, 126):
        m.call(fn | 1, 3, WHITE, regs={'r5': sid})
        want = TEAL if sid in CASES[names] else WHITE
        assert m.calls(LABEL_COLOUR)[-1][:2] == (3, want), sid


def test_needs_a_page2_feature(tmp_path):
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    with pytest.raises(SystemExit, match='nothing to colour'):
        build(stock, str(tmp_path / 'out.hxf'), 'label_color')
