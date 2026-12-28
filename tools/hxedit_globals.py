"""The instruments' names through HX Edit's Restore From Backup, for builds with Instrument Level (hxedit_patch.py calls this).

The unit keeps the names as integers in the records 33..44 of its global settings (src/m4/inst_names.s), Variax settings the
HX Stomp has no use for. HX Edit writes them into a backup as they are, but a restore sends each setting in the type HX Edit's
table of the global settings has for it: 33 and 38 as on/off, 35 and 36 as a float, so the names are lost
(docs/research/features/inst-level.md). This makes those four integers in the table, in place, as the eight others are.

The table is constant data in the program, one row per setting: the pointer to its name, its ID, its type (0 integer, 1 float,
2 on/off) and its default, 32 bytes a row in the Mac's codes and 24 in HX Edit.exe. HX Edit has one per layout of the settings;
the one with the string levels (105..116) is that of firmware 3.x. It is found by its rows, not by address: in each code there is
exactly one, or that code is not changed. The names of settings, their IDs and their defaults stay as they are.
"""
import re
import struct

import hxedit_rows
from hxedit_rows import ARCH, WIN, RowsError

FIRST, LEVELS = 33, 105                         # the names' first record, and VariaxGlobalStringLevel1
INT, FLOAT, SWITCH = 0, 1, 2
STOCK = (SWITCH, INT, FLOAT, FLOAT, INT, SWITCH) + (INT,) * 6       # records 33..44
_MINUS_01 = struct.pack('<f', -0.1)


def _slices(data):
    """{arch: (start, end, bytes of a pointer)} of the codes in the program DATA."""
    if hxedit_rows._pe(data):
        return {WIN: (0, len(data), 4)}
    if data[:4] == b'\xca\xfe\xba\xbe':
        out = {}
        for i in range(struct.unpack_from('>I', data, 4)[0]):
            cpu, _, at, size = struct.unpack_from('>IIII', data, 8 + 20 * i)
            if cpu in ARCH:
                out[ARCH[cpu]] = (at, at + size, 8)
    else:
        out = {ARCH[c]: (0, len(data), 8) for c in hxedit_rows.arches(data) if c in ARCH}
    if not out:
        raise RowsError('the program does not read as a Mach-O or PE32 file')
    return out


def _table(data, start, end, ptr):
    """(offset of record 33's ID, bytes a row, whether the names' types are changed) of the table in DATA[start:end]."""
    row = ptr + 20 + (ptr == 8) * 4
    found = []
    for done in (False, True):
        shape = b''
        for i, stock in enumerate(STOCK):
            t = INT if done else stock
            default = {SWITCH: b'\0' * 8 + (b'\1' if i == 0 else b'\0') + b'\0' * 3, FLOAT: _MINUS_01 + b'\0' * 8,
                       INT: b'\0' * 12}[stock]
            shape += re.escape(struct.pack('<II', FIRST + i, t) + default) + b'.{%d}' % (row - 20)       # up to the next ID
        for m in re.compile(shape, re.S).finditer(data, start, end):
            level = m.start() + (LEVELS - FIRST) * row
            if data[level:level + 12] == struct.pack('<IIf', LEVELS, FLOAT, 1.0):
                found.append((m.start(), row, done))
    if len(found) != 1:
        raise RowsError(f'{len(found)} tables of the global settings, not one')
    return found[0]


def _tables(data):
    """{arch: _table's answer, or why there is none}."""
    out = {}
    for arch, (start, end, ptr) in _slices(data).items():
        try:
            out[arch] = _table(data, start, end, ptr)
        except RowsError as e:
            out[arch] = str(e)
    return out


def state(data):
    """{arch: True (the names' records are integers), False (HX Edit as it is) or why neither}. RowsError for no program."""
    return {a: t if isinstance(t, str) else t[2] for a, t in _tables(data).items()}


def patch(data, undo=False):
    """The program DATA with the names' records as integers (UNDO: in HX Edit's types again) and {arch: None or why that code
    stays as it is}. HX Edit.exe also loses Line 6's signature, which the change breaks (undo can't bring it back)."""
    out, why = bytearray(data), {}
    for arch, t in _tables(data).items():
        why[arch] = t if isinstance(t, str) else None
        if why[arch] is None:
            at, row, _ = t
            for i, stock in enumerate(STOCK):
                struct.pack_into('<I', out, at + i * row + 4, stock if undo else INT)
    if WIN in why and why[WIN] is None:
        out = hxedit_rows.unsigned(out)
    return bytes(out), why
