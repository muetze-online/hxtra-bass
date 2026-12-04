"""DI Blend: src/sharc/di_blend.asm in ssim, with stand-ins for what it hands on to. USB out's writer with channel 5 arms the
Input block's two meters, which capture (L + R) / 2; the stereo bus reader on the Main bus (2) adds DB_GAIN times the capture
into both halves of its 32 output words, once a capture; every other instance runs as it came."""
import re
import struct

import pytest

import block3
import patch_diblend as pd
import sasm
import ssim

NEXT_A, NEXT_M, BUS_RD = 0x90100, 0x90200, 0x90300       # stand-ins: what 0x2aac / 0x2390 hand on to, the stock bus reader
HITS = 0x6f00                       # the stand-ins count their calls at HITS + 0 (0x2aac), + 1 (0x2390), + 2 (the bus reader)
CTX, IN_L, IN_R, OUT = 0x6100, 0x6200, 0x6220, 0x6300
BUS = [0.01 * k for k in range(32)]                       # what the stock reader leaves at I2: L 0..15, R 16..31
X_L = [0.5 * ((-1) ** k) * (k + 1) / 16 for k in range(16)]
X_R = [0.25 * (k % 4) for k in range(16)]
SAVED = (0, 1, 2, 3, 0x11, 0x14, 0x15)                    # R0..R3, I1, I4, I5


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def u2f(u):
    return struct.unpack('<f', struct.pack('<I', u))[0]


def counter(addr, k, body=''):
    return f"""
.section pm {addr:#x}
    R9 = DM({HITS + k:#x});
    R9 = R9 + 1;
    DM({HITS + k:#x}) = R9;{body}
    RTS;
"""


def build(db):
    src = pd.dsp_asm(0xe7a00, 0xe5000, NEXT_A, NEXT_M, db)
    src, n = re.subn(r'(\.equ ORIG_261A,\s*)0x[0-9a-fA-F]+', r'\g<1>%#x' % BUS_RD, src)
    assert n == 1
    fill = ''.join(f'\n    R10 = {f2u(v):#x};\n    DM({k}, I2) = R10;' for k, v in enumerate(BUS))
    src += counter(NEXT_A, 0) + counter(NEXT_M, 1) + counter(BUS_RD, 2, fill)
    secs, syms = sasm.assemble(src, 'di_blend_test')
    s = ssim.Sim()
    s.load(secs)
    for k in range(16):
        s.wr(IN_L + k, f2u(X_L[k]))
        s.wr(IN_R + k, f2u(X_R[k]))
    return s, syms


@pytest.fixture
def dsp():
    return build(-6.0)


def call(s, syms, entry, i0=None, i1=None, i2=None):
    """One instance as the graph calls it; checks that the registers it uses come back."""
    if i0 is not None:
        s.u[0x10] = i0
    if i1 is not None:
        s.u[0x11] = i1
    if i2 is not None:
        s.u[0x12] = i2
    for r in SAVED:
        if r != 0x11:
            s.u[r] = 0x200 + r
    before = s.u[0x11]
    s.call(syms[entry])
    assert [s.u[r] for r in SAVED if r != 0x11] == [0x200 + r for r in SAVED if r != 0x11], 'registers come back'
    assert s.u[0x11] == before, 'I1 back as it came'


def usb_out(s, syms, ch):
    s.wr(CTX + ch, ch)
    call(s, syms, 'ENTRY_2AAC', i0=CTX + ch, i1=0x6400)


def meters(s, syms):
    call(s, syms, 'ENTRY_2390', i0=CTX + 20, i1=IN_L)
    call(s, syms, 'ENTRY_2390', i0=CTX + 21, i1=IN_R)


def bus(s, syms, idx):
    s.wr(CTX + 30 + idx, idx)
    call(s, syms, 'ENTRY_261A', i0=CTX + 30 + idx, i2=OUT)
    return [u2f(s.rd(OUT + k)) for k in range(32)]


def di(g):
    return [g * 0.5 * (a + b) for a, b in zip(X_L, X_R)]


def test_main_bus_gets_the_input_on_both_sides(dsp):
    s, syms = dsp
    usb_out(s, syms, 5)
    meters(s, syms)
    got = bus(s, syms, 2)
    d = di(10 ** (-6 / 20))
    assert got[:16] == pytest.approx([b + x for b, x in zip(BUS[:16], d)], abs=1e-6), 'L: bus + g (L + R) / 2'
    assert got[16:] == pytest.approx([b + x for b, x in zip(BUS[16:], d)], abs=1e-6), 'R: the same DI'


def test_every_call_is_handed_on(dsp):
    s, syms = dsp
    usb_out(s, syms, 5)
    usb_out(s, syms, 0)
    meters(s, syms)
    bus(s, syms, 2)
    bus(s, syms, 1)
    assert [s.rd(HITS + k) for k in range(3)] == [2, 2, 2]


def test_other_usb_channels_arm_nothing(dsp):
    s, syms = dsp
    for ch in (0, 1, 2, 3, 4, 6, 7):
        usb_out(s, syms, ch)
    meters(s, syms)
    assert bus(s, syms, 2) == pytest.approx(BUS, abs=1e-7)


def test_the_phones_bus_is_left_alone(dsp):
    s, syms = dsp
    usb_out(s, syms, 5)
    meters(s, syms)
    assert bus(s, syms, 1) == pytest.approx(BUS, abs=1e-7)
    assert bus(s, syms, 2)[:16] != pytest.approx(BUS[:16], abs=1e-7), 'the capture still waits for the Main bus'


def test_one_add_a_capture(dsp):
    s, syms = dsp
    usb_out(s, syms, 5)
    meters(s, syms)
    bus(s, syms, 2)
    assert bus(s, syms, 2) == pytest.approx(BUS, abs=1e-7), 'no new capture: nothing added'


def test_a_stale_arm_is_dropped_at_the_main_bus(dsp):
    s, syms = dsp
    usb_out(s, syms, 5)
    bus(s, syms, 2)                 # the meters didn't run
    meters(s, syms)                 # later meters (another block's) must not be taken for the input
    assert bus(s, syms, 2) == pytest.approx(BUS, abs=1e-7)


def test_each_block_its_own_capture(dsp):
    s, syms = dsp
    for _ in range(3):
        usb_out(s, syms, 5)
        meters(s, syms)
        got = bus(s, syms, 2)
    d = di(10 ** (-6 / 20))
    assert got[:16] == pytest.approx([b + x for b, x in zip(BUS[:16], d)], abs=1e-6)


def test_off_adds_nothing():
    s, syms = build(None)
    usb_out(s, syms, 5)
    meters(s, syms)
    assert bus(s, syms, 2) == pytest.approx(BUS, abs=1e-7)


@pytest.mark.parametrize('db', [0.0, -12.0, -30.0])
def test_gain_word(db):
    assert u2f(pd.gain_word(db)) == pytest.approx(10 ** (db / 20), rel=1e-6)


def test_dsp_is_last_in_block3():
    assert block3.FEATURES[-1] == (pd.FLAG, 'patch_diblend')
    env = {f: '1' for f, _ in block3.FEATURES}
    env['HX_NAM_SLOTS'] = '2'
    dm, pm = block3.place(pd.FLAG, env)
    n_dm, n_pm = pd.dsp_size()
    assert dm + n_dm == block3.nw(pm) and pm % 2 == 0 and dm >= block3.room(2)[0]


def knob_view(l6ia_bytes):
    """(the Output model's parameters as (slot, name, min, max, default), its meta, its Entry 0 counts)."""
    import firmware
    import kit_patch_amp as kp
    e0, e3 = kp.get_entry_swapped(l6ia_bytes, 0), kp.get_entry_swapped(l6ia_bytes, 3)
    m = kp.find_model(kp.parse_entry3_full(e3), pd.MODEL)
    read = firmware.reader(e0)
    segs = pd.pa._parse_e0_segments(e0)
    A = pd.pa.e0_device(segs)
    tab = struct.unpack('<I', read(A.TAB2_BASE_PTR, 4))[0]
    row = next(tab + 44 * i for i in range(4096) if struct.unpack('<I', read(tab + 44 * i, 4))[0] == m['words'][2])
    params = [(p['slot'], p['name'], p['min'], p['max'], p['default']) for p in m['params']]
    return params, m['meta'], struct.unpack('<3I', read(row + 24, 12))


@pytest.mark.firmware
@pytest.mark.parametrize('shown, counts', [(False, (2, 2, 4)), (True, (4, 4, 4))])
def test_probe_knob(shown, counts):
    import firmware
    stock = firmware.stock()
    params, meta, row = knob_view(stock)
    assert row == (2, 2, 3) and [p[1] for p in params] == ['pan', 'gain', 'select']
    new = pd.patch_knob(stock, shown, log=lambda *_: None)
    params, meta, row = knob_view(new)
    assert params[:3] == knob_view(stock)[0], 'Pan, Level, select stay at slots 1..3 (blob 1 maps them there)'
    assert params[3] == (4, 'DryThru', -120.0, 6.0, -120.0)
    assert row == counts
    n = '4' if shown else '2'
    assert (meta['displayParamCount'], meta['presetParamCount']) == (n, n)
    for e in (1, 2, 4):
        assert pd.kp.get_entry_swapped(new, e) == pd.kp.get_entry_swapped(stock, e)
