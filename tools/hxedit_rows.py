"""Both block rows of the HX Stomp in HX Edit's program, for builds with More Blocks (hxedit_patch.py calls this).

HX Edit 3.82 reads a Stomp preset's 16 cells but takes 8 as the Stomp's blocks a DSP and allows one block a column. This
changes instructions in the program's arm64 code, in place (no bytes added), found by the function's symbol and the
instructions around them, not by address. All are found, as often as expected, or nothing is changed:

  eight    the Stomp's blocks a DSP (mov #8 next to mov #6, which older firmware has, and a csel hi; the other units' branch
           has 16 or 8): 16, as on the Helix
  flow     the test for units with one block a column (device id - 0x210005 in the bit mask 0x43) without the Stomp (0x41)
           where blocks are added, moved and shown. It stays where the Split and the Merge follow a move, at the cursor, in
           the context menu, and wherever a preset is read or written: those know the Stomp's layout by it
  free id  where a new block gets its number (block0 ...), the Stomp's 8 kept in a register for the loop: 16, so a
           block pasted into an empty place, or a model the unit sets in an empty place while HX Edit is open, finds a
           free number while 8 or more blocks are in the preset
  ordinal  the block ordinal table counts to 16 for the Stomp
  routing  a serial preset (routing 0x11, which HX Edit takes for one row) is read as one with a Split and a Merge. The
           unit's More Blocks puts the flag back when HX Edit writes the preset

The x86_64 code (Intel Macs, Rosetta) stays as it is and shows row A, as stock does.
"""
import bisect
import struct

ARM64 = 0x0100000c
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


class Code:
    """The arm64 code of a Mach-O program (thin or universal): its instructions and its functions by symbol."""

    def __init__(self, data):
        self.data, self.base = data, 0
        try:
            self._load()
        except (struct.error, IndexError) as e:
            raise RowsError(f'the program does not read as a Mach-O file ({e})')

    def _load(self):
        d = self.data
        if d[:4] == b'\xca\xfe\xba\xbe':
            for i in range(struct.unpack_from('>I', d, 4)[0]):
                cpu, _, off, _, _ = struct.unpack_from('>5I', d, 8 + 20 * i)
                if cpu == ARM64:
                    self.base = off
                    break
            else:
                raise RowsError('the program has no arm64 code')
        b = self.base
        magic, cpu = struct.unpack_from('<II', d, b)
        if magic != 0xfeedfacf or cpu != ARM64:
            raise RowsError('the program has no arm64 code')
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
        self.words = list(struct.unpack_from(f'<{size // 4}I', d, self.off))
        symoff, count, stroff, _ = symtab
        self.names = {}
        for n, kind, _, _, value in struct.iter_unpack('<IBBHQ', d[b + symoff:b + symoff + 16 * count]):
            if kind & 0xee == 0x0e and self.va <= value < self.va + size:       # defined in a section, no debug entry
                at = b + stroff + n
                self.names[bytes(d[at:d.index(b'\0', at)]).decode('utf-8', 'replace')] = (value - self.va) // 4
        self.starts = sorted(set(self.names.values()))

    def function(self, prefix):
        """(first, end) of the one function whose symbol starts with PREFIX, as indices into words."""
        at = {i for n, i in self.names.items() if n.startswith(prefix) and '.cold.' not in n}
        if len(at) != 1:
            raise RowsError(f'{prefix}: {len(at)} functions')
        i = at.pop()
        k = bisect.bisect_right(self.starts, i)
        return i, self.starts[k] if k < len(self.starts) else len(self.words)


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


def sites(code, done=False, free=True):
    """[(index, new word)] of every instruction to change. DONE: the places in a program that has the change already.
    FREE False: without the free block numbers (copies made before 2026-12-21 have the rest only)."""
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


def patch(data):
    """The program DATA with both rows, and how many instructions that changed. RowsError when a place is missing."""
    code = Code(data)
    out, n = bytearray(data), 0
    for i, new in sites(code):
        n += code.words[i] != new
        struct.pack_into('<I', out, code.off + 4 * i, new)
    return bytes(out), n


def has_both(data):
    """Does the program DATA have the change? False for HX Edit as it is; RowsError for any other."""
    code = Code(data)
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
            sites(code, done=True, free=False)
        except RowsError:
            raise e from None
        raise RowsError('patched before every new block in an empty place found a free number (paste and a model '
                        'set at the unit, 2026-12-21): make a new copy') from None
