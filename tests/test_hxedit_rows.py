"""Tests of hxedit_rows on a small made-up program with the shapes it looks for (no Line 6 data).

With HX_EDIT_APP set (an unpatched HX Edit 3.82, only read) also on the real one."""
import json
import os
import struct

import pytest

import hxedit_patch as hp
import hxedit_rows as hr

NOP, RET = 0xd503201f, 0xd65f03c0
VA = 0x100001000


def mov(r, v):
    return 0x52800000 | v << 5 | r


def csel(d, n, m, cond):
    return 0x1a800000 | m << 16 | {'eq': 0, 'hi': 8}[cond] << 12 | n << 5 | d


def blocks_a_dsp(first=6):
    """The Stomp's 8 (6 before firmware 2.9), the other units' 16 or 8."""
    pair = [mov(8, 6), mov(9, 8)]
    return [0x54000001 | 5 << 5] + (pair if first == 6 else pair[::-1]) + [csel(8, 9, 8, 'hi'), 0x14000004,
                                                                            mov(9, 16), mov(10, 8), csel(8, 10, 9, 'eq')]


# a free block number: the Stomp's 8 in w19 before the loop, picked by csel hi; the XL's csel eq takes w19 too
FREE = [mov(19, 8), NOP, mov(22, 6), NOP, 0x6b09011f, csel(8, 19, 22, 'hi'), 0x14000003, mov(8, 9), 0x14000003,
        mov(8, 16), csel(8, 19, 8, 'eq')]
FREE_NEW = FREE[:5] + [mov(8, 16)] + FREE[6:]
PLACES = [0x54000001 | 5 << 5, mov(8, 6), mov(9, 8), csel(8, 9, 8, 'hi'), 0x14000002, mov(8, 8)]     # a row's places: stays 8
ROUTE = [0xb9400288, 0x51000508, 0x71000d1f, 0x540000a8, 0xb0001d49, 0x91088129, 0xf868d934, 0x14000003, 0xd0001cd4, 0x91114294]
ROUTE_NEW = [0xb9400288, 0x51000508, 0x12000d08, 0xb0001d49, 0x91088129, 0xd0001cd4, 0x91114294, 0x71000d1f, 0x54000048, 0xf868d934]


def functions():
    f = {}
    for k, p in enumerate(hr.EIGHT):
        f[p] = PLACES * (k % 3) + blocks_a_dsp(8 if k % 5 == 0 else 6) + PLACES
    for p, _, count in hr.ONE_A_COLUMN:
        f[p] = f.get(p, []) + [NOP, mov(10, 0x43)] * count
    for p in hr.FREE_ID:
        f[p] = f.get(p, []) + FREE
    f[hr.ORDINALS] = [mov(10, 16), mov(11, 8)] + [NOP] * 7 + [mov(8, 6), csel(19, 11, 8, 'hi')]
    f[hr.ROUTING] = ROUTE
    return f


def program(funcs, universal=True, shift=0):
    """A Mach-O program of FUNCS {symbol prefix: words}, each its own function, the routing's kept in one page."""
    words, syms = [NOP] * shift, []
    for p, w in funcs.items():
        while p == hr.ROUTING and not shift and (len(words) * 4 & 0xfff) + 40 > 0x1000:
            words.append(NOP)
        syms.append((p + 'v', VA + 4 * len(words)))
        words += w + [RET]
    syms.append(('__Zother', VA + 4 * len(words)))
    words += PLACES + [mov(10, 0x43), RET]
    names, table = b'\0', b''
    for n, a in syms:
        table += struct.pack('<IBBHQ', len(names), 0x0e, 1, 0, a)
        names += n.encode() + b'\0'
    code = struct.pack(f'<{len(words)}I', *words)
    head = 32 + 72 + 80 + 24
    at = head + len(code)
    seg = struct.pack('<II16s4Q4I', 0x19, 152, b'__TEXT', VA, len(code), head, len(code), 7, 5, 1, 0)
    sect = struct.pack('<16s16sQQ8I', b'__text', b'__TEXT', VA, len(code), head, 2, 0, 0, 0, 0, 0, 0)
    sym = struct.pack('<6I', 2, 24, at, len(syms), at + len(table), len(names))
    thin = struct.pack('<8I', 0xfeedfacf, hr.ARM64, 0, 2, 2, 176, 0, 0) + seg + sect + sym + code + table + names
    if not universal:
        return thin
    other = b'\xcf\xfa\xed\xfe' + b'x86' * 100
    fat = struct.pack('>II', 0xcafebabe, 2) + struct.pack('>5I', 0x01000007, 3, 64, len(other), 0)
    fat += struct.pack('>5I', hr.ARM64, 0, 512, len(thin), 0)
    return fat.ljust(64, b'\0') + other.ljust(512 - 64, b'\0') + thin


def words_of(data, prefix):
    c = hr.Code(data)
    a, b = c.function(prefix)
    return c.words[a:b]


@pytest.mark.parametrize('universal', [True, False])
def test_patch(universal):
    data = program(functions(), universal)
    assert hr.has_both(data) is False
    new, n = hr.patch(data)
    assert len(new) == len(data) and n == len(hr.EIGHT) + 18 + len(hr.FREE_ID) + 1 + 8
    assert hr.has_both(new) is True
    c = hr.Code(data)
    assert new[:c.off] == data[:c.off] and new[c.off + 4 * len(c.words):] == data[c.off + 4 * len(c.words):]
    for p, w in functions().items():
        got = words_of(new, p)[:len(w)]
        if p == hr.ROUTING:
            assert got == ROUTE_NEW
        elif p == hr.ORDINALS:
            assert got == w[:-1] + [csel(19, 10, 8, 'hi')]
        else:
            diff = [(a, b) for a, b in zip(w, got) if a != b]
            which = next((x for q, x, _ in hr.ONE_A_COLUMN if q == p), ())
            assert diff == ([(mov(9, 8), mov(9, 16))] * (p in hr.EIGHT) + [(mov(10, 0x43), mov(10, 0x41))] * len(which)
                            + [(csel(8, 19, 22, 'hi'), mov(8, 16))] * (p in hr.FREE_ID))
    assert words_of(new, '__Zother') == words_of(data, '__Zother')


def test_places_of_a_row_stay():
    """The places' 8 next to the blocks' 8 in one function: only the blocks' one is found."""
    W = PLACES + blocks_a_dsp() + PLACES + [RET] * 4
    assert hr._eight(W, 0, len(W), 8) == [len(PLACES) + 2]


def test_free_id_only_the_stomps_pick():
    """The register stays 8 for the XL's csel eq; a csel hi of two plain values is no free-id place."""
    W = [NOP] + FREE + [RET]
    assert hr._free_id(W, 0, len(W), False) == [6]
    done = [NOP] + FREE_NEW + [RET]
    assert hr._free_id(done, 0, len(done), True) == [6] and hr._free_id(done, 0, len(done), False) == []
    W = [NOP, mov(19, 8)] + blocks_a_dsp() + [RET]
    assert hr._free_id(W, 0, len(W), False) == []


def test_moves_after_the_drop_stay():
    f = functions()
    new = words_of(hr.patch(program(f))[0], hr._m(hr.EDIT, 'moveBlock'))
    assert [w >> 5 & 0xffff for w in new if w & ~0x1f in (mov(0, 0x41), mov(0, 0x43))] == [0x41, 0x41, 0x41, 0x43, 0x43]


@pytest.mark.parametrize('prefix, change', [
    (hr.EIGHT[0], lambda w: [NOP] * len(w)),
    (hr.EIGHT[3], lambda w: w + blocks_a_dsp()),
    (hr.ONE_A_COLUMN[1][0], lambda w: w + [mov(10, 0x43)]),
    (hr.ORDINALS, lambda w: w[:-1] + [NOP]),
    (hr.FREE_ID[0], lambda w: [NOP if x == mov(19, 8) else x for x in w]),
    (hr.FREE_ID[0], lambda w: w + FREE),
    (hr.ROUTING, lambda w: w[:2] + [0x7100111f] + w[3:]),
    (hr.ROUTING, None),
])
def test_unknown_program_refused(prefix, change):
    f = functions()
    f[prefix] = change(f[prefix]) if change else None
    if change is None:
        del f[prefix]
    for call in (hr.patch, hr.has_both):
        with pytest.raises(hr.RowsError):
            call(program(f))


def test_half_patched_refused():
    data = program(functions())
    new, _ = hr.patch(data)
    c = hr.Code(data)
    i = next(i for i, (a, b) in enumerate(zip(c.words, hr.Code(new).words)) if a != b)
    half = bytearray(new)
    half[c.off + 4 * i:c.off + 4 * i + 4] = data[c.off + 4 * i:c.off + 4 * i + 4]
    for call in (hr.patch, hr.has_both):
        with pytest.raises(hr.RowsError):
            call(bytes(half))


@pytest.mark.parametrize('keep', [(), (0,)], ids=['before-paste', 'paste-only'])
def test_copy_from_before_the_free_id_named(keep):
    """A copy patched before the free block numbers (none, or the paste's only) is neither stock nor done, and check
    says to make a new one."""
    data = program(functions())
    new, _ = hr.patch(data)
    c = hr.Code(data)
    old = bytearray(new)
    free = [i for i, _ in hr.sites(c) if c.words[i] == csel(8, 19, 22, 'hi')]
    assert len(free) == len(hr.FREE_ID) == 2
    for k, i in enumerate(free):
        if k not in keep:
            old[c.off + 4 * i:c.off + 4 * i + 4] = data[c.off + 4 * i:c.off + 4 * i + 4]
    with pytest.raises(hr.RowsError, match='make a new copy'):
        hr.has_both(bytes(old))


def test_routing_over_two_pages_refused():
    """Its adrp reach from their own page, so the ten instructions only move within one."""
    f = functions()
    route = f.pop(hr.ROUTING)
    data = program({hr.ROUTING: route} | f, shift=0x400 - 5)
    with pytest.raises(hr.RowsError, match='two pages'):
        hr.patch(data)


@pytest.mark.parametrize('data', [b'', b'MZ' + bytes(200), b'\xca\xfe\xba\xbe' + bytes(200), b'\xcf\xfa\xed\xfe',
                                  struct.pack('<8I', 0xfeedfacf, hr.ARM64, 0, 2, 0, 0, 0, 0)])
def test_no_program_refused(data):
    with pytest.raises(hr.RowsError):
        hr.patch(data)


# ---- in hxedit_patch: which image gets it, what is said and checked

@pytest.fixture
def app(tmp_path, monkeypatch):
    a = tmp_path / 'HX Edit copy.app'
    (a / 'Contents' / 'Resources').mkdir(parents=True)
    (a / 'Contents' / 'MacOS').mkdir()
    (a / 'Contents' / 'Resources' / 'HelixModelDefs.bin').write_bytes(b'')
    (a / hp.PROGRAM).write_bytes(program(functions()))
    (a / hp.PROGRAM).chmod(0o755)
    monkeypatch.setattr(hp, 'takes_rows', lambda image: image == 'rows')
    return a


def note(app, rows):
    (app / 'Contents' / 'Resources' / hp.MARKER).write_text(json.dumps({'rows': rows}))


def test_patch_rows(app):
    path = app / hp.PROGRAM
    stock = path.read_bytes()
    assert hp.patch_rows(str(app), 'plain') is None and path.read_bytes() == stock
    assert hp.patch_rows(str(app), 'rows', write=False) == 'both' and path.read_bytes() == stock
    assert hp.check_rows(str(app), 'rows') == []
    assert hp.patch_rows(str(app), 'rows') == 'both' and path.read_bytes() == hr.patch(stock)[0]
    assert os.access(path, os.X_OK)
    note(app, 'both')
    assert hp.check_rows(str(app), 'rows') == []
    assert len(hp.check_rows(str(app), 'plain')) == 1
    path.write_bytes(stock)
    assert 'top row only' in hp.check_rows(str(app), 'rows')[0]


def test_unknown_program_left_alone(app):
    path = app / hp.PROGRAM
    path.write_bytes(b'another HX Edit')
    assert 'not a program this knows' in hp.patch_rows(str(app), 'rows') and path.read_bytes() == b'another HX Edit'
    assert hp.check_rows(str(app), 'rows') == []
    note(app, 'both')
    assert len(hp.check_rows(str(app), 'rows')) == 1


def test_without_program(app):
    """The setup page's copy holds the catalog files only."""
    (app / hp.PROGRAM).unlink()
    assert 'setup page' in hp.patch_rows(str(app), 'rows') and hp.check_rows(str(app), 'rows') == []


def test_report(app):
    empty = {k: {} for k in ('models', 'defs', 'types', 'skipped', 'add', 'new_models')}
    said = {}
    for rows in (None, 'both', 'not on Windows yet'):
        out = []
        hp.report(empty | {'rows': rows}, out.append)
        said[rows] = [l for l in out if 'row' in l]
    assert said[None] == [] and 'both block rows' in said['both'][0] and 'Windows' in said['not on Windows yet'][0]


@pytest.mark.firmware
def test_image_signature():
    """KEEPS_SERIAL is in an Entry 0 built with More Blocks, once, at its blob_keep_serial, and not in stock's."""
    pytest.importorskip('unicorn')
    import firmware
    from test_more_blocks import build
    stock = firmware.stock_e0()
    e0, m = build(stock)
    assert hp.KEEPS_SERIAL not in bytes(stock) and bytes(e0).count(hp.KEEPS_SERIAL) == 1
    import patch_amp as pa
    at = bytes(e0).index(hp.KEEPS_SERIAL)
    va = next(dst + at - poff for _, poff, slen, dst, _ in pa._parse_e0_segments(bytearray(e0)) if poff <= at < poff + slen)
    assert 0 < va - (m['blob_keep_serial'] & ~1) < 64


def test_real_program():
    path = os.environ.get('HX_EDIT_APP')
    if not path:
        pytest.skip('HX_EDIT_APP is not set')
    with open(os.path.join(path, hp.PROGRAM), 'rb') as f:
        data = f.read()
    assert hr.has_both(data) is False
    new, n = hr.patch(data)
    assert n == 68 and hr.has_both(new) is True
