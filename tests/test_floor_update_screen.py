"""floor_overlay feature update_screen (tools/patch_floor_update_screen.py, src/m4/floor/floor_update_screen.s) on both Floor bases,
built through floor_overlay.

The image: one module behind segment 0 and the Home view's paint literal, nothing without a feature there. The M4, the built image's
own Entry 0 in the emulator, entered through the pointer the boot registers: the Home paint runs our features' paints as
before until the stock's own flag is set, then the stock paint alone, with BPM Display's pixels as the proof.
Gegenprobe: without the feature the tempo is drawn with the flag set, as seen on a unit 2026-12-30.
Not covered: the update itself and the screen on the unit."""
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc', 'tests'):
    sys.path.insert(0, str(ROOT / d))
import floor_choice as fc  # noqa: E402
import floor_images as im  # noqa: E402
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import m4asm  # noqa: E402
import patch_floor_breathing_line as bl  # noqa: E402
import patch_floor_update_screen as us  # noqa: E402
import test_floor_bpm as tfb  # noqa: E402
from floor_images import machine  # noqa: E402

pytestmark = pytest.mark.firmware
PANEL = 0x28090090                              # the stock's paint of the block panel
VIEW = 0x29f03000                               # as test_floor_bpm's stock paint expects it
HOME = 'dsp_meter,bpm,gr,preset_color,breathing_line,long_press,inst_level,overload_guard,io_meter,exp_display,label_color'
CASES = {'bpm': 'bpm', 'home': HOME}


@pytest.fixture(params=['stock', 'unbound'])
def base(request):
    return request.param


def paint_of(e0):
    return struct.unpack('<I', im.read(e0, us.PAINT_LIT, 4))[0]


@pytest.mark.parametrize('names', CASES.values(), ids=CASES)
def test_image(base, names):
    """The literal goes to the module and the module on to the paint that was there; beyond segment 0 nothing else changes."""
    before, e0 = im.entry0(base, names), im.entry0(base, names + ',update_screen')
    code, sym = m4asm.assemble_module(us.SRC)
    va = paint_of(e0) - sym['us_home'] - 1
    code = bytearray(code)
    struct.pack_into('<I', code, sym['us_else'], paint_of(before))
    assert im.read(e0, va, len(code)) == code and paint_of(before) != us.PAINT
    # laid over the finished image, as the features built after it move by the module's length
    data = fo.overlay(im.base(base), names.split(','))
    runs = im.changed(kp.get_entry_swapped(data, 0), kp.get_entry_swapped(us.patch(data), 0))
    assert runs and all(us.PAINT_LIT <= lo and hi <= us.PAINT_LIT + 4 for lo, hi in runs)


def test_nothing_without_a_home_paint(base):
    """No feature on the Home paint: the image stays as it is; every build gets the feature."""
    data = im.base(base)
    if data is None:
        pytest.skip('no base')
    assert us.patch(data) is data
    for ids in (['bpm'], ['looper']):
        assert 'update_screen' in fc.features(ids, base)


def test_refuses_a_strange_paint(base):
    e0 = bytearray(im.entry0(base))
    at = im.offset(e0, us.PAINT_LIT, 4)
    e0[at:at + 4] = struct.pack('<I', 0x280d6bed)
    with pytest.raises(SystemExit, match='the Home view'):
        us.patch(us.l6ia.rebuild_archive(im.base(base), {0: bytes(e0)})[0])


@pytest.mark.parametrize('names', CASES.values(), ids=CASES)
def test_which_paint(m4emu, base, names):
    """(frame, view) and the result go through, to ours without the flag, to the stock paint alone with it."""
    ours = paint_of(im.entry0(base, names))
    e0 = im.entry0(base, names + ',update_screen')
    m = machine(m4emu, e0)
    for fn, result in ((ours, 0x11), (us.PAINT, 0x22)):
        m.stub(fn, lambda m, result=result: m.reg('r0', result))
    for flag, result, runs, rests in ((0, 0x11, ours, us.PAINT), (1, 0x22, us.PAINT, ours)):
        m.log.clear()
        m.u8(us.FLAG, flag)
        assert m.call(paint_of(e0), tfb.FB, VIEW) == result
        assert [c[:2] for c in m.calls(runs)] == [(tfb.FB, VIEW)] and not m.calls(rests)


def test_tempo_on_the_update_screen(m4emu, base):
    """BPM Display on a cleared screen: drawn in use; with the flag set not a pixel, and the stock paint still runs."""
    fonts = tfb.fonts(kp.get_entry_swapped(im.base(base), 8)) if im.base(base) else b''

    def pixels(features, flag):
        e0 = im.entry0(base, features)
        u = tfb.Unit(m4emu, e0, fonts, draw=True)
        u.tick()
        u.m.u8(us.FLAG, flag)
        u.m.write(tfb.FB, struct.pack('<H', tfb.BACK) * (tfb.W * 480))
        assert u.m.call(paint_of(e0), tfb.FB, VIEW) == tfb.SENTINEL and len(u.m.calls(us.PAINT)) == 1
        frame = struct.unpack(f'<{tfb.W * 480}H', u.m.read(tfb.FB, 2 * tfb.W * 480))
        return sum(p != tfb.BACK for p in frame)
    drawn = pixels('bpm', 0)
    assert drawn > 100
    assert pixels('bpm', 1) == drawn                            # Gegenprobe: the fault
    assert pixels('bpm,update_screen', 0) == drawn
    assert pixels('bpm,update_screen', 1) == 0


@pytest.mark.parametrize('names', ['gr', 'breathing_line', 'gr,breathing_line', None])
def test_the_panel_paint_asks_for_the_flag_itself(m4emu, base, names):
    """GR Meter and Breathing Line have no check of their own: they draw behind the panel's paint, from the one call in the stock's
    0x28090090, which that skips with the flag set. Run from its start, so a feature put before the stock's check shows here."""
    e0 = im.entry0(base, (names or im.every(base)) + ('' if names is None else ',update_screen'))
    assert im.target(e0, bl.PAINT_SITE) & ~1 != bl.PANEL_PAINT
    m = machine(m4emu, e0)
    m.stub(im.target(e0, bl.PAINT_SITE))
    for flag, runs in ((0, 1), (1, 0)):
        m.log.clear()
        m.u8(us.FLAG, flag)
        m.call(PANEL, tfb.FB)
        assert len(m.calls(im.target(e0, bl.PAINT_SITE))) == runs, flag


@pytest.mark.parametrize('name', ['stock', 'unbound'])
def test_the_check_comes_first_with_every_feature(name):
    """With all features of the base the literal still holds this module: nothing chains in front of it."""
    e0 = im.entry0(name, im.every(name))
    code, sym = m4asm.assemble_module(us.SRC)
    va = paint_of(e0) - sym['us_home'] - 1
    assert im.read(e0, va, sym['us_else']) == bytes(code[:sym['us_else']])
