"""floor_overlay feature dsp_meter (tools/patch_floor_dsp_meter.py, src/m4/floor/floor_dsp_meter.s: HX Unbound Floor's DSP
meter) on the stock Floor base (HELIX_FLOOR_HXF), alone and behind auto_gain, built through floor_overlay's main.
The image: Unbound's module bytes behind segment 0, the home view's paint literal on dm_paint, the two settings' labels and
the value-text chain (the menu's jump, then dm_text, or Auto-Gain's ag_else before it). The M4: the built Entry 0's value-text
function in the emulator, the stock rest stubbed.
The paint: a block that moves, with the render task's copy of the painted buffer into the other one.
Not covered: how it looks (checked live on the unit 2026-12-17, Image D with the module poked into RAM: block costs,
P1/P2 bars and numbers), saving the settings. HXtra's Blocks order Off, On: the replaced test alone in the emulator."""
import hashlib
import os
import re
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
from test_floor_menu import text_next  # noqa: E402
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
    code = dm.hxtras(code, sym)
    for names in ('dsp_meter', 'dist_mix,auto_gain,dsp_meter'):
        e0 = images[names]
        for sid, label in dm.SETTINGS:
            for table in dm.LABELS:
                assert rd(e0, table + dm.LABEL_LEN * sid, dm.LABEL_LEN).rstrip(b'\0') == label
        va = module_at(e0)
        assert 0x10011870 <= va < fm.CAVE_END and rd(e0, va, len(code)) == bytes(code)
    assert struct.unpack('<I', rd(images[''], dm.PAINT_LIT, 4))[0] == dm.PAINT


def test_value_text_chain(images):
    _, sym = m4asm.assemble_module(dm.SRC)
    alone, both = images['dsp_meter'], images['dist_mix,auto_gain,dsp_meter']
    assert text_next(alone) == (module_at(alone) + sym['dm_text']) | 1
    assert text_next(both) == text_next(images['dist_mix,auto_gain'])                    # Auto-Gain's jump stays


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


def test_moved_block(m4emu, images):
    """A block's icon moves over the place of its old label: the stock paints the icon once, the render task copies each painted
    buffer into the other one, and no paint after the first wipes into the icon."""
    e0 = images['dsp_meter']
    m = machine(m4emu, e0)
    model, table, node, view = 0x29f10000, 0x29f18000, 0x29f19000, 0x29f20000
    fbs, size, width = (0x285a3f50, 0x285a3f50 + 0xbb800), 800 * 480 * 2, 800
    src = Path(dm.SRC).read_text()
    equ = {n: int(re.search(rf'^\.equ {n}, (0x[0-9a-f]+|\d+)', src, re.M)[1], 0)
           for n in ('GET_VALUE', 'DSP_LOCK', 'DSP_UNLOCK', 'WLOCK', 'WUNLOCK', 'DSP_MODEL', 'NODES', 'SLOTS', 'STOCK_PAINT')}
    for fn in ('DSP_LOCK', 'DSP_UNLOCK', 'WLOCK', 'WUNLOCK'):
        m.stub(equ[fn])
    m.stub(equ['GET_VALUE'], lambda m: (m.u32(m.reg('r1') + 4, {dm.SETTINGS[0][0]: 1}.get(m.reg('r0'), 0)), m.reg('r0', 0)))
    m.u32(equ['DSP_MODEL'], model)
    for k in range(32):
        m.u32(model + 0x54 * k + 0x14, 0xffffffff)
    m.u32(model + 0x14, 3)                                              # record 0: node 3, 12 per cent
    m.u32(model + equ['NODES'], table)
    m.u32(table + 0x24 + 4 * 3, node)
    m.u8(node + 5, 1)
    m.u32(node + 0x44, 1200)
    for fb in fbs:
        m.write(fb, bytes(size))
    icon = []

    def stock(m):                                                       # paints only what changed: the icon, once
        fb = m.reg('r0')
        for x, y in icon:
            m.write(fb + 2 * (width * y + x), b'\xff\x7f')
        icon.clear()
    m.stub(equ['STOCK_PAINT'], stock)
    paint = struct.unpack('<I', rd(e0, dm.PAINT_LIT, 4))[0]

    def place(y):
        m.write(view + equ['SLOTS'], struct.pack('<7I2B', 0, 0, 0, 100, y, 48, 48, 0, 1))
        return {(x, yy) for x in range(100, 148) for yy in range(y, y + 48)}

    def paints(k):                                                      # -> the last frame's pixels that are not black
        fb, other = fbs[k % 2], fbs[1 - k % 2]
        m.call(paint, fb, view)
        raw = m.read(fb, size)
        m.write(other, raw)
        return {(i % width, i // width): c for i, c in enumerate(struct.unpack(f'<{size // 2}H', raw)) if c}
    old = place(200)
    icon.extend(old)
    for k in range(3):
        got = paints(k)
    label = set(got) - old
    assert label and all(y >= 248 for _, y in label)
    new = place(230)                                                    # over the old label
    assert label & new
    icon.extend(new)
    for k in range(3, 7):
        got = paints(k)
        assert {at for at in new if got.get(at) != 0x7fff} == set(), k
