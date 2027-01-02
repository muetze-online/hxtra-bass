#!/usr/bin/env python3
"""The unit's Global Settings in a patched HX Edit (hxedit_patch.py calls this): a window "Global Settings" with the pages, names
and values the unit's own menu shows, HXtra's included, and a backup of all of them that leaves nothing out.

HX Edit has the commands for it (editor service 0x19, one setting; 0x55 and 0x56, all of them) but no window. So the copy gets one:
src/hxedit/settings_window.m, a small library built with the Mac's own compiler while patching (build), loaded by a load command in
HX Edit's program (add_load); the setup page, which has no compiler, brings the library built for it (.github/workflows/pages.yml), and hxtra_settings.json in HX Edit's resources, which names the settings (catalog).

The catalog comes from the image alone. Its menu functions run in an emulator (m4run.py) and say which setting sits on which page,
its label, its range, its default and the text of each value; for HXtra's virtual settings also which bits of which record hold a
value (_fields finds them by trying). So this file holds no names of settings, and a copy shows what its image has.

Mac only: a Windows copy gets no window. Without the compiler, on the page without the library, the copy is made without it, and
hxedit_patch says so.

    python3 tools/hxedit_settings.py IMAGE.hxf             the catalog as text
    python3 tools/hxedit_settings.py IMAGE.hxf --json      as the copy gets it
"""
import argparse
import dataclasses
import json
import os
import re
import shutil
import struct
import subprocess
import sys

import m4run
import setting_ids
import usb_commands

_HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(_HERE, '..', 'src', 'hxedit', 'settings_window.m')
CATALOG, LIBRARY = 'hxtra_settings.json', 'libhxtrasettings.dylib'
READY = os.path.join(_HERE, '..', LIBRARY)     # the library built before, for the setup page (web/firmware-worker.js puts it there)
LOAD = '@executable_path/' + LIBRARY            # beside the program, as HX Edit's own libusb is
MIN_MACOS = '10.15'                             # HX Edit 3.82's own LSMinimumSystemVersion

PROGRAMS = {'7B2A8E23-E299-3CF0-85FF-D9FF4ED62D65': 'HX Edit 3.82, arm64',      # the UUIDs its linker gave the program's codes. The window
            'CD8026F0-968A-3C70-9EED-56F60C5B90F7': 'HX Edit 3.82, x86_64'}     # reaches into HX Edit's objects at offsets found in these

EMPTY = 0x17e                                   # a menu slot without a setting
BOOL, INT, FLOAT = 1, 2, 3                      # a record's types
TYPES = {BOOL: 'bool', INT: 'int', FLOAT: 'float'}
MOST = 1100                                     # choices one int setting may have at most
INST_LEVEL, THIS_PRESET = 0xf8, 0xe2            # HXtra's Instr. Level of instrument 1, and the row that shows the preset's own


# The names of the seven instruments: src/m4/inst_names_usb.inc's command in an image's Entry 0, from nu_number's loop on to the head of its
# reply, with the addresses its file uses between (the HX Stomp's has more of them). An image before it has names only the unit's own editor changes
NAMES_CODE = re.compile(re.escape(bytes.fromhex('14f8012b090241ea106142ea0020013bf6d17047')) + rb'.{4,200}\0\xda\0\x38\0{60}', re.S)
INSTRUMENTS = 7
NAME_CHARACTERS = ' ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_+=!@#$&()?:\'",./'   # the units' name editor's


class SettingsError(Exception):
    pass


class UnknownCode(SettingsError):
    """The emulator cannot run the image's code. Never taken for "the unit has no text": a catalog would then lack texts unnoticed."""


# ---------------------------------------------------------------- what the image's menu says

@dataclasses.dataclass(frozen=True)
class Layout:
    """Where a unit's Entry 0 (3.80) keeps its Global Settings menu."""
    device: str
    device_id: int          # as HX Edit has it
    base: int               # of a code segment only this unit's Entry 0 has
    lookup: int             # (view, slot) -> ID; the view's category at +10, its page at +11
    slots: int              # a page's
    label: int              # (ID, dst, length) -> its lines; 'second\nfirst' with label_up
    limits: int             # (record): fills in the type, min, max and default of the ID in it, for a store of 40-byte records
    limits_of: int          # (ID, record) -> its limits; for HXtra's virtual IDs
    get: int                # (ID, out)
    text: int               # (ID, value, dst, length) -> below 0 for none
    text_len: int
    io_keys: int            # s32[15], the parameter each of the I/O settings 0x96..0xa4 sets
    params: int             # the entry that holds the parameters' records
    store: int              # the main store's records
    containers: tuple       # the records that hold virtual settings
    counts: int             # a literal: -> u32 pages by category
    titles: int             # a literal: -> the categories' names; or code that loads the title, with title_at
    last: int               # the last category: the byte at this address, or below 0x100 the stock's
    stubs: tuple            # locks
    title_at: int = 0       # where that code has the title in r0
    label_up: bool = True
    floats: bool = True     # a record of virtual settings is a float until HXtra stores in it (an int below 2^25 from then on)
    skip: tuple = ()        # settings that belong to the preset, not to the unit
    tags: int = 0           # a literal: -> u32 tags of the texts of a parameter's numbers, the number 0's at [9]; 0 where the menu has every text itself
    extra: tuple = ()       # (container, first bit, name, the virtual ID it is like): fields without an ID
    spare: tuple = ()       # stock IDs that hold settings of HXtra's (patch_floor_menu.SPARE): marked like the virtual ones


def _stomp(menu, name, device_id, io_keys):
    """patch_menu's layout of an HX Stomp or an HX Stomp XL as a Layout."""
    hooks, va = menu.virtual_hooks, menu.virtual_addresses
    levels = tuple((cid, first, f'Inst {name[-1]} Level', INST_LEVEL) for cid, first, _, name, _ in getattr(setting_ids, 'FIELDS', ())
                   if name.startswith('inst_level.level '))
    return Layout(name, device_id, menu.base, menu.sites['lookup'][0] - 2, 3, hooks['label'][0], menu.limits_low - 0xe8, hooks['limits'][0], menu.get,
                  menu.text_fn, 8, io_keys, 3, va['RECORDS'], tuple(range(105, 117)), menu.arrays['pages'][1][0],
                  menu.arrays['names'][1][0], menu.nav_cmp, (va['MUTEX_LOCK'], va['MUTEX_UNLOCK'], 0x100034bc),
                  skip=(THIS_PRESET,), extra=levels)


def layouts():
    """{name: Layout} of the units this knows."""
    import patch_menu
    return {'stomp': _stomp(patch_menu.STOMP_MENU, 'HX Stomp', 0x210006, 0x28e3ec68),
            'xl': _stomp(patch_menu.XL_MENU, 'HX Stomp XL', 0x21000b, 0x28e453d0), 'floor': FLOOR}


FLOOR = Layout('Helix Floor', 0x210001, 0x10088a30, lookup=0x280c2cd8, slots=6, label=0x28094020, limits=0x2814ea2c, limits_of=0x28150be8, get=0x28150828,
               text=0x280941c0, text_len=33, io_keys=0x28151790, params=4, store=0x284e80ac, containers=(57, 61, 62, 130), counts=0x280c301c,
               titles=0x280c2f54, last=5, stubs=(0x2808ee38, 0x2808ee44, 0x10089148, 0x10089168, 0x2809305c), title_at=0x280cd274,
               label_up=False, floats=False, skip=(124,), tags=0x28123074,
               spare=(*range(58, 61), 63, 74, *range(118, 126), *range(129, 133)))


class Unit:
    """The settings functions of an image's Entry 0, run in m4run."""
    RAM, STACK = 0x30000000, 0x30080000

    def __init__(self, entry0, layout):
        self.layout = layout
        self.core = core = m4run.Core([(0x10000000, 0x100000), (0x20000000, 0x100000), (0x28000000, 0x2000000), (self.RAM, 0x100000)])
        count, = struct.unpack_from('<I', entry0, 16)
        at = 0x34
        for _ in range(count):
            size, base, following = struct.unpack_from('<3I', entry0, at)
            core.load(base, bytes(entry0[at + 12:at + 12 + size]))
            at = following
        for fn in layout.stubs:
            core.load(fn & ~1, bytes.fromhex('00207047'))               # movs r0, #0; bx lr
        self.read, self.write = core.read, core.write

    def word(self, at):
        return struct.unpack('<I', self.read(at, 4))[0]

    def string(self, at, size=64):
        return self.read(at, size).split(b'\0')[0].decode('latin-1')

    def run(self, at, stop, *args):
        r = self.core.r
        for n, value in enumerate(args):
            r[n] = value & 0xffffffff
        r[m4run.SP], r[m4run.LR] = self.STACK, self.RAM | 1
        try:
            back = self.core.run(at, stop)
        except m4run.Unknown as e:
            raise UnknownCode(f'the image\'s code at {at:#x} has an instruction that tools/m4run.py does not know: {e}') from e
        except m4run.Fault as e:
            raise SettingsError(f'the image\'s code at {at:#x} does not run here ({e})') from e
        if not back:
            raise SettingsError(f'the image\'s code at {at:#x} does not come back')
        return r[0]

    def call(self, fn, *args):
        r0 = self.run(fn, self.RAM, *args)
        return r0 - (1 << 32) if r0 >> 31 else r0

    # the menu
    def slot(self, category, page, slot):
        view = self.RAM + 0x100
        self.write(view, bytes(10) + bytes((category, page)) + bytes(20))
        return self.call(self.layout.lookup, view, slot) & 0xffff

    def label(self, sid):
        at = self.RAM + 0x200
        self.write(at, bytes(64))
        if self.call(self.layout.label, sid, at, 0x21) < 0:
            return ''
        return self.string(at)

    def limits(self, sid):
        """(type, min, max, default) of a setting that is not an I/O one."""
        at = self.RAM + 0x300
        self.write(at, struct.pack('<2I', 0, sid) + bytes(56))
        if self.virtual(sid):
            bad = self.call(self.layout.limits_of, sid, at)
        else:
            bad = self.call(self.layout.limits, at)
        kind = self.read(at + 0x10, 1)[0]
        if bad < 0 or kind not in TYPES:
            raise SettingsError(f'no limits for setting {sid}')
        return (kind, *(self.number(kind, self.word(at + off)) for off in (0x14, 0x1c, 0x24)))

    def virtual(self, sid):
        return 0xcc <= sid < (0x100 if self.layout.floats else 0xfa)

    @staticmethod
    def number(kind, word):
        return struct.unpack('<f' if kind == FLOAT else '<i', struct.pack('<I', word))[0]

    @staticmethod
    def bits(kind, value):
        return struct.unpack('<I', struct.pack('<f', value))[0] if kind == FLOAT else value & 0xffffffff

    def text(self, sid, kind, value):
        """The menu's text for a value, or None: no text, or one the unit takes from tables it builds at its start."""
        val, at = self.RAM + 0x400, self.RAM + 0x500
        self.write(val, struct.pack('<2I', kind, self.bits(kind, value)))
        self.write(at, bytes(64))
        try:
            if self.call(self.layout.text, sid, val, at, self.layout.text_len) < 0:
                return None
        except UnknownCode:
            raise
        except SettingsError:
            return None
        return self.string(at).strip() or None

    def get(self, sid):
        at = self.RAM + 0x600
        self.write(at, bytes(8))
        if self.call(self.layout.get, sid, at) < 0:
            raise SettingsError(f'the image does not know setting {sid}')
        return struct.unpack('<i', self.read(at + 4, 4))[0]

    def record(self, cid, value=None):
        """Set (VALUE) or read the int in the main store's record CID."""
        at = self.layout.store + 40 * cid + 8
        if value is None:
            return self.word(at + 4)
        self.write(at, struct.pack('<2I', INT, value & 0xffffffff))


KIND, LOWEST = 0x1e, 0x3d                       # tags of a parameter's texts: what it is (UNITS, or a list), and the text at its minimum
UNITS = {'hz': 'Hz', 'db': 'dB'}


def _io_texts(unit, params, at):
    """{tag: text} that the parameter record AT in PARAMS has: {tag, 7, string} each. The unit takes them from there by way of an
    object it makes at its start, which is why its own function gives none here."""
    from features.real_names import strings
    count, first = struct.unpack_from('<2I', params, at)
    if not unit.layout.tags or first + 12 * count > len(params):
        return {}
    names = strings(params)
    return {tag: names[n] for tag, kind, n in struct.iter_unpack('<3I', params[first:first + 12 * count]) if kind == 7 and n < len(names)}


def _io_limits(unit, params):
    """{ID: (type, min, max, default, where its record is)} of the I/O settings that set a parameter, from its 32-byte record in the
    entry PARAMS: {display count and offset, name, type, handle, min, max, default}. A name can have an older record too; the last one is the unit's."""
    out = {}
    for i, key in enumerate(struct.unpack('<15i', unit.read(unit.layout.io_keys, 60))):
        if key < 0:
            continue
        for m in re.finditer(re.escape(struct.pack('<I', key)), params):
            at = m.start() - 8
            if at < 0 or at % 4 or at + 32 > len(params):
                continue
            count, _, _, kind, handle, low, high, default = struct.unpack_from('<8I', params, at)
            if count <= 16 and kind in TYPES and handle < 0x200:
                low, high, default = (unit.number(kind, w) for w in (low, high, default))
                high = 1 if kind == BOOL else high
                if low < high and low <= default <= high and abs(low) < 1e4 and abs(high) < 1e4:
                    out[0x96 + i] = kind, low, high, default, at
    return out


def _name(label, up):
    """'Level\\nInput' -> 'Input Level' with UP: such a menu draws a label's second line above its first."""
    parts = [re.sub(r'\s+', ' ', p).strip() for p in (reversed(label.split('\n')) if up else label.split('\n'))]
    first, rest = parts[0], ' '.join(parts[1:])
    return (first + ('' if first.endswith('/') else ' ') + rest).strip()


def _fields(unit, sids):
    """{virtual ID: (container, first bit, bits, [the value each stored number reads as])}, found by changing the containers' bits."""
    containers, out = unit.layout.containers, {}

    def rest(cid=None, value=0):
        for c in containers:
            unit.record(c, value if c == cid else 0)

    def changes(sid, cid, base):
        rest(cid, base)
        was, bits = unit.get(sid), []
        for bit in range(32):
            unit.record(cid, base ^ 1 << bit)
            if unit.get(sid) != was:
                bits.append(bit)
        return was, bits

    for sid in sids:
        _, _, _, default = unit.limits(sid)
        for cid in containers:
            was, bits = changes(sid, cid, 0)
            if not bits:
                continue
            # A stored number out of range reads as the default, so a bit may show only while another value is stored
            for bit in list(bits):
                unit.record(cid, 1 << bit)
                if unit.get(sid) != default:
                    bits = sorted(set(bits) | set(changes(sid, cid, 1 << bit)[1]))
            first, width = bits[0], bits[-1] - bits[0] + 1
            if width > 8:
                raise SettingsError(f'virtual setting {sid:#x} is spread over {width} bits')
            values = []
            for raw in range(1 << width):
                rest(cid, raw << first)
                values.append(unit.get(sid))
            out[sid] = cid, first, width, values
            break
        else:
            raise SettingsError(f'no record holds virtual setting {sid:#x}')
    rest()
    return out


def _titles(unit, category, page):
    """(a category's title, whether it is the page's own)."""
    lay = unit.layout
    if not lay.title_at:
        return unit.string(unit.word(unit.word(lay.titles) + 4 * category)), False
    view = unit.RAM + 0x100
    unit.write(view, bytes(10) + bytes((category, page)) + bytes(20))
    unit.core.r[6] = view
    return unit.string(unit.run(lay.titles, lay.title_at, 0, 0, category)), True


def catalog_of(entry0, params, layout):
    """The settings of an image as {'device', 'device_id', 'floats', 'pages': [{'title', 'items': [...]}], 'containers',
    'float_or_int' (the records that are a float until HXtra stores in them)}. An item has 'id', 'name', 'type', 'min', 'max', 'default'
    and, but for a float, 'choices' [[value, text], ...], else 'unit' and, if the unit has a text for the minimum, 'low_text'. 'ours' marks
    one that is HXtra's (the window draws its name in teal, as the unit does). 'untold' marks
    one whose texts were not found: its choices are bare numbers, or its unit is missing. One in bits of a record also has 'field' [record, first bit,
    bits], 'reads' (the value of each stored number) and 'stores' (of each choice).
    An image whose instruments' names the computer can set has 'names' (_names)."""
    unit = Unit(entry0, layout)
    io = _io_limits(unit, params)
    last = layout.last if layout.last < 0x100 else unit.read(layout.last, 1)[0]
    if unit.slot(last + 1, 0, 0) != EMPTY:       # HXtra's own on the Floor
        last += 1
    counts = unit.word(layout.counts)
    pages, seen = [], set(layout.skip) | {EMPTY}
    for category in range(last + 1):
        for page in range(unit.word(counts + 4 * category)):
            title, own = _titles(unit, category, page)
            if not (own and pages and pages[-1]['title'] == title or not own and page):
                pages.append({'title': title, 'items': []})
            for slot in range(layout.slots):
                sid = unit.slot(category, page, slot)
                if sid not in seen:
                    seen.add(sid)
                    pages[-1]['items'].append(_item(unit, sid, io, params))
    if not layout.floats:
        for page in pages:
            page['items'] = _floor_instruments(page['items'])
    virtual = [i for p in pages for i in p['items'] if unit.virtual(i['id'])]
    fields = _fields(unit, [i['id'] for i in virtual])
    for item in virtual:
        cid, first, width, item['reads'] = fields[item['id']]
        item['field'] = [cid, first, width]
        item['choices'] = [c for c in item['choices'] if c[0] in item['reads']]
        item['stores'] = [_stored(item, value) for value, _ in item['choices']]
    for page in pages:
        for like in [i for i in page['items'] if i['id'] == INST_LEVEL and layout.extra]:
            like['name'] = 'Inst 1 Level'
            at = page['items'].index(like) + 1                      # behind Inst 1, before what the unit shows after the level
            page['items'][at:at] = [{**like, 'id': 0, 'name': name, 'field': [cid, first, like['field'][2]]}
                                    for cid, first, name, sid in layout.extra if sid == like['id']]
    out = {'device': layout.device, 'device_id': layout.device_id, 'floats': layout.floats,
           'pages': [p for p in pages if p['items']], 'containers': _containers(pages),
           'float_or_int': list(layout.containers) if layout.floats else []}
    if NAMES_CODE.search(entry0):
        out['names'] = _names(out['pages'], layout)
    return out


def _names(pages, layout):
    """The instruments' names, for the window: the command, how many, their characters and the records the unit keeps them in (the HX
    Stomp; the Helix Floor has files of its own). Marks in PAGES the setting that picks an instrument and each one's level."""
    for item in (i for p in pages for i in p['items']):
        if [t for _, t in item.get('choices', ())] == [f'Inst {n + 1}' for n in range(INSTRUMENTS)]:
            item['instruments'] = True
        level = re.fullmatch(r'Inst (\d) Level', item['name'])
        if level:
            item['instrument'] = int(level[1]) - 1
    return {'command': usb_commands.by_feature()['inst_level'], 'count': INSTRUMENTS, 'characters': NAME_CHARACTERS,
            'records': list(setting_ids.INST_NAMES) if layout.floats else []}


def _item(unit, sid, io, params):
    at = None
    if 0x96 <= sid <= 0xa4:
        if sid not in io:
            raise SettingsError(f'no limits for I/O setting {sid}')
        kind, low, high, default, at = io[sid]
    else:
        kind, low, high, default = unit.limits(sid)
    item = {'id': sid, 'name': _name(unit.label(sid), unit.layout.label_up), 'type': TYPES[kind], 'min': low, 'max': high, 'default': default}
    if unit.virtual(sid) or sid in unit.layout.spare:               # as the unit colours the names (label_color)
        item['ours'] = True
    if kind == FLOAT:
        text = unit.text(sid, kind, low)
        texts = {} if text or at is None else _io_texts(unit, params, at)
        item['unit'] = UNITS.get(texts.get(KIND), '') if texts else 'dB' if (text or '').endswith('dB') else ''
        if LOWEST in texts:
            item['low_text'] = texts[LOWEST]
        if not text and not item['unit']:
            item['untold'] = True
    elif 0 <= high - low < MOST:
        texts = [[v, unit.text(sid, kind, v)] for v in range(low, high + 1)]
        if at is not None and all(t is None for _, t in texts):
            told = _io_texts(unit, params, at)
            tags = unit.word(unit.layout.tags) if told else 0
            texts = [[v, told.get(unit.word(tags + 4 * (v + 9))) if told else None] for v, _ in texts]
        item['choices'] = [t for t in texts if t[1] is not None]
        if not item['choices']:
            item['choices'], item['untold'] = [[v, str(v)] for v, _ in texts], True
    else:
        item['choices'] = []
    return item


def _floor_instruments(items):
    """A Floor's ITEMS with the two packed records of its Instrument Level (63, 120) as eight settings: the active instrument and the
    levels in half dB, in their place on the page. A record holds them XORed with the stock default, so a unit that never stored them
    reads Inst 1 and 0 dB."""
    if [i['name'] for i in items if i['id'] in (63, 120)] != ['Active Instr.', 'Instr. Level']:
        return items
    low = 100                                                       # record 63's stock default; 120's is 1
    out = [_packed('Active Instrument', 63, 0, 3, low & 7, [[n, f'Inst {n + 1}'] for n in range(7)])]
    levels = [[v, f'{v / 2:+.1f} dB' if v else '0.0 dB'] for v in range(-30, 31)]
    for n in range(7):
        cid, first, stock = (120, 6 * n, 1) if n < 4 else (63, 3 + 6 * (n - 4), low)
        out.append(_packed(f'Inst {n + 1} Level', cid, first, 6, stock >> first & 63, levels))
    at = [i['id'] for i in items].index(63)
    return items[:at] + out + [i for i in items[at:] if i['id'] not in (63, 120)]


def _packed(name, cid, first, bits, xor, choices):
    values = [v for v, _ in choices]
    signed = values[0] < 0
    reads = [(raw ^ xor) - ((1 << bits) if signed and (raw ^ xor) >> (bits - 1) else 0) for raw in range(1 << bits)]
    return {'id': 0, 'name': name, 'type': 'int', 'min': values[0], 'max': values[-1], 'default': 0, 'choices': choices, 'ours': True,
            'field': [cid, first, bits], 'reads': reads, 'stores': [reads.index(v) for v in values]}


def _stored(item, value):
    """The number to store for a virtual setting's VALUE. Numbers out of range read as the default, so for the default it is the one
    that follows from the others' code: the value XORed with a constant, or a constant added; else the first that reads as it."""
    reads, default = item['reads'], item['default']
    if value == default:
        others = [(raw, v) for raw, v in enumerate(reads) if v != default]
        mask = len(reads) - 1
        for code in (lambda raw, v: (raw ^ v) & mask, lambda raw, v: (raw - v) & mask):
            constants = {code(raw, v) for raw, v in others}
            if len(constants) == 1:
                k = constants.pop()
                for raw in ((default ^ k) & mask, (default + k) & mask):
                    if code(raw, default) == k and reads[raw] == default:
                        return raw
    return reads.index(value)


def _containers(pages):
    """{record: its int with every field at its default}, what a record that holds none yet has to become."""
    out = {}
    for item in (i for p in pages for i in p['items'] if 'field' in i):
        cid, first, _ = item['field']
        values = [c[0] for c in item['choices']]
        out[cid] = out.get(cid, 0) | item['stores'][values.index(item['default'])] << first
    return {str(cid): out[cid] for cid in sorted(out)}


def catalog(image):
    """catalog_of for the .hxf IMAGE."""
    import patch_amp
    try:
        l6ia = patch_amp.load_l6ia_from_any(image)[0]
    except AssertionError as e:
        raise SettingsError(str(e)) from e
    entry0 = bytes(patch_amp.get_entry_swapped(l6ia, 0))
    count, = struct.unpack_from('<I', entry0, 16)
    at, bases = 0x34, set()
    for _ in range(count):
        _, base, at = struct.unpack_from('<3I', entry0, at)
        bases.add(base)
    for layout in layouts().values():
        if layout.base in bases:
            return {**catalog_of(entry0, bytes(patch_amp.get_entry_swapped(l6ia, layout.params)), layout), 'image': os.path.basename(image)}
    raise SettingsError('not an image of a unit this knows')


# ---------------------------------------------------------------- the window in the copy
def build(out):
    """Compile settings_window.m to the library OUT for both of the Mac's codes. In the browser: copy the one the page brings."""
    if sys.platform == 'emscripten':
        if not os.path.isfile(READY):
            raise SettingsError('this page comes without the library for it')
        shutil.copyfile(READY, out)
        return
    if sys.platform != 'darwin' or subprocess.run(['xcode-select', '-p'], capture_output=True).returncode:
        raise SettingsError('no compiler here: "xcode-select --install" gets Apple\'s command line tools')
    r = subprocess.run(['clang', '-dynamiclib', '-arch', 'arm64', '-arch', 'x86_64', f'-mmacosx-version-min={MIN_MACOS}', '-O1', '-fobjc-arc',
                        '-framework', 'Cocoa', '-install_name', LOAD, '-o', out, SOURCE], capture_output=True, text=True)
    if r.returncode:
        raise SettingsError(f'the compiler stopped: {r.stderr.strip()[:300]}')


def loads(data, start=0):
    """[(offset, command, size)] of the load commands of the Mach-O at START in DATA."""
    if data[start:start + 4] != b'\xcf\xfa\xed\xfe':
        raise SettingsError('not a 64-bit Mach-O program')
    count, = struct.unpack_from('<I', data, start + 16)
    out, at = [], start + 32
    for _ in range(count):
        cmd, size = struct.unpack_from('<2I', data, at)
        out.append((at, cmd, size))
        at += size
    return out


def _loaded(data, start):
    return any(cmd == 0xc and data[at + 24:at + size].split(b'\0')[0] == LOAD.encode() for at, cmd, size in loads(data, start))


def add_load(data):
    """The program DATA with a command to load LIBRARY in each of its codes, in the space its header leaves before its first section."""
    import hxedit_globals
    out = bytearray(data)
    for start, _, _ in hxedit_globals._slices(data).values():
        if _loaded(data, start):
            continue
        commands = loads(data, start)
        end = max(at + size for at, _, size in commands)
        first = min(struct.unpack_from('<I', data, sec + 48)[0] or 1 << 30 for at, cmd, _ in commands if cmd == 0x19
                    for sec in range(at + 72, at + 72 + 80 * struct.unpack_from('<I', data, at + 64)[0], 80))
        name = LOAD.encode() + b'\0'
        size = 24 + len(name) + 7 & ~7
        new = struct.pack('<6I', 0xc, size, 24, 2, 0x10000, 0x10000) + name.ljust(size - 24, b'\0')
        if end + size > start + first or any(data[end:end + size]):
            raise SettingsError('no room for a load command in the program\'s header')
        out[end:end + size] = new
        count, sizes = struct.unpack_from('<2I', data, start + 16)
        struct.pack_into('<2I', out, start + 16, count + 1, sizes + size)
    return bytes(out)


def known(data):
    """Raises SettingsError unless each code of the program DATA is one the window was made for. The library finds HX Edit's functions by
    name, but its objects' fields by offsets another version may have moved: there it would read a wrong pointer, or send to one."""
    import hxedit_globals
    for start, _, _ in hxedit_globals._slices(data).values():
        uuids = {data[at + 8:at + 24].hex().upper() for at, cmd, _ in loads(data, start) if cmd == 0x1b}
        if not uuids & {u.replace('-', '') for u in PROGRAMS}:
            raise SettingsError('it is made for the Mac\'s HX Edit 3.82 only, and this is another version')


def prepared(program):
    """The bytes PROGRAM gets for the window; raises SettingsError for one that cannot have it."""
    from hxedit_rows import RowsError
    with open(program, 'rb') as f:
        data = f.read()
    try:
        known(data)
        return add_load(data)
    except RowsError as e:
        raise SettingsError(f'not a program this knows ({e})')


def install(program, resources, image):
    """Give the copy with PROGRAM and RESOURCES the window for IMAGE. All of it or nothing: raises SettingsError before it writes."""
    from hxedit_rows import replace_file
    new = prepared(program)
    names = json.dumps(catalog(image), ensure_ascii=False)
    build(os.path.join(os.path.dirname(program), LIBRARY))
    replace_file(os.path.join(resources, CATALOG), names.encode('utf-8'))
    replace_file(program, new)


def installed(program, resources):
    """Has the copy the window: the library, its names and the load command in every code?"""
    import hxedit_globals
    if not all(os.path.isfile(p) for p in (os.path.join(os.path.dirname(program), LIBRARY), os.path.join(resources, CATALOG))):
        return False
    with open(program, 'rb') as f:
        data = f.read()
    return all(_loaded(data, start) for start, _, _ in hxedit_globals._slices(data).values())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('image')
    ap.add_argument('--json', action='store_true', help='as the copy of HX Edit gets it')
    args = ap.parse_args(argv)
    try:
        cat = catalog(args.image)
    except SettingsError as e:
        print(f'hxedit_settings: {e}', file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(cat, ensure_ascii=False, indent=1))
        return 0
    for page in cat['pages']:
        print(page['title'])
        for item in page['items']:
            texts = [t for _, t in item.get('choices', [])]
            shown = ', '.join(texts if len(texts) < 13 else texts[:2] + ['...', texts[-1]]) or f'{item.get("low_text") or format(item["min"], "g")} to {item["max"]:g} {item["unit"]}'
            print(f'  {item["name"]}: {shown}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
