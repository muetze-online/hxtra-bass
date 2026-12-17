"""floor_overlay feature dsp_meter (tools/patch_floor_dsp_meter.py, src/m4/floor/floor_dsp_meter.s: HX Unbound Floor's DSP
meter) on the stock Floor base (HELIX_FLOOR_HXF), alone and behind auto_gain, built through floor_overlay's main.
The image: Unbound's module bytes behind segment 0, the home view's paint literal on dm_paint, the two settings' labels and
Preferences places, and the value-text chain (stock jump, or Auto-Gain's ag_else). The M4: the built Entry 0's value-text
function in the emulator, the stock rest stubbed.
Not covered: the paint itself (checked live on the unit 2026-12-17, Image D with the module poked into RAM: block costs,
P1/P2 bars and numbers), saving the settings. HXtra's Blocks order Off, On: the replaced test alone in the emulator."""
import hashlib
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
import patch_floor_auto_gain as fa  # noqa: E402
import patch_floor_dsp_meter as dm  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
VALUE, OUT = 0x29f01000, 0x29f02000
TEXT_REST = dm.TEXT_FN + 8


def test_unbounds_bytes():
    code, sym = m4asm.assemble_module(dm.SRC)
    assert hashlib.md5(code).hexdigest() == dm.CODE_MD5 and len(code) == 1988
    assert {'dm_paint', 'dm_text'} <= set(sym)


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """{features: Entry 0} for stock, dsp_meter, and dist_mix + auto_gain with and without dsp_meter"""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    out, argv = {'': kp.get_entry_swapped(kp.load_l6ia_from_any(stock)[0], 0)}, sys.argv
    for names in ('dsp_meter', 'dist_mix,auto_gain', 'dist_mix,auto_gain,dsp_meter'):
        path = str(tmp_path_factory.mktemp('floor') / 'out.hxf')
        sys.argv = ['floor_overlay.py', stock, '-o', path, '--features', names]
        try:
            fo.main()
        finally:
            sys.argv = argv
        out[names] = kp.get_entry_swapped(kp.load_l6ia_from_any(path)[0], 0)
    return out


def rd(e0, va, n):
    at = fm.offset(e0, va, n)
    return bytes(e0[at:at + n])


def module_at(e0):
    return struct.unpack('<I', rd(e0, dm.PAINT_LIT, 4))[0] & ~1


def test_page_labels_and_paint(images):
    code, sym = m4asm.assemble_module(dm.SRC)
    code = dm.blocks_off_on(code, sym)
    for names, page in (('dsp_meter', [127, 136, 74, 122, 0x17e, 0x17e]),
                        ('dist_mix,auto_gain,dsp_meter', [127, 136, fa.ID, 74, 122, 0x17e])):
        e0 = images[names]
        assert list(struct.unpack('<6H', rd(e0, dm.PAGE2, 12))) == page
        for sid, label in dm.SETTINGS:
            for table in dm.LABELS:
                assert rd(e0, table + dm.LABEL_LEN * sid, dm.LABEL_LEN).rstrip(b'\0') == label
        va = module_at(e0)
        assert 0x10011870 <= va < fm.CAVE_END and rd(e0, va, len(code)) == bytes(code)
    assert struct.unpack('<I', rd(images[''], dm.PAINT_LIT, 4))[0] == dm.PAINT


def test_value_text_chain(images):
    _, sym = m4asm.assemble_module(dm.SRC)
    alone, both = images['dsp_meter'], images['dist_mix,auto_gain,dsp_meter']
    assert rd(alone, dm.TEXT_FN, 8) == fm.jump(module_at(alone) + sym['dm_text'])
    assert rd(both, dm.TEXT_FN, 8) == rd(images['dist_mix,auto_gain'], dm.TEXT_FN, 8)    # Auto-Gain's jump stays


@pytest.mark.parametrize('names', ['dsp_meter', 'dist_mix,auto_gain,dsp_meter', 'dist_mix,auto_gain'])
def test_value_texts(m4emu, images, names):
    m = machine(m4emu, images[names])
    m.stub(TEXT_REST, lambda m: m.reg('r0', 0x77), bytes.fromhex('bdec028bbde8f083'))   # vpop {d8}; pop.w {r4-r9, pc}

    def text(sid, value, size=0x20):
        m.write(VALUE, struct.pack('<2I', 2, value))
        m.write(OUT, b'\xee' * 64)
        r0 = m.call(dm.TEXT_FN, sid, VALUE, OUT, size)
        return r0, m.read(OUT, 64).split(b'\0')[0]
    meter = 'dsp_meter' in names
    if meter:
        assert [text(74, v)[1] for v in (0, 1)] == [b'Off', b'On']     # HXtra's order (BLOCKS_HXTRA)
        assert [text(122, v)[1] for v in (0, 1, 2)] == [b'Off', b'Meters', b'Numbers']
        assert text(122, 2, 4) == (0, b'Num')
    else:
        assert text(74, 0)[0] == 0x77
    if 'auto_gain' in names:
        assert (text(fa.ID, 1)[1], text(fa.ID, 0)[1]) == (b'On', b'Off')
    for sid in (27, 65, 118 if 'auto_gain' not in names else 103):
        assert text(sid, 1)[0] == 0x77, sid                       # every other ID reaches the stock text


def test_blocks_off_on(m4emu, images):
    """HXtra's Blocks order: the image's module has the replaced test and strings, and the test gives 1 (labels on) only
    for a value != 0."""
    code, sym = m4asm.assemble_module(dm.SRC)
    e0 = images['dsp_meter']
    va = module_at(e0) - sym['dm_paint']
    module = rd(e0, va, len(code))
    assert module.count(dm.BLOCKS_HXTRA + bytes.fromhex('3070')) == 1     # + strb r0, [r6]
    assert dm.BLOCKS_UNBOUND not in module
    assert module[sym['dt_onoff']:sym['dt_onoff'] + 16] == dm.ONOFF_HXTRA
    at = va + module.index(dm.BLOCKS_HXTRA)
    m = machine(m4emu, images['dsp_meter'])
    m.stub(at + 6, lambda m: None, bytes.fromhex('7047'))                # the strb: return there (bx lr)
    assert [m.call(at | 1, v) for v in (0, 1, 2)] == [0, 1, 1]
