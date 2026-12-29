"""floor_overlay feature nam_title (tools/patch_floor_nam_title.py, src/m4/floor/floor_nam_title.s): the NAM block's panel title on
the Helix Floor, alone and beside every other feature of the Unbound base (HXTRA_FLOOR_BASE).

The built image's code runs in the emulator from the two places the Unbound base's title patch hooks, through its own code, up to
where the stock code goes on. Gegenprobe: the base without the feature titles the block "Amp" and paints it as an IR.
Not covered: the look on the screen (checked on a unit with a RAM start)."""
import struct

import pytest

import floor_images as fi
import patch_floor_nam_title as pt
from floor_images import fo, kp
from test_floor_mirror import machine

pytestmark = pytest.mark.firmware
ALL = ','.join(n for n in fo.FEATURES if n != 'screen_mirror')
CASES = ('nam_title', ALL)
TITLE_AT, TITLE_ON, IR_NAME = 0x280ac164, 0x280ac16c, 0x280ac8ee        # after the name's copy; the stock title, the IR's name
KNOB_AT, KNOB_DONE, IR_KNOB = 0x280ad37c, 0x280ad382, 0x280ad38e        # the knobs' painter's end, its return, its IR branch
TITLE, STYLES = 0x280abe2c, 0x280f835c
HANDLER, KNOBS = 0x280aeda0, 0x280ad17c        # (view, event); (view, knob on the page, index, block, 0)
SECOND, NOT_SHOWN = 0x280af10e, 0x280aedda
BLOCK = 0x29f10000
AMP, IR = 12, 15
NAM = (AMP, 380)
OTHERS = ((AMP, 379), (AMP, 381), (AMP, 380 + 65536), (11, 380), (1, 380))


@pytest.fixture(params=CASES, ids=('alone', 'all'))
def e0(request):
    return fi.entry0('unbound', request.param)


def run(m4emu, e0, at, ends, block, knob=0):
    """(the end reached, the machine) from at with a block (category, preset ID); .painted: the titles painted on the way."""
    m, reached = machine(m4emu, e0), []
    sp, back = m4emu.STACK_TOP, m4emu.RETURN | 1
    m.write(BLOCK, struct.pack('<xI7xBx', block[1], block[0]))
    m.write(sp + 0x50, b'Amp\0' + b'\xee' * 13)
    m.u32(sp + 0xa4, knob)
    m.painted = []
    for end in ends:
        m.stub(end, lambda m, end=end: (reached.append(end), m.reg('lr', back)))
    m.stub(TITLE, lambda m: m.painted.append((m.reg('r0'), m.read(m.reg('r1'), 44))))
    m.call(at, regs=dict(r4=0, r5=BLOCK, r6=BLOCK))
    assert len(reached) == 1
    return reached[0], m


def title(m4emu, e0, block):
    end, m = run(m4emu, e0, TITLE_AT, (TITLE_ON, IR_NAME, 0x280ac374), block)
    return end, m.read(m4emu.STACK_TOP + 0x50, 17)


def test_title(m4emu, e0):
    """ "NAM" for the NAM block, whose capture name comes from the base's code as before; every other block's stays."""
    assert title(m4emu, e0, NAM) == (IR_NAME, b'NAM\0' + b'\xee' * 13)
    base = fi.entry0('unbound')
    assert title(m4emu, base, NAM) == (IR_NAME, b'Amp\0' + b'\xee' * 13)
    for block in OTHERS + ((IR, 380), (IR, 1)):
        assert title(m4emu, e0, block) == title(m4emu, base, block) != title(m4emu, e0, NAM), block


def test_knob(m4emu, e0):
    """The first knob paints the NAM block's title again, in the stock table's Amp style; the others do not."""
    ends = (KNOB_DONE, IR_KNOB)
    end, m = run(m4emu, e0, KNOB_AT, ends, NAM)
    assert end == KNOB_DONE and m.painted == [(BLOCK, fi.read(e0, STYLES + 16 * 44, 44))]
    for knob in (1, 6, 9):
        end, m = run(m4emu, e0, KNOB_AT, ends, NAM, knob)
        assert end == KNOB_DONE and not m.painted
    base = fi.entry0('unbound')
    assert run(m4emu, base, KNOB_AT, ends, NAM)[0] == IR_KNOB
    for block in OTHERS + ((IR, 380), (IR, 1)):
        end, m = run(m4emu, e0, KNOB_AT, ends, block)
        assert end == run(m4emu, base, KNOB_AT, ends, block)[0] == (IR_KNOB if block[0] == IR else KNOB_DONE) and not m.painted


def new_value(m4emu, e0, page, index, block=NAM, params=9):
    """The edit view gets a parameter's new value (event 6/0x14) with the block's page in view; -> (knobs drawn, titles painted,
    refreshes)."""
    m, knobs, titles = machine(m4emu, e0), [], []
    view, event, gui, number = 0x29f20000, 0x29f21000, 0x29f22000, 1
    info = struct.pack('<xI7xB', block[1], block[0]) + bytes(7) + struct.pack('<I', params) + bytes(28)
    m.stub(0x281043e8, lambda m: (m.u8(m.reg('r0'), 0), m.reg('r0', number)))       # the selected block, its first model
    m.stub(0x28104c9c, lambda m: m.reg('r0', 0))
    m.stub(0x280928c4, lambda m: m.reg('r0', gui))
    m.stub(0x281474c0, lambda m: m.reg('r0', 0x1234))
    m.stub(0x28148ccc, lambda m: (m.write(m.reg('r2'), info[:52]), m.reg('r0', 0)))
    m.stub(0x2813811c, lambda m: m.reg('r0', 0))
    m.stub(KNOBS, lambda m: knobs.append((m.reg('r1'), m.reg('r2'))))
    m.stub(TITLE, lambda m: titles.append((m.read(m.reg('r0') + 1, 4), m.read(m.reg('r1'), 44))))
    m.stub(0x2808a060)
    m.write(view, b'\1' + bytes(0xff))
    m.u8(view + 0x62, page)
    m.write(gui, bytes(0x1a00))
    m.write(event, struct.pack('<4xBB2xI4xI8x', 6, 0x14, number, index))
    assert m.call(HANDLER, view, event) == 0
    return knobs, titles, [c[:2] for c in m.calls(0x2808a060)]


def test_a_new_model_out_of_view_paints_the_title(m4emu, e0):
    style = fi.read(e0, STYLES + 16 * 44, 44)
    assert new_value(m4emu, fi.entry0('unbound'), 1, 0) == ([], [], [])         # the base: the old name stays
    assert new_value(m4emu, e0, 1, 0) == ([], [(struct.pack('<I', 380), style)], [(0, 1)])


def test_other_new_values_go_as_in_the_base(m4emu, e0):
    base = fi.entry0('unbound')
    cases = [(0, 0, NAM, [(0, 0)]), (0, 5, NAM, [(5, 5)]), (1, 7, NAM, [(1, 7)]), (0, 7, NAM, []), (1, 1, NAM, [])]
    for page, index, block, knobs in cases + [(1, 0, b, []) for b in OTHERS + ((IR, 1),)]:
        want = knobs, [], [(0, 1)] * len(knobs)
        assert new_value(m4emu, e0, page, index, block) == new_value(m4emu, base, page, index, block) == want, (page, index, block)


def test_an_index_past_the_parameters_goes_on_in_the_stock_code(m4emu, e0):
    for params, end in (6, SECOND), (7, NOT_SHOWN):
        m, reached = machine(m4emu, e0), []
        m.write(BLOCK, struct.pack('<xI7xBx', 380, AMP))
        for va in (SECOND, NOT_SHOWN):
            m.stub(va, lambda m, va=va: (reached.append(va), m.reg('lr', m4emu.RETURN | 1)))
        m.call(pt.HIDDEN, regs=dict(r3=params, r8=BLOCK, r9=6))
        assert reached == [end]


def test_bytes():
    """In the app only the two jumps' targets and the jump at HIDDEN change, and only Entry 0 does."""
    a, b = fi.entry0('unbound'), fi.entry0('unbound', 'nam_title')
    assert len(a) == len(b)
    sites = {va + 4 + i for va, _, _ in pt.JUMPS for i in range(4)} | {pt.HIDDEN + i for i in range(8)}
    diff = {dst + i for p, n, dst in fo.partition_guard._segments(a) if dst >= 0x28000000
            for i in range(n) if a[p + i] != b[p + i]}
    assert diff and diff <= sites
    x = fi.base('unbound')
    y = fo.overlay(x, ['nam_title'])
    assert all(kp.get_entry_swapped(x, i) == kp.get_entry_swapped(y, i) for i in range(1, 10))


def test_stock_base():
    """The stock base has no NAM: nothing changes."""
    if fi.base('stock') is None:
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    assert fi.entry0('stock', 'nam_title') == fi.entry0('stock')


def test_refuses_an_unknown_title_patch():
    x = fi.base('unbound')
    if x is None:
        pytest.skip('HXTRA_FLOOR_BASE not set or no clang')
    with pytest.raises(SystemExit, match="nt_title"):
        pt.patch(pt.patch(x))
