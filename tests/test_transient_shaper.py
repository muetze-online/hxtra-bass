"""The Transient Shaper in the browser (tools/patch_transient_shaper.py): the two Dynamics items on the stock HX Stomp (and XL),
every other item unchanged, and the stock preset load's block kind check (run in Unicorn) taking the model."""
import os
import struct
from pathlib import Path

import pytest

import l6ia
import m4cache
import patch_amp as pa
import patch_transient_shaper as ts
from firmware import stock, stock_e0

pytestmark = pytest.mark.firmware

# HX Stomp 3.80.0, Entry 0 (Ghidra): the boot sorts Table 1 (T1_INIT, called at 0x28e021e8) and builds the table preset id ->
# browser item from the browser lists (PIDTAB, called at 0x28e021f0, into 0x28449e7c); the preset load asks KIND for a block's
# kind ({u8 0, u32 preset id}, &kind) and drops the preset when it fails
T1_INIT, PIDTAB, KIND = 0x28e01c20, 0x28e078fc, 0x28e07674


def test_items():
    e0 = stock_e0()
    new, report = ts.patch_e0(e0)
    old, got = ts.items(e0), ts.items(new)
    assert set(got) == set(old)
    for slot in old:
        assert got[slot][:len(old[slot])] == old[slot]                    # every stock item kept, in order
    assert {s: got[s][len(old[s]):] for s in got if len(got[s]) != len(old[s])} == {
        12: [(1, got[12][-1][1], 586, b'Transient Shaper')], 13: [(1, got[13][-1][1], 587, b'Transient Shaper')]}
    assert len(report) == 4


def test_only_entry0_changes():
    data = stock()
    new = ts.patch(data, log=lambda *a: None)
    a, b = l6ia.parse(data), l6ia.parse(new)
    changed = [i for i, (x, y) in enumerate(zip(a, b))
               if data[x['payload_off']:x['payload_off'] + x['payload_len']] != new[y['payload_off']:y['payload_off'] + y['payload_len']]]
    assert len(a) == len(b) and changed == [0]


def test_twice_refused():
    with pytest.raises(SystemExit, match='in a browser list already'):
        ts.patch_e0(ts.patch_e0(stock_e0())[0])


def test_xl():
    path = os.environ.get('HX_STOMP_XL_HXF')
    if not path:
        pytest.skip('HX_STOMP_XL_HXF is not set')
    e0 = pa.get_entry_swapped(pa.load_l6ia_from_any(path)[0], 0)
    got = ts.items(ts.patch_e0(e0)[0])
    assert got[12][-1][2:] == (586, b'Transient Shaper') and got[13][-1][2:] == (587, b'Transient Shaper')


def block_kinds(e0, pids):
    """{preset id: (KIND's result, the kind)} from the stock code on Entry 0, as the boot and the preset load run it."""
    unicorn = pytest.importorskip('unicorn')
    from unicorn import arm_const as R
    uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB | unicorn.UC_MODE_MCLASS)
    for base, size in ((0x10000000, 0x100000), (0x20000000, 0x100000), (0x28000000, 0x2000000)):
        uc.mem_map(base, size)
    for _, poff, slen, dst, _ in pa._parse_e0_segments(e0):
        uc.mem_write(dst, bytes(e0[poff:poff + slen]))
    ret, sp, scratch = 0x29ff0000, 0x29f00000, 0x29e00000
    uc.mem_write(ret, b'\x70\x47')

    def call(fn, *args):
        for i, a in enumerate(args):
            uc.reg_write(getattr(R, f'UC_ARM_REG_R{i}'), a)
        uc.reg_write(R.UC_ARM_REG_SP, sp)
        uc.reg_write(R.UC_ARM_REG_LR, ret | 1)
        uc.emu_start(fn | 1, ret, count=50_000_000)
        r0 = uc.reg_read(R.UC_ARM_REG_R0)
        return r0 - (1 << 32) if r0 & 0x80000000 else r0

    call(T1_INIT)
    call(PIDTAB, 0, 0)
    out = {}
    for pid in pids:
        uc.mem_write(scratch, b'\0' + struct.pack('<I', pid) + b'\0' * 11)
        uc.mem_write(scratch + 0x40, b'\0')
        out[pid] = (call(KIND, scratch, scratch + 0x40), uc.mem_read(scratch + 0x40, 1)[0])
    return out


def test_preset_load_takes_the_model():
    e0 = stock_e0()
    before, after = block_kinds(e0, (586, 587, 361)), block_kinds(ts.patch_e0(e0)[0], (586, 587, 361))
    assert before[361] == after[361] and before[361][1] == 1                   # Autoswell, as stock
    assert all(before[p] != after[p] for p in (586, 587))                       # stock refuses the model
    assert after[586][1] == after[587][1] == 1 and after[586][0] == after[361][0]


# ---- in the build: after the steps that add models, which move the tables and lists this one reads

ROOT = Path(__file__).resolve().parent.parent
NAM = 555


@pytest.fixture(scope='module')
def chain():
    """The HX Stomp's Entry 0 as build.py hands it to this step with the most models added: NAM A2 Lite, the features' menu code,
    then the Metronome, the MIDI and the Phones block."""
    import features
    import patch_click
    import patch_menu as pm
    import patch_midi
    import patch_phones
    path = os.environ.get('HX_STOMP_HXF')
    if not path:
        pytest.skip('HX_STOMP_HXF is not set')
    env = {'HX_NAM_SLOTS': '1', 'HX_CLICK': '1', 'HX_MIDI_BLOCK': '1', 'HX_PHONES_BLOCK': '1', 'HX_TRANSIENT_SHAPER': '1'}
    quiet = {'log': lambda *a: None}
    if not os.path.exists(m4cache.m4asm.CLANG):
        pytest.skip('no clang')
    with m4cache.build_env(env):
        data = m4cache.image(path, True)
        data = l6ia.rebuild_archive(data, pm.menu_entries(lambda n: pa.get_entry_swapped(data, n), features.load(), env)[0])[0]
        for step in (patch_click.add_click, patch_midi.add_midi, patch_phones.add_phones):
            data = step(data, **quiet)[0]
    return pa.get_entry_swapped(data, 0)


def added(old, new):
    """{preset id: browser list} of the items new has and old has not, each at its list's end; every other item as it was."""
    a, b = ts.items(old), ts.items(new)
    assert set(a) <= set(b)
    for slot in b:
        assert b[slot][:len(a.get(slot, []))] == a.get(slot, []), slot
    return {i[2]: slot for slot in b for i in b[slot][len(a.get(slot, [])):]}


def test_after_the_steps_that_add_models(chain):
    new, _ = ts.patch_e0(chain)
    assert added(chain, new) == {586: 12, 587: 13}
    ours = set(ts._E0(chain, pa).table1()) - set(ts._E0(stock_e0(), pa).table1())
    assert len(ours) == 3                                                       # Metronome, MIDI, Phones; NAM has a stock ID
    listed = {i[2] for its in ts.items(new).values() for i in its}
    assert ours | {NAM, 586, 587} <= listed
    assert ts._E0(new, pa).table1() == ts._E0(chain, pa).table1()               # Table 1 is not this step's
    old_segs, segs = pa._parse_e0_segments(chain), pa._parse_e0_segments(new)
    assert segs[:6] == old_segs[:6] and segs[6][2] > old_segs[6][2]             # the lists at the code segment's new end


def test_preset_load_takes_every_model_after_those_steps(chain):
    ours = sorted(set(ts._E0(chain, pa).table1()) - set(ts._E0(stock_e0(), pa).table1()))
    pids = (586, 587, 361, NAM, *ours)
    before, after = block_kinds(chain, pids), block_kinds(ts.patch_e0(chain)[0], pids)
    assert after[586] == after[587] == after[361] == block_kinds(stock_e0(), (361,))[361]
    assert before[586] != after[586] and before[587] != after[587]
    for pid in (361, NAM, *ours):
        assert after[pid] == before[pid] and after[pid][0] == after[361][0], pid   # taken, with the kind it had


ADD_MODELS = ('patch_click.py', 'patch_hold_sustain.py', 'patch_midi.py', 'patch_phones.py')


@pytest.mark.parametrize('path, first', [('build.py', 'run(py, "tools/'), ('web/firmware-worker.js', '["tools/')])
def test_it_runs_after_every_step_that_adds_a_model(path, first):
    text = (ROOT / path).read_text()
    at = lambda tool: text.index(f'{first}{tool}", ' + ('image' if path == 'build.py' else '"build/nam_lite.l6ia"'))
    shaper = at('patch_transient_shaper.py')
    assert all(at(t) < shaper for t in ADD_MODELS) and shaper < at('patch_gate.py')
