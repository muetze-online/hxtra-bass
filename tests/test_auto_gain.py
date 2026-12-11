"""tools/features/auto_gain.py and src/m4/auto_gain.s: the handlers in unicorn (the setting sent inside USB Input Trim as
trim + 10000 * (1 + off) after path A's send at an app's rebuild and after a routing change, again on a turn of the setting and on a
page repaint that changed it), and the firmware it builds (its section, the virtual setting, the hooks)."""
import struct

import pytest

import features
import setting_ids
from features import auto_gain as ag
from firmware import assert_virtual, branch_target, built, built_e0

MODS = features.load()
IDS = setting_ids.by_name()
ID = IDS['auto_gain.mix']
MOD = 0x28e60000
GET_VALUE = 0x28e1f844
PARAM_FIND, PARAM_SEND = 0x28df35a0, 0x28df35e8
TRIM_NAME, TRIM_ID, TRIM_TYPE = 4209, 3, 1          # usbInGain0_1, its Global Setting, a stand-in for its store's type
DATA = 0x30000000                           # a context, its app array and its parameter context
CTX, APPS, PCTX, INST, HANDLE = DATA, DATA + 0x100, DATA + 0x10000, 0x7777, 0x5150
APP_SIZE = 0x6484
_code = {}


class Gain:
    """auto_gain.s in tests/m4emu.py's M4: GET_VALUE answers self.value (None: unset) and self.trim; the sends logged."""

    def __init__(self, m4emu):
        if 'ag' not in _code:
            _code['ag'] = m4emu.assemble('src/m4/auto_gain.s', MODS, IDS)
        code, self.sym = _code['ag']
        self.m = m4emu.M4(code, MOD)
        self.value, self.trim, self.has_param, self.sent = None, -12.5, True, []
        self.m.stub(GET_VALUE, self.get_value)
        self.m.stub(PARAM_FIND, self.find)
        self.m.stub(PARAM_SEND, self.param)
        self.m.map(DATA, 0x20000)
        self.m.u32(CTX, APPS)
        self.m.u32(CTX + 0xc, PCTX - 4)
        for k in range(2):
            self.m.u32(APPS + APP_SIZE * k + 0xac8, INST + k)

    def find(self, m):
        assert (m.reg('r0'), m.reg('r2')) == (PCTX, TRIM_NAME), 'USB Input Trim, usbInGain0_1'
        if self.has_param:
            m.u32(m.reg('r3'), HANDLE)
        m.reg('r0', 0 if self.has_param else -3)

    def param(self, m):
        assert (m.reg('r0'), m.reg('r2')) == (PCTX, HANDLE)
        kind, value = struct.unpack('<Bxxxf', m.read(m.reg('r3'), 8))
        band = round(value / 10000)
        self.sent.append((m.reg('r1') - INST, kind, band - 1, value - 10000 * band))

    def get_value(self, m):
        if m.reg('r0') == TRIM_ID:
            if self.trim is None:
                m.reg('r0', -1)
            else:
                m.write(m.reg('r1'), struct.pack('<If', TRIM_TYPE, self.trim))
                m.reg('r0', 0)
            return
        assert m.reg('r0') == ID
        if self.value is None:
            m.reg('r0', -1)
        else:
            m.write(m.reg('r1'), struct.pack('<II', 2, self.value))
            m.reg('r0', 0)

    def run(self, sym, *args):
        """The sends (app index, trim type, off, trim) a handler made."""
        before = len(self.sent)
        self.m.call(MOD + self.sym[sym], *args)
        return self.sent[before:]


@pytest.fixture
def gain(m4emu):
    return Gain(m4emu)


def test_feature_setting():
    s, = ag.SETTINGS
    assert ag.FLAG == 'HX_AUTO_GAIN' and ag.WEB == 'dsp' and ag.TITLE == 'Distortion'
    assert s.values == (b'On', b'Off') and s.default == 0
    top, bottom = s.label.split(b'\n')
    assert len(top) <= 8 and len(bottom) <= 9
    assert (ID, 114, 14, 2) in [(v, c, b, n) for v, c, b, n, who, _ in setting_ids.VIRTUAL if who == 'auto_gain.mix']


@pytest.mark.parametrize('value, off', [(None, 0), (0, 0), (1, 1)])
def test_path_a_at_a_rebuild_sends_the_setting(gain, value, off):
    gain.value = value
    assert gain.run('ag_sent', CTX, APPS, 0, 1) == [(0, TRIM_TYPE, off, -12.5)]
    assert gain.run('ag_sent', CTX, APPS, 1, 0) == [], 'path B: nothing'


@pytest.mark.parametrize('dsp', [0, 1])
def test_a_routing_change_of_path_a_sends_it_to_that_app(gain, dsp):
    gain.value = 1
    assert gain.run('ag_routed', CTX, 0, dsp, 1) == [(dsp, TRIM_TYPE, 1, -12.5)]
    assert gain.run('ag_routed', CTX, 1, dsp, 1) == []


def test_no_trim_stored_sends_0_db(gain):
    gain.trim = None
    (app, _, off, trim), = gain.run('ag_sent', CTX, APPS, 0, 1)
    assert (app, off, trim) == (0, 0, 0.0)


def test_no_trim_parameter_sends_nothing(gain):
    gain.has_param = False
    assert gain.run('ag_sent', CTX, APPS, 0, 1) == []


def test_a_turn_sends_again_after_the_first_send(gain):
    assert gain.run('ag_changed', 0x3333, ID) == [], 'no context yet'
    gain.run('ag_sent', CTX, APPS, 0, 1)
    gain.value = 1
    assert gain.run('ag_changed', 0x3333, ID) == [(0, TRIM_TYPE, 1, -12.5)]
    assert gain.run('ag_changed', 0x3333, ID + 1) == [], 'another setting'


def test_a_page_repaint_sends_only_a_change(gain):
    assert gain.run('ag_page', 0x3333) == []
    gain.run('ag_sent', CTX, APPS, 0, 1)
    assert gain.run('ag_page', 0x3333) == []
    gain.value = 1
    assert gain.run('ag_page', 0x3333) == [(0, TRIM_TYPE, 1, -12.5)]
    assert gain.run('ag_page', 0x3333) == []
    gain.value = 0
    assert gain.run('ag_page', 0x3333) == [(0, TRIM_TYPE, 0, -12.5)]


def test_off_unless_asked_for():
    assert ag not in features.enabled(MODS, {})
    assert ag in features.enabled(MODS, {'HX_AUTO_GAIN': '1'})


@pytest.mark.firmware
@pytest.mark.parametrize('env', [{'HX_AUTO_GAIN': '1'}, {'HX_AUTO_GAIN': '1', 'HX_USB_MONITOR': '1'}])
def test_firmware(env):
    read, on = built(env, MODS)
    assert 'auto_gain' in on
    for fn, stock in ((ag.ROUTE, ag.ROUTE_STOCK), (ag.CHANGED, ag.CHANGED_STOCK), (ag.PAGE, ag.PAGE_STOCK)):
        assert read(fn, 4) != stock, f'{fn:#x} is chained'
        assert branch_target(fn, read(fn, 4)) > fn, f'{fn:#x} branches to its chain'
    assert branch_target(ag.REBUILD_SEND_A, read(ag.REBUILD_SEND_A, 4)) != ag.SEND_FN, 'path A\'s rebuild send is chained'
    assert branch_target(0x28dffcee, read(0x28dffcee, 4)) == ag.SEND_FN, 'path B\'s is not'
    assert_virtual(built_e0(env, MODS), ag, ag.SETTINGS[0])
