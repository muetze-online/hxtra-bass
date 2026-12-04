"""tools/features/di_blend.py and src/m4/di_blend.s in unicorn: the owned send of one node parameter. Path A's Output node's Level
(index 1) and its DI Blend knob (index 3) go to the stock function, whose result goes back; Level is noted when it worked, the
knob always (the stock function fails it with -3, and the UI needs that failure to keep a turned value). After either, the DI
level (knob + Level, dB) goes to the DSP inside USB Input Trim as 130000 + 100 * dB (100000 with the knob at its bottom), only
when it changed. Every other call reaches the stock function as it came, stack arguments too."""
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


@pytest.mark.firmware
def test_firmware():
    read, on = built({'HX_DI_BLEND': '1'}, MODS)
    assert 'di_blend' in on and db.WEB is False and db.FLAG == 'HX_DI_BLEND'
    hw = read(db.SET_PARAM, 4)
    assert hw != db.SET_PARAM_STOCK and branch_target(db.SET_PARAM, hw) > db.SET_PARAM, 'SET_PARAM goes to the handler'
