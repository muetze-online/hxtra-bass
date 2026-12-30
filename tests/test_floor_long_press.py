"""floor_overlay feature long_press (tools/patch_floor_long_press.py, src/m4/floor/floor_long_press.s) on both Floor bases
(HELIX_FLOOR_HXF: stock, HXTRA_FLOOR_BASE: HX Unbound Floor), alone and with other features on the same code.

The image: the footswitch handler's vtable word and the hooks on the module, the settings on their pages. The M4, the built image's
own Entry 0 in the emulator, the functions around the module stubbed: a Stomp footswitch with a Hold holds its press back and replays it
before its release when tapped, its hold runs the action and nothing reaches the stock handler but its release; one without, one in
another function, a momentary one, one in Customize, one with a looper and one whose command is Tap, or Snapshot or Looper on
Press/Hold pass through untouched. The firmware's footswitch loop, MIDI receive, queue of presses, FS Mode case and texts run
around the hooks: Hold Time, the blink's end, MIDI CC 20..24, the names FS13..FS17.
Not covered: the footswitches' own controller (how the blink looks) and the actions on a unit."""
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
from floor_images import read as rd  # noqa: E402
import floor_overlay as fo  # noqa: E402
import floor_setting_ids as ids  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import patch_floor_long_press as lp  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import patch_floor_virtual as vs  # noqa: E402
from test_floor_menu import hx_pages, limits, value_text  # noqa: E402
from test_floor_mirror import machine  # noqa: E402
from test_floor_virtual import data_of  # noqa: E402

pytestmark = pytest.mark.firmware
ALONE = ('long_press',)
OTHERS = ('dsp_meter', 'tap_color', 'bpm', 'tuner', 'preset_color', 'long_press', 'inst_level', 'save_fix', 'edit_keep', 'label_color')
SWITCHES = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11)     # with a Hold; FS1 is switch 0
CTRL, LAYOUT, STATE, CTLS, CC, EVENT, OBJ = 0x29f03000, 0x29f04000, 0x29f05000, 0x29f08000, 0x29f05800, 0x29f06000, 0x29f07000
LEDS = 0x281751c0
PRESS, RELEASE, HOLD = 1, 2, 5
FN = dict(layout=0x280928cc, state=0x280928d4, momentary=0x280be1a8, cc=0x280928bc, cc_type=0x280a2b6c, cc_param=0x280a2c7c,
          wlock=0x2808ee38, wunlock=0x2808ee44, tone=0x28114a1c, info=0x28148ccc, bypassed=0x2813a7ec, is_view=0x2809290c,
          view=0x28092b54, panel=0x28092bac, tap_reset=0x280dd758, tuner_toggle=0x28092dec, snapshots=0x280928c4, snap_get=0x280dbbc0,
          snap_set=0x280db1ec, preset_get=0x281043d4, presets=0x281043c0, preset_set=0x28104484, bank_up=0x280b6850,
          bank_down=0x280b6c78, exp_set=0x280b4e44, controllers=0x280928ac, lock=0x281567e0, unlock=0x281569f8, control=0x280a7950,
          busy=0x28093018, enter=0x28156b00, leave=0x28156958, post=0x28092fac, controller=0x28092844, take=0x28156758,
          give=0x28156980, led_mode=0x2808a1d8, led_period=0x2808a130, clock=0x28156d10)
ACTIONS = ('tap_reset', 'view', 'panel', 'snap_set', 'preset_set', 'bank_up', 'bank_down', 'exp_set', 'control', 'set')
SETTING_SET = 0x28150914


@pytest.fixture(scope='module', params=['stock', 'unbound'])
def images(request):
    """{features: Entry 0}, the base under ()"""
    data = data_of(request.param)
    return {(): kp.get_entry_swapped(data, 0), **{n: kp.get_entry_swapped(fo.overlay(data, n), 0) for n in (ALONE, OTHERS)}}


@pytest.fixture(params=[ALONE, OTHERS], ids=['alone', 'others'])
def e0(images, request):
    return images[request.param]


def module(e0):
    """(its address, symbols): from the vtable word."""
    _, sym = fm.assemble(lp.SRC, lp.HEAD)
    return (struct.unpack('<I', rd(e0, lp.HANDLER_SLOT, 4))[0] & ~1) - sym['lp_event'], sym


def test_image(images):
    base = images[()]
    code, sym = fm.assemble(lp.SRC, lp.HEAD)
    for names in (ALONE, OTHERS):
        e0 = images[names]
        va, _ = module(e0)
        assert rd(e0, va, len(code)) == code
        for site, stock, name, _ in lp.HOOKS:
            assert rd(base, site, 4) == stock
            target = next(a for a in range(lp.CODE_TOP - 40, lp.CODE_TOP, 8) if lp.tc.bl(site, a) == rd(e0, site, 4))
            assert rd(e0, target, 8) == fm.jump(va + sym[name])


def test_ids():
    """The module's IDs: one after the other; no direct Hold is a function that needs a virtual footswitch."""
    assert [s[0] for s in vs.HOLDS + vs.FUNCTIONS + vs.HOLD_TIME] == list(range(0xcf, 0xdf))
    direct = {h: vs.FUNCTION.index(vs.HOLD[h]) for h in range(7, 13)}
    assert direct == {7: 4, 8: 5, 9: 6, 10: 7, 11: 8, 12: 10}


def test_settings(m4emu, e0):
    m = machine(m4emu, e0)
    names = {s[0]: s for s in vs.SETTINGS['long_press']}
    own = [p for p in hx_pages(m) if p[0] in names]
    assert own == [[*range(0xcf, 0xd4), 0xde], [*range(0xd4, 0xd9)], [*range(0xd9, 0xde)]]
    for sid, (_, _, choices, default) in names.items():
        assert limits(m, sid)[2][1:] == (0, len(choices) - 1, default)
        assert [value_text(m, sid, v) for v in range(len(choices))] == list(choices)


class Unit:
    """The emulated M4 with settings {key: value}, every switch's function `function`; the stock handler stubbed, its events
    logged as (code, type)."""

    def __init__(self, m4emu, e0, settings=(), function=2, momentary=0, customize=0, command=(0, 0), view=0, snapshot=3, preset=10,
                 busy=0, model=None, bypassed=None, stub_handler=True):
        self.m = m = machine(m4emu, e0)
        self.e0, self.log, self.now, self.held = e0, [], 1000, 0
        self.va, self.sym = module(e0)
        m.write(ids.STORE, b''.join(struct.pack('<4I', 2, sid, 2, 0) + bytes(24) for sid in range(0x89)))
        self.set(**dict(settings))
        m.write(CTRL, bytes(0x100))
        m.u8(CTRL + 0x8f, customize)
        m.u8(CTRL + 0x97, busy)
        m.write(CTRL + 0x77, b'\1' * 12)        # touched
        m.write(LAYOUT, bytes(4) + bytes([function, 0] * 12))
        m.write(CC, bytes(0x400))
        m.write(STATE, bytes(0x400))
        for k in range(12):                     # no block on any footswitch, but one on FS5 with model
            m.u32(STATE + 0x20 * (k + 1), STATE + 0x20 * (k + 1))
        if model:
            node = STATE + 0x300
            m.u32(STATE + 0x20 * 5, node)
            m.write(node, struct.pack('<2IBB2xI', STATE + 0x20 * 5, 0, 0, 1, 0x42))
        m.write(CTLS, bytes(0x2600))
        for i in range(64):
            m.u8(CTLS + 0x14c + 0x48 * i + 0x44, 0x40)
        for k in range(12):
            m.write(LEDS + 12 * k, struct.pack('<4B2I', 0, 2, 0, 0, 500, 0xff0000))
        if stub_handler:
            m.stub(lp.HANDLER, lambda m: self.log.append((m.read(m.reg('r0') + 1, 1)[0], m.u32(m.reg('r0') + 4))))
        values = dict(layout=LAYOUT, state=STATE, momentary=momentary, cc=CC, cc_type=command[0], cc_param=command[1], tone=OBJ,
                      snapshots=OBJ + 0x10, snap_get=snapshot, presets=OBJ + 0x20, preset_get=preset, controllers=CTLS, controller=CTRL,
                      enter=0x55)
        for name, fn in FN.items():
            if name in values or name not in ('is_view', 'clock', 'take', 'give', 'info', 'bypassed', 'led_mode', 'led_period', 'control', 'busy'):
                m.stub(fn, lambda m, v=values.get(name, 0): m.reg('r0', v))
        self.preset_loads = 0
        m.stub(FN['busy'], lambda m: m.reg('r0', self.preset_loads))
        self.sent = []                          # the CC drives: (controllers, controller, cc, value)
        m.stub(FN['control'], lambda m: self.sent.append((m.reg('r0'), m.reg('r1'), m.reg('r2'), struct.unpack('<f', struct.pack('<I', m.reg('r3')))[0])))
        m.stub(FN['is_view'], lambda m: m.reg('r0', int(m.reg('r0') == view)))
        m.stub(FN['clock'], lambda m: m.reg('r0', self.now))
        m.stub(FN['take'], lambda m: self.hold(1))
        m.stub(FN['give'], lambda m: self.hold(-1))
        m.stub(FN['info'], lambda m: self.info(model))
        m.stub(FN['bypassed'], lambda m: bypassed is not None and m.u8(m.reg('r2'), bypassed))
        m.stub(FN['led_mode'], lambda m: m.u8(LEDS + 12 * m.reg('r0') + 1, {0: 1, 1: 2, 2: 6}[m.reg('r1')]))
        m.stub(FN['led_period'], lambda m: m.u32(LEDS + 12 * m.reg('r0') + 4, m.reg('r1')))
        m.stub(SETTING_SET)

    def hold(self, by):
        assert self.m.reg('r0') == 0x28175a08
        self.held += by

    def info(self, model):
        m = self.m
        assert m.reg('r1') == 0x42 and m.read(m.reg('r2'), 0x34) == bytes(0x34)
        m.write(m.reg('r2') + 1, struct.pack('<H', model))
        m.reg('r0', 0)

    def set(self, **settings):
        words = dict(ids.CONTAINERS)
        defaults = {s[0]: s[3] for s in vs.SETTINGS['long_press']}
        for key, value in settings.items():
            sid, cid, bit, _ = ids.field('long_press.' + key)
            words[cid] ^= (value ^ defaults[sid]) << bit
        for cid, word in words.items():
            self.m.u32(ids.STORE + 40 * cid + 12, word)

    def send(self, code, kind):
        self.m.write(EVENT, bytes([0, code, 0, 0]) + struct.pack('<I', kind))
        self.m.call(self.va + self.sym['lp_event'] | 1, EVENT, CTRL)

    def hold_switch(self, code=0x24):
        self.send(code, PRESS)
        assert self.did() == {}, 'nothing at the press'
        self.send(code, HOLD)

    def did(self):
        """{function: [its first two arguments]} of ACTIONS"""
        out = {}
        for name in ACTIONS:
            calls = self.m.calls(FN.get(name, SETTING_SET))
            if calls:
                out[name] = [tuple(c[:2]) for c in calls]
        return out

    def assign(self, node, cc, block, kind=2, controller=0x12):
        at = CTLS + 0x14c + 0x48 * node
        self.m.write(at + 0x10, struct.pack('<B3xI', controller, cc))
        self.m.u8(at + 0x28, kind)
        self.m.u32(at + 0x2c, block)
        self.m.u8(at + 0x44, 0)

    def led(self, k):
        return self.m.read(LEDS + 12 * k + 1, 1)[0], self.m.u32(LEDS + 12 * k + 4)


FS5 = 0x24


@pytest.fixture
def unit(m4emu, e0):
    return lambda settings=(), **kw: Unit(m4emu, e0, settings, **kw)


@pytest.mark.parametrize('n', SWITCHES)
def test_tap(unit, n):
    """Tapped: nothing at the press, then press and release at the release; each switch by its own setting."""
    u = unit({f'fs{n}': 1})
    code = 0x20 + n - 1
    for _ in range(2):
        u.log.clear()
        u.send(code, PRESS)
        assert u.log == [] and u.m.read(CTRL + 0x77 + n - 1, 1) == b'\0'
        u.send(code, RELEASE)
        u.send(code, 3)
        assert u.log == [(code, PRESS), (code, RELEASE), (code, 3)] and u.did() == {}
    u.log.clear()
    for other in {*range(0x20, 0x2d)} - {code}:
        u.send(other, PRESS)
        assert u.log.pop() == (other, PRESS)


DIRECT = {1: dict(tap_reset=1, view=6, panel=7), 7: dict(preset_set=11), 8: dict(preset_set=9), 9: dict(snap_set=4), 10: dict(snap_set=2),
          12: dict(view=7, panel=8)}


def check(did, want):
    assert set(did) == set(want), did
    for name, value in want.items():
        assert len(did[name]) == 1
        if name in ('view', 'panel'):
            assert did[name][0][0] == value
        elif name in ('preset_set', 'snap_set'):
            assert did[name][0][1] == value


@pytest.mark.parametrize('value', DIRECT)
def test_hold(unit, value):
    """Held: the action, a touch hold swallowed, only the release reaches the stock handler; the ring blinks but for the tuner."""
    u = unit(dict(fs5=value))
    u.hold_switch()
    u.send(FS5 - 0x20 + 0x14, HOLD)             # its touch hold
    check(u.did(), DIRECT[value])
    assert u.log == [] and u.led(4) == ((2, 500) if value == 1 else (6, 240))
    u.send(FS5, RELEASE)
    assert u.log == [(FS5, RELEASE)]
    u.send(FS5 - 0x20 + 0x14, HOLD)             # after the release a touch hold is the stock's again
    assert u.log[-1] == (FS5 - 0x20 + 0x14, HOLD)


@pytest.mark.parametrize('value,current,new', ((9, 7, 0), (10, 0, 7), (7, 127, 0), (8, 0, 127)))
def test_round(unit, value, current, new):
    u = unit(dict(fs5=value, fs7=value), snapshot=current, preset=current)
    u.hold_switch()
    name = 'snap_set' if value > 8 else 'preset_set'
    assert u.did()[name] == [(OBJ + 0x10 if value > 8 else OBJ + 0x20, new)]
    assert u.m.read(CTRL + 0x69, 1) == bytes([value < 9])       # FS5 is no Up/Down place: the refresh flag, as the stock sets it
    u.m.u8(CTRL + 0x69, 0)
    u.send(0x26, PRESS)
    u.send(0x26, HOLD)                          # FS7 (switch 6) is one
    assert len(u.did()[name]) == 2 and u.m.read(CTRL + 0x69, 1) == b'\0'


def test_views(unit):
    """The tuner is not opened twice; GlobalEQ closes Global EQ, and does nothing in the tuner."""
    for value, view, want in ((1, 6, {}), (12, 7, dict(view=0, panel=1)), (12, 6, {})):
        u = unit(dict(fs5=value), view=view)
        u.hold_switch()
        check(u.did(), want)


def test_preset_busy(unit):
    u = unit(dict(fs5=7), busy=1)
    u.hold_switch()
    assert u.did() == {}


@pytest.mark.parametrize('function,want', ((0, dict(tap_reset=1, view=6, panel=7)), (2, dict(bank_up=1)), (3, dict(bank_down=1)),
                                           (4, dict(preset_set=11)), (5, dict(preset_set=9)), (6, dict(snap_set=4)), (7, dict(snap_set=2)),
                                           (10, dict(view=7, panel=8))))
def test_virtual(unit, function, want):
    """FS14 held: its own Function, whatever the others'."""
    u = unit(dict(fs5=3, fs14=function))
    u.m.write(CTRL + 0x99, b'\1\1')
    u.hold_switch()
    check(u.did(), want)
    assert u.m.read(CTRL + 0x99, 2) == bytes([function != 2, function != 3])


@pytest.mark.parametrize('bypassed,on', ((1, 1.0), (0, 0.0)))
@pytest.mark.parametrize('n', range(13, 18))
def test_stomp(unit, n, bypassed, on):
    """A virtual footswitch as Stomp, its default: MIDI CC 20.. to the opposite of its first block; no block: by turns."""
    u = unit(dict(fs5=n - 11), bypassed=bypassed)
    u.assign(3, n + 7, 0x11, kind=0)            # a parameter's, another CC, another controller: not ours
    u.assign(4, n + 8, 0x11)
    u.assign(5, n + 7, 0x11, controller=1)
    u.assign(60, n + 7, 0x33)
    u.hold_switch()
    assert u.sent == [(CTLS, 0x12, n + 7, on)] and u.m.calls(FN['bypassed'])[0][:2] == (OBJ, 0x33)
    u.m.u8(CTLS + 0x14c + 0x48 * 60 + 0x44, 0x40)
    u.send(FS5, RELEASE)
    u.send(FS5, PRESS)
    u.send(FS5, HOLD)
    assert u.sent[1][3] == 1.0 - on


@pytest.mark.parametrize('exp,new', ((0, None), (1, 2), (2, 1)))
def test_toggle_exp(unit, exp, new):
    u = unit(dict(fs5=2, fs13=9))
    u.m.u8(CTRL + 0x41, exp)
    u.m.u8(CTRL + 0x66, 1)
    u.hold_switch()
    did = u.did()
    assert did.pop('control') == [(CTLS, 0x12)]
    assert did == ({} if new is None else dict(exp_set=[(CTRL, new)])) and u.m.read(CTRL + 0x66, 1) == bytes([new is None])


@pytest.mark.parametrize('pressed', (0, 1))
def test_mode(unit, pressed):
    """FS Mode through the stock's own case, back to us with the stack and the MODE switch as they were."""
    u = unit(dict(fs5=11))
    u.m.stub(0x28125f98)
    u.m.u8(CTRL + 0x40, 1)
    u.m.u8(CTRL + 0x6b + 5, pressed)
    u.hold_switch()
    assert [c[1] for c in u.m.calls(SETTING_SET)] == [0x15] and u.m.read(CTRL + 0x6b + 5, 1) == bytes([pressed])
    assert u.led(4) == (6, 240)


@pytest.mark.parametrize('case', ('off', 'other switch', 'bank', 'momentary', 'customize', 'snapshot prs/hld', 'looper prs/hld', 'tap',
                                  '1 switch looper', 'shuffling looper', 'value 13'))
def test_stock(unit, case):
    """Everything passes through as it came, the hold too."""
    kw = {'off': dict(settings={}), 'other switch': dict(settings=dict(fs4=1)), 'bank': dict(function=3), 'momentary': dict(momentary=1),
          'customize': dict(customize=1), 'snapshot prs/hld': dict(command=(15, 1)), 'looper prs/hld': dict(command=(16, 1)),
          'tap': dict(command=(9, 0)), '1 switch looper': dict(model=504), 'shuffling looper': dict(model=570),
          'value 13': dict(settings=dict(fs5=13))}[case]
    u = unit(**{'settings': dict(fs5=1), **kw})
    for kind in (PRESS, HOLD, RELEASE):
        u.send(FS5, kind)
    assert u.log == [(FS5, PRESS), (FS5, HOLD), (FS5, RELEASE)] and u.did() == {}
    assert len(u.m.calls(FN['wlock'])) == len(u.m.calls(FN['wunlock']))


@pytest.mark.parametrize('kw', (dict(command=(15, 0)), dict(command=(16, 0)), dict(command=(3, 1)), dict(model=100)))
def test_held_back(unit, kw):
    """A Snapshot or Looper command on Press (Behavior 0), any other type, and a block that is no looper: held back."""
    u = unit(dict(fs5=1), **kw)
    u.send(FS5, PRESS)
    assert u.log == []


@pytest.mark.parametrize('then', ((HOLD, RELEASE), (RELEASE,)), ids=('held', 'tapped'))
@pytest.mark.parametrize('to', ('function', 'customize'))
def test_mode_changed(unit, to, then):
    """The mode changed while the switch is held (FS Mode on another one's hold, MODE, MIDI): its press is dropped, as in the new mode it
    would choose a preset or a bank; the release alone goes on, as after a hold. The next press is the new mode's."""
    u = unit(dict(fs5=1))
    u.send(FS5, PRESS)
    at, value = (LAYOUT + 4 + 2 * 4, 0xe) if to == 'function' else (CTRL + 0x8f, 1)
    u.m.u8(at, value)
    for kind in then:
        u.send(FS5, kind)
    assert u.log == [(FS5, RELEASE)] and u.did() == {}
    u.send(FS5, PRESS)
    assert u.log[1:] == [(FS5, PRESS)]


def test_command_changed(unit):
    """Still a Stomp footswitch, but its hold is the stock's now: the hold replays the press, the release follows."""
    u = unit(dict(fs5=1))
    u.send(FS5, PRESS)
    u.m.stub(FN['momentary'], lambda m: m.reg('r0', 1))
    u.send(FS5, HOLD)
    u.send(FS5, RELEASE)
    assert u.log == [(FS5, PRESS), (FS5, RELEASE)] and u.did() == {}


def test_other_events(unit):
    """TAP, MODE, FS6, the toe switch (0x2c), touches and other codes pass through."""
    u = unit({f'fs{n}': 1 for n in SWITCHES})
    codes = (0x25, 0x2b, 0x2c, 0x14, 0x05, 0x1f)
    for code in codes:
        for kind in (PRESS, HOLD, RELEASE):
            u.send(code, kind)
    assert u.log == [(code, kind) for code in codes for kind in (PRESS, HOLD, RELEASE)]


@pytest.mark.parametrize('time', range(7))
@pytest.mark.parametrize('k', (4, 11, 12))
def test_hold_time(unit, time, k):
    """The firmware's own footswitch loop, every 10 ms: a hold at Hold Time, of every footswitch and the toe switch."""
    u = unit(dict(time=time))
    down = [True]
    u.m.stub(0x28156868, lambda m: m.reg('r0', int(down[0] and m.reg('r0') == k)))
    events = []

    def post(m):
        code, kind = m.read(m.reg('r0') + 1, 1)[0], m.u32(m.reg('r0') + 4)
        events.append((code, kind, turn))
        if kind == PRESS:                       # as the event reaches lp_event: the setting is read there
            m.write(ids.STORE + 40 * 57 + 36, bytes(4))
    u.m.stub(0x2808b668, post)
    turn = -1
    u.send(0x20 + k, PRESS)
    for turn in range(130):
        u.m.call(0x2808b7e1)
    us = 400_000 + 100_000 * time
    assert events == [(0x20 + k, PRESS, 0), (0x20 + k, HOLD, us // 10_000)]
    down[0] = False
    turn = 130
    u.m.call(0x2808b7e1)
    assert events[2:] == [(0x20 + k, RELEASE, 130)]


def test_hold_time_stock(unit):
    """Before the first press: the stock's 1 s."""
    u = unit()
    assert u.m.u32(u.va + u.sym['lp_hold_us']) == 999_999


def test_blink(unit):
    """The ring back after 600 ms, from the footswitch loop; one that stock code changed since stays so; only a lit ring blinks."""
    u = unit(dict(fs5=9, fs4=9))
    u.m.stub(0x28156868, lambda m: m.reg('r0', 0))
    u.hold_switch()
    u.now += 599_999
    u.m.call(0x2808b7e1)
    assert u.led(4) == (6, 240)
    u.now += 1
    u.m.call(0x2808b7e1)
    assert u.led(4) == (2, 500)
    u.send(FS5, PRESS)
    u.send(FS5, HOLD)
    u.m.u8(LEDS + 12 * 4 + 1, 1)                # off since
    u.send(0x23, PRESS)
    u.send(0x23, HOLD)                          # another one's ends it
    assert u.led(4) == (1, 500) and u.led(3) == (6, 240)
    u.now += 600_000
    u.m.call(0x2808b7e1)
    assert u.led(3) == (2, 500)
    calls = len(u.m.calls(FN['clock']))
    u.m.call(0x2808b7e1)
    assert len(u.m.calls(FN['clock'])) == calls
    u.send(FS5, PRESS)
    u.send(FS5, HOLD)                           # its ring is off
    assert u.led(4) == (1, 500)


def midi(u, cc, value=127):
    """A CC through the firmware's receive, then the UI task's turn."""
    u.m.u32(ids.STORE + 40 * 9 + 12, 1)
    u.m.write(EVENT + 0x100, bytes(8) + bytes([1, cc, value, 0]))
    u.m.call(0x280c8721, EVENT + 0x100)


def ui_turn(u):
    u.m.call(0x280c7a99)
    assert u.held == 0


@pytest.mark.parametrize('function,want', ((0, None), (1, {}), (3, dict(bank_down=1)), (4, dict(preset_set=11)), (9, dict(exp_set=1)),
                                           (10, dict(view=7, panel=8))))
@pytest.mark.parametrize('n', (13, 17))
def test_midi(unit, n, function, want):
    """MIDI CC 20..24: a press of FS13..FS17 in the UI task, whatever the value; Stomp and TogglEXP toggle, for the others the CC
    drives its assignments as well."""
    u = unit({f'fs{n}': function})
    u.m.u8(CTRL + 0x41, 1)
    midi(u, n + 7, 0)
    driven = u.m.calls(FN['control'])
    assert len(driven) == (function not in (1, 9)) and len(u.m.calls(FN['post'])) == 1 and set(u.did()) <= {'control'}
    assert u.m.calls(FN['post'])[0][0] == 0x281b8854 and u.m.calls(FN['leave'])[0][0] == 0x55
    ui_turn(u)
    did = u.did()
    assert len(did.pop('control')) == 1
    if want is None:
        assert did == {} and len(u.m.calls(FN['tuner_toggle'])) == 1
    else:
        check(did, want)
    before = len(u.m.calls(FN['take']))
    ui_turn(u)                                  # taken once
    assert before == len(u.m.calls(FN['take'])) == 1


def test_midi_queue(unit):
    """Presses in a row, round the queue's end, one after the other; while a preset loads none is taken; other CCs are the stock's."""
    u = unit(dict(fs13=6, fs14=4))
    for _ in range(12):
        for cc in (20, 21, 20):
            midi(u, cc)
        ui_turn(u)
    assert len(u.did()['snap_set']) == 24 and len(u.did()['preset_set']) == 12
    u.preset_loads = 1
    midi(u, 20)
    u.preset_loads = 0
    ui_turn(u)
    assert len(u.did()['snap_set']) == 24
    n = len(u.m.calls(FN['control']))
    posted = len(u.m.calls(FN['post']))
    for cc in (19, 25):
        midi(u, cc)
    assert [c[2] for c in u.m.calls(FN['control'])[n:]] == [19, 25] and len(u.m.calls(FN['post'])) == posted


def test_midi_stock_press(unit):
    """A stock footswitch code in the queue goes the stock's way: out of the tuner first."""
    u = unit(view=6)
    u.m.stub(0x28092934, lambda m: m.reg('r0', 0))
    u.m.write(0x281b87c0, b'\0\1')
    u.m.write(0x281b8780, bytes([0x23, 127]))
    ui_turn(u)
    assert u.did() == dict(view=[(0, u.did()['view'][0][1])], panel=[(1, u.did()['panel'][0][1])]) and u.m.calls(FN['take']) == []


def test_cc_names(unit):
    u = unit()
    m = u.m
    for name, digits in ((20, b'FS13'), (22, b'FS15'), (24, b'FS17'), (19, b'CC19'), (25, b'CC25'), (4, b'CC4'), (127, b'CC127')):
        m.write(OBJ, b'CC' + bytes(14))
        m.call(u.va + u.sym['lp_cc_text'] | 1, name, OBJ + 2)
        assert m.read(OBJ, 8).split(b'\0')[0] == digits


def test_label(unit):
    u = unit()
    seen = []
    u.m.stub(0x280cd804, lambda m: seen.append((m.reg('r0'), m.read(m.reg('r1'), 9).split(b'\0')[0])))
    u.m.write(OBJ + 0x40, b'MIDI In\0')
    u.m.write(OBJ, bytes(0x20))
    for node, cc in ((0, 0), (OBJ, 19), (OBJ, 20), (OBJ, 24), (OBJ, 25)):
        u.m.u32(OBJ + 0x14, cc)
        u.m.call(u.va + u.sym['lp_label'] | 1, 3, OBJ + 0x40, regs={'r5': node})
    assert seen == [(3, b'MIDI In'), (3, b'MIDI In'), (3, b'FootswIn'), (3, b'FootswIn'), (3, b'MIDI In')]
