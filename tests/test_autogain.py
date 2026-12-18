"""Global Setting Auto-Gain's DSP side: src/sharc/auto_gain.asm in ssim (the Level gain's control function taking the setting out
of USB Input Trim's band and posting it on patch_dist.AG_KEY, map op 0x2's init handing it to a new reader), called the way the
compiled code calls (CJUMP, frames, stack words), and tools/patch_autogain.py's rows on top of tools/patch_usbmon.py's."""
import re
import struct

import pytest

import block3
import patch_amp as pa
import patch_autogain as pg
import patch_dist
import patch_usbmon as pu
import sasm
import ssim

QUIET = dict(log=lambda *_: None)
NEXT, POST, INIT = 0x90100, 0x90200, 0x90400            # stand-ins: next control function, post, op 0x2's init
VALUE, STATE, DATA, NODE = 0x5000, 0x6000, 0x5100, 0x5200
STACK = 0x6800
SEEN = 0x6f00                                           # what the stand-ins saw: 8 words each
f2u = lambda f: struct.unpack('<I', struct.pack('<f', f))[0]
u2f = lambda u: struct.unpack('<f', struct.pack('<I', u))[0]
RET = '    I12 = DM(M7, I6);\n    JUMP (M14, I12) (DB);\n    NOP;\n    RFRAME;'


def dsp():
    src = pg.dsp_asm(0xe7a00, 0xe5200, NEXT)
    for k, v in (('ORIG_INIT_2', INIT), ('POST', POST)):
        src, n = re.subn(r'(\.equ %s,\s*)0x[0-9a-fA-F]+' % k, r'\g<1>%#x' % v, src)
        assert n == 1, k
    src += f"""
.section pm 0x90000
H_CTRL:
    CJUMP CTRL_80 (DB);
    DM(I7, M7) = R2;
    DM(I7, M7) = h1 - 1;
h1: RTS;
H_INIT:
    CJUMP INIT_2 (DB);
    DM(I7, M7) = R2;
    DM(I7, M7) = h2 - 1;
h2: RTS;
.section pm {NEXT:#x}
    R0 = DM({SEEN:#x});
    R0 = R0 + 1;
    DM({SEEN:#x}) = R0;
    DM({SEEN + 1:#x}) = R4;
    DM({SEEN + 2:#x}) = R8;
    DM({SEEN + 3:#x}) = R12;
    I4 = R8;
    R0 = DM(0, I4);
    DM({SEEN + 4:#x}) = R0;
    R0 = I7;
    DM({SEEN + 5:#x}) = R0;
{RET}
.section pm {POST:#x}
    R0 = DM({SEEN + 8:#x});
    R0 = R0 + 1;
    DM({SEEN + 8:#x}) = R0;
    DM({SEEN + 9:#x}) = R4;
    DM({SEEN + 10:#x}) = R8;
    DM({SEEN + 11:#x}) = R12;
    R0 = DM(1, I6);
    R1 = DM(2, I6);
    R0 = R0 OR R1;
    R1 = DM(3, I6);
    R0 = R0 OR R1;
    DM({SEEN + 12:#x}) = R0;
    R0 = 0x55;
    R1 = R0; R2 = R0; R4 = R0; R8 = R0; R12 = R0; I4 = R0;
    R0 = 0;
{RET}
.section pm {INIT:#x}
    R0 = DM({SEEN + 24:#x});
    R0 = R0 + 1;
    DM({SEEN + 24:#x}) = R0;
    DM({SEEN + 25:#x}) = R4;
    DM({SEEN + 26:#x}) = R12;
    R0 = 0x77;
    R1 = R0; R2 = R0; R4 = R0; R8 = R0; R12 = R0; I4 = R0;
    R0 = DM({SEEN + 27:#x});
{RET}
"""
    secs, syms = sasm.assemble(src, 'auto_gain_test')
    s = ssim.Sim()
    s.load(secs)
    return s, syms


def frame(s):
    """The C runtime's registers: M5 0, M6 1, M7 -1, M13 and M14 1, a stack; R3 and I5 as a callee keeps them."""
    for k, v in ((0x25, 0), (0x26, 1), (0x27, 0xffffffff), (0x2d, 1), (0x2e, 1), (0x16, STACK), (0x17, STACK), (3, 0x1234),
                 (0x15, 0x4321)):
        s.u[k] = v
    for k in range(32):
        s.wr(SEEN + k, 0)


def kept(s):
    assert (s.u[0x16], s.u[0x17]) == (STACK, STACK), 'I6 and I7 as they came'
    assert (s.u[3], s.u[0x15]) == (0x1234, 0x4321)


def ctrl(s, syms, pid, word):
    """The control function as the framework calls it -> (calls of the next one, its pid, pointer, value word; posts)."""
    frame(s)
    s.wr(VALUE, word & 0xffffffff)
    s.u[4], s.u[8], s.u[12] = pid, VALUE, STATE
    s.call(syms['H_CTRL'])
    kept(s)
    nxt = tuple(s.rd(SEEN + k) for k in range(5))
    assert nxt[0] == 1, 'the next control function once'
    assert s.rd(SEEN + 5) == STACK - 2, 'it gets the caller\'s frame'
    assert nxt[3] == STATE, 'the gain\'s state as it came'
    return (nxt[1], nxt[2], nxt[4]), s.rd(SEEN + 8)


def band(off, rest):
    return f2u(rest + pg.BAND * (pg.BAND_K0 + off))


@pytest.mark.parametrize('rest', [-60.0, 0.0, 18.0, 1000 * 3 - 12.5, 1000 * 4 + 20.0])
@pytest.mark.parametrize('off', [0, 1])
def test_the_band_comes_off_and_the_rest_goes_on(off, rest):
    s, syms = dsp()
    s.wr(syms['AG_VAL'], f2u(1.0) if not off else 0)        # the other state: a change
    (pid, ptr, word), posts = ctrl(s, syms, 1, band(off, rest))
    assert (pid, ptr) == (1, VALUE) and u2f(word) == pytest.approx(rest, abs=1e-3)
    assert s.rd(syms['AG_VAL']) == (f2u(1.0) if off else 0)
    assert posts == 1
    assert (s.rd(SEEN + 9), s.rd(SEEN + 10), s.rd(SEEN + 11)) == (patch_dist.AG_KEY[1], patch_dist.AG_KEY[2],
                                                                   f2u(1.0) if off else 0)
    assert patch_dist.AG_KEY[0] == 1, 'post keys on (M14 = 1, R4, R8)'
    assert s.rd(SEEN + 12) == 0, 'its three stack words 0'


def test_each_band_posts_changed_or_not():
    """The M4 sends the band after each rebuild, when readers may be new: each one posts."""
    s, syms = dsp()
    for off, rest in ((0, -6.0), (1, -6.0), (1, 0.0), (0, 0.0)):
        assert ctrl(s, syms, 1, band(off, rest))[1] == 1
        assert s.rd(SEEN + 11) == (f2u(1.0) if off else 0)


def test_usb_monitor_codes_keep_the_setting():
    s, syms = dsp()
    ctrl(s, syms, 1, band(1, 0.0))
    for word in (f2u(-6.0 + 1000 * 3), f2u(-6.0), f2u(0.0)):
        (pid, ptr, w), posts = ctrl(s, syms, 1, word)
        assert w == word and posts == 0
    assert s.rd(syms['AG_VAL']) == f2u(1.0)


@pytest.mark.parametrize('pid, word', [(1, f2u(v)) for v in (0.0, -120.0, 4999.0, 30000.0, 1e30, -1e30, -20000.0,
                                                         # the Phones block's K 5..24 and USB In 3/4 Trim's K 30, DI Blend's band
                                                         5000.0 - 6, 12000.0 - 6, 24000.0 + 12, 30000.0 - 60, 45000.0, 100000.5, 145000.5)]
                         + [(p, band(1, 0.0)) for p in (0, 2, 3, 100)] + [(2, 7)])
def test_everything_else_reaches_the_next_control_function_unchanged(pid, word):
    s, syms = dsp()
    (p, ptr, w), posts = ctrl(s, syms, pid, word)
    assert (p, ptr, w, posts) == (pid, VALUE, word, 0)
    assert s.rd(syms['AG_VAL']) == 0


def init(s, syms, key, ret=4):
    """Op 0x2's init as the map calls it (node R4, 3 R8, data R12) -> (R0, inits, posts)."""
    frame(s)
    for k, v in enumerate(key):
        s.wr(DATA + k, v)
    s.wr(SEEN + 27, ret & 0xffffffff)
    s.u[4], s.u[8], s.u[12] = NODE, 3, DATA
    s.call(syms['H_INIT'])
    kept(s)
    assert (s.rd(SEEN + 25), s.rd(SEEN + 26)) == (NODE, DATA), 'the stock init gets the node and the data'
    return s.u[0], s.rd(SEEN + 24), s.rd(SEEN + 8)


def test_a_new_reader_gets_off_posted():
    """Posted, not pushed: a push runs the readers' handlers, which the map has not set up during its init (RAM test 1:
    re-adding the block while Off crashed the unit)."""
    s, syms = dsp()
    s.wr(syms['AG_VAL'], f2u(1.0))
    r0, inits, posts = init(s, syms, patch_dist.AG_KEY)
    assert (r0, inits, posts) == (4, 1, 1), 'the stock init\'s result'
    assert (s.rd(SEEN + 9), s.rd(SEEN + 10), s.rd(SEEN + 11)) == (patch_dist.AG_KEY[1], patch_dist.AG_KEY[2], f2u(1.0))
    assert s.rd(SEEN + 12) == 0, 'its three stack words 0'


def test_the_init_calls_no_push():
    src = pg.dsp_asm(0xe7a00, 0xe5200)
    calls = re.findall(r'^\s*CJUMP\s+(\w+)', src, re.M)
    assert sorted(calls) == ['ORIG_INIT_2', 'POST', 'POST'], calls
    assert '.equ PUSH' not in src


@pytest.mark.parametrize('key, val, ret', [(patch_dist.AG_KEY, 0, 4), ((1, 33, 1), 1.0, 4), ((1, 201, 0), 1.0, 4),
                                           ((2, 201, 1), 1.0, 4), (patch_dist.AG_KEY, 1.0, -1)])
def test_other_readers_on_or_a_failed_init_post_nothing(key, val, ret):
    s, syms = dsp()
    s.wr(syms['AG_VAL'], f2u(val) if val else 0)
    r0, inits, posts = init(s, syms, key, ret)
    assert (r0, inits, posts) == (ret & 0xffffffff, 1, 0)


def test_dsp_comes_after_the_features_before_it_in_block3():
    # bass's own, last: next's features keep the places next gives them, in a build with it or without
    assert block3.FEATURES[-1] == (pg.FLAG, 'patch_autogain')
    env = {f: '1' for f, _ in block3.FEATURES}
    env['HX_NAM_SLOTS'] = '0'
    dm, pm = block3.place(pg.FLAG, env)
    n_dm, n_pm = pg.dsp_size()
    assert dm + n_dm == block3.nw(pm) and pm % 2 == 0 and dm >= block3.room(0)[0]


# ---- the firmware tools/patch_autogain.py builds

@pytest.fixture(scope='module')
def built():
    import os
    stock = os.environ.get('HX_STOMP_HXF')
    if not stock:
        pytest.skip('HX_STOMP_HXF is not set')
    data = pa.load_l6ia_from_any(stock)[0]
    usb = pu.patch_dsp(data, **QUIET)
    return data, pg.patch_dsp(data, **QUIET), usb, pg.patch_dsp(usb, **QUIET)


def _e2(data):
    e = pa.l6ia.parse(data)[2]
    return data[e['payload_off']: e['payload_off'] + e['payload_len']]


@pytest.mark.firmware
def test_rows_alone_and_after_usb_monitor(built):
    data, alone, usb, both = built
    dm, pm = pg.dsp_place()
    _, stock_gain = pg.registry_row(_e2(data), pg.GAIN)
    _, stock_recv = pg.registry_row(_e2(data), pg.OP_RECV)
    _, usb_gain = pg.registry_row(_e2(usb), pg.GAIN)
    assert stock_gain[4:6] == [pg.GAIN_CTRL, pu.GAIN_PROC] and stock_recv[5] == pg.RECV_INIT
    assert usb_gain[4] != pg.GAIN_CTRL, 'USB Monitor wraps it first'
    for img, nxt in ((alone, pg.GAIN_CTRL), (both, usb_gain[4])):
        _, syms = pa.sasm.assemble(pg.dsp_asm(dm, pm, nxt), 'auto_gain.asm')
        _, gain = pg.registry_row(_e2(img), pg.GAIN)
        _, recv = pg.registry_row(_e2(img), pg.OP_RECV)
        assert gain == stock_gain[:4] + [syms['CTRL_80']] + stock_gain[5:], 'ours outermost, the process code stock'
        assert recv == stock_recv[:5] + [syms['INIT_2']] + stock_recv[6:]


@pytest.mark.firmware
def test_only_entry2_changes(built):
    data, alone, _, _ = built
    old, now = pa.l6ia.parse(data), pa.l6ia.parse(alone)
    for k, (a, b) in enumerate(zip(old, now)):
        if k != 2:
            assert data[a['payload_off']: a['payload_off'] + a['payload_len']] == \
                alone[b['payload_off']: b['payload_off'] + b['payload_len']], f'entry {k}'
