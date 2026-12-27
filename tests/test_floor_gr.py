"""floor_overlay feature gr (tools/patch_floor_gr.py, src/m4/floor/floor_gr.s) on the stock Floor base (HELIX_FLOOR_HXF), alone,
before Breathing Line and with every feature, built through floor_overlay's main.

The source: every block the Floor shares with the Stomp's src/m4/gr.s is in floor_gr.s once, as the Stomp has it now but for
patch_floor_gr.CHANGES.
The image: Entry 0, 4 and 5 change; the module behind segment 0, the two jumps and gr_covered's address in the Entry 2 copy,
the sleep's and the panel paint's calls and the Home view's paint on them, what was there called first; each compressor's three
knobs with the Floor's state word.
The M4, the built image's own Entry 0 in the emulator: the scan of the DSP model's 32 blocks with their IDs on both paths, the
subscriptions with the firmware's own subscribe and dispatcher on a block's list in RAM, gr_unlink on every place in a list, the
lights in the frame pixel by pixel at every Mtr Position, what was under a light coming back when it goes out, the lower blocks' costs
showing through Middle's, what the last bar leaves, a slot gone silent, Breathing Line still under
them at Middle only; Segment Size Small's 24 segments and Show dB's readout, as the settings' records in the store say.
Stubbed, so not covered: the event getter, the subscribe's look at the block's own events, the knob getter, the locks, the stock paints, the redraw request. Not covered: the real
events and their rate, the render task and the LCD on the unit, saving the knobs (muetze's test)."""
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
import floor_budget as bud  # noqa: E402
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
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
from test_floor_label_color import bl_target  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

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
COLOURS = (0x00ff00, 0x66ff00, 0xb3ff00, 0xffff00, 0xffd000, 0xffa500, 0xff7f00, 0xff5500, 0xff2a00, 0xff0000)
A_NC, A_NS, A_TAB, ENT, EVS, SLOT = 0, 4, 8, 32, 104, 0x78               # gr.s's abo
S_REC, S_SUB, S_VAL, S_AGE = 0x10, 0x50, 0x70, 0x74
BAR, NBAR = 32, 6
FRAMES = 64                                                             # a repaint is asked for at most this often, in ticks (1 ms)
EQUATES = dict(A_NC=A_NC, A_NS=A_NS, A_TAB=A_TAB, EVS=EVS, SLOT=SLOT, S_REC=S_REC, S_SUB=S_SUB, S_VAL=S_VAL, S_AGE=S_AGE,
               NBAR=NBAR, BAR=BAR)


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def rgb555(c):
    return (c >> 19 & 31) << 10 | (c >> 11 & 31) << 5 | (c >> 3 & 31)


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
    def __init__(self, path):
        self.l6ia = kp.load_l6ia_from_any(path)[0]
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


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """{features: Image}, stock under ''"""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    out = {'': Image(stock)}
    for names in CASES:
        path, argv = str(tmp_path_factory.mktemp('floor') / 'out.hxf'), sys.argv
        sys.argv = ['floor_overlay.py', stock, '-o', path, '--features', names]
        try:
            fo.main()
        finally:
            sys.argv = argv
        out[names] = Image(path)
    return out


@pytest.mark.firmware
def test_only_its_entries_change(images):
    a, b = images[''].entries, images['gr'].entries
    assert [k for k, (x, y) in enumerate(zip(a, b)) if x != y] == [0, 4, 5, 9]      # 9: the HXtra category's picture (menu)


@pytest.mark.firmware
def test_needs(images):
    """floor_budget's numbers cover the built image's, and every feature together fits as built."""
    a, b, need = images[''].entries, images['gr'].entries, bud.NEEDS['gr']
    grown = [len(y) - len(x) for x, y in zip(a, b)]
    ids = mn.own(images['gr'].rd)              # the menu's table and texts come with the settings
    menu = len(mn.data(ids, mn.pages(set(ids)), 0)[0])
    assert menu <= bud.NEEDS['menu']['m4']
    assert grown[0] == need['m4'] + menu and grown[5] == need['db'] and need['meta'] - 400 < grown[4] <= need['meta'], grown
    names = list(fo.FEATURES)
    room = bud.free(images[''].l6ia, fo.BASES['stock'])
    assert not bud.check(room, names)
    meta = sum(bud.NEEDS.get(n, {}).get('meta', 0) for n in names) - bud.shared('meta', names)
    assert meta - 2_000 < len(images[ALL].e3) - len(images[''].e3) <= meta


@pytest.mark.firmware
@pytest.mark.parametrize('names', CASES)
def test_image(images, names):
    """Where the module is, what enters it and what it runs first."""
    img, stock = images[names], images['']
    va, code, sym = img.module()
    assert va % 4 == 0 and 0x10011870 <= va and va + len(code) <= 0x10020000
    at = sym['gr_else']
    assert img.rd(va, at) == code[:at] and img.rd(va + at + 12, len(code) - at - 12) == code[at + 12:]
    assert img.rd(g.ENTRIES, 20) == fm.jump(va + sym['gr_tick']) + fm.jump(va + sym['gr_panel']) + struct.pack('<I', va + sym['gr_covered'])
    first = img.words(g.PAINT_LIT)[0]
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

    def setting(self, sid, value):
        self.m.write(0x284e80ac + 40 * sid + 8, struct.pack('<2I', 2, value))

    def fill(self, **shown):
        """A stock paint of the whole screen: BACK, black where Middle's lights go but for the line; shown: {(x, y): colour} on it."""
        self.screen = [0 if 312 <= y < 355 and y not in (350, 351) else BACK for y in range(H) for _ in range(W)]
        for (x, y), c in shown.get('shown', {}).items():
            self.screen[W * y + x] = c
        self.m.write(FB, struct.pack(f'<{W * H}H', *self.screen))

    def stock(self, shown):
        """A stock paint of these pixels."""
        for (x, y), c in shown.items():
            self.screen[W * y + x] = c
            self.m.write(FB + 2 * (W * y + x), struct.pack('<H', c))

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


def lights(n, top, height, reverse=False):
    return {(2 + 80 * (9 - j if reverse else j) + x, top + y): rgb555(COLOURS[j])
            for j in range(n) for x in range(76) for y in range(height)}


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
FONT = {'0': '111101101101111', '1': '010110010010111', '2': '111001111100111', '3': '111001111001111', '4': '101101111001001',
        '5': '111100111001111', '6': '111100111101111', '7': '111001010010010', '8': '111101111101111', '9': '111101111001111',
        '-': '000000111000000', ' ': '000000000000000', 'd': '001001111101111', 'b': '100100111101111'}   # rows top down
DARK, LIT = 0x8841, 0xfffe


def segments(img, pos, n, at, thick, reverse=False):
    """n of Small's 24 segments, 1 dB first, wider gaps after 3, 6, 12 and 18 dB; at: the bar's first row (Left, Right: column)."""
    _, code, sym = img.module()
    out = {}
    for j, c in enumerate(struct.unpack_from('<24H', code, sym['segcolours'])[:n]):
        gaps = sum(j >= k for k in (3, 6, 12, 18))
        colour = (c & 31) << 10 | (c >> 6 & 31) << 5 | c >> 11                  # the Stomp's table has blue on top
        if pos in (2, 4):
            a = 68 + 9 * j + 6 * gaps
            a = 68 + 238 - 7 - (a - 68) if reverse else a
            out.update({(at + x, a + y): colour for x in range(thick) for y in range(7)})
        else:
            a = 2 + 32 * j + 8 * gaps
            a = 800 - 28 - a if reverse else a
            out.update({(a + x, at + y): colour for x in range(28) for y in range(thick)})
    return out


def first(pos, thick):
    """The first row or column of a lone bar."""
    return {0: 348 if thick == 5 else 355 - thick, 1: 0, 2: 0, 3: H - thick, 4: W - thick}[pos]


def readout(pos, db, at, thick, reverse=False):
    """-NNdb, 3 px a dot on a dark cell of 59 x 17, beside the bar at the end it fills toward."""
    x, y = {1: (0, at + thick + 1), 2: (at + thick + 2, 0), 4: (at - 61, 0)}.get(pos, (0, at - 18))
    if pos in (2, 4):
        y = 68 if reverse else 289
    else:
        x = 2 if reverse else 739
    out = {(x + dx, y + dy): DARK for dx in range(59) for dy in range(17)}
    for k, ch in enumerate((' ' if db == 0 else '-') + f'{db:02d}db'):
        for p, bit in enumerate(FONT[ch]):
            if bit == '1':
                out.update({(x + 1 + 12 * k + 3 * (p % 3) + dx, y + 1 + 3 * (p // 3) + dy): LIT for dx in range(3) for dy in range(3)})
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
    assert len(segments(u.img, pos, 24, first(pos, 15), 15)) == 24 * 15 * (7 if pos in (2, 4) else 28), 'none on another'


@pytest.mark.firmware
@pytest.mark.parametrize('small', (0, 1))
@pytest.mark.parametrize('pos', range(5))
def test_show_db(m4emu, images, pos, small):
    """Show dB at every Position, Direction and Mtr Size: the reduction beside the bar; what was under the readout comes back when it
    changes, moves and goes."""
    u = Unit(m4emu, images['gr'])
    under = {at: 0x0421 * (1 + (at[0] * 7 + at[1]) % 30) for p in range(1, 5) for rev in (0, 1) for thick in (5, 10, 15, 20)
             for at in readout(p, 0, first(p, thick), thick, rev)}
    u.fill(shown=under)
    u.setting(SEG, small)
    u.setting(SHOW, 1)
    line = LINE if pos == 0 else {}
    u.block(3, 0, 4)
    for reverse in (0, 1):
        for size in (1, 2, 3, 4):
            u.knobs[4] = (pos, reverse, size)
            thick = 5 * size
            at = first(pos, thick)
            for db, n in ((12.0, 7), (0.0, 0), (8.0, 6)) if size == 2 else ((8.0, 6),):
                bar = segments(u.img, pos, int(db), at, thick, reverse) if small else \
                    lights(n, at, thick, reverse) if pos == 0 else edge(pos, n, 0, thick, reverse)
                cell = readout(pos, int(db), at, thick, reverse)
                assert not set(bar) & set(cell) and all(0 <= x < W and 0 <= y < H for x, y in cell)
                assert u.show(db) == {**line, **bar, **cell}, (reverse, size, db)
    u.setting(SHOW, 0)
    assert u.show(8.0) == {**line, **bar}
    u.setting(SHOW, 1)
    u.show(8.0)
    u.knobs[4] = (pos, 0, 0)
    got = u.show(8.0)
    assert {at: c for at, c in got.items() if at not in LINE} == {}


@pytest.mark.firmware
def test_show_db_of_a_stack(m4emu, images):
    """Two bars at one Position: the last one's readout alone, beyond both; none where it would reach above Middle's first row."""
    u = Unit(m4emu, images['gr'])
    u.setting(SHOW, 1)
    u.block(3, 0, 4, knobs=(0, 0, 1))
    u.block(17, 2, 22, knobs=(0, 1, 2))
    assert u.show(5.0, 26.0) == {**LINE, **lights(4, 348, 5), **lights(10, 337, 10, True), **readout(0, 26, 337, 10, True)}
    u.knobs.update({4: (0, 0, 4), 22: (0, 1, 1)})                       # rows 335..354 and 329..333: no 18 rows left above
    assert u.show(5.0, 26.0) == {**LINE, **lights(4, 335, 20), **lights(10, 329, 5, True)}


@pytest.mark.firmware
def test_settings_change_takes_the_old_drawing_off(m4emu, images):
    u = Unit(m4emu, images['gr'])
    u.block(3, 0, 4, knobs=(3, 0, 4))
    for small, show in ((1, 1), (0, 1), (1, 0), (0, 0), (7, 9)):          # past the limits: the defaults
        u.setting(SEG, small)
        u.setting(SHOW, show)
        want = segments(u.img, 3, 9, 460, 20) if small == 1 else edge(3, 6, 0, 20)
        assert u.show(9.0) == {**want, **(readout(3, 9, 460, 20) if show == 1 else {})}, (small, show)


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
def test_scan_takes_three_compressors_only(m4emu, images):
    u = Unit(m4emu, images['gr'])
    u.block(0, None, 1)                                                 # not a compressor
    u.block(1, 0, 2, kind=2)                                            # not a block object
    for record, block_id in ((3, 4), (12, 15), (17, 22), (31, 38)):
        u.block(record, 0, block_id)
    u.panel()
    assert u.ids() == [4, 15, 22]
    assert [len(u.subs(u.handle(r))) for r in (0, 1, 3, 12, 17, 31)] == [0, 0, 1, 1, 1, 0]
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
def test_three_bands_and_the_top(m4emu, images):
    """A 3-Band Comp's bars, one for each band's event; a bar that would reach above row 312 is left out."""
    k = next(k for k, name in enumerate(gr.comp_names(images['gr'].e3)) if '3' in pc.COMP_MODELS[k] or 'Multi' in pc.COMP_MODELS[k])
    u = Unit(m4emu, images['gr'])
    u.block(3, k, 4, knobs=(0, 0, 2), events=(1, 2, 3))
    assert u.show(1.5, 2.5, 3.5) == {**LINE, **lights(1, 345, 10), **lights(2, 334, 10), **lights(3, 323, 10)}
    u = Unit(m4emu, images['gr'])
    u.block(3, k, 4, knobs=(0, 0, 4), events=(1, 2, 3))
    assert u.show(1.5, 2.5, 3.5) == {**LINE, **lights(1, 335, 20), **lights(2, 314, 20)}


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
    at = first(pos, 20)
    area = list(edge(pos, 10, 0, 20)) + list(readout(pos, 0, at, 20))
    u = Unit(m4emu, images['gr'])
    u.setting(SHOW, show)
    u.fill(shown={p: 0xffff for p in area[::3]})
    u.block(3, 0, 4, knobs=(pos, 0, 4))

    def want(db, n):
        return {p: c for p, c in {**edge(pos, n, 0, 20), **(readout(pos, db, at, 20) if show else {})}.items()}
    for db, n in ((26, 10), (0, 0), (5, 4)):
        assert u.show(float(db)) == want(db, n), db
    u.stock({p: 0xffff if k % 2 else 0 for k, p in enumerate(area)})        # another preset's name
    assert u.show(5.0) == want(5, 4)
    assert u.show(0.0) == want(0, 0)
    u.knobs[4] = (pos, 0, 0)
    assert u.show(5.0) == {}


@pytest.mark.firmware
@pytest.mark.parametrize('pos', (1, 2, 3, 4))
def test_edge_stacks(m4emu, images, pos):
    """Two 3-Band Comps at one edge: six bars 2 px apart away from it; Top's and Bottom's stay within 64 rows."""
    k = next(k for k, name in enumerate(pc.COMP_MODELS) if '3' in name or 'Multi' in name)
    for size, thick in ((1, 5), (2, 10), (4, 20)):
        u = Unit(m4emu, images['gr'])
        u.block(3, k, 4, knobs=(pos, 0, size), events=(1, 2, 3))
        u.block(17, k, 22, knobs=(pos, 1, size), events=(1, 2, 3))
        want = {}
        for b in range(6):
            off = b * (thick + 2)
            if pos in (2, 4) or off + thick <= 64:
                want.update(edge(pos, b + 1, off, thick, b >= 3))
        assert u.show(1.5, 2.5, 3.5, 5.0, 7.0, 9.0) == want, size


@pytest.mark.firmware
def test_every_position_at_once(m4emu, images):
    """Three compressors at Middle, Left and Top, XL: no two lights on one pixel, the middle one's knobs do not move the others."""
    u = Unit(m4emu, images['gr'])
    for (record, at), pos in zip(((3, 4), (9, 12), (17, 22)), (0, 2, 1)):
        u.block(record, 0, at, knobs=(pos, 0, 4))
    a, b, c = {**LINE, **lights(10, 335, 20)}, edge(2, 10, 0, 20), edge(1, 10, 0, 20)
    assert len(a.keys() | b.keys() | c.keys()) == len(a) + len(b) + len(c)
    assert u.show(26.0, 26.0, 26.0) == {**a, **b, **c}
    u.knobs[12] = (2, 0, 0)
    assert u.show(26.0, 26.0, 26.0) == {**a, **c}


@pytest.mark.firmware
@pytest.mark.parametrize('names', ('gr', ALL))
def test_costs_stay_visible(m4emu, images, names):
    """The lower blocks' costs (dsp_meter: y 337..346) and icons (to y 330) under Middle's bars: they stay, two columns around them
    too, while lit and after; a cost the stock side wipes gives its place to the light again."""
    glyph = {(x + 8 * d, y): 0x6318 for d in (0, 1) for x in (115, 116, 119, 120) for y in range(337, 347)}
    icon = {(x, y): 0x7fff for x in range(250, 298) for y in range(312, 331)}
    u = Unit(m4emu, images[names])
    u.fill(shown={**glyph, **icon})
    u.block(3, 0, 4, knobs=(0, 0, 2))
    u.block(17, 2, 22, knobs=(0, 0, 4))                                 # rows 345..354 and 324..343
    first, second = lights(10, 345, 10), lights(10, 324, 20)
    free = {x + dx for x, _ in glyph for dx in range(-2, 3)}
    at_icon = {x + dx for x, _ in icon for dx in range(-2, 3)}

    def want(n1, n2, hidden=True):
        out = dict(LINE)
        for bar, n in ((first, n1), (second, n2)):
            lit = set(lights(n, 345 if bar is first else 324, 10 if bar is first else 20))
            out.update({at: c for at, c in bar.items() if at in lit and not (hidden and at[0] in free)
                        and not (bar is second and at[0] in at_icon)})
        return out
    for dbs, ns in (((26.0, 26.0), (10, 10)), ((1.2, 26.0), (1, 10)), ((0.0, 0.0), (0, 0)), ((26.0, 3.5), (10, 3))):
        assert u.show(*dbs) == want(*ns), dbs
    u.stock({at: 0 for at in glyph})
    assert u.show(26.0, 26.0) == want(10, 10, hidden=False)
    u.stock(glyph)
    assert u.show(26.0, 26.0) == want(10, 10)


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
    assert {at: c for at, c in got.items() if at[1] > 400} == {**edge(3, 4, 0, 20), **readout(3, 5, 460, 20)}
    u.knobs[4] = (0, 0, 1)
    for _ in range(4):
        paint()
    assert u.m.u32(data) == 0 and u.pixels() == {**LINE, **lights(4, 348, 5), **readout(0, 5, 348, 5)}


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
