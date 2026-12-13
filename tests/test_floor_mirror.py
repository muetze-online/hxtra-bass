"""tools/patch_floor_mirror.py (floor_overlay feature screen_mirror) on the stock Floor base (HELIX_FLOOR_HXF): the code is
Unbound's byte for byte, and the built image's own Entry 0 runs in the emulator: the real registrations, entered as the boot
does, put their stock commands and the three new ones in the editor's command table; the poke writes bytes and calls code; the
screen command replies every row, then only the changed ones. Gegenproben: the stock image's registrations leave 0x50..0x52
empty, and the Unbound base, which has the module, is refused.
Stubbed, so not covered: the reply functions, the stream, the clock and sleep. Not covered: the unit itself (muetze's test)."""
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import m4asm  # noqa: E402
import partition_guard as pg  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402

UNBOUND_SHA256 = '6db707f7d64b4f8bea991311f3ca56357ce745800a705c4c05f36be2f136fd99'    # its m4/floor_mirror.bin, 9a20bfccab9d
TABLE, STRIDE = 0x281c927c, 20          # the editor's command table: {.., handler at +4, check at +8, ..}
LCD, FB, W, H = 0x40008000, 0x285a3f50, 800, 480
STREAM, VTAB, WRITER, PFX, PFX_LEN, REQ = (0x29f80000 + 0x100 * i for i in range(6))
S_WRITE, S_DONE, W_WRITE = 0x29f81000, 0x29f81010, 0x29f81020
needs_clang = pytest.mark.skipif(not os.path.exists(m4asm.CLANG), reason='no clang')


def env(name):
    p = os.environ.get(name)
    if not p or not os.path.exists(p):
        pytest.skip(f'{name} not set')
    return p


@needs_clang
def test_code_is_unbounds():
    assert hashlib.sha256(m4asm.assemble_module(fm.SRC)[0]).hexdigest() == UNBOUND_SHA256


@pytest.fixture(scope='module')
def built(tmp_path_factory):
    """(stock Entry 0, built Entry 0, live.json, the images) of stock + screen_mirror, built through floor_overlay's main."""
    stock = env('HELIX_FLOOR_HXF')
    if not os.path.exists(m4asm.CLANG):
        pytest.skip('no clang')
    out = tmp_path_factory.mktemp('floor') / 'out.hxf'
    argv, sys.argv = sys.argv, ['floor_overlay.py', stock, '-o', str(out), '--features', 'screen_mirror']
    try:
        fo.main()
    finally:
        sys.argv = argv
    a, b = (kp.load_l6ia_from_any(str(p))[0] for p in (stock, out))
    return kp.get_entry_swapped(a, 0), kp.get_entry_swapped(b, 0), json.loads(Path(f'{out}.live.json').read_text()), a, b


def machine(m4emu, e0):
    """The emulator with Entry 0's segments where the boot puts them, all of it allowed to run."""
    m = m4emu.M4(b'\0\0', 0x28ff8000)
    for base, size in ((0x10010000, 0xf0000), (0x20000000, 0x100000), (0x29000000, 0x1000000), (LCD, 0x1000)):
        m.map(base, size)
    for p, n, dst in pg._segments(e0):
        m.load(dst, e0[p:p + n])
    return m


def commands(m):
    return {c: (m.u32(TABLE + STRIDE * c + 4), m.u32(TABLE + STRIDE * c + 8)) for c in range(0x7c)}


@pytest.mark.firmware
def test_image(built):
    """Only segment 0 grows, by the module; behind the move every other segment is as before but the jump; Entry 1 and all
    others are untouched."""
    e0a, e0b, live, a, b = built
    sa, sb = pg._segments(e0a), pg._segments(e0b)
    at = int(live['mirror'], 16)
    assert at == 0x10011870 and [(n, d) for _, n, d in sa[1:]] == [(n, d) for _, n, d in sb[1:]]
    assert sb[0][1] - sa[0][1] == fb_need() and e0b[sb[0][0]:sb[0][0] + sa[0][1]] == e0a[sa[0][0]:sa[0][0] + sa[0][1]]
    changed = {d + i for (pa, n, d), (pb, _, _) in zip(sa[1:], sb[1:])
               for i in range(n) if e0a[pa + i] != e0b[pb + i]}
    assert changed and changed <= set(range(fm.REGALL, fm.REGALL + 8))
    assert all(kp.get_entry_swapped(a, i) == kp.get_entry_swapped(b, i) for i in range(1, 10))


def fb_need():
    return fo.floor_budget.NEEDS['screen_mirror']['m4']


@pytest.mark.firmware
def test_registers_behind_stock(m4emu, built):
    """The firmware's own registration code, stock and patched: the same table but for the three commands."""
    tables = []
    for e0 in built[:2]:
        m = machine(m4emu, e0)
        m.call(fm.REGALL)
        tables.append(commands(m))
    stock, new = tables
    at = int(built[2]['mirror'], 16)
    sym = m4asm.assemble_module(fm.SRC)[1]
    handlers = {0x50: 'fm_peekset', 0x51: 'fm_input', 0x52: 'fm_cmd'}
    assert sum(h != 0 for h, _ in stock.values()) == 35 and all(stock[c] == (0, 0) for c in handlers)
    assert {c: v for c, v in new.items() if v != stock[c]} == {c: (at + sym[s] | 1, 0x280f77fd) for c, s in handlers.items()}


@pytest.mark.firmware
def test_numbers_free(built):
    """No call of the table setter in the stock code registers 0x50..0x52: the boot's registrations above make 35 of the 112, so
    the emulated table alone does not show it. The number is the movs r0, #n before each call."""
    e0, used = built[0], set()
    p, n, dst = next(s for s in pg._segments(e0) if s[2] == 0x28000000)
    for o in range(0, n - 4, 2):
        h, k = struct.unpack_from('<2H', e0, p + o)
        if h & 0xf800 != 0xf000 or k & 0x9000 != 0x9000:        # bl, b.w
            continue
        s = h >> 10 & 1
        d = -(s << 24) | (1 - (k >> 13 & 1 ^ s)) << 23 | (1 - (k >> 11 & 1 ^ s)) << 22 | (h & 0x3ff) << 12 | (k & 0x7ff) << 1
        if dst + o + 4 + d == 0x280ee19c:
            used |= {next(e0[p + o - b] for b in range(2, 16, 2) if e0[p + o - b + 1] == 0x20)}
    assert len(used) == 112 and not used & {0x50, 0x51, 0x52}


def served(m4emu, e0):
    """machine() after the registrations, with the reply path stubbed -> (m, request(command, seq) -> the bytes sent)."""
    m = machine(m4emu, e0)
    m.call(fm.REGALL)
    sent, posted, now = bytearray(), [], [0]
    m.write(STREAM, struct.pack('<I', VTAB))
    m.write(VTAB, struct.pack('<4I', 0, S_WRITE | 1, 0, S_DONE | 1))
    m.write(WRITER, struct.pack('<2I', 0x77, W_WRITE | 1))

    def returns(v):
        return lambda m: m.reg('r0', v)

    def clock(m):
        now[0] += 100
        m.reg('r0', now[0])
    for fn, h in ((0x280ed570, returns(WRITER)), (0x280ed594, returns(PFX_LEN)), (0x280ed5b8, returns(PFX)), (0x280ed5dc, None),
                  (0x280ed620, None), (0x10089148, None), (0x10089168, None), (0x10009bcc, clock), (0x1008971c, None),
                  (0x2808b668, lambda m: posted.append(m.read(m.reg('r0'), 8))), (W_WRITE, None), (S_DONE, returns(0)),
                  (S_WRITE, lambda m: sent.extend(m.read(m.reg('r1'), m.reg('r2'))))):
        m.stub(fn, h)

    def request(cmd, seq):
        sent.clear()
        m.write(REQ + 0xc, struct.pack('<H', seq))
        m.call(m.u32(TABLE + STRIDE * cmd + 4) & ~1, STREAM, REQ)
        return bytes(sent)
    return m, request, posted


@pytest.mark.firmware
def test_poke_and_input(m4emu, built):
    m, request, posted = served(m4emu, built[1])
    ptr, at = int(built[2]['fm_ptr'], 16), 0x29f00800
    for sh in (28, 14, 0):
        request(0x50, 0xc000 | at >> sh & 0x3fff)
    assert m.u32(ptr) == at                                     # live.json names the pointer itself
    code = struct.pack('<4H', 0x4901, 0x6008, 0x4770, 0xbf00) + struct.pack('<I', 0x29f00900)    # ldr r1, =; str r0, [r1]; bx lr
    for b in code:
        request(0x50, 0x8000 | b)
    assert m.read(at, len(code)) == code and m.u32(ptr) == at + len(code)
    m.load(at, code)
    for sh in (28, 14, 0):
        request(0x50, 0xc000 | at >> sh & 0x3fff)
    request(0x50, 0xa000 | 42)
    assert m.u32(0x29f00900) == 42
    request(0x51, 0x8000 | 2 << 12 | 3 << 6 | 0x3f)             # knob 3, one count down
    assert posted == [struct.pack('<4Bi', 2, 3, 0, 0, -1)]


@pytest.mark.firmware
def test_screen(m4emu, built):
    m, request, _ = served(m4emu, built[1])
    m4emu.STEPS, steps = 20_000_000, m4emu.STEPS
    try:
        m.u32(LCD + 0x10, FB)
        m.write(FB, b''.join(struct.pack('<H', y * 7 & 0xffff) * W for y in range(H)))

        def rows(blob):
            msg = blob[8:]                                      # the message's head; the prefix is empty here
            fmt, w, h, n, fb = struct.unpack_from('<4HI', msg)
            assert (fmt, w, h, fb) == (0xf100, W, H, FB) and len(msg) == 76 + n * W * 2 + 12
            bits = struct.unpack_from('<30H', msg, 16)
            return {r: msg[76 + i * W * 2:76 + (i + 1) * W * 2]
                    for i, r in enumerate(r for r in range(H) if bits[r // 16] >> r % 16 & 1)}
        full = rows(request(0x52, 1))
        assert len(full) == H and full[479] == struct.pack('<H', 479 * 7) * W
        assert rows(request(0x52, 2)) == {}
        m.write(FB + 123 * W * 2 + 10, b'\x55\xaa')
        assert list(rows(request(0x52, 3))) == [123]
        assert len(rows(request(0x52, 9))) == H                 # a gap in the seq: everything again
    finally:
        m4emu.STEPS = steps


@pytest.mark.firmware
def test_unbound_base_refused():
    data = kp.load_l6ia_from_any(env('HXTRA_FLOOR_BASE'))[0]
    with pytest.raises(SystemExit, match='has this module already'):
        fm.patch(data)
