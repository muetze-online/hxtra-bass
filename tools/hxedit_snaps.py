"""Snapshots 4 to 6 of the HX Stomp in HX Edit's program, for builds with HX Edit snapshots (hxedit_patch.py calls this).

HX Edit 3.82 reads as many snapshots as the unit's preset lists, but takes 3 as the HX Stomp's count wherever it shows,
edits, copies or writes them. The count is no data: every function has it as its own instruction, 4 for the HX Stomp
XL and the HX Effects, 3 for the HX Stomp (device id 0x210006), 8 for the others. This changes instructions in the
program's arm64 code (Apple silicon), found by the function's symbol and the instructions around them, not by
address. All are found, as often as expected, or the code is not changed:

  count    the Stomp's 3 in 19 functions (21 places), each a mov #3 after a compare with the Stomp's id or picked by a
           csel after one: 6. The preset's model, the snapshot menus, copy and paste
  menu     HXSnapshotsViewController::onUIEvent takes the menu bar's snapshot entries by their number, 303 on, and
           the Stomp's up to 305: 308
  get      HelixEditorService::getPreset asks for the edit buffer with command 0x16: for the Stomp 0x13, which the
           firmware's HX Edit snapshots answers with six snapshots (src/m4/hxedit_snapshots.s)
  set      HelixEditorService::setPreset sends it with 0x15: for the Stomp 0x1d
  read     HelixLibrarianService::getPreset reads a preset of the unit's storage with command 4: for the Stomp 0x1f,
           which gives the preset with six snapshots
  store    HelixLibrarianService::setPreset stores one with 5, or 8 with a name: for the Stomp 0x20 or 0x26, which take
           a preset with six
  write    L6HelixPreset::WriteDeviceSnapshotsData, which writes a preset's snapshots in the unit's form, has the
           Stomp's 3 too: 6

The four commands go through a few instructions of our own, in the unused bytes between the program's load commands and
its code. Stock firmware, and HXtra without HX Edit snapshots, refuse the five numbers: such a copy reads no preset
from a Stomp without the feature and sends it none. Other units get the stock numbers as before.

A list of six never reaches a preset of the unit's storage: stock firmware's parser has room for three and no limit,
and a stored preset outlasts the firmware that took it. HX Edit writes every preset for the Stomp with six now, and
all it writes goes to the unit by 0x1d (the edit buffer, which is no storage) or by 0x20 and 0x26, where the firmware
stores a list of three with snapshots 4 to 6 under a key of its own, and 0x1f puts them together again. So an export,
an import, a setlist, a backup and a preset copied to another place keep six; the files HX Edit writes are its own
form, which lists a preset's snapshots by name and which a stock HX Edit reads three of. A save in HX Edit is the
unit's own (command 0x47), which writes three and its bank B beside them.

The menu bar's Snapshots menu is no code: MainMenu.nib holds one menu bar a unit, the Stomp's from firmware 3.10 on
with the entries 1: to 3:. menu() adds 4: to 6: there, each a copy of 3: with its number, its key (cmd-4 to cmd-6) and
its tag. HX Edit fills in their names as it does for the others, by the tag.

The x86_64 code (Intel Macs, Rosetta) and HX Edit for Windows stay as they are: three snapshots, as with a stock HX
Edit. On an Intel Mac the menu bar's three new entries show without a name and do nothing.
"""
import os
import plistlib
import struct

from hxedit_rows import ARCH, ARM64, PRESET, WHERE, Code, RowsError, _m, _pe, arches

STOMP, THREE, SIX = 0x210006, 3, 6
GET, SET = (0x16, 0x13), (0x15, 0x1d)                       # (stock, for the Stomp), as in tools/usb_commands.py
READ, STORE, STORE_NAMED = (4, 0x1f), (5, 0x20), (8, 0x26)
SERVICE, LIBRARIAN = '18HelixEditorService', '21HelixLibrarianService'
EDITOR, FILES = 6, 2                        # the services' numbers: w1 at the dispatcher's call
COUNT = [
    (_m(PRESET, 'ReadBypassAndControllerAssignsFromDevice'), 1),
    (_m(PRESET, 'AddDefaultSnapshots'), 1),
    (_m(PRESET, 'AddSnapshotController'), 1),
    (_m(PRESET, 'CopyParamGroup'), 1),
    (_m(PRESET, 'CopySnapshotValuesFromPreset'), 1),
    (_m(PRESET, 'RemoveAllSnapshotControllers'), 1),
    (_m(PRESET, 'RemoveSnapshotCommand'), 1),
    (_m(PRESET, 'RemoveSnapshotController'), 1),
    (_m(PRESET, 'RemoveSnapshotGroup'), 1),
    (_m(PRESET, 'RenameParamGroup'), 1),
    (_m(PRESET, 'TranslateSnapshots'), 1),
    (_m(PRESET, 'Translate_CommandCenterTriggers'), 3),
    (_m(PRESET, 'copyGroupParamsToHostClipboardData', const=True), 1),
    (_m(PRESET, 'pasteHostClipboardParameters'), 1),
    (_m(PRESET, 'ReadNativePreset'), 1),
    (_m(PRESET, 'WriteNativePreset', const=True), 1),
    (_m('22HelixEditBufferContext', 'setSnapshotParam'), 1),
    (_m('25HXSnapshotsViewController', 'buildSnapshotMenu'), 1),
    (_m('31HXCommandCenterDialogController', 'buildSnapshotMenu'), 1),
    (_m(PRESET, 'WriteDeviceSnapshotsData', const=True), 1),
]
MENU = _m('25HXSnapshotsViewController', 'onUIEvent')
FIRST = 0x12f                               # the menu bar's entry of snapshot 1, by its number (the menu item's tag)
OUTLET, TITLE = 'p33Menu3_10', 'Snapshots'  # in MainMenu.nib: the Stomp's menu bar from firmware 3.10 on, and its menu
COMMANDS = [(_m(SERVICE, 'getPreset'), EDITOR, GET), (_m(SERVICE, 'setPreset'), EDITOR, SET),
            (_m(LIBRARIAN, 'getPreset'), FILES, READ)]
STORES = _m(LIBRARIAN, 'setPreset')         # it hands the dispatcher 5 or 8 in a register, picked by a csel before
RET, BL, DISPATCHER = 0xd65f03c0, 0x94000000, 0xf9402e60    # the last: ldr x0, [x19, #0x58], the service's dispatcher
ID = [0xb9403270,                           # ldr w16, [x19, #0x30]: x19 is the service, the unit's id at 0x30
      0x52800011 | (STOMP & 0xffff) << 5, 0x72a00011 | (STOMP >> 16) << 5]      # mov w17, #6; movk w17, #0x21, lsl #16


def _mov(r, value):
    return 0x52800000 | value << 5 | r


def _cave(stock, ours):
    """w2 = OURS for the Stomp, STOCK for another unit. For a bl in the place of mov w2, #STOCK right before the bl of the
    dispatcher: x30 is about to be set, x16 and x17 are free at a call."""
    return ID + [0x6b11021f,            # cmp w16, w17
                 _mov(2, stock), _mov(16, ours),
                 0x1a820202,            # csel w2, w16, w2, eq
                 RET]


def _stores(r):
    """w2 = w<r> for another unit; for the Stomp 0x20 where w<r> is 5 and 0x26 else (8). For a bl in the place of
    mov x2, x<r> right before the bl of the dispatcher."""
    return ID + [0xaa0003e2 | r << 16,  # mov x2, x<r>
                 0x6b11021f,            # cmp w16, w17
                 0x540000a1,            # b.ne to the ret
                 0x7100001f | STORE[0] << 10 | r << 5,      # cmp w<r>, #5
                 _mov(2, STORE[1]), _mov(16, STORE_NAMED[1]),
                 0x1a900042,            # csel w2, w2, w16, eq
                 RET]


def _caves(r):
    """All the instructions of our own, in the order of COMMANDS and then the store's, whose register is x<r>."""
    return [w for _, _, (stock, ours) in COMMANDS for w in _cave(stock, ours)] + _stores(r)


EACH = len(_cave(0, 0))
ROOM = len(_caves(0))


def _imm(w):
    return w >> 5 & 0xffff if w & 0xffe00000 == 0x52800000 else None


def _held(W, a, i, r):
    """What w<r> holds at word I from the nearest mov w<r>, #imm (with its movk) before it in the function from A; None
    once something else writes the register first."""
    for k in range(i - 1, a - 1, -1):
        w = W[k]
        if w & 31 != r:
            continue
        v = _imm(w)
        if v is not None:
            return v | (W[k + 1] >> 5 & 0xffff) << 16 if k + 1 < i and W[k + 1] & 0xffe0001f == 0x72a00000 | r else v
        if w & 0xff80001f == 0x72800000 | r:                # its movk
            continue
        if w & 0x1f000000 in (0x0a000000, 0x0b000000, 0x11000000, 0x12000000, 0x13000000, 0x1a000000) \
                or w & 0x3b400000 == 0x39400000:            # logic, add, sub, bitfield, csel ...; a load
            return None
    return None


def _by_id(W, a, i, back):
    """Is the nearest compare in the BACK words before I a cmp w, w with a register that holds the Stomp's id? (After a
    cmp with a number it is another value of the Stomp's: its 6 or 8 blocks a DSP by the firmware's version.)"""
    for k in range(i - 1, max(a, i - back) - 1, -1):
        x = W[k]
        if x & 0xff20001f == 0x6b00001f:
            return STOMP in (_held(W, a, k, x >> 5 & 31), _held(W, a, k, x >> 16 & 31))
        if x & 0x7f00001f == 0x7100001f:                    # cmp w, #imm
            return False
    return False


def _counts(W, a, b, value):
    """The words in the function [A, B) that load VALUE as the Stomp's count."""
    found = set()
    for i in range(a, b):
        w = W[i]
        if w & ~0x1f == _mov(0, value) and not (i + 1 < b and W[i + 1] & 0xff80001f == 0x72800000 | w & 31):
            if _by_id(W, a, i, 4):                          # on the Stomp's branch
                found.add(i)
        elif w & 0xffe0fc00 == 0x1a800000 and _by_id(W, a, i, 3):      # csel w, wn, wm, eq after the compare
            n = w >> 5 & 31
            if _held(W, a, i, n) == value:
                found.add(next(k for k in range(i - 1, a - 1, -1) if W[k] == _mov(n, value)))
    return found


def _picked(W, a, i, r):
    """Is w<r> at word I what a csel picked of 5 and 8 (store, and store with a name), the last to write the register in the
    32 instructions before?"""
    for k in range(i - 1, max(a, i - 32) - 1, -1):
        w = W[k]
        if w & 31 != r or w >> 26 & 31 == 5 or w & 0xff000010 == 0x54000000 or w & 0x7c000000 == 0x34000000 \
                or w & 0x3b400000 == 0x39000000:            # another register; b and bl, b.cond, cbz and tbz, a store
            continue
        return w & 0xffe00c1f == 0x1a800000 | r \
            and {_held(W, a, k, w >> 5 & 31), _held(W, a, k, w >> 16 & 31)} == {STORE[0], STORE_NAMED[0]}
    return False


def _sends(code, prefix, service, to, stock):
    """[(word, whether it is our bl, the bl to TO there)] of the places in the function PREFIX that hand the dispatcher a
    command of SERVICE: w2 loaded by an instruction STOCK(word) is true of, or by a bl to TO, between mov w1, #SERVICE and
    the dispatcher's bl."""
    W = code.words
    a, b = code.function(prefix)
    found = []
    for i in range(a + 4, b - 1):
        call = BL | (to - (code.va + 4 * i)) >> 2 & 0x3ffffff
        if (stock(W[i]) or W[i] == call) and W[i - 1] == _mov(1, service) and W[i + 1] >> 26 == BL >> 26 \
                and DISPATCHER in W[i - 4:i]:
            found.append((i, W[i] == call, call))
    return found


def _padding(code, words):
    """(file offset, address) of WORDS words right before the code, in the unused bytes after the load commands: mapped
    and executable with the code, since __TEXT starts with the file's first byte."""
    d, b = code.data, code.base
    count, size = struct.unpack_from('<II', d, b + 16)
    p, text = b + 32, None
    for _ in range(count):
        cmd, n = struct.unpack_from('<II', d, p)
        if cmd == 0x19 and d[p + 8:p + 24].rstrip(b'\0') == b'__TEXT':
            text = struct.unpack_from('<4Q2I', d, p + 24)
        p += n
    if text is None:
        raise RowsError('no __TEXT segment')
    vm, _, off, _, _, prot = text
    at = (code.off - 4 * words) & ~3
    if off or not prot & 4 or code.va - vm != code.off - b or at < b + 32 + size + 64:
        raise RowsError('no room for the instructions of our own before the code')
    return at, vm + at - b


def _plan(code):
    """(whether the code is changed, [(file offset, stock word, our word)]); RowsError for a code this does not know."""
    W, plan, state = code.words, [], set()
    for prefix, n, three, six in [(p, n, THREE, SIX) for p, n in COUNT] + [(MENU, 1, FIRST + THREE - 1, FIRST + SIX - 1)]:
        a, b = code.function(prefix)
        stock, ours = _counts(W, a, b, three), _counts(W, a, b, six)
        if (len(stock), len(ours)) not in ((n, 0), (0, n)):
            raise RowsError(f'{prefix}: {len(stock)} places with the Stomp\'s {three} and {len(ours)} with {six}, not {n}')
        state.add(bool(ours))
        plan += [(code.off + 4 * i, W[i] & 31 | _mov(0, three), W[i] & 31 | _mov(0, six)) for i in sorted(stock | ours)]
    at, va = _padding(code, ROOM)
    held = list(struct.unpack_from(f'<{ROOM}I', code.data, at))
    for k, (prefix, service, (number, _)) in enumerate(COMMANDS):
        found = _sends(code, prefix, service, va + 4 * k * EACH, lambda w: w == _mov(2, number))
        if len(found) != 1:
            raise RowsError(f'{prefix}: {len(found)} places that send command {number:#x}, not one')
        i, done, call = found[0]
        state.add(done)
        plan.append((code.off + 4 * i, _mov(2, number), call))
    found = _sends(code, STORES, FILES, va + 4 * len(COMMANDS) * EACH, lambda w: w & 0xffe0ffff == 0xaa0003e2)
    if len(found) != 1:
        raise RowsError(f'{STORES}: {len(found)} places that send the command in a register, not one')
    i, done, call = found[0]
    r = (held[len(COMMANDS) * EACH + len(ID)] if done else W[i]) >> 16 & 31
    if not _picked(W, code.function(STORES)[0], i, r):
        raise RowsError(f'{STORES}: the command it sends is not one of {STORE[0]} and {STORE_NAMED[0]}')
    state.add(done)
    plan.append((code.off + 4 * i, 0xaa0003e2 | r << 16, call))
    ours = _caves(r)
    if held not in ([0] * ROOM, ours):
        raise RowsError('the bytes before the code are in use')
    state.add(held == ours)
    plan += [(at + 4 * k, 0, w) for k, w in enumerate(ours)]
    if len(state) != 1:
        raise RowsError('changed in part')
    return state.pop(), plan


def _codes(data):
    """{arch: Code, or why this does not change it}. RowsError for no program."""
    if _pe(data):
        return {'win32': 'not on Windows'}
    found = arches(data)
    if not found:
        raise RowsError('the program does not read as a Mach-O or PE32 file')
    out = {}
    for cpu in found:
        if cpu == ARM64:
            out[ARCH[cpu]] = Code(data, cpu)
        elif cpu in ARCH:
            out[ARCH[cpu]] = 'not on Intel Macs'
    return out


def _plans(data):
    out = {}
    for arch, code in _codes(data).items():
        try:
            out[arch] = code if isinstance(code, str) else _plan(code)
        except RowsError as e:
            out[arch] = str(e)
    return out


def state(data):
    """{arch: True (six snapshots for the Stomp), False (HX Edit as it is) or why neither}. RowsError for no program."""
    return {a: p if isinstance(p, str) else p[0] for a, p in _plans(data).items()}


def patch(data, undo=False):
    """The program DATA with six snapshots for the Stomp (UNDO: as HX Edit has it) and {arch: None or why that code stays
    as it is}."""
    out, why = bytearray(data), {}
    for arch, p in _plans(data).items():
        why[arch] = p if isinstance(p, str) else None
        if why[arch] is None:
            for at, stock, ours in p[1]:
                struct.pack_into('<I', out, at, stock if undo else ours)
    return bytes(out), why


# ---- the menu bar: MainMenu.nib, a keyed archive whose objects name each other by their place in one list

def _at(objects, x):
    return objects[x.data] if isinstance(x, plistlib.UID) else x


def _text(objects, x):
    x = _at(objects, x)
    return x.get('NS.string') if isinstance(x, dict) else x


def _entries(objects):
    """The Stomp's Snapshots menu in the nib's OBJECTS: its entries, a list of references to change in place."""
    def named(o):
        return _at(objects, o['$class']).get('$classname') if isinstance(o, dict) and '$class' in o else None
    bars = [o['NSDestination'] for o in objects
            if named(o) == 'NSNibOutletConnector' and _text(objects, o.get('NSLabel')) == OUTLET]
    if len(bars) != 1:
        raise RowsError(f'{len(bars)} menu bars {OUTLET}, not one')
    menus = []
    for ref in _at(objects, _at(objects, bars[0])['NSMenuItems'])['NS.objects']:
        sub = _at(objects, ref).get('NSSubmenu')
        if sub is not None and _text(objects, _at(objects, sub).get('NSTitle')) == TITLE:
            menus.append(_at(objects, sub))
    if len(menus) != 1:
        raise RowsError(f'{len(menus)} menus {TITLE} in {OUTLET}, not one')
    return _at(objects, menus[0]['NSMenuItems'])['NS.objects']


def menu(nib):
    """(MainMenu.nib's bytes NIB with the entries 4: to 6: in the Stomp's Snapshots menu, None), or (NIB, why it stays as it
    is). An entry is a copy of 3:, the menu's last, with its own number, key and tag; a nib that has them stays."""
    try:
        arch = plistlib.loads(nib)
        objects = arch['$objects']
        entries = _entries(objects)
        tags = [_at(objects, e).get('NSTag') for e in entries]
        numbered = [t for t in tags if t is not None and t >= FIRST]
        if numbered == list(range(FIRST, FIRST + SIX)):
            return nib, None
        if numbered != list(range(FIRST, FIRST + THREE)) or tags[-THREE:] != numbered:
            raise RowsError(f'the entries\' tags are {tags}, not 1: to 3: last')
        last = _at(objects, entries[-1])
        title = _at(objects, last['NSTitle'])

        def new(o):
            objects.append(o)
            return plistlib.UID(len(objects) - 1)
        for k in range(THREE + 1, SIX + 1):
            name = f'{k}:'
            if isinstance(title, dict):
                name = dict(title, **{'NS.string': name})
                for key, text in (('NSDev', f'{k}:'), ('NSKey', f'hxtra-snapshot-{k}.title')):
                    if key in name:
                        name[key] = new(text)
            entries.append(new(dict(last, NSTag=FIRST + k - 1, NSTitle=new(name), NSKeyEquiv=new(str(k)))))
        return plistlib.dumps(arch, fmt=plistlib.FMT_BINARY), None
    except RowsError as e:
        return nib, str(e)
    except (plistlib.InvalidFileException, KeyError, IndexError, TypeError, AttributeError, ValueError) as e:
        return nib, f'not a menu file this knows ({type(e).__name__})'


# ---- for hxedit_patch.py: the copy's program at PATH, its MainMenu.nib at NIB

def _read(path):
    if not os.path.isfile(path):
        return None
    with open(path, 'rb') as f:
        return f.read()


def patch_file(path, write=True):
    """Six snapshots in the program at PATH: 'six', 'six on ...; three on ...' or why it shows three. WRITE False: only
    say it."""
    data = _read(path)
    if data is None:
        return 'the program is not here'
    try:
        new, why = patch(data)
    except RowsError as e:
        return f'not a program this knows ({e})'
    left = [f'{a} ({WHERE[a]}): {w}' for a, w in why.items() if w]
    if write and len(left) < len(why):
        with open(path, 'wb') as f:
            f.write(new)
    if not left:
        return 'six'
    done = ', '.join(f'{a} ({WHERE[a]})' for a, w in why.items() if not w)
    return (f'six on {done}; ' if done else '') + 'three on ' + '; '.join(left)


def patch_copy(path, nib, write=True):
    """patch_file for the program at PATH, and for a program with six snapshots the menu bar's entries in the MainMenu.nib
    at NIB (None: a copy without one, HX Edit for Windows). The text is patch_file's, with why the menu bar lists 1: to
    3: if it does."""
    said = patch_file(path, write)
    if nib is None or not said.startswith('six'):
        return said
    data = _read(nib)
    new, why = (data, 'no MainMenu.nib') if data is None else menu(data)
    if write and new != data:
        with open(nib, 'wb') as f:
            f.write(new)
    return said + (f'; the menu bar lists 1: to 3: ({why})' if why else '')


def check(path, answered):
    """check's part for the program at PATH: (problems, its line on the snapshots or None). A copy that asks the Stomp for
    six snapshots needs an image that answers (ANSWERED)."""
    data = _read(path)
    try:
        six = [f'{a} ({WHERE[a]})' for a, v in (state(data) if data is not None else {}).items() if v is True]
    except RowsError:
        six = []
    if not six:
        return [], None
    bad = [] if answered else [
        'the copy reads the HX Stomp\'s presets with the commands of HX Edit snapshots, which this image does not have: it '
        'reads none from that unit (patch a fresh copy for this image, or build with HX_EDIT_SNAPSHOTS=1)']
    return bad, 'snapshots: six for the HX Stomp on ' + ', '.join(six)
