"""floor_overlay feature blocks_off (tools/patch_floor_blocks_off.py, src/m4/floor/floor_blocks_off.s) on both Floor bases, as
tests/test_blocks_off.py on the Stomp: the Metronome loads off and snapshots leave it alone.
The built image's own Entry 0 runs in the emulator from what each of the six stock calls now goes to; the functions the module
asks and the ones it goes on into are stubbed, the colour lookup is the image's own (with click's hook). The stock code
around the six calls is checked by its bytes and calls.
Not covered: a preset load, a snapshot, the menu on the unit (muetze's test). Checked 2026-12-30."""
import struct

import pytest

import floor_images as fi
import patch_floor_blocks_off as bo
import patch_floor_click as click
from test_floor_mirror import machine

pytestmark = pytest.mark.firmware
CASES = ['click,blocks_off', 'click,gate_sidechain,long_press,save_fix,blocks_off,edit_keep,label_color']
GRAPH, BLOCK_INFO, BYPASSED, COLOUR, RGB = 0x28114a1c, 0x28148ccc, 0x2813a7ec, 0x28147a14, 0x2808ad58
APPLY_AT, NODE_AT, STORED_NODE_AT, SELECT_AT, PAINT_AT, TURN_AT = (site for site, *_ in bo.SITES)
REC, NODE, LIST = 0x29f00000, 0x29f00400, 0x29f00800
GRAPH_OBJ, HANDLE, METRONOME_CATEGORY = 0x1234, 7, 0x19
CLICK = click.PRESET_ID
OTHERS = (181, 380, 382, 0, 0x10000 + CLICK, -1)
STORE_OBJ, PACKED, STORE, SWITCH = 0x280928d4, 0x280c2194, 0x29f10000, 7     # the footswitches' object, a packed record's reader
LIT = b'\x06\xff\x00'


class Unit:
    """blocks: {block: (preset ID, on)}; info_fails: BLOCK_INFO returns -1."""

    def __init__(self, m4emu, e0):
        self.e0, self.m, self.blocks, self.info_fails, self.output = e0, machine(m4emu, e0), {HANDLE: (CLICK, False)}, False, 0
        m = self.m
        m.stub(GRAPH, lambda m: m.reg('r0', GRAPH_OBJ))
        m.stub(BLOCK_INFO, self.info)
        m.stub(BYPASSED, self.bypassed)
        m.stub(COLOUR, lambda m: (m.u8(m.reg('r3'), METRONOME_CATEGORY), m.reg('r0', 0)))
        for fn in (bo.APPLY, bo.LIST_ADD, bo.SET_BYPASS):
            m.stub(fn, lambda m: m.reg('r0', 0x77))
        m.stub(bo.IS_OUTPUT, lambda m: m.reg('r0', self.output))
        m.write(m4emu.STACK_TOP - 0x400, b'\xb5' * 0x400)       # a stale stack, which a lookup's output must not keep

    def info(self, m):
        assert (m.reg('r0'), m.read(m.reg('r2'), 0x34)) == (GRAPH_OBJ, bytes(0x34)), 'its output is clear'
        if m.reg('r1') in self.blocks:
            m.write(m.reg('r2') + 1, struct.pack('<I', self.blocks[m.reg('r1')][0] & 0xffffffff))
        m.reg('r0', -1 if self.info_fails else 0)

    def bypassed(self, m):
        assert (m.reg('r0'), m.read(m.reg('r2'), 1)) == (GRAPH_OBJ, b'\0')
        m.u8(m.reg('r2'), int(not self.blocks[m.reg('r1')][1]))
        m.reg('r0', 0)

    def at(self, site, *args):
        """What the call at site does with args: r0."""
        self.m.log.clear()
        return self.m.call(fi.target(self.e0, site), *args)


@pytest.fixture(params=['stock', 'unbound'])
def base(request):
    return request.param


@pytest.fixture(params=CASES, ids=('alone', 'with others'))
def unit(request, m4emu, base):
    return Unit(m4emu, fi.entry0(base, request.param))


def record(typ, pid, on):
    rec = bytearray(0x122)
    rec[0], rec[0xf] = typ, on
    struct.pack_into('<I', rec, 6, pid & 0xffffffff)
    return bytes(rec)


def test_a_metronome_saved_on_is_applied_off(unit):
    for typ, pid, on, want in [(6, CLICK, 1, 0), (6, CLICK, 0, 0), (7, CLICK, 1, 1)] + [(6, pid, 1, 1) for pid in OTHERS]:
        rec = record(typ, pid, on)
        unit.m.write(REC, rec)
        assert unit.at(APPLY_AT, 0x11, 0x22, REC) == 0x77
        assert [r[:3] for r in unit.m.calls(bo.APPLY)] == [(0x11, 0x22, REC)], 'the stock call, with its arguments'
        assert unit.m.read(REC, len(rec)) == rec[:0xf] + bytes([want]) + rec[0x10:], (typ, pid)


def node(unit, typ=1, lit=1, at=NODE_AT):
    raw = bytearray(0x38)
    raw[9], raw[0x20], raw[0x21:0x24] = typ, lit, LIT
    struct.pack_into('<I', raw, 0xc, HANDLE)
    unit.m.write(NODE, raw)
    assert unit.at(at, LIST, NODE) == 0x77
    assert [r[:2] for r in unit.m.calls(bo.LIST_ADD)] == [(LIST, NODE)]
    return bytes(raw), unit.m.read(NODE, 0x38)


@pytest.mark.parametrize('at', [NODE_AT, STORED_NODE_AT])
def test_its_footswitch_comes_up_unlit_in_the_colour_a_press_leaves(unit, at):
    m = unit.m
    unlit = m.read(m.call(RGB, METRONOME_CATEGORY, 0), 3)
    assert unlit != m.read(m.call(RGB, METRONOME_CATEGORY, 1), 3) and unlit != LIT
    was, now = node(unit, at=at)
    assert now == was[:0x20] + b'\0' + unlit + was[0x24:]


def test_any_other_footswitch_stays_as_saved(unit):
    for typ, lit in ((2, 1), (1, 0)):
        was, now = node(unit, typ, lit)
        assert was == now and not unit.m.calls(BLOCK_INFO)
    for blocks, fails in [({HANDLE: (CLICK, True)}, False), ({}, False), ({HANDLE: (CLICK, False)}, True)] + [
            ({HANDLE: (pid, False)}, False) for pid in OTHERS]:
        unit.blocks, unit.info_fails = blocks, fails
        was, now = node(unit)
        assert was == now, blocks


def test_a_snapshot_leaves_it_alone_and_sets_any_other(unit):
    for on in (False, True):
        unit.blocks = {HANDLE: (CLICK, on)}
        assert unit.at(SELECT_AT, GRAPH_OBJ, HANDLE, 1, 4) == 0 and not unit.m.calls(bo.SET_BYPASS)
    for unit.blocks in [{}] + [{HANDLE: (pid, False)} for pid in OTHERS]:
        assert unit.at(SELECT_AT, GRAPH_OBJ, HANDLE, 1, 4) == 0x77
        assert unit.m.calls(bo.SET_BYPASS) == [(GRAPH_OBJ, HANDLE, 1, 4)]


@pytest.mark.parametrize('site', [PAINT_AT, TURN_AT])
def test_its_menu_has_no_snapshot_bypass(unit, site):
    assert unit.at(site, HANDLE, 1) == 1 and [r[:2] for r in unit.m.calls(bo.IS_OUTPUT)] == [(HANDLE, 1)]
    unit.blocks = {HANDLE: (OTHERS[0], False)}
    assert unit.at(site, HANDLE, 1) == 0
    unit.output = 1
    assert unit.at(site, HANDLE, 1) == 1 and not unit.m.calls(BLOCK_INFO)


def test_the_stock_code_around_the_calls(base):
    """The record is r2; the select's result is only tested for < 0; the paint's and the turn's Output test each guard the item: the
    paint goes on to draw knob 5 (0x280cde7c(4, 1)) with the text "Snapshot Bypass", the turn to the flag's setter
    0x280db14c(snapshots, block, on)."""
    e0 = fi.entry0(base)
    for site, fn, _, what in bo.SITES:
        assert fi.target(e0, site) == fn, what
    assert fi.read(e0, 0x280db33c, 2) == bytes.fromhex('041e'), 'subs r4, r0, #0 (then blt)'
    for site in (PAINT_AT, TURN_AT):
        assert fi.read(e0, site + 4, 2) == bytes.fromhex('0028'), 'cmp r0, #0 (then bne out)'
    assert fi.read(e0, 0x280acef8, 4) == bytes.fromhex('0420 0121') and fi.target(e0, 0x280acefc) == 0x280cde7c
    text = struct.unpack('<I', fi.read(e0, 0x280ad170, 4))[0]
    assert fi.read(e0, text, 15) == b'Snapshot\nBypass'
    assert fi.target(e0, 0x280ae88a) == 0x280db14c


def test_it_needs_the_metronome(base):
    with pytest.raises(SystemExit, match='needs the feature click'):
        fi.entry0(base, 'blocks_off')


def test_only_the_calls_and_the_window_change(base):
    runs = fi.changed(fi.entry0(base, 'click'), fi.entry0(base, 'click,blocks_off'))
    windows = [(bo.CODE_TOP - bo.ROOM, bo.CODE_TOP)] + [(site, site + 4) for site, *_ in bo.SITES]
    assert runs and all(any(lo <= x and y <= hi for lo, hi in windows) for x, y in runs), runs


def test_a_stored_presets_packed_footswitch_comes_up_unlit(unit):
    """The stock function that takes a stored preset's packed record (0x280c2194), as a whole: header (its node count at +0x15), then a
    node of 0x2c bytes from +0x18, whose LED, type, colour, and block it copies."""
    m, rec = unit.m, bytearray(0x18 + 0x2c)
    rec[0x15], rec[0x18], rec[0x19], rec[0x1a:0x1d] = 1, 1, 1, LIT
    struct.pack_into('<I', rec, 0x2c, HANDLE)
    m.stub(STORE_OBJ, lambda m: m.reg('r0', STORE))
    for block, want in (((CLICK, False), b'\0' + m.read(m.call(RGB, METRONOME_CATEGORY, 0), 3)), ((OTHERS[0], False), b'\1' + LIT)):
        unit.blocks = {HANDLE: block}
        m.write(REC, bytes(rec))
        m.log.clear()
        assert m.call(PACKED, SWITCH, REC) == 0
        at = STORE + 0x1c0 * (SWITCH + 1)
        assert [r[:2] for r in m.calls(bo.LIST_ADD)] == [(STORE + 0x20 + 0x20 * SWITCH, at)]
        assert (m.read(at + 9, 1), struct.unpack('<I', m.read(at + 0xc, 4))[0], m.read(at + 0x20, 4)) == (b'\1', HANDLE, want), block
