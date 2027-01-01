"""Tests of hxedit_irnames on made-up programs with the instructions it looks for (Mac, both codes, and Windows), and with
HX_EDIT_APP and HX_EDIT_EXE set (see tests/test_hxedit_rows.py) on the real ones, only read: there the changed instructions
also run in an emulator. The made-up ones are built from the patcher's own patterns: they test the mechanics; only the tests on
the real programs pin the bytes."""
import json
import os
import struct

import pytest

import hxedit_irnames as hi
import hxedit_patch as hp
import hxedit_rows as hr
import test_hxedit_globals as tg
import test_hxedit_patch as tp
from test_hxedit_rows import VA, thin

app, donor_app, fake_firmware = tp.app, tp.donor_app, tp.fake_firmware        # fixtures
RET, NOP = b'\xc0\x03\x5f\xd6', b'\x1f\x20\x03\xd5'
FILL = b'\x11\x22\x33\x44'                                                    # a call's distance


def arm(skip=None):
    """arm64 code with the places (without number SKIP), a function each for the factory and the names."""
    code, syms = NOP * 3 + RET, []
    for f in (hi.FACTORY, hi.NAMES):
        syms.append((f + 'v', VA + len(code)))
        code += b''.join(NOP + old for i, (g, old, _) in enumerate(hi._ARM) if g == f and i != skip) + RET
    return thin(hr.ARM64, code, syms + [('__Zother', VA + len(code) - 4)])


def x86(skip=None, room=14):
    code, syms = b'\x90\xc3', []
    for f in (hi.FACTORY, hi.NAMES):
        code += b'\xcc' * (-len(code) % 16)
        syms.append((f, VA + len(code)))
        code += b''.join(b'\x55' + b''.join(old) + b'\xaa' * 4 for i, (g, old, _) in enumerate(hi._X86) if g == f and i != skip) + b'\xc3'
    code += b'\x55' * (-len(code) - 1 - room & 15) + b'\xc3' + {14: b'\x66\x2e\x0f\x1f\x84' + bytes(5) + b'\x0f\x1f\x40\x00',
                                                              3: b'\x0f\x1f\x00'}[room]
    syms.append(('__Zother', VA + len(code)))
    return thin(hr.X86_64, code + b'\x55\xc3', syms)


def mac(**kw):
    return tg.fat(x86(**kw), arm())


def exe(skip=None, room=14, before=b'\x55'):
    """HX Edit.exe: the type test of another function first, then the factory's with its float test, then the names."""
    parts = {w: b''.join(p.replace(b'....', FILL) for p in old) for w, old, _ in hi._WINDOWS}
    if skip:
        parts[skip] = b''
    text = b''.join(p for p in hi._WINDOWS[1][1]) + b'\x90' * 0x200 + parts['type'] + before * 40 + parts['factory'] + parts['names']
    text += b'\x55' * (-len(text) - 1 - room & 15) + b'\xc3' + b'\xcc' * room
    return tg.exe(text + b'\x55\x8b\xec')


def test_mac_both_codes():
    data = mac()
    assert hi.state(data) == {'x86_64': False, 'arm64': False}
    new = hi.patch(data)
    assert hi.state(new) == {'x86_64': True, 'arm64': True} and len(new) == len(data) and hi.patch(new) == new
    c, was = hr.Code(new, hr.X86_64), hr.Code(data, hr.X86_64)
    at = c.text.index(hi._X86_CAVE)
    end = c.names['__Zother']
    assert at + 14 == end and c.text[at - 1:at] == b'\xc3' and c.text[end:] == was.text[end:]
    call = c.text.index(b'\xe8', c.function(hi.FACTORY)[0])
    assert call + 5 + struct.unpack_from('<i', c.text, call + 1)[0] == at
    a = hr.Code(new)
    assert sum(x != y for x, y in zip(a.words, hr.Code(data).words)) == 13


@pytest.mark.parametrize('i', range(len(hi._ARM)))
def test_a_place_missing_changes_nothing_arm64(i):
    data = tg.fat(x86(), arm(skip=i))
    assert hi.state(data)['x86_64'] is False and '0 places' in hi.state(data)['arm64']
    with pytest.raises(hr.RowsError, match=r'arm64 \(Apple silicon\).*0 places'):
        hi.patch(data)


@pytest.mark.parametrize('i', range(len(hi._X86)))
def test_a_place_missing_changes_nothing_x86_64(i):
    with pytest.raises(hr.RowsError, match='x86_64.*0 places'):
        hi.patch(mac(skip=i))


def test_no_room_for_the_function():
    with pytest.raises(hr.RowsError, match='no room'):
        hi.patch(mac(room=3))
    with pytest.raises(hr.RowsError, match='no room'):
        hi.patch(exe(room=8))


def test_half_patched_is_neither():
    data = x86()
    new = bytearray(hi.patch(data))
    i = next(i for i in range(len(data)) if data[i] != new[i])
    new[i] = data[i]
    assert isinstance(hi.state(bytes(new))['x86_64'], str)
    new = hi.patch(data)
    assert isinstance(hi.state(new.replace(hi._X86_CAVE, b'\x90' * 14))['x86_64'], str)             # the call leads elsewhere


def test_windows():
    data = exe()
    assert hi.state(data) == {'win32': False}
    new = hi.patch(data)
    assert hi.state(new) == {'win32': True} and b'signature' not in new and hi.patch(new) == new
    pe = struct.unpack_from('<I', new, 0x3c)[0]
    assert struct.unpack_from('<I', new, pe + 24 + 64)[0] == hr._pe_checksum(new, pe + 24 + 64)
    assert new.count(hi._WINDOWS[1][1][0]) == 1                                # the other function's type test stays
    assert hi.undo_win(new) == bytes(hr.unsigned(bytearray(data))) and hi.undo_win(data) == data


@pytest.mark.parametrize('what', ('factory', 'names'))
def test_a_place_missing_changes_nothing_windows(what):
    data = exe(skip=what)
    with pytest.raises(hr.RowsError, match='win32.*0 places'):
        hi.patch(data)
    assert hi.undo_win(data) == data


def test_not_a_program():
    with pytest.raises(hr.RowsError, match='Mach-O or PE32'):
        hi.state(b'another program')


# ---- in hxedit_patch: NAM's Model on a stock model's float knob (the Stomp), and as a knob of its own (the Floor)

def give_program(app, data):
    (app / 'Contents/MacOS').mkdir(exist_ok=True)
    (app / hp.PROGRAM).write_bytes(data)
    return app / hp.PROGRAM


def model_type(app):
    return hp.def_types(hp.Catalog(hp.resources(str(app))), 'HD2_Don')['MinF']


def test_model_shows_names(donor_app, monkeypatch):
    tp.set_donor_image(monkeypatch, tp.NAM_LISTS())
    path = give_program(donor_app, mac())
    plan = tp.patch(donor_app, shared='model')
    assert plan['slot_names'] == 'program' and path.read_bytes() == hi.patch(mac())
    assert model_type(donor_app) == 'ir_select' and 'hxtra_index' not in plan['types']
    q = next(q for q in hp.Catalog(hp.resources(str(donor_app))).def_params('HD2_Don') if hp.s_(q[tp.z('symbolicID')]) == 'MinF')
    assert (q[tp.z('min')], q[tp.z('max')], q[tp.z('valueType')]) == (0.0, 6000.0, 1)      # no value is cut, .hlx files stay
    note = json.loads((donor_app / 'Contents/Resources' / hp.MARKER).read_text())
    assert note['slot_names'] == 'program'
    lines = []
    hp.report(plan, log=lines.append)
    assert any('name of the capture' in ln and ln.startswith('+') for ln in lines)
    check = lambda: [b for b in hp.check(str(donor_app), str(donor_app.parent / 'image.hxf'), str(donor_app.parent / 'stock.hxf'))
                     if 'MinF' in b]
    assert check() == []
    path.write_bytes(mac())
    assert len(check()) == 2 and all('no knob on' in b for b in check())
    path.write_bytes(b'another')
    assert len(check()) == 1


@pytest.mark.parametrize('data', (b'another program', tg.fat(x86(), arm(skip=1))))
def test_unknown_program_keeps_the_number(donor_app, monkeypatch, data):
    tp.set_donor_image(monkeypatch, tp.NAM_LISTS())
    path = give_program(donor_app, data)
    plan = tp.patch(donor_app, shared='model')
    assert model_type(donor_app) == 'hxtra_index' and path.read_bytes() == data
    lines = []
    hp.report(plan, log=lines.append)
    assert any(ln.startswith('! Model shows its number') for ln in lines) and tp.check_nam(donor_app) == []


@pytest.mark.parametrize('kw', ({'shared': 'keep'}, {'labels_mode': 'stock'}))
def test_without_names(donor_app, monkeypatch, kw):
    """--keep-xenomorph and --labels stock: the donor's knob stays as it is, and so does the program."""
    tp.set_donor_image(monkeypatch, tp.NAM_LISTS())
    path = give_program(donor_app, mac())
    plan = hp.patch_app(str(donor_app), str(donor_app.parent / 'image.hxf'), str(donor_app.parent / 'stock.hxf'),
                        sign=False, log=lambda *a: None, icon='later', **kw)
    assert plan['slot_names'] is None and model_type(donor_app) == 'hz' and path.read_bytes() == mac()


def test_plan_writes_nothing(donor_app, monkeypatch, capsys):
    tp.set_donor_image(monkeypatch, tp.NAM_LISTS())
    path = give_program(donor_app, mac())
    assert hp.main(['--stock', str(donor_app.parent / 'stock.hxf'), 'plan', str(donor_app.parent / 'image.hxf'), '--app', str(donor_app)]) == 0
    assert 'name of the capture' in capsys.readouterr().out and path.read_bytes() == mac() and model_type(donor_app) == 'hz'


def test_an_older_copy_is_told(donor_app, monkeypatch):
    tp.set_donor_image(monkeypatch, tp.NAM_LISTS())
    tp.patch(donor_app, shared='model')
    mk = donor_app / 'Contents/Resources' / hp.MARKER
    note = json.loads(mk.read_text())
    del note['slot_names']
    note['types'] = ['hxtra_index']
    mk.write_text(json.dumps(note))
    lines = []
    hp.patch_app(str(donor_app), str(donor_app.parent / 'image.hxf'), str(donor_app.parent / 'stock.hxf'), sign=False, log=lines.append)
    assert any('capture\'s name' in ln for ln in lines)


def added(lo, hi_, t=2, shown='integer_slider', disp='dynamicList'):
    e = {'symbolicID': 'Model', 'min': lo, 'max': hi_, 'displayType': shown}
    models = [{'name': 'HD2_AmpNAMLite', 'params': [{'name': 'Model', 'type': t, 'meta': {'displayType': disp}}]}]
    return {'add': {'HD2_AmpNAMLite': {'def': {'params': [e]}}}, 'types': {}}, models, e


def test_a_whole_number_needs_the_catalog_only(tmp_path):
    plan, models, e = added(1, 128)
    hi.plan_names(plan, models, str(tmp_path / 'none'), hp.INDEX_TYPE)
    assert e['displayType'] == 'ir_select' and plan['slot_names'] == 'catalog'
    hi.write(plan, str(tmp_path / 'none'))
    assert hi.said(plan).startswith('+')


@pytest.mark.parametrize('kw', ({'lo': 0, 'hi_': 127}, {'lo': 1, 'hi_': 1000}, {'lo': 1, 'hi_': 128, 'disp': 'knob'}))
def test_other_whole_numbers_stay(tmp_path, kw):
    plan, models, e = added(**kw)
    hi.plan_names(plan, models, str(tmp_path / 'none'), hp.INDEX_TYPE)
    assert e['displayType'] == 'integer_slider' and plan['slot_names'] is None and hi.said(plan) is None


# ---- the real programs

def real(var, program=''):
    path = os.environ.get(var)
    if not path:
        pytest.skip(f'{var} is not set')
    with open(os.path.join(path, program) if program else path, 'rb') as f:
        return f.read()


def test_the_real_app():
    data = real('HX_EDIT_APP', hp.PROGRAM)
    assert hi.state(data) == {'x86_64': False, 'arm64': False}
    new = hi.patch(hr.patch(data)[0])                                          # with both block rows: neither is in the other's way
    assert hi.state(new) == {'x86_64': True, 'arm64': True} == hr.has_both(new)
    assert hr.patch(hi.patch(data))[0] == new


def test_the_real_exe(tmp_path):
    data = real('HX_EDIT_EXE')
    assert hi.state(data) == {'win32': False}
    rows = hr.patch(data)[0]
    new = hi.patch(rows)
    assert hi.state(new) == {'win32': True} and hi.undo_win(new) == rows
    (tmp_path / 'HX Edit.exe').write_bytes(new)
    assert hp.rows_state(str(tmp_path / 'HX Edit.exe')) == {'win32': True}


FLOAT, WHOLE = 1, 0
STACK = 0x7000000
# value type, isDiscrete, list has entries, maximum -> where the factory goes, the maximum then
CASES = [(FLOAT, 0, 0, 6000.0, 'float', 6000.0), (WHOLE, 1, 1, 128.0, 'list', 128.0), (WHOLE, 1, 0, 1000.0, 'integer', 1000.0),
         (WHOLE, 1, 1, 7.0, 'list', 7.0), (FLOAT, 1, 1, 6000.0, 'list', 128.0)]


def emulator(kind, text, base):
    uc = pytest.importorskip('unicorn')
    arch, mode = {'arm64': (uc.UC_ARCH_ARM64, uc.UC_MODE_ARM), 'x86_64': (uc.UC_ARCH_X86, uc.UC_MODE_64),
                  'win32': (uc.UC_ARCH_X86, uc.UC_MODE_32)}[kind]
    mu = uc.Uc(arch, mode)
    lo = base & ~0xfff
    mu.mem_map(lo, (len(text) + base - lo + 0xfff) & ~0xfff)
    mu.mem_write(base, text)
    mu.mem_map(STACK - 0x10000, 0x20000)
    return mu


def run(mu, start, ends, reg):
    """The name in ENDS {name: address} the code from START reaches first."""
    import unicorn
    hit = []
    names = {a: n for n, a in ends.items()}

    def at(mu, address, size, _):
        if address in names:
            hit.append(names[address])
            mu.emu_stop()
    h = mu.hook_add(unicorn.UC_HOOK_CODE, at)
    mu.emu_start(start, 0, count=60)
    mu.hook_del(h)
    return hit[0]


def test_arm64_instructions_run():
    data = hi.patch(real('HX_EDIT_APP', hp.PROGRAM))
    c = hr.Code(data)
    mu = emulator('arm64', b''.join(struct.pack('<I', w) for w in c.words), c.va)
    import unicorn.arm64_const as r
    find = lambda f, new: c.va + data.index(new, c.off + 4 * c.function(f)[0]) - c.off
    types, floats, names = (find(f, new) for f, _, new in hi._ARM)
    for vt, disc, some, top, way, want in CASES:
        mu.reg_write(r.UC_ARM64_REG_SP, STACK)
        mu.reg_write(r.UC_ARM64_REG_W27, vt)
        mu.reg_write(r.UC_ARM64_REG_W0, disc)
        assert run(mu, types, {'on': types + 16, 'none': types + 8}, r) == 'on'
        mu.mem_write(STACK + 0x78, bytes([disc]))
        mu.mem_write(STACK + 0xec, struct.pack('<II', 0, some))
        mu.reg_write(r.UC_ARM64_REG_S9, struct.unpack('<I', struct.pack('<f', top))[0])
        assert run(mu, floats, {'float': floats + 0x34, 'integer': floats + 0x1c, 'list': floats + 0xe8}, r) == way
        assert struct.unpack('<f', struct.pack('<I', mu.reg_read(r.UC_ARM64_REG_S9)))[0] == want
    for lo, hi_ in ((1, 128), (0, 128)):
        mu.reg_write(r.UC_ARM64_REG_W0, lo)
        mu.reg_write(r.UC_ARM64_REG_W22, hi_)
        assert run(mu, names, {'go': names + 16}, r) == 'go'
        assert (mu.reg_read(r.UC_ARM64_REG_W27) + 1 & 0xffffffff, mu.reg_read(r.UC_ARM64_REG_W26)) == (lo, hi_)


def test_x86_64_instructions_run():
    data = hi.patch(real('HX_EDIT_APP', hp.PROGRAM))
    c = hr.Code(data, hr.X86_64)
    mu = emulator('x86_64', c.text, c.va)
    import unicorn.x86_const as r
    a = c.function(hi.FACTORY)[0]
    types, floats = c.va + c.text.index(b'\x38\xd8\x73\x07', a), c.va + c.text.index(b'\x80\xbd\xb0\xfe\xff\xff\x00\x74\x34', a)
    mu.reg_write(r.UC_X86_REG_RBP, STACK)
    for vt, disc, some, top, way, want in CASES + [(WHOLE, 0, 0, 5.0, None, None)]:
        mu.reg_write(r.UC_X86_REG_RSP, STACK - 0x400)
        mu.reg_write(r.UC_X86_REG_EAX, disc)
        mu.reg_write(r.UC_X86_REG_EBX, vt != FLOAT)
        mu.reg_write(r.UC_X86_REG_R13D, vt)
        assert run(mu, types, {'on': types + 11, 'none': types + 4}, r) == ('on' if way else 'none')
        if way:
            mu.mem_write(STACK - 0x150, bytes([disc]))
            mu.mem_write(STACK - 0xdc, struct.pack('<II', 0, some))
            mu.mem_write(STACK - 0x70, struct.pack('<f', top))
            assert run(mu, floats, {'float': floats + 0x3d, 'integer': floats + 0x21, 'list': floats + 0xef}, r) == way
            assert struct.unpack('<f', mu.mem_read(STACK - 0x70, 4))[0] == want
    names = c.va + c.text.index(b'\xff\xc8\x41\x39\xc4\x90', c.function(hi.NAMES)[0])
    for lo, hi_ in ((1, 128), (0, 128)):
        mu.reg_write(r.UC_X86_REG_EAX, lo)
        mu.reg_write(r.UC_X86_REG_R12D, hi_)
        assert run(mu, names, {'go': names + 26}, r) == 'go'
        assert (mu.reg_read(r.UC_X86_REG_R13D) + 1 & 0xffffffff, mu.reg_read(r.UC_X86_REG_R12D)) == (lo, hi_)


def test_windows_instructions_run():
    data = hi.patch(real('HX_EDIT_EXE'))
    _, secs, _ = hr._pe(data)
    va, size, off = secs[0]
    text = data[off:off + size]
    mu = emulator('win32', text, va)
    import unicorn.x86_const as r
    floats = va + text.index(b'\xd9\x5d\x9c\x80\xbd\x34\xff\xff\xff\x00\x74\x68\xe8')
    types = va + text.rindex(b'\x38\x45\xf3\x76\x15', 0, floats - va)
    mu.reg_write(r.UC_X86_REG_EBP, STACK)
    for vt, disc, some, top, way, want in CASES + [(WHOLE, 0, 0, 5.0, None, None)]:
        mu.reg_write(r.UC_X86_REG_ESP, STACK - 0x400)
        mu.reg_write(r.UC_X86_REG_EAX, disc)
        mu.mem_write(STACK - 0xd, bytes([vt != FLOAT]))
        assert run(mu, types, {'on': types + 0x1a, 'none': types + 5}, r) == ('on' if way else 'none')
        if way:
            mu.mem_write(STACK - 0x68, struct.pack('<I', vt))
            mu.mem_write(STACK - 0xcc, bytes([disc]))
            mu.mem_write(STACK - 0x8c, struct.pack('<II', 0, some))
            mu.mem_write(STACK - 0x58, struct.pack('<f', top))
            assert run(mu, floats, {'float': floats + 0x74, 'integer': floats + 0x35, 'list': floats + 0x20}, r) == way
            assert struct.unpack('<f', mu.mem_read(STACK - 0x58, 4))[0] == want
