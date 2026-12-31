"""What the MIDI block sends, as cases for both devices: test_midi_block.py runs them on the HX Stomp's src/m4/midi_block.s,
test_floor_midi.py on the Helix Floor's copy of its logic, src/m4/floor/floor_midi.s. Each of the two imports every test from here and
brings its own fixture new_unit, a function (booted=True) -> the device's Unit:
  blocks    {position: [preset ID, on, {knob: value}]}, the fake preset; PID the MIDI block's ID, OTHER another model's
  floats    True: the parameters are floats
  failing   lookups: False fine, True they fail (-51), 'starts' the first of them also has HX Edit's write begin meanwhile
  boot()    the boot has set the stock's event callbacks
  post(group, code)     an event the stock's preset functions post, where the device hears it
  ticks(n)  n runs of the key task's 10 ms loop -> the messages sent [(kind, channel, d1, d2)]
  looked_at(looks)      the block positions looked up over that many looks
  during    {'block' | 'bypassed' | 'param': function}: run once at that call of the look for a MIDI block, as another task
  raise_flag(), count_load()    what that task's {1,5} or {3,0x10}, and its {1,6}, write while the look runs
A case for the block's behaviour goes here, not into one device's file: so a change to one copy alone is red on the other."""
import pytest

CC, PC = 3, 5
RESCAN = 20                         # a full look once a second, at 20 looks a second
LOOKS = 5 * RESCAN
KNOBS = ('channel', 'type', 'number', 'on', 'off')
LOADING, LOADED, LOAD_FAILED = (1, 5), (1, 6), (1, 7)
WRITING, WRITTEN, WRITE_FAILED = (3, 0x10), (3, 0x11), (3, 0x12)        # HX Edit's edit-buffer write


def knobs(channel=1, type=0, number=20, on=127, off=0):
    return dict(channel=channel, type=type, number=number, on=on, off=off)


@pytest.fixture
def unit(new_unit):
    return new_unit()


def midi(unit, turned_on=True, **kw):
    return [unit.PID, turned_on, knobs(**kw)]


def other(unit):
    return [unit.OTHER, True, knobs(number=0)]


def test_cc_on_load_and_on_each_turn(unit):
    unit.blocks[3] = midi(unit, channel=2, number=64, on=100, off=5)
    assert unit.ticks() == [(CC, 2, 64, 100)], 'the preset loads with it on'
    assert unit.ticks() == [], 'nothing while it stays on'
    unit.blocks[3][1] = False
    assert unit.ticks() == [(CC, 2, 64, 5)]
    unit.blocks[3][1] = True
    assert unit.ticks() == [(CC, 2, 64, 100)]


def test_values_as_floats(unit):
    """A float (a controller or a snapshot may leave one) goes out as the nearest whole number."""
    unit.floats = True
    unit.blocks[3] = midi(unit, channel=16, number=63.6)
    assert unit.ticks() == [(CC, 16, 64, 127)]


def test_nothing_until_the_boot_has_set_the_callbacks(new_unit):
    u = new_unit(booted=False)
    u.blocks[3] = midi(u)                           # a preset an update's Rebuilding pass loads
    assert u.ticks(LOOKS) == []
    u.blocks[3] = midi(u, number=64, on=90)         # the boot's preset, which posts no {1,6}: on at the same position
    assert u.ticks(LOOKS) == []
    u.boot()
    assert u.ticks() == [(CC, 1, 64, 90)], 'the first look after the boot sends its preset'
    assert u.ticks(LOOKS) == []


def test_looks_five_ticks_apart(unit):
    unit.blocks[0] = midi(unit)
    assert unit.ticks(4) == []
    assert unit.ticks(1) == [(CC, 1, 20, 127)]


def test_pc_only_on_turning_on(unit):
    unit.blocks[12] = midi(unit, False, type=1, number=7)
    assert unit.ticks() == []
    unit.blocks[12][1] = True
    assert unit.ticks() == [(PC, 1, 7, 127)]
    unit.blocks[12][1] = False
    assert unit.ticks() == []


def test_all_channels(unit):
    unit.blocks[5] = midi(unit, channel=0, number=1, on=9)
    assert unit.ticks() == [(CC, c, 1, 9) for c in range(1, 17)]


def test_several_blocks_each_send(unit):
    unit.blocks[2], unit.blocks[31] = midi(unit, number=1), midi(unit, False, number=2)
    assert unit.ticks() == [(CC, 1, 1, 127), (CC, 1, 2, 0)]


def test_every_load_sends_again_once(unit):
    """The same preset again too, with the same states; two loads between two looks count as one."""
    unit.blocks[3], unit.blocks[38] = midi(unit, number=64), midi(unit, False, number=65)
    assert len(unit.ticks()) == 2
    for loads in (1, 2):
        for _ in range(loads):
            unit.post(*LOADED)
        assert unit.ticks() == [(CC, 1, 64, 127), (CC, 1, 65, 0)] and unit.ticks(LOOKS) == []


def test_a_look_in_the_middle_of_a_load_sends_nothing(unit):
    """The stock's load posts {1,5}, swaps the preset, then posts {1,6}: a look in between already finds the new preset's block."""
    unit.blocks[8] = midi(unit, number=21)
    assert len(unit.ticks()) == 1
    unit.post(*LOADING)
    unit.blocks = {3: midi(unit, number=64)}
    assert unit.looked_at(RESCAN) == [] and unit.sent == []
    unit.post(*LOADED)
    assert unit.ticks() == [(CC, 1, 64, 127)] and unit.ticks(LOOKS) == [], 'once'


@pytest.mark.parametrize('call', ('block', 'bypassed', 'param'))
@pytest.mark.parametrize('done', (False, True))
def test_a_preset_loaded_in_the_middle_of_a_look_sends_once(unit, call, done):
    """The load comes from another task while the look is at a block: its {1,5} alone, or all of it up to {1,6}. The look after sends."""
    unit.blocks[3] = midi(unit)
    assert unit.ticks() == [(CC, 1, 20, 127)]

    def load():                         # the emulator is inside the look: what the load's handlers write
        unit.blocks = {3: midi(unit, False, number=5, off=9)}
        unit.count_load() if done else unit.raise_flag()
    unit.blocks[3][1] = False
    unit.during[call] = load
    assert unit.ticks() == [] and not unit.during
    if not done:
        unit.post(*LOADED)
    assert unit.ticks() == [(CC, 1, 5, 9)]
    assert unit.ticks(LOOKS) == [], 'once'


def test_a_failed_load_lets_the_looks_go_on(unit):
    unit.blocks[3] = midi(unit)
    unit.ticks()
    unit.post(*LOADING)
    unit.post(*LOAD_FAILED)
    assert unit.ticks(LOOKS) == [], 'it sends nothing again'
    unit.post(*LOADING)
    unit.blocks[3][1] = False
    assert unit.ticks() == [], 'no look before the load is through'
    unit.post(*LOAD_FAILED)
    assert unit.ticks() == [(CC, 1, 20, 0)]


@pytest.mark.parametrize('end', (WRITTEN, WRITE_FAILED))
def test_an_edit_buffer_write_sends_nothing_it_left_alone(unit, end):
    unit.blocks[3], unit.blocks[8] = midi(unit), midi(unit, False, number=21)
    assert len(unit.ticks()) == 2
    unit.post(*WRITING)
    unit.failing = True
    assert unit.looked_at(RESCAN) == [], 'no look while it rebuilds'
    unit.failing = False
    unit.post(*end)
    assert unit.ticks(LOOKS) == [], 'the same blocks, the same states: not even at the next full look'


@pytest.mark.parametrize('end', (WRITTEN, WRITE_FAILED))
def test_an_edit_buffer_write_sends_what_it_changed(unit, end):
    unit.blocks[3], unit.blocks[8] = midi(unit), midi(unit, number=21)
    assert len(unit.ticks()) == 2
    unit.post(*WRITING)
    unit.blocks[3][1] = False
    del unit.blocks[8]
    unit.blocks[12] = midi(unit, number=22)
    assert unit.ticks(LOOKS) == []
    unit.post(*end)
    assert unit.ticks() == [(CC, 1, 20, 0)], 'the next look: the block it turned off; the removed one sends nothing'
    assert unit.ticks(LOOKS) == [], 'the added one neither: it was just placed'
    unit.blocks[12][1] = False
    assert unit.ticks() == [(CC, 1, 22, 0)], 'it sends once it turns'


def test_a_look_under_way_when_the_write_begins_keeps_what_it_knew(unit):
    """The write's {3,0x10} comes from another task in the middle of a look, whose lookups then fail at blocks that stay."""
    unit.blocks[3], unit.blocks[8] = midi(unit), midi(unit, number=21)
    assert len(unit.ticks()) == 2
    unit.failing = 'starts'
    assert unit.ticks() == []
    unit.failing = False
    unit.post(*WRITTEN)
    assert unit.ticks(LOOKS) == []


EVERY = list(range(40))


def test_a_preset_without_a_midi_block_costs_no_lookups_between_full_looks(unit):
    unit.blocks[1] = other(unit)
    assert unit.looked_at() == EVERY, 'the first look takes every position'
    assert unit.looked_at(RESCAN - 1) == [], 'then nothing until the next full look'
    assert unit.looked_at() == EVERY
    assert unit.sent == []


def test_between_full_looks_only_the_midi_blocks_are_looked_at(unit):
    unit.blocks[3], unit.blocks[7] = midi(unit), other(unit)
    unit.looked_at()
    assert unit.looked_at(3) == [3, 3, 3]
    unit.blocks[3][1] = False
    assert unit.ticks() == [(CC, 1, 20, 0)], 'a turn still sends at the next look'
    del unit.blocks[3]
    assert unit.looked_at(2) == [3], 'a removed one is let go'


def test_a_new_preset_looks_everywhere_at_once(unit):
    unit.blocks[4] = midi(unit)
    unit.looked_at()
    unit.blocks = {30: midi(unit, number=5)}
    unit.post(*LOADED)
    assert unit.ticks() == [(CC, 1, 5, 127)], 'the next look, not a second later'


def test_a_block_placed_sends_nothing_until_it_turns(unit):
    """#328: the model browser places the block as its cursor lands on it, with Num 0 and On 127: a Bank Select (CC 0) of 127."""
    unit.looked_at()
    unit.blocks[12] = midi(unit, number=0)
    assert unit.ticks(LOOKS) == [], 'not at the next full look, nor the looks after'
    assert unit.looked_at() == [12], 'yet looked at as a MIDI block'
    unit.blocks[12][2]['number'] = 9
    unit.blocks[12][1] = False
    assert unit.ticks() == [(CC, 1, 9, 0)]
    unit.blocks[12][1] = True
    assert unit.ticks() == [(CC, 1, 9, 127)]


def test_the_browser_passing_over_the_model_sends_nothing(unit):
    unit.looked_at()
    for _ in range(3):                  # the cursor onto MIDI, off to the next model, and back
        unit.blocks[12] = midi(unit, number=0)
        assert unit.ticks(LOOKS) == []
        unit.blocks[12] = other(unit)
        assert unit.ticks(LOOKS) == []


def test_a_block_placed_sends_when_a_preset_loads_with_it(unit):
    unit.looked_at()
    unit.blocks[12] = midi(unit, number=9)
    assert unit.ticks(LOOKS) == []
    unit.post(*LOADED)                  # saved, then loaded again
    assert unit.ticks() == [(CC, 1, 9, 127)]
