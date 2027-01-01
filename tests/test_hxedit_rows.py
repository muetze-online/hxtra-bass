"""Tests of hxedit_rows on a small made-up program with the shapes it looks for, arm64 and x86_64, and on a made-up
PE32 with the bytes expected at the Windows places (no Line 6 data).

With HX_EDIT_APP set (an unpatched HX Edit 3.82, only read) also on the real one; HX_EDIT_EXE likewise for Windows."""
import hashlib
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
    f[hr.ORDINALS] = [NOP, mov(10, 0x43), mov(10, 16), mov(11, 8)] + [NOP] * 7 + [mov(8, 6), csel(19, 11, 8, 'hi')]
    f[hr.ROUTING] = ROUTE
    return f


# ---- x86_64: the Stomp's value after cmp $0x210006, jne to the other units' value

SETA = [b'\x0f\x97\xc0\x8d\x44\x00\x06',                 # seta al; lea 6(rax,rax), eax
        b'\x0f\x97\xc1\x44\x8d\x74\x09\x06']             # seta cl; lea 6(rcx,rcx), r14d
HELIX86 = b'\x31\xc9\x3d\x0b\x00\x21\x00\x0f\x95\xc1\x8d\x04\xcd\x08\x00\x00\x00'   # 0x21000b ? 8 : 16
ROW86 = b'\xb8\x08\x00\x00\x00'                                                  # a row's places: 8, stays
ORD86 = b'\x31\xc9\x3d\xff\xff\x98\x02\x0f\x97\xc1\x8d\x44\x09\x06\x89\x85\x78\xff\xff\xff\x8d\x04\xd5\x08\x00\x00\x00'
ROUTE86 = (b'\x8b\x00\xff\xc8\x83\xf8\x03\x77\x0f\x48\x98\x48\x8d\x0d\x11\x22\x33\x00\x4c\x8b\x34\xc1\xeb\x07'
           b'\x4c\x8d\x35\x44\x55\x66\x00')
ROUTE86_NEW = ROUTE86[:4] + b'\x83\xe0\x0f\xa8\x0c\x75\x0d' + ROUTE86[11:]
MOV43 = [b'\xb9\x43\x00\x00\x00', b'\x41\xb9\x43\x00\x00\x00']                   # mov $0x43, ecx / r9d


def switch86(other, k=0, long=False):
    stomp = b'\x31\xc0\x81\x79\x04\xff\xff\x98\x02' + SETA[k % 2] + b'\xeb' + bytes([len(other)])
    jne = b'\x0f\x85' + struct.pack('<i', len(stomp)) if long else b'\x75' + bytes([len(stomp)])
    return b'\x3d\x06\x00\x21\x00' + jne + stomp + other + b'\x39\xc6'


def functions86():
    f = {}
    for k, p in enumerate(hr.EIGHT):
        f[p] = switch86(ROW86, k) * (k % 3) + switch86(HELIX86, k, long=k % 4 == 0) + switch86(ROW86)
    for k, (p, _, count) in enumerate(hr.ONE_A_COLUMN):
        f[p] = f.get(p, b'') + b'\x90'.join(MOV43[(k + j) % 2] for j in range(count))
    for p in hr.FREE_ID:
        f[p] = f.get(p, b'') + switch86(HELIX86, 1)
    f[hr.ORDINALS] = MOV43[0] + ORD86
    f[hr.ROUTING] = ROUTE86
    return f


X86_COUNT = len(hr.EIGHT) + len(hr.FREE_ID) + 1 + 19 + 3


def thin(cpu, code, syms):
    names, table = b'\0', b''
    for n, a in syms:
        table += struct.pack('<IBBHQ', len(names), 0x0e, 1, 0, a)
        names += n.encode() + b'\0'
    head = 32 + 72 + 80 + 24
    at = head + len(code)
    seg = struct.pack('<II16s4Q4I', 0x19, 152, b'__TEXT', VA, len(code), head, len(code), 7, 5, 1, 0)
    sect = struct.pack('<16s16sQQ8I', b'__text', b'__TEXT', VA, len(code), head, 2, 0, 0, 0, 0, 0, 0)
    sym = struct.pack('<6I', 2, 24, at, len(syms), at + len(table), len(names))
    return struct.pack('<8I', 0xfeedfacf, cpu, 0, 2, 2, 176, 0, 0) + seg + sect + sym + code + table + names


def program86(funcs):
    code, syms = b'', []
    for p, b in funcs.items():
        syms.append((p + 'v', VA + len(code)))
        code += b + b'\xc3'
    syms.append(('__Zother', VA + len(code)))
    return thin(hr.X86_64, code + switch86(HELIX86) + MOV43[0] + b'\xc3', syms + [('__Zend', VA + len(code) + 60)])


def program(funcs, universal=True, shift=0, funcs86=None):
    """A Mach-O program of FUNCS {symbol prefix: words}, each its own function, the routing's kept in one page; a
    universal one with x86_64 code of FUNCS86 {symbol prefix: bytes} (functions86() for None) first."""
    words, syms = [NOP] * shift, []
    for p, w in funcs.items():
        while p == hr.ROUTING and not shift and (len(words) * 4 & 0xfff) + 40 > 0x1000:
            words.append(NOP)
        syms.append((p + 'v', VA + 4 * len(words)))
        words += w + [RET]
    syms.append(('__Zother', VA + 4 * len(words)))
    words += PLACES + [mov(10, 0x43), RET]
    arm = thin(hr.ARM64, struct.pack(f'<{len(words)}I', *words), syms)
    if not universal:
        return arm
    other = program86(functions86() if funcs86 is None else funcs86)
    at = (64 + len(other) + 15) & ~15
    fat = struct.pack('>II', 0xcafebabe, 2) + struct.pack('>5I', hr.X86_64, 3, 64, len(other), 0)
    fat += struct.pack('>5I', hr.ARM64, 0, at, len(arm), 0)
    return fat.ljust(64, b'\0') + other.ljust(at - 64, b'\0') + arm


def words_of(data, prefix):
    c = hr.Code(data)
    a, b = c.function(prefix)
    return c.words[a:b]


@pytest.mark.parametrize('universal', [True, False])
def test_patch(universal):
    data = program(functions(), universal)
    arches = ['x86_64', 'arm64'] if universal else ['arm64']
    assert hr.has_both(data) == dict.fromkeys(arches, False)
    new, n, why = hr.patch(data)
    assert len(new) == len(data) and n == len(hr.EIGHT) + 19 + len(hr.FREE_ID) + 1 + 8 + X86_COUNT * universal
    assert why == dict.fromkeys(arches) and hr.has_both(new) == dict.fromkeys(arches, True)
    c = hr.Code(data)
    assert new[c.base:c.off] == data[c.base:c.off] and new[c.off + 4 * len(c.words):] == data[c.off + 4 * len(c.words):]
    for p, w in functions().items():
        got = words_of(new, p)[:len(w)]
        if p == hr.ROUTING:
            assert got == ROUTE_NEW
        elif p == hr.ORDINALS:
            assert got == [NOP, mov(10, 0x41)] + w[2:-1] + [csel(19, 10, 8, 'hi')]
        else:
            diff = [(a, b) for a, b in zip(w, got) if a != b]
            which = next((x for q, x, _ in hr.ONE_A_COLUMN + hr.AGAIN if q == p), ())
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
    (hr.ORDINALS, lambda w: w[2:]),
    (hr.FREE_ID[0], lambda w: [NOP if x == mov(19, 8) else x for x in w]),
    (hr.FREE_ID[0], lambda w: w + FREE),
    (hr.ROUTING, lambda w: w[:2] + [0x7100111f] + w[3:]),
    (hr.ROUTING, None),
])
def test_unknown_program_refused(prefix, change):
    """An arm64 code not known stays; the x86_64 code next to it is changed all the same."""
    f = functions()
    f[prefix] = change(f[prefix]) if change else None
    if change is None:
        del f[prefix]
    with pytest.raises(hr.RowsError):
        hr.patch(program(f, universal=False))
    assert isinstance(hr.has_both(program(f, universal=False))['arm64'], str)
    data = program(f)
    new, n, why = hr.patch(data)
    c = hr.Code(data)
    assert why['arm64'] and why['x86_64'] is None and n == X86_COUNT and new[c.off:] == data[c.off:]
    assert hr.has_both(new)['x86_64'] is True and isinstance(hr.has_both(new)['arm64'], str)


def test_half_patched_refused():
    data = program(functions(), universal=False)
    new, _, _ = hr.patch(data)
    c = hr.Code(data)
    i = next(i for i, (a, b) in enumerate(zip(c.words, hr.Code(new).words)) if a != b)
    half = bytearray(new)
    half[c.off + 4 * i:c.off + 4 * i + 4] = data[c.off + 4 * i:c.off + 4 * i + 4]
    with pytest.raises(hr.RowsError):
        hr.patch(bytes(half))
    assert isinstance(hr.has_both(bytes(half))['arm64'], str)


@pytest.mark.parametrize('keep', [(), (0,)], ids=['before-paste', 'paste-only'])
def test_copy_from_before_the_free_id_named(keep):
    """A copy patched before the free block numbers (none, or the paste's only) is neither stock nor done, and check
    says to make a new one."""
    data = program(functions())
    new, _, _ = hr.patch(data)
    c = hr.Code(data)
    old = bytearray(new)
    free = [i for i, _ in hr._sites_arm64(c) if c.words[i] == csel(8, 19, 22, 'hi')]
    assert len(free) == len(hr.FREE_ID) == 2
    for k, i in enumerate(free):
        if k not in keep:
            old[c.off + 4 * i:c.off + 4 * i + 4] = data[c.off + 4 * i:c.off + 4 * i + 4]
    assert 'make a new copy' in hr.has_both(bytes(old))['arm64'] and hr.has_both(bytes(old))['x86_64'] is True


def test_copy_from_before_a_preset_read_again_named():
    """A copy patched before 2026-12-27 keeps the ordinal table's 0x43 in both codes: check says to make a new one, also
    where the free block numbers are missing too."""
    data = program(functions())
    old = bytearray(hr.patch(data)[0])
    c, c86 = hr.Code(data), hr.Code(data, hr.X86_64)
    i = c.words.index(mov(10, 0x43), c.function(hr.ORDINALS)[0])
    old[c.off + 4 * i:c.off + 4 * i + 4] = data[c.off + 4 * i:c.off + 4 * i + 4]
    a = c86.function(hr.ORDINALS)[0]
    old[c86.off + a + 1] = 0x43
    assert hr.has_both(bytes(old)) == dict.fromkeys(['x86_64', 'arm64'], hr.AGAIN_WHY) and 'make a new copy' in hr.AGAIN_WHY
    for j, _ in hr._sites_arm64(c):
        if c.words[j] == csel(8, 19, 22, 'hi'):
            old[c.off + 4 * j:c.off + 4 * j + 4] = data[c.off + 4 * j:c.off + 4 * j + 4]
    assert 'found a free number' in hr.has_both(bytes(old))['arm64']


def test_routing_over_two_pages_refused():
    """Its adrp reach from their own page, so the ten instructions only move within one."""
    f = functions()
    route = f.pop(hr.ROUTING)
    data = program({hr.ROUTING: route} | f, universal=False, shift=0x400 - 5)
    with pytest.raises(hr.RowsError, match='two pages'):
        hr.patch(data)


@pytest.mark.parametrize('data', [b'', b'MZ' + bytes(200), b'\xca\xfe\xba\xbe' + bytes(200), b'\xcf\xfa\xed\xfe',
                                  struct.pack('<8I', 0xfeedfacf, hr.ARM64, 0, 2, 0, 0, 0, 0)])
def test_no_program_refused(data):
    with pytest.raises(hr.RowsError):
        hr.patch(data)


def text86(data):
    c = hr.Code(data, hr.X86_64)
    return c, c.text


def test_x86_64_patch():
    data = program(functions())
    new, _, _ = hr.patch(data)
    c, old = text86(data)
    _, got = text86(new)
    assert new[:c.off] == data[:c.off]
    for p, b in functions86().items():
        a = c.function(p)[0]
        diff = [(old[i], got[i]) for i in range(a, a + len(b)) if old[i] != got[i]]
        if p == hr.ROUTING:
            assert got[a:a + len(b)] == ROUTE86_NEW
            continue
        which = next((x for q, x, _ in hr.ONE_A_COLUMN + hr.AGAIN if q == p), ())
        want = [(6, 14)] * ((p in hr.EIGHT) + (p in hr.FREE_ID) + (p == hr.ORDINALS)) + [(0x43, 0x41)] * len(which)
        assert sorted(diff) == sorted(want), p
    a = c.function('__Zother')[0]
    assert got[a:] == old[a:]


def test_x86_64_places_of_a_row_stay():
    """The Stomp's 6/8 whose other branch is a row's mov $8 stays; a short and a long jne both lead to the units'."""
    C = switch86(ROW86) + switch86(HELIX86, 1) + switch86(HELIX86, 0, long=True) + switch86(ROW86, 1)
    found = hr._blocks86(C, 0, len(C), 6)
    assert len(found) == 2 and all(C[i] == 6 for i in found)
    assert hr._blocks86(switch86(ROW86), 0, 40, 6) == []


def test_x86_64_seta_lea_of_another_register_stays():
    other = b'\x0f\x97\xc0\x8d\x44\x09\x06'                       # seta al; lea 6(rcx,rcx): not the seta's register
    C = switch86(HELIX86).replace(SETA[0], other)
    assert hr._blocks86(C, 0, len(C), 6) == []


def test_x86_64_moves_after_the_drop_stay():
    new, _, _ = hr.patch(program(functions()))
    c, got = text86(new)
    a, b = c.function(hr._m(hr.EDIT, 'moveBlock'))
    assert [m[1][0] for m in hr._MOV_43.finditer(got, a, b)] == [0x41, 0x41, 0x41, 0x43, 0x43]


@pytest.mark.parametrize('prefix, change', [
    (hr.EIGHT[0], lambda b: b.replace(HELIX86, ROW86 + bytes(len(HELIX86) - 5))),
    (hr.EIGHT[3], lambda b: b + switch86(HELIX86)),
    (hr.ONE_A_COLUMN[1][0], lambda b: b + MOV43[0]),
    (hr.FREE_ID[1], lambda b: b[:-len(switch86(HELIX86, 1))]),
    (hr.ORDINALS, lambda b: b.replace(b'\x8d\x04\xd5', b'\x8d\x04\xd4')),
    (hr.ORDINALS, lambda b: b[5:]),
    (hr.ROUTING, lambda b: b.replace(b'\x83\xf8\x03', b'\x83\xf8\x04')),
    (hr.ROUTING, None),
])
def test_x86_64_unknown_code_stays(prefix, change):
    f = functions86()
    if change:
        f[prefix] = change(f[prefix])
    else:
        del f[prefix]
    data = program(functions(), funcs86=f)
    new, n, why = hr.patch(data)
    c, old = text86(data)
    assert why['x86_64'] and why['arm64'] is None and text86(new)[1] == old
    assert isinstance(hr.has_both(new)['x86_64'], str) and hr.has_both(new)['arm64'] is True


def test_x86_64_half_patched():
    data = program(functions())
    new, _, _ = hr.patch(data)
    c, old = text86(data)
    _, got = text86(new)
    i = next(i for i in range(len(old)) if old[i] != got[i])
    half = bytearray(new)
    half[c.off + i] = data[c.off + i]
    assert isinstance(hr.has_both(bytes(half))['x86_64'], str)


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
    assert 'both on x86_64 (Intel Mac, Rosetta), arm64 (Apple silicon)' in hp.rows_said(str(app))
    assert os.access(path, os.X_OK)
    note(app, 'both')
    assert hp.check_rows(str(app), 'rows') == []
    assert len(hp.check_rows(str(app), 'plain')) == 1
    path.write_bytes(stock)
    assert all('top row only' in b for b in hp.check_rows(str(app), 'rows'))
    assert hp.rows_said(str(app)) == 'block rows: the top row only'


def test_copy_from_before_intel(app):
    """A copy made before the x86_64 code had both rows: check names it (made anew, it has them)."""
    path = app / hp.PROGRAM
    data = program(functions())
    old = bytearray(hr.patch(data)[0])
    c86 = hr.Code(data, hr.X86_64)
    old[c86.off:c86.off + len(c86.text)] = c86.text
    path.write_bytes(bytes(old))
    note(app, 'both')
    bad = hp.check_rows(str(app), 'rows')
    assert len(bad) == 1 and 'x86_64 (Intel Mac, Rosetta) shows the top row only' in bad[0]
    assert 'both on arm64 (Apple silicon); x86_64' in hp.rows_said(str(app))


def test_partial_said(app):
    path = app / hp.PROGRAM
    path.write_bytes(program(functions(), funcs86=functions86() | {hr.ROUTING: b'\x90'}))
    rows = hp.patch_rows(str(app), 'rows')
    assert rows.startswith('both on arm64 (Apple silicon); the top row only on x86_64 (Intel Mac, Rosetta)')
    out = []
    hp.report({k: {} for k in ('models', 'defs', 'types', 'skipped', 'add', 'new_models')} | {'rows': rows}, out.append)
    assert [l for l in out if 'row' in l][0].startswith('+ More Blocks: both on arm64')


def test_unknown_program_left_alone(app):
    path = app / hp.PROGRAM
    path.write_bytes(b'another HX Edit')
    assert 'not a program this knows' in hp.patch_rows(str(app), 'rows') and path.read_bytes() == b'another HX Edit'
    assert hp.check_rows(str(app), 'rows') == []
    note(app, 'both')
    assert len(hp.check_rows(str(app), 'rows')) == 1


def test_without_program(app):
    """A setup page loaded before 2026-12-27 hands over the catalog files only."""
    (app / hp.PROGRAM).unlink()
    assert 'setup page' in hp.patch_rows(str(app), 'rows') and hp.check_rows(str(app), 'rows') == []


def test_report(app):
    empty = {k: {} for k in ('models', 'defs', 'types', 'skipped', 'add', 'new_models')}
    said = {}
    for rows in (None, 'both', 'not a program this knows (x)'):
        out = []
        hp.report(empty | {'rows': rows}, out.append)
        said[rows] = [l for l in out if 'row' in l]
    assert said[None] == [] and 'both block rows' in said['both'][0] and 'top row only' in said['not a program this knows (x)'][0]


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
    assert hr.has_both(data) == {'x86_64': False, 'arm64': False}
    new, n, why = hr.patch(data)
    assert n == 69 + 64 and why == {'x86_64': None, 'arm64': None}
    assert hr.has_both(new) == {'x86_64': True, 'arm64': True}


# ---- Windows: HX Edit.exe 3.82, known by its SHA-256; here a made-up PE32 with the expected bytes at the places

TEXT_VA, TEXT_OFF = 0x450000, 0x400


def pe32(sites=None, cert=b'CERT' * 16):
    """A PE32 program with one section of code holding the old bytes of SITES (hr._win_sites()) and a signature."""
    sites = hr._win_sites() if sites is None else sites
    end = max(a + len(o) for a, o, _, _ in sites)
    size = (end - TEXT_VA + 0x1ff) & ~0x1ff
    text = bytearray(size)
    for a, old, _, _ in sites:
        text[a - TEXT_VA:a - TEXT_VA + len(old)] = old
    pe, opt = 0x80, 0xe0
    head = bytearray(TEXT_OFF)
    head[:2], head[0x3c:0x40] = b'MZ', struct.pack('<I', pe)
    head[pe:pe + 4] = b'PE\0\0'
    struct.pack_into('<HHIIIHH', head, pe + 4, 0x14c, 1, 0, 0, 0, opt, 0x102)
    struct.pack_into('<H', head, pe + 24, 0x10b)
    struct.pack_into('<I', head, pe + 24 + 28, 0x400000)
    struct.pack_into('<I', head, pe + 24 + 92, 16)
    struct.pack_into('<8sIIII', head, pe + 24 + opt, b'.text', size, TEXT_VA - 0x400000, size, TEXT_OFF)
    data = bytearray(head + text)
    struct.pack_into('<II', data, pe + 24 + 96 + 8 * 4, len(data), len(cert))
    data += cert
    struct.pack_into('<I', data, pe + 24 + 64, hr._pe_checksum(data, pe + 24 + 64))
    return bytes(data)


@pytest.fixture
def exe(monkeypatch):
    """The made-up HX Edit.exe, taken as 3.82's; (stock, patched)."""
    data = pe32()
    monkeypatch.setattr(hr, 'WIN_STOCK', hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(hr, 'WIN_DONE', None)
    new = hr.patch(data)[0]
    monkeypatch.setattr(hr, 'WIN_DONE', hashlib.sha256(new).hexdigest())
    return data, new


def at(data, va):
    return va - TEXT_VA + TEXT_OFF


def rel_to(data, va, size):
    """Where the rel32 that ends an instruction of SIZE at VA goes."""
    return va + size + struct.unpack_from('<i', data, at(data, va) + size - 4)[0]


def test_win_sites():
    """41 places eight (39 with DebugIrs left out on Windows, free id twice, the ordinals), 7 chains, 3 calls, the
    routing, two functions of our own; no place twice."""
    s = hr._win_sites()
    kinds = [w.split()[0] for _, _, _, w in s]
    assert (kinds.count('eight'), sum(w.startswith('flow ') and 'call' not in w and ':' not in w for *_, w in s),
            sum(' call ' in w for *_, w in s), kinds.count('routing'), sum(o == b'\xcc' * len(o) for _, o, _, _ in s)) \
        == (41, 7, 3, 1, 2)
    spans = sorted((a, a + len(n)) for a, _, n, _ in s)
    assert all(b <= c for (_, b), (c, _) in zip(spans, spans[1:]))
    assert all(len(o) == len(n) for _, o, n, _ in s)
    cave = [(a, a + len(n)) for a, o, n, _ in s if o == b'\xcc' * len(o)]
    assert all(0x450fc6 <= a and b <= 0x451000 for a, b in cave)          # inside the padding


def test_win_patch(exe):
    data, new = exe
    assert hr.has_both(data) == {'win32': False} and hr.has_both(new) == {'win32': True}
    out, n, why = hr.patch(data)
    assert out == new and n == 52 and why == {'win32': None}
    for va, old, nb, _ in hr._win_sites():
        assert new[at(new, va):at(new, va) + len(nb)] == nb
    for va in (0x8c75b1, 0x8c7658, 0x88168f):                             # the patched calls: our own test
        assert rel_to(new, va, 5) == hr._WIN_CAVE
    assert rel_to(new, hr._WIN_ROUTING, 5) == hr._WIN_ROUTE
    assert rel_to(new, hr._WIN_ROUTE + 7, 6) == hr._WIN_ONE_ROW and rel_to(new, hr._WIN_ROUTE + 14, 5) == hr._WIN_TABLE_JMP
    pe = struct.unpack_from('<I', new, 0x3c)[0]
    assert struct.unpack_from('<II', new, pe + 24 + 96 + 32) == (0, 0) and len(new) == len(data) - 64   # no signature
    assert struct.unpack_from('<I', new, pe + 24 + 64)[0] == hr._pe_checksum(new, pe + 24 + 64)


def test_win_cave_does_the_test():
    """Our function is the shared test without the Stomp: run it on its bytes (mov, cmp, je, cmp, sete, ret)."""
    cave = next(n for a, _, n, _ in hr._win_sites() if a == hr._WIN_CAVE)
    assert cave[:4] == b'\x8b\x44\x24\x04' and cave[-4:] == b'\x0f\x94\xc0\xc3'
    ids = [struct.unpack_from('<I', cave, 5)[0], struct.unpack_from('<I', cave, 12)[0]]
    assert ids == [0x210005, 0x21000b] and cave[9:11] == b'\x74\x05' and cave[16:19] == b'\x0f\x94\xc0'   # je to sete


def test_win_unknown_or_done(exe):
    data, new = exe
    other = bytearray(data)
    other[at(data, 0x500000)] ^= 1
    with pytest.raises(hr.RowsError, match='SHA-256 differs'):
        hr.patch(bytes(other))
    assert 'SHA-256 differs' in hr.has_both(bytes(other))['win32']
    with pytest.raises(hr.RowsError, match='has the change already'):
        hr.patch(new)
    with pytest.raises(hr.RowsError, match='Mach-O or PE32'):
        hr.patch(b'MZ exe')


def test_win_copy_from_before_a_preset_read_again(exe, monkeypatch):
    """HX Edit.exe as patched before 2026-12-27 (without the ordinal table's chain) is named, and not patched again."""
    data, new = exe
    a, was, now, _ = next(x for x in hr._win_sites() if 'again' in x[3])
    old = bytearray(new)
    assert old[at(new, a):at(new, a) + 1] == now
    old[at(new, a):at(new, a) + 1] = was
    monkeypatch.setattr(hr, 'WIN_BEFORE_AGAIN', hashlib.sha256(old).hexdigest())
    assert hr.has_both(bytes(old)) == {'win32': hr.AGAIN_WHY}
    with pytest.raises(hr.RowsError):
        hr.patch(bytes(old))


def test_win_rows(tmp_path, exe, monkeypatch):
    """hxedit_patch: a Windows copy's HX Edit.exe gets both rows, check and the line on the rows say so."""
    data, new = exe
    w = tmp_path / 'HX Edit'
    (w / 'res').mkdir(parents=True)
    (w / 'res' / 'HelixModelDefs.bin').write_bytes(b'')
    (w / hp.WIN_EXE).write_bytes(data)
    monkeypatch.setattr(hp, 'takes_rows', lambda image: image == 'rows')
    assert hp.program(str(w)) == str(w / hp.WIN_EXE)
    assert hp.patch_rows(str(w), 'plain') is None and (w / hp.WIN_EXE).read_bytes() == data
    assert hp.rows_said(str(w)) == 'block rows: the top row only'
    assert hp.patch_rows(str(w), 'rows') == 'both' and (w / hp.WIN_EXE).read_bytes() == new
    assert hp.rows_said(str(w)) == 'block rows: both on win32 (Windows)' and hp.check_rows(str(w), 'rows') == []
    assert len(hp.check_rows(str(w), 'plain')) == 1
    (w / hp.WIN_EXE).write_bytes(b'MZ exe')
    assert 'not a program this knows' in hp.patch_rows(str(w), 'rows') and (w / hp.WIN_EXE).read_bytes() == b'MZ exe'


def test_real_exe():
    """With HX_EDIT_EXE set (HX Edit.exe 3.82 as Line 6 ships it, only read)."""
    path = os.environ.get('HX_EDIT_EXE')
    if not path:
        pytest.skip('HX_EDIT_EXE is not set')
    with open(path, 'rb') as f:
        data = f.read()
    assert hr.has_both(data) == {'win32': False}
    new, n, why = hr.patch(data)
    assert n == 52 and why == {'win32': None} and hr.has_both(new) == {'win32': True}
    pe = struct.unpack_from('<I', data, 0x3c)[0]
    assert struct.unpack_from('<I', data, pe + 24 + 64)[0] == hr._pe_checksum(data, pe + 24 + 64)   # Line 6's checksum


def test_a_program_is_replaced_whole_or_not_at_all(tmp_path, monkeypatch):
    program = tmp_path / 'HX Edit'
    program.write_bytes(b'old')
    program.chmod(0o755)

    def fails(*a):
        raise OSError('disk full')
    with monkeypatch.context() as m:
        m.setattr(hr.os, 'replace', fails)
        with pytest.raises(OSError):
            hr.replace_file(str(program), b'new')
    assert program.read_bytes() == b'old' and [p.name for p in tmp_path.iterdir()] == ['HX Edit']
    hr.replace_file(str(program), b'new')
    assert program.read_bytes() == b'new' and program.stat().st_mode & 0o777 == 0o755 and len(list(tmp_path.iterdir())) == 1
