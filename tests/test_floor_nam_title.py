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


def test_bytes():
    """In the app only the two jumps' targets change, and only Entry 0 does."""
    a, b = fi.entry0('unbound'), fi.entry0('unbound', 'nam_title')
    assert len(a) == len(b)
    sites = {va + 4 + i for va, _, _ in pt.JUMPS for i in range(4)}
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
