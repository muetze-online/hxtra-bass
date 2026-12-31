"""Tests of hxedit_globals on made-up programs with the table's shape (Mac, both codes, and Windows), and with HX_EDIT_APP and
HX_EDIT_EXE set (see tests/test_hxedit_rows.py) on the real ones, only read. The made-up ones are built from the patcher's own
tables: they test the mechanics; only the tests on the real programs pin the bytes."""
import json
import os
import struct

import pytest

import hxedit_globals as hg
import hxedit_patch as hp
import hxedit_rows as hr
import setting_ids

NAMES = list(setting_ids.INST_NAMES)


def table(ptr, levels=True, types=hg.STOCK):
    """The rows 30..44 and up to 105 of a table of the global settings."""
    pad = b'\0' * (4 if ptr == 8 else 0)
    out = b''
    for i in range(30, 106 if levels else 60):
        t, default = 0, b'\0' * 12
        if i in NAMES:
            t = types[i - 33]
            default = {33: b'\0' * 8 + b'\1\0\0\0', 35: struct.pack('<f8x', -0.1), 36: struct.pack('<f8x', -0.1)}.get(i, default)
        elif i == 105:
            t, default = 1, struct.pack('<f8x', 1.0)
        out += (0x1000 + 9 * i).to_bytes(ptr, 'little') + struct.pack('<II', i, t) + default + pad
    return out


def code(cpu, *tables):
    return b'\xcf\xfa\xed\xfe' + struct.pack('<I', cpu) + b'\0' * 24 + b'text' * 9 + b'mm'.join(tables) + b'end'


def fat(*codes):
    head, body = struct.pack('>4sI', b'\xca\xfe\xba\xbe', len(codes)), b''
    for c in codes:
        head += struct.pack('>IIIII', struct.unpack_from('<I', c, 4)[0], 3, 8 + 20 * len(codes) + len(body), len(c), 0)
        body += c
    return head + body


def exe(*tables, signed=True):
    """A PE32 file with the fields hxedit_rows._pe and unsigned read."""
    body = b'mm'.join(tables)
    pe, opt = 0x40, 224
    out = bytearray(b'MZ' + b'\0' * 58 + struct.pack('<I', pe) + b'PE\0\0' + b'\0' * 20 + b'\0' * (opt + 40))
    struct.pack_into('<H', out, pe + 6, 1)
    struct.pack_into('<H', out, pe + 20, opt)
    struct.pack_into('<H', out, pe + 24, 0x10b)
    struct.pack_into('<I', out, pe + 52, 0x400000)
    struct.pack_into('<IIII', out, pe + 24 + opt + 8, len(body), 0x1000, len(body), len(out))
    out += body
    if signed:
        struct.pack_into('<II', out, pe + 24 + 96 + 32, len(out), 16)
        out += b'signature 16 byt'
    struct.pack_into('<I', out, pe + 24 + 64, hr._pe_checksum(out, pe + 24 + 64))
    return bytes(out)


def mac():
    return fat(code(hr.X86_64, table(8, levels=False), table(8)), code(hr.ARM64, table(8), table(8, levels=False)))


def types_at(data, ptr, row):
    """The types of records 33..44 in the table with the levels (the first or the last in DATA, by its row 105)."""
    at = data.find(struct.pack('<IIf', 105, 1, 1.0)) - (105 - 33) * row
    return tuple(struct.unpack_from('<I', data, at + i * row + 4)[0] for i in range(12))


def test_the_names_are_the_records_the_firmware_uses():
    assert NAMES == list(range(hg.FIRST, hg.FIRST + len(hg.STOCK))) and hg.LEVELS == min(setting_ids.CONTAINERS)


def test_mac_both_codes():
    data = mac()
    assert hg.state(data) == {'x86_64': False, 'arm64': False}
    new, why = hg.patch(data)
    assert why == {'x86_64': None, 'arm64': None} and hg.state(new) == {'x86_64': True, 'arm64': True}
    assert len(new) == len(data) and sum(a != b for a, b in zip(data, new)) == 8           # four types a code, nothing else
    assert new == fat(code(hr.X86_64, table(8, levels=False), table(8, types=(0,) * 12)),
                      code(hr.ARM64, table(8, types=(0,) * 12), table(8, levels=False)))   # the older tables stay
    assert hg.patch(new)[0] == new and hg.patch(new, undo=True)[0] == data


def test_a_thin_program():
    data = code(hr.ARM64, table(8))
    assert hg.state(hg.patch(data)[0]) == {'arm64': True}


def test_one_code_it_does_not_know_stays():
    odd = code(hr.X86_64, table(8, types=(2, 0, 1, 1, 0, 2, 1) + (0,) * 5))
    data = fat(odd, code(hr.ARM64, table(8)))
    new, why = hg.patch(data)
    assert '0 tables' in why['x86_64'] and why['arm64'] is None and odd in new and hg.state(new)['arm64'] is True


def test_two_tables_are_not_changed():
    data = code(hr.ARM64, table(8), table(8))
    new, why = hg.patch(data)
    assert '2 tables' in why['arm64'] and new == data


def test_windows():
    data = exe(table(4, levels=False), table(4))
    assert hg.state(data) == {'win32': False}
    new, why = hg.patch(data)
    assert why == {'win32': None} and hg.state(new) == {'win32': True} and b'signature' not in new
    assert types_at(new, 4, 24) == (0,) * 12
    assert new == exe(table(4, levels=False), table(4, types=(0,) * 12), signed=False)     # signature off, checksum right
    assert hg.patch(new, undo=True)[0] == exe(table(4, levels=False), table(4), signed=False)


def test_not_a_program():
    with pytest.raises(hr.RowsError, match='Mach-O or PE32'):
        hg.state(b'another program')


@pytest.fixture
def app(tmp_path, monkeypatch):
    a = tmp_path / 'HX Edit.app'
    (a / 'Contents/Resources').mkdir(parents=True)
    (a / 'Contents/Resources/HelixModelDefs.bin').write_bytes(b'')
    (a / 'Contents/MacOS').mkdir()
    (a / hp.PROGRAM).write_bytes(mac())
    monkeypatch.setattr(hp, 'keeps_names', lambda image: image == 'names')
    return a


def test_patch_names(app):
    path, stock = app / hp.PROGRAM, mac()
    assert hp.patch_names(str(app), 'plain') is None and hp.names_said(str(app), 'plain') is None
    assert hp.patch_names(str(app), 'names', write=False) == 'kept' and path.read_bytes() == stock
    assert 'loses them' in hp.names_said(str(app), 'names')
    assert hp.patch_names(str(app), 'names') == 'kept' and path.read_bytes() == hg.patch(stock)[0]
    assert 'brings them back' in hp.names_said(str(app), 'names')
    mk = app / 'Contents/Resources' / hp.MARKER
    mk.write_text(json.dumps({'names': 'kept'}))
    assert hp.check_names(str(app), 'names') == []
    path.write_bytes(stock)
    assert len(hp.check_names(str(app), 'names')) == 2
    path.write_bytes(b'another HX Edit')
    assert 'not a program this knows' in hp.patch_names(str(app), 'names') and path.read_bytes() == b'another HX Edit'
    path.unlink()
    assert 'setup page' in hp.patch_names(str(app), 'names') and hp.names_said(str(app), 'names') is None


def test_windows_rows_are_told_with_the_names(tmp_path, monkeypatch):
    """HX Edit.exe with both rows is known by its SHA-256, which the names' types change: rows_state looks past them."""
    data = exe(table(4))
    rows = hg.patch(hg.patch(data)[0], undo=True)[0]                                       # unsigned, as after the rows' patch
    monkeypatch.setattr(hr, 'WIN_DONE', __import__('hashlib').sha256(rows).hexdigest())
    p = tmp_path / 'HX Edit.exe'
    p.write_bytes(rows)
    assert hp.rows_state(str(p)) == {'win32': True}
    p.write_bytes(hg.patch(rows)[0])
    assert hp.rows_state(str(p)) == {'win32': True}


def test_the_images_code_is_told_from_entry_0(monkeypatch):
    lit = struct.pack('<I', 0x494c31)
    text = b'Inst 1\0\0' + b' ' * 8 + b'Rename Instrument\0'
    assert hp.INST_NAMES_CODE.search(b'x' * 9 + lit + b'\0' * 40 + text)
    assert not hp.INST_NAMES_CODE.search(b'x' * 300 + text)


@pytest.mark.parametrize('var, program, codes', (('HX_EDIT_APP', hp.PROGRAM, {'x86_64', 'arm64'}), ('HX_EDIT_EXE', '', {'win32'})))
def test_the_real_one(var, program, codes):
    path = os.environ.get(var)
    if not path:
        pytest.skip(f'{var} is not set')
    with open(os.path.join(path, program) if program else path, 'rb') as f:
        data = f.read()
    new, why = hg.patch(data)
    assert set(why) == codes and not any(why.values()) and set(hg.state(data).values()) == {False}
    assert set(hg.state(new).values()) == {True}
    both = hg.patch(hr.patch(data)[0])[0]
    assert hg.patch(both, undo=True)[0] == hr.patch(data)[0]
