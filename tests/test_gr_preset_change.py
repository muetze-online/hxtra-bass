"""The GR meter across a preset change and an edit buffer loaded over USB (issue #176, PR #352 review): gr.s's sync and
bars in tests/m4emu.py against stand-ins for the firmware's event functions (test_gr.stub_sync). A rebuilt block keeps its ID,
handle and model but publishes to new event records, so sync checks each slot's key against the record the block gives now;
a slot that hears nothing for STALE frames reads 0 dB and has the next paint subscribe afresh; and the unsubscribe, which
walks the block's own subscriber list, goes only to blocks still in the preset."""
from test_gr import COMP_NAMES, DSP, EVENT_NAMES, EVS, S_VAL, Edit, bars, f2u, frames, subscribed, sync

S_AGE, STALE = 0x74, 1024                 # gr.s: a slot's frames since its last event, and how many make it silent


def test_sync_subscribes_afresh_when_a_load_rebuilds_the_same_compressor(m4emu):
    """A preset or an edit buffer loaded with the same compressor in the same slot: ID, handle and model as before, but its
    events are new records (#352 review, item 1)."""
    e = Edit(m4emu)
    e.id = 1
    e.block(0, COMP_NAMES[0])
    e.knobs = {1: (1, 0, 2)}
    e.records[0x500] = 0x1111
    assert sync(e) == [1, 1] and subscribed(e) == (1, 0)
    assert sync(e) == [1, 1] and subscribed(e) == (0, 0), 'the same records: nothing again'
    e.records[0x500] = 0x2222
    assert sync(e) == [1, 1] and subscribed(e) == (1, 1), 'new records: off and on again'
    assert e.m.u32(e.abo + EVS + 4) == 0x2222, 'keyed by the new record'
    assert sync(e) == [1, 1] and subscribed(e) == (0, 0)


def test_sync_subscribes_afresh_when_a_band_is_gone(m4emu):
    e = Edit(m4emu)
    e.id = 1
    e.block(0, COMP_NAMES[12])                          # 3-Band Comp Mono
    e.events = {0x500: EVENT_NAMES[1:]}
    e.knobs = {1: (1, 0, 4)}
    assert sync(e) == [1, 3]
    e.events = {0x500: EVENT_NAMES[1:3]}
    assert sync(e) == [1, 2] and subscribed(e) == (2, 3)


def test_drop_unsubscribes_only_from_blocks_still_in_the_preset(m4emu):
    """The unsubscribe walks the block's own subscriber list (#352 review, item 2): a block gone from the preset gets none."""
    e = Edit(m4emu)
    e.id = 1
    e.block(0, COMP_NAMES[0])                           # ID 1, handle 0x500
    e.block(1, COMP_NAMES[2], handle=8)                 # ID 2, handle 0x501
    e.knobs = {1: (1, 0, 2), 2: (1, 0, 2)}
    assert sync(e) == [2, 2]
    e.m.u32(DSP + 0x14 + 0x54, 0xff)                    # record 1 holds no block now
    assert sync(e) == [1, 1] and subscribed(e) == (1, 1), "0x500's alone off, then on again"
    e.block(0, 1234)                                    # the same block, another model: still in the preset
    assert sync(e) == [0, 0] and subscribed(e) == (0, 1)


def test_drop_without_a_dsp_model_unsubscribes_nothing(m4emu):
    e = Edit(m4emu)
    e.id = 1
    e.block(0, COMP_NAMES[0])
    e.knobs = {1: (1, 0, 2)}
    assert sync(e) == [1, 1]
    e.m.u32(0x28449e78, 0)
    assert sync(e) == [0, 0] and subscribed(e) == (0, 0)


def test_a_silent_slot_reads_0_db_and_has_the_next_paint_subscribe_afresh(m4emu):
    e = Edit(m4emu)
    e.id = 1
    e.block(0, COMP_NAMES[0])
    e.knobs = {1: (1, 0, 4)}
    sync(e)
    frames(e, (9.0,))
    assert bars(e)[0][0] & 15 == 6 and e.m.u32(e.abo + EVS + S_AGE) == 1
    e.m.u32(e.abo + EVS + S_AGE, STALE - 1)
    frames(e, (9.0,))
    assert bars(e)[0][0] & 15 == 6, 'a second: still the last value'
    assert e.word('data', 1) == 1 and e.word('data', 4) == 1, 'a fresh subscription asked for, and a paint'
    frames(e, (9.0,))
    assert all(b[0] & 15 == 0 for b in bars(e)), 'after it: 0 dB'
    assert e.m.u32(e.abo + EVS + S_AGE) == STALE, 'and no more counting'
    assert sync(e) == [1, 1] and subscribed(e) == (1, 1)
    assert e.word('data', 1) == 0 and e.m.u32(e.abo + EVS + S_AGE) == 0
    assert sync(e) == [1, 1] and subscribed(e) == (0, 0), 'once'


def test_an_event_restarts_its_slots_silence(m4emu):
    e = Edit(m4emu)
    e.id = 1
    e.block(0, COMP_NAMES[0])
    e.knobs = {1: (1, 0, 4)}
    sync(e)
    slot, msg = e.abo + EVS, 0x28c10000
    e.m.u32(slot + S_AGE, STALE)
    e.m.u32(msg + 0xc, f2u(-9.0))
    e.call('event', msg, slot)
    assert e.m.u32(slot + S_AGE) == 0 and e.m.u32(slot + S_VAL) == f2u(-9.0)

