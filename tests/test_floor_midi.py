"""floor_overlay feature midi_block (tools/patch_floor_midi.py, src/m4/floor/floor_midi.s) on both pinned Floor bases.

The image: the model and its place as test_floor_phones.py checks the Phones block's; its knobs go to controls the gain primitive
ignores. The M4: the built image's own Entry 0 in the emulator. Real code: the module, entered where the firmware is patched, and the
instructions it replays, up to the first call after them. Stubbed: the rest of the three patched functions, and the functions the module
calls (a block's info, its bypass, a parameter, the send), with a fake preset behind them. What the block sends is midi_cases.py's,
the cases the HX Stomp's module passes too; here only what the Floor's own entries add.
Not covered: the stock functions behind the stubs, the MIDI ports, the unit."""
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from floor_images import machine, poked  # noqa: E402
from test_floor_phones import (VARS, base, changed, check_model, check_needs, check_tables, knob_ways, kp, pair)  # noqa: E402
import patch_floor_midi as fmidi  # noqa: E402
from midi_cases import *  # noqa: E402,F401,F403 - its tests run here
from midi_cases import CC, KNOBS, LOOKS, knobs, midi  # noqa: E402

pytestmark = pytest.mark.firmware
TICK, GROUP, BOOTED = (va for va, *_ in fmidi.JUMPS)
MODEL, BLOCK, BYPASSED, PARAM, SEND = 0x28114a1c, 0x28148ccc, 0x2813a7ec, 0x2814a834, 0x28111190
LOCK = 0x281567e0
CTX, EVENT, PORT, GROUP_LOCK = 0x29f00000, 0x29f01000, 0x281803d0, 0x281f703c
FLAG = 5 + 2 * 40                    # floor_midi.s: fm_data + WRITING
LOADS = 3                            # ... and the loads counted at {1,6}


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


def test_a_second_time_is_refused(images):
    with pytest.raises(SystemExit, match='already in this image'):
        fmidi.patch(images[2].data)


@pytest.fixture
def no_model(monkeypatch):
    """The patcher without its first step, the model: what it checks in Entry 0 comes after."""
    monkeypatch.setattr(fmidi.floor_block, 'add_block', lambda data, *a, **k: (data, None))


@pytest.mark.parametrize('va, n', [(va, len(want) // 2) for va, want, *_ in fmidi.JUMPS + fmidi.STOCK])
def test_other_bytes_at_a_site_are_refused(images, no_model, va, n):
    """Every place the module jumps from, calls or reads, by its last byte checked."""
    with pytest.raises(SystemExit, match=f'{va:#x} .* is not stock'):
        fmidi.patch(poked(images[1].data, va + n - 1), lambda *_: None)


def test_the_stocks_bytes_are_taken(images, no_model):
    fmidi.patch(images[1].data, lambda *_: None)


def test_another_composite_is_refused(images, monkeypatch):
    b0 = list(images[1].b0)
    b0[b0[b0[0x10] + 7 * (fmidi.COMPOSITE - 0x600000) + 3] + 20 + 6] += 1        # its member 1, a gain
    monkeypatch.setattr(fmidi.floor_block, 'blob0', lambda e5: b0)
    with pytest.raises(SystemExit, match='is not the stock Volume Pan Gain'):
        fmidi.patch(images[1].data)


# ------------------------------------------------------------------ the module
class Unit:
    """The built image with a fake preset (midi_cases.py)."""
    PID, OTHER = fmidi.PRESET_ID, 517

    def __init__(self, m4emu, e0, booted=True):
        self.m = m = machine(m4emu, e0)
        self.blocks, self.sent, self.failing, self.scans, self.posts, self.floats, self.during = {}, [], False, 0, [], False, {}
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

    def block(self, m):
        assert m.reg('r0') == CTX and m.reg('r1') < 40
        self.now('block', m)
        if self.failing:
            if self.failing == 'starts':
                self.raise_flag()
            m.reg('r0', -51)
            return
        b = self.blocks.get(m.reg('r1'))
        if b is None:
            m.reg('r0', -1)
            return
        m.write(m.reg('r2'), b'\1' + struct.pack('<H', b[0]) + b'\xee' * 0x31)
        m.reg('r0', 0)

    def now(self, call, m):
        """What another task does at this call of the look for a MIDI block, once"""
        if m.reg('r1') in self.blocks and call in self.during:
            self.during.pop(call)()

    def bypassed(self, m):
        self.now('bypassed', m)
        b = self.blocks.get(m.reg('r1'))
        if b:
            m.write(m.reg('r2'), bytes([not b[1]]))
        m.reg('r0', 0)

    def param(self, m):
        by, index = struct.unpack('<iI', m.read(m.reg('r2'), 8))
        assert by == -2 and m.read(m.reg('r2') + 8, 0x28) == bytes(0x28) and m.stack_args(2) == [0, 0]
        self.now('param', m)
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

    def raise_flag(self):
        """What {3,0x10} and {1,5} from another task do while a look runs."""
        self.data(FLAG, b'\1')

    def data(self, at, new=None):
        code, sym = fmidi.assemble(fmidi.SRC, f'.equ MIDI_PID, {fmidi.PRESET_ID}\n')
        start = (self.m.u32(GROUP + 4) & ~1) - sym['fm_group']
        assert self.m.read(start + sym['fm_tick'], 8) == code[sym['fm_tick']:][:8]
        if new is not None:
            self.m.write(start + sym['fm_data'] + at, new)
        return self.m.read(start + sym['fm_data'] + at, 1)[0]

    def looked_at(self, looks=1):
        self.m.log.clear()
        self.ticks(5 * looks)
        return [regs[1] for regs in self.m.calls(BLOCK)]


@pytest.fixture
def new_unit(m4emu, images):
    return lambda booted=True: Unit(m4emu, images[2].e0, booted)


@pytest.mark.parametrize('call', ('block', 'bypassed', 'param'))
@pytest.mark.parametrize('done', (False, True))
def test_a_preset_loaded_in_the_middle_of_a_look_sends_once(new_unit, call, done):
    """The load comes from another task while the look is at a block: its {1,5} alone, or all of it up to {1,6}. The look after sends."""
    u = new_unit()
    u.blocks[3] = midi(u)
    assert u.ticks() == [(CC, 1, 20, 127)]

    def load():
        u.blocks = {3: midi(u, number=5)}
        u.raise_flag() if not done else u.data(LOADS, bytes([u.data(LOADS) + 1]))
    u.blocks[3][1] = False
    u.during[call] = load
    assert u.ticks() == [] and not u.during
    if not done:
        u.post(*LOADED)
    assert u.ticks() == [(CC, 1, 5, 127)]
    assert u.ticks(LOOKS) == []


def test_callbacks_taken_away_are_none(new_unit):
    u = new_unit(booted=False)
    u.blocks[3] = midi(u)
    u.boot(0)
    assert u.ticks(LOOKS) == []
    u.boot()
    assert u.ticks() == [(CC, 1, 20, 127)]


def test_other_events_send_nothing(unit):
    unit.blocks[3] = midi(unit)
    unit.ticks()
    for group, code in ((1, 3), (1, 7), (1, 8), (3, 0x0f), (3, 0x13), (2, 0x10), (4, 0x10), (6, 1), (0, 0), (0xff, 0xff)):
        unit.post(group, code)
        assert unit.ticks() == [], (group, code)
        unit.blocks[3][1] ^= True
        assert len(unit.ticks()) == 1, ('the looks go on', group, code)
        unit.blocks[3][1] ^= True
        unit.ticks()


@pytest.mark.parametrize('preset_id', (380, 517, 519, 518 & 0xff, 518 + 0x100, 0))
def test_other_blocks_send_nothing(unit, preset_id):
    unit.blocks[1] = [preset_id, True, knobs()]
    assert unit.ticks(LOOKS) == []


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
