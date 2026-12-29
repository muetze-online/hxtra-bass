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
  write    L6HelixPreset::WriteDeviceSnapshotsData, which writes a preset's snapshots in the unit's form, has the
           Stomp's 3 too: 6 where the preset goes into the unit's edit buffer (HelixEditBufferContext::
           sendPresetToDevice, which every added, moved or removed block runs), and 3 as before everywhere else

get, set and write go through a few instructions of our own, in the unused bytes between the program's load commands
and its code. Stock firmware, and HXtra without HX Edit snapshots, refuse 0x13 and 0x1d: such a copy reads no preset
from a Stomp without the feature and sends it none. Other units get 0x16 and 0x15 as before.

A list of six never reaches a preset file: stock firmware's parser has room for three and no limit, and a file
outlasts the firmware that took it. What HX Edit stores through the librarian (an import, a setlist, a preset copied
to another place) goes to the unit's storage as HX Edit wrote it, so there the writer keeps the Stomp's 3: an
imported preset has snapshots 1 to 3. The writer tells the two by who called: sendPresetToDevice -> WriteToDevice ->
WriteDevicePreset -> WriteDeviceSnapshotsData, each with a frame record, so the address WriteToDevice returns to is
two records up, and only the one call in sendPresetToDevice gives 6. A save in HX Edit is the unit's own (command
0x47), which writes three and its bank B beside them.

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
SERVICE = '18HelixEditorService'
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
]
MENU = _m('25HXSnapshotsViewController', 'onUIEvent')
FIRST = 0x12f                               # the menu bar's entry of snapshot 1, by its number (the menu item's tag)
OUTLET, TITLE = 'p33Menu3_10', 'Snapshots'  # in MainMenu.nib: the Stomp's menu bar from firmware 3.10 on, and its menu
COMMANDS = [(_m(SERVICE, 'getPreset'), GET), (_m(SERVICE, 'setPreset'), SET)]
SENDER = _m('22HelixEditBufferContext', 'sendPresetToDevice')        # the preset into the unit's edit buffer: it calls
WRITERS = [_m(PRESET, 'WriteToDevice', const=True), _m(PRESET, 'WriteDevicePreset', const=True),       # these, each the
           _m(PRESET, 'WriteDeviceSnapshotsData', const=True)]                                         # next
RET, BL, DISPATCHER = 0xd65f03c0, 0x94000000, 0xf9402e60    # the last: ldr x0, [x19, #0x58], the service's dispatcher


def _mov(r, value):
    return 0x52800000 | value << 5 | r


def _cave(stock, ours):
    """w2 = OURS for the Stomp, STOCK for another unit; x19 is the service, its device id at 0x30. For a bl in the place of
    mov w2, #STOCK right before the bl of the dispatcher: x30 is about to be set, x16 and x17 are free at a call."""
    return [0xb9403270,                 # ldr w16, [x19, #0x30]
            _mov(17, STOMP & 0xffff), 0x72a00011 | (STOMP >> 16) << 5,          # mov w17, #6; movk w17, #0x21, lsl #16
            0x6b11021f,                 # cmp w16, w17
            _mov(2, stock), _mov(16, ours),
            0x1a820202,                 # csel w2, w16, w2, eq
            RET]


CAVE = [w for stock, ours in (GET, SET) for w in _cave(stock, ours)]


def _writes(r, back, at):
    """The instructions at the address AT: w<r> = 6 where WriteToDevice returns to BACK, else the Stomp's 3. For a bl in
    the place of mov w<r>, #3 in WriteDeviceSnapshotsData, whose x29 is its frame record (the caller's x29, then the
    return address). x16, x17 and the flags are free there: a compare with w<r> follows."""
    page = (back >> 12) - (at + 12 >> 12)
    return [0xf94003b0,                 # ldr x16, [x29]: WriteDevicePreset's record
            0xf9400210,                 # ldr x16, [x16]: WriteToDevice's
            0xf9400610,                 # ldr x16, [x16, #8]: where WriteToDevice returns to
            0x90000011 | (page & 3) << 29 | (page >> 2 & 0x7ffff) << 5,         # adrp x17, BACK
            0x91000231 | (back & 0xfff) << 10,                                  # add x17, x17, #BACK & 0xfff
            0xeb11021f,                 # cmp x16, x17
            _mov(r, THREE), _mov(16, SIX),
            0x1a800200 | r << 16 | r,   # csel w<r>, w16, w<r>, eq
            RET]


WRITES = len(_writes(0, 0, 0))
ROOM = WRITES + len(CAVE)               # the writer's instructions, then the commands'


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


def _framed(W, a, b):
    """Does the function at A keep a frame record: stp x29, x30 on the stack and x29 on it, in its first instructions?"""
    for k in range(a, min(a + 12, b - 1)):
        w = W[k]
        if w & 0xff407fff == 0xa9007bfd:                    # stp x29, x30, [sp, #n] or [sp, #-n]!
            n = 0 if w >> 23 & 1 else (w >> 15 & 0x7f) * 8
            return not (w >> 21 & 1 and not w >> 23 & 1) and W[k + 1] == 0x910003fd | n << 10      # add x29, sp, #n
    return False


def _chain(code):
    """(the address WriteToDevice returns to when sendPresetToDevice called it, WriteDeviceSnapshotsData's (first, end));
    RowsError unless each calls the next once, with a bl, and the three keep frame records."""
    W = code.words
    names = [SENDER, *WRITERS]
    spans = [code.function(p) for p in names]
    back = None
    for k in range(3):
        (a, b), to = spans[k], spans[k + 1][0]
        calls = [i for i in range(a, b) if W[i] >> 26 in (0x25, 0x05)               # bl or b
                 and i + ((W[i] & 0x3ffffff ^ 0x2000000) - 0x2000000) == to]
        if len(calls) != 1 or W[calls[0]] >> 26 != 0x25:
            raise RowsError(f'{names[k]}: {len(calls)} calls of {names[k + 1]}, not one bl')
        if not _framed(W, *spans[k + 1]):
            raise RowsError(f'{names[k + 1]}: no frame record')
        if k == 0:
            back = code.va + 4 * (calls[0] + 1)
    return back, spans[3]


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
    back, (a, b) = _chain(code)
    call = {i: BL | (va - (code.va + 4 * i)) >> 2 & 0x3ffffff for i in range(a, b)}
    stock, done = sorted(_counts(W, a, b, THREE)), [i for i in range(a, b) if W[i] == call[i]]
    if (len(stock), len(done)) not in ((1, 0), (0, 1)) or _counts(W, a, b, SIX):
        raise RowsError(f'{WRITERS[2]}: {len(stock)} places with the Stomp\'s 3 and {len(done)} changed, not one')
    r = (held[6] if done else W[stock[0]]) & 31
    ours = _writes(r, back, va) + CAVE
    if held not in ([0] * ROOM, ours):
        raise RowsError('the bytes before the code are in use')
    state |= {held == ours, bool(done)}
    plan += [(at + 4 * k, 0, w) for k, w in enumerate(ours)]
    i = (stock + done)[0]
    plan.append((code.off + 4 * i, _mov(r, THREE), call[i]))
    va += 4 * WRITES
    for k, (prefix, (number, _)) in enumerate(COMMANDS):
        a, b = code.function(prefix)
        to = va + 4 * k * len(CAVE) // len(COMMANDS)
        found = []
        for i in range(a + 4, b - 1):
            call = BL | (to - (code.va + 4 * i)) >> 2 & 0x3ffffff
            if W[i] in (_mov(2, number), call) and W[i - 1] == _mov(1, 6) and W[i + 1] >> 26 == BL >> 26 \
                    and DISPATCHER in W[i - 4:i]:
                found.append((i, W[i] == call, call))
        if len(found) != 1:
            raise RowsError(f'{prefix}: {len(found)} places that send command {number:#x}, not one')
        i, done, call = found[0]
        state.add(done)
        plan.append((code.off + 4 * i, _mov(2, number), call))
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
