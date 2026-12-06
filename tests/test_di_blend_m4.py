"""tools/features/di_blend.py and src/m4/di_blend.s in unicorn: the owned send of one node parameter. Path A's Output node's Level
(index 1) and its DI Blend knob (index 3) go to the stock function, whose result goes back; Level is noted when it worked, the
knob always (the stock function fails it with -3, and the UI needs that failure to keep a turned value). After either, the DI
level (knob + Level, dB) goes to the DSP inside USB Input Trim as 130000 + 100 * dB (100000 with the knob at its bottom), only
when it changed. Every other call reaches the stock function as it came, stack arguments too.
db_load, at the end of the value loops of a preset entry's apply (0x28e0d0bc in 0x28e0cc80): for path A's Output it takes the
knob from the entry (key 2 and key 3 at least 4, the knob's type) into the node's slot and sends the knob the node then holds."""
import struct

import pytest

import features
import setting_ids
from features import di_blend as db
from firmware import branch_target, built

MODS = features.load()
IDS = setting_ids.by_name()
MOD = 0x28e60000
STOCK = 0x28e70000                          # stands in for the moved prologue of SET_PARAM
GET_VALUE, PARAM_FIND, PARAM_SEND = 0x28e1f844, 0x28df35a0, 0x28df35e8
TRIM_NAME, TRIM_ID, TRIM_TYPE = 4209, 3, 1
DATA = 0x30000000
CTX, APPS, PCTX, VAL, INST, HANDLE = DATA, DATA + 0x100, DATA + 0x8000, DATA + 0x9000, 0x7777, 0x5150
OUT_A, OUT_B, BLOCK = 7, 9, 3               # node handles: path A's Output, path B's, a block
NODE_FIND = 0x28dfa794
MODEL = CTX - 0x43fc                        # the model: ctx = model + 0x43fc
NODE, DESC, REC = DATA + 0xa000, DATA + 0xb000, DATA + 0xc001     # the entry unaligned, as in the load buffer
FLOAT = 3                                   # the value type of the knob's slot here
STACK_TOP = 0x28f00000
_code = {}


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


class DI:
    def __init__(self, m4emu):
        if 'db' not in _code:
            _code['db'] = m4emu.assemble('src/m4/di_blend.s', MODS, IDS)
        code, self.sym = _code['db']
        self.m = m4emu.M4(code, MOD)
        self.stock_result, self.has_param, self.send_result, self.trim = 0, True, 0, -6.0
        self.stocked, self.sent = [], []
        self.m.stub(STOCK, self.stock)
        self.m.stub(PARAM_FIND, self.find)
        self.m.stub(PARAM_SEND, self.param)
        self.m.stub(GET_VALUE, self.get_value)
        self.m.stub(NODE_FIND, self.node_find)
        self.found = 0
        self.m.map(DATA, 0x10000)
        self.m.u32(CTX, APPS)
        self.m.u32(CTX + 0xc, PCTX - 4)
        self.m.u32(APPS + 0x2a4, OUT_A)
        self.m.u32(APPS + 0x150 + 0x2a4, OUT_B)
        self.m.u32(APPS + 0xac8, INST)

    def stock(self, m):
        self.stocked.append((m.reg('r0'), m.reg('r1'), m.reg('r2'), m.reg('r3'), *m.stack_args(2)))
        m.reg('r0', self.stock_result & 0xffffffff)

    def find(self, m):
        assert (m.reg('r0'), m.reg('r1'), m.reg('r2')) == (PCTX, INST, TRIM_NAME), 'USB Input Trim, usbInGain0_1'
        if self.has_param:
            m.u32(m.reg('r3'), HANDLE)
        m.reg('r0', 0 if self.has_param else 0xfffffffd)

    def param(self, m):
        assert (m.reg('r0'), m.reg('r1'), m.reg('r2')) == (PCTX, INST, HANDLE)
        self.sent.append(struct.unpack('<Bxxxf', m.read(m.reg('r3'), 8)))
        m.reg('r0', self.send_result & 0xffffffff)

    def get_value(self, m):
        assert m.reg('r0') == TRIM_ID
        if self.trim is None:
            m.reg('r0', 0xffffffff)
        else:
            m.write(m.reg('r1'), struct.pack('<If', TRIM_TYPE, self.trim))
            m.reg('r0', 0)

    def node_find(self, m):
        assert (m.reg('r0'), m.reg('r1')) == (CTX, OUT_A), "path A's Output node by its handle"
        if self.found == 0:
            m.u32(m.reg('r2'), NODE)
        m.reg('r0', self.found & 0xffffffff)

    def node(self, count=4, kind=5, knob=-120.0, knob_type=FLOAT):
        """Path A's Output node: its kind, how many values it has, the knob's slot."""
        self.m.write(NODE, bytes(0x100))
        self.m.u8(NODE + 5, kind)
        self.m.u32(NODE + 0x3c, count)
        self.m.u8(NODE + 0xd0, knob_type)
        self.m.u32(NODE + 0xd4, f2u(knob))

    def knob(self):
        return struct.unpack('<f', self.m.read(NODE + 0xd4, 4))[0]

    def load(self, values, key2=None, key3=None, kind=1, path=0, types=None):
        """db_load as at 0x28e0d0bc, after an entry with values (key 2 and key 3 by default their count) -> r0-r3 after it."""
        self.m.write(DESC, struct.pack('<B3xI', kind, path))
        types = types or [FLOAT] * len(values)
        n = len(values)
        rec = bytes([1, 0, 0, 0, 0, 0, n if key2 is None else key2, n if key3 is None else key3])
        rec += b''.join(struct.pack('<Bf', t, v) for t, v in zip(types, values))
        self.m.write(REC, rec.ljust(0x122, b'\xee'))
        for i, r in enumerate(('r1', 'r2', 'r3')):
            self.m.reg(r, 0x2001 + i)
        r0 = self.m.call(MOD + self.sym['db_load'], 0x55, regs={'r4': DESC, 'r5': MODEL, 'r6': REC})
        return r0, self.m.reg('r1'), self.m.reg('r2'), self.m.reg('r3')

    def set(self, node, index, value, flag=1, r2=0x22):
        """db_set as the owned SET_PARAM(CTX, node, r2, index, [sp] flag, [sp + 4] &value) -> its result (signed)."""
        self.m.write(VAL, struct.pack('<Bxxxf', 3, value))
        self.m.u32(STACK_TOP, flag)
        self.m.u32(STACK_TOP + 4, VAL)
        self.m.reg('r12', STOCK | 1)
        r = self.m.call(MOD + self.sym['db_set'], CTX, node, r2, index)
        return r - (1 << 32) if r & 0x80000000 else r


@pytest.fixture
def di(m4emu):
    return DI(m4emu)


def code(db):
    return 130000.0 + 100.0 * db


@pytest.mark.parametrize('node, index', [(OUT_A, 0), (OUT_A, 2), (OUT_B, 1), (OUT_B, 3), (BLOCK, 1), (BLOCK, 3)])
def test_everything_else_goes_through(di, node, index):
    di.stock_result = -21
    assert di.set(node, index, -10.0, flag=5) == -21, "the stock function's result"
    assert di.stocked == [(CTX, node, 0x22, index, 5, VAL)], 'the registers and the stack arguments as they came'
    assert di.sent == []


@pytest.mark.parametrize('result', [-3, 0])
def test_the_knob_goes_to_the_stock_function_and_to_the_dsp(di, result):
    di.stock_result = result
    assert di.set(OUT_A, 3, -12.0, flag=5) == result, "the stock function's result: -3 on the unit, which keeps the turn"
    assert di.stocked == [(CTX, OUT_A, 0x22, 3, 5, VAL)]
    assert di.sent == [(TRIM_TYPE, code(-12.0))], 'noted whatever the stock function says'


def test_level_goes_on_and_the_di_follows_it(di):
    di.stock_result = 4
    assert di.set(OUT_A, 1, -10.0) == 4
    assert di.stocked == [(CTX, OUT_A, 0x22, 1, 1, VAL)]
    assert di.sent == [(TRIM_TYPE, 100000.0)], 'the first send: Off'
    di.set(OUT_A, 3, -6.0)
    di.set(OUT_A, 1, 3.5)
    assert di.sent[1:] == [(TRIM_TYPE, code(-16.0)), (TRIM_TYPE, code(-2.5))]


@pytest.mark.parametrize('knob, level, sent', [(-120.0, 0.0, 100000.0), (-119.6, 20.0, 100000.0), (-119.0, -120.0, code(-239.0)),
                                               (6.0, 20.0, code(26.0)), (0.0, -0.01, code(-0.01)),
                                               (-200.0, -120.0, 100000.0), (30.0, 20.0, code(40.0))])
def test_the_code(di, knob, level, sent):
    di.set(OUT_A, 1, level)
    di.set(OUT_A, 3, knob)
    assert di.sent[-1][1] == pytest.approx(sent, abs=0.01), 'the code the DSP holds last'


def test_only_a_change_is_sent(di):
    di.set(OUT_A, 3, -12.0)
    di.set(OUT_A, 3, -12.0)
    di.set(OUT_A, 3, -120.0)
    di.set(OUT_A, 1, -20.0)                 # Off stays Off
    di.set(OUT_A, 1, -20.0)
    assert [v for _, v in di.sent] == [code(-12.0), 100000.0]


def test_a_failed_level_is_not_noted(di):
    di.set(OUT_A, 3, -12.0)
    di.stock_result = -3
    assert di.set(OUT_A, 1, -30.0) == -3
    assert [v for _, v in di.sent] == [code(-12.0)]


@pytest.mark.parametrize('what', ['no trim parameter', 'the send fails'])
def test_an_unsent_code_goes_again(di, what):
    if what == 'no trim parameter':
        di.has_param = False
    else:
        di.send_result = -5
    di.set(OUT_A, 3, -12.0)
    di.has_param, di.send_result = True, 0
    di.set(OUT_A, 3, -12.0)
    assert [v for _, v in di.sent][-1] == code(-12.0)
    assert len([v for _, v in di.sent if v == code(-12.0)]) == (1 if what == 'no trim parameter' else 2)


def test_no_trim_stored_sends_type_0(di):
    di.trim = None
    di.set(OUT_A, 3, -12.0)
    assert di.sent == [(0, code(-12.0))]


def test_a_preset_brings_the_knob(di):
    di.node()
    di.set(OUT_A, 1, -10.0)                 # the value loop before: Level
    assert di.load([0.5, -10.0, 0, -6.0]) == (0x55, 0x2001, 0x2002, 0x2003), 'every register as it came'
    assert di.knob() == -6.0, 'in the node: the UI, the edit buffer and a save read it there'
    assert di.sent[-1] == (TRIM_TYPE, code(-16.0)), 'knob + Level to the DSP'
    assert di.stocked == [(CTX, OUT_A, 0x22, 1, 1, VAL)], 'no SET_PARAM for the knob'


def test_a_stock_preset_turns_it_off(di):
    di.node()
    di.set(OUT_A, 3, -12.0)                 # turned before: the DSP plays it
    di.node(knob=-120.0)                    # the load's new node: the default
    di.load([0.5, 0.0, 0])
    assert di.knob() == -120.0
    assert di.sent[-1] == (TRIM_TYPE, 100000.0), 'Off, not the last turn'


@pytest.mark.parametrize('why, kw', [('key 2 below 4', dict(key2=3)), ('key 3 below 4: the second page', dict(key3=3)),
                                     ("not the knob's type", dict(types=[FLOAT] * 3 + [1]))])
def test_an_entry_without_a_knob_keeps_the_node(di, why, kw):
    di.node(knob=-30.0)
    di.load([0.5, 0.0, 0, -6.0], **kw)
    assert di.knob() == -30.0
    assert di.sent == [(TRIM_TYPE, code(-30.0))], "the node's knob goes to the DSP"


@pytest.mark.parametrize('why, kind, path', [('path B', 1, 1), ('dsp 1', 1, 2), ('an Input', 0, 0), ('a block', 6, 0),
                                             ('a Merge', 3, 0)])
def test_other_entries_go_by(di, why, kind, path):
    di.node()
    assert di.load([0.5, 0.0, 0, -6.0], kind=kind, path=path) == (0x55, 0x2001, 0x2002, 0x2003)
    assert di.knob() == -120.0 and di.sent == [] and di.m.calls(NODE_FIND) == []


@pytest.mark.parametrize('why', ['no node', 'not an Output node', 'no knob on it'])
def test_no_knob_node_goes_by(di, why):
    if why == 'no node':
        di.found = -21
    di.node(kind=1 if why == 'not an Output node' else 5, count=3 if why == 'no knob on it' else 4)
    di.load([0.5, 0.0, 0, -6.0])
    assert di.knob() == -120.0 and di.sent == []


@pytest.mark.firmware
def test_firmware():
    read, on = built({'HX_DI_BLEND': '1'}, MODS)
    assert 'di_blend' in on and db.WEB == 'dsp' and db.FLAG == 'HX_DI_BLEND'
    hw = read(db.SET_PARAM, 4)
    assert hw != db.SET_PARAM_STOCK and branch_target(db.SET_PARAM, hw) > db.SET_PARAM, 'SET_PARAM goes to the handler'
    stub = branch_target(db.LOAD_END, read(db.LOAD_END, 4))
    assert stub > db.LOAD_END, "the end of the value loops goes to db_load's stub"
    assert struct.unpack('<2H', read(stub, 4))[1] & 0xd000 == 0xd000, 'a bl to db_load (laid out before the stub)'
    stock = branch_target(stub + 4, read(stub + 4, 4))
    assert read(stock, 4) == db.LOAD_END_STOCK, 'then the stock ldr.w r11, [sp, #0xc] ...'
    assert branch_target(stock + 4, read(stock + 4, 4)) == db.LOAD_END + 4, '... and back to mov r3, r0'
    for fn, stock in ((db.INFO, db.INFO_STOCK), (db.MAP, db.MAP_STOCK)):
        hw = read(fn, 4)
        assert hw != stock and branch_target(fn, hw) > fn, f'{fn:#x} goes to its stub'


INFO, OUTV = DATA + 0xd001, DATA + 0xd100   # the block info unaligned at +1 as the stock builds it; the mapper's out
MAP_MODEL = 0x28df0280
VIEW_STOCK = 0x28e71000                     # stands in for the moved prologues of the info builder and the mapper


class View(DI):
    """db_info and db_map with the stock functions stubbed: the info builder fills the info, the mapper the out."""

    def __init__(self, m4emu):
        super().__init__(m4emu)
        self.preset, self.shown, self.info_result, self.model = 517, 4, 0, 0
        self.out = (0, 0)
        self.m.stub(VIEW_STOCK, self.stock_view)
        self.m.stub(MAP_MODEL, self.map_model)

    def stock_view(self, m):
        self.stocked.append((m.reg('r0'), m.reg('r1'), m.reg('r2')))
        if self.mode == 'info':
            m.write(m.reg('r2'), bytes(0x34))
            m.write(m.reg('r2') + 1, struct.pack('<I', self.preset))
            m.u32(m.reg('r2') + 0x14, self.shown)
            m.reg('r0', self.info_result & 0xffffffff)
        else:
            m.u32(m.reg('r2') + 4, self.out[0])
            m.u8(m.reg('r2') + 8, self.out[1])

    def map_model(self, m):
        m.u8(m.reg('r0'), self.model)
        m.reg('r0', 517)

    def info(self):
        self.mode = 'info'
        self.m.reg('r12', VIEW_STOCK | 1)
        r = self.m.call(MOD + self.sym['db_info'], 0x11, 0x22, INFO)
        return (r - (1 << 32) if r & 0x80000000 else r), struct.unpack('<I', self.m.read(INFO + 0x14, 4))[0]

    def map(self, ui, index, flag=0, shown=3):
        self.mode = 'map'
        self.m.write(INFO, bytes(0x34))
        self.m.write(INFO + 1, struct.pack('<I', self.preset))
        self.m.write(INFO + 0x14, struct.pack('<I', shown))
        self.out = (index, flag)
        self.m.reg('r12', VIEW_STOCK | 1)
        self.m.call(MOD + self.sym['db_map'], ui, INFO, OUTV)
        assert self.stocked[-1] == (ui, INFO, OUTV), 'the stock mapper first, with the arguments as they came'
        return struct.unpack('<I', self.m.read(OUTV + 4, 4))[0], self.m.read(OUTV + 8, 1)[0]


@pytest.fixture
def view(m4emu):
    return View(m4emu)


def test_the_output_shows_three_knobs(view):
    assert view.info() == (0, 3), "OutputMain's shown count 4 -> 3, the stock result back"
    assert view.stocked == [(0x11, 0x22, INFO)]


@pytest.mark.parametrize('why, kw', [('another model', dict(preset=518)), ('a stock count', dict(shown=2)),
                                     ('the builder failed', dict(info_result=-44))])
def test_other_infos_keep_their_count(view, why, kw):
    for k, v in kw.items():
        setattr(view, k, v)
    r, shown = view.info()
    assert (r, shown) == (view.info_result, view.shown), why


@pytest.mark.parametrize('ui, index, want', [(0, 0, 0), (1, 1, 1), (2, 2, 3)])
def test_the_ui_skips_select(view, ui, index, want):
    assert view.map(ui, index) == (want, 0), 'Pan, Level, then the knob (index 3)'


@pytest.mark.parametrize('why, kw, model', [('a special knob (flag 1)', dict(flag=1), 0),
                                            ('a count db_info did not lower', dict(shown=4), 0),
                                            ('the second model shown', {}, 1)])
def test_other_maps_stay(view, why, kw, model):
    view.model = model
    assert view.map(2, 2, **kw) == (2, kw.get('flag', 0)), why


def test_other_models_stay(view):
    view.preset = 518
    assert view.map(2, 2) == (2, 0)
