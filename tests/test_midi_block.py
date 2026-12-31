"""tools/features/midi_block.py, src/m4/midi_block.s and tools/patch_midi.py: the look at the preset's blocks in unicorn (a MIDI block
turning on or off sends its CC, a PC goes only on turning on, All sends on 16 channels, each load sends again, the same preset's
too, HX Edit's edit-buffer write sends only what it changed, a block just placed sends nothing until it turns, other blocks and
other events are left alone) and the firmware it builds (the posts' chains, the stock edit-buffer write around its rebuild, the
model)."""
import hashlib
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

import features
import patch_amp as pa
import setting_ids
import patch_menu as pm
import patch_midi
from features import midi_block as mb
from midi_cases import *  # noqa: F401,F403 - its tests run here
from midi_cases import CC, KNOBS, LOADED, LOOKS, knobs, midi
from firmware import branch_target, built, built_e0, built_modules, chain_at, reader, stock_e0

ROOT = Path(__file__).resolve().parent.parent
MODS = features.load()
IDS = setting_ids.by_name()
CODE = 0x28e60000
MEMSET, ENGINE, BLOCK, BYPASS, PARAM, SEND = 0x28e24b78, 0x28d92a98, 0x28e0fe94, 0x28e04514, 0x28e11338, 0x28dacf6c
SENDER = 0x281252f0
NUMBER_TEXT, NAME_TEXT = 0x2812aae0 + 0x30, 0x2812aae0 + 0x8c     # the Play view's text widgets: a pointer to their text
TEXTS = 0x28f40000
EVENT = 0x28f41000
GROUP_EVENT = 0x28f42000            # 0x28df02fc's 0x14-byte event: {group, code, 0, 0, setlist, preset, 0...}
FLAG = 5 + 2 * 40                # midi_block.s: md_data + WRITING, 1 while HX Edit's edit-buffer write rebuilds the preset
LOADS = 3                        # ... and the loads counted at {1,6}


def assemble(m4emu):
    return m4emu.assemble('src/m4/midi_block.s', MODS, IDS, inc={'midi_block.inc': f'.equ MIDI_PID, {mb.MIDI_PID}\n'})


class Unit:
    """midi_block.s with a fake preset (midi_cases.py)."""
    PID, OTHER = mb.MIDI_PID, 181

    def __init__(self, m4emu, booted=True):
        code, self.sym = assemble(m4emu)
        self.m = m4emu.M4(code, CODE)
        self.blocks, self.sent, self.failing, self.floats, self.during = {}, [], False, False, {}
        self.texts(b'01A', b'Clean')
        self.m.stub(MEMSET, self.memset)
        self.m.stub(ENGINE, lambda m: m.reg('r0', 0x2844adcc))
        self.m.stub(BLOCK, self.block)
        self.m.stub(BYPASS, self.bypass)
        self.m.stub(PARAM, self.param)
        self.m.stub(SEND, self.send)
        if booted:
            self.boot()

    def boot(self):
        """The boot has set the stock's event callbacks (0x28d96fb8, chain_bl after-handler)."""
        self.m.call(CODE + self.sym['midi_block_booted'])

    def texts(self, number, name):
        """The Play view's number and name, as a load's redraw or the knob's and the hold-scroll's preview writes them."""
        self.m.write(TEXTS, number + b'\0')
        self.m.write(TEXTS + 0x40, name + b'\0')
        self.m.u32(NUMBER_TEXT, TEXTS)
        self.m.u32(NAME_TEXT, TEXTS + 0x40)

    def group_event(self, hook, group, code):
        self.m.write(GROUP_EVENT, struct.pack('<BB18x', group, code))
        self.m.call(CODE + self.sym[hook], GROUP_EVENT)

    def post(self, group, code):
        """The posts of the load at 0x28df0356 and 0x28df0390, and those of 0x28df03a8, HX Edit's edit-buffer write (chain_bl
        before-handlers): r0 = the event."""
        self.group_event({1: 'midi_block_loaded', 3: 'midi_block_write'}[group], group, code)

    def memset(self, m):
        m.write(m.reg('r0'), bytes([m.reg('r1') & 0xff]) * m.reg('r2'))

    def now(self, call, m):
        """What another task does at this call of the look for a MIDI block, once."""
        if m.reg('r1') in self.blocks and call in self.during:
            self.during.pop(call)()

    def block(self, m):
        self.now('block', m)
        if self.failing:                    # the unit's lookup during 0x28df2038's rebuild, at a block that stays
            if self.failing == 'starts':        # the write began in another task while this look ran: its {3,0x10}, then the rebuild
                self.raise_flag()
            m.reg('r0', -51)
            return
        b = self.blocks.get(m.reg('r1'))
        if b is None:
            m.reg('r0', -1)
            return
        m.write(m.reg('r2') + 1, struct.pack('<H', b[0]))
        m.reg('r0', 0)

    def bypass(self, m):
        self.now('bypassed', m)
        b = self.blocks.get(m.reg('r1'))
        if b:
            m.write(m.reg('r2'), bytes([0 if b[1] else 1]))
        m.reg('r0', 0)

    def param(self, m):
        req = struct.unpack('<iI', m.read(m.reg('r2'), 8))
        assert req[0] == -2, 'a parameter by its index'
        self.now('param', m)
        value = self.blocks[m.reg('r1')][2][KNOBS[req[1]]]
        m.write(m.reg('r3'), b'\3' + struct.pack('<f', value) if self.floats else b'\2' + struct.pack('<I', value))
        m.reg('r0', 0)

    def send(self, m):
        assert m.reg('r0') == SENDER
        msg = m.read(m.reg('r1'), 12)
        self.sent.append((msg[0], msg[8] + 1, msg[9], msg[10]))

    def ticks(self, n=5):
        """n of the key task's ticks (5 make one look) -> the messages sent [(kind, channel, d1, d2)]."""
        self.sent = []
        for _ in range(n):
            self.m.write(EVENT, bytes([3, 0, 0, 0, 0, 0, 0, 0]))
            self.m.call(CODE + self.sym['midi_block_post'], EVENT)
        return self.sent

    def raise_flag(self):
        """What {3,0x10} and {1,5} from another task do while a look runs."""
        self.m.write(CODE + self.sym['md_data'] + FLAG, b'\1')

    def count_load(self):
        """What {1,6} from another task does while a look runs."""
        at = CODE + self.sym['md_data'] + LOADS
        self.m.write(at, bytes([self.m.read(at, 1)[0] + 1 & 0xff]))

    def looked_at(self, looks=1):
        self.m.log.clear()
        self.ticks(5 * looks)
        return [regs[1] for regs in self.m.calls(BLOCK)]


@pytest.fixture
def new_unit(m4emu):
    return lambda booted=True: Unit(m4emu, booted)


def test_a_text_change_alone_sends_nothing(unit):
    unit.blocks[3] = midi(unit, on=90)
    unit.ticks()
    unit.texts(b'02B', b'Lead')         # the knob's preview of another preset, some 150 ms before its load
    assert unit.ticks(LOOKS) == []
    unit.blocks[3][2]['on'] = 30        # the load: another preset's MIDI block at the same position, on too
    unit.post(*LOADED)
    assert unit.ticks() == [(CC, 1, 20, 30)], 'the new preset\'s, after its load'


def test_a_key_event_is_not_a_tick(unit):
    unit.ticks()
    unit.m.log.clear()
    for _ in range(LOOKS):
        unit.m.write(EVENT, bytes([1, 5, 0, 0, 1, 0, 0, 0]))
        unit.m.call(CODE + unit.sym['midi_block_post'], EVENT)
    assert not unit.m.calls(BLOCK)


def test_a_group_event_that_is_no_load_sends_nothing(unit):
    """Of these only {1,5} and {1,7} reach the hook (test_firmware pins its two sites)."""
    unit.blocks[3] = midi(unit)
    unit.ticks()
    for group, code in ((1, 8), (3, 0x11), (2, 0x0d), (6, 1)):
        unit.group_event('midi_block_loaded', group, code)
    assert unit.ticks(LOOKS) == [], 'not even at the next full look'


def test_a_new_block_has_the_knobs_the_placed_cases_take():
    assert {name: p['default_word'] for name, p in zip(KNOBS, patch_midi.PARAMS)} == knobs(number=0)


def test_preset_id_matches_the_model():
    assert mb.MIDI_PID == patch_midi.PRESET_ID


@pytest.mark.firmware
def test_the_blocks_declare_no_less_than_the_stock_volume_block():
    # measured on the unit each takes as much of the DSP as Volume, or more (docs/research/features/midi-block.md, phones-block.md)
    import hxedit_patch
    import patch_phones
    stock = os.environ.get('HX_STOMP_HXF')
    if not stock:
        pytest.skip('HX_STOMP_HXF is not set')
    volume = hxedit_patch.dsp_costs(stock)[260]
    assert volume == patch_midi.DSP_COST < patch_phones.DSP_COST


def test_off_unless_asked_for():
    assert mb not in features.enabled(MODS, {})
    assert mb in features.enabled(MODS, {'HX_MIDI_BLOCK': '1'})


@pytest.mark.firmware
def test_firmware(m4emu):
    read, on, modules = built_modules({'HX_MIDI_BLOCK': '1'}, MODS)
    assert 'midi_block' in on
    m = modules['src/m4/midi_block.s']
    code, _ = assemble(m4emu)
    assert read(m.va, len(code)) == code
    assert chain_at(read, mb.POST, 'entry', mb.POST_STOCK) == ([m['midi_block_post']], [])
    for site in (mb.LOAD_POST, mb.LOADED_POST):
        assert chain_at(read, site, 'bl', mb.GROUP_POST) == ([m['midi_block_loaded']], []), hex(site)
    assert chain_at(read, mb.BOOTED, 'bl', mb.SET_CALLBACKS) == ([], [m['midi_block_booted']])
    for site in mb.WRITE_POSTS:
        assert chain_at(read, site, 'bl', mb.GROUP_POST) == ([m['midi_block_write']], []), hex(site)


EDIT_WRITE, EDIT_WRITE_END = 0x28df03a8, 0x28df0430      # (blob, length): command 0x15's load of the edit buffer, in the stock app
CALLBACKS_SET, REBUILD = 0x28df1b34, 0x28df2038         # (group) -> nonzero once the boot has set its callback; (blob, length) -> < 0 failed


def no_blocks_for_edit_keep(m):
    """Edit Keep, in every HX Stomp build, reads each block position before the rebuild: here every position is empty."""
    m.stub(ENGINE, lambda m: m.reg('r0', 0x1234))
    m.stub(BLOCK, lambda m: m.reg('r0', -1))


@pytest.mark.firmware
@pytest.mark.parametrize('callbacks, post, rebuilt, posted', [
    (1, 0, 0, [0x1003, 0x1103]),
    (1, 0, -1, [0x1003, 0x1203]),
    (1, -1, None, [0x1003, 0x1203]),        # the {3,0x10} post failed: no rebuild
    (0, 0, 0, []),
])
def test_the_edit_buffer_write_raises_the_flag_around_its_rebuild(m4emu, callbacks, post, rebuilt, posted):
    """The stock 0x28df03a8 of the build run in unicorn, whoever calls it: 1 while 0x28df2038 rebuilds, 0 once it returns."""
    e0 = built_e0({'HX_MIDI_BLOCK': '1'}, MODS)
    read = reader(e0)
    m = m4emu.M4(read(EDIT_WRITE, EDIT_WRITE_END - EDIT_WRITE), EDIT_WRITE)
    stock_end = pa._parse_e0_segments(stock_e0())[6]
    _, _, slen, dst, _ = pa._parse_e0_segments(e0)[6]
    cave = stock_end[3] + stock_end[2]
    m.load(cave, read(cave, dst + slen - cave))
    code, sym = assemble(m4emu)
    stub = branch_target(mb.LOADED_POST, read(mb.LOADED_POST, 4))
    flag = branch_target(stub + 6, read(stub + 6, 4)) - sym['midi_block_loaded'] + sym['md_data'] + FLAG
    seen, events = [], []
    m.stub(CALLBACKS_SET, lambda m: m.reg('r0', callbacks))
    m.stub(MEMSET, lambda m: m.write(m.reg('r0'), bytes([m.reg('r1') & 0xff]) * m.reg('r2')))
    no_blocks_for_edit_keep(m)
    m.stub(mb.GROUP_POST, lambda m: (events.append(struct.unpack('<H', m.read(m.reg('r0'), 2))[0]), m.reg('r0', post)))
    m.stub(REBUILD, lambda m: (seen.append(m.read(flag, 1)[0]), m.reg('r0', rebuilt)))
    m.call(EDIT_WRITE, 0x28a00000, 0x100)
    assert events == posted
    assert seen == ([] if rebuilt is None else [1 if callbacks else 0]), 'raised while it rebuilds'
    assert m.read(flag, 1)[0] == 0, 'lowered once it returns'


@pytest.mark.firmware
@pytest.mark.parametrize('callbacks', [1, 0])
def test_hx_edits_load_through_more_blocks_raises_the_flag_too(m4emu, callbacks):
    """With More Blocks built in too, 0x15's load goes through its mb_hx_load, which passes a load that keeps row B to the stock
    0x28df03a8: the hooks in it hold the MIDI block's looks while the preset is rebuilt."""
    from features import more_blocks
    e0 = built_e0({'HX_MIDI_BLOCK': '1', 'HX_MORE_BLOCKS': '1'}, MODS)
    read = reader(e0)
    m = m4emu.M4(read(EDIT_WRITE, EDIT_WRITE_END - EDIT_WRITE), EDIT_WRITE)
    stock_end = pa._parse_e0_segments(stock_e0())[6]
    _, _, slen, dst, _ = pa._parse_e0_segments(e0)[6]
    cave = stock_end[3] + stock_end[2]
    m.load(cave, read(cave, dst + slen - cave))
    code, sym = assemble(m4emu)
    stub = branch_target(mb.LOADED_POST, read(mb.LOADED_POST, 4))
    flag = branch_target(stub + 6, read(stub + 6, 4)) - sym['midi_block_loaded'] + sym['md_data'] + FLAG
    seen = []
    m.stub(CALLBACKS_SET, lambda m: m.reg('r0', callbacks))
    m.stub(MEMSET, lambda m: m.write(m.reg('r0'), bytes([m.reg('r1') & 0xff]) * m.reg('r2')))
    no_blocks_for_edit_keep(m)
    m.stub(mb.GROUP_POST, lambda m: m.reg('r0', 0))
    m.stub(REBUILD, lambda m: (seen.append(m.read(flag, 1)[0]), m.reg('r0', 0)))
    hx_load = branch_target(more_blocks.HX_LOAD_CALL, read(more_blocks.HX_LOAD_CALL, 4))
    assert cave <= hx_load < dst + slen, '0x15\'s load call goes to More Blocks'
    m.call(hx_load, 0x28a00000, 0x100)
    assert seen == [callbacks], 'raised while it rebuilds'
    assert m.read(flag, 1)[0] == 0, 'lowered once it returns'


MIDI_BUILT_MD5 = {
    'HX_MIDI_BLOCK': '2952678cfdd50ba78e323fa0ccf8245c',
    'HX_MIDI_BLOCK HX_CLICK HX_FX_GATE HX_GATE_SC HX_GR HX_USB_MONITOR HX_NAM_SLOTS=1': 'd9e51d0b70bd6b53bd542d43318170b6',  # beside every DSP option
}


@pytest.mark.firmware
@pytest.mark.parametrize('flags', MIDI_BUILT_MD5)
def test_midi_build(tmp_path, flags):
    """build.py with the MIDI block: ALL OK (Entry 3 within E3_MAX on the final image) and the image pinned."""
    stock = os.environ.get('HX_STOMP_HXF')
    if not stock:
        pytest.skip('HX_STOMP_HXF is not set')
    out = tmp_path / 'midi.hxf'
    env = {k: v for k, v in os.environ.items() if not k.startswith('HX_') or k == 'HX_STOMP_HXF'}
    env |= dict(f.split('=') if '=' in f else (f, '1') for f in flags.split())
    r = subprocess.run([sys.executable, str(ROOT / 'build.py'), stock, '-o', str(out), '--no-check', '--work', str(tmp_path / 'work')],
                       capture_output=True, text=True, cwd=ROOT, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert 'ALL OK' in r.stdout and 'strings and model table back home' in r.stdout
    assert hashlib.md5(out.read_bytes()).hexdigest() == MIDI_BUILT_MD5[flags]
