"""floor_overlay feature midi_block (tools/patch_floor_midi.py, src/m4/floor/floor_midi.s) on both pinned Floor bases.

The image: the model and its place as test_floor_phones.py checks the Phones block's; its knobs go to controls the gain primitive
ignores. The M4: the built image's own Entry 0 in the emulator. Real code: the module, entered where the firmware is patched, and the
instructions it replays, up to the first call after them. Stubbed: the rest of the three patched functions, and the functions the module
calls (a block's info, its bypass, a parameter, the send), with a fake preset behind them. The messages as test_midi_block.py's on the
Stomp: a CC on each turn, a PC only on turning on, All on 16 channels, each load sends again, HX Edit's edit-buffer write
only what it changed, nothing before the boot has set the callbacks.
Not covered: the stock functions behind the stubs, the MIDI ports, the unit."""
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_floor_phones import (VARS, base, changed, check_model, check_needs, check_tables, knob_ways, kp, pair)  # noqa: E402
import patch_floor_midi as fmidi  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
TICK, GROUP, BOOTED = (va for va, *_ in fmidi.JUMPS)
MODEL, BLOCK, BYPASSED, PARAM, SEND = 0x28114a1c, 0x28148ccc, 0x2813a7ec, 0x2814a834, 0x28111190
LOCK = 0x281567e0
CTX, EVENT, PORT, GROUP_LOCK = 0x29f00000, 0x29f01000, 0x281803d0, 0x281f703c
CC, PC = 3, 5
RESCAN = 20                         # a full look once a second, at 20 looks a second
KNOBS = ('channel', 'type', 'number', 'on', 'off')


@pytest.fixture(scope='module', params=VARS)
def images(request):
    return pair(request.param, ['midi_block'])


# ------------------------------------------------------------------ the image
def test_only_its_entries_change(images):
    _, a, b = images
    assert changed(a, b) == [0, 4, 5] and a.b0 == b.b0


def test_the_model(images):
    check_model(images, fmidi)


def test_firmware_reads_the_tables(images):
    check_tables(images, fmidi)


def test_needs(images):
    check_needs(images, 'midi_block')


def test_the_knobs_reach_no_gain(images):
    """Each knob has its control of the left gain, 5..9; the gain itself is control 1 (and 0, 2, 3 are the primitive's too). The
    composite is the stock's Volume Pan Gain, with no other parameter set."""
    b = images[2].blob(fmidi.NAME)
    assert kp.entry4_blob.top_type(b) == fmidi.COMPOSITE
    assert knob_ways(b) == {k + 1: {(1, 5 + k)} for k in range(5)}


def test_other_bytes_at_a_site_are_refused(images):
    """The feature a second time: its model and its sites are taken."""
    with pytest.raises(SystemExit, match='already in this image'):
        fmidi.patch(images[2].data)


# ------------------------------------------------------------------ the module
class Unit:
    """The built image with a fake preset: blocks {position: [preset ID, on, {knob: value}]}."""

    def __init__(self, m4emu, e0, booted=True):
        self.m = m = machine(m4emu, e0)
        self.blocks, self.sent, self.rebuilding, self.scans, self.posts, self.floats = {}, [], None, 0, [], False
        m.stub(MODEL, lambda m: m.reg('r0', CTX))
        m.stub(BLOCK, self.block)
        m.stub(BYPASSED, self.bypassed)
        m.stub(PARAM, self.param)
        m.stub(SEND, self.send)
        m.stub(LOCK, None)
        # the rest of the three functions: what they expect of the replayed instructions, then their frame's end
        m.stub(TICK + 8, self.scan, code=bytes.fromhex('05b0bde8f083'))           # add sp, #0x14; pop.w {r4-r9, pc}
        m.stub(GROUP + 0xa, self.posted, code=bytes.fromhex('70bd'))              # pop {r4-r6, pc}
        m.stub(BOOTED + 8, self.callbacks, code=bytes.fromhex('38bd'))            # pop {r3-r5, pc}
        if booted:
            self.boot()

    def scan(self, m):
        assert m.reg('r3') == 0x28175ad8, "the scan's state"
        self.scans += 1

    def posted(self, m):
        assert m.calls(LOCK)[-1][0] == GROUP_LOCK
        self.posts.append(m.read(m.reg('r4'), 2))

    def callbacks(self, m):
        assert (m.reg('r5'), m.reg('r0'), m.reg('r4')) == (GROUP_LOCK, GROUP_LOCK, self.given)

    def boot(self, callbacks=0x28001235):
        self.given = callbacks
        self.m.call(BOOTED, callbacks)

    def post(self, group, code):
        self.m.write(EVENT, struct.pack('<BB18x', group, code))
        self.m.call(GROUP, EVENT)
        assert self.posts[-1] == bytes([group, code]), 'the stock post gets every event'

    def load(self):
        self.post(1, 6)

    def block(self, m):
        assert m.reg('r0') == CTX and m.reg('r1') < 40
        if self.rebuilding:
            self.rebuilding()
            m.reg('r0', -51)
            return
        b = self.blocks.get(m.reg('r1'))
        if b is None:
            m.reg('r0', -1)
            return
        m.write(m.reg('r2'), b'\1' + struct.pack('<H', b[0]) + b'\xee' * 0x31)
        m.reg('r0', 0)

    def bypassed(self, m):
        b = self.blocks.get(m.reg('r1'))
        if b:
            m.write(m.reg('r2'), bytes([not b[1]]))
        m.reg('r0', 0)

    def param(self, m):
        by, index = struct.unpack('<iI', m.read(m.reg('r2'), 8))
        assert by == -2 and m.read(m.reg('r2') + 8, 0x28) == bytes(0x28) and m.stack_args(2) == [0, 0]
        value = self.blocks[m.reg('r1')][2][KNOBS[index]]
        m.write(m.reg('r3'), b'\3' + struct.pack('<f', value) if self.floats else b'\2' + struct.pack('<I', value))
        m.reg('r0', 0)

    def send(self, m):
        assert m.reg('r0') == PORT
        msg = m.read(m.reg('r1'), 16)
        assert not any(msg[1:8]) and not any(msg[11:])
        self.sent.append((msg[0], msg[8] + 1, msg[9], msg[10]))

    def ticks(self, n=5):
        """n runs of the key task's loop, 10 ms each (5 make one look) -> the messages sent [(kind, channel, d1, d2)]."""
        self.sent, scans = [], self.scans
        for _ in range(n):
            self.m.call(TICK)
        assert self.scans == scans + n, 'the stock scan runs each time'
        return self.sent

    def looked_at(self, looks=1):
        self.m.log.clear()
        self.ticks(5 * looks)
        return [regs[1] for regs in self.m.calls(BLOCK)]


def knobs(channel=1, type=0, number=20, on=127, off=0):
    return dict(channel=channel, type=type, number=number, on=on, off=off)


def midi(on=True, **kw):
    return [fmidi.PRESET_ID, on, knobs(**kw)]


@pytest.fixture
def unit(m4emu, images):
    return Unit(m4emu, images[2].e0)


def test_cc_on_load_and_on_each_turn(unit):
    unit.blocks[3] = midi(channel=2, number=64, on=100)
    unit.blocks[3][2].update(on=100, off=5)
    assert unit.ticks(4) == [] and unit.ticks(1) == [(CC, 2, 64, 100)], 'a look every 50 ms'
    assert unit.ticks() == [], 'nothing while it stays on'
    unit.blocks[3][1] = False
    assert unit.ticks() == [(CC, 2, 64, 5)]
    unit.blocks[3][1] = True
    assert unit.ticks() == [(CC, 2, 64, 100)]


def test_values_as_floats(unit):
    """A float (a controller or a snapshot may leave one) goes out as the nearest whole number."""
    unit.floats = True
    unit.blocks[3] = midi(channel=16, number=63.6)
    assert unit.ticks() == [(CC, 16, 64, 127)]


def test_nothing_until_the_boot_has_set_the_callbacks(m4emu, images):
    u = Unit(m4emu, images[2].e0, booted=False)
    u.blocks[3] = midi()
    assert u.ticks(5 * RESCAN) == []
    u.boot(0)
    assert u.ticks(5 * RESCAN) == [], 'callbacks taken away are none'
    u.blocks[3] = midi(number=64, on=90)            # the boot's preset, which posts no {1,6}
    u.blocks[3][2]['on'] = 90
    u.boot()
    assert u.ticks() == [(CC, 1, 64, 90)] and u.ticks(5 * RESCAN) == []


def test_pc_only_on_turning_on(unit):
    unit.blocks[12] = midi(False, type=1, number=7)
    assert unit.ticks() == []
    unit.blocks[12][1] = True
    assert [m[:3] for m in unit.ticks()] == [(PC, 1, 7)]
    unit.blocks[12][1] = False
    assert unit.ticks() == []


def test_all_channels(unit):
    unit.blocks[5] = midi(channel=0, number=1)
    assert unit.ticks() == [(CC, c, 1, 127) for c in range(1, 17)]


def test_every_load_sends_again_once(unit):
    unit.blocks[3], unit.blocks[38] = midi(number=64), midi(False, number=65)
    assert unit.ticks() == [(CC, 1, 64, 127), (CC, 1, 65, 0)]
    unit.load()
    unit.load()
    assert unit.ticks() == [(CC, 1, 64, 127), (CC, 1, 65, 0)] and unit.ticks(5 * RESCAN) == []


def test_a_look_in_the_middle_of_a_load_sends_nothing(unit):
    """The stock's load posts {1,5}, swaps the preset, then posts {1,6}: a look in between already finds the new preset's block."""
    unit.blocks[8] = midi(number=21)
    assert len(unit.ticks()) == 1
    unit.post(1, 5)
    unit.blocks = {3: midi(number=64)}
    assert unit.looked_at(RESCAN) == [] and unit.sent == []
    unit.load()
    assert unit.ticks() == [(CC, 1, 64, 127)] and unit.ticks(5 * RESCAN) == []


def test_a_failed_load_lets_the_looks_go_on(unit):
    unit.blocks[3] = midi()
    unit.ticks()
    unit.post(1, 5)
    unit.blocks[3][1] = False
    assert unit.ticks() == []
    unit.post(1, 7)
    assert unit.ticks() == [(CC, 1, 20, 0)]


def test_other_events_send_nothing(unit):
    unit.blocks[3] = midi()
    unit.ticks()
    for group, code in ((1, 3), (1, 7), (1, 8), (3, 0x0f), (3, 0x13), (2, 0x10), (4, 0x10), (6, 1), (0, 0), (0xff, 0xff)):
        unit.post(group, code)
        assert unit.ticks() == [], (group, code)
        unit.blocks[3][1] ^= True
        assert len(unit.ticks()) == 1, ('the looks go on', group, code)
        unit.blocks[3][1] ^= True
        unit.ticks()


@pytest.mark.parametrize('end', (0x11, 0x12))
def test_an_edit_buffer_write_sends_only_what_it_changed(unit, end):
    unit.blocks[3], unit.blocks[8] = midi(), midi(number=21)
    assert len(unit.ticks()) == 2
    unit.post(3, 0x10)
    assert unit.looked_at(RESCAN) == [], 'no look while it rebuilds'
    unit.blocks[3][1] = False
    unit.post(3, end)
    assert unit.ticks() == [(CC, 1, 20, 0)] and unit.ticks(5 * RESCAN) == []


def test_a_look_under_way_when_the_write_begins_keeps_what_it_knew(m4emu, images):
    """The write's {3,0x10} comes from another task in the middle of a look, whose lookups then fail at blocks that stay."""
    u = Unit(m4emu, images[2].e0)
    u.blocks[3], u.blocks[8] = midi(), midi(number=21)
    assert len(u.ticks()) == 2
    code, sym = fmidi.assemble(fmidi.SRC, f'.equ MIDI_PID, {fmidi.PRESET_ID}\n')
    writing = (u.m.u32(GROUP + 4) & ~1) - sym['fm_group'] + sym['fm_data'] + 5 + 2 * 40
    assert u.m.read(writing - sym['fm_data'] - 5 - 2 * 40 + sym['fm_tick'], 8) == code[sym['fm_tick']:][:8]
    u.rebuilding = lambda: u.m.write(writing, b'\1')
    assert u.ticks() == []
    u.rebuilding = None
    u.post(3, 0x11)
    assert u.ticks(5 * RESCAN) == []


def test_which_positions_are_looked_at(unit):
    """All 40 at once and once a second; between, only a MIDI block's."""
    every = list(range(40))
    unit.blocks[1] = [517, True, knobs()]
    assert unit.looked_at() == every and unit.looked_at(RESCAN - 1) == [] and unit.looked_at() == every
    unit.blocks[12] = midi(number=9)
    assert unit.ticks(5 * RESCAN) == [], 'an added block is found within a second, and sends nothing'
    assert unit.looked_at(2) == [12, 12]
    del unit.blocks[12]
    assert unit.looked_at(2) == [12], 'a removed one is let go'
    unit.blocks[30] = midi(number=5)
    unit.load()
    assert unit.ticks() == [(CC, 1, 5, 127)], 'after a load at once'


def test_a_block_placed_sends_nothing_until_it_turns(unit):
    """As on the HX Stomp (#328): the model browser places the block as its cursor lands on it, with Num 0 and On 127, a Bank
    Select (CC 0) of 127."""
    unit.looked_at()
    unit.blocks[12] = midi(number=0)
    assert unit.ticks(5 * RESCAN) == [], 'not at the next full look, nor the looks after'
    assert unit.looked_at() == [12], 'yet looked at as a MIDI block'
    unit.blocks[12][2]['number'] = 9
    unit.blocks[12][1] = False
    assert unit.ticks() == [(CC, 1, 9, 0)]
    unit.blocks[12][1] = True
    assert unit.ticks() == [(CC, 1, 9, 127)]


def test_the_browser_passing_over_the_model_sends_nothing(unit):
    unit.looked_at()
    for _ in range(3):                  # the cursor onto MIDI, off to the next model, and back
        unit.blocks[12] = midi(number=0)
        assert unit.ticks(5 * RESCAN) == []
        unit.blocks[12] = [517, True, knobs(number=0)]
        assert unit.ticks(5 * RESCAN) == []


def test_a_block_placed_sends_when_a_preset_loads_with_it(unit):
    unit.looked_at()
    unit.blocks[12] = midi(number=9)
    assert unit.ticks(5 * RESCAN) == []
    unit.load()                         # saved, then loaded again
    assert unit.ticks() == [(CC, 1, 9, 127)]


@pytest.mark.parametrize('preset_id', (380, 517, 519, 518 & 0xff, 518 + 0x100, 0))
def test_other_blocks_send_nothing(unit, preset_id):
    unit.blocks[1] = [preset_id, True, knobs()]
    assert unit.ticks(5 * RESCAN) == []


def test_the_replayed_starts_are_the_stocks():
    """The three sites' stock bytes, and what the module does in their place, on the stock image: test_floor_midi's stubs check the
    registers; here that the jumps end before the next instruction the rest needs."""
    import patch_floor_mirror as pm
    e0 = kp.get_entry_swapped(base('stock'), 0)
    for va, want, *_ in fmidi.JUMPS:
        assert e0[pm.offset(e0, va, 8):][:8].hex() == want
    at = pm.offset(e0, GROUP + 8, 4)
    from firmware import branch_target
    assert branch_target(GROUP + 6, e0[at - 2:at + 2]) == LOCK and e0[at + 1] & 0xf8 == 0xf8, 'the lock call the module makes itself'
