"""floor_overlay feature looper (tools/patch_floor_looper.py, src/m4/floor/floor_looper.s) on both Floor bases (HELIX_FLOOR_HXF:
stock, HXTRA_FLOOR_BASE: HX Unbound Floor), as tests/test_looper.py for the HX Stomp: the built image's 1 Switch Looper
state machine in the emulator with the firmware's own tick, Play, Stop and so on, their messages to the DSP logged, beside the
base's: on the stock values the same in every state and gesture; Stop>Ply and DblPress on Release. Not covered: the unit."""
import itertools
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
import patch_floor_looper as lo  # noqa: E402
import patch_floor_virtual as vs  # noqa: E402
from floor_images import machine  # noqa: E402
from test_floor_menu import hx_pages, value_text  # noqa: E402
from test_floor_virtual import data_of  # noqa: E402

pytestmark = pytest.mark.firmware
L = 0x29f03000                                  # the looper object
TICK, SEND, GET, POST = 0x2807e9a2, 0x280c622c, 0x28150828, 0x28092fac
STATE, LOOP, UNDO, LISTENING, STARTED, ACTED, SECOND, OVERDUB_IN, WINDOW = 0x56, 0x60, 0x64, 0x65, 0x66, 0x67, 0x68, 0x6c, 0x74
STOPPED, PLAYING, RECORDING, OVERDUBBING, ONCE, ONCE_OVERDUB = 0, 1, 2, 3, 5, 6
PRESS, RELEASE, HOLD = 1, 2, 5
STOP_PLAY, DBL_PRESS = 'looper.stop_play', 'looper.dbl_press'


@pytest.fixture(scope='module', params=['stock', 'unbound'])
def images(request):
    """(the base's Entry 0, the built one)"""
    data = data_of(request.param)
    return kp.get_entry_swapped(data, 0), kp.get_entry_swapped(fo.overlay(data, ('long_press', 'looper', 'label_color')), 0)


class Looper:
    def __init__(self, m4emu, e0, stop_play=0, dbl_press=1):
        m = self.m = machine(m4emu, e0)
        word = 0
        for name, value in ((STOP_PLAY, stop_play), (DBL_PRESS, dbl_press)):
            sid, cid, bit, _ = ids.field(name)
            assert cid == 57
            word |= (value ^ next(s[3] for s in vs.LOOPER if s[0] == sid)) << bit
        m.write(ids.STORE + 40 * 57, struct.pack('<4I', 2, 57, 2, word))
        self.sent, self.ticks = [], 0
        m.stub(lo.LOOPER, lambda m: m.reg('r0', L))
        m.stub(SEND, lambda m: self.sent.append((self.ticks, m.reg('r0'))))
        m.stub(GET, lambda m: m.write(m.reg('r1'), bytes(8)))       # MIDI out of the looper: off
        m.stub(0x281474c0)
        m.stub(0x2813a450)
        for fn in (0x28156b00, 0x28156958, 0x28092fac, 0x28092f98):
            m.stub(fn)
        self.set()

    def set(self, state=STOPPED, loop=1, window=0, started=0, acted=0, second=0, undo=0, overdub=0):
        self.m.write(L, bytes(0x100))
        for off, v in ((STATE, state), (LOOP, loop), (STARTED, started), (ACTED, acted), (SECOND, second), (UNDO, undo), (LISTENING, 1),
                       (OVERDUB_IN, overdub)):
            self.m.u8(L + off, v)
        self.m.u32(L + WINDOW, window)
        self.sent.clear()

    def event(self, ev):
        self.m.call(lo.MACHINE | 1, 0x20, ev)

    def tick(self, n=1):
        for _ in range(n):
            self.ticks += 1
            self.m.call(TICK | 1, 0, L)

    def byte(self, off):
        return self.m.read(L + off, 1)[0]

    def seen(self):
        return self.m.read(L, 0x100), list(self.sent)


def test_settings(m4emu, images):
    m = machine(m4emu, images[1])
    assert any(p[-2:] == [s[0] for s in vs.LOOPER] for p in hx_pages(m))
    assert [[value_text(m, s[0], v) for v in (0, 1)] for s in vs.LOOPER] == [[b'Press', b'Release'], [b'Release', b'Stock']]


def test_stock_values(m4emu, images):
    """Press and Stock: every event in every state as in the base."""
    a, b = (Looper(m4emu, e0) for e0 in images)
    for state, loop, window, second, started, acted in itertools.product((0, 1, 2, 3, 5, 6), (0, 1), (0, 12), (0, 1), (0, 1), (0, 1)):
        for ev in (PRESS, RELEASE, HOLD, 3):
            for u in (a, b):
                u.set(state, loop, window, started, acted, second, undo=1)
                u.event(ev)
            assert a.seen() == b.seen(), (state, loop, window, second, started, acted, ev)


@pytest.mark.parametrize('held', (1, 30))
def test_release_plays(m4emu, images, held):
    """Stop>Ply on Release: nothing at the press, the stock's Play at the release, and no overdub after it."""
    stock, u = Looper(m4emu, images[0]), Looper(m4emu, images[1], stop_play=1)
    stock.event(PRESS)
    play = [s for _, s in stock.sent]
    u.event(PRESS)
    assert u.sent == [] and u.byte(STATE) == STOPPED
    u.tick(held)
    assert u.sent == []
    u.event(RELEASE)
    assert [s for _, s in u.sent] == play and u.byte(STATE) == PLAYING
    u.tick(40)
    assert u.byte(OVERDUB_IN) == 0 and [s for _, s in u.sent] == play


def test_hold_clears(m4emu, images):
    """... and a hold clears the loop without playing it, its release plays nothing."""
    u = Looper(m4emu, images[1], stop_play=1)
    u.event(PRESS)
    u.tick(50)
    u.event(HOLD)
    u.event(RELEASE)
    stock = Looper(m4emu, images[0])
    stock.event(PRESS)
    play = stock.sent[0][1]
    assert u.byte(LOOP) == 0 and u.byte(STATE) == STOPPED and play not in [s for _, s in u.sent]


def test_double_press_stops(m4emu, images):
    """... and a quick second press stops, as the stock's."""
    u = Looper(m4emu, images[1], stop_play=1)
    for ev in (PRESS, RELEASE, PRESS):
        u.event(ev)
        u.tick(3)
    assert u.byte(STATE) == STOPPED and u.byte(LOOP) == 1 and u.byte(SECOND) == 1
    u.event(RELEASE)
    assert u.byte(STATE) == STOPPED and u.byte(SECOND) == 0


@pytest.mark.parametrize('change', (dict(state=PLAYING), dict(state=RECORDING), dict(loop=0)))
@pytest.mark.parametrize('ev', (RELEASE, HOLD))
def test_changed_while_held(m4emu, images, change, ev):
    """Started by MIDI, or cleared by a preset change, while the footswitch is down: the rest is the stock's."""
    a, b = Looper(m4emu, images[0]), Looper(m4emu, images[1], stop_play=1)
    b.event(PRESS)
    for u in (a, b):
        u.set(**change, window=5, started=1, acted=1)
        u.event(ev)
    assert a.seen() == b.seen()


@pytest.mark.parametrize('dbl_press', (0, 1))
def test_double_press_gap(m4emu, images, dbl_press):
    """A press of 10 ticks on a playing loop, a second press k ticks after its release: on Release it stops up to the overdub, 21 ticks; the
    stock stops only within 20 ticks of the first press."""
    u = Looper(m4emu, images[1], dbl_press=dbl_press)
    stops = []
    for k in range(1, 26):
        u.set(state=PLAYING)
        u.event(PRESS)
        u.tick(10)
        u.event(RELEASE)
        u.tick(k)
        armed = u.byte(OVERDUB_IN)
        u.event(PRESS)
        if u.byte(STATE) == STOPPED:
            stops.append(k)
            assert armed and u.byte(OVERDUB_IN) == 0
    assert stops == list(range(1, 21 if dbl_press == 0 else 10))


@pytest.mark.parametrize('k', (1, 20))
def test_both_on_release(m4emu, images, k):
    """Stop>Ply and DblPress on Release together: the release that plays the loop opens the double-press window too, so a second
    press within it stops the loop just started; without one it plays on, with no overdub."""
    u = Looper(m4emu, images[1], stop_play=1, dbl_press=0)
    for again in (True, False):
        u.set()
        u.event(PRESS)
        assert u.sent == [] and u.byte(STATE) == STOPPED
        u.tick(30)                              # the press's own window has closed
        assert u.m.u32(L + WINDOW) == 0
        u.event(RELEASE)
        assert u.byte(STATE) == PLAYING and len(u.sent) == 1 and u.m.u32(L + WINDOW) == 21
        u.tick(k)
        if again:
            u.event(PRESS)
            assert u.byte(STATE) == STOPPED and u.byte(LOOP) == 1
        else:
            u.tick(40)
            assert u.byte(STATE) == PLAYING and u.m.u32(L + WINDOW) == 0 and len(u.sent) == 1


@pytest.mark.parametrize('kw', (dict(state=STOPPED), dict(state=RECORDING), dict(state=OVERDUBBING), dict(state=ONCE),
                                dict(state=ONCE_OVERDUB), dict(state=PLAYING, second=1), dict(loop=0)))
def test_other_releases(m4emu, images, kw):
    """DblPress on Release: only a release that finds the loop playing, not of the press that stopped, opens the window."""
    a, b = Looper(m4emu, images[0]), Looper(m4emu, images[1], dbl_press=0)
    for u in (a, b):
        u.set(**kw)
        u.event(RELEASE)
    assert a.seen() == b.seen()
