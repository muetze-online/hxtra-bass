"""floor_overlay feature label_color (tools/patch_floor_label_color.py, src/m4/floor/floor_label_color.s and floor_label_param.s)
on the stock Floor base (HELIX_FLOOR_HXF), behind each feature with settings and behind those with block parameters, built
through floor_overlay's main, and with a few of them on the Unbound base too. The image: both calls' bl, the settings' through its jump
in the window, the modules at their places, the IDs those with a label the stock image has empty, the parameters those the stock image's
models have not; without label_color none of it. The M4, in the emulator with the stock functions stubbed: each of Label Color's
colours for HXtra's settings and parameters, white for the others and with White, a colour left over taken back; a change of Label Color
paints the page again by the firmware's own section paint. Without another feature that has either the build refuses. Not covered: the
paints on the unit."""
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
from features import label_color as stomp, tap_color  # noqa: E402
from floor_images import archives, entry0, machine, needed, read as rd, rgb555, target as bl_target, written  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import patch_dist  # noqa: E402
import patch_floor_label_color as lc  # noqa: E402
import patch_floor_menu as menu  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import patch_floor_preset_color as pc  # noqa: E402
import patch_floor_virtual as vs  # noqa: E402

pytestmark = pytest.mark.firmware
VIRTUAL = tuple(s[0] for s in vs.BPM)      # the module knows these by their range
LC, _, NAMES, _ = vs.LABEL[0]
RECORD = vs.ids.STORE + 40 * 130 + 12       # Label Color's, as the value XOR 8, the record's stock default
COLOURS = stomp.COLOURS
LABEL_COLOUR, WHITE, TEAL = 0x280cd88c, 0xffffff, 0x3cceb5
PARAMS = 'click,dist_mix,di_blend,fx_gate,gate_sidechain,gr,label_color'
CASES = {'dsp_meter,label_color': (74, 122), 'dist_mix,auto_gain,dsp_meter,label_color': (74, 122),
         'tap_color,label_color': (121,), 'bpm,label_color': (), 'tuner,label_color': (125, 129),
         'breathing_line,label_color': (58, 59, 60, 131), PARAMS: (119, 132),
         'dist_mix,auto_gain,dsp_meter,tap_color,bpm,tuner,breathing_line,label_color': (58, 59, 60, 74, 121, 122, 125, 129, 131)}


def entries(l6):
    META[(e0 := bytes(kp.get_entry_swapped(l6, 0)))] = kp.get_entry_swapped(l6, 4)
    return e0


META = {}               # Entry 0 -> the same image's Entry 4


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """{features: Entry 0}, stock under ''"""
    return {names: entries(data) for names, data in archives(tmp_path_factory, CASES).items()}


def pick(m, value):
    """The store with Label Color on value."""
    m.u32(RECORD, 8 ^ value)


def module(e0):
    """(the settings' module's address, its bytes, its symbols), from the jump the settings' bl goes to."""
    code, sym = fm.assemble(lc.SRC, lc.head())
    at = bl_target(e0, lc.SITE)
    assert at == lc.CODE_TOP - 8 and rd(e0, at, 4) == fm.jump(0)[:4]
    return struct.unpack('<I', rd(e0, at + 4, 4))[0] - 1 - sym['label_colour'], code, sym


def settings_site(e0):
    va, _, sym = module(e0)
    return va + sym['label_colour']


def test_colours_and_names():
    """The HX Stomp's colours under the Floor's names, Turquoise first; on the display a parameter's label looks as a setting's, and
    its mark is no colour of any other label."""
    assert NAMES[0] == b'Turquoise' and COLOURS[0] == TEAL and NAMES[-1] == b'White' and COLOURS[-1] == WHITE
    assert sorted(NAMES) == sorted(pc.COLOURS) and len(NAMES) == len(COLOURS) == 10
    assert NAMES[1:3] == (b'Red', b'Dark Orange')
    for name, colour in zip(NAMES[:-1], COLOURS):
        assert colour == tap_color.TEXTS[pc.COLOURS.index(name)]
    marked = {c ^ 1 for c in COLOURS}
    assert all(rgb555(c) == rgb555(c ^ 1) for c in COLOURS)
    assert not marked & {*COLOURS, *tap_color.TEXTS, WHITE, 0x808080, 0x6b6b6b, 0x979797, 0xb1b1b1, 0x666666, 0}


def test_site_and_module(images):
    assert bl_target(images[''], lc.SITE) == LABEL_COLOUR
    for names, ids in CASES.items():
        e0 = images[names]
        va, code, sym = module(e0)
        filled = {*range(sym['label_menu'], sym['label_menu'] + 4), *range(sym['label_bits'], sym['label_bits'] + lc.BITS // 8 + 2)}
        assert all(a == b for k, (a, b) in enumerate(zip(rd(e0, va, len(code)), code)) if k not in filled)
        assert rd(e0, lc.CODE_TOP - lc.ROOM, lc.ROOM - 8) == rd(images[''], lc.CODE_TOP - lc.ROOM, lc.ROOM - 8)
        assert rd(e0, lc.CHANGED, 8) == fm.jump(va + sym['label_changed'])
        assert rd(e0, lc.SITE - 4, 4) == rd(images[''], lc.SITE - 4, 4)             # mvn r1, #0xff000000 stays
        bits = int.from_bytes(rd(e0, va + sym['label_bits'], lc.BITS // 8), 'little')
        assert tuple(lc.FIRST + k for k in range(lc.BITS) if bits >> k & 1) == ids


def test_every_spare_id(m4emu, images):
    """Every spare ID at once: coloured each, white next to them."""
    names = 'dsp_meter,label_color'
    m, e0 = machine(m4emu, images[names]), images[names]
    va, _, sym = module(e0)
    pick(m, 0)
    assert len(menu.SPARE) == 16 and 130 not in menu.SPARE
    bits = sum(1 << (sid - lc.FIRST) for sid in menu.SPARE)
    m.write(va + sym['label_bits'], bits.to_bytes(lc.BITS // 8, 'little'))
    m.stub(LABEL_COLOUR)
    for sid in range(0, 140):
        m.call(va + sym['label_colour'] | 1, 3, WHITE, regs={'r5': sid})
        assert m.calls(LABEL_COLOUR)[-1][:2] == (3, TEAL if sid in menu.SPARE else WHITE), sid


@pytest.mark.parametrize('names', list(CASES))
def test_colours(m4emu, images, names):
    """Each of Label Color's values, and one past the last (Turquoise)."""
    m = machine(m4emu, images[names])
    m.stub(LABEL_COLOUR)
    fn = settings_site(images[names])
    for value, colour in (*enumerate(COLOURS), (10, TEAL), (15, TEAL)):
        pick(m, value)
        for sid in (*CASES[names], LC, *(VIRTUAL if 'bpm' in names else ()),
                    127, 136, 0x17e, 103, 0, 7, 25, 26, 102, 126, 57, 63, 130, 137, 138, 0xffff):
            m.call(fn | 1, 3, WHITE, regs={'r5': sid})
            want = colour if sid in CASES[names] or sid in vs.ids.VIRTUAL_IDS else WHITE
            assert m.calls(LABEL_COLOUR)[-1][:2] == (3, want), (value, sid)


@pytest.mark.parametrize('base', ['stock', 'unbound'])
def test_without_label_color(base):
    """A build without the feature has nothing of it: no setting, the stock's label calls, the menu's own jump."""
    names = 'dist_mix,tuner,bpm,gr'
    e0, stock = entry0(base, names), entry0(base)
    assert LC not in menu.own(lambda a, n: rd(e0, a, n))
    for site, n in ((lc.SITE, 4), (lc.PARAM_SITE, 4), (lc.TEXT_FN, 8), (lc.CODE_TOP - lc.ROOM, lc.ROOM)):
        assert rd(e0, site, n) == rd(stock, site, n)
    va = struct.unpack('<I', rd(e0, menu.LIMITS + 4, 4))[0] - 1
    _, sym = fm.m4asm.assemble_module(menu.SRC)
    assert rd(e0, lc.CHANGED, 8) == fm.jump(va - sym['mn_limits'] + sym['mn_repaint'])


PAGE_CALLS = (0x280cd42c, 0x280cd420, 0x280cdf3c, 0x280cd2e8, 0x280cdf6c, 0x280cdfc4, 0x280cd444, 0x280cd438, 0x280cd250, 0x280cd2a8,
              0x280cd274, 0x280cd290, 0x280ccd54, 0x280ccd78, 0x280cde7c, 0x280cd954, 0x280cd96c, 0x280cd93c, 0x280cde4c, 0x280cd8a8,
              0x280c2da4, 0x280cd804)           # the section paint's calls that draw; not the store's, nor the page function
LOCK, UNLOCK, REDRAW, CHANGED_FN = 0x2808ee38, 0x2808ee44, 0x2808a060, 0x280c31f8


@pytest.mark.parametrize('base', ['stock', 'unbound'])
def test_a_change_recolours_the_page(m4emu, base):
    """Label Color turned on any page, HXtra's and a stock one: the whole section paint, once, so each slot's label takes the new colour,
    also those of settings with a store ID of their own. Another setting's change goes to the menu's repaint, no label coloured."""
    e0 = entry0(base, 'breathing_line,tap_color,bpm,tuner,label_color')
    m, panel, view = machine(m4emu, e0), 0x29f02000, 0x29f03000
    for fn in (*PAGE_CALLS, LOCK, UNLOCK, REDRAW, LABEL_COLOUR, 0x281567e0, 0x281569f8):
        m.stub(fn)
    pages = {(5, 1): [131, 58, 59, 60, LC], (5, 2): [*VIRTUAL, 121], (6, 0): [125, 129], (0, 0): [], (5, 0): []}
    for (cat, page), own in pages.items():
        m.write(view, bytes(5) + bytes([cat]) + bytes(10))
        m.write(panel, struct.pack('<I', view) + bytes(6) + bytes([cat, page]) + bytes(0x60))
        shown = [m.call(0x280c2cd8, panel, k) for k in range(6)]
        assert not own or shown[:len(own)] == own
        for value, colour in enumerate(COLOURS):
            pick(m, value)
            m.log.clear()
            m.call(CHANGED_FN, panel, 130)
            assert [c[:2] for c in m.calls(LABEL_COLOUR)] == [(k, colour if sid in own else WHITE) for k, sid in enumerate(shown) if sid != menu.EMPTY]
            assert len(m.calls(LOCK)) == len(m.calls(UNLOCK)) == len(m.calls(REDRAW)) == 1
            assert [c[1] for c in m.calls(0x280c2da4)] == [k for k, sid in enumerate(shown) if sid != menu.EMPTY]
        m.log.clear()
        m.call(CHANGED_FN, panel, 57)                                   # BPM's container
        assert not m.calls(LABEL_COLOUR) and len(m.calls(REDRAW)) == 1
        assert [c[1] for c in m.calls(0x280c2da4)] == [k for k, sid in enumerate(shown) if sid in vs.ids.VIRTUAL_IDS and (cat, page) != (5, 0)]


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
            code, sym = fm.assemble(lc.PARAM_SRC, lc.head())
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
    pick(m, 0)
    for k, (pid, (n, first)) in enumerate(models.items()):
        for second in (0, 1):
            for index in (*range(first, n), *range(first)):             # a stock label right after one of HXtra's, on the same slot
                assert label(k % 6, pid, index, second) == (TEAL ^ 1 if index >= first else WHITE), (pid, index)
    stock = next(pid for pid in range(1, 800) if pid not in models)
    pid, first = next((pid, first) for pid, (_, first) in models.items())
    for value, colour in enumerate(COLOURS):
        pick(m, value)
        assert label(1, pid, first) == (WHITE if colour == WHITE else colour ^ 1)
        for now in range(len(COLOURS)):                                 # a label left from before a change of Label Color
            pick(m, now)
            m.u32(objects + 0x30 * 1 + 0x1c, colour ^ 1 if colour != WHITE else WHITE)
            assert label(1, stock, 9) == WHITE
            m.u32(objects + 0x30 * 1 + 0x1c, colour ^ 1 if colour != WHITE else WHITE)
            assert label(1, pid, first) == (WHITE if now == len(COLOURS) - 1 else COLOURS[now] ^ 1)
    pick(m, 0)
    for stays in (*COLOURS, *tap_color.TEXTS, 0x808080, 0x6b6b6b, 0x979797):        # the settings' and the stock's own colours
        m.u32(objects + 0x30 * 2 + 0x1c, stays)
        assert label(2, stock, 9) == stays
    label(4, pid, first)
    m.log.clear()
    m.call(lc.TEXT_FN | 1, 4, text)
    assert m.u32(objects + 0x30 * 4 + 0x1c) == WHITE and len(m.calls(0x2808df40)) == 1
    m.log.clear()
    m.call(lc.TEXT_FN | 1, 6, text)                                     # no such slot: nothing, as the stock
    assert m.log == []


def test_param_label_past_the_last_slot(m4emu, images):
    """The knob drawer's label call with a slot past the six, for one of HXtra's parameters and for a stock one: nothing coloured and no
    text written, as the stock label function returns for it."""
    e0, text, info = images[PARAMS], 0x28fe0000, 0x28fe1000
    m = machine(m4emu, e0)
    for fn in (LABEL_COLOUR, 0x2808e008, 0x2808e0b0, 0x2808df40, 0x281563d8):
        m.stub(fn)
    pid, (_, first) = next(iter(ours(images, PARAMS).items()))
    stock = next(pid for pid in range(1, 800) if pid not in ours(images, PARAMS))
    for value in range(len(COLOURS)):
        pick(m, value)
        for model in (pid, stock):
            m.write(info, struct.pack('<BII', 0, model, 0x1234))
            m.write(m4emu.STACK_TOP, bytes(0xd4))
            m.u8(m4emu.STACK_TOP + 0xa4, first)
            for slot in (6, 7, 0xff, 0xffffffff):
                m.log.clear()
                m.call(bl_target(e0, lc.PARAM_SITE) | 1, slot, text, regs={'r5': info})
                assert m.log == [], (value, model, slot)
            m.log.clear()
            m.call(bl_target(e0, lc.PARAM_SITE) | 1, 5, text, regs={'r5': info})
            assert len(m.calls(0x2808df40)) == 1


def test_needs_a_feature_with_settings(tmp_path):
    stock = needed()
    with pytest.raises(SystemExit, match='nothing to colour'):
        written(stock, str(tmp_path / 'out.hxf'), 'label_color')
