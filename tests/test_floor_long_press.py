"""floor_overlay feature long_press (tools/patch_floor_long_press.py, src/m4/floor/floor_long_press.s) on the stock Floor base
(HELIX_FLOOR_HXF), alone and with every other feature, built through floor_overlay's main.

The image: the footswitch handler's vtable word on the module, the module in its window of the Entry 2 copy, the two settings'
labels, their page in HXtra's category, their range in the menu's table (texts the feature's), the value-text chain. The M4, the
built image's own Entry 0 in the emulator: the limits and value-text functions give the two settings 0..50, default 0, and "Off",
"FS1 Tuner" .. "FS11 PresetDn", the other features' texts still come; lp_event with the stock handler and the functions around
it stubbed: a bound Stomp footswitch's press is held back and replayed before its release when tapped, its hold runs the action
(the tuner as the stock TAP hold, Snapshot and Preset Up/Down round as the stock cases) and nothing reaches the stock handler but
its release; an unbound one, one in another function, a momentary one, one in Customize and one whose command is Snapshot or
Looper on Press/Hold pass through untouched; a touch hold of a held footswitch is swallowed.
Not covered: the stock hold event's timing and the actions on the unit (muetze's test)."""
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import m4asm  # noqa: E402
import patch_floor_long_press as lp  # noqa: E402
import patch_floor_menu as mn  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
from test_floor_menu import hx_pages, text_next, value_text, limits  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
ALL = ('click,dist_mix,auto_gain,di_blend,dsp_meter,dsp_browser,tap_color,bpm,tuner,gr,breathing_line,long_press,label_color,'
       'transient_shaper,screen_mirror')
CASES = ('long_press', ALL)
STORE = 0x284e80ac
CTRL, LAYOUT_T, EVENT, LOG = 0x29f03000, 0x29f04000, 0x29f06000, 0x29f07000
STUBS = dict(layout=0x280928cc, state=0x280928d4, momentary=0x280be1a8, cc=0x280928bc, cc_type=0x280a2b6c,
             cc_param=0x280a2c7c, is_view=0x28092920, tap_reset=0x280dd758, layer=0x28092b54, view=0x28092bac,
             snapshots=0x280928c4, snap_get=0x280dbbc0, snap_set=0x280db1ec, preset_get=0x281043d4, presets=0x281043c0,
             preset_set=0x28104484)
PRESS, RELEASE, HOLD = 1, 2, 5


def build(stock, path, names):
    argv, sys.argv = sys.argv, ['floor_overlay.py', stock, '-o', path, '--features', names]
    try:
        fo.main()
    finally:
        sys.argv = argv
    return kp.get_entry_swapped(kp.load_l6ia_from_any(path)[0], 0)


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """{features: Entry 0}, stock under ''"""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    out = {'': kp.get_entry_swapped(kp.load_l6ia_from_any(stock)[0], 0)}
    for names in CASES:
        out[names] = build(stock, str(tmp_path_factory.mktemp('floor') / 'out.hxf'), names)
    return out


def rd(e0, va, n):
    at = fm.offset(e0, va, n)
    return bytes(e0[at:at + n])


def module(e0):
    """(its address, symbols): from the vtable word."""
    _, sym = m4asm.assemble_module(lp.SRC)
    return (struct.unpack('<I', rd(e0, lp.HANDLER_SLOT, 4))[0] & ~1) - sym['lp_event'], sym


def test_text_table():
    assert lp.text(0) == b'Off' and lp.text(51) == b'Off'
    assert lp.text(1) == b'FS1 Tuner' and lp.text(7) == b'FS2 SnpshtUp' and lp.text(26) == b'FS7 Tuner'
    assert lp.text(50) == b'FS11 PresetDn' and max(len(lp.text(v)) for v in range(51)) < 16


def test_image(images):
    stock = images['']
    assert rd(stock, lp.HANDLER_SLOT, 4) == struct.pack('<I', lp.HANDLER | 1)
    code, sym = m4asm.assemble_module(lp.SRC)
    for names in CASES:
        e0 = images[names]
        va, _ = module(e0)
        assert lp.CODE_TOP - lp.ROOM <= va and va + len(code) <= lp.CODE_TOP
        assert rd(e0, va, sym['lp_else']) == bytes(code[:sym['lp_else']])
        for sid, label, _, _ in lp.SETTINGS:
            for table in lp.LABELS:
                assert rd(e0, table + lp.LABEL_LEN * sid, lp.LABEL_LEN).rstrip(b'\0') == label
        assert text_next(e0) == (va + sym['lp_text']) | 1
        before = struct.unpack('<I', rd(e0, va + sym['lp_else'], 4))[0]
        assert (before == 0) == (names == 'long_press')


@pytest.mark.parametrize('names', CASES)
def test_settings(m4emu, images, names):
    m = machine(m4emu, images[names])
    assert hx_pages(m)[-1] == [lp.SLOT1, lp.SLOT2]
    for sid in (lp.SLOT1, lp.SLOT2):
        done, types, (value, low, top, default) = limits(m, sid)
        assert done == 0 and types == [2, 2, 2, 2] and (value, low, top, default) == (0, 0, 50, 0)
        for v in (0, 1, 7, 25, 26, 50, 51):
            assert value_text(m, sid, v) == lp.text(v)
        assert value_text(m, sid, 50, size=5) == b'FS11'
    if names == ALL:                            # the others' texts still come: Tuner Activation, Breathing Type
        assert value_text(m, 125, 1) == b'Press' and value_text(m, 131, 0) == b'Off'


def unit(m4emu, e0, binding=0, slot=lp.SLOT1, function=2, momentary=0, customize=0, command=(0, 0), view=0, snapshot=3,
         preset=10, busy=0):
    """The emulated M4 for lp_event: the binding in slot, every switch's function `function`, the stock handler stubbed (its
    events logged as (code, type))."""
    m = machine(m4emu, e0)
    for sid in (lp.SLOT1, lp.SLOT2):
        m.write(STORE + 40 * sid + 8, struct.pack('<2I', 2, binding if sid == slot else 0))
    m.write(CTRL, bytes(0x100))
    m.u8(CTRL + 0x8f, customize)
    m.u8(CTRL + 0x97, busy)
    for k in range(12):
        m.u8(CTRL + 0x77 + k, 1)                # touched
    m.write(LAYOUT_T, bytes(0x40))
    for k in range(12):
        m.u8(LAYOUT_T + 4 + 2 * k, function)
    m.write(LOG, bytes(0x100))

    def handler(m):
        n = m.u32(LOG)
        ev = m.reg('r0')
        m.write(LOG + 4 + 8 * n, struct.pack('<2I', m.read(ev + 1, 1)[0], m.u32(ev + 4)))
        m.u32(LOG, n + 1)
    m.stub(lp.HANDLER, handler)
    values = dict(layout=LAYOUT_T, state=0x29f05000, momentary=momentary, cc=0x29f05100, is_view=int(view == 7),
                  snapshots=0x29f05200, snap_get=snapshot, presets=0x29f05300, preset_get=preset)
    for name, fn in STUBS.items():
        if name == 'cc_type':
            m.stub(fn, lambda m: m.reg('r0', command[0]))
        elif name == 'cc_param':
            m.stub(fn, lambda m: m.reg('r0', command[1]))
        else:
            m.stub(fn, lambda m, v=values.get(name, 0): m.reg('r0', v))
    return m


def send(m, e0, code, kind):
    m.write(EVENT, bytes([0, code, 0, 0]) + struct.pack('<I', kind))
    va, sym = module(e0)
    m.call(va + sym['lp_event'] | 1, EVENT, CTRL)


def passed(m):
    return [struct.unpack('<2I', m.read(LOG + 4 + 8 * i, 8)) for i in range(m.u32(LOG))]


def actions(m):
    return {name: len(m.calls(STUBS[name])) for name in ('tap_reset', 'layer', 'view', 'snap_set', 'preset_set')}


NONE = dict(tap_reset=0, layer=0, view=0, snap_set=0, preset_set=0)
FS5 = 0x24                                      # FS5: switch 4; binding values 21..25


@pytest.mark.parametrize('names', CASES)
@pytest.mark.parametrize('slot', (lp.SLOT1, lp.SLOT2))
def test_tap(m4emu, images, names, slot):
    """Tapped: nothing at the press, then press and release at the release."""
    e0 = images[names]
    m = unit(m4emu, e0, binding=21, slot=slot)
    send(m, e0, FS5, PRESS)
    assert passed(m) == [] and m.read(CTRL + 0x77 + 4, 1) == b'\0'
    send(m, e0, FS5, RELEASE)
    assert passed(m) == [(FS5, PRESS), (FS5, RELEASE)] and actions(m) == NONE
    send(m, e0, FS5, PRESS)                     # and again
    send(m, e0, FS5, RELEASE)
    assert passed(m)[2:] == [(FS5, PRESS), (FS5, RELEASE)]


@pytest.mark.parametrize('names', CASES)
@pytest.mark.parametrize('action,want', ((0, dict(NONE, tap_reset=1, layer=1, view=1)), (1, dict(NONE, snap_set=1)),
                                         (2, dict(NONE, snap_set=1)), (3, dict(NONE, preset_set=1)),
                                         (4, dict(NONE, preset_set=1))))
def test_hold(m4emu, images, names, action, want):
    """Held: the action, a touch hold swallowed, only the release reaches the stock handler."""
    e0 = images[names]
    m = unit(m4emu, e0, binding=21 + action)
    send(m, e0, FS5, PRESS)
    send(m, e0, FS5, HOLD)
    send(m, e0, FS5 - 0x20 + 0x14, HOLD)        # its touch hold
    assert actions(m) == want and passed(m) == [] and m.read(CTRL + 0x77 + 4, 1) == b'\0'
    send(m, e0, FS5, RELEASE)
    assert passed(m) == [(FS5, RELEASE)] and actions(m) == want
    if action == 0:
        assert m.calls(STUBS['layer'])[0][0] == 6 and m.calls(STUBS['view'])[0][0] == 7
    send(m, e0, FS5 - 0x20 + 0x14, HOLD)        # after the release a touch hold is the stock's again
    assert passed(m)[-1] == (FS5 - 0x20 + 0x14, HOLD)


@pytest.mark.parametrize('action,current,new', ((1, 3, 4), (1, 7, 0), (2, 3, 2), (2, 0, 7), (3, 10, 11), (3, 127, 0),
                                                (4, 10, 9), (4, 0, 127)))
def test_round(m4emu, images, action, current, new):
    e0 = images['long_press']
    m = unit(m4emu, e0, binding=21 + action, snapshot=current, preset=current)
    send(m, e0, FS5, PRESS)
    send(m, e0, FS5, HOLD)
    fn, obj = ('snap_set', 0x29f05200) if action < 3 else ('preset_set', 0x29f05300)
    assert m.calls(STUBS[fn]) and m.calls(STUBS[fn])[0][:2] == (obj, new)
    if action >= 3:                             # FS5 is no Up/Down place: the refresh flag, as the stock sets it
        assert m.read(CTRL + 0x69, 1) == b'\1'


def test_round_fs7(m4emu, images):
    """FS7 (switch 6, an Up/Down place in 8-switch mode, Stomp in 10-switch mode): Preset Up without the refresh flag."""
    e0 = images['long_press']
    m = unit(m4emu, e0, binding=26 + 3)
    send(m, e0, 0x26, PRESS)
    send(m, e0, 0x26, HOLD)
    assert m.calls(STUBS['preset_set'])[0][1] == 11 and m.read(CTRL + 0x69, 1) == b'\0'


def test_tuner_open(m4emu, images):
    e0 = images['long_press']
    m = unit(m4emu, e0, binding=21, view=7)
    send(m, e0, FS5, PRESS)
    send(m, e0, FS5, HOLD)
    assert actions(m) == NONE and passed(m) == []


def test_preset_busy(m4emu, images):
    e0 = images['long_press']
    m = unit(m4emu, e0, binding=24, busy=1)
    send(m, e0, FS5, PRESS)
    send(m, e0, FS5, HOLD)
    assert actions(m) == NONE


@pytest.mark.parametrize('names', ('long_press',))
@pytest.mark.parametrize('case', ('off', 'other switch', 'bank', 'momentary', 'customize', 'snapshot prs/hld',
                                  'looper prs/hld', 'binding 51'))
def test_stock(m4emu, images, names, case):
    """Everything passes through as it came, the hold too."""
    e0 = images[names]
    kw = {'off': dict(binding=0), 'other switch': dict(binding=1), 'bank': dict(binding=21, function=3),
          'momentary': dict(binding=21, momentary=1), 'customize': dict(binding=21, customize=1),
          'snapshot prs/hld': dict(binding=21, command=(15, 1)), 'looper prs/hld': dict(binding=21, command=(16, 1)),
          'binding 51': dict(binding=51)}[case]
    m = unit(m4emu, e0, **kw)
    for kind in (PRESS, HOLD, RELEASE):
        send(m, e0, FS5, kind)
    assert passed(m) == [(FS5, PRESS), (FS5, HOLD), (FS5, RELEASE)] and actions(m) == NONE


@pytest.mark.parametrize('command', ((15, 0), (16, 0), (3, 1)))
def test_command_latch(m4emu, images, command):
    """A Snapshot or Looper command on Press (Behavior 0), and any other type: held back as a block would be."""
    e0 = images['long_press']
    m = unit(m4emu, e0, binding=21, command=command)
    send(m, e0, FS5, PRESS)
    assert passed(m) == []


def test_mode_changed(m4emu, images):
    """The switch's function changed while held: the hold replays the press, the release follows."""
    e0 = images['long_press']
    m = unit(m4emu, e0, binding=21)
    send(m, e0, FS5, PRESS)
    m.u8(LAYOUT_T + 4 + 2 * 4, 0xe)
    send(m, e0, FS5, HOLD)
    send(m, e0, FS5, RELEASE)
    assert passed(m) == [(FS5, PRESS), (FS5, RELEASE)] and actions(m) == NONE


def test_other_events(m4emu, images):
    """Other switches, the toe switch (0x2c) and other codes pass through."""
    e0 = images['long_press']
    m = unit(m4emu, e0, binding=21)
    for code in (0x20, 0x2b, 0x2c, 0x14, 0x05):
        for kind in (PRESS, HOLD, RELEASE):
            send(m, e0, code, kind)
    assert len(passed(m)) == 15
