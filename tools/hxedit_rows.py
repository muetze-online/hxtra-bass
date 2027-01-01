"""Both block rows of the HX Stomp in HX Edit's program, for builds with More Blocks (hxedit_patch.py calls this).

HX Edit 3.82 reads a Stomp preset's 16 cells but takes 8 as the Stomp's blocks a DSP and allows one block a column. This
changes instructions in the program's arm64 code (Apple silicon) and x86_64 code (Intel Macs, Rosetta), in place (no
bytes added), found by the function's symbol and the instructions around them, not by address. In each code all are
found, as often as expected, or that code is not changed:

  eight    the Stomp's blocks a DSP (arm64: mov #8 next to mov #6, which older firmware has, and a csel hi; x86_64: seta
           and lea 6(r,r), 6 or 8; the other units' branch has 16 or 8): 16, as on the Helix
  flow     the test for units with one block a column (device id - 0x210005 in the bit mask 0x43) without the Stomp (0x41)
           where blocks are added, moved and shown. It stays where the Split and the Merge follow a move, at the cursor, in
           the context menu, and wherever a preset is read or written: those know the Stomp's layout by it
  free id  where a new block gets its number (block0 ...), the Stomp's 8 kept in a register for the loop (x86_64: the
           same shape as eight): 16, so a block pasted into an empty place, or a model the unit sets in an empty place
           while HX Edit is open, finds a free number while 8 or more blocks are in the preset
  ordinal  the block ordinal table counts to 16 for the Stomp
  again    that table keeps each block's number when a preset HX Edit has open is read again (the unit's topology notice:
           the Split or the Merge changed there, or Rows turned). For units with one block a column it enters a number in
           both rows; two blocks in a column then got one number, and the top row's was gone from the view. Without the
           Stomp (0x43 to 0x41), as in flow
  routing  a serial preset (routing 0x11, which HX Edit takes for one row) is read as one with a Split and a Merge. The
           unit's More Blocks puts the flag back when HX Edit writes the preset

On x86_64 eight's lea becomes lea 14(r,r): 16 for the firmware More Blocks needs, 14 for one before 2.9 (arm64 keeps 6
there); a copy is made only for an image with More Blocks.

HX Edit for Windows (HX Edit.exe, 32-bit, no symbols): the same places in HX Edit 3.82's, known by its SHA-256 and kept
by address (found once by what each function does). Its places of a chain of tests take 0x21ff06, no unit, for the
Stomp's 0x210006; calls of a shared test the Mac keeps elsewhere go to a copy of it without the Stomp, and the routing
goes through a few instructions of our own, both in padding between functions. Line 6's signature is taken off (the
change breaks it). Any other HX Edit.exe is not changed.
"""
import bisect
import hashlib
import os
import re
import shutil
import struct

ARM64, X86_64 = 0x0100000c, 0x01000007
ARCH = {ARM64: 'arm64', X86_64: 'x86_64'}
WHERE = {'arm64': 'Apple silicon', 'x86_64': 'Intel Mac, Rosetta', 'win32': 'Windows'}
EDIT, FLOW, VIEW, PRESET = ('22HelixEditBufferContext', '16HXSignalFlowData', '16HXSignalFlowView', '13L6HelixPreset')


def _m(cls, name, const=False):
    return f'__ZN{"K" if const else ""}{cls}{len(name)}{name}E'


EIGHT = [
    _m(PRESET, 'WriteHelixCoreSignalFlow_P33', True), _m(PRESET, 'HCGridPosFromDspAndGroup', True),
    _m(PRESET, 'HCGridPosToDspAndGroup', True), _m(PRESET, 'ReadBypassAndControllerAssignsFromDevice'),
    _m(PRESET, 'WriteDeviceZones', True), _m(PRESET, 'WriteDeviceSnapshotBlocks_HelixCore', True),
    _m(PRESET, 'GetFsCtrlLocationAssign_HelixCore', True), _m(PRESET, 'GetFsCtrlLocationAssign', True),
    _m(EDIT, 'handleDeviceBlockClear'), _m(EDIT, 'updateFavoriteReferencesForAdd'),
    _m(EDIT, 'updateFavoriteReferencesForReplace'), _m(EDIT, 'updateReturnPathFlags'), _m(EDIT, 'updateSendPathFlags'),
    _m(EDIT, 'clearAllParamGroups'), _m(EDIT, 'initBlockIDMapForDevicePreset'), _m(EDIT, 'moveBlock'),
    _m(EDIT, 'moveAndShiftBlocks_StompTypeFlow'), _m(EDIT, 'moveAndShiftBlocks'), _m(EDIT, 'addBlock'), _m(EDIT, 'removeBlock'),
    _m(EDIT, 'pasteAmpFXBlockInto'), _m(EDIT, 'pasteOverAmpFXBlock'), _m(EDIT, 'shiftBlocksForPasteInsert_StompTypeFlow'),
    _m(EDIT, 'shiftBlocksForPasteInsert'), _m(EDIT, 'restoreBlockStateForUndoRedo'), _m(EDIT, 'isTopologyChangeForBlockMove'),
    _m(EDIT, 'isTopologyChangeForBlockRemove'), _m(EDIT, 'blockAtMoveTargetLocation'),
    _m(EDIT, 'updateFavoriteReferencesForClear'), _m(EDIT, 'updateFavoriteReferencesForMove'),
    _m(PRESET, 'SyncCurrentSnapshotBlocks'), _m(PRESET, 'ClearParamGroup'), _m(PRESET, 'validateCursorForTopology'),
    _m(PRESET, 'CalculateDSPLoad', True) + 'iR', _m(PRESET, 'pasteHostClipboardParameters'), _m(PRESET, 'SetDspState'),
    _m(PRESET, 'SyncIrUuids'), _m(PRESET, 'DebugIrs'), _m(FLOW, 'syncAllObjsToEdLib'),
]
# (function, its 0x43 tests to change, how many it has)
ONE_A_COLUMN = [
    ('__ZN26HXSignalFlowViewController6OnDropE', (0,), 1),
    (_m(FLOW, 'diffWith', True), (0,), 1),
    (_m(FLOW, 'generateMoveForAmpFxObject', True), (0, 1), 2),
    (_m(FLOW, 'moveObjTo'), (0,), 1),
    (_m(FLOW, 'isEmptySlotForMove'), (0,), 1),
    (_m(FLOW, 'insertRemoteObjAt'), (0,), 1),
    (_m(FLOW, 'syncAllObjsToEdLib'), (0, 1), 2),
    (_m(VIEW, 'generateDropZonesForAmpFx'), (0, 1), 2),
    (_m(VIEW, 'generateDropZonesForRemoteObj'), (0,), 1),
    (_m(EDIT, 'moveBlock'), (0, 1, 2), 5),                  # 3 and 4: the Split and the Merge after the move
    (_m(EDIT, 'addBlock'), (0,), 1),
    (_m(EDIT, 'findEmptyLocationOnPath'), (0,), 1),
    (_m(EDIT, 'blockAtMoveTargetLocation'), (0,), 1),
]
# functions whose search for a free block number keeps the Stomp's 8 in a register set before the loop: a paste, and a
# model the unit sets in an empty place (without it HX Edit leaves that place empty while the unit has the block)
FREE_ID = [_m(EDIT, 'pasteAmpFXBlockInto'), _m(EDIT, 'handleDeviceModelLoad')]
ORDINALS = '__ZL30initBlockOrdinalTableForPresetR'
AGAIN = [(ORDINALS, (0,), 1)]                               # as ONE_A_COLUMN; copies made before 2026-12-27 lack it
ROUTING = _m(PRESET, 'ReadHelixCoreSignalFlow_P33')


class RowsError(Exception):
    """This program is not one whose rows can be patched; nothing was changed."""


def replace_file(path, data):
    """DATA as the file at PATH, whole or not at all: written beside it, then put in its place with its mode. Every change of a
    file of the copy goes through this, so a patch that breaks off leaves no cut file."""
    new = path + '.new'
    try:
        with open(new, 'wb') as f:
            f.write(data)
        if os.path.exists(path):
            shutil.copymode(path, new)
        os.replace(new, path)
    except BaseException:
        if os.path.exists(new):
            os.remove(new)
        raise


def arches(data):
    """The cpu types of the Mach-O program DATA (thin or universal), in file order; [] for anything else."""
    try:
        if data[:4] == b'\xca\xfe\xba\xbe':
            return [struct.unpack_from('>I', data, 8 + 20 * i)[0] for i in range(struct.unpack_from('>I', data, 4)[0])]
        if data[:4] == b'\xcf\xfa\xed\xfe':
            return [struct.unpack_from('<I', data, 4)[0]]
    except struct.error:
        pass
    return []


class Code:
    """The code of one cpu (arm64 or x86_64) in a Mach-O program (thin or universal), and its functions by symbol.

    arm64: words, the instructions, and functions as indices into them; x86_64: text, the bytes, and functions as
    offsets into it."""

    def __init__(self, data, cpu=ARM64):
        self.data, self.base, self.cpu, self.name = data, 0, cpu, ARCH[cpu]
        try:
            self._load()
        except (struct.error, IndexError, ValueError) as e:
            raise RowsError(f'the program does not read as a Mach-O file ({e})')

    def _load(self):
        d, unit = self.data, 4 if self.cpu == ARM64 else 1
        if d[:4] == b'\xca\xfe\xba\xbe':
            for i in range(struct.unpack_from('>I', d, 4)[0]):
                cpu, _, off, _, _ = struct.unpack_from('>5I', d, 8 + 20 * i)
                if cpu == self.cpu:
                    self.base = off
                    break
            else:
                raise RowsError(f'the program has no {self.name} code')
        b = self.base
        magic, cpu = struct.unpack_from('<II', d, b)
        if magic != 0xfeedfacf or cpu != self.cpu:
            raise RowsError(f'the program has no {self.name} code')
        p, text, symtab = b + 32, None, None
        for _ in range(struct.unpack_from('<I', d, b + 16)[0]):
            cmd, size = struct.unpack_from('<II', d, p)
            if cmd == 0x19:
                for q in range(p + 72, p + 72 + 80 * struct.unpack_from('<I', d, p + 64)[0], 80):
                    if d[q:q + 16].rstrip(b'\0') == b'__text':
                        text = struct.unpack_from('<QQI', d, q + 32)
            elif cmd == 2:
                symtab = struct.unpack_from('<4I', d, p + 8)
            p += size
        if text is None or symtab is None:
            raise RowsError('the program has no code or no symbols')
        self.va, size, self.off = text
        self.off += b
        if self.off + size > len(d):
            raise RowsError(f'the program\'s {self.name} code is cut short')
        if unit == 4:
            self.words = list(struct.unpack_from(f'<{size // 4}I', d, self.off))
        else:
            self.text = bytes(d[self.off:self.off + size])
        self.size = size // unit
        symoff, count, stroff, _ = symtab
        self.names = {}
        for n, kind, _, _, value in struct.iter_unpack('<IBBHQ', d[b + symoff:b + symoff + 16 * count]):
            if kind & 0xee == 0x0e and self.va <= value < self.va + size:       # defined in a section, no debug entry
                at = b + stroff + n
                self.names[bytes(d[at:d.index(b'\0', at)]).decode('utf-8', 'replace')] = (value - self.va) // unit
        self.starts = sorted(set(self.names.values()))

    def function(self, prefix):
        """(first, end) of the one function whose symbol starts with PREFIX, as indices into words (arm64) or offsets
        into text (x86_64)."""
        at = {i for n, i in self.names.items() if n.startswith(prefix) and '.cold.' not in n}
        if len(at) != 1:
            raise RowsError(f'{prefix}: {len(at)} functions')
        i = at.pop()
        k = bisect.bisect_right(self.starts, i)
        return i, self.starts[k] if k < len(self.starts) else self.size


def _mov(w, value):
    return w & ~0x1f == 0x52800000 | value << 5


def _helix_blocks(W, i):
    """Does the branch before the instruction at I go, for the other units, to mov #16, mov #8, csel eq: blocks a DSP?

    The same shape with 8 alone there counts the places of a row, 8 on every unit, and stays."""
    for k in range(i - 1, max(i - 14, -1), -1):
        if W[k] & 0xff000010 == 0x54000000:                                     # b.cond
            off = W[k] >> 5 & 0x7ffff
            t = k + off - (off >> 18 << 19)
            return any(_mov(x, 16) and _mov(y, 8) and z & ~0x1f == 0x1a800000 | (x & 31) << 16 | (y & 31) << 5
                       for x, y, z in zip(W[t:t + 6], W[t + 1:t + 7], W[t + 2:t + 8]))
    return False


def _eight(W, a, b, n):
    """Indices of the mov #N, the Stomp's blocks a DSP, that a csel hi takes over the mov #6 next to it."""
    out = []
    for i in range(a + 1, b - 2):
        six = next((k for k in (i - 1, i + 1) if _mov(W[k], 6)), None)
        if six is None or not _mov(W[i], n):
            continue
        sel = W[max(i, six) + 1]
        if sel & 0xfffffc00 == 0x1a808000 | (W[six] & 31) << 16 and sel >> 5 & 31 == W[i] & 31 and _helix_blocks(W, i):
            out.append(i)
    return out


def _free_id(W, a, b, done):
    """Indices of the csel hi (DONE: the mov #16 put there) that picks the Stomp's 8 from a register set before the loop.

    The other units' branch after it takes the same register for the XL (mov #16, csel eq), so the register stays 8
    and only the Stomp's pick becomes a mov #16."""
    out = []
    for i in range(a + 1, b - 2):
        w = W[i]
        if done:
            if w & ~0x1f != 0x52800200:
                continue
            d = w & 31
        elif w & 0xffe0fc00 == 0x1a808000:                                        # csel w, w, w, hi
            d = w & 31
        else:
            continue
        for k in range(i + 1, min(i + 12, b - 1)):
            x, y = W[k], W[k + 1]
            if not (_mov(x, 16) and y & 0xfffffc00 == 0x1a800000 | (x & 31) << 16 and y & 31 == d):   # csel eq
                continue
            n = y >> 5 & 31
            if not any(_mov(W[j], 8) and W[j] & 31 == n for j in range(a, i)):
                continue
            if done or (w >> 5 & 31 == n and any(_mov(W[j], 6) and W[j] & 31 == w >> 16 & 31 for j in range(a, i))):
                out.append(i)
            break
    return out


def _routing(W, a, b, done):
    """The ten instructions that turn the routing into a topology: w8 = routing - 1, over 3 is one row."""
    n = [('ldr', 0xffffffff, 0xb9400288), ('sub', 0xffffffff, 0x51000508), ('cmp', 0xffffffff, 0x71000d1f),
         ('b.hi', 0xffffffff, 0x540000a8), ('table', 0x9f00001f, 0x90000009), ('table+', 0xffc003ff, 0x91000129),
         ('entry', 0xffffffff, 0xf868d934), ('b', 0xffffffff, 0x14000003), ('one', 0x9f00001f, 0x90000014),
         ('one+', 0xffc003ff, 0x91000294)]
    if done:
        by = {x[0]: x for x in n}
        n = [by['ldr'], by['sub'], ('and', 0xffffffff, 0x12000d08), by['table'], by['table+'], by['one'], by['one+'], by['cmp'],
             ('b.hi', 0xffffffff, 0x54000048), by['entry']]
    return [i for i in range(a, b - 9) if all(W[i + k] & m == v for k, (_, m, v) in enumerate(n))]


def _sites_arm64(code, done=False, free=True, again=True):
    """[(index, new word)] of every arm64 instruction to change. DONE: the places in a program that has the change
    already. AGAIN False: without the table for a preset read again (copies made before 2026-12-27 lack it). FREE False:
    without the free block numbers (copies made before 2026-12-21 lack both)."""
    W, out = code.words, []

    def only(prefix, found, want):
        if len(found) != want:
            raise RowsError(f'{prefix}: {len(found)} places, expected {want}')
        return found
    for prefix in EIGHT:
        for i in only(prefix, _eight(W, *code.function(prefix), 16 if done else 8), 1):
            out.append((i, 0x52800200 | W[i] & 31))
    for prefix, which, count in ONE_A_COLUMN + AGAIN * again:
        a, b = code.function(prefix)
        found = [i for i in range(a, b) if _mov(W[i], 0x43) or done and _mov(W[i], 0x41)]
        for k, i in enumerate(only(prefix, found, count)):
            if k in which:
                if done and not _mov(W[i], 0x41):
                    raise RowsError(f'{prefix}: not changed')
                out.append((i, 0x52800820 | W[i] & 31))
    for prefix in FREE_ID if free else ():
        for i in only(prefix, _free_id(W, *code.function(prefix), done), 1):
            out.append((i, 0x52800200 | W[i] & 31))
    # w10 = 16 for the Helix, 8 for the XL, w11 = 8, w8 = 6; csel w19, w11 (the Stomp), w8, hi
    a, b = code.function(ORDINALS)
    i, = only(ORDINALS, [i for i in range(a + 10, b) if W[i] == (0x1a888153 if done else 0x1a888173) and _mov(W[i - 1], 6)
                         and _mov(W[i - 10], 16) and _mov(W[i - 9], 8)], 1)
    out.append((i, 0x1a888153))
    a, b = code.function(ROUTING)
    i, = only(ROUTING, _routing(W, a, b, done), 1)
    if (code.va + 4 * i) >> 12 != (code.va + 4 * i + 36) >> 12:
        raise RowsError(f'{ROUTING}: the routing spans two pages')         # its adrp are relative to their own page
    w = W[i:i + 10]
    # (routing - 1) & 0xf, so 0x11 goes as 1; the one-row name is loaded first, then the table's entry over it up to 3
    new = w if done else [w[0], w[1], 0x12000d08, w[4], w[5], w[8], w[9], w[2], 0x54000048, w[6]]
    return out + [(i + k, x) for k, x in enumerate(new)]


# ---- x86_64 (clang): the same places, as bytes

# cmp $0x210006 (the Stomp), jne: the Stomp's value follows, the jne goes to the other units'
_STOMP_ID = re.compile(rb'\x06\x00\x21\x00')
# seta r8; lea d8(r,r), r: 6 or 8 with d8 6
_SETA_LEA = re.compile(rb'([\x40-\x4f]?)\x0f\x97([\xc0-\xc7])([\x40-\x4f]?)\x8d([\x44\x4c\x54\x5c\x64\x6c\x74\x7c])(.)(.)',
                       re.S)
# lea 8(,r,8), r: 8 or 16, the other units' blocks a DSP (after cmp $0x21000b, setne)
_LEA_8_16 = re.compile(rb'[\x40-\x4f]?\x8d[\x04\x0c\x14\x1c\x24\x2c\x34\x3c][\xc5\xcd\xd5\xdd\xe5\xed\xf5\xfd]\x08\x00\x00\x00')
_MOV_43 = re.compile(rb'[\xb8-\xbf]([\x41\x43])\x00\x00\x00')
# w = routing - 1, over 3 one row, else a table's name; DONE: and $0xf, test $0xc, jne (0x11 goes as 1), no cltq needed
_ROUTE = (rb'\xff\xc8\x83\xf8\x03\x77\x0f\x48\x98', rb'\xff\xc8\x83\xe0\x0f\xa8\x0c\x75\x0d')
_ROUTE_REST = rb'\x48\x8d\x0d.{4}\x4c\x8b\x34\xc1\xeb\x07\x4c\x8d\x35'
_ROUTE_NEW = (b'\x83\xe0\x0f', b'\xa8\x0c', b'\x75\x0d')


def _seta_lea(C, m, disp):
    """Offset of the d8 of the seta/lea match M when the lea adds the seta's register to itself and D8 is DISP."""
    rex1, modrm, rex2, _, sib, d8 = (x[0] if x else 0 for x in m.groups())
    r = (rex1 & 1) << 3 | modrm & 7
    base, index = (rex2 & 1) << 3 | sib & 7, (rex2 >> 1 & 1) << 3 | sib >> 3 & 7
    return m.end() - 1 if sib < 0x40 and base == index == r and d8 == disp else None


def _jne(C, j):
    """(target, end) of a jne at J, else None."""
    if C[j:j + 1] == b'\x75':
        return j + 2 + (C[j + 1] ^ 0x80) - 0x80, j + 2
    if C[j:j + 2] == b'\x0f\x85':
        return j + 6 + struct.unpack_from('<i', C, j + 2)[0], j + 6
    return None


def _blocks86(C, a, b, disp):
    """Offsets of the d8 of the Stomp's lea DISP(r,r) whose other branch is the units' blocks a DSP (0x21000b: 8, else
    16). The same shape whose other branch is a mov $8 counts the places of a row and stays."""
    out = []
    for m in _STOMP_ID.finditer(C, a, b):
        j = _jne(C, m.end())
        if not j or not a <= j[0] < b:
            continue
        s = _SETA_LEA.search(C, j[1], min(j[1] + 24, b))
        at = s and _seta_lea(C, s, disp)
        other = C[j[0]:min(j[0] + 32, b)]
        k = other.find(b'\x0b\x00\x21\x00')
        if at and k >= 0 and _LEA_8_16.search(other, k):
            out.append(at)
    return out


def _ordinal86(C, a, b, disp):
    """Offsets of the d8 of a lea DISP(r,r) after seta whose lea 8(,r,8) follows within 16 bytes (the ordinal table)."""
    return [at for m in _SETA_LEA.finditer(C, a, b) if (at := _seta_lea(C, m, disp)) and _LEA_8_16.search(C, at, at + 16)]


def _sites_x86_64(code, done=False, again=True):
    """[(offset into text, new bytes)] of every x86_64 instruction to change; DONE and AGAIN as in _sites_arm64 (the
    x86_64 code was never patched without the free block numbers)."""
    C, out = code.text, []
    disp, new = (14, b'\x0e') if done else (6, b'\x0e')

    def only(prefix, found, want):
        if len(found) != want:
            raise RowsError(f'{prefix}: {len(found)} places, expected {want} (x86_64)')
        return found
    for prefix in dict.fromkeys(EIGHT + FREE_ID):
        want = (prefix in EIGHT) + (prefix in FREE_ID)
        out += [(at, new) for at in only(prefix, _blocks86(C, *code.function(prefix), disp), want)]
    for prefix, which, count in ONE_A_COLUMN + AGAIN * again:
        a, b = code.function(prefix)
        found = [m for m in _MOV_43.finditer(C, a, b) if m[1] == b'\x43' or done]
        for k, m in enumerate(only(prefix, found, count)):
            if k in which:
                if done and m[1] != b'\x41':
                    raise RowsError(f'{prefix}: not changed (x86_64)')
                out.append((m.start(1), b'\x41'))
    out += [(at, new) for at in only(ORDINALS, _ordinal86(C, *code.function(ORDINALS), disp), 1)]
    a, b = code.function(ROUTING)
    found = [m.start() for m in re.finditer(_ROUTE[done] + _ROUTE_REST, C[a:b], re.S)]
    at, = only(ROUTING, found, 1)
    at += a + 2
    return out + [(at, _ROUTE_NEW[0]), (at + 3, _ROUTE_NEW[1]), (at + 5, _ROUTE_NEW[2])]


def sites(code, done=False, free=True, again=True):
    """[(offset into the code, new bytes)] of every instruction to change in CODE (arm64 or x86_64). DONE: the places
    in a program that has the change already. AGAIN, FREE False: what older copies lack, as in _sites_arm64."""
    if code.cpu == ARM64:
        return [(4 * i, struct.pack('<I', w)) for i, w in _sites_arm64(code, done, free, again)]
    return _sites_x86_64(code, done, again)


# ---- Windows: HX Edit 3.82's HX Edit.exe (PE32, i386, MSVC, no symbols). The same places as on the Mac, found once by
# what each function does (strings, callers, callees, the shapes above) and kept here by address for this one file,
# known by its SHA-256. The function names are those of the Mac's program; Windows has some of them inlined.

WIN = 'win32'
WIN_STOCK = 'f7faac4996164f9039c9ae3ca8d85cd135c5bceae8a511c8921a1244046cab66'   # HX Edit.exe 3.82 as Line 6 ships it
WIN_DONE = 'c99a685d0c077e89726ff0b6bf6c4537d127a7ccc6946f87e3ab08e624fdab40'    # the same after patch()
WIN_BEFORE_AGAIN = '349b1b7bf757b3ea0a9b61ecff2cb25532c58a8ce84403124dfa54a570503972'    # patched without again
# eight and free id: cmp fw, 0x2990000; sbb r, r; and r, -2; add r, 8 is the Stomp's 6 or 8 (the other units' branch:
# 0x21000b ? 8 : 16); the add's 8 becomes 16 (14 before firmware 2.9, as the Mac's lea 14). Address of the add.
_WIN_EIGHT = [
    (0x6f092b, 'WriteHelixCoreSignalFlow_P33'), (0x6e0451, 'HCGridPosFromDspAndGroup'),
    (0x6e129b, 'HCGridPosToDspAndGroup'), (0x6a8f24, 'ReadBypassAndControllerAssignsFromDevice'),
    (0x6df428, 'WriteDeviceZones'), (0x6d4712, 'WriteDeviceSnapshotBlocks_HelixCore'),
    (0x6a437d, 'GetFsCtrlLocationAssign(_HelixCore)'), (0x6a57ec, 'GetFsCtrlLocationAssign(_HelixCore)'),
    (0x898d2d, 'handleDeviceBlockClear'), (0x8f51e8, 'updateFavoriteReferencesForAdd'),
    (0x8f5cb7, 'updateFavoriteReferencesForReplace'), (0x8f74c5, 'updateReturnPathFlags'),
    (0x8f86c6, 'updateSendPathFlags'), (0x88eeb6, 'clearAllParamGroups'), (0x8b3eb0, 'initBlockIDMapForDevicePreset'),
    (0x8c3e8c, 'moveBlock'), (0x8c140d, 'moveAndShiftBlocks_StompTypeFlow'), (0x8bf04b, 'moveAndShiftBlocks'),
    (0x882925, 'addBlock'), (0x8d3d7f, 'removeBlock'), (0x8ca4c3, 'pasteAmpFXBlockInto'),
    (0x8d021f, 'pasteOverAmpFXBlock'), (0x8ebd15, 'shiftBlocksForPasteInsert(_StompTypeFlow)'),
    (0x8ee0c5, 'shiftBlocksForPasteInsert(_StompTypeFlow)'), (0x8d7469, 'restoreBlockStateForUndoRedo'),
    (0x8b781e, 'isTopologyChangeForBlockMove/Remove'), (0x8b7f5e, 'isTopologyChangeForBlockMove/Remove'),
    (0x889196, 'blockAtMoveTargetLocation'), (0x8f6323, 'updateFavoriteReferencesForClear'),
    (0x8f687a, 'updateFavoriteReferencesForMove'), (0x97f806, 'SyncCurrentSnapshotBlocks'), (0x95e3d0, 'ClearParamGroup'),
    (0x99fdb6, 'validateCursorForTopology'), (0x992a05, 'CalculateDSPLoad(int, HELIX_DSP_LOAD&)'),
    (0x995c69, 'pasteHostClipboardParameters'), (0x97e3a6, 'SetDspState'), (0x9807f9, 'SyncIrUuids'),
    (0x668938, 'syncAllObjsToEdLib'),                                   # DebugIrs, never called, is not on Windows
    (0x8cae62, 'pasteAmpFXBlockInto (free id)'), (0x8a9f16, 'handleDeviceModelLoad (free id)'),
    (0x8b703f, 'initBlockOrdinalTableForPreset (ordinal)'),
]
# flow: the tests for 0x210005, 0x210006, 0x21000b (one block a column). In a chain of cmp the Stomp's 0x210006 becomes
# 0x21ff06, no unit (address of the cmp); the helper at 0x665e70 is called by the Mac's patched places only (11 calls:
# OnDrop, diffWith with generateMoveForAmpFxObject, moveObjTo and isEmptySlotForMove inlined, moveObjTo,
# syncAllObjsToEdLib, generateDropZonesForAmpFx, generateDropZonesForRemoteObj), the one at 0x87b7d0 by others too:
# the patched calls go to a function of our own in padding (_WIN_CAVE, the same without 0x210006).
_WIN_CHAIN = [(0x665e79, 'the helper of 11 places'), (0x66456f, 'diffWith (isEmptySlotForMove)'),
              (0x665e00, 'insertRemoteObjAt'), (0x8c455a, 'moveBlock'), (0x893524, 'findEmptyLocationOnPath'),
              (0x889691, 'blockAtMoveTargetLocation'),
              (0x8b6fca, 'initBlockOrdinalTableForPreset (again)')]   # cmp ebx at 0x8b6fc9, a byte longer than cmp eax
_WIN_HELPER = 0x87b7d0
_WIN_CALL = [(0x8c75b1, 'moveBlock'), (0x8c7658, 'moveBlock'), (0x88168f, 'addBlock')]   # stay: moveBlock's Split and
#                                                                     Merge after the move (0x8c4dc6, 0x8c6687) and the rest
_WIN_CAVE = 0x450fd0                       # 58 bytes of int3 after a ret, up to 0x451000; no relocation, no jump there
# routing (ReadHelixCoreSignalFlow_P33): mov eax, [eax]; cmp eax, 4; ja one row; jmp [table + 4 * eax] becomes a jmp to
# _WIN_ROUTE: (routing - 1) & 0xf over 3 is one row, else the table's entry routing - 1 + 1, so 0x11 goes as 1
_WIN_ROUTING, _WIN_ONE_ROW, _WIN_TABLE_JMP, _WIN_ROUTE = 0x6e47b6, 0x6e47de, 0x6e47bb, 0x450fe8


def _rel(at, size, to):
    return struct.pack('<i', to - (at + size))


def _win_sites():
    """[(address, old bytes, new bytes, what)] of the change in HX Edit.exe 3.82."""
    out = [(a + 2, b'\x08', b'\x10', 'eight ' + f) for a, f in _WIN_EIGHT]
    out += [(a + 2, b'\x00', b'\xff', 'flow ' + f) for a, f in _WIN_CHAIN]
    out += [(a + 1, _rel(a, 5, _WIN_HELPER), _rel(a, 5, _WIN_CAVE), 'flow call ' + f) for a, f in _WIN_CALL]
    # cdecl as the helper: mov eax, [esp + 4]; cmp eax, 0x210005; je; cmp eax, 0x21000b; sete al; ret
    cave = b'\x8b\x44\x24\x04\x3d\x05\x00\x21\x00\x74\x05\x3d\x0b\x00\x21\x00\x0f\x94\xc0\xc3'
    # dec eax; and eax, 0xf; cmp eax, 3; ja one row; inc eax; jmp table
    r = _WIN_ROUTE
    route = (b'\x48\x83\xe0\x0f\x83\xf8\x03\x0f\x87' + _rel(r + 7, 6, _WIN_ONE_ROW) + b'\x40\xe9'
             + _rel(r + 14, 5, _WIN_TABLE_JMP))
    out += [(_WIN_CAVE, b'\xcc' * len(cave), cave, 'flow: the helper without 0x210006'),
            (_WIN_ROUTE, b'\xcc' * len(route), route, 'routing: 0x11 as 1'),
            (_WIN_ROUTING, b'\x83\xf8\x04\x77\x23', b'\xe9' + _rel(_WIN_ROUTING, 5, _WIN_ROUTE), 'routing')]
    return out


def _pe(data):
    """(image base, [(va, size, file offset)] of the sections, offset of the PE header) of a PE32 program, else None."""
    try:
        if data[:2] != b'MZ':
            return None
        pe = struct.unpack_from('<I', data, 0x3c)[0]
        if data[pe:pe + 4] != b'PE\0\0' or struct.unpack_from('<H', data, pe + 24)[0] != 0x10b:
            return None
        n, size = struct.unpack_from('<H', data, pe + 6)[0], struct.unpack_from('<H', data, pe + 20)[0]
        base = struct.unpack_from('<I', data, pe + 52)[0]
        secs = [struct.unpack_from('<III', data, pe + 24 + size + 40 * i + 12)[:1] + struct.unpack_from(
            '<II', data, pe + 24 + size + 40 * i + 16)[::-1] for i in range(n)]
        return base, [(base + va, raw, off) for va, off, raw in secs], pe
    except struct.error:
        return None


def _pe_checksum(data, at):
    """The PE checksum of DATA, whose own field is at AT."""
    b = bytes(data[:at]) + b'\0\0\0\0' + bytes(data[at + 4:])
    s = sum(memoryview(b + b'\0' * (len(b) & 1)).cast('H'))
    while s >> 16:
        s = (s & 0xffff) + (s >> 16)
    return s + len(data)


def unsigned(data):
    """The PE32 program DATA without its signature, if it has one, and with its checksum set."""
    out, pe = bytearray(data), _pe(data)[2]
    sec = pe + 24 + 96 + 8 * 4                                       # the certificate table (offset, size)
    cert, size = struct.unpack_from('<II', out, sec)
    if cert:
        if cert + size != len(out):
            raise RowsError('the signature is not at the end of the file')
        del out[cert:]
        struct.pack_into('<II', out, sec, 0, 0)
    struct.pack_into('<I', out, pe + 24 + 64, _pe_checksum(out, pe + 24 + 64))
    return out


def _win_patch(data):
    """HX Edit.exe 3.82 DATA with both rows: the places changed, Line 6's signature (broken by the change) taken off, the
    checksum set. RowsError for any other file."""
    h = hashlib.sha256(data).hexdigest()
    if h != WIN_STOCK:
        raise RowsError('has the change already' if h == WIN_DONE else
                        'not HX Edit.exe 3.82 as Line 6 ships it (its SHA-256 differs)')
    base, secs, _ = _pe(data)
    out = bytearray(data)
    for va, old, new, what in _win_sites():
        at = next(off + va - s for s, size, off in secs if s <= va < s + size)
        if out[at:at + len(old)] != old:
            raise RowsError(f'{what}: not the bytes expected at 0x{va:x}')
        out[at:at + len(new)] = new
    return bytes(unsigned(out))


def _win_state(data):
    """True (has the change), False (HX Edit.exe 3.82 as shipped) or why neither."""
    h = hashlib.sha256(data).hexdigest()
    if h == WIN_STOCK:
        return False
    if h == WIN_DONE:
        return True
    if h == WIN_BEFORE_AGAIN:
        return AGAIN_WHY
    return 'not HX Edit.exe 3.82, as Line 6 ships it or with this change (its SHA-256 differs)'


def _codes(data):
    """{name: Code or why there is none} for each arm64 and x86_64 code of the program DATA."""
    out = {}
    for cpu in arches(data):
        if cpu in ARCH:
            try:
                out[ARCH[cpu]] = Code(data, cpu)
            except RowsError as e:
                out[ARCH[cpu]] = str(e)
    if not out:
        raise RowsError('the program has no arm64 or x86_64 code' if data[:4] in (b'\xca\xfe\xba\xbe', b'\xcf\xfa\xed\xfe')
                        else 'the program does not read as a Mach-O or PE32 file')
    return out


def patch(data):
    """The program DATA with both rows in every code it has whose places are all found, how many instructions that
    changed, and {arch: None (changed) or why that code stays as it is}. RowsError when no code is changed.
    HX Edit.exe (Windows): its one code, 'win32', changed or refused as a whole."""
    if _pe(data):
        return _win_patch(data), sum(old != b'\xcc' * len(old) for _, old, _, _ in _win_sites()), {WIN: None}
    out, n, why = bytearray(data), 0, {}
    for name, code in _codes(data).items():
        try:
            if isinstance(code, str):
                raise RowsError(code)
            changes = sites(code)
        except RowsError as e:
            why[name] = str(e)
            continue
        why[name] = None
        for at, new in changes:
            at += code.off
            n += data[at:at + len(new)] != new
            out[at:at + len(new)] = new
    if all(why.values()):
        raise RowsError('; '.join(f'{a}: {w}' for a, w in why.items()))
    return bytes(out), n, why


AGAIN_WHY = ('patched before 2026-12-27: after a turn of Rows, or when the Split or the Merge changes at the unit, only '
             'the bottom row\'s block of a column shows: make a new copy')


def _state(code):
    try:
        sites(code)
        return False
    except RowsError as e:
        try:
            sites(code, done=True)
            return True
        except RowsError:
            pass
        try:
            sites(code, done=True, again=False)
            return AGAIN_WHY
        except RowsError:
            pass
        if code.cpu != ARM64:
            return str(e)
        try:
            sites(code, done=True, free=False, again=False)
        except RowsError:
            return str(e)
        return ('patched before every new block in an empty place found a free number (paste and a model set at the '
                'unit, 2026-12-21): make a new copy')


def has_both(data):
    """{arch: True (has the change), False (HX Edit as it is) or why neither} for each arm64 and x86_64 code of the
    program DATA ({'win32': ...} for HX Edit.exe). RowsError for a program without either."""
    if _pe(data):
        return {WIN: _win_state(data)}
    return {name: code if isinstance(code, str) else _state(code) for name, code in _codes(data).items()}
