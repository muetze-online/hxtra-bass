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
  routing  a serial preset (routing 0x11, which HX Edit takes for one row) is read as one with a Split and a Merge. The
           unit's More Blocks puts the flag back when HX Edit writes the preset

On x86_64 eight's lea becomes lea 14(r,r): 16 for the firmware More Blocks needs, 14 for one before 2.9 (arm64 keeps 6
there); a copy is made only for an image with More Blocks. HX Edit for Windows is not changed.
"""
import bisect
import re
import struct

ARM64, X86_64 = 0x0100000c, 0x01000007
ARCH = {ARM64: 'arm64', X86_64: 'x86_64'}
WHERE = {'arm64': 'Apple silicon', 'x86_64': 'Intel Mac, Rosetta'}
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
ROUTING = _m(PRESET, 'ReadHelixCoreSignalFlow_P33')


class RowsError(Exception):
    """This program is not one whose rows can be patched; nothing was changed."""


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


def _sites_arm64(code, done=False, free=True):
    """[(index, new word)] of every arm64 instruction to change. DONE: the places in a program that has the change
    already. FREE False: without the free block numbers (copies made before 2026-12-21 have the rest only)."""
    W, out = code.words, []

    def only(prefix, found, want):
        if len(found) != want:
            raise RowsError(f'{prefix}: {len(found)} places, expected {want}')
        return found
    for prefix in EIGHT:
        for i in only(prefix, _eight(W, *code.function(prefix), 16 if done else 8), 1):
            out.append((i, 0x52800200 | W[i] & 31))
    for prefix, which, count in ONE_A_COLUMN:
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


def _sites_x86_64(code, done=False, free=True):
    """[(offset into text, new bytes)] of every x86_64 instruction to change; DONE as in _sites_arm64 (FREE: all of
    them, the x86_64 code was never patched without the free block numbers)."""
    C, out = code.text, []
    disp, new = (14, b'\x0e') if done else (6, b'\x0e')

    def only(prefix, found, want):
        if len(found) != want:
            raise RowsError(f'{prefix}: {len(found)} places, expected {want} (x86_64)')
        return found
    for prefix in dict.fromkeys(EIGHT + FREE_ID):
        want = (prefix in EIGHT) + (prefix in FREE_ID)
        out += [(at, new) for at in only(prefix, _blocks86(C, *code.function(prefix), disp), want)]
    for prefix, which, count in ONE_A_COLUMN:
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


def sites(code, done=False, free=True):
    """[(offset into the code, new bytes)] of every instruction to change in CODE (arm64 or x86_64). DONE: the places
    in a program that has the change already. FREE False: arm64 without the free block numbers (copies made before
    2026-12-21 have the rest only)."""
    if code.cpu == ARM64:
        return [(4 * i, struct.pack('<I', w)) for i, w in _sites_arm64(code, done, free)]
    return _sites_x86_64(code, done, free)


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
                        else 'the program does not read as a Mach-O file')
    return out


def patch(data):
    """The program DATA with both rows in every code it has whose places are all found, how many instructions that
    changed, and {arch: None (changed) or why that code stays as it is}. RowsError when no code is changed."""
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
        if code.cpu != ARM64:
            return str(e)
        try:
            sites(code, done=True, free=False)
        except RowsError:
            return str(e)
        return ('patched before every new block in an empty place found a free number (paste and a model set at the '
                'unit, 2026-12-21): make a new copy')


def has_both(data):
    """{arch: True (has the change), False (HX Edit as it is) or why neither} for each arm64 and x86_64 code of the
    program DATA. RowsError for a program without either."""
    return {name: code if isinstance(code, str) else _state(code) for name, code in _codes(data).items()}
