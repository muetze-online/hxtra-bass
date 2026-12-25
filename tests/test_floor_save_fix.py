"""floor_overlay feature save_fix (tools/patch_floor_save_fix.py, src/m4/floor/floor_save_fix.s) on both Floor bases, as
tests/test_save_fix.py on the Stomp: the stock save's snapshot capture 0x280dbd18 stores what its stack held when the read of a
controller's value fails, and the preset writer then drops the value; with the feature it stores nil.
The built image's own Entry 0 runs in the emulator: the capture, the module, the settings' read with an ID it does not keep, the
conversion and the memcpy are real; the other functions the capture calls are bx lr, a block parameter's read is
stubbed to fail as 0x2813aab8 does (0 returned, nothing written).
Not covered: a save on the unit (muetze's test). Checked 2026-12-23."""
import struct

import pytest

import floor_images as fi
import patch_floor_save_fix as sf
from test_floor_mirror import machine

pytestmark = pytest.mark.firmware
CASES = [('stock', 'save_fix'), ('stock', 'click,save_fix,blocks_off,long_press,edit_keep'), ('unbound', 'save_fix'),
         ('unbound', 'save_fix,long_press,edit_keep')]
CAPTURE_END = 0x280dc060
CONVERT, MEMCPY = 0x28148568, 0x281564a4
CONTROLLER_TABLE_GET, NOT_IN_SETTINGS = 0x280a7948, 0x2809305c
MGR, TABLE = 0x29f00000, 0x29f10000
CURRENT, CONTROLLERS, SWITCHES, SNAPSHOT = 0x16d7, 0x16d5, 0x16d6, 0x2d4
REC_INDEX, REC_VALUE = 0x5c, 0x5d               # record of controller i in a snapshot
KIND, BLOCK, SETTING_ID = 0x28, 0x2c, 0x30      # controller entry (0x48 bytes): 0 a block parameter, 1 a setting (its ID)
GARBAGE = 0xee
GOOD = b'\x03' + struct.pack('<f', 0.5)


def calls(e0):
    """The functions the capture calls: its bl targets."""
    out = set()
    va = sf.CAPTURE
    while va < CAPTURE_END:
        h1, h2 = struct.unpack('<2H', fi.read(e0, va, 4))
        if h1 & 0xf800 == 0xf000 and h2 & 0xd000 == 0xd000:
            out.add(fi.target(e0, va))
        va += 4 if h1 >> 11 in (0x1d, 0x1e, 0x1f) else 2
    return out


def capture(m4emu, e0, kind, setting=0x17e, value=None, snapshot=0):
    """The record's 5 bytes after the capture of one controller; value: what the block parameter's read gives (None: it fails)."""
    m = machine(m4emu, e0)
    keep = {CONVERT, MEMCPY, sf.READ_SETTING, fi.target(e0, sf.VALUE_CALL), fi.target(e0, sf.SETTING_CALL)} - {sf.READ_VALUE}
    for fn in calls(e0) - keep - {CONTROLLER_TABLE_GET, NOT_IN_SETTINGS, sf.READ_VALUE}:
        m.stub(fn)
    for fn in (0x28109a84, 0x28109ce8):             # the log
        m.stub(fn, (lambda m: m.reg('r0', m.reg('r0'))))
    m.stub(NOT_IN_SETTINGS, lambda m: m.reg('r0', 0))
    m.stub(CONTROLLER_TABLE_GET, lambda m: m.reg('r0', TABLE))

    def read_value(m):
        if value is not None:
            m.write(m.reg('r3'), value)
        m.reg('r0', 0)
    m.stub(sf.READ_VALUE, read_value)
    m.write(MGR, bytes(0x2000))
    m.write(MGR + CURRENT, bytes([snapshot]))
    m.write(MGR + CONTROLLERS, b'\1')
    m.write(MGR + SWITCHES, b'\0')
    rec = MGR + SNAPSHOT * snapshot
    m.write(rec + REC_VALUE, b'\xc0' * 5)
    m.write(TABLE, bytes(0x48))
    m.write(TABLE + KIND, bytes([kind]))
    m.write(TABLE + BLOCK, struct.pack('<I', 3))
    m.write(TABLE + SETTING_ID, struct.pack('<H', setting))
    m.write(m4emu.STACK_TOP - 0x400, bytes([GARBAGE]) * 0x400)
    m.call(sf.CAPTURE, MGR)
    if kind == 0:
        (_, block, param, _), = m.calls(sf.READ_VALUE)
        assert (block, param) == (3, TABLE + SETTING_ID), "the read gets the capture's arguments"
    return m.read(rec + REC_VALUE, 5)


@pytest.mark.parametrize('name', ['stock', 'unbound'])
def test_stock_capture_stores_the_stack_when_the_read_fails(m4emu, name):
    e0 = fi.entry0(name)
    assert capture(m4emu, e0, 0) == bytes([GARBAGE]) * 5
    assert capture(m4emu, e0, 1)[0] == GARBAGE


@pytest.mark.parametrize('name, features', CASES)
def test_with_the_fix_a_failed_read_stores_nil(m4emu, name, features):
    e0 = fi.entry0(name, features)
    for snapshot in (0, 7):
        assert capture(m4emu, e0, 0, snapshot=snapshot) == bytes(5)
        assert capture(m4emu, e0, 1, snapshot=snapshot) == bytes(5)


@pytest.mark.parametrize('name, features', [('stock', ''), ('unbound', '')] + CASES)
def test_a_read_value_is_stored_with_and_without_the_fix(m4emu, name, features):
    assert capture(m4emu, fi.entry0(name, features), 0, value=GOOD) == GOOD


@pytest.mark.parametrize('name', ['stock', 'unbound'])
def test_only_the_two_calls_and_the_window_change(name):
    a, b = fi.entry0(name), fi.entry0(name, 'save_fix')
    assert len(a) == len(b)
    windows = [(sf.CODE_TOP - sf.ROOM, sf.CODE_TOP), (sf.VALUE_CALL, sf.VALUE_CALL + 4), (sf.SETTING_CALL, sf.SETTING_CALL + 4)]
    runs = fi.changed(a, b)
    assert runs and all(any(lo <= x and y <= hi for lo, hi in windows) for x, y in runs), runs
    assert (fi.target(a, sf.VALUE_CALL), fi.target(a, sf.SETTING_CALL)) == (sf.READ_VALUE, sf.READ_SETTING)


def test_another_image_is_refused():
    data = fi.fo.overlay(fi.base('stock') or pytest.skip('HELIX_FLOOR_HXF not set'), ['save_fix'])
    with pytest.raises(SystemExit, match="not the save's call"):
        sf.patch(data)
