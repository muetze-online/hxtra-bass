"""floor_overlay features virtual and virtual_test (tools/patch_floor_virtual.py, src/m4/floor/floor_virtual.s, tools/floor_setting_ids.py)
on both Floor bases (HELIX_FLOOR_HXF: stock, HXTRA_FLOOR_BASE: HX Unbound Floor), built through floor_overlay: the ID table's rules;
the image's jumps; and in the emulator, with the firmware's own store, setter, knob step, limits, labels, pages and paint around the
module, a virtual setting read, set, turned, pressed, painted, kept and reset, its neighbours in the container untouched, alone and behind
the features that share the setter and the knob. Not covered: the file in the flash and the power-cycle, a unit's."""
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
import floor_overlay as fo  # noqa: E402
import floor_setting_ids as ids  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import m4asm  # noqa: E402
import patch_floor_menu as mn  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import patch_floor_virtual as vs  # noqa: E402
from floor_images import machine  # noqa: E402
from test_floor_menu import CHANGED, KNOB, LOCK, OUT, UNLOCK, VALUE, hx_places, rd, value_text  # noqa: E402

CHOICE, SWITCH = (s[0] for s in vs.TEST_SETTINGS)
LC = vs.LABEL[0][0]                  # Label Color, with label_color: in ALONE
ALONE, OTHERS = ('virtual_test', 'label_color'), ('dsp_meter', 'tuner', 'inst_level', 'virtual_test')
GET, GET2, SET, LIMITS, CLASS, LABEL, SHORT = 0x28150828, 0x2814f2a8, 0x2814f448, 0x28150be8, 0x28150bac, 0x28094020, 0x280940e4
TURN, CLICK, RESET, LIMIT = 0x28150cb0, 0x28150930, 0x28150efc, 0x2814ea2c
MUTEX, UNMUTEX, NOTIFY, UNSAVED, CTX, ERROR = 0x281567e0, 0x281569f8, 0x2813b360, 0x284e80a5, 0x28125f98, 0x28109a84
HOST_MODE, LOG = 0x2809300c, 0x28109ce8
CONTAINER = 57
RECORD = ids.STORE + 40 * CONTAINER
INT = 2
STEP = 4                            # clicks of a knob the firmware wants for a list's next choice


def test_table():
    assert ids.problems() == []
    assert all(ids.field(f'{e[4]}') == e[:4] for e in ids.VIRTUAL if e[4])
    named = {e[4].split('.')[0]: 0 for e in ids.VIRTUAL if e[4]}
    assert set(named) == set(vs.SETTINGS)                               # every line's feature has its settings, and the other way round
    assert sorted(e[0] for e in ids.VIRTUAL if e[4]) == sorted(s[0] for s in vs.settings(vs.SETTINGS))
    assert not set(ids.CONTAINERS) & set(mn.SPARE) and set(vs.SETTINGS) <= set(fo.FEATURES)
    row = (0xcc, 57, 0, 4, 'a.b', '')
    for other, what in (((0xcc, 57, 4, 4, 'a.c', ''), '0xcc is listed twice'), ((0xcd, 57, 3, 2, 'a.c', ''), '0xcd: over the bits of 0xcc in 57'),
                        ((0xfa, 57, 4, 4, 'a.c', ''), '0xfa is no virtual ID'), ((0xcd, 58, 0, 4, 'a.c', ''), '0xcd: 58 is no container'),
                        ((0xcd, 57, 30, 3, 'a.c', ''), '0xcd: bits 30..32 are not in a 32-bit record'), ((0xcd, 57, 4, 4, 'a.b', ''), 'a.b is listed twice')):
        assert ids.problems((row, other)) == [what]


def data_of(base):
    paths = [os.environ.get(v) for v in ('HELIX_FLOOR_HXF', 'HXTRA_FLOOR_BASE')]
    path = next((p for p in paths if p and os.path.exists(p) and fo.base_of(p)[0] == base), None)      # either may name either
    if not path or not os.path.exists(m4asm.CLANG):
        pytest.skip(f'the {base} base is not set, or no clang')
    return kp.load_l6ia_from_any(path)[0]


@pytest.fixture(scope='module', params=['stock', 'unbound'])
def images(request):
    """{features: Entry 0}, the base under ()"""
    data = data_of(request.param)
    return {(): kp.get_entry_swapped(data, 0), **{n: kp.get_entry_swapped(fo.overlay(data, n), 0) for n in (ALONE, OTHERS)}}


class Unit:
    """The emulator with the store as the boot makes it: every record through the firmware's limits function."""

    def __init__(self, m4emu, e0):
        m = self.m = machine(m4emu, e0)
        self.held, self.told = 0, []
        m.stub(MUTEX, lambda m: self.lock(1))
        m.stub(UNMUTEX, lambda m: self.lock(-1))
        m.stub(NOTIFY, self.notify)
        m.stub(CTX, lambda m: m.reg('r0', OUT + 0x800))
        m.stub(HOST_MODE, lambda m: m.reg('r0', 1))
        m.stub(ERROR, lambda m: m.reg('r0', 0xfffffffd))
        m.stub(LOG)
        self.defaults()

    def lock(self, by):
        assert self.m.reg('r0') == 0x284e8098
        self.held += by
        assert self.held >= 0

    def notify(self, m):
        assert self.held == 0, 'told with the store locked'
        self.told.append((m.reg('r1'), struct.unpack('<B3xI', m.read(m.reg('r2'), 8))))
        m.reg('r0', 0)

    def defaults(self):
        for sid in range(0x89):
            self.m.write(ids.STORE + 40 * sid, struct.pack('<2I', 0, sid) + bytes(32))
            self.m.call(LIMIT, ids.STORE + 40 * sid)
        self.m.u8(UNSAVED, 0)

    def call(self, fn, *args):
        self.told.clear()
        r = self.m.call(fn, *args)
        assert self.held == 0
        return r

    def get(self, sid, fn=GET):
        self.m.write(VALUE, b'\xee' * 8)
        r = self.call(fn, sid, VALUE)
        kind, value = struct.unpack('<B3xI', self.m.read(VALUE, 8))
        return (kind, value) if r == 0 else r

    def set(self, sid, value, kind=INT, source=5):
        self.m.write(VALUE, struct.pack('<2I', kind, value & 0xffffffff))
        return self.call(SET, 0, sid, VALUE, source)

    def raw(self):
        return self.m.u32(RECORD + 12)

    def unsaved(self):
        old = self.m.read(UNSAVED, 1)[0]
        self.m.u8(UNSAVED, 0)
        return old


@pytest.fixture(params=[ALONE, OTHERS], ids=['alone', 'behind_others'])
def unit(m4emu, images, request):
    return Unit(m4emu, images[request.param])


@pytest.mark.firmware
def test_image(images):
    base = images[()]
    assert vs.installed(lambda a, n: rd(base, a, n)) == []
    for sid in ids.CONTAINERS:                                          # a dead record: no label of either kind
        assert all(rd(base, t + 27 * sid, 27) == bytes(27) for t in mn.LABELS)
    _, sym = m4asm.assemble_module(vs.SRC)
    for names in (ALONE, OTHERS):
        e0 = images[names]
        assert vs.installed(lambda a, n: rd(e0, a, n)) == [LC] * (names == ALONE) + [CHOICE, SWITCH]
        at = struct.unpack('<I', rd(e0, GET, 8)[4:])[0] - 1 - sym['vs_get']
        for va, want, entry, before, _ in vs.JUMPS:
            assert va % 4 == 0 and rd(base, va, 8).hex() == want and rd(e0, va, 8) == fm.jump(at + sym[entry])
            if before:
                els = struct.unpack('<I', rd(e0, at + sym[before], 4))[0]
                assert bool(els) == (names == OTHERS) and (not els or els & 1)


@pytest.mark.firmware
def test_no_engine_without_a_virtual_setting(images, request):
    data = data_of('stock')
    e0 = kp.get_entry_swapped(fo.overlay(data, ['tuner']), 0)
    base = kp.get_entry_swapped(data, 0)
    assert all(rd(e0, va, 8) == rd(base, va, 8) for va, *_ in vs.JUMPS)
    with pytest.raises(SystemExit, match='no feature with virtual settings'):
        fo.overlay(data, ['virtual'])


@pytest.mark.firmware
def test_container_default(unit):
    """The table's stock default of each container is what the firmware's own limits function gives, an int."""
    for cid, default in ids.CONTAINERS.items():
        assert struct.unpack('<2I', unit.m.read(ids.STORE + 40 * cid + 0x20, 8)) == (INT, default) == unit.get(cid)


@pytest.mark.firmware
def test_get_and_set(unit):
    u = unit
    for sid, _, choices, default in vs.TEST_SETTINGS:
        assert u.get(sid) == u.get(sid, GET2) == (INT, default)
    for a in range(8):
        for b in range(2):
            for sid, v in ((CHOICE, a), (SWITCH, b)):
                before, old = u.raw(), u.get(sid)
                assert u.set(sid, v) == 0
                assert u.told == ([] if old == (INT, v) else [(CONTAINER, (INT, u.raw()))]) and u.unsaved() == (old != (INT, v))
                assert (before == u.raw()) == (old == (INT, v))
            assert u.get(CHOICE) == u.get(CHOICE, GET2) == (INT, a) and u.get(SWITCH) == (INT, b)
            assert u.raw() == (a ^ 5) << 29 | b << 28
    u.set(CHOICE, 8)
    u.set(SWITCH, -1)
    assert u.get(CHOICE) == (INT, 7) and u.get(SWITCH) == (INT, 1)      # past the highest
    before = u.raw()
    assert u.set(CHOICE, 0x3f800000, 3) == 0xfffffffd and u.raw() == before and not u.told     # a float
    assert u.set(CHOICE, 1, 1) == 0 and u.get(CHOICE) == (INT, 1)       # a bool


@pytest.mark.firmware
def test_other_bits_and_records_stay(unit):
    """Bits of the container this build does not know stay as they are, and so does every other record."""
    u = unit
    assert u.set(CONTAINER, 0x0abcdef5) == 0 and u.raw() == 0x0abcdef5
    store = u.m.read(ids.STORE, 40 * 0x89)
    u.set(CHOICE, 2)
    u.set(SWITCH, 1)
    assert u.raw() == 0x0abcdef5 | 1 << 28 | (2 ^ 5) << 29
    after = u.m.read(ids.STORE, 40 * 0x89)
    at = RECORD - ids.STORE
    assert after[:at] == store[:at] and after[at + 40:] == store[at + 40:] and after[at + 16:at + 40] == store[at + 16:at + 40]


@pytest.mark.firmware
def test_stock_ids_as_before(m4emu, images, unit):
    """Every accessor gives for each stock ID, and for a virtual one the image has not, what the base's gives."""
    stock = Unit(m4emu, images[()])
    others = [i for i in range(0x182) if i not in (CHOICE, SWITCH, LC)]
    named = set(mn.SPARE) | {0x86}                                      # with labels or limits of the features'
    for sid in others:
        got = []
        for u in (stock, unit):
            row = [u.get(sid) if sid not in named else 0, u.get(sid, GET2) if sid not in named else 0]
            for fn, size in ((LIMITS, 40), (CLASS, 1), (LABEL, 27), (SHORT, 27)):
                u.m.write(OUT, b'\xee' * 40)
                r = u.call(fn, sid, OUT, 27)
                row += [r if r >> 31 else 0, u.m.read(OUT, size) if sid not in named else 0]
            got.append(row)
        assert got[0] == got[1], hex(sid)
    changed = 0
    for sid in (57, 45, 25):                                            # the setter, knob and press of a plain int setting
        for do in (lambda u: u.set(sid, 1), lambda u: u.call(CLICK, 0, sid, 1), lambda u: u.call(TURN, sid, STEP, 1)):
            assert do(stock) == do(unit) and stock.told == unit.told
            changed += bool(unit.told)
            assert stock.m.read(ids.STORE + 40 * sid, 40) == unit.m.read(ids.STORE + 40 * sid, 40)
    assert changed >= 4


@pytest.mark.firmware
def test_limits_class_label_text(unit):
    u = unit
    for sid, label, choices, default in vs.TEST_SETTINGS:
        u.set(sid, 1)
        assert u.call(LIMITS, sid, OUT) == 0
        top = len(choices) - 1
        assert struct.unpack('<10I', u.m.read(OUT, 40)) == (0, sid, INT, 1, INT, 0, INT, top, INT, default)
        u.m.write(OUT, b'\xee')
        assert u.call(CLASS, sid, OUT) == 0 and u.m.read(OUT, 1) == b'\0'
        for fn in (LABEL, SHORT):
            u.m.write(OUT, b'\xee' * 40)
            assert u.call(fn, sid, OUT, 27) == 0 and u.m.read(OUT, 28) == label.ljust(27, b'\0') + b'\xee'
            u.m.write(OUT, b'\xee' * 40)
            assert u.call(fn, sid, OUT, 200) == 0 and u.m.read(OUT, 29) == label.ljust(28, b'\0') + b'\xee'
        for v, text in enumerate(choices):
            assert value_text(u.m, sid, v) == text


@pytest.mark.firmware
def test_knob(unit):
    u = unit
    for sid, _, choices, default in vs.TEST_SETTINGS:
        top = len(choices) - 1
        u.set(sid, 0)
        for want in range(1, top + 1):
            assert u.call(TURN, sid, STEP, 1) == 1 and u.told[0][0] == CONTAINER and u.get(sid) == (INT, want)
        u.unsaved()
        assert u.call(TURN, sid, STEP, 1) == 0 and not u.told and not u.unsaved() and u.get(sid) == (INT, top)    # at the end
        for want in range(top - 1, -1, -1):
            assert u.call(TURN, sid, -STEP & 0xffffffff, 1) == 1 and u.get(sid) == (INT, want)
        assert u.call(TURN, sid, -STEP & 0xffffffff, 1) == 0 and u.get(sid) == (INT, 0)
        u.set(sid, 1)
        u.call(CLICK, 0, sid, 1)
        assert u.get(sid) == (INT, default)


@pytest.mark.firmware
def test_reset_and_saved_values(unit):
    """A factory reset and a stock backup (the container at the stock's default) give the defaults; the record's 32 bits are
    everything the file has to carry."""
    u = unit
    u.set(CHOICE, 3)
    u.set(SWITCH, 1)
    saved = u.raw()
    u.defaults()
    assert u.get(CHOICE) == (INT, 5) and u.get(SWITCH) == (INT, 0)
    assert u.set(CONTAINER, saved) == 0 and u.raw() == saved            # the boot and HX Edit's restore: through the setter
    assert u.get(CHOICE) == (INT, 3) and u.get(SWITCH) == (INT, 1)
    u.set(CONTAINER, ids.CONTAINERS[CONTAINER])
    assert u.get(CHOICE) == (INT, 5) and u.get(SWITCH) == (INT, 0)


@pytest.mark.firmware
def test_page_and_paint(unit):
    """The page has both; the firmware's own slot paint shows text and ring; a change repaints them, as the container's notice comes."""
    u, m = unit, unit.m
    m.stub(0x28155f34)                                                  # memset
    texts, rings = [], []
    m.stub(0x280cde30, lambda m: texts.append((m.reg('r0'), m.read(m.reg('r1'), 16).split(b'\0')[0])))
    m.stub(0x280cd8c4, lambda m: rings.append((m.reg('r0'), struct.unpack('<f', struct.pack('<I', m.reg('r1')))[0])))
    place = next(place for place, ids in hx_places(m).items() if CHOICE in ids)
    assert hx_places(m)[place] == [CHOICE, SWITCH]
    m.write(OUT, bytes(10) + bytes(place))
    u.set(CHOICE, 7)
    u.call(KNOB, OUT, 0)
    u.call(KNOB, OUT, 1)
    assert texts == [(0, b'Choice 7'), (1, b'Off')] and rings == [(0, 1.0), (1, 0.0)]
    for va in (KNOB, LOCK, UNLOCK):
        m.stub(va)
    m.log.clear()
    m.call(CHANGED, OUT, CONTAINER)
    assert [c[1] for c in m.calls(KNOB)] == [0, 1] and len(m.calls(LOCK)) == len(m.calls(UNLOCK)) == 2


@pytest.mark.firmware
def test_label_colour(m4emu, images):
    """Every virtual ID, also one the image has no setting for, in Label Color's colour; the rest white."""
    from test_floor_label_color import LABEL_COLOUR, TEAL, WHITE, settings_site
    u = Unit(m4emu, images[ALONE])
    u.m.stub(LABEL_COLOUR)
    for sid in range(0x180):
        u.m.call(settings_site(images[ALONE]) | 1, 3, WHITE, regs={'r5': sid})
        assert u.m.calls(LABEL_COLOUR)[-1][:2] == (3, TEAL if sid in ids.VIRTUAL_IDS else WHITE), sid


@pytest.mark.firmware
def test_label_color_setting(m4emu, images):
    """Label Color through the firmware's own setter, knob and press: in container 130, whose stock default is 8, the default Turquoise;
    all of its 32 bits are kept, past the last colour reads as the default."""
    u = Unit(m4emu, images[ALONE])
    sid, _, names, default = vs.LABEL[0]
    raw = ids.STORE + 40 * 130 + 12
    assert ids.field('label_color.color')[1] == 130 and u.m.u32(raw) == 8 and u.get(sid) == (INT, default) == (INT, 0)
    for v, name in enumerate(names):
        assert u.set(sid, v) == 0 and u.told == ([(130, (INT, 8 ^ v))] if v else [])
        assert u.get(sid) == (INT, v) and u.m.u32(raw) == 8 ^ v and value_text(u.m, sid, v) == name
    assert u.call(TURN, sid, STEP, 1) == 0 and u.call(TURN, sid, -STEP & 0xffffffff, 1) == 1 and u.get(sid) == (INT, len(names) - 2)
    u.call(CLICK, 0, sid, 1)
    assert u.get(sid) == (INT, 0) and u.m.u32(raw) == 8
    assert u.set(130, 0xfffffff0) == 0 and u.m.u32(raw) == 0xfffffff0 and u.get(sid) == (INT, 8)
    u.set(sid, 3)
    assert u.m.u32(raw) == 0xfffffff0 | 8 ^ 3
    u.m.u32(raw, 8 ^ 10)
    assert u.get(sid) == (INT, 0)


@pytest.mark.firmware
def test_read_macro(unit, tmp_path):
    """head()'s VIRTUAL_GET, for a feature's module: the values the firmware's accessor gives."""
    src = tmp_path / 'reader.s'
    src.write_text('.syntax unified\n.thumb\n.thumb_func\nboth:\n    VIRTUAL_GET r0, r2, VIRTUAL_TEST_CHOICE\n'
                   '    VIRTUAL_GET r1, r2, VIRTUAL_TEST_SWITCH\n    orr r0, r0, r1, lsl #8\n    bx lr\n    .ltorg\n')
    code, _ = fm.assemble(str(src), vs.head('virtual_test.choice', 'virtual_test.switch'))
    unit.m.load(0x29f08000, code)
    assert unit.m.call(0x29f08000) == 5
    for a, b in ((0, 1), (7, 0), (2, 1)):
        unit.set(CHOICE, a)
        unit.set(SWITCH, b)
        assert unit.m.call(0x29f08000) == a | b << 8


@pytest.mark.firmware
def test_refusals(monkeypatch):
    data = data_of('stock')
    monkeypatch.setitem(vs.SETTINGS, 'virtual_test', ((SWITCH, b'x', 2, 0),))
    with pytest.raises(SystemExit, match='does not fit its 1 bits'):
        vs.patch(data, ['virtual_test'])
    monkeypatch.setitem(ids.CONTAINERS, 25, 0)
    with pytest.raises(SystemExit, match='container 25 is a setting of this image'):
        vs.patch(data, ['virtual_test'])
