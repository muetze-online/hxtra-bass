"""The DSP features beside the Unbound base's NAM (tools/floor_sharc.py): code in DDR2 run as VISA, data in on-chip words the NAM
kernel leaves. The features' own tests run here again on the Unbound base (HXTRA_FLOOR_BASE): its built Entry 2 in ssim, its
Entry 0 in the emulator, the stock base's checks of model and knobs on its Entries 4 and 5.
Not covered: that the SHARC runs our words from DDR2 (the stock runs its own there), and how long they take there."""
import os
import re
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
import block3  # noqa: E402
import floor_budget as bud  # noqa: E402
import floor_overlay as fo  # noqa: E402
import floor_sharc as fsh  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import patch_floor_click as fc  # noqa: E402
import patch_floor_diblend as fd  # noqa: E402
import patch_floor_gate as fg  # noqa: E402
import patch_floor_sidechain as fs  # noqa: E402
import sasm  # noqa: E402
import ssim  # noqa: E402
import test_click as tc  # noqa: E402
import test_floor_di_blend as td  # noqa: E402
import test_floor_gate as tg  # noqa: E402
import test_floor_sidechain as ts  # noqa: E402
import visa_dis  # noqa: E402
from patch_autogain import registry_row  # noqa: E402

pytestmark = pytest.mark.firmware
STEPS = {'click': fc, 'di_blend': fd, 'fx_gate': fg, 'gate_sidechain': fs}      # in floor_overlay.FEATURES order


def quiet(*_):
    pass


@pytest.fixture(scope='module')
def base():
    path = os.environ.get('HXTRA_FLOOR_BASE')
    if not path or not os.path.exists(path):
        pytest.skip('HXTRA_FLOOR_BASE not set')
    return kp.load_l6ia_from_any(path)[0]


def dsp_only(data, names):
    """The image with the features' Entry 2 steps alone."""
    for n, mod in STEPS.items():
        if n in names:
            out = mod.patch_dsp(data, quiet)
            data = l6ia.rebuild_archive(data, {2: out})[0] if n == 'click' else out
    return data


@pytest.fixture(scope='module')
def alone(base):
    return {n: dsp_only(base, [n]) for n in STEPS}


@pytest.fixture(scope='module')
def full(base):
    return dsp_only(base, list(STEPS))


@pytest.fixture
def slots(monkeypatch):
    """The feature modules' place() as on the Unbound base, for the stock base's tests."""
    for n, mod in STEPS.items():
        monkeypatch.setattr(mod, 'place', lambda n=n: fsh.place(n))


def image(mod, data):
    """mod's Image, its DDR2 code where ssim runs it."""
    i = mod.Image(data)
    i.e2.pm.update(fsh.code_words(i.e2))
    return i


# ------------------------------------------------------------------ the slots
def sections(name):
    dm, pm = fsh.place(name)
    if name == 'click':
        return tc.assemble(pm)[0]
    return sasm.assemble(STEPS[name].nam_asm(dm, pm), name)[0]


def ddr_code(name):
    sec, = (s for s in sections(name) if s.kind == 'pm' and s.addr >= fsh.DDR_VISA)
    return sec


@pytest.mark.parametrize('name', STEPS)
def test_visa_keeps_the_instructions(name):
    """Every instruction is a 48-bit one to the VISA decoder too, none a type 10 (ISA only), and reads as at an ISA address."""
    sec = ddr_code(name)
    sw = {sec.addr + 3 * i + k: w >> 32 - 16 * k & 0xffff for i, w in enumerate(sec.words) for k in range(3)}
    got = visa_dis.disasm(sw, sec.addr, sec.addr + 3 * len(sec.words))
    assert [g.addr for g in got] == [sec.addr + 3 * i for i in range(len(sec.words))]
    assert not [hex(w) for w in sec.words if w >> 46 == 3]
    end = sec.addr + 3 * len(sec.words)
    for g in got:                                               # a branch or loop inside goes to an instruction's first parcel
        for h in re.findall(r'0x(64[0-9a-f]{4})\b', g.text):
            assert sec.addr <= int(h, 16) < end and (int(h, 16) - sec.addr) % 3 == 0, g.text


@pytest.mark.parametrize('name', STEPS)
def test_pack(name):
    """The LDR words read back as the sections."""
    secs = sections(name)
    head = [0] * 384
    raw = head + [w for s in secs for w in fsh.pack(s)] + [0] * 8
    im = visa_dis.parse_entry2(struct.pack('<%dI' % len(raw), *raw))
    code = ddr_code(name)
    assert fsh.code_words(im) == {code.addr + 3 * i: w for i, w in enumerate(code.words)}
    assert im.dm == {s.addr + i: w for s in secs if s.kind == 'dm' and any(s.words)       # else a zero fill
                     for i, w in enumerate(s.words)}


def test_slots_apart():
    slots = fsh.SLOTS.values()
    data = sorted((s.dm, s.dm + s.n_dm) for s in slots if s.n_dm)
    code = sorted((a, a + n) for s in slots for a, n in ((s.code, s.n_code), (s.table, s.n_table)) if n)
    guards = sorted((s.guard, s.guard + s.n_guard) for s in slots if s.n_guard)
    for spans, rooms in ((data, fsh.SPARE_DM), (code, (fsh.CODE,)), (guards, (fsh.GUARDS,))):
        assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))
        assert all(any(lo <= a and b <= hi for lo, hi in rooms) for a, b in spans)
    assert fsh.CODE[1] == td.RING


def test_known_bases_only(base):
    e2 = bytearray(fsh.entry2(base))
    assert fsh.nam(e2)
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if stock and os.path.exists(stock):
        assert not fsh.nam(fsh.entry2(kp.load_l6ia_from_any(stock)[0]))
    struct.pack_into('<I', e2, 4 * 43468, 0xe6700)
    with pytest.raises(SystemExit, match='not a known Floor base'):
        fsh.nam(e2)


def test_install_refuses(full, base):
    """Too big for the slot, words another block loads, or other code than the stock's under the guards."""
    e2, secs = fsh.entry2(base), sections('fx_gate')
    out, _ = fsh.install(e2, 'fx_gate', secs)
    assert len(out) == len(e2)
    with pytest.raises(SystemExit, match='its slot'):
        fsh.install(e2, 'fx_gate', sections('gate_sidechain'))
    with pytest.raises(SystemExit, match='overlaps'):
        fsh.install(fsh.entry2(full), 'fx_gate', secs)
    with pytest.raises(SystemExit, match='not the stock code'):
        fsh.install(out, 'fx_gate', secs)


def test_nothing_runs_the_code_under_the_guards(base):
    """The stock code there is that of primitives 0x0105 and 0x0104 alone, which no graph of the base has."""
    lo, hi = fsh.GUARDS
    img = visa_dis.parse_entry2(fsh.entry2(base))
    used = kp.stock_prims_in_use(base, kp.FLOOR_DB)
    rows = {registry_row(fsh.entry2(base), p)[0] + 5: p for p in (0x104, 0x105)}
    assert not {0x104, 0x105} & set(used)
    assert {a for a, w in img.dm.items() if lo - 1 <= w < hi} == set(rows)
    num = re.compile(r'0x[0-9a-f]+', re.I)
    for a, w in img.pm.items():
        if not lo - 1 <= a < hi:
            assert not any(lo - 1 <= int(h, 16) < hi for h in num.findall(visa_dis.isa_text(w, a) or '')), hex(a)
    end = visa_dis.isa_text(img.pm[lo - 2], lo - 2), visa_dis.isa_text(img.pm[lo - 3], lo - 3), visa_dis.isa_text(img.pm[lo - 4], lo - 4)
    assert any('RTS' in t or 'JUMP' in t.upper() for t in end), end          # nothing falls into it


def test_the_room_is_free(base):
    """No LDR block, word, branch or immediate of the Unbound base names the DDR2 from Heap 6's end to Heap c, or the spare on-chip
    words (their only blocks there: the stock's zero fill of the heaps)."""
    img = td.Image(base)
    td.test_no_code_names_the_free_ddr2_the_ring_takes([img], None, 'stock')
    inside = [lambda v, lo=lo, hi=hi: lo <= v < hi for lo, hi in fsh.SPARE_DM]
    num = re.compile(r'0x[0-9a-f]+', re.I)
    assert not [hex(a) for a, w in img.e2.dm.items() if any(f(a) or f(w) for f in inside)]
    for a, w in img.e2.pm.items():
        assert not any(f(int(h, 16)) for h in num.findall(visa_dis.isa_text(w, a) or '') for f in inside), hex(a)


@pytest.mark.parametrize('names', [[n] for n in STEPS] + [list(STEPS)], ids=lambda n: '+'.join(n))
def test_dsp_memory(base, alone, full, names):
    """Entry 2 differs in the slots, the features' registry rows, the metronome's row and DI Delay's ring alone."""
    a, b = (visa_dis.parse_entry2(fsh.entry2(d)) for d in (base, full if len(names) > 1 else alone[names[0]]))
    rows, room, guards = set(), set(), set()
    for n in names:
        s = fsh.SLOTS[n]
        rows |= set(range(s.dm, s.dm + s.n_dm)) | set(range(s.table, s.table + s.n_table))
        room |= set(range(fsh.sw(s.code), fsh.sw(s.code + s.n_code))) | set(range(fsh.sw(s.table), fsh.sw(s.table + s.n_table)))
        guards |= set(range(s.guard, s.guard + s.n_guard))
        at = [r[:2] for r in STEPS[n].ROWS] if n in ('di_blend', 'gate_sidechain') else [(fg.READER, 4), (fg.READER, 5)] \
            if n == 'fx_gate' else [(fc.NAM_PRIM[0], k) for k in range(8)]
        rows |= {registry_row(fsh.entry2(base), rid)[0] + k for rid, k in at}
    if 'di_blend' in names:
        room |= set(range(fsh.sw(td.RING), fsh.sw(td.RING + td.RING_N)))
    assert a.pm.keys() == b.pm.keys() and {k for k in b.pm if a.pm[k] != b.pm[k]} <= guards
    assert {k for k in b.dm if a.dm.get(k) != b.dm[k]} <= rows and a.dm.keys() <= b.dm.keys()
    assert {k for k in b.sw if a.sw.get(k) != b.sw[k]} <= room and a.sw.keys() <= b.sw.keys() and not room & a.sw.keys()


# ------------------------------------------------------------------ the kernels, by the stock base's tests
def test_metronome(monkeypatch, alone, base):
    """The kernel at its DDR2 address clicks; its row is on a primitive neither the base nor its NAM uses."""
    pm = fsh.place('click')[1]
    monkeypatch.setattr(tc, 'BASE', pm)
    for time in (0.1, 0.125):
        assert tc.onsets(tc.Click(time=time).run(int(4.5 * time * tc.FS))) == [round(k * time * tc.FS) for k in range(5)]
    code = fsh.code_words(visa_dis.parse_entry2(fsh.entry2(alone['click'])))
    assert code == {pm + 3 * i: w for i, w in enumerate(tc.assemble(pm)[0][0].words)}
    _, row = registry_row(fsh.entry2(alone['click']), fc.NAM_PRIM[0])
    assert row == [fc.NAM_PRIM[0]] + fc.TEMPLATE_ROW[1:5] + [pm] + fc.TEMPLATE_ROW[6:]
    assert fc.NAM_PRIM in kp.UNUSED_SHARC_PRIMS
    used = kp.stock_prims_in_use(base, kp.FLOOR_DB)
    assert fc.NAM_PRIM[0] not in used and fc.patch_click.PRIM[0] in used


@pytest.mark.parametrize('build', ['alone', 'full'])
@pytest.mark.parametrize('test', ['test_hiss_under_the_threshold_is_gated', 'test_a_signal_over_the_threshold_passes',
                                  'test_each_reader_its_own_knobs', 'test_other_pids_go_to_the_stock_control_function',
                                  'test_a_full_table_gates_both_sides_of_a_new_stereo_block'])
def test_fx_gate(alone, full, build, test):
    for args in ((False,), (True,)) if 'stereo' in test else ((),):
        getattr(tg, test)(tg.Dsp(image(tg, full if build == 'full' else alone['fx_gate'])), *args)


@pytest.mark.parametrize('build', ['alone', 'full'])
def test_fx_gate_off(base, alone, full, build):
    tg.test_without_knobs_or_off_as_stock([image(tg, base)], tg.Dsp(image(tg, full if build == 'full' else alone['fx_gate'])))


@pytest.mark.parametrize('build', ['alone', 'full'])
@pytest.mark.parametrize('test, args', [
    ('test_an_untracked_core_is_as_stock', ()), ('test_a_sidechained_gate_takes_input_as_key', (0, 2)),
    ('test_a_sidechained_gate_takes_input_as_key', (1, 4)), ('test_other_buses_do_not_arm', ()),
    ('test_knob_off_keeps_its_own_key', ()), ('test_each_core_its_own_knob', ()),
    ('test_a_full_table_keys_both_cores_of_a_new_stereo_gate', (False,)), ('test_a_full_table_keys_both_cores_of_a_new_stereo_gate', (True,)),
    ('test_a_noise_gate_disarms_meters_that_didnt_run', ()), ('test_other_pids_go_to_the_stock_control_function', ())])
def test_gate_sidechain(alone, full, build, test, args):
    getattr(ts, test)(ts.Dsp(image(ts, full if build == 'full' else alone['gate_sidechain'])), *args)


def test_wrappers_chain(slots, full):
    """All on: the Input Sidechain and the FX Loop gate hand on to DI Blend's guards, and it still captures Input 1A."""
    _, di = sasm.assemble(fd.nam_asm(*fsh.place('di_blend')), 'di')
    _, gate = sasm.assemble(fg.nam_asm(*fsh.place('fx_gate'), di['G_ENTRY_2618']), 'gate')
    nexts = {name: v for _, _, v, name, _ in fs.ROWS}
    _, sc = sasm.assemble(fs.nam_asm(*fsh.place('gate_sidechain'), dict(nexts, NEXT_25E6=di['G_ENTRY_25E6'],
                                                                        NEXT_2390=di['G_ENTRY_2390'])), 'sc')
    e2 = fsh.entry2(full)
    assert registry_row(e2, fg.READER)[1][5] == gate['G_ENTRY_2618'] and registry_row(e2, 0x261a)[1][5] == di['G_ENTRY_261A']
    for rid, k, _, _, entry in fs.ROWS:
        assert registry_row(e2, rid)[1][k] == sc.get('G_' + entry, sc[entry])
    dsp = ts.Dsp(image(ts, full))
    dsp.s.wr(di['DB_ON'], 1)
    dsp.knob(True)
    dsp.input_a(0, [ts.ramp(0.2), ts.ramp(0.6)])
    cap = [td.u2f(dsp.s.rd(di['DB_CAP'] + k)) for k in range(16)]
    assert cap == pytest.approx(ts.half_sum(ts.ramp(0.2), ts.ramp(0.6)), abs=1e-6)


# ------------------------------------------------------------------ the guards
@pytest.fixture
def ran(monkeypatch):
    """Every address ssim runs."""
    seen, step = [], ssim.Sim.step
    monkeypatch.setattr(ssim.Sim, 'step', lambda self: (seen.append(self.pc), step(self))[1])
    return seen


def ddr2(ran):
    got = {a for a in ran if a >= fsh.DDR_VISA}
    ran.clear()
    return got


def di_calls(dsp):
    """The wrapped primitives of an Output, an Input and a Return, as the graph runs them -> the registers after each."""
    dsp.put(td.IN, td.X_L)
    out = dsp.capture() + [dsp.process(0x25e6, 3, i1=td.IN)]
    return out + [dsp.process(rid, bus, i2=td.OUT) for rid in (0x261a, 0x2618) for bus in (0, 3)]


@pytest.mark.parametrize('simd', [False, True])
def test_guard_keeps_every_register(full, simd):
    """Each guard goes on with its registers as it was called: to the row's old code while off, else to ours."""
    e2 = fsh.entry2(full)
    im = visa_dis.parse_entry2(e2)
    slots = {n: s for n, s in fsh.SLOTS.items() if s.n_guard}
    slots.pop('di_blend')
    di = sasm.assemble(fd.nam_asm(*fsh.place('di_blend')), 'di')[1]
    entries = {(n, s.guard + k): 6 for n, s in slots.items() for k in range(0, s.n_guard, 6)}
    # DI Blend's: what its guard reads (None: the bus in the instance) -> (on, off)
    ours = {'ENTRY_25E6': {None: (8, 3)}, 'ENTRY_2390': {'DB_ARM': (1, 0)}, 'ENTRY_261A': {None: (5, 5), 'DB_ON': (1 << 5, ~(1 << 5) & 0x3fff)},
            'ENTRY_2618': {None: (3, 3), 'DB_ON': (1 << 13, 0x1fff)}}
    entries.update({('di_blend', di['G_' + e]): 10 for e in ours})
    reads = {di['G_' + e]: r for e, r in ours.items()}
    rows = {registry_row(e2, r)[1][5] for r in (0x25e6, 0x2390, 0x261a, 0x2618, fs.CORE)}
    assert rows <= {g for _, g in entries}
    flags = {n: sasm.assemble(STEPS[n].nam_asm(*fsh.place(n)), n)[1]['GUARD_ON'] for n in slots}
    for (n, g), size in entries.items():
        s = fsh.SLOTS[n]
        for flag in (0, 1):
            sim = ssim.Sim()
            sim.pm, sim.dm = dict(im.pm), dict(im.dm)
            for k in range(len(sim.u)):
                if k < 16 or 0x50 <= k < 0x60:
                    sim.u[k] = 0x1000 + k
            sim.u[ssim.U_MODE1] = ssim.PEYEN if simd else 0
            sim.u[0x10] = td.INST
            for name, v in reads.get(g, {n: (1, 0)}).items():
                at = td.INST if name is None else flags[n] if n in flags else di[name]
                sim.wr(at, v[1 - flag])
                if n in flags or not flag:                      # on: the word behind, the other half in SIMD mode, is anything
                    sim.wr(at + 1, v[1 - flag])
            before = list(sim.u)
            sim.pc = g
            for _ in range(12):
                sim.step()
                if not g <= sim.pc < g + size:
                    break
            assert (fsh.sw(s.code) <= sim.pc < fsh.sw(s.code + s.n_code)) == bool(flag), (hex(g), flag, hex(sim.pc))
            # S0 and S1 not where the guard reads the bus through I0 in SIMD mode: ssim's direct loads leave them, the manual's word on
            # that wasn't checked, and the process code takes nothing in them (its arguments are I0, I1, I2, I8)
            regs = list(range(16)) + list(range(0x10, 0x50)) + list(range(0x52 if None in reads.get(g, {}) else 0x50, 0x60))
            assert [sim.u[k] for k in regs] == [before[k] for k in regs]


def test_nothing_on_nothing_from_ddr2(full, base, ran):
    """After the boot, and with every feature turned off again, no wrapped primitive fetches from DDR2 and all do as the base's; only
    bus 8's writer, once a block, looks whether DI Blend is on."""
    di = sasm.assemble(fd.nam_asm(*fsh.place('di_blend')), 'di')[1]
    arm = set(range(di['ENTRY_25E6'], di['ENTRY_2390']))
    dsp, stock = td.Dsp(image(td, full)), td.Dsp(image(td, base))
    want = di_calls(stock)
    ran.clear()
    assert di_calls(dsp) == want and ddr2(ran) <= arm
    dsp.ctrl(td.code(0, 2, 0.0))
    assert ddr2(ran)
    di_calls(dsp)
    assert ddr2(ran)
    dsp.ctrl(td.code(0, 2, None))
    ran.clear()
    after = di_calls(dsp)
    assert ddr2(ran) <= arm
    di_calls(stock)                                             # as often as ours: it reads what the calls before left
    assert after == di_calls(stock)


def test_di_enters_ddr2_for_its_buses_alone(full, ran):
    """On, the writers of other buses, meters that aren't armed and the readers of buses no DI goes to stay on chip."""
    dsp = td.Dsp(image(td, full))
    dsp.ctrl(td.code(0, 1, 0.0))                                # Multi
    dsp.capture()
    ran.clear()
    dsp.process(0x25e6, 3, i1=td.IN), dsp.meter()
    assert not ddr2(ran)
    for bus in range(14):
        dsp.read(bus)
        assert bool(ddr2(ran)) == (bus in td.TARGETS[1]), bus


def test_gates_off_again_leave_ddr2(full, ran):
    """The two gates' flags: on while any instance is, off with the last one."""
    g = tg.Dsp(image(tg, full))
    x = [0.001] * 16
    for inst in (tg.INST, tg.INST + 0x40):
        g.block(x, inst=inst)
    ran.clear()
    for inst, on in ((tg.INST, 1), (tg.INST + 0x40, 1), (tg.INST, 0)):
        assert not g.ctrl(tg.pg.GATE_PID, on, inst)
        ran.clear()
        g.block(x)
        assert ddr2(ran)
    g.ctrl(tg.pg.GATE_PID, 0, tg.INST + 0x40)
    ran.clear()
    g.block(x)
    assert not ddr2(ran)
    s = ts.Dsp(image(ts, full))
    for on in (True, False):
        s.knob(on)
        ran.clear()
        s.writer(0)
        assert bool(ddr2(ran)) == on


@pytest.mark.parametrize('test, args', [('test_each_target', (k,)) for k in range(13)] + [
    ('test_four_outputs_add_up', ()), ('test_once_a_capture', ()), ('test_level', (-12.34,)), ('test_level', (12.0,)),
    ('test_other_values_go_on', ()), ('test_the_delay_code_sets_the_delay_and_goes_no_further', (960, 960)),
    ('test_dsp1_never_writes_the_ring', ())])
def test_di_blend(slots, alone, test, args):
    getattr(td, test)(td.Dsp(image(td, alone['di_blend'])), *args)


@pytest.mark.parametrize('test, args', [
    ('test_stock_readers_run', ()), ('test_off_is_the_stock', ()), ('test_registers_with_the_di_on', ()),
    ('test_the_ring_is_zero_filled', ()), ('test_the_di_comes_d_samples_late', (17, False)),
    ('test_the_di_comes_d_samples_late', (960, True)), ('test_two_blocks_two_delays_on_one_bus', ()),
    ('test_off_and_on_again_plays_nothing_old', (17,)), ('test_off_and_on_again_plays_nothing_old', (960,)),
    ('test_mono_buses_delay_too', ()), ('test_zero_delay_is_the_capture_itself', ())])
def test_di_blend_against_the_base(slots, base, alone, test, args):
    getattr(td, test)([image(td, base), image(td, alone['di_blend'])], *args)


# ------------------------------------------------------------------ the whole features
def test_model_and_knobs(base):
    """The two gates' and DI Blend's knobs in Entries 0, 4 and 5 are the stock base's."""
    for mod, step, name in ((tg, fg, 'fx_gate'), (ts, fs, 'gate_sidechain')):
        images = [mod.Image(base), mod.Image(fo.overlay(base, [name]))]
        for model in step.MODELS:
            mod.test_entry0(images, model)
            if mod is tg:
                tg.test_knobs(images, model), tg.test_knobs_reach_each_reader(images, model)
            else:
                ts.test_knob(images, model), ts.test_knob_reaches_each_core(images, model)
        mod.test_other_models_unchanged(images)


def test_di_blend_end_to_end(m4emu, slots, base):
    """The Unbound base's own Entry 0 with DI Blend's code: what its knobs send sets the bus gains of its Entry 2."""
    images = [image(td, base), image(td, fo.overlay(base, ['di_blend']))]
    td.test_knob(images), td.test_graph(images), td.test_defaults(m4emu, images)
    u = td.Unit(m4emu, images[1])
    for o in range(4):
        assert u.init(o) >= 0
    u.events.clear()
    td.test_end_to_end(u, td.Dsp(images[1]))


def test_needs(base, alone, full):
    """Beside NAM the features take no Block 3, the Entry 2 budget is what they grow it by, and all four fit."""
    room = bud.free(base, fo.BASES['unbound'])
    grown = {n: len(fsh.entry2(d)) - len(fsh.entry2(base)) for n, d in alone.items()}
    assert all(0 <= bud.needs_on(room)[n]['entry2'] - g <= 8 for n, g in grown.items()), grown
    assert not bud.check(room, list(STEPS)) and room['nam'] and not any(bud.needs_on(room)[n]['block3'] for n in STEPS)
    assert len(fsh.entry2(full)) <= 0x80000


def test_block3_free(monkeypatch):
    """The stock base's features share Block 3: a feature whose words an LDR block of the image holds already fails the build."""
    held = [(1, 0x10, 0xe7300, 0), (2, 0x10, 0xe7400, 0), (1, 0x10, 0x9b000, 0)]        # data, 48-bit code, a block elsewhere
    monkeypatch.setattr(fsh.e2_compact, 'blocks', lambda e2: (None, held))
    code = block3.nw(0xe7400), block3.nw(0xe7410)
    for lo, hi in ((0xe7310, 0xe7320), (0xe72f0, 0xe7300), (code[1], code[1] + 8), (code[0] - 8, code[0]), (0x9b000, 0x9b010)):
        fsh.block3_free(b'', lo, hi, 'a.py')
    fsh.block3_free(b'', 0, 0, 'a.py')                                           # the Unbound base: nothing of Block 3
    for lo, hi, tag in ((0xe730f, 0xe7320, 1), (0xe72f0, 0xe7301, 1), (code[1] - 1, code[1] + 8, 2), (code[0] - 8, code[0] + 1, 2)):
        with pytest.raises(SystemExit, match=rf'a\.py: Block 3 .*LDR tag {tag}.*overlaps {lo:#x}\.\.{hi:#x}'):
            fsh.block3_free(b'', lo, hi, 'a.py')
