"""Tests of hxedit_snaps on a small made-up program with the shapes it looks for (no Line 6 data), its instructions of our
own run in an emulator, and its part in hxedit_patch.

With HX_EDIT_APP set (an unpatched HX Edit 3.82, only read) also on the real one."""
import os
import plistlib
import struct

import pytest

import hxedit_patch as hp
import hxedit_rows as hr
import hxedit_snaps as hs

NOP, RET, BNE, B = 0xd503201f, 0xd65f03c0, 0x54000041, 0x14000002
VM, TEXT = 0x100000000, 0x400              # __TEXT from the file's first byte, the code after the load commands' padding
STOMP, XL, FLOOR = 0x210006, 0x21000b, 0x210001
DISPATCH = 0xf9402e60                       # ldr x0, [x19, #0x58]
MOVE = 0xaa0003e2                           # mov x2, x0: with the register it moves at bit 16


def mov(r, v):
    return 0x52800000 | v << 5 | r


def movk(r, v):
    return 0x72a00000 | v << 5 | r


def cmp(n, m):
    return 0x6b00001f | m << 16 | n << 5


def csel(d, n, m, cond='eq'):
    return 0x1a800000 | m << 16 | {'eq': 0, 'ne': 1, 'hi': 8}[cond] << 12 | n << 5 | d


def branch(r=8, count=3):
    """The Stomp's count on its branch, the id in a register loaded before the loop; the XL's 4 or the others' 8 after."""
    return [mov(25, 6), movk(25, 0x21), NOP, NOP, cmp(8, 25), BNE, mov(r, count), B, mov(r, 4), B,
            mov(9, 0xb), movk(9, 0x21), cmp(8, 9), mov(8, 8), mov(9, 4), csel(8, 9, 8)]


def picked(count=3):
    """The Stomp's count in a register, picked by a csel after the compare with its id."""
    return [mov(10, 4), mov(11, 5), movk(11, 0x21), mov(12, 6), movk(12, 0x21), mov(13, count), mov(14, 0xb), movk(14, 0x21),
            cmp(9, 14), mov(14, 8), csel(14, 10, 14), cmp(9, 12), csel(12, 13, 14), cmp(9, 11), csel(8, 10, 12)]


# the Stomp's 6 or 8 blocks a DSP by its firmware's version, and its 3 presets a bank: not the snapshots' count
BLOCKS = [mov(9, 6), movk(9, 0x21), cmp(8, 9), BNE, NOP, 0x710a613f, mov(9, 6), mov(10, 8), csel(9, 10, 9, 'hi')]
OTHER = [mov(9, 6), movk(9, 0x21), cmp(8, 9), mov(8, 3), 0x1a881508]                    # cmp; mov w8, #3; cinc w8, w8, ne


def entry(count=3):
    """The menu bar's last snapshot entry by the unit, as onUIEvent picks it: the Stomp's 0x12f + COUNT - 1."""
    return [mov(9, 0x132), mov(10, 5), movk(10, 0x21), mov(11, 6), movk(11, 0x21), mov(12, hs.FIRST + count - 1),
            0x1100156d, cmp(8, 13), mov(13, 0x136), csel(13, 9, 13), cmp(8, 11), csel(11, 12, 13), cmp(8, 10),      # add w13, w11, #5
            csel(8, 9, 11)]


def send(number, bl=0x94000010, service=hs.EDITOR):
    return [DISPATCH, NOP, NOP, mov(1, service), mov(2, number), bl, NOP]


def store(r=20, first=5, second=8):
    """The librarian's setPreset: 5, or 8 for a preset with a name, picked into a register and handed to the dispatcher."""
    return [0xf100033f, mov(8, first), mov(9, second), csel(r, 9, 8, 'ne'), NOP, NOP,          # cmp x25, #0
            DISPATCH, NOP, NOP, mov(1, hs.FILES), MOVE | r << 16, 0x94000010, NOP]


def functions(count=3):
    f = {}
    for k, (p, n) in enumerate(hs.COUNT):
        f[p] = BLOCKS * (k % 2) + (picked(count) if k % 4 == 3 else branch(8 + k % 3, count)) * n + [NOP] * (k % 3)
    f[hs.MENU] = [NOP] + entry(count)
    f[hs.COMMANDS[0][0]] = send(0x17) + send(0x16) + send(0x4f)
    f[hs.COMMANDS[1][0]] = [mov(9, 0x15), NOP] + send(0x15)
    f[hs.COMMANDS[2][0]] = send(4, service=hs.EDITOR) + send(6, service=hs.FILES) + send(4, service=hs.FILES)
    f[hs.STORES] = [mov(2, 5), NOP] + send(5, service=hs.FILES)[:4] + [NOP] + store()
    f['__Zother'] = OTHER + branch() + send(0x16) + send(4, service=hs.FILES) + store()
    return f


def thin(funcs, pad=TEXT, cpu=hr.ARM64, fill=b''):
    """A Mach-O program of FUNCS {symbol prefix: words}, each its own function, the code at file offset PAD."""
    words, syms = [], []
    for p, w in funcs.items():
        syms.append((p + 'v', VM + pad + 4 * len(words)))
        words += w + [RET]
    at = {n[:-1]: (a - VM - pad) // 4 for n, a in syms}
    words = [{'bl': 0x94000000, 'b': 0x14000000}[w[0]] | (at[w[1]] - i) & 0x3ffffff if isinstance(w, tuple) else w
             for i, w in enumerate(words)]
    code = struct.pack(f'<{len(words)}I', *words)
    names, table = b'\0', b''
    for n, a in syms:
        table += struct.pack('<IBBHQ', len(names), 0x0e, 1, 0, a)
        names += n.encode() + b'\0'
    at = pad + len(code)
    seg = struct.pack('<II16s4Q4I', 0x19, 152, b'__TEXT', VM, at, 0, at, 5, 5, 1, 0)
    sect = struct.pack('<16s16sQQ8I', b'__text', b'__TEXT', VM + pad, len(code), pad, 2, 0, 0, 0, 0, 0, 0)
    sym = struct.pack('<6I', 2, 24, at, len(syms), at + len(table), len(names))
    head = struct.pack('<8I', 0xfeedfacf, cpu, 0, 2, 2, 176, 0, 0) + seg + sect + sym
    assert len(head) + len(fill) <= pad
    return head + fill + bytes(pad - len(head) - len(fill)) + code + table + names


def fat(*slices):
    """A universal program of the thin ones SLICES."""
    out, at = struct.pack('>II', 0xcafebabe, len(slices)), 0x1000
    body = b''
    for s in slices:
        out += struct.pack('>5I', struct.unpack_from('<I', s, 4)[0], 0, at + len(body), len(s), 12)
        body += s + bytes(-len(s) % 0x1000)
    return out + bytes(at - len(out)) + body


def words(data):
    code = hr.Code(data)
    return code, list(code.words)


def test_stock_and_patched():
    data = thin(functions())
    assert hs.state(data) == {'arm64': False}
    new, why = hs.patch(data)
    assert why == {'arm64': None} and hs.state(new) == {'arm64': True} and len(new) == len(data)
    assert hs.patch(new) == (new, why) and hs.patch(new, undo=True)[0] == data and hs.patch(data, undo=True)[0] == data
    room = TEXT - 4 * hs.ROOM
    assert new[:room] == data[:room] and list(struct.unpack_from(f'<{hs.ROOM}I', new, room)) == hs._caves(20)
    code, w = words(new)
    want = functions(6)
    for p in [p for p, n in hs.COUNT] + [hs.MENU]:
        a, b = code.function(p)
        assert w[a:b - 1] == want[p], 'every count is 6, and nothing else in the function changed'
    for k, (p, service, (stock, _)) in enumerate(hs.COMMANDS):
        a, b = code.function(p)
        i = next(i for i in range(1, len(want[p])) if want[p][i - 1:i + 1] == [mov(1, service), mov(2, stock)])
        to = VM + room + 4 * k * hs.EACH
        assert w[a + i] == 0x94000000 | (to - (VM + TEXT + 4 * (a + i))) >> 2 & 0x3ffffff, 'bl to its instructions'
        assert w[a:a + i] + w[a + i + 1:b - 1] == want[p][:i] + want[p][i + 1:], 'the other commands stay'
    a, b = code.function(hs.STORES)
    i = want[hs.STORES].index(MOVE | 20 << 16)
    to = VM + room + 4 * len(hs.COMMANDS) * hs.EACH
    assert w[a + i] == 0x94000000 | (to - (VM + TEXT + 4 * (a + i))) >> 2 & 0x3ffffff, 'bl to the instructions of the store'
    assert w[a:a + i] + w[a + i + 1:b - 1] == want[hs.STORES][:i] + want[hs.STORES][i + 1:]
    a, b = code.function('__Zother')
    assert w[a:b - 1] == functions()['__Zother'], 'a function it does not name stays as it is'


@pytest.mark.parametrize('change, why', [
    (lambda f: f.__setitem__(hs.COUNT[0][0], [NOP]), "0 places with the Stomp's 3 and 0 with 6, not 1"),
    (lambda f: f.__setitem__(hs.COUNT[5][0], branch() * 2), "2 places with the Stomp's 3 and 0 with 6, not 1"),
    (lambda f: f.__setitem__(hs.COUNT[2][0], branch() + branch(count=6)), "1 places with the Stomp's 3 and 1 with 6"),
    (lambda f: f.__setitem__(hs.MENU, [NOP]), "0 places with the Stomp's 305 and 0 with 308, not 1"),
    (lambda f: f.__setitem__(hs.MENU, entry() + entry(6)), "1 places with the Stomp's 305 and 1 with 308, not 1"),
    (lambda f: f.__setitem__(hs.COMMANDS[0][0], send(0x17)), '0 places that send command 0x16'),
    (lambda f: f.__setitem__(hs.COMMANDS[1][0], send(0x15) * 2), '2 places that send command 0x15'),
    (lambda f: f.__setitem__(hs.COMMANDS[1][0], [NOP] * 3 + send(0x15)[3:]), '0 places that send command 0x15'),
    (lambda f: f.pop(hs.COUNT[7][0]), '0 functions'),
    (lambda f: f.__setitem__(hs.COMMANDS[2][0], send(4)), '0 places that send command 0x4'),
    (lambda f: f.__setitem__(hs.COMMANDS[2][0], send(4, service=hs.FILES) * 2), '2 places that send command 0x4'),
    (lambda f: f.__setitem__(hs.STORES, send(5, service=hs.FILES)), '0 places that send the command in a register'),
    (lambda f: f.__setitem__(hs.STORES, store() + store(21)), '2 places that send the command in a register'),
    (lambda f: f.__setitem__(hs.STORES, store()[:6] + [NOP] * 3 + store()[9:]), '0 places that send the command in a register'),
    (lambda f: f.__setitem__(hs.STORES, store(second=9)), 'is not one of 5 and 8'),
    (lambda f: f.__setitem__(hs.STORES, store(first=4)), 'is not one of 5 and 8'),
    (lambda f: f.__setitem__(hs.STORES, [NOP] * 4 + store()[4:]), 'is not one of 5 and 8'),
    (lambda f: f.__setitem__(hs.STORES, store()[:4] + [mov(20, 5)] + store()[5:]), 'is not one of 5 and 8'),
    (lambda f: f.pop(hs.STORES), '0 functions'),
])
def test_all_or_none(change, why):
    f = functions()
    change(f)
    data = thin(f)
    new, said = hs.patch(data)
    assert why in said['arm64'] and new == data and hs.state(data) == said


def test_changed_in_part_is_left_alone():
    new = hs.patch(thin(functions()))[0]
    code = hr.Code(new)
    a, _ = code.function(hs.COUNT[4][0])
    i = code.words.index(mov(8 + 4 % 3, 6), a)
    part = bytearray(new)
    struct.pack_into('<I', part, code.off + 4 * i, mov(8 + 4 % 3, 3))
    assert hs.state(bytes(part)) == {'arm64': 'changed in part'} and hs.patch(bytes(part))[0] == part


def test_the_bytes_before_the_code_must_be_free():
    assert 'in use' in hs.state(thin(functions(), fill=bytes(TEXT - 208 - 8) + b'\1' * 8))['arm64']
    assert 'no room' in hs.state(thin(functions(), pad=208 + 64 + 4 * hs.ROOM - 4))['arm64']
    assert hs.state(thin(functions(), pad=208 + 64 + 4 * hs.ROOM)) == {'arm64': False}


def test_the_intel_code_and_windows_stay():
    arm = thin(functions())
    intel = thin({'__Zf': [NOP]}, cpu=hr.X86_64)
    data = fat(intel, arm)
    new, why = hs.patch(data)
    assert why == {'x86_64': 'not on Intel Macs', 'arm64': None} and hs.state(new) == {'x86_64': 'not on Intel Macs', 'arm64': True}
    assert new[:0x2000] == data[:0x2000] and new[0x2000:0x2000 + len(arm)] == hs.patch(arm)[0]
    exe = bytearray(0x200)
    exe[:2], exe[0x3c:0x40], exe[0x80:0x84], exe[0x98:0x9a] = b'MZ', struct.pack('<I', 0x80), b'PE\0\0', struct.pack('<H', 0x10b)
    assert hs.patch(bytes(exe)) == (bytes(exe), {'win32': 'not on Windows'})
    with pytest.raises(hr.RowsError, match='Mach-O or PE32'):
        hs.state(b'another program')


def run(data, prefix, service, device, number=None, r=None, held=None):
    """The command number the function PREFIX of the program DATA hands the dispatcher of SERVICE for the unit DEVICE:
    emulated from the instruction before the load of w2 to the dispatcher's call. The load is mov w2, #NUMBER, or
    mov x2, x<R> with HELD in the register, or our bl in its place."""
    uc = pytest.importorskip('unicorn')
    from unicorn import arm64_const as c
    code = hr.Code(data)
    a, b = code.function(prefix)
    stock = mov(2, number) if r is None else MOVE | r << 16
    i = next(k for k in range(a + 1, b) if code.words[k - 1] == mov(1, service) and (
        code.words[k] == stock or code.words[k] >> 26 == 0x25 and code.words[k + 1] >> 26 == 0x25))
    m = uc.Uc(uc.UC_ARCH_ARM64, uc.UC_MODE_ARM)
    cave = hs._padding(code, hs.ROOM)[0] - code.base
    for page in sorted({cave & ~0xfff, (cave + 4 * hs.ROOM - 1) & ~0xfff, (code.off - code.base + 4 * i) & ~0xfff}):
        m.mem_map(VM + page, 0x1000, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        m.mem_write(VM + page, bytes(data[code.base + page:code.base + page + 0x1000].ljust(0x1000, b'\0')))
    m.mem_map(0x7000000, 0x1000)
    m.mem_write(0x7000030, struct.pack('<I', device))
    m.reg_write(c.UC_ARM64_REG_X19, 0x7000000)
    m.reg_write(c.UC_ARM64_REG_X2, 0xdead)
    if r is not None:
        m.reg_write(c.UC_ARM64_REG_X0 + r, held)
    at = code.va + 4 * i
    m.emu_start(at - 4, at + 4, count=20)
    assert m.reg_read(c.UC_ARM64_REG_PC) == at + 4 and m.reg_read(c.UC_ARM64_REG_X1) == service
    assert r is None or m.reg_read(c.UC_ARM64_REG_X0 + r) == held, 'the register stays'
    return m.reg_read(c.UC_ARM64_REG_X2)


@pytest.mark.parametrize('device', [STOMP, XL, FLOOR, 0x210005, 0])
def test_the_command_goes_by_the_unit(device):
    stock = thin(functions())
    new = hs.patch(stock)[0]
    for prefix, service, (number, ours) in hs.COMMANDS:
        assert run(stock, prefix, service, device, number) == number
        assert run(new, prefix, service, device, number) == (ours if device == STOMP else number)


@pytest.mark.parametrize('r', [20, 23, 28])
@pytest.mark.parametrize('device', [STOMP, XL, FLOOR, 0x210005, 0])
def test_the_store_goes_by_the_unit_and_by_the_name(device, r):
    f = functions()
    f[hs.STORES] = store(r)
    stock = thin(f)
    new = hs.patch(stock)[0]
    assert hs.state(new) == {'arm64': True} and hs.patch(new, undo=True)[0] == stock
    for (number, ours) in (hs.STORE, hs.STORE_NAMED):
        assert run(stock, hs.STORES, hs.FILES, device, r=r, held=number) == number
        assert run(new, hs.STORES, hs.FILES, device, r=r, held=number) == (ours if device == STOMP else number)


def test_every_preset_for_the_stomp_is_written_with_six():
    """The snapshots' writer has no caller left that stores what it wrote as it is: its count is one of the others."""
    assert hs.COUNT[-1][0] == hr._m(hr.PRESET, 'WriteDeviceSnapshotsData', const=True)
    assert not hasattr(hs, 'WRITERS')


def test_the_numbers_and_the_mark_are_the_firmwares():
    import usb_commands
    assert (hs.GET[1], hs.SET[1], hs.READ[1], hs.STORE[1], hs.STORE_NAMED[1]) == usb_commands.of('hxedit_snapshots')
    with open(os.path.join(os.path.dirname(hp.__file__), '..', 'src', 'm4', 'hxedit_snapshots.s'), 'rb') as f:
        assert f.read().count(b'.ascii "' + hp.SIX_SNAPSHOTS + b'"') == 1


@pytest.fixture
def app(tmp_path, monkeypatch):
    a = tmp_path / 'HX Edit.app'
    (a / 'Contents/Resources').mkdir(parents=True)
    (a / 'Contents/Resources/HelixModelDefs.bin').write_bytes(b'')
    (a / 'Contents/MacOS').mkdir()
    (a / hp.PROGRAM).write_bytes(fat(thin({'__Zf': [NOP]}, cpu=hr.X86_64), thin(functions())))
    (a / 'Contents/Resources/Base.lproj').mkdir()
    (a / NIB).write_bytes(nib())
    monkeypatch.setattr(hp, 'takes_six', lambda image: image == 'six')
    return a


def test_the_copy_and_the_image(app):
    path = app / hp.PROGRAM
    stock, bar = path.read_bytes(), (app / NIB).read_bytes()
    assert hp.patch_snaps(str(app), 'plain') is None and hp.check_snaps(str(app), 'plain') == ([], None)
    said = 'six on arm64 (Apple silicon); three on x86_64 (Intel Mac, Rosetta): not on Intel Macs'
    assert hp.patch_snaps(str(app), 'six', write=False) == said and path.read_bytes() == stock
    assert (app / NIB).read_bytes() == bar, 'only said'
    assert hp.patch_snaps(str(app), 'six') == said and path.read_bytes() == hs.patch(stock)[0]
    assert (app / NIB).read_bytes() == hs.menu(bar)[0] != bar, 'the menu bar with the program'
    assert hp.patch_snaps(str(app), 'six') == said and (app / NIB).read_bytes() == hs.menu(bar)[0], 'once more: as it is'
    (app / NIB).write_bytes(nib(outlet='p33Menu'))
    assert hp.patch_snaps(str(app), 'six') == said + '; the menu bar lists 1: to 3: (0 menu bars p33Menu3_10, not one)'
    assert (app / NIB).read_bytes() == nib(outlet='p33Menu')
    (app / NIB).unlink()
    assert hp.patch_snaps(str(app), 'six') == said + '; the menu bar lists 1: to 3: (no MainMenu.nib)'
    (app / NIB).write_bytes(bar)
    line = 'snapshots: six for the HX Stomp on arm64 (Apple silicon)'
    assert hp.check_snaps(str(app), 'six') == ([], line)
    bad, told = hp.check_snaps(str(app), 'plain')
    assert told == line and len(bad) == 1 and 'reads none from that unit' in bad[0]
    path.write_bytes(b'another HX Edit')
    assert 'not a program this knows' in hp.patch_snaps(str(app), 'six') and path.read_bytes() == b'another HX Edit'
    assert (app / NIB).read_bytes() == bar, 'no menu entries for a program that stays at three'
    assert hp.check_snaps(str(app), 'plain') == ([], None)
    path.unlink()
    assert hp.patch_snaps(str(app), 'six') == 'the program is not here' and hp.check_snaps(str(app), 'six') == ([], None)


def test_a_thin_program_is_six_everywhere(tmp_path):
    p = tmp_path / 'program'
    p.write_bytes(thin(functions()))
    assert hs.patch_file(str(p)) == 'six' and hs.check(str(p), True) == ([], 'snapshots: six for the HX Stomp on arm64 (Apple silicon)')
    assert hs.patch_copy(str(p), None) == 'six', 'a copy without a menu file (HX Edit for Windows)'


# ---- the menu bar

NIB = 'Contents/Resources/Base.lproj/MainMenu.nib'
MENU = (300, 301, 302, None, 303, 304, 305)         # Copy, Paste, Rename, a separator, 1: to 3:


def nib(tags=MENU, outlet=hs.OUTLET, title=hs.TITLE, plain=False):
    """A MainMenu.nib of one menu bar, the outlet OUTLET: a File menu and the menu TITLE with the entries TAGS. PLAIN: the
    titles as strings, not as the localizable objects HX Edit's nib has."""
    objects = ['$null']

    def new(o):
        objects.append(o)
        return plistlib.UID(len(objects) - 1)
    kind = {n: new({'$classname': n, '$classes': [n, 'NSObject']})
            for n in ('NSMenu', 'NSMenuItem', 'NSMutableArray', 'NSLocalizableString', 'NSNibOutletConnector', 'NSIBObjectData')}

    def text(t):
        return new(t) if plain else new({'$class': kind['NSLocalizableString'], 'NS.string': t, 'NSDev': new(t),
                                         'NSKey': new(f'id-{len(objects)}.title')})

    def item(tag, name, key=''):
        i = {'$class': kind['NSMenuItem'], 'NSTitle': text(name), 'NSKeyEquiv': new(key), 'NSKeyEquivModMask': 1 << 20}
        return i if tag is None else dict(i, NSTag=tag)

    def menu(name, items):
        m = {'$class': kind['NSMenu'], 'NSTitle': text(name)}
        ref = new(m)
        m['NSMenuItems'] = new({'$class': kind['NSMutableArray'], 'NS.objects': [new(dict(i, NSMenu=ref)) for i in items]})
        return ref
    snaps = menu(title, [item(t, f'{t - hs.FIRST + 1}:', str(t - hs.FIRST + 1)) if t and t >= hs.FIRST else item(t, 'Edit it')
                         for t in tags])
    bar = menu('Main Menu', [dict(item(None, 'File'), NSSubmenu=menu('File', [item(1, 'Open')])),
                             dict(item(None, title), NSSubmenu=snaps)])
    outlets = [new({'$class': kind['NSNibOutletConnector'], 'NSLabel': new(outlet), 'NSDestination': bar})]
    root = new({'$class': kind['NSIBObjectData'], 'NSConnections': new({'$class': kind['NSMutableArray'], 'NS.objects': outlets})})
    return plistlib.dumps({'$archiver': 'NSKeyedArchiver', '$version': 100000, '$top': {'IB.objectdata': root},
                           '$objects': objects}, fmt=plistlib.FMT_BINARY)


def entries(data):
    objects = plistlib.loads(data)['$objects']
    return [(i.get('NSTag'), hs._text(objects, i['NSTitle']), objects[i['NSKeyEquiv'].data], i)
            for i in (objects[r.data] for r in hs._entries(objects))]


@pytest.mark.parametrize('plain', [False, True])
def test_the_menu_bar_gets_4_to_6(plain):
    data = nib(plain=plain)
    new, why = hs.menu(data)
    assert why is None and [e[:3] for e in entries(new)[4:]] == [(hs.FIRST + k, f'{k + 1}:', str(k + 1)) for k in range(6)]
    assert [e[:3] for e in entries(new)[:7]] == [e[:3] for e in entries(data)], 'the entries it had'
    assert hs.menu(new) == (new, None), 'a nib that has them stays'
    three, four = entries(new)[6][3], entries(new)[7][3]
    rest = [k for k in three if k not in ('NSTag', 'NSTitle', 'NSKeyEquiv')]
    assert sorted(four) == sorted(three) and all(four[k] == three[k] for k in rest), 'a copy of 3: its menu, its class, cmd'
    objects = plistlib.loads(new)['$objects']
    used = [r.data for e in entries(new)[7:] for r in (e[3]['NSTitle'], e[3]['NSKeyEquiv'])]
    assert len(set(used)) == 6 and min(used) >= len(plistlib.loads(data)['$objects']), 'each its own title and key'
    assert all(isinstance(objects[e[3]['NSTitle'].data], str) == plain for e in entries(new))


@pytest.mark.parametrize('data, why', [
    (nib(tags=(300, 303, 304)), "the entries' tags are [300, 303, 304], not 1: to 3: last"),
    (nib(tags=(303, 304, 305, 300)), 'not 1: to 3: last'),
    (nib(tags=MENU + (306,)), 'not 1: to 3: last'),
    (nib(outlet='p33Menu'), '0 menu bars p33Menu3_10, not one'),
    (nib(title='Snaps'), '0 menus Snapshots in p33Menu3_10, not one'),
    (b'no menu file', 'not a menu file this knows (InvalidFileException)'),
    (plistlib.dumps({'$top': {}}, fmt=plistlib.FMT_BINARY), 'not a menu file this knows (KeyError)'),
])
def test_another_menu_bar_stays(data, why):
    new, said = hs.menu(data)
    assert new == data and why in said


def test_an_image_is_known_by_the_modules_mark(monkeypatch):
    class Kit:
        load_l6ia_from_any = staticmethod(lambda image: (image, None))
        get_entry_swapped = staticmethod(lambda image, n: b'code' + (hp.SIX_SNAPSHOTS if image == 'six' else b'hxedit-six') + b'\0')
    monkeypatch.setattr(hp, '_fw', lambda: Kit)
    assert hp.takes_six('six') and not hp.takes_six('plain')


@pytest.fixture(scope='module')
def real():
    path = os.environ.get('HX_EDIT_APP')
    if not path:
        pytest.skip('HX_EDIT_APP is not set')
    with open(os.path.join(path, hp.PROGRAM), 'rb') as f:
        return f.read()


def test_hx_edit(real):
    """HX Edit 3.82: 22 counts with the writer's, the four commands, and the instructions of our own, in the arm64 code only."""
    assert hs.state(real) == {'x86_64': 'not on Intel Macs', 'arm64': False}
    new, why = hs.patch(real)
    assert why == {'x86_64': 'not on Intel Macs', 'arm64': None} and hs.state(new)['arm64'] is True
    assert hs.patch(new, undo=True)[0] == real
    code = hr.Code(real)
    done, plan = hs._plan(code)
    assert not done and len(plan) == 22 + 1 + 4 + hs.ROOM
    assert all(struct.unpack_from('<I', real, at)[0] == stock != ours == struct.unpack_from('<I', new, at)[0] for at, stock, ours in plan)
    for prefix, service, (number, ours) in hs.COMMANDS:
        for device, want in ((STOMP, ours), (XL, number), (FLOOR, number)):
            assert run(real, prefix, service, device, number) == number and run(new, prefix, service, device, number) == want
    for number, ours in (hs.STORE, hs.STORE_NAMED):
        for device, want in ((STOMP, ours), (XL, number), (FLOOR, number)):
            assert run(real, hs.STORES, hs.FILES, device, r=20, held=number) == number
            assert run(new, hs.STORES, hs.FILES, device, r=20, held=number) == want


def test_hx_edit_with_both_rows(real):
    """The rows' change and this one do not meet: either order gives the same program."""
    rows = hr.patch(real)[0]
    assert hs.state(rows)['arm64'] is False
    assert hs.patch(rows)[0] == hr.patch(hs.patch(real)[0])[0]
    assert hr.has_both(hs.patch(rows)[0]) == hr.has_both(rows)
