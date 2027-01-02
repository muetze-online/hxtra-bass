"""floor_overlay feature preset_color (tools/patch_floor_preset_color.py, src/m4/floor/floor_preset_color.s, the preset-key engine
src/m4/preset_keys.s) on the stock Floor base (HELIX_FLOOR_HXF), alone and with every other feature, built through floor_overlay's
main.

The image: the preset LEDs function's colour and off calls, the five preset-file sites (both serializers, the second TOC write, the
load's section read, set edit buffer's parser) on the modules, both in their window of the Entry 2 copy, the Home paint pointer on
pc_paint and on to the paint that was there, the settings' labels, the lit and dim tables from the LED driver's own palette. The
M4, the built image's own Entry 0 in the emulator, the stock preset LEDs function 0x280b3970 run on a view of 4 and of 8 switches,
in Preset mode and with the presets on the second row: the current preset's ring lit, in This Preset's colour, else in Preset LED
Color's; every other ring red and off, as stock, unless its preset's file ends in a whole colour key: then on in its dim colour,
read from that slot's file; red before the boot fills the store and past the range; the stock image red whatever the records say.
The Home paint: a changed setting recolours the ring it lit, once; not when the LED shows another colour by now (another mode lit
it, also in the very colour the preset had: Snapshot, Stomp and Looper mode and the layouts without presets). The preset file: both serializers (A's four arguments passed on) then This Preset's key last, the count raised by one with
PRESET_FLAG(_, 2), none for None; a load sets This Preset from the key and to None without it, a preset change switches the ring;
HX Edit's set edit buffer takes the key when it carries one and keeps This Preset when it carries none. The firmware's limits
function gives 0..9 and 0..10, default 0, Global Settings > LoXtra a page "Preset LEDs" with both, and the value texts are the
palette's names (and None).
Not covered: the stock serializers, file system and LED driver themselves (stubbed), which callers of 0x280b3970 run on which
events, the time 8 file reads a bank take, and whether the boot fills the store before it loads the preset (muetze's test)."""
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
from floor_images import entries0, machine, read as rd, target as bl_target  # noqa: E402
import floor_overlay as fo  # noqa: E402
import m4asm  # noqa: E402
import patch_floor_label_color as lc  # noqa: E402
import patch_floor_menu as mn  # noqa: E402
import patch_floor_preset_color as pc  # noqa: E402
import patch_floor_tap_color as tc  # noqa: E402
from features import tap_color as stomp  # noqa: E402
from test_floor_menu import hx_pages  # noqa: E402
from test_floor_tap_color import text  # noqa: E402

pytestmark = pytest.mark.firmware
ALL = ','.join(fo.FEATURES)
CASES = ('preset_color', ALL)
ID, THIS = pc.SETTINGS[0][0], pc.SETTINGS[1][0]
STORE, LIMITS, LONG_LABEL = 0x284e80ac, 0x2814ea2c, 0x28094020
LED_MODE, STRIP, CLOCK_OBJ, STRIP_TEXT, SWITCH_FN = 0x2808a1d8, 0x2808a3bc, 0x280928cc, 0x280b3150, 0x280b3264
RINGS = (7, 8, 9, 10, 1, 2, 3, 4)               # *0x280b3a5c: the preset switches' rings
STOCK_PAINT = 0x280d6be9
VIEW, FRAME, HOME = 0x28f80000, 0x28f90000, 0x28fa0000     # the footswitch view, which the preset LEDs function takes; the Home view
PRESET_MODE, LAYOUT = 1, 0xba               # view + 0x40: 0 Stomp, 1 Preset, 2 Snapshot, 3 Looper; Preset's: 0 8 presets, 1..4 presets and
                                            # stomps or snapshots, 5..7 no presets


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """{features: Entry 0}, stock under ''"""
    return entries0(tmp_path_factory, CASES)


def u32(e0, va):
    return struct.unpack('<I', rd(e0, va, 4))[0]


def module(e0):
    """(its address, symbols): from the colour call's bl."""
    _, sym = m4asm.assemble_module(pc.SRC)
    return bl_target(e0, pc.SITE) - sym['pc_led'], sym


def keys(e0):
    """(the preset-key engine's address, its symbols): from the first serializer's bl."""
    _, sym = pc.engine(0, 0)
    return bl_target(e0, pc.KEY_CALLS[0][0]) - sym['pk_serialize'], sym


def test_window():
    assert pc.CODE_TOP == mn.CODE_TOP - mn.ROOM - lc.PARAM_ROOM


def test_image(images):
    stock = images['']
    code, sym = m4asm.assemble_module(pc.SRC)
    assert bl_target(stock, pc.SITE) == pc.LED_COLOUR and u32(stock, pc.PAINT_LIT) == STOCK_PAINT
    for names in CASES:
        e0 = images[names]
        va, _ = module(e0)
        assert pc.CODE_TOP - pc.ROOM <= va and va + len(code) <= pc.CODE_TOP
        assert rd(e0, pc.SITE - 4, 4) == rd(stock, pc.SITE - 4, 4)
        assert struct.unpack('<10I', rd(e0, va + sym['pc_leds'], 40)) == stomp.LEDS
        pairs = struct.unpack('<20I', rd(stock, pc.PALETTE, 80))
        assert struct.unpack('<10I', rd(e0, va + sym['pc_dims'], 40)) == tuple(dict(zip(pairs[::2], pairs[1::2]))[c]
                                                                                  for c in stomp.LEDS)
        assert bl_target(e0, pc.OFF_SITE) == va + sym['pc_off'] and rd(e0, pc.OFF_SITE - 4, 4) == pc.OFF_BEFORE
        assert bl_target(stock, pc.OFF_SITE) == pc.LED_MODE
        kva, ksym = keys(e0)
        assert pc.CODE_TOP - pc.ROOM <= kva and kva + len(pc.engine(0, 0)[0]) <= va
        for site, target, handler in pc.KEY_CALLS:
            assert bl_target(stock, site) == target and bl_target(e0, site) == kva + ksym[handler]
        assert u32(e0, kva + ksym['pk_writers']) == (va + sym['pc_key_write']) | 1
        assert u32(e0, kva + ksym['pk_finders']) == (va + sym['pc_key_found']) | 1
        for sid, label, *_ in pc.SETTINGS:
            for table in tc.LABELS:
                assert rd(e0, table + tc.LABEL_LEN * sid, tc.LABEL_LEN).rstrip(b'\0') == label
        before = u32(e0, va + sym['pc_else'])
        if names == 'preset_color':
            assert u32(e0, pc.PAINT_LIT) == (va + sym['pc_paint']) | 1 and before == STOCK_PAINT
        else:                                   # the GR Meter's gr_home, and what runs before ours: the paint chain holds it
            assert before & 1 and before != (va + sym['pc_paint']) | 1


def unit(m4emu, e0, value=None):
    """The emulated M4 with the setting's record (type 2, value; None: not filled yet), the LED driver's colour calls kept in its
    state as the driver keeps them, the other calls of the preset LEDs function stubbed."""
    m = machine(m4emu, e0)
    m.write(STORE + 40 * ID + 8, struct.pack('<2I', 0 if value is None else 2, value or 0))

    def colour(m):
        led, c = m.reg('r0'), m.reg('r1')
        if led < 12:
            state = pc.LED_STATE + 12 * led
            m.write(state + 8, struct.pack('<HB', c & 0xffff, c >> 16))
    m.stub(pc.LED_COLOUR, colour)
    for fn in (LED_MODE, STRIP, CLOCK_OBJ, STRIP_TEXT, SWITCH_FN):
        m.stub(fn)
    preset_files(m, {})
    return m


SETLIST, FILE_ID = 3, 0x1000
CUR_REF, DIR, H_INIT, H_OPEN, H_CLOSE = 0x281043b4, 0x281048cc, 0x28103874, 0x28104164, 0x28103eec
FS_SEEK, FS_READ, FS_SIZE = 0x281123ec, 0x28112338, 0x28112564


def preset_files(m, files):
    """The file functions preset colour reads through, on files ({slot: contents}); a slot without one fails to open. m.opened
    lists the slots opened, m.closed counts the closes."""
    stubbed = hasattr(m, 'files')
    m.files, m.opened, m.closed, m.at = files, [], [0], {}
    if stubbed:                                 # a stub's handlers stay: each would run once more
        return
    slot = lambda handle: m.u32(handle) - FILE_ID

    def cur_ref(m):
        m.write(m.reg('r0'), struct.pack('<2I', SETLIST, 99))

    def dir_entry(m):
        assert m.u32(m.reg('r0')) == SETLIST
        m.u32(m.reg('r1'), FILE_ID + m.u32(m.reg('r0') + 4))

    def h_open(m):
        m.opened.append(slot(m.reg('r0')))
        m.reg('r0', 0 if slot(m.reg('r0')) in m.files else -5)

    def h_close(m):
        m.closed[0] += 1

    def seek(m):
        m.at[slot(m.reg('r0') - pc_file)] = m.reg('r1')

    def read(m):
        k = slot(m.reg('r0') - pc_file)
        data = m.files[k][m.at[k]:m.at[k] + m.reg('r2')]
        m.write(m.reg('r1'), data)
        m.reg('r0', len(data))
    pc_file = 0x18
    m.stub(CUR_REF, cur_ref)
    m.stub(DIR, dir_entry)
    m.stub(H_INIT, lambda m: m.u32(m.reg('r2'), m.reg('r0')))
    m.stub(H_OPEN, h_open)
    m.stub(H_CLOSE, h_close)
    m.stub(FS_SIZE, lambda m: m.reg('r0', len(m.files[slot(m.reg('r0') - pc_file)])))
    m.stub(FS_SEEK, seek)
    m.stub(FS_READ, read)


def colour_key(value):
    return bytes([pc.PRESET_KEY, 0xc4, 5]) + b'HXPC' + bytes([value])


def setting(m, value, sid=ID):
    m.write(STORE + 40 * sid + 8, struct.pack('<2I', 2, value))


def this(m):
    """This Preset's record: (type, value)."""
    return struct.unpack('<2I', m.read(STORE + 40 * THIS + 8, 8))


def leds(m, current, count=4, mode=PRESET_MODE, row=0):
    """The stock preset LEDs function on a view of count switches with preset current selected -> ({ring: colour}, {ring: mode})."""
    m.write(VIEW, bytes(0x100))
    m.u8(VIEW + 0x40, mode)
    m.u32(VIEW + 0x44, current)
    m.u32(VIEW + 0xac, count)
    m.u8(VIEW + 0xba, row)
    m.log.clear()
    m.call(pc.FN | 1, VIEW)
    colours = {r: c for r, c, *_ in m.calls(pc.LED_COLOUR)}
    modes = {r: c for r, c, *_ in m.calls(LED_MODE)}
    return colours, modes


def lit(current, count=4, second_row=False):
    """The ring of the current preset, and the bank's rings."""
    first = count if second_row else 0
    return RINGS[first + current % count], RINGS[first:first + count]


@pytest.mark.parametrize('names', CASES)
def test_ring(m4emu, images, names):
    e0 = images[names]
    for value, want in enumerate(stomp.LEDS):
        for current, count, mode, row in ((5, 4, 1, 0), (2, 8, 1, 0), (7, 8, 1, 0), (1, 4, 1, 1)):
            m = unit(m4emu, e0, value)
            colours, modes = leds(m, current, count, mode, row)
            ring, bank = lit(current, count, row == 1)
            assert set(colours) == set(bank)
            assert colours == {r: want if r == ring else tc.RED_VALUE for r in bank}
            assert modes == {r: 1 if r == ring else 0 for r in bank}
    for value in (None, 10, 14):                # before the boot fills the store, and a value past the limits: Red
        m = unit(m4emu, e0, value)
        assert set(leds(m, 5)[0].values()) == {tc.RED_VALUE}


def test_stock_red(m4emu, images):
    """Gegenprobe: the stock image lights every ring red, whatever the record says; Stomp mode lights none."""
    m = unit(m4emu, images[''], 6)
    assert set(leds(m, 5)[0].values()) == {tc.RED_VALUE}
    m = unit(m4emu, images['preset_color'], 6)
    assert leds(m, 5, mode=2) == ({}, {})


def paint(m, e0):
    """The Home view's paint through the pointer the boot registers -> the colour calls it made."""
    m.log.clear()
    m.call(u32(e0, pc.PAINT_LIT), FRAME, HOME)
    return [c[:2] for c in m.calls(pc.LED_COLOUR)]


def test_paint(m4emu, images):
    e0 = images['preset_color']
    m = unit(m4emu, e0, 2)
    m.stub(STOCK_PAINT)
    assert paint(m, e0) == []                   # nothing lit yet
    assert len(m.calls(STOCK_PAINT)) == 1
    leds(m, 5)
    ring = lit(5)[0]
    assert paint(m, e0) == []                   # no change
    setting(m, 6)
    assert paint(m, e0) == [(ring, stomp.LEDS[6])] and len(m.calls(STOCK_PAINT)) == 1
    assert paint(m, e0) == []                   # once
    m.write(pc.LED_STATE + 12 * ring + 8, struct.pack('<HB', 0x1234, 0x56))    # another mode lit the ring
    setting(m, 7)
    assert paint(m, e0) == []
    m.write(pc.LED_STATE + 12 * ring + 8, struct.pack('<HB', stomp.LEDS[6] & 0xffff, stomp.LEDS[6] >> 16))
    assert paint(m, e0) == []                   # not ours any more until the preset LEDs function lights it again
    leds(m, 5)
    setting(m, 3)
    assert paint(m, e0) == [(ring, stomp.LEDS[3])]


@pytest.mark.parametrize('names', CASES)
@pytest.mark.parametrize('mode, layout', [(2, 0), (0, 0), (3, 0), (1, 5), (1, 6), (1, 7)])
def test_paint_leaves_another_modes_ring_in_the_same_colour(m4emu, images, names, mode, layout):
    """Snapshot, Stomp and Looper mode and Preset mode's layouts without presets light the ring in the very colour the preset had: a
    changed setting leaves it. Back in Preset mode the ring has the new colour, and follows the setting again."""
    e0 = images[names]
    m = unit(m4emu, e0, 0)
    m.stub(u32(e0, module(e0)[0] + module(e0)[1]['pc_else']))
    leds(m, 5)
    ring = lit(5)[0]
    m.u8(VIEW + 0x40, mode)
    m.u8(VIEW + LAYOUT, layout)
    m.write(pc.LED_STATE + 12 * ring + 8, struct.pack('<HB', stomp.LEDS[0] & 0xffff, stomp.LEDS[0] >> 16))      # a red snapshot or block
    setting(m, 6)
    assert paint(m, e0) == [] and paint(m, e0) == []
    assert leds(m, 5)[0][ring] == stomp.LEDS[6]
    assert paint(m, e0) == []
    setting(m, 3)
    assert paint(m, e0) == [(ring, stomp.LEDS[3])]


@pytest.mark.parametrize('layout', range(5))
def test_paint_in_every_layout_with_presets(m4emu, images, layout):
    e0 = images['preset_color']
    m = unit(m4emu, e0, 0)
    m.stub(STOCK_PAINT)
    leds(m, 5, 4 if layout else 8, row=layout)
    ring = lit(5, 4 if layout else 8, layout in (1, 3))[0]
    setting(m, 6)
    assert paint(m, e0) == [(ring, stomp.LEDS[6])]


def test_paint_chain(m4emu, images):
    """With every feature the Home paint still runs the GR Meter's and on to the stock one."""
    e0 = images[ALL]
    m = unit(m4emu, e0, 2)
    va, sym = module(e0)
    nxt = u32(e0, va + sym['pc_else'])
    m.stub(nxt)
    m.call(u32(e0, pc.PAINT_LIT), FRAME, VIEW)
    assert len(m.calls(nxt)) == 1


@pytest.mark.parametrize('names', ('',) + CASES)
def test_settings_page(m4emu, images, names):
    """The settings as the unit shows them, by the firmware's own functions: their limits, place, labels and value texts."""
    e0 = images[names]
    m = machine(m4emu, e0)
    pages = hx_pages(m)
    for sid, name, choices, default in pc.SETTINGS:
        m.write(0x29f00000, bytes(0x28))
        m.u32(0x29f00000 + 4, sid)
        m.call(LIMITS, 0x29f00000)
        rec = struct.unpack('<10I', m.read(0x29f00000, 40))[2:]
        m.call(LONG_LABEL, sid, 0x29f02000, 27)
        label = m.read(0x29f02000, 27).rstrip(b'\0')
        if names == '':
            assert pages == [] and label == b''
            continue
        assert [x & 0xff for x in rec[0::2]] == [2, 2, 2, 2] and rec[1::2] == (default, 0, len(choices) - 1, default)
        assert label == name
        assert [text(m, sid, v) for v in range(len(choices))] == list(choices)
        assert text(m, sid, len(choices) + 2) == choices[default]    # past the range: the default, as the menu's table gives it
    if names:
        assert any(p[-2:] == [ID, THIS] for p in pages)      # the end of their page


def coloured(m4emu, e0, current, count, files, row=0, this_value=None, global_value=0):
    m = unit(m4emu, e0, global_value)
    if this_value is not None:
        setting(m, this_value, THIS)
    preset_files(m, files)
    return m, leds(m, current, count, PRESET_MODE, row)


def bank(current, count):
    """The bank's slots, in ring order."""
    first = current - current % count
    return list(range(first, first + count))


@pytest.mark.parametrize('names', CASES)
def test_this_preset_lights_the_current_ring_over_the_global_colour(m4emu, images, names):
    for this_value in range(1, 11):
        m, (colours, modes) = coloured(m4emu, images[names], 5, 4, {}, this_value=this_value, global_value=2)
        ring = lit(5)[0]
        assert colours[ring] == stomp.LEDS[this_value - 1] and modes[ring] == 1
    for this_value in (0, 11, 40):               # None, and past the range: Preset LED Color's
        m, (colours, _) = coloured(m4emu, images[names], 5, 4, {}, this_value=this_value, global_value=2)
        assert colours[lit(5)[0]] == stomp.LEDS[2]


@pytest.mark.parametrize('names', CASES)
def test_another_coloured_preset_dims_its_ring_read_from_its_own_file(m4emu, images, names):
    e0 = images[names]
    va, sym = module(e0)
    dims = struct.unpack('<10I', rd(e0, va + sym['pc_dims'], 40))
    for current, count, row in ((5, 4, 0), (10, 8, 0), (1, 4, 1)):
        slots = bank(current, count)
        files = {s: b'\x84' * 40 + colour_key(1 + (s * 3) % 10) for s in slots}
        m, (colours, modes) = coloured(m4emu, e0, current, count, files, row)
        ring, rings = lit(current, count, row == 1)
        assert sorted(m.opened) == sorted(s for s in slots if s != current), 'each other switch reads its own preset'
        assert m.closed[0] == count - 1
        for r, s in zip(rings, slots):
            if r != ring:
                assert colours[r] == dims[(s * 3) % 10] and modes[r] == 1


@pytest.mark.parametrize('tail', [b'', b'\x65\xc4\x05HXPC\x0b', b'\x65\xc4\x05HXPD\x03', b'\x66\xc4\x05HXPC\x03',
                                  b'\x65\xc4\x04HXPC\x03', b'\x65\xc4\x05HXPC\x00', b'XPC\x03'])
def test_a_preset_without_a_whole_colour_key_stays_off(m4emu, images, tail):
    files = {s: b'\x84' * 40 + tail for s in range(4, 8)}
    m, (colours, modes) = coloured(m4emu, images['preset_color'], 5, 4, files)
    ring, rings = lit(5)
    assert all(colours[r] == tc.RED_VALUE and modes[r] == 0 for r in rings if r != ring)


def test_a_preset_whose_file_does_not_open_stays_off_and_is_not_read(m4emu, images):
    m, (colours, modes) = coloured(m4emu, images['preset_color'], 5, 4, {4: b'\x84' * 40 + colour_key(3)})
    ring, rings = lit(5)
    assert modes == {r: 1 if r in (ring, rings[0]) else 0 for r in rings}
    assert m.closed[0] == 1, 'only the file that opened is closed'


class Keys:
    """The built image's preset-key engine and preset colour module in the emulator, the stock serializers, TOC write, PRESET,
    PRESET_FLAG, section read and set edit buffer's parser stubbed: what reaches the file is logged in written."""
    STREAM, SINK, WRITE_FN, TOC, BUFFER, DATA = 0x29f10000, 0x29f10100, 0x29f20000, 0x29f10200, 0x29f30000, 0x29f40000

    def __init__(self, m4emu, e0):
        self.m = m = unit(m4emu, e0, 0)
        self.at, self.sym = keys(e0)
        self.written, self.flag, self.section = [], 0, b''
        m.u32(self.STREAM, self.SINK)
        m.u32(self.STREAM + 4, self.WRITE_FN | 1)
        m.stub(self.WRITE_FN, lambda m: self.written.append(m.read(m.reg('r1'), m.reg('r2'))))
        for target in (pc.KEY_CALLS[0][1], pc.KEY_CALLS[1][1]):
            m.stub(target, lambda m: (self.written.append(b'<map>'), m.reg('r0', 7)))
        m.stub(pc.KEY_CALLS[2][1], lambda m: m.reg('r0', 3))
        m.stub(pc.PRESET, lambda m: m.reg('r0', 0x29f50000))
        m.stub(pc.PRESET_FLAG, lambda m: m.reg('r0', self.flag))
        m.stub(pc.KEY_CALLS[3][1], self._section)
        m.stub(pc.KEY_CALLS[4][1])

    def _section(self, m):
        assert (m.reg('r1'), m.reg('r3'), m.stack_args(1)[0]) == (10, self.BUFFER, 0x5000)
        m.write(self.BUFFER, self.section)
        m.reg('r0', len(self.section) or -0x2a)

    def save(self, serializer='pk_serialize'):
        self.written.clear()
        self.m.log.clear()
        assert self.m.call(self.at + self.sym[serializer], self.STREAM, self.TOC, 0x281f7060, 1) == 7
        assert self.m.call(self.at + self.sym['pk_toc'], self.STREAM, self.TOC) == 3
        return self.written

    def load(self, section):
        self.section = section
        self.m.u32(0x28f00000, 0x5000)
        return self.m.call(self.at + self.sym['pk_section'], 0x29f60000, 10, 0, self.BUFFER)

    def edit_buffer(self, data):
        self.m.write(self.DATA, data)
        self.m.log.clear()
        self.m.call(self.at + self.sym['pk_buffer'], 0x29f70000, self.DATA, len(data), 0)
        assert self.m.calls(pc.KEY_CALLS[4][1]) == [(0x29f70000, self.DATA, len(data), 0)], 'the parser gets the buffer as it was'


@pytest.mark.parametrize('names', CASES)
@pytest.mark.parametrize('serializer, target', [('pk_serialize', pc.KEY_CALLS[0][1]), ('pk_serialize_b', pc.KEY_CALLS[1][1])])
@pytest.mark.parametrize('flag', (0, 1))
def test_a_save_appends_this_presets_key_last_and_counts_it(m4emu, images, names, serializer, target, flag):
    k = Keys(m4emu, images[names])
    k.flag = flag
    count = (flag + 9) | 0x80
    assert k.save(serializer) == [b'<map>'], 'None: no key, the count as stock'
    for value in (1, 7, 10):
        setting(k.m, value, THIS)
        assert k.save(serializer) == [b'<map>', colour_key(value), bytes([count + 1])]
        assert k.m.calls(target)[0][:4] == (k.STREAM, k.TOC, 0x281f7060, 1), "the serializer's arguments, A's four"
        assert [c[1] for c in k.m.calls(pc.PRESET_FLAG)] == [pc.PRESET_FLAG_ARG]


@pytest.mark.parametrize('names', CASES)
def test_a_load_sets_this_preset_from_its_key_and_a_preset_change_switches_the_ring(m4emu, images, names):
    k = Keys(m4emu, images[names])
    setting(k.m, 4, ID)
    for section, want in ((b'\x0c\x90' + colour_key(6), 6), (b'\x0c\x90', 0), (colour_key(10), 10),
                          (b'\x0c\x90' + bytes([0x40, 0xc4, 1, 0]) + colour_key(2), 2), (b'', 0),
                          (b'\x0c\x90' + colour_key(11), 0), (b'\x0c\x90' + colour_key(3)[:-2], 0)):
        setting(k.m, 9, THIS)
        k.load(section)
        assert this(k.m) == (2, want)
        colours = leds(k.m, 5)[0]
        assert colours[lit(5)[0]] == stomp.LEDS[want - 1 if want else 4]


@pytest.mark.parametrize('names', CASES)
def test_a_saved_colour_loads_back(m4emu, images, names):
    k = Keys(m4emu, images[names])
    setting(k.m, 8, THIS)
    section = b''.join(k.save()[1:-1])
    setting(k.m, 0, THIS)
    k.load(b'\x0c\x90' + section)
    assert this(k.m) == (2, 8)


@pytest.mark.parametrize('names', CASES)
def test_hx_edit_set_edit_buffer_takes_the_key_or_keeps_this_preset(m4emu, images, names):
    k = Keys(m4emu, images[names])
    setting(k.m, 5, THIS)
    k.edit_buffer(b'\x0a\x81\x00\x01')                  # key 10 and its map, nothing of ours: keep
    assert this(k.m) == (2, 5)
    k.edit_buffer(b'\x0a\x81\x00\x01' + colour_key(9))
    assert this(k.m) == (2, 9)
    k.edit_buffer(b'\x0a\x81\x00\x01' + bytes([0x40, 0xc4, 1, 0]))   # another key of ours: a file without This Preset
    assert this(k.m) == (2, 0)
