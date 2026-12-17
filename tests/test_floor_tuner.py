"""floor_overlay feature tuner (tools/patch_floor_tuner.py, src/m4/floor/floor_tuner.s) on the stock Floor base (HELIX_FLOOR_HXF),
alone and with every other feature, built through floor_overlay's main.

The image: the TAP press's tap call, the tuner settings' knob handler and the tuner view's press handler on the module, the module
in its window of the Entry 2 copy, the two settings on Ins/Outs page 4 with their labels, the value-text jump. The M4, the built
image's own Entry 0 in the emulator, the stock functions around stubbed: the footswitch press handler 0x280b7a04 with TAP taps in
Hold (and before the boot has filled the store), and in Press asks for the tuner as the stock hold does, nothing while the tuner is
the active view; the tuner's knob turn changes a setting and a knob press resets it unless Lock is On, the page buttons page
either way; the firmware's limits, page, label and value-text functions show the settings, the other features' and the stock
texts still come.
Not covered: the tuner opening on the unit, the UI task's view change, saving the settings (muetze's test)."""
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
import patch_floor_bpm as bpm  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import patch_floor_tap_color as tc  # noqa: E402
import patch_floor_tuner as tu  # noqa: E402
from test_floor_label_color import bl_target  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
ALL = 'click,dist_mix,auto_gain,di_blend,dsp_meter,tap_color,bpm,tuner,label_color,screen_mirror'
CASES = ('tuner', ALL)
STORE, LIMITS, PAGE_ID, LONG_LABEL = 0x284e80ac, 0x2814ea2c, 0x280c2cd8, 0x28094020
OBJ, VALUE, OUT, CTRL, TABLE, VIEW, EVENT = 0x29f00000, 0x29f01000, 0x29f02000, 0x29f03000, 0x29f04000, 0x29f05000, 0x29f06000
TAP = 0xb                                       # the TAP switch's index
PRESS_FN, ACTIVE_VIEW = 0x280b7a04, 0x28185240
PRESS_STUBS = (0x280928d4, 0x280be600, 0x280928ac, 0x280a806c, 0x280b3e58)   # around the TAP case; 0 from each
TAP_RESET, LAYER_REQ, VIEW_REQ, REDRAW = 0x280dd758, 0x28092b54, 0x28092bac, 0x2808a060
STEPS, STORE_WRITE, DSP_SEND, PAINT, PAGE_DOTS = 0x28122420, 0x2807f058, 0x2807ecac, 0x280de194, 0x280cdfc4
LAYOUT, DEFAULTS = 0x280dee8c, 0x280de9cc       # the tuner pages' items (6 per page); the literal of the items' defaults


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


def bw_target(e0, site):
    """The target of the B.W at site."""
    hw1, hw2 = struct.unpack('<2H', rd(e0, site, 4))
    assert hw1 >> 11 == 0x1e and hw2 & 0xd000 == 0x9000, f'{site:#x} is no B.W: {hw1:04x} {hw2:04x}'
    s = (hw1 >> 10) & 1
    i1, i2 = ~((hw2 >> 13) & 1 ^ s) & 1, ~((hw2 >> 11) & 1 ^ s) & 1
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((hw1 & 0x3ff) << 12) | ((hw2 & 0x7ff) << 1)
    return site + 4 + off - (1 << 25 if s else 0)


def module(e0):
    """(its address, symbols): from the TAP site's bl."""
    _, sym = m4asm.assemble_module(tu.SRC)
    return bl_target(e0, tu.TAP_SITE) - sym['tu_tap'], sym


def test_image(images):
    stock = images['']
    code, sym = m4asm.assemble_module(tu.SRC)
    assert bl_target(stock, tu.TAP_SITE) == tu.TAP_CORE
    for names in CASES:
        e0 = images[names]
        va, _ = module(e0)
        assert tu.CODE_TOP - tu.ROOM <= va and va + len(code) <= tu.CODE_TOP and va >= bpm.CODE_TOP - bpm.ROOM - tu.ROOM
        assert rd(e0, va, len(code))[:sym['tu_else']] == bytes(code[:sym['tu_else']])
        assert rd(e0, tu.TAP_SITE - 10, 10) == rd(stock, tu.TAP_SITE - 10, 10)
        assert bw_target(e0, tu.TURN_FN) == va + sym['tu_turn'] and bw_target(e0, tu.PRESS_FN) == va + sym['tu_press']
        assert rd(e0, tu.TURN_FN + 4, 2) == rd(stock, tu.TURN_FN + 4, 2) and rd(e0, tu.PRESS_FN + 4, 2) == rd(stock, tu.PRESS_FN + 4, 2)
        assert struct.unpack('<6H', rd(e0, tu.INS_OUTS4, 12)) == (7, tu.ACTIVATE, tu.LOCK, tu.EMPTY, tu.EMPTY, tu.EMPTY)
        for sid, label, _ in tu.SETTINGS:
            for table in tu.LABELS:
                assert rd(e0, table + tu.LABEL_LEN * sid, tu.LABEL_LEN).rstrip(b'\0') == label
        assert rd(e0, tu.TEXT_FN, 8) == fm.jump(va + sym['tu_text'])
        assert rd(e0, tu.LIMIT_CASE, len(tu.LIMIT_STOCK)) == tu.LIMIT_STOCK
        before = struct.unpack('<I', rd(e0, va + sym['tu_else'], 4))[0]
        if names == 'tuner':
            assert before == 0
        else:                                   # Home Screen BPM's bpm_text, which goes on to the others and the stock one
            b_code, b_sym = m4asm.assemble_module(bpm.SRC)
            assert before & 1 and rd(e0, (before & ~1) - b_sym['bpm_text'], 16) == bytes(b_code[:16])


def setting(m, sid, value):
    """The setting's store record: type 1 (bool) and value; None: not filled by the boot yet."""
    m.write(STORE + 40 * sid + 8, struct.pack('<2I', 0 if value is None else 1, value or 0))


def press_unit(m4emu, e0, activation, active_view=0):
    """The emulated M4 for the footswitch press handler, TAP pressed, its function TAP (1)."""
    m = machine(m4emu, e0)
    setting(m, tu.ACTIVATE, activation)
    m.write(CTRL, bytes(0x100))
    m.u8(CTRL + 0x6b + TAP, 1)                  # pressed
    m.write(TABLE, bytes(0x100))
    m.u8(TABLE + 4 + 2 * TAP, 1)                # TAP's function: TAP
    m.u8(ACTIVE_VIEW, active_view)
    for fn in PRESS_STUBS + (tu.TAP_CORE, TAP_RESET, LAYER_REQ, VIEW_REQ):
        m.stub(fn, lambda m: m.reg('r0', 0))
    m.stub(0x280928cc, lambda m: m.reg('r0', TABLE))
    m.stub(0x280928bc, lambda m: m.reg('r0', TABLE))     # [+0x7a + TAP] 0: no further step
    return m


def tap_calls(m):
    return [len(m.calls(fn)) for fn in (tu.TAP_CORE, TAP_RESET, LAYER_REQ, VIEW_REQ)]


@pytest.mark.parametrize('names', ('',) + CASES)
@pytest.mark.parametrize('activation', (None, 0, 1))
def test_tap(m4emu, images, names, activation):
    m = press_unit(m4emu, images[names], activation)
    m.call(PRESS_FN, CTRL, TAP)
    if activation == 1 and names:               # Press: the stock hold's three calls, no tap, the handler's end
        assert tap_calls(m) == [0, 1, 1, 1]
        assert m.calls(LAYER_REQ)[0][0] == 6 and m.calls(VIEW_REQ)[0][0] == 7
        assert not m.calls(0x280b3e58) and m.read(CTRL + 0x65, 1) == b'\0'
    else:                                       # Hold, the stock: the tap, the scribble strip's tempo for 150 ticks
        assert tap_calls(m) == [1, 0, 0, 0]
        assert len(m.calls(0x280b3e58)) == 1 and m.read(CTRL + 0x65, 1) == b'\x96'


@pytest.mark.parametrize('names', CASES)
def test_tap_tuner_open(m4emu, images, names):
    """Press while the tuner is the active view (7): neither a tap nor a second request."""
    m = press_unit(m4emu, images[names], 1, active_view=7)
    m.call(PRESS_FN, CTRL, TAP)
    assert tap_calls(m) == [0, 0, 0, 0]


def tuner_unit(m4emu, e0, lock, page=0):
    """The emulated M4 for the tuner view's handlers: the view open on page, every item at 1, Reference at 445 Hz."""
    m = machine(m4emu, e0)
    setting(m, tu.LOCK, lock)
    m.write(VIEW, bytes(0x80))
    m.u8(VIEW + 0x3c, 1)
    m.u8(VIEW + 0x3d, page)
    for item in range(12):
        m.u32(VIEW + 0x40 + 4 * item, 445 if item == 1 else 1)
    for fn in (STORE_WRITE, DSP_SEND, PAINT, PAGE_DOTS, REDRAW):
        m.stub(fn)
    m.stub(STEPS, lambda m: m.reg('r0', 1))
    return m


def event(m, kind, code, value=0):
    m.write(EVENT, bytes([0, code, 0, 0]) + struct.pack('<I', kind if value == 0 else value))
    return EVENT


def items(m):
    return [m.u32(VIEW + 0x40 + 4 * i) for i in range(12)]


@pytest.mark.parametrize('names', ('',) + CASES)
@pytest.mark.parametrize('lock', (None, 0, 1))
def test_turn(m4emu, images, names, lock):
    e0 = images[names]
    m = tuner_unit(m4emu, e0, lock)
    before = items(m)
    m.call(tu.TURN_FN, event(m, 0, 2, value=1), VIEW)              # knob 3 of page 1: Reference, +1
    item = rd(e0, LAYOUT + 2, 1)[0]
    if lock == 1 and names:
        assert items(m) == before and not m.calls(STORE_WRITE)
    else:
        assert item == 1 and items(m)[1] == 446 and m.calls(STORE_WRITE)[0][:2] == (VIEW, 1)
    assert m.calls(REDRAW)[-1][0] == 1


@pytest.mark.parametrize('names', ('',) + CASES)
@pytest.mark.parametrize('lock', (None, 0, 1))
def test_knob_press(m4emu, images, names, lock):
    e0 = images[names]
    m = tuner_unit(m4emu, e0, lock)
    before = items(m)
    m.call(tu.PRESS_FN, event(m, 1, 0xc + 2), VIEW)                # knob 3 pressed: Reference to its default
    if lock == 1 and names:
        assert items(m) == before and not m.calls(STORE_WRITE)
    else:
        default = struct.unpack('<I', rd(e0, struct.unpack('<I', rd(e0, DEFAULTS, 4))[0] + 4, 4))[0]
        assert default == 440 and items(m)[1] == 440 and m.calls(STORE_WRITE)[0][:2] == (VIEW, 1)
    assert m.calls(REDRAW)[-1][0] == 1


@pytest.mark.parametrize('names', CASES)
def test_pages_while_locked(m4emu, images, names):
    m = tuner_unit(m4emu, images[names], 1)
    m.call(tu.PRESS_FN, event(m, 1, 7), VIEW)                      # next page
    assert m.read(VIEW + 0x3d, 1) == b'\1' and len(m.calls(PAINT)) == 1
    m.call(tu.PRESS_FN, event(m, 1, 6), VIEW)                      # previous page
    assert m.read(VIEW + 0x3d, 1) == b'\0' and len(m.calls(PAINT)) == 2
    m.u8(VIEW + 0x3c, 0)                                           # closed: the stock returns at once
    m.call(tu.TURN_FN, event(m, 0, 2, value=1), VIEW)
    m.call(tu.PRESS_FN, event(m, 1, 0xc), VIEW)
    assert len(m.calls(REDRAW)) == 3 and not m.calls(STORE_WRITE)


@pytest.mark.parametrize('names', ('',) + CASES)
def test_settings_page(m4emu, images, names):
    """The settings as the unit shows them, by the firmware's own functions: limits, places, labels, value texts."""
    e0 = images[names]
    m = machine(m4emu, e0)
    for sid in (tu.ACTIVATE, tu.LOCK):
        m.write(OBJ, bytes(0x28))
        m.u32(OBJ + 4, sid)
        assert m.call(LIMITS, OBJ) == 0
        rec = struct.unpack('<10I', m.read(OBJ, 40))[2:]
        assert [x & 0xff for x in rec[0::2]] == [1, 1, 1, 1] and rec[1::2] == (0, 0, 1, 0)   # bool, value, min, max, default
    m.write(OUT, bytes(10) + bytes([0, 3]))     # category 0 (Ins/Outs), page 4
    page = [m.call(PAGE_ID, OUT, k) for k in range(6)]
    assert page == [7] + ([tu.EMPTY] * 2 if names == '' else [tu.ACTIVATE, tu.LOCK]) + [tu.EMPTY] * 3
    for sid, label, _ in tu.SETTINGS:
        m.call(LONG_LABEL, sid, OUT, 27)
        assert m.read(OUT, 27).rstrip(b'\0') == (b'' if names == '' else label)

    stock = {(sid, v): text(machine(m4emu, images['']), sid, v) for sid in (25, 26, 27, 7) for v in (0, 1)}
    assert stock[27, 0] and stock[27, 0] != stock[27, 1]
    assert {k: text(m, *k) for k in stock} == stock                     # the stock texts still come
    if names == '':
        return
    for sid, _, names_ in tu.SETTINGS:
        assert tuple(text(m, sid, v) for v in (0, 1)) == names_
    assert text(m, tu.ACTIVATE, 1, 3) == b'Pr' and text(m, tu.LOCK, 7) == b'Off'
    if names == ALL:                                                    # and BPM's, Tap LED Color's, Auto-Gain's, the meter's
        assert (text(m, bpm.ID, 2), text(m, tc.ID, 6), text(m, 118, 1), text(m, 122, 2)) == (
            b'Large', b'Blue', b'On', b'Numbers')


def text(m, sid, value, size=0x20):
    """The value text of value, typed as the firmware's limits type sid."""
    m.write(OBJ, bytes(0x28))
    m.u32(OBJ + 4, sid)
    assert m.call(LIMITS, OBJ) == 0
    m.write(VALUE, struct.pack('<2I', m.read(OBJ + 8, 1)[0], value))
    m.write(OUT, b'\xee' * 64)
    assert m.call(tu.TEXT_FN, sid, VALUE, OUT, size) == 0
    return m.read(OUT, 64).split(b'\0')[0]
