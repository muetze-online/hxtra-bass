"""floor_overlay feature gr (tools/patch_floor_gr.py, src/m4/floor/floor_gr.s) on both Floor bases (stock HELIX_FLOOR_HXF, HX Unbound
HXTRA_FLOOR_BASE), alone, before Breathing Line and with every feature, built through floor_overlay's main.

The source: every block the Floor shares with the Stomp's src/m4/gr.s is in floor_gr.s once, as the Stomp has it now but for
patch_floor_gr.CHANGES.
The image: Entry 0, 4 and 5 change; the module behind segment 0, the two jumps and gr_covered's address in the Entry 2 copy,
the sleep's and the panel paint's calls and the Home view's paint on them, what was there called first; each compressor's three
knobs with the Floor's state word.
The M4, the built image's own Entry 0 in the emulator: the scan of the DSP model's 32 blocks with their IDs on both paths, the
subscriptions with the firmware's own subscribe and dispatcher on a block's list in RAM, gr_unlink on every place in a list, the
lights in the frame pixel by pixel at every Mtr Position, what was under a light coming back when it goes out, the lower blocks' costs
showing through Middle's, what the last bar leaves, a slot gone silent, Breathing Line still under
them at Middle only; Segment Size Small's 24 segments and Number, a 3-Band Comp's stack of three, and each compressor's number (Show
dB, Number) at its bars' end, as the settings' records in the store say.
Stubbed, so not covered: the text's drawing (the stub draws the font's own dots; its width is the firmware's), the event getter, the subscribe's look at the block's own events, the knob getter, the locks, the stock paints, the redraw request. Not covered: the real
events and their rate, the render task and the LCD on the unit, saving the knobs (muetze's test)."""
import re
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
from floor_images import VARS as BASES, home_paint, machine, needed, rgb555, target as bl_target, written  # noqa: E402
import floor_budget as bud  # noqa: E402
import floor_overlay as fo  # noqa: E402
import floor_setting_ids as ids  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import image_store  # noqa: E402
import m4asm  # noqa: E402
import patch_comp as pc  # noqa: E402
import patch_floor_bpm as bp  # noqa: E402
import patch_floor_breathing_line as bl  # noqa: E402
import patch_floor_exp_display as ep  # noqa: E402
import patch_floor_gate as fg  # noqa: E402
import patch_floor_gr as g  # noqa: E402
import patch_floor_iometer as io  # noqa: E402
import patch_floor_menu as mn  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import patch_floor_preset_color as fpc  # noqa: E402
from features import gr  # noqa: E402
from test_floor_bpm import GLYPHS, fonts, width  # noqa: E402

ALL = ','.join(fo.FEATURES)
CASES = ('gr', 'gr,breathing_line', ALL)
FB, W, H = 0x285a3f50, 800, 480
BACK = 0x1234
HOME_VIEW, TRACK, THUMB = 0x2818c21c, 0x281b8914, 0x281b8930
REDRAW, WLOCK, WUNLOCK, CLOCK = 0x2808a060, 0x2808ee38, 0x2808ee44, 0x28156d10
OBJ_LOCK, OBJ_UNLOCK, UNSUBSCRIBE, DISPATCH = 0x100891e8, 0x1008929c, 0x1000fc7c, 0x1000fcd4
FIND, EVENT_AT = 0x10010abc, 0x10010e38         # in the subscribe: a handle's event list by its index; (list, k, out): its k-th event
MODEL, NODE_TABLE, EVENT_TABLE = 0x29f10000, 0x29f18000, 0x29f19000      # the DSP model, its nodes' table and the owners' table
NODES, OBJS, RECTS = 0x29f1a000, 0x29f20000, 0x29f28000                  # block objects (0x80 each), their handles (0x40), rect nodes
DEVICE, VTABLE, NOTED = 0x29f2a000, 0x29f2a100, 0x29f2a200               # what a handle starts with: its device, told of a subscriber
BANDS = next(k for k, name in enumerate(pc.COMP_MODELS) if '3' in name or 'Multi' in name)      # the 3-Band Comp
COLOURS = (0x00ff00, 0x66ff00, 0xb3ff00, 0xffff00, 0xffd000, 0xffa500, 0xff7f00, 0xff5500, 0xff2a00, 0xff0000)
A_NC, A_NS, A_TAB, ENT, EVS, SLOT = 0, 4, 8, 32, 72, 0x78               # gr.s's abo
S_REC, S_SUB, S_VAL, S_AGE = 0x10, 0x50, 0x70, 0x74
BAR, NBAR = 32, 6
TEXT, TEXT_SIZE = 0x2808c760, 0x2808c4d0
FRAMES = 64                                                             # a repaint is asked for at most this often, in ticks (1 ms)
EQUATES = dict(A_NC=A_NC, A_NS=A_NS, A_TAB=A_TAB, EVS=EVS, SLOT=SLOT, S_REC=S_REC, S_SUB=S_SUB, S_VAL=S_VAL, S_AGE=S_AGE,
               NBAR=NBAR, BAR=BAR)


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


# ------------------------------------------------------------------ the source
def test_shared_blocks_are_the_stomps():
    assert g.drifted() == []
    assert set(g.CHANGES) < set(g.BLOCKS)


@pytest.mark.parametrize('name', list(g.BLOCKS))
def test_a_changed_block_is_named(name):
    """Gegenprobe: a change of the Stomp's block, or of the Floor's copy, is found."""
    stomp, floor = open(g.STOMP_SRC).read(), open(g.SRC).read()
    b = g.block(stomp, name)
    last = b.rstrip('\n').split('\n')[-1]
    assert g.drifted(text=stomp.replace(b, b.replace(last, last + ' @ x', 1), 1)) == [name]
    text = g.shared()[name]
    assert name in g.drifted(floor=floor.replace(text, text.replace(last, '', 1), 1))


def test_a_change_that_no_longer_matches_is_refused():
    stomp = open(g.STOMP_SRC).read()
    with pytest.raises(SystemExit, match='live'):
        g.shared(stomp.replace('    cmp r4, #16\n    bne lnext', '    cmp r4, #17\n    bne lnext'))


# ------------------------------------------------------------------ the image
class Image:
    def __init__(self, l6ia_bytes):
        self.l6ia = l6ia_bytes
        self.entries = [kp.get_entry_swapped(self.l6ia, i) for i in range(10)]
        self.e0, self.e3, self.e4 = self.entries[0], self.entries[4], self.entries[5]
        self.info = kp.parse_entry3_full(self.e3)

    def rd(self, va, n):
        at = fm.offset(self.e0, va, n)
        return bytes(self.e0[at:at + n])

    def words(self, va, n=1):
        return struct.unpack(f'<{n}I', self.rd(va, 4 * n))

    def module(self):
        """(address, code as assembled, symbols) of the module."""
        code, sym = g.module(self.e3)
        return (self.words(g.ENTRIES + 4)[0] & ~1) - sym['gr_tick'], code, sym


@pytest.fixture(scope='module', params=BASES)
def images(request, tmp_path_factory):
    """{features: Image} on a base, the base itself under ''; every feature but screen_mirror on Unbound's, which has its own"""
    base = needed(request.param)
    out = {'': Image(kp.load_l6ia_from_any(base)[0])}
    for names in CASES:
        built = [n for n in names.split(',') if request.param == 'stock' or n != 'screen_mirror']
        out[names] = Image(written(base, str(tmp_path_factory.mktemp('floor') / 'out.hxf'), ','.join(built)))
    out[''].base, out[''].all = request.param, built
    return out


@pytest.mark.firmware
def test_only_its_entries_change(images):
    a, b = images[''].entries, images['gr'].entries
    assert [k for k, (x, y) in enumerate(zip(a, b)) if x != y] == [0, 4, 5]     # not 9: no LoXtra category, its settings are in Displays


@pytest.mark.firmware
def test_needs(images):
    """floor_budget's numbers cover the built image's, and every feature together fits as built."""
    a, b, need = images[''].entries, images['gr'].entries, bud.NEEDS['gr']
    assert len(images['gr'].module()[1]) == need['m4']
    grown = [len(y) - len(x) for x, y in zip(a, b)]
    ids = mn.own(images['gr'].rd)              # the menu's table and texts come with the settings
    stock = mn.stock_pages(images[''].rd)
    menu = len(mn.data(ids, mn.pages(set(ids)), {cat: stock[cat] + own for cat, own in mn.behind(set(ids)).items()}, 0)[0])
    assert menu <= bud.NEEDS['menu']['m4']
    # Unbound's base has gaps the module goes into and moves its tables: its entries' lengths say nothing there
    assert images[''].base != 'stock' or grown[0] == need['m4'] + menu and grown[5] == need['db'] and need['meta'] - 400 < grown[4] <= need['meta'], grown
    names = images[''].all
    room = bud.free(images[''].l6ia, fo.BASES[images[''].base])
    assert not bud.check(room, names)
    meta = sum(bud.NEEDS.get(n, {}).get('meta', 0) for n in names) - bud.shared('meta', names)
    assert images[''].base != 'stock' or meta - 2_000 < len(images[ALL].e3) - len(images[''].e3) <= meta


@pytest.mark.firmware
@pytest.mark.parametrize('names', CASES)
def test_image(images, names):
    """Where the module is, what enters it and what it runs first."""
    img, stock = images[names], images['']
    va, code, sym = img.module()
    assert va % 4 == 0 and 0x10011870 <= va and va + len(code) <= 0x10020000
    at = sym['gr_else']
    if 'exp_display' in names:          # EXP Display's word: where its settings are
        side, (_, ep_sym) = sym['gr_exp'], ep.module()
        assert img.words(va + side) == (home_paint(img.e0) - 1 - ep_sym['exp_home'] + ep_sym['exp_data'] + ep.D_SIDE,)
        assert img.words(home_paint(img.e0) - 1 - ep_sym['exp_home'] + ep_sym['exp_gr_top']) == (va + sym['gr_top'],) and side == sym['gr_top'] + 4
        code = code[:side] + img.rd(va + side, 4) + code[side + 4:]
    if 'io_meter' in names:             # I/O Meters' word: where its setting is
        _, io_sym = io.module()
        home = home_paint(img.e0)
        if 'exp_display' in names:
            home = img.words(home - 1 - ep_sym['exp_home'] + ep_sym['exp_next_home'])[0]
        word = sym['gr_io']
        assert word == sym['gr_top'] - 4 and img.words(va + word) == (home - 1 - io_sym['io_home'] + io_sym['io_data'] + io.D_MODE,)
        code = code[:word] + img.rd(va + word, 4) + code[word + 4:]
    assert img.rd(va, at) == code[:at] and img.rd(va + at + 12, len(code) - at - 12) == code[at + 12:]
    assert img.rd(g.ENTRIES, 20) == fm.jump(va + sym['gr_tick']) + fm.jump(va + sym['gr_panel']) + struct.pack('<I', va + sym['gr_covered'])
    first = home_paint(img.e0)
    if 'exp_display' in names:          # EXP Display's paint runs the ones before it first
        _, ep_sym = ep.module()
        first = img.words(first - 1 - ep_sym['exp_home'] + ep_sym['exp_next_home'])[0]
    if 'io_meter' in names:             # I/O Meters' paint runs the ones before it first
        _, io_sym = io.module()
        first = img.words(first - 1 - io_sym['io_home'] + io_sym['io_next_home'])[0]
    if 'preset_color' in names:         # Preset LED Color's paint first, then ours
        _, pc_sym = m4asm.assemble_module(fpc.SRC)
        first = img.words(first - 1 - pc_sym['pc_paint'] + pc_sym['pc_else'])[0]
    assert first == (va + sym['gr_home']) | 1
    tick, panel, home = img.words(va + at, 3)
    assert all(x & 1 for x in (tick, panel, home))
    stock_home = stock.words(g.PAINT_LIT)[0]
    if names == ALL:                    # BPM's tick and paint, the meter's panel paint
        _, bp_sym = bp.module()
        assert home - bp_sym['bpm_paint'] == tick - bp_sym['bpm_tick'] and home != stock_home
    else:
        assert (tick, panel, home) == (g.SLEEP | 1, g.PANEL_PAINT | 1, stock_home) == struct.unpack_from('<3I', code, at)
    if 'breathing_line' in names:       # Breathing Line around it, reading its gr_covered
        bl_code, bl_sym = bl.module(va + sym['gr_covered'])
        bl_va = bl_target(img.e0, g.PAINT_SITE) - bl_sym['bl_paint']
        assert bl_target(img.e0, g.SLEEP_SITE) == bl_va + bl_sym['bl_tick']
        assert img.words(bl_va + bl_sym['bl_else_tick'], 2) == (g.ENTRIES | 1, (g.ENTRIES + 8) | 1)
        assert img.rd(bl_va, bl_sym['bl_else_tick']) == bl_code[:bl_sym['bl_else_tick']]
        assert bl_va >= g.ENTRIES + g.ENTRIES_LEN
    else:
        assert (bl_target(img.e0, g.SLEEP_SITE), bl_target(img.e0, g.PAINT_SITE)) == (g.ENTRIES, g.ENTRIES + 8)


@pytest.mark.firmware
def test_refuses_a_second_run_and_breathing_line_before_it(images):
    for names in ('gr', 'gr,breathing_line'):
        with pytest.raises(SystemExit):
            g.patch_code(images[names].e0, images[names].e3, log=lambda *_: None)


@pytest.mark.firmware
@pytest.mark.parametrize('names', ('gr', ALL))
@pytest.mark.parametrize('model', pc.COMP_MODELS)
def test_knobs(images, names, model):
    """Mtr Position, Direction, Size after the compressor's own, Size Off, with the Floor's state word; the module's table has the
    first one's index."""
    old, new = (kp.find_model(images[n].info, model) for n in ('', names))
    n = len(old['params'])
    assert [(p['slot'], p['displayName']) for p in new['params'][:n]] == [(p['slot'], p['displayName']) for p in old['params']]
    assert [p['displayName'] for p in new['params'][n:]] == ['Mtr Position', 'Mtr Direction', 'Mtr Size']
    assert [p['slot'] for p in new['params']] == list(range(1, n + 4))
    size = new['params'][-1]
    assert size['default'] == size['min'] == 0
    tags = [struct.unpack_from('<I', images[names].e3, new['words'][10] + 20 * k + 4)[0] for k in range(n, n + 3)]
    assert tags == [fg.STATE_TAG] * 3
    k = list(pc.COMP_MODELS).index(model)
    e3 = images[names].e3
    assert gr.comp_knobs(e3)[k] == n and gr.comp_names(e3) == gr.comp_names(images[''].e3)


# ------------------------------------------------------------------ the M4
class Unit:
    """The built Entry 0 in the emulator: a DSP model with blocks put in it, events as objects in RAM, the frame filled with BACK."""

    def __init__(self, m4emu, img, home=1):
        self.img, (self.va, _, self.sym) = img, img.module()
        m = self.m = machine(m4emu, img.e0)
        self.names = gr.comp_names(img.e3)
        self.events = gr.event_names(img.e3)
        self.knobs = {}                                 # a block's ID -> (Position, Direction, Size)
        self.has = {}                                   # a handle -> {event name: its event's number}
        self.builds = 0                                 # blocks built so far: an event's number is another one each time
        m.u32(g.FLOOR.dsp_ptr, MODEL)
        m.u32(MODEL + 0x5060, NODE_TABLE)
        m.u32(MODEL + 0x5068, EVENT_TABLE)
        for k in range(32):
            m.u32(MODEL + 0x54 * k + 0x14, 0xffffffff)
        m.u32(HOME_VIEW, home)
        for k, (w, colour, x, wide, tall) in enumerate(((TRACK, 0x630000, 0, 800, 1), (THUMB, 0xff0000, 200, 200, 2))):
            m.write(w, struct.pack('<5I2BxxI', colour, x, 350, wide, tall, 0, 1, RECTS + 0x28 * k))
        self.fill()
        for fn in (REDRAW, WLOCK, WUNLOCK, OBJ_LOCK, OBJ_UNLOCK, g.FLOOR.dsp_lock, g.FLOOR.dsp_unlock):
            m.stub(fn)
        for fn in img.words(self.va + self.sym['gr_else'], 3):
            m.stub(fn)
        m.stub(CLOCK, lambda m: m.reg('r0', 0))
        m.u32(DEVICE + 0x10, VTABLE)
        m.u32(VTABLE + 0x30, NOTED | 1)
        m.stub(NOTED)
        m.stub(FIND, lambda m: (m.u32(m.reg('r1') + 0x20, 1), m.reg('r0', 0)))
        m.stub(EVENT_AT, lambda m: (m.u32(m.reg('r2') + 0x10, m.u32(m.reg('r6') + 4)), m.reg('r0', 0)))   # the key's, in r6: found
        m.stub(g.CALLED['ctx'][0], lambda m: m.reg('r0', 0x29f30000))
        m.stub(g.CALLED['event'][0], self._event)
        m.stub(g.CALLED['knob_get'][0], self._knob)
        m.write(GLYPHS, fonts(img.entries[8]))
        m.stub(TEXT, self._text)

    def setting(self, sid, value):
        self.m.write(0x284e80ac + 40 * sid + 8, struct.pack('<2I', 2, value))

    def fill(self, **shown):
        """A stock paint of the whole screen: BACK, black where Middle's lights go but for the line; shown: {(x, y): colour} on it."""
        self.screen = [0 if 308 <= y < 355 and y not in (350, 351) else BACK for y in range(H) for _ in range(W)]
        for (x, y), c in shown.get('shown', {}).items():
            self.screen[W * y + x] = c
        self.m.write(FB, struct.pack(f'<{W * H}H', *self.screen))

    def stock(self, shown):
        """A stock paint of these pixels."""
        for (x, y), c in shown.items():
            self.screen[W * y + x] = c
            self.m.write(FB + 2 * (W * y + x), struct.pack('<H', c))

    def _text(self, m):
        """The firmware's text as its dots alone: (frame, text, size, x, y, font, colour, anchor, 1)."""
        y, font, colour, anchor, dots = struct.unpack('<5I', m.read(m.reg('sp'), 20))
        if self.others and colour != 0xfffff0:
            return
        text = m.read(m.reg('r1'), m.reg('r2'))
        assert (m.reg('r0'), font, colour, anchor, dots, text[-1]) == (FB, 0, 0xfffff0, 0, 1, 0)
        for dx, dy in dots_of(self.img, text.split(b'\0')[0].decode()):
            m.write(FB + 2 * (W * (y + dy) + m.reg('r3') + dx), struct.pack('<H', 0xfffe))

    def _event(self, m):
        assert m.reg('r0') == EVENT_TABLE
        number = self.has.get(m.reg('r1'), {}).get(m.reg('r2'))
        if number:
            m.u32(m.reg('r3') + 0x10, number)
            m.u32(m.reg('r3') + 0xc, 1)                 # its type: a float
        m.reg('r0', 0 if number else 0xffffffff)

    def _knob(self, m):
        knobs = self.knobs.get(m.reg('r1'))
        if knobs is None:
            m.reg('r0', 0xfffffffd)
            return
        req = m.reg('r2')
        k = m.u32(req + 4) - self.first[m.reg('r1')]
        assert 0 <= k < 3 and m.u32(req) == 0xfffffffe and m.u32(req + 8) == 0
        m.u32(req + 0x10, f2u(knobs[k] / (1 if k == 1 else 4)))
        m.reg('r0', 0)

    first = {}
    others = False                                      # whether another module draws texts too, left out here

    def block(self, record, comp, block_id, knobs=(0, 0, 4), events=(0,), kind=1):
        """The compressor pc.COMP_MODELS[comp] (None: some other block) in block record `record`."""
        m, node, handle = self.m, NODES + 0x80 * record, self.handle(record)
        m.u32(MODEL + 0x54 * record + 0x14, 0x20 + record)
        m.u32(NODE_TABLE + 0x24 + 4 * (0x20 + record), node)
        m.write(node, bytes(0x80))
        m.u8(node + 5, kind)
        m.u32(node + 0x34, handle)
        m.u32(node + 0x54, 1 if comp is None else self.names[comp])
        m.write(handle, struct.pack('<I', DEVICE) + bytes(0x3c))
        m.u32(handle + 0x24, 3)                         # up
        self.builds += 1
        self.has[handle] = {self.events[e]: 0x100 * self.builds + e for e in events}
        self.knobs[block_id] = knobs
        if comp is not None:
            self.first = {**self.first, block_id: gr.comp_knobs(self.img.e3)[comp]}

    def gone(self, record):
        self.m.u32(MODEL + 0x54 * record + 0x14, 0xffffffff)

    @staticmethod
    def handle(record):
        return OBJS + 0x40 * record

    def subs(self, handle):
        """The nodes on a block's list, from its head."""
        out, at = [], self.m.u32(handle + 0x18)
        while at:
            out.append(at)
            assert len(out) < 20, 'a loop in the list'
            at = self.m.u32(at + 0xc)
        return out

    def at(self, sym, k=0, value=None):
        return self.m.u32(self.va + self.sym[sym] + k, value)

    def ids(self):
        return [self.at('abo', A_TAB + ENT * k) for k in range(self.at('abo', A_NC))]

    def slot(self, k):
        return self.va + self.sym['abo'] + EVS + SLOT * k

    def reduction(self, *dbs):
        """The slots' events at -db, as their callback leaves them."""
        for k, db in enumerate(dbs):
            self.m.u32(self.slot(k) + S_VAL, f2u(-db))
            self.m.u32(self.slot(k) + S_AGE, 0)

    def tick(self, n=1):
        """n of the beat task's sleeps -> the repaints asked for."""
        k = len(self.m.calls(REDRAW))
        for _ in range(n):
            self.m.call(bl_target(self.img.e0, g.SLEEP_SITE) | 1, 1000)
        return [c[:2] for c in self.m.calls(REDRAW)[k:]]

    def panel(self):
        self.m.call(bl_target(self.img.e0, g.PAINT_SITE) | 1, FB, FB)

    def home(self):
        self.m.call(self.img.words(g.PAINT_LIT)[0], FB, 0x29f40000)

    def show(self, *dbs):
        """A paint (its sync subscribes), the events at -dbs, frames until no repaint is asked for, each answered by one."""
        self.panel()
        self.reduction(*dbs)
        for _ in range(20):
            if self.tick(FRAMES):
                self.reduction(*dbs)
                self.panel()
            else:
                return self.pixels()
            self.reduction(*dbs)
        raise AssertionError('repaints without an end')

    def pixels(self):
        """{(x, y): colour} of the frame's pixels that are not the stock's."""
        raw = struct.unpack(f'<{W * H}H', self.m.read(FB, 2 * W * H))
        return {(k % W, k // W): c for k, (c, was) in enumerate(zip(raw, self.screen)) if c != was}


LINE = {(x, y): 0 for y in (350, 351) for x in range(W)}


def off_the_line(got, *positions):
    """Without the line's rows when nothing is at Middle: black after Middle's last lights until the stock paint draws the line again."""
    return got if 0 in positions else {at: c for at, c in got.items() if at not in LINE}


def dots_of(img, text):
    """The dots of a text in 10_regular, from the image's own font: {(x, y)} from its top left."""
    out, x = set(), 0
    for c in text:
        w, h, item = struct.unpack_from('<3I', fonts(img.entries[8]), 4 + 12 * ord(c))
        at, n = image_store.item(img.entries[9], item)
        out |= {(x + k % w, k // w) for k, v in enumerate(struct.unpack_from(f'<{n // 2}H', img.entries[9], at)) if v}
        x += width(fonts(img.entries[8]), 0, c) + struct.unpack_from('<I', fonts(img.entries[8]))[0]
    return out


def lights(n, top, height, reverse=False):
    return {((730 - 72 * j if reverse else 2 + 72 * j) + x, top + y): rgb555(COLOURS[j])
            for j in range(n) for x in range(68) for y in range(height)}


def side(n, left, thick, reverse=False):
    return {(left + x, 68 + 24 * (9 - j if reverse else j) + y): rgb555(COLOURS[j])
            for j in range(n) for x in range(thick) for y in range(22)}


def edge(pos, n, offset, thick, reverse=False):
    """The lights at Mtr Position pos (1 Top, 2 Left, 3 Bottom, 4 Right), offset px from its edge."""
    if pos in (1, 3):
        return lights(n, offset if pos == 1 else H - offset - thick, thick, reverse)
    return side(n, offset if pos == 2 else W - offset - thick, thick, reverse)


# ---- Segment Size Small and Show dB
SEG, SHOW = (sid for sid, *_ in g.SETTINGS)
TYPE, SIZE = bl.SETTINGS[0][0], bl.SETTINGS[3][0]
LARGE, SMALL, NUMBER = range(3)


def segments(img, pos, n, at, thick, reverse=False):
    """n of Small's 24 segments, 1 dB first, evenly spaced; at: the bar's first row (Left, Right: column)."""
    _, code, sym = img.module()
    out = {}
    for j, c in enumerate(struct.unpack_from('<24H', code, sym['segcolours'])[:n]):
        colour = (c & 31) << 10 | (c >> 6 & 31) << 5 | c >> 11                  # the Stomp's table has blue on top
        if pos in (2, 4):
            a = 68 + 10 * (23 - j if reverse else j)
            out.update({(at + x, a + y): colour for x in range(thick) for y in range(8)})
        else:
            a = 772 - 30 * j if reverse else 2 + 30 * j
            out.update({(a + x, at + y): colour for x in range(26) for y in range(thick)})
    return out


def first(pos, thick):
    """The first row or column of a lone bar."""
    return {0: 348 if thick == 5 else 355 - thick, 1: 0, 2: 0, 3: H - thick, 4: W - thick}[pos]


def tenths(db):
    """What the module makes of a reduction, in tenths of a dB: through 1/256 octaves."""
    return int(int(db * 256 / 6.0206) * 60.206 / 256 + 0.5)


def whole(db):
    """... and in whole dB."""
    return int(int(db * 256 / 6.0206) * 6.0206 / 256 + 0.5)


def number(img, text, x, y, left):
    """A number's box and its dots at the box's left or right."""
    w = 74 if '.' in text else 59
    at = 2 if left else w - 2 - width(fonts(img.entries[8]), 0, text)
    out = {(x + dx, y + dy): 0x20 for dx in range(w) for dy in range(19)}
    dots = {(x + at + dx, y + dy): 0x7ffe if 342 <= y + dy < 350 else 0xfffe for dx, dy in dots_of(img, text)}
    assert dots.keys() <= out.keys()
    return {**out, **dots}


def meter(img, *comps, seg=LARGE, show=0, right=W, row=187, strip=False):
    """The pixels of the compressors' meters, (Position, Reverse, Size, a reduction for each of its events) each, at most two. right: the
    column behind Right's bars; row: the first one of Left's and Right's numbers; strip: I/O Meters shows, so Top's number is at the bars' end."""
    out, taken, spans = {}, {}, []
    if any(pos == 0 for pos, *_ in comps):
        out.update(LINE)
    for pos, reverse, size, *dbs in comps:
        thick = 5 * size if len(dbs) == 1 else (3, 5, 6, 7)[size - 1]
        gap, rows = 2 if pos else 1, []
        for db in dbs:
            off = taken.get(pos, 2 if pos == 0 and size == 1 and len(dbs) == 1 else 0)
            at = {0: 355 - off - thick, 1: off, 2: off, 3: H - off - thick, 4: right - off - thick}[pos]
            taken[pos] = off + thick + gap
            rows += [at, at + thick]
            if seg == SMALL:
                out.update(segments(img, pos, min(whole(db), 24), at, thick, reverse))
            elif seg == LARGE:
                n = sum(db >= x for x in (1, 2, 3, 4, 6, 8, 10, 14, 19, 25))
                out.update(side(n, at, thick, reverse) if pos in (2, 4) else lights(n, at, thick, reverse))
        spans.append((min(rows), max(rows)))
    if seg != NUMBER and not show:
        return out
    boxes = []
    for (pos, reverse, size, *dbs), (lo, hi) in zip(comps, spans):
        t = tenths(max(dbs))
        text = f'{"-" if t else ""}{t // 10}.{t % 10}dB' if seg == NUMBER else f'{"-" if whole(max(dbs)) else ""}{whole(max(dbs))}dB'
        w = 74 if seg == NUMBER else 59
        if pos in (2, 4):                       # beside every bar there, Number at the edge
            lo, hi = (f(s[k] for s, c in zip(spans, comps) if c[0] == pos) for k, f in ((0, min), (1, max)))
            if seg == NUMBER:
                lo, hi = right, 0
            boxes.append([text, hi + 1 if pos == 2 else lo - 1 - w, row + 9, pos == 2])
        elif pos == 1 and not strip:
            boxes.append([text, 799 - w, max(49, hi), False])
        else:
            last = 336 if pos == 0 else 461
            boxes.append([text, 1 if reverse else 799 - w, min(max((lo + hi - 1) // 2 - 9, 0), last), bool(reverse)])
    if len(boxes) == 2 and comps[0][0] == comps[1][0]:
        pos, a, b = comps[0][0], *boxes
        if pos in (2, 4):
            a[2], b[2] = row, row + 19
        elif pos == 1 and not strip:
            a[1], a[2] = b[1] - w - 1, b[2]                 # the second one's bars are the lower ones
        elif comps[0][1] == comps[1][1]:
            up, down = (a, b) if pos == 1 else (b, a)
            shared = up[2] + 19 - down[2]
            if shared > 0:
                up[2] = min(max(up[2] - shared // 2, 0), last - 19)
                down[2] = up[2] + 19
    for box in boxes:
        out.update(number(img, *box))
    return out


@pytest.mark.firmware
@pytest.mark.parametrize('names', ('gr', ALL))
@pytest.mark.parametrize('pos', range(5))
def test_small(m4emu, images, names, pos):
    """Segment Size Small at every Position and Direction: a segment a dB, rounded, up to 24, up and down."""
    line = LINE if pos == 0 else {}
    for reverse in (0, 1):
        u = Unit(m4emu, images[names])
        u.setting(SEG, 1)
        u.block(3, 0, 4, knobs=(pos, reverse, 2 + reverse))
        thick = 10 + 5 * reverse
        for db, n in ((7.0, 7), (0.4, 0), (0.6, 1), (30.0, 24), (12.6, 13), (0.0, 0)):
            assert u.show(db) == {**line, **segments(u.img, pos, n, first(pos, thick), thick, reverse)}, (reverse, db)
    assert len(segments(u.img, pos, 24, first(pos, 15), 15)) == 24 * 15 * (8 if pos in (2, 4) else 26), 'none on another'


@pytest.mark.firmware
@pytest.mark.parametrize('seg', (LARGE, SMALL, NUMBER))
@pytest.mark.parametrize('pos', range(5))
def test_number(m4emu, images, pos, seg):
    """Show dB and Number at every Position, Direction and Mtr Size: the reduction at the bar's end, over no light of its own; what was
    under it comes back when it changes, moves and goes. Number draws no light and takes the line at Middle."""
    u = Unit(m4emu, images['gr'])
    under = {at: 0x0421 * (1 + (at[0] * 7 + at[1]) % 30) for p in range(1, 5) for rev in (0, 1) for size in (1, 2, 3, 4)
             for at in meter(u.img, (p, rev, size, 12.3), seg=NUMBER)}
    u.fill(shown=under)
    u.setting(SEG, seg)
    u.setting(SHOW, seg != NUMBER)
    u.block(3, 0, 4)
    for reverse in (0, 1):
        for size in (1, 2, 3, 4):
            u.knobs[4] = (pos, reverse, size)
            for db in (12.3, 0.0, 28.4, 8.0) if size == 2 else (8.0,):
                want = meter(u.img, (pos, reverse, size, db), seg=seg, show=1)
                bar = meter(u.img, (pos, reverse, size, db), seg=seg) if seg != NUMBER else {}
                assert all(0 <= x < W and 0 <= y < H for x, y in want) and all(want[at] == c for at, c in bar.items() if at not in LINE)
                assert u.show(db) == want, (reverse, size, db)
    if seg != NUMBER:
        u.setting(SHOW, 0)
        assert u.show(8.0) == meter(u.img, (pos, 1, 4, 8.0), seg=seg)
        u.setting(SHOW, 1)
        u.show(8.0)
    u.knobs[4] = (pos, 0, 0)
    assert {at: c for at, c in u.show(8.0).items() if at not in LINE} == {}


@pytest.mark.firmware
def test_number_texts(m4emu, images):
    """Tenths with Number, whole dB with Show dB, no sign at 0, one digit below 10 dB; the shared code ends at 35.3 dB, as on
    the Stomp."""
    for seg, want in ((NUMBER, ('0.0dB', '-0.5dB', '-18.1dB', '-35.3dB')), (LARGE, ('0dB', '-1dB', '-18dB', '-35dB'))):
        u, got = Unit(m4emu, images['gr']), []
        u.m.stub(TEXT, lambda m: got.append(m.read(m.reg('r1'), 8).split(b'\0')[0].decode()))
        u.setting(SEG, seg)
        u.setting(SHOW, 1)
        u.block(3, 0, 4, knobs=(3, 0, 2))
        for db, text in zip((0.0, 0.52, 18.12, 40.03), want):
            u.show(db)
            assert got[-1] == text


@pytest.mark.firmware
@pytest.mark.parametrize('names', ('gr', ALL))
@pytest.mark.parametrize('seg', (LARGE, SMALL, NUMBER))
@pytest.mark.parametrize('pos', range(5))
def test_three_bands(m4emu, images, names, pos, seg):
    """A 3-Band Comp alone and beside another compressor or another 3-Band Comp, at the same Position and at others, at every Mtr
    Size: a stack of three bars of 3, 5, 6 or 7 px, and one number, its largest band's."""
    u = Unit(m4emu, images[names])
    u.setting(SEG, seg)
    bands = (1.5, 12.3, 3.5)
    u.block(3, BANDS, 4, events=(1, 2, 3))

    def check(*comps):
        for (p, rev, size, *_), at in zip(comps, (4, 22)):
            u.knobs[at] = (p, rev, size)
        dbs = [db for c in comps for db in c[3:]]
        for show in (0, 1):
            u.setting(SHOW, show)
            got = off_the_line(u.show(*dbs), *(c[0] for c in comps))
            assert got == meter(u.img, *comps, seg=seg, show=show), (comps, show)
    for size in (1, 2, 3, 4):
        for rev in (0, 1):
            check((pos, rev, size, *bands))
    for comp, dbs in ((0, (7.0,)), (BANDS, (4.5, 2.5, 20.3))):
        u.block(17, comp, 22, events=(0,) if comp == 0 else (1, 2, 3))
        for size in (1, 2, 3, 4):
            check((pos, 0, size, *bands), (pos, 0, size, *dbs))
        check((pos, 1, 2, *bands), (pos, 1, 4, *dbs))
        check((pos, 0, 4, *bands), ((pos + 2) % 5, 0, 3, *dbs))
    u.block(3, 0, 4)                                                    # a single one first, a stack after it
    check((pos, 0, 4, 7.0), (pos, 0, 4, *dbs))


@pytest.mark.firmware
def test_two_numbers(m4emu, images):
    """Two compressors with Number: at one Position the two move apart half each, at Left and Right the first is above the second; they never touch
    and stay on the screen and above the stock meter's scale."""
    u = Unit(m4emu, images['gr'])
    u.setting(SEG, NUMBER)
    u.block(3, 0, 4)
    u.block(17, 2, 22)
    for a in range(5):
        for b in range(5):
            for size in (1, 2, 4):
                comps = (a, 0, size, 5.5), (b, 0, 5 - size, 26.1)
                u.knobs.update({at: c[:3] for at, c in zip((4, 22), comps)})
                want = meter(u.img, *comps, seg=NUMBER)
                boxes = {at for at in want if at not in LINE or want[at]}
                assert len(boxes) == 2 * 74 * 19 and all(y < 355 for _, y in boxes if a == b == 0)
                assert off_the_line(u.show(5.5, 26.1), a, b) == want, comps


ICON = {(x, y) for x in range(742, 798) for y in range(10, 48)}         # the title bar's snapshot icon with its number
PRESET = {(x, y) for x in range(80) for y in range(48)}                 # ... and its preset number


@pytest.mark.firmware
@pytest.mark.parametrize('seg', (LARGE, SMALL, NUMBER))
def test_top_numbers_leave_the_title_bar(m4emu, images, seg):
    """At Top the numbers of one compressor or two, single or 3-Band, lie at the right under the snapshot icon in every Direction and Size: over
    no icon, no preset number, no light at Top and none at Right, and at most 5 rows into a split path 1's blocks (from row 66), its last column."""
    u = Unit(m4emu, images['gr'])
    u.setting(SEG, seg)
    u.setting(SHOW, 1)
    w = 74 if seg == NUMBER else 59
    for bands in ((0, 0), (0, BANDS), (BANDS, 0), (BANDS, BANDS)):
        dbs = [(26.0,) if k == 0 else (1.5, 26.0, 3.5) for k in bands]
        for at, block, k in zip((3, 17), (4, 22), bands):
            u.block(at, k, block, events=(0,) if k == 0 else (1, 2, 3))
        for size in (1, 2, 3, 4):
            for ra, rb, second in ((0, 0, 1), (0, 1, 1), (1, 0, 1), (1, 1, 1), (0, 0, 0), (1, 0, 0)):
                u.knobs.update({4: (1, ra, size), 22: (1, rb, size * second)})
                comps = [(1, ra, size, *dbs[0]), (1, rb, size, *dbs[1])][:1 + second]
                got = u.show(*dbs[0], *(dbs[1] if second else (0.0,) * len(dbs[1])))
                assert got == meter(u.img, *comps, seg=seg, show=1), comps
                bars = meter(u.img, *comps, seg=seg) if seg != NUMBER else {}
                boxes = got.keys() - bars.keys()
                assert len(boxes) == len(comps) * w * 19 and not boxes & (ICON | PRESET)
                low = 52 if bands == (BANDS, BANDS) and size == 4 and second else 49
                assert {y for _, y in boxes} == set(range(low, low + 19))
                assert max(x for x, _ in boxes) == 798 and min(x for x, _ in boxes) == 799 - w - (w + 1) * second
                assert low == 52 or not boxes & meter(u.img, (4, 0, 4, 26.0)).keys()


@pytest.mark.firmware
def test_top_numbers_beside_the_io_meters(m4emu, images):
    """While I/O Meters shows its strip (rows 54 to 63) Top's numbers are at their bars' end; Off again, or on, the Home view's next paint moves
    them, over no strip, and leaves nothing. Without the feature gr_io is zero."""
    base, _, sym = images['gr'].module()
    assert images['gr'].words(base + sym['gr_io']) == (0,)
    u = Unit(m4emu, images[ALL])
    for fn in (0x28125f98, 0x281043b4):                                     # I/O Meters': no DSP context, a preset
        u.m.stub(fn, lambda m: m.reg('r0', 0))
    word = u.at('gr_io')
    assert word
    u.setting(SHOW, 1)
    u.block(3, 0, 4, knobs=(1, 0, 2))
    u.block(17, BANDS, 22, events=(1, 2, 3), knobs=(1, 0, 3))
    dbs = 7.0, 12.3, 3.5, 1.5
    comps = (1, 0, 2, 7.0), (1, 0, 3, 12.3, 3.5, 1.5)
    _, cid, bit, bits = ids.field('io_meter.show')
    value = ids.STORE + ids.RECORD * cid + ids.VALUE
    for k in range(2):
        assert u.show(*dbs) == meter(u.img, *comps, show=1)
        u.m.u32(value, 1 << bit)
        u.home()
        assert u.m.u32(word) == 1
        got, strip = u.pixels(), {(x, y) for x in range(168, 796) for y in range(54, 64)}
        want = meter(u.img, *comps, show=1, strip=True)
        assert not want.keys() & strip and (k or strip <= got.keys())
        assert {at: c for at, c in got.items() if at not in strip} == want
        u.stock({at: 0 for at in strip})                                    # black is what the strip leaves, as the Floor's rows are
        u.m.u32(value, 0)
        u.home()
        assert u.m.u32(word) == 0
        assert u.pixels() == meter(u.img, *comps, show=1)


@pytest.mark.firmware
def test_opposite_directions(m4emu, images):
    """Two at one Position growing toward each other: each one's number at its own end, but at Left and Right as ever. Over the other one's lights the number wins,
    and they are there again when it goes."""
    u = Unit(m4emu, images['gr'])
    u.block(3, 0, 4)
    u.block(17, 2, 22)
    for pos in range(5):
        u.knobs.update({4: (pos, 0, 2), 22: (pos, 1, 3)})
        for show in (1, 0):
            u.setting(SHOW, show)
            got = off_the_line(u.show(26.0, 26.0), pos)
            assert got == meter(u.img, (pos, 0, 2, 26.0), (pos, 1, 3, 26.0), show=show), (pos, show)


INPUTS, ONE_PATH, THE_PATH = HOME_VIEW + 0x9e4, 0x28091eac, 0x28091e88
LAYOUTS = {                                     # the rows' middles: path 1's, path 2's; the single path shown or None; the numbers' first row
    'plain': ((126,), (270,), None, 189),
    'path 1 split': ((90, 162), (270,), None, 207),
    'path 2 split': ((126,), (234, 306), None, 171),
    'both split': ((90, 162), (234, 306), None, 179),
    'path 1 alone': ((198,), (), 0, 134),
    'path 2 alone, split': ((), (162, 234), 1, 98),
}


@pytest.mark.firmware
@pytest.mark.parametrize('pos', (2, 4))
@pytest.mark.parametrize('name', LAYOUTS)
def test_side_numbers_between_the_paths(m4emu, images, pos, name):
    """Left's and Right's numbers, two or one, lie clear of every block's icon and cost, but for both paths split; with Number clear of
    all of the blocks' columns then too. They move with the layout and leave nothing."""
    *paths, single, row = LAYOUTS[name]
    u = Unit(m4emu, images['gr'])
    u.block(3, BANDS, 4, events=(1, 2, 3), knobs=(pos, 0, 2))
    u.block(17, 0, 22, knobs=(pos, 1, 4))
    dbs = 1.5, 12.3, 3.5, 7.0
    u.setting(SHOW, 1)
    shown = [0, 0]                              # both paths first, then the layout
    u.m.stub(ONE_PATH, lambda m: m.reg('r0', shown[0]))         # before they first run: the emulator keeps code it has run
    u.m.stub(THE_PATH, lambda m: m.reg('r0', shown[1]))
    u.show(*dbs)
    shown[:] = int(single is not None), single or 0
    for p, rows in enumerate(paths):
        u.m.u32(INPUTS + 0x98 * p + 0x10, rows[0] if rows else 126)
    blocks = {(x, y) for rows in paths for mid in rows for k in range(8) for x in range(79 + 85 * k, 127 + 85 * k) for y in range(mid - 24, mid + 44)}
    for seg in (LARGE, NUMBER):
        u.setting(SEG, seg)
        for size in (4, 0):
            u.knobs[22] = (pos, 1, size)
            comps = [(pos, 0, 2, *dbs[:3])] + [(pos, 1, 4, dbs[3])] * bool(size)
            got = u.show(*dbs)
            assert got == meter(u.img, *comps, seg=seg, show=1, row=row), (seg, size)
            boxes = got.keys() - meter(u.img, *comps, seg=seg).keys() if seg != NUMBER else got.keys()
            assert len(boxes) == len(comps) * 19 * (74 if seg == NUMBER else 59)
            assert name == 'both split' and seg != NUMBER or not boxes & blocks


@pytest.mark.firmware
def test_right_beside_the_exp_display(m4emu, images):
    """While EXP Display shows a pedal, Right's bars and numbers end at column 751, left of its texts and bars, and the outputs show; both
    settings Off, or no EXP Display in the firmware, and they are at the edge. Moving leaves nothing behind."""
    assert images['gr'].words(images['gr'].module()[0] + images['gr'].module()[2]['gr_exp']) == (0,)
    u = Unit(m4emu, images[ALL])
    u.others = True                                             # EXP Display's texts, which test_floor_exp_display.py looks at
    u.block(3, BANDS, 4, events=(1, 2, 3), knobs=(4, 0, 4))
    u.block(17, 0, 22, knobs=(4, 0, 4))
    comps, dbs = ((4, 0, 4, 20.0, 12.3, 3.5), (4, 0, 4, 26.0)), (20.0, 12.3, 3.5, 26.0)
    u.setting(SHOW, 1)
    side = u.at('gr_exp')
    assert side
    for seg in (LARGE, SMALL, NUMBER):
        u.setting(SEG, seg)
        for upper, lower in ((0, 0), (1, 0), (0, 3), (1, 2), (0, 0)):
            u.m.u32(side, upper), u.m.u32(side + 4, lower)      # as exp_home leaves them before the paints behind it
            got = u.show(*dbs)
            right = 752 if upper or lower else W
            assert got == meter(u.img, *comps, seg=seg, show=1, right=right), (seg, upper, lower)
            assert max(x for x, _ in got) < right
    u.setting(57, 1 << 22 | 2 << 25)                            # Home EXP Upper and Lower: EXP 1, EXP 2
    u.home()
    assert [u.m.u32(side + k) for k in (0, 4)] == [1, 2]


@pytest.mark.firmware
def test_the_row_the_exp_display_keeps_clear_of(m4emu, images):
    """gr_top: the first row of the bars at Middle in Reverse, the same with and without a reduction; 0 for any other bar."""
    for a, b, want in (((0, 1, 4), (0, 1, 4), 314), ((0, 1, 4), None, 335), ((0, 0, 4), (0, 0, 4), 0), ((0, 0, 4), (0, 1, 4), 314),
                       ((0, 1, 4), (0, 0, 4), 335), ((1, 1, 4), (3, 1, 4), 0), ((2, 1, 4), (4, 1, 4), 0), ((0, 1, 0), (0, 1, 0), 0)):
        u = Unit(m4emu, images['gr'])
        u.block(3, 0, 4, knobs=a)
        if b:
            u.block(17, 0, 22, knobs=b)
        for db in (0.0, 26.0, 0.0):
            got = u.show(*[db] * (2 if b else 1))
            assert u.at('gr_top') == want, (a, b, db)
            if db and want and a[1] == (b or a)[1]:
                assert min(y for _, y in got) == want
    u = Unit(m4emu, images['gr'])                                           # two 3-Band Comps at XL
    u.block(3, BANDS, 4, events=(1, 2, 3), knobs=(0, 1, 4))
    u.block(17, BANDS, 22, events=(1, 2, 3), knobs=(0, 1, 4))
    for db in (0.0, 26.0):
        u.show(*[db] * 6)
        assert u.at('gr_top') == 308


@pytest.mark.firmware
def test_middle_stays_below_the_exp_displays_bars(m4emu, images):
    """Two 3-Band Comps at XL, the highest there is, with their numbers: nothing in the rows of the EXP display's lower bar."""
    equ = {k: int(v) for k, v in re.findall(r'^\.equ (\w+), (\d+)', open(ep.SRC).read(), re.M)}
    end = equ['BAR_Y'] + equ['BAR_STEP'] + equ['BAR_H']
    assert end <= equ['METER_TOP']
    top = set()
    for ways in ((0, 0), (0, 1), (1, 0), (1, 1)):
        for show in (0, 1):
            u = Unit(m4emu, images['gr'])
            u.setting(SHOW, show)
            for (record, at), way in zip(((3, 4), (17, 22)), ways):
                u.block(record, BANDS, at, events=(1, 2, 3), knobs=(0, way, 4))
            for seg in (LARGE, SMALL, NUMBER):
                u.setting(SEG, seg)
                top.add(min(y for _, y in u.show(*[26.0] * 6)))
    assert min(top) == equ['METER_TOP']


@pytest.mark.firmware
def test_settings_change_takes_the_old_drawing_off(m4emu, images):
    u = Unit(m4emu, images['gr'])
    u.block(3, 0, 4, knobs=(3, 0, 4))
    for seg, show in ((1, 1), (2, 1), (0, 1), (2, 0), (1, 0), (0, 0), (3, 2), (7, 9)):          # past the limits: the defaults
        u.setting(SEG, seg)
        u.setting(SHOW, show)
        assert u.show(9.0) == meter(u.img, (3, 0, 4, 9.0), seg=seg if seg < 3 else 0, show=show == 1), (seg, show)


@pytest.mark.firmware
def test_equates(images):
    """The offsets this file uses are the module's."""
    meta = images['gr'].e3
    src = g.head(meta) + open(g.SRC).read() + ''.join(f'\nq_{n}: .word {n}' for n in EQUATES)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / 't.s').write_text(src)
        code, sym = m4asm.assemble_module(str(Path(d) / 't.s'))
    assert {n: struct.unpack_from('<I', code, sym[f'q_{n}'])[0] for n in EQUATES} == EQUATES


@pytest.mark.firmware
def test_scan_ids(m4emu, images):
    """Each of the 32 records by the ID the UI knows it by: 1..8, 11..18 on path 1, 21..28, 31..38 on path 2."""
    u = Unit(m4emu, images['gr'])
    want = [*range(1, 9), *range(11, 19), *range(21, 29), *range(31, 39)]
    for record, block_id in enumerate(want):
        u.block(record, record % 14, block_id)
        u.panel()
        assert u.ids() == [block_id]
        assert u.at('abo', A_TAB + 24) == 0x6B000004, 'its knobs, by that ID'
        u.gone(record)
    u.panel()
    assert u.ids() == []


@pytest.mark.firmware
def test_scan_takes_two_compressors_only(m4emu, images):
    u = Unit(m4emu, images['gr'])
    u.block(0, None, 1)                                                 # not a compressor
    u.block(1, 0, 2, kind=2)                                            # not a block object
    for record, block_id in ((3, 4), (12, 15), (17, 22), (31, 38)):
        u.block(record, 0, block_id)
    u.panel()
    assert u.ids() == [4, 15]
    assert [len(u.subs(u.handle(r))) for r in (0, 1, 3, 12, 17, 31)] == [0, 0, 1, 1, 0, 0]
    assert len(u.m.calls(g.FLOOR.dsp_lock)) == len(u.m.calls(g.FLOOR.dsp_unlock)) > 0
    assert len(u.m.calls(OBJ_LOCK)) == len(u.m.calls(OBJ_UNLOCK))


@pytest.mark.firmware
def test_subscribes_once_and_again_when_the_block_is_rebuilt(m4emu, images):
    u = Unit(m4emu, images['gr'])
    u.block(3, 0, 4)
    u.panel()
    first = u.subs(u.handle(3))
    assert first == [u.slot(0) + S_SUB] and u.m.u32(first[0] + 4) == (u.va + u.sym['event']) | 1
    for _ in range(3):
        u.panel()
        u.home()
    assert u.subs(u.handle(3)) == first
    u.block(3, 0, 4)                                                    # the same block from a preset load: a new record, an empty list
    assert u.subs(u.handle(3)) == []
    u.panel()
    assert u.subs(u.handle(3)) == first
    u.block(17, 5, 22)
    u.panel()
    assert [len(u.subs(u.handle(r))) for r in (3, 17)] == [1, 1] and u.ids() == [4, 22]
    u.gone(3)
    u.panel()
    assert len(u.subs(u.handle(17))) == 1 and u.ids() == [22]


@pytest.mark.firmware
def test_the_firmwares_dispatcher_reaches_ours_and_the_stock_meters(m4emu, images):
    """The stock panel's meter subscribes behind ours to the same event; the stock dispatcher puts the value into each one's key and
    calls both; an event of another number reaches neither. When ours goes, the other one stays: the stock unsubscribe would drop
    it (Gegenprobe)."""
    got = {}
    for how in ('ours', 'stock'):
        u = Unit(m4emu, images['gr'])
        u.block(3, 0, 4)
        key, node, cb, value = 0x29f41000, 0x29f41100, 0x29f42000, 0x29f43000
        u.panel()
        u.m.stub(cb)
        number, = u.has[u.handle(3)].values()
        u.m.write(key, struct.pack('<4I', u.handle(3), number, 1, 0))
        u.m.u32(0x28f00000, 0x77)                                       # the context, on the stack
        u.m.call(g.CALLED['subscribe'][0], 0, node, key, cb | 1)
        assert u.subs(u.handle(3)) == [u.slot(0) + S_SUB, node] and len(u.m.calls(NOTED)) == 2
        u.m.u32(value, f2u(-7.5))
        u.at('abo', EVS + S_AGE, 99)
        u.m.call(DISPATCH, u.handle(3), number + 1, value, 4)
        assert u.m.calls(cb) == [] and u.at('abo', EVS + S_AGE) == 99
        u.m.call(DISPATCH, u.handle(3), number, value, 4)
        assert [c[:2] for c in u.m.calls(cb)] == [(key, 0x77)] and u.m.u32(key + 0xc) == f2u(-7.5)
        assert u.at('abo', EVS + S_VAL) == f2u(-7.5) and u.at('abo', EVS + S_AGE) == 0
        if how == 'ours':
            u.m.call(u.va + u.sym['gr_unlink'], 0, u.slot(0) + S_SUB)
        else:
            u.m.call(UNSUBSCRIBE, u.slot(0) + S_SUB)
        got[how] = u.subs(u.handle(3))
    assert got == {'ours': [node], 'stock': []}


@pytest.mark.firmware
@pytest.mark.parametrize('chain,gone,left', (
    ('a', 'a', ''), ('xa', 'a', 'x'), ('ax', 'a', 'x'), ('axb', 'a', 'xb'), ('axb', 'b', 'ax'), ('axb', 'x', 'ab'),
    ('xb', 'a', 'xb'), ('', 'a', '')))
def test_unlink(m4emu, images, chain, gone, left):
    """Our node off the list wherever it is, its own next kept for a dispatcher that is at it; one that is not on it: nothing."""
    u = Unit(m4emu, images['gr'])
    rec, obj = 0x29f41000, OBJS
    node = {c: 0x29f41100 + 0x40 * k for k, c in enumerate('abx')}
    u.m.u32(rec, obj)
    u.m.write(obj, struct.pack('<I', 0x4242) + bytes(0x3c))
    for c in node:
        u.m.write(node[c], struct.pack('<4I', rec, 0, 0, 0))
    ends = [obj + 0x18] + [node[c] + 0xc for c in chain]
    for at, c in zip(ends, chain):
        u.m.u32(at, node[c])
    own_next = u.m.u32(node[gone] + 0xc)
    u.m.call(u.va + u.sym['gr_unlink'], 0, node[gone])
    assert u.subs(obj) == [node[c] for c in left] and u.m.u32(node[gone] + 0xc) == own_next
    assert [c[0] for c in u.m.calls(OBJ_LOCK)] == [c[0] for c in u.m.calls(OBJ_UNLOCK)] == [0x4242]


@pytest.mark.firmware
def test_unlink_without_an_event(m4emu, images):
    u = Unit(m4emu, images['gr'])
    for rec in (0, 0x29f41000):                                         # no record; a record without an object
        u.m.write(0x29f41100, struct.pack('<4I', rec, 0, 0, 0))
        u.m.call(u.va + u.sym['gr_unlink'], 0, 0x29f41100)
    assert u.m.calls(OBJ_LOCK) == []


@pytest.mark.firmware
def test_no_meter(m4emu, images):
    """No compressor, its Mtr Size Off, or no DSP model: the stock paints alone, no repaints, nothing drawn."""
    u = Unit(m4emu, images['gr'])
    assert u.show() == {} and u.at('data', 20) == 0
    u.block(3, 0, 4, knobs=(0, 0, 0))
    assert u.show(12.0) == {} and u.at('data', 20) == 0
    u.m.u32(g.FLOOR.dsp_ptr, 0)
    assert u.show() == {}
    panel, home = u.img.words(u.va + u.sym['gr_else'] + 4, 2)
    u.m.log.clear()
    u.panel()
    u.home()
    assert [c[:2] for c in u.m.calls(panel)] == [(FB, FB)] and [c[:2] for c in u.m.calls(home)] == [(FB, 0x29f40000)]
    assert u.m.calls(WLOCK) == []


@pytest.mark.firmware
@pytest.mark.parametrize('names', CASES)
@pytest.mark.parametrize('size,top,height', ((1, 348, 5), (2, 345, 10), (3, 340, 15), (4, 335, 20)))
def test_one_bar(m4emu, images, names, size, top, height):
    """Mtr Size S to XL, Normal and Reverse: the lights of 5 dB (1 2 3 4) on the line's place, the line black between them."""
    for reverse in (0, 1):
        u = Unit(m4emu, images[names])
        u.block(3, 0, 4, knobs=(0, reverse, size))
        assert u.show(5.0) == {**LINE, **lights(4, top, height, reverse)}
        assert u.at('data', 20) == 1


@pytest.mark.firmware
def test_lights_by_the_reduction(m4emu, images):
    """1 2 3 4 6 8 10 14 19 25 dB, up and down: each repaint leaves the lit ones and black where one went out."""
    u = Unit(m4emu, images['gr'])
    u.block(3, 0, 4, knobs=(0, 0, 4))
    for db, n in ((0.5, 0), (1.2, 1), (7.0, 5), (26.0, 10), (14.5, 8), (3.5, 3), (0.0, 0)):
        assert u.show(db) == {**LINE, **lights(n, 335, 20)}, db


@pytest.mark.firmware
def test_two_compressors(m4emu, images):
    """One on each path: two bars, 1 px apart, the first on the line; their order is the records'."""
    u = Unit(m4emu, images['gr'])
    u.block(3, 0, 4, knobs=(0, 0, 2))
    u.block(17, 2, 22, knobs=(0, 1, 3))
    assert u.show(5.0, 26.0) == {**LINE, **lights(4, 345, 10), **lights(10, 329, 15, True)}
    u = Unit(m4emu, images['gr'])                                       # the first one's S: centred on the line
    u.block(3, 0, 4, knobs=(0, 0, 1))
    u.block(17, 2, 22, knobs=(0, 1, 3))
    assert u.show(5.0, 26.0) == {**LINE, **lights(4, 348, 5), **lights(10, 332, 15, True)}


@pytest.mark.firmware
@pytest.mark.parametrize('names', ('gr', ALL))
@pytest.mark.parametrize('pos', (1, 2, 3, 4))
def test_edges(m4emu, images, names, pos):
    """Top, Left, Bottom, Right at every Mtr Size, Normal and Reverse: the lights at the edge, the line untouched."""
    for size, thick in ((1, 5), (2, 10), (3, 15), (4, 20)):
        for reverse in (0, 1):
            u = Unit(m4emu, images[names])
            u.block(3, 0, 4, knobs=(pos, reverse, size))
            assert u.show(5.0) == edge(pos, 4, 0, thick, reverse), (size, reverse)
            assert u.at('data', 20) == 1 and u.at('gr_covered') == 0


@pytest.mark.firmware
@pytest.mark.parametrize('pos', (0, 1, 2, 3, 4))
def test_what_is_under_the_lights_comes_back(m4emu, images, pos):
    """Every pixel under an edge's lights another colour: lights on and off, a stock paint into lit and unlit ones, the knobs turned
    and Mtr Size Off leave the stock's pixels, the newest ones. At Middle too, where the stock has black there."""
    under = {at: 0x0421 * (1 + (at[0] * 7 + at[1]) % 30) for p in (1, 2, 3, 4) for at in edge(p, 10, 0, 20)}
    u = Unit(m4emu, images['gr'])
    u.fill(shown=under)
    u.block(3, 0, 4, knobs=(pos, 0, 4))
    want = (lambda n, thick=20, rev=False: {**LINE, **lights(n, 355 - thick, thick, rev)}) if pos == 0 else \
        (lambda n, thick=20, rev=False: edge(pos, n, 0, thick, rev))
    for db, n in ((26.0, 10), (3.5, 3), (0.0, 0), (14.5, 8)):
        assert u.show(db) == want(n), db
    if pos:
        u.stock({at: 0x2d6b for at in list(want(10))[::7]})              # a name drawn over the lights, lit and unlit
        assert u.show(14.5) == want(8)
        assert u.show(1.2) == want(1)
    u.knobs[4] = (pos, 1, 4)
    assert u.show(5.0) == want(4, rev=True)
    u.knobs[4] = (pos, 1, 2)
    assert u.show(5.0) == want(4, 10, True)
    other = 3 if pos != 3 else 1
    u.knobs[4] = (other, 0, 4)
    got = u.show(5.0)
    assert {at: c for at, c in got.items() if at not in LINE} == edge(other, 4, 0, 20)
    u.knobs[4] = (other, 0, 0)
    got = u.show(5.0)
    assert {at: c for at, c in got.items() if at not in LINE} == {}


@pytest.mark.firmware
@pytest.mark.parametrize('show', (0, 1))
@pytest.mark.parametrize('pos', (1, 2, 3, 4))
def test_stock_white_comes_back(m4emu, images, pos, show):
    """The stock draws the preset's name in 0xffff, bit 15 set: under the lights and the readout it comes back too, also a name drawn
    while they show."""
    u = Unit(m4emu, images['gr'])
    area = list(edge(pos, 10, 0, 20)) + list(meter(u.img, (pos, 0, 4, 0.0), show=1))
    u.setting(SHOW, show)
    u.fill(shown={p: 0xffff for p in area[::3]})
    u.block(3, 0, 4, knobs=(pos, 0, 4))

    def want(db, n):
        assert edge(pos, n, 0, 20) == meter(u.img, (pos, 0, 4, db))
        return meter(u.img, (pos, 0, 4, db), show=show)
    for db, n in ((26, 10), (0, 0), (5, 4)):
        assert u.show(float(db)) == want(db, n), db
    u.stock({p: 0xffff if k % 2 else 0 for k, p in enumerate(area)})        # another preset's name
    assert u.show(5.0) == want(5, 4)
    assert u.show(0.0) == want(0, 0)
    u.knobs[4] = (pos, 0, 0)
    assert u.show(5.0) == {}


@pytest.mark.firmware
def test_no_two_positions_share_a_pixel(m4emu, images):
    """Two at XL with their numbers at any two Positions: no pixel of one is the other's; one's knobs do not move the other."""
    u = Unit(m4emu, images['gr'])
    u.setting(SHOW, 1)
    u.block(3, 0, 4)
    u.block(17, 0, 22)
    for a in range(5):
        for b in set(range(5)) - {a}:
            one, two = (meter(u.img, (p, 0, 4, 26.0), show=1) for p in (a, b))
            assert not one.keys() & two.keys()
            u.knobs.update({4: (a, 0, 4), 22: (b, 0, 4)})
            assert off_the_line(u.show(26.0, 26.0), a, b) == {**one, **two}
            u.knobs[22] = (b, 0, 0)
            assert {at: c for at, c in u.show(26.0, 26.0).items() if at in one or at not in LINE} == one


@pytest.mark.firmware
@pytest.mark.parametrize('names', ('gr', ALL))
def test_costs_stay_visible(m4emu, images, names):
    """The lower blocks' costs (dsp_meter: y 337..346) and icons (to y 330) under Middle's bars: they stay, two columns and two rows
    around them too, while lit and after, and the light goes on below them; a cost the stock side wipes gives its place to the light again."""
    glyph = {(x + 8 * d, y): 0x6318 for d in (0, 1) for x in (115, 116, 119, 120) for y in range(337, 347)}
    icon = {(x, y): 0x7fff for x in range(250, 298) for y in range(312, 331)}
    u = Unit(m4emu, images[names])
    u.fill(shown={**glyph, **icon})
    u.block(3, 0, 4, knobs=(0, 0, 2))
    u.block(17, 2, 22, knobs=(0, 0, 4))                                 # rows 345..354 and 324..343
    first, second = lights(10, 345, 10), lights(10, 324, 20)
    free = {(x + dx, y) for x, _ in glyph for dx in range(-2, 3) for y in range(335, 349)}
    at_icon = {(x + dx, y) for x, _ in icon for dx in range(-2, 3) for y in range(310, 333)}

    def want(n1, n2, hidden=True):
        out = dict(LINE)
        for bar, n in ((first, n1), (second, n2)):
            lit = set(lights(n, 345 if bar is first else 324, 10 if bar is first else 20))
            out.update({at: c for at, c in bar.items() if at in lit and not (hidden and at in free) and at not in at_icon})
        return out
    for dbs, ns in (((26.0, 26.0), (10, 10)), ((1.2, 26.0), (1, 10)), ((0.0, 0.0), (0, 0)), ((26.0, 3.5), (10, 3))):
        assert u.show(*dbs) == want(*ns), dbs
    u.stock({at: 0 for at in glyph})
    assert u.show(26.0, 26.0) == want(10, 10, hidden=False)
    u.stock(glyph)
    assert u.show(26.0, 26.0) == want(10, 10)


@pytest.mark.firmware
def test_two_wide_bars_behind_a_split_path_2(m4emu, images):
    """Two bars at XL with path 2 split: the upper one, rows 314..333, goes on below the Merge's circle and the output's arrow, which end
    in it, and comes back whole when they go."""
    circle = {(x, y): 0x39e7 for x in range(560, 581) for y in range(296, 318)}
    arrow = {(x, y): 0x6318 for x in range(757, 793) for y in range(288, 325)}
    u = Unit(m4emu, images['gr'])
    u.fill(shown={**circle, **arrow})
    u.block(3, 0, 4, knobs=(0, 0, 4))
    u.block(17, 2, 22, knobs=(0, 0, 4))
    full = {**LINE, **lights(10, 335, 20), **lights(10, 314, 20)}
    free = {(x + dx, y) for x, _ in circle for dx in range(-2, 3) for y in range(312, 320)} \
        | {(x + dx, y) for x, _ in arrow for dx in range(-2, 3) for y in range(312, 327)}
    assert u.show(26.0, 26.0) == {at: c for at, c in full.items() if at not in free}
    u.stock({at: 0 for at in {**circle, **arrow}})
    assert u.show(26.0, 26.0) == full
    assert u.show(0.0, 0.0) == LINE


@pytest.mark.firmware
def test_silent_slot_keeps_its_value(m4emu, images):
    """The stock meter's end empties the block's list: the bar stays on its last value, after STALE frames the next paint subscribes
    again with the value kept; without an event it reads 0 dB after as many more. Another block in the slot starts at 0 dB."""
    u = Unit(m4emu, images['gr'])
    u.block(3, 0, 4, knobs=(0, 0, 4))
    lit = u.show(7.0)
    assert lit == {**LINE, **lights(5, 335, 20)}
    handle = u.handle(3)
    u.m.u32(handle + 0x18, 0)
    u.reduction(7.0)
    stale = 0
    while not u.at('data', 4):
        u.tick()
        stale += 1
        assert stale < 500
    assert 380 <= stale <= 384
    u.tick(FRAMES)
    u.panel()
    assert len(u.subs(handle)) == 1 and u.m.u32(u.slot(0) + S_VAL) == f2u(-7.0)
    assert u.pixels() == lit
    u.tick(300)
    u.panel()
    assert u.pixels() == lit                                            # 306 ms at most between two events
    u.tick(100)
    u.panel()
    assert u.pixels() == LINE and u.m.u32(u.slot(0) + S_VAL) == 0
    assert u.show(7.0) == lit
    u.block(3, 0, 4, knobs=(0, 0, 4))                                   # rebuilt: other events
    u.panel()
    assert u.m.u32(u.slot(0) + S_VAL) == 0


@pytest.mark.firmware
def test_going_away(m4emu, images):
    """Mtr Size to Off: black where the lights were, both rects marked for the stock draw, one more paint, then still."""
    u = Unit(m4emu, images['gr'])
    u.block(3, 0, 4, knobs=(0, 0, 4))
    u.show(5.0)
    for k in range(2):
        assert u.m.read(RECTS + 0x28 * k + 0x24, 1) == b'\0'
    u.knobs[4] = (0, 0, 0)
    u.m.log.clear()
    u.panel()                                                           # the knob's own repaint: sync reads it
    assert u.tick(FRAMES) == [(0, 1)]
    u.panel()
    assert len(u.m.calls(WLOCK)) == len(u.m.calls(WUNLOCK)) == 1
    for k in range(2):
        assert u.m.read(RECTS + 0x28 * k + 0x24, 1) == b'\1'
    assert u.tick(FRAMES) == [(0, 1)]                                       # the paint that draws them
    u.fill()
    u.reduction(5.0)                                                    # still heard
    u.panel()
    assert u.pixels() == {} and u.tick(3 * FRAMES) == [] and u.at('data', 20) == 0
    assert len(u.m.calls(WLOCK)) == 1


@pytest.mark.firmware
def test_another_screen(m4emu, images):
    """Off the home view nothing is drawn and no state is kept: back on it, only the lit lights and the line."""
    u = Unit(m4emu, images['gr'])
    u.block(3, 0, 4, knobs=(0, 0, 4))
    u.show(26.0)
    u.m.u32(HOME_VIEW, 0)
    u.fill()
    u.home()
    u.panel()
    assert u.pixels() == {} and u.at('btab', 16) == 0 and u.at('gr_covered') == 0
    u.reduction(5.0)
    u.tick(FRAMES)
    u.m.u32(HOME_VIEW, 1)
    assert u.show(5.0) == {**LINE, **lights(4, 335, 20)}


@pytest.mark.firmware
def test_home_paint_draws_too(m4emu, images):
    """The Home view's whole paint goes over the lights: they are there again after it."""
    u = Unit(m4emu, images['gr'])
    u.block(3, 0, 4, knobs=(0, 0, 4))
    want = u.show(5.0)
    u.fill()
    u.home()
    assert u.pixels() == want


@pytest.mark.firmware
@pytest.mark.parametrize('names', ('gr,breathing_line', ALL))
def test_breathing_line_runs_beside_the_edges(m4emu, images, names):
    """A meter at Bottom leaves the line running, its Size's marked rows too; moved to Middle they go, and no mark stays."""
    u = Unit(m4emu, images[names])
    _, bl_sym = bl.module(u.va + u.sym['gr_covered'])
    data = bl_target(u.img.e0, g.PAINT_SITE) - bl_sym['bl_paint'] + bl_sym['bl_data']
    u.setting(TYPE, 1)
    u.setting(SIZE, 4)
    u.setting(SHOW, 1)
    u.m.u32(data + 24, 2001)
    u.m.u32(data + 28, 1)
    u.block(3, 0, 4, knobs=(3, 0, 4))

    def paint():
        u.panel()
        u.reduction(5.0)
        u.tick()
    for _ in range(3):
        paint()
    got = u.pixels()
    assert u.m.u32(data) == 1 and {y for _, y in got if y < 400} == set(range(342, 352))
    assert {at: c for at, c in got.items() if at[1] > 400} == meter(u.img, (3, 0, 4, 5.0), show=1)
    u.knobs[4] = (0, 0, 1)
    for _ in range(4):
        paint()
    assert u.m.u32(data) == 0 and u.pixels() == meter(u.img, (0, 0, 1, 5.0), show=1)


@pytest.mark.firmware
@pytest.mark.parametrize('names', ('gr,breathing_line', ALL))
def test_breathing_line_holds_still(m4emu, images, names):
    """Breathing Line runs, a meter comes: no strip drawn over the lights; the meter goes: the line runs again."""
    u = Unit(m4emu, images[names])
    _, bl_sym = bl.module(u.va + u.sym['gr_covered'])
    data = bl_target(u.img.e0, g.PAINT_SITE) - bl_sym['bl_paint'] + bl_sym['bl_data']
    u.setting(TYPE, 1)
    u.m.u32(data + 24, 2001)                                            # past its start after the boot
    u.m.u32(data + 28, 1)
    u.panel()
    assert u.m.u32(data) == 1 and {y for _, y in u.pixels()} == {350, 351}
    u.block(3, 0, 4, knobs=(0, 0, 4))
    u.panel()
    u.reduction(5.0)
    u.tick()
    u.panel()
    assert u.m.u32(data) == 2
    u.panel()
    assert u.m.u32(data) == 0
    assert u.pixels() == {**LINE, **lights(4, 335, 20)}
    u.knobs[4] = (0, 0, 0)
    u.panel()
    u.tick()
    u.panel()
    assert u.m.u32(data) == 1
