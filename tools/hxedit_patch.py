#!/usr/bin/env python3
"""hxedit_patch - teach a copy of HX Edit the knobs an HXtra build adds, so .hlx and .hls exports keep them.

HX Edit turns a preset's blocks (a list of values per block) into named .hlx fields through its own model catalog;
values the catalog has no name for are dropped on export, and on import HX Edit fills a block up to the count its
catalog knows. This tool adds the knobs that an HXtra image gives a model (Entry 3 of the image against Entry 3 of
the stock .hxf) to a COPY of HX Edit, and nothing else:

    plan   <image.hxf> --app <HX Edit.app>             what would be patched, per model (writes nothing)
    patch  <copy.app> <image.hxf> [--from <HX Edit.app>] [--labels own|stock] [--keep-xenomorph]
                                                       [--name "LoXtra Edit Stomp"]
    check  <copy.app> <image.hxf>                      check a patched copy against an image (reads only)
    probe  <image.hxf> [--slot 0:2] [--all] [--kind PID=K]  check on the unit that it runs this build (edit buffer only)

  --stock <stock .hxf>  Stock 3.80 of the same unit (default: $HX_STOMP_HXF), the base the knobs are counted from.
                        Only Line 6's own file is taken (require_stock): for a Floor build on Unbound's base too, else
                        what that base adds (NAM A2 Lite) would be missing in the copy. Stock and build must be images
                        of the same unit (device_name), else the patch is refused: a Stomp copy makes the Floor drop
                        every block it is sent.

The patch must fit the build that runs on the unit exactly: the unit drops a whole preset when a block carries more
values than it knows for the model, and a patched HX Edit sends the patched count with every block of that model.
So patch from the image that is installed (or RAM-run), and `probe` it first: it writes one block per kind of change
into the edit buffer of the current preset, with the patched count, and reads it back.

On Windows HX Edit is a folder (C:\\Program Files (x86)\\Line6\\HX Edit: HX Edit.exe next to res\\, which holds the same
catalog files); give that folder where a .app is named, and a copy outside Program Files (e.g.
%LOCALAPPDATA%\\Programs\\LoXtra Edit Stomp). The layout is told by the files (layout), not by the system this runs on.

What the patch changes, in Contents/Resources (Windows: res\\) of the copy (the original stays untouched; no Line 6 data in here,
everything is read from the user's own files at patch time):
  Helix.sym             per model variant (…Mono/…Stereo) the value names in blob order, the new ones where the
                        image has them (text edit: only those lines change)
  HelixModelDefs.bin    per model the knob definitions (range, default, display type), before @enabled
                        (MessagePack, byte-equal round trip; knobs only the stereo variant has get stereo-only)
  HX_ModelCatalog.bin   the knob list of the edit view, per occurrence (Mono, Stereo, Legacy subcategory)
  HX_ModelCatalog.json  the same as text
  HelixControls.json    display types for list knobs no stock type labels (--labels own; text edit)
  Helix.sym etc.        models only the image has and NEW_MODEL_PLACES names (the Metronome): its entry at its preset id,
                        a definition (mono, the knobs, @enabled), a browser entry (Looper > Mono), refused on a stock id
  Helix.sym etc.        upstream's NAM A2 Lite on Xenomorph Fuzz Mono's preset id: an entry of its own there under the id
                        and knob keys of the Floor's NAM (EXCHANGE), so a .hlx file with it can move between the units;
                        Xenomorph Fuzz Mono leaves the browser, Stereo stays as it is. --keep-xenomorph changes nothing:
                        HX Edit shows NAM as Xenomorph Fuzz, as stock HX Edit does
  HX_ModelCatalog.*     another model only the image has on a stock model's preset id with its value types: that variant's browser entry gets the model's name and knob
                        labels (keys, types and ranges stay the donor's, .hlx files unchanged); lists that point to
                        the entry (Stereo > use_subcategory) get a copy of the original
  HelixModelDefs.bin    with that relabel the donor's definition takes the display types of the image's model. HX Edit shows every variant of a
                        definition (…Mono, …Stereo) through its one catalog entry, so the donor's other variant
                        is shown as the image's model too
  HelixModelDefs.bin    the DSP load (load, load_stereo in %) of each model whose cost in the image's Table 1 differs
                        from stock: moved by the difference (HXtra's extra costs, NAM's 22.75 on Xenomorph's id),
                        so HX Edit counts DSP as the unit does and refuses what the unit would refuse
  HelixModelDefs.bin    for an image with Instrument Level a preset's Guitar Pad takes the image's values (Global, Off, On, then
  HelixControls.json    the levels in dB) instead of stock's three, as a list
  hxtra-knobs.json      a note what was patched for which image (makes patch idempotent)
  Info.plist, Base.lproj/MainMenu.nib, LoXtraEdit.icns   the copy's name, "LoXtra Edit" and the unit it is for (copy_name; --name for
                        another), and its own icon (HX Edit's with a band "LoXtra"), so it is never taken for HX Edit (brand_app)
  Contents/MacOS/HX Edit  for an image whose More Blocks takes HX Edit's writes of the bottom row: 68 instructions of
                        the arm64 code and 63 of the x86_64 code, in place, so the copy shows and edits both rows on
                        Apple silicon and on Intel Macs (hxedit_rows.py); a code hxedit_rows does not know stays as it
                        is, with a note
  Contents/MacOS/HX Edit  for an image with Instrument Level the types of four global settings, so that Restore From Backup
  HX Edit.exe           brings the instruments' names back (hxedit_globals.py), on Apple silicon, Intel Macs and Windows
  Contents/MacOS/HX Edit  for an image with NAM A2 Lite three places, so that Model shows the name of the capture in its slot,
  HX Edit.exe           as the IR blocks do (hxedit_irnames.py), on Apple silicon, Intel Macs and Windows; a program it does
                        not know stays as it is, and Model shows its number
  HX Edit.exe (Windows) both block rows for HX Edit 3.82's HX Edit.exe (51 instructions and two small functions of our own in
                        padding, hxedit_rows.py), Line 6's signature taken off (the change breaks it). Any other
                        HX Edit.exe stays as it is: the copy shows the top row only, with a note
The *.models files are left alone: HX Edit does not load them (no such file name in the program).
Display types come from HX Edit's own catalog: each new knob takes the type that stock knobs with the same firmware
display data have (dB, Hz with Off, seconds, on/off), and a list knob the stock type with the same labels.
--labels own (default) makes a type for list knobs whose labels no stock type has (Full/Xover, meter positions);
--labels stock takes a stock type with as many labels instead (wrong labels, e.g. Off/On for Full/Xover).
On Windows HX Edit.exe keeps its name and window title (it changes for More Blocks only, above); the copy gets
LoXtraEdit.ico and a shortcut with the copy's name in the copy and in the Start menu instead (brand_win).
Then a Mac copy is signed ad hoc (codesign --force --deep -s -) after removing the quarantine flag. Its note counts with a
signature that holds only, so a run killed before the signing leaves no finished copy.

Never give the patched app to others; patch your own copy. How to use it: docs/hx-edit.md.
"""
import argparse
import hashlib
import json
import os
import plistlib
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile

import msgpack

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.environ.get('HXTRA_TOOLS'), _HERE):
    if _p and os.path.exists(os.path.join(_p, 'kit_patch_amp.py')):
        sys.path[:0] = [_p, os.path.join(_p, 'sharc')]
        TOOLS = _p
        break
else:
    TOOLS = None

MARKER = 'hxtra-knobs.json'
APP_NAME = 'LoXtra Edit'                          # what a patched copy is called (menu bar, Dock, window title), before its unit (copy_name)
ICON_LABEL = 'LoXtra'                                 # the band on the copy's icon
ICON_FILE = 'LoXtraEdit'                           # Contents/Resources/<ICON_FILE>.icns, on Windows <copy>/<ICON_FILE>.ico
STOCK_NAME = 'HX Edit'
WIN_EXE = STOCK_NAME + '.exe'                         # Windows: the program, next to res/ (changed for More Blocks only)
WIN_UNINSTALLER = STOCK_NAME + ' Uninstaller.exe'     # only in the installed HX Edit, never in a copy
PROGRAM = os.path.join('Contents', 'MacOS', STOCK_NAME)
# More Blocks' blob_keep_serial (src/m4/more_blocks.s) from its cmp r0, #0x11 on: in an image's Entry 0, the unit takes
# a preset with both rows from HX Edit and keeps it serial. Builds before that refuse or flatten such presets.
STOCK_MD5 = {'a2cd8f4ae56f49415380270ebc484bf1': 'HX Stomp', '329e3a26d60d3de1988b6785fa833ee1': 'HX Stomp XL',
             '7c2ebdf1bffb6bcc5f89dda97f91e40c': 'HX Effects', '805caa03e8a30fd6ff7892f32ed5a9f4': 'Helix Floor'}   # 3.80.0
PAD_STOCK, PAD_TEXT_LEN = (b'Global', b'Off', b'On'), 20    # a preset's Guitar Pad: stock's values; a value text (patch_menu.VALUE_LEN)
# The Floor's Instrument Level (tools/patch_floor_inst_level.py) writes the Guitar Pad's texts in code, no table holds them:
# it is there when both functions start with its jump (address, the jump's first word); values 3.. as the Stomp's.
FLOOR_PAD_JUMPS, FLOOR_PAD_JUMP = (0x28118c88, 0x280941c0), bytes.fromhex('5ff800f0')
PAD_LEVELS = [f'{i / 2:+.1f} dB' for i in range(-24, 25) if i]
PAD_TYPE = 'guitar_pad'                                    # its display type, used by nothing else
# in_names' literals and texts in Entry 0: its check's start, the default names, the editor's title (the Floor has none of the first)
INST_NAMES_CODE = re.compile(rb'\x31\x4c\x49\x00.{0,200}Inst 1\0\0 {8}Rename Instrument\0', re.S)
SIX_SNAPSHOTS = b'hxedit-six 2'                      # src/m4/hxedit_snapshots.s's mark in Entry 0, with the dialect's number
KEEPS_SERIAL = bytes.fromhex('112804d0012804d1112004f8010c012030bd002030bd')
HIDE_EXTRA = ()                                     # extras never to add (none so far)
SUFFIXES = ('Mono', 'Stereo')


class PatchError(Exception):
    pass


# ---------------------------------------------------------------- firmware side (Entry 3)

def _fw():
    if TOOLS is None:
        raise PatchError('HXtra tools not found: set HXTRA_TOOLS to the tools/ folder of the LoXtra repo')
    import kit_patch_amp as kp
    return kp


def _device(l6):
    """patch_dist's device block for an L6IA (stock or build; no check of the Floor build's base)."""
    import partition_guard
    import patch_dist
    kp = _fw()
    floor = partition_guard.floor_table(kp.get_entry_swapped(l6, 0)) is not None
    return patch_dist.FLOOR_DEV if floor else patch_dist.STOMP_DEV


def device_name(hxf):
    """The unit a .hxf is for. Line 6's own files are known by their MD5 (STOCK_MD5, HX Effects too), a build by its
    Entry 0: the code segment of the HX Stomp's or the XL's, else _device's 'HX Stomp' or 'Helix Floor'."""
    unit = STOCK_MD5.get(md5(hxf))
    if unit:
        return unit
    kp = _fw()
    l6, _ = kp.load_l6ia_from_any(hxf)
    segs = kp._parse_e0_segments(bytearray(kp.get_entry_swapped(l6, 0)))
    dev = kp.E0_DEVICES.get(segs[6][3]) if len(segs) == 7 else None     # the Stomp and the XL: seven segments
    return dev.NAME if dev else _device(l6)['name']


def copy_name(image):
    """What the copy for IMAGE is called: a copy fits one unit only, so its name says which (LoXtra Edit Stomp, Stomp XL
    or Floor). Two copies then lie side by side, and neither installer takes the other's for its own old one."""
    return f"{APP_NAME} {re.sub('^(HX|Helix) (?=Stomp|Floor)', '', device_name(image))}"


def e3_models(hxf):
    """Model meta of an image (.hxf or L6IA; Entry 3 on the Stomp, Entry 4 on the Floor): [{name, model_id, words,
    params: [{name, type, slot, min, max, default, displayName, meta}]}], parameters in list order (the order of the
    values in a preset block)."""
    kp = _fw()
    l6, _ = kp.load_l6ia_from_any(hxf)
    return kp.parse_entry3_full(kp.get_entry_swapped(l6, _device(l6)['META']))['models']


_TABLE1 = {}


def table1(hxf):
    """The image's Static Model Table (Entry 0, Table 1): [(Entry 3 name string index, preset id, DSP cost)], the
    cost in 1/100 % of a DSP, as HX Edit's load counts it in % (2275 is a load of 22.75)."""
    key = (os.path.abspath(hxf), os.stat(hxf).st_mtime_ns, os.stat(hxf).st_size)
    if key not in _TABLE1:
        kp = _fw()
        l6, _ = kp.load_l6ia_from_any(hxf)
        import patch_dist
        e0 = kp.get_entry_swapped(l6, 0)
        fo, t1, cnt, _, _ = patch_dist.e0_tables(e0)    # Stomp and Floor (patch_dist's device block)
        rows = []
        for i in range(cnt):
            name, pid, _, cost = struct.unpack_from('<IHHI', e0, fo(t1 + 12 * i, 12))
            rows.append((name, pid, cost))
        _TABLE1[key] = rows
    return _TABLE1[key]


def preset_ids(hxf):
    """{Entry 3 name string index: preset id} from the image's Static Model Table (Entry 0, Table 1)."""
    out = {}
    for name, pid, _ in table1(hxf):
        out.setdefault(name, pid)
    return out


def dsp_costs(hxf):
    """{preset id: DSP cost in 1/100 %} from the image's Static Model Table: what the unit reserves for a block."""
    out = {}
    for _, pid, cost in table1(hxf):
        out.setdefault(pid, cost)
    return out


_LISTED = {}


def browser_pids(hxf):
    """The preset ids an image's browser lists hold (Entry 0, the 48-byte items of BLIST_PTR_TAB / BLIST_CNT_TAB):
    the models the unit offers and loads (its preset load takes a block's kind from these lists)."""
    key = (os.path.abspath(hxf), os.stat(hxf).st_mtime_ns, os.stat(hxf).st_size)
    if key not in _LISTED:
        kp = _fw()
        l6, _ = kp.load_l6ia_from_any(hxf)
        e0 = kp.get_entry_swapped(l6, 0)
        segs = kp._parse_e0_segments(e0)
        A = kp.e0_device(segs)
        u32 = lambda va: struct.unpack_from('<I', e0, kp._e0_vaddr_to_foff(segs, va))[0]
        out = set()
        for idx in range(kp.E0_BLIST_SLOTS):
            p, n = u32(A.BLIST_PTR_TAB + 4 * idx), u32(A.BLIST_CNT_TAB + 4 * idx)
            out |= {struct.unpack_from('<H', e0, kp._e0_vaddr_to_foff(segs, p + 48 * k + 12, 2))[0]
                    for k in range(n if p else 0)}
        _LISTED[key] = out
    return _LISTED[key]


def bits(f):
    """Integer and bool knobs keep limits and default as bit patterns of a float32 in Entry 3."""
    return struct.unpack('<I', struct.pack('<f', f))[0]


def labels_of(p):
    """The value labels of a list knob (type 2) or an on/off knob (type 1), else None."""
    m = p['meta']
    if p['type'] == 2:                  # labelled from the minimum on, as HX Edit's lists (sync_note: 1 is 1/1)
        keys = sorted((int(k) for k in m if k.isdigit()))
        lo = bits(p['min'])
        return tuple(m[str(k)] for k in keys) if keys and keys == list(range(lo, lo + len(keys))) else None
    if p['type'] == 1 and 'false' in m and 'true' in m:
        return (m['false'], m['true'])
    return None


def value_of(p, which):
    """min, max or default of an Entry 3 knob as HX Edit keeps it: float, int or bool."""
    v = p[which]
    if p['type'] == 2:
        return bits(v)
    if p['type'] == 1:
        return bool(bits(v))
    return v


PRESET_HIDDEN_SLOT = 10000      # Entry 3 slot of params a preset does not store (Killer Z, Bronze Master: Smart)


def added_knobs(stock, image):
    """{model name: (stock params, image params, [index in image params of each new knob])} for every model the
    image gives knobs the stock one lacks. Stock knobs must keep their order (new ones may sit between them, as
    patch_dist puts its knobs before a hidden Smart). A hidden one the image adds (the Floor's AutoState) is left out of
    both lists: no preset stores it. Models only the image has are listed under None."""
    st = {m['name']: m for m in stock}
    out, new_models = {}, []
    for m in image:
        s = st.get(m['name'])
        if s is None:
            new_models.append(m['name'])
            continue
        sp = s['params']
        own = {p['name'] for p in sp}
        ip = [p for p in m['params'] if p['slot'] < PRESET_HIDDEN_SLOT or p['name'] in own]
        if [p['name'] for p in sp] == [p['name'] for p in ip]:
            continue
        j, extra = 0, []
        for i, p in enumerate(ip):
            if j < len(sp) and p['name'] == sp[j]['name']:
                j += 1
            else:
                extra.append(i)
        if j != len(sp):
            raise PatchError(f'{m["name"]}: the image drops or reorders stock knobs; not a knob addition')
        out[m['name']] = (sp, ip, extra)
    out[None] = new_models
    return out


def as_listed(sp, ip, extra, names):
    """added_knobs' (stock params, image params, new) without the trailing stock params HX Edit does not list: the
    Floor's Output block ends in PeakEventPeriodMs, which no preset stores, and HX Edit's list stops before it. Only where
    the rest of the list is the firmware's by name and the image ends in the same params; else unchanged."""
    k = len(sp) - len(names)
    if k <= 0 or not names or names != [p['name'] for p in sp[:-k]]:
        return sp, ip, extra
    if [p['name'] for p in ip[-k:]] != [p['name'] for p in sp[-k:]] or any(i >= len(ip) - k for i in extra):
        return sp, ip, extra
    return sp[:-k], ip[:-k], extra


def stock_listed(names, ip, extra):
    """A patched copy's list without the image's new knobs: what stock HX Edit lists."""
    new = {ip[i]['name'] for i in extra}
    return [n for n in names if n not in new]


# ---------------------------------------------------------------- HX Edit side (the catalog files)

def z(s):
    """HelixModelDefs.bin and HX_ModelCatalog.bin keep strings NUL-terminated (the NUL counts to the length)."""
    return s.encode() + b'\0'


def s_(x):
    return x[:-1].decode() if isinstance(x, bytes) and x.endswith(b'\0') else x


def unpack(raw):
    o = msgpack.unpackb(raw, raw=True, strict_map_key=False)
    if pack(o) != raw:
        raise PatchError('MessagePack round trip differs: unknown catalog format')
    return o


def pack(o):
    return msgpack.packb(o, use_bin_type=False, use_single_float=True)


SYM_LINE = re.compile(r'("symbol": "((?:[^"\\]|\\.)*)",\n\s*"parameters": \[ )(.*?)( \])')


class Catalog:
    """HX Edit's catalog files in a Resources folder, read so that writing them back changes only what was patched."""

    def __init__(self, res):
        self.res = res
        self.eol = {}

        def r(n, b=False):
            if b:
                with open(os.path.join(res, n), 'rb') as f:
                    return f.read()
            with open(os.path.join(res, n), encoding='utf-8', newline='') as f:
                t = f.read()
            if '\r\n' in t:
                if t.count('\r\n') != t.count('\n'):
                    raise PatchError(f'{n}: mixed line endings')
                self.eol[n] = '\r\n'
                t = t.replace('\r\n', '\n')
            return t
        self.sym_text = r('Helix.sym')
        self.sym = {}
        for mt in SYM_LINE.finditer(self.sym_text):
            names = json.loads('[' + mt.group(3) + ']')
            if ', '.join(json.dumps(n) for n in names) != mt.group(3):
                raise PatchError(f'Helix.sym: line of {mt.group(2)} not in the expected form')
            self.sym[json.loads('"' + mt.group(2) + '"')] = names
        if len(self.sym) != self.sym_text.count('"symbol":'):
            raise PatchError('Helix.sym: not every entry in the expected form')
        self.defs = unpack(r('HelixModelDefs.bin', True))
        self.defs_by_id = {s_(m[z('symbolicID')]): m for m in self.defs}
        self.cat_bin = unpack(r('HX_ModelCatalog.bin', True))
        self.cat_text = r('HX_ModelCatalog.json')
        self.cat_json = json.loads(self.cat_text)
        self.controls_text = r('HelixControls.json')
        self.controls = json.loads(self.controls_text)

    # model variants
    def defs_id(self, symbol):
        """The HelixModelDefs entry of a Helix.sym symbol: itself, or without its Mono/Stereo suffix."""
        if symbol in self.defs_by_id:
            return symbol
        for suf in SUFFIXES:
            if symbol.endswith(suf) and symbol[:-len(suf)] in self.defs_by_id:
                return symbol[:-len(suf)]
        return None

    def def_params(self, did):
        return self.defs_by_id[did][z('params')]

    def def_names(self, did):
        return [s_(p[z('symbolicID')]) for p in self.def_params(did)]

    # the edit view's lists: (name of the (sub)category holding it, model dict) in document order
    @staticmethod
    def occurrences(o, mid, binary):
        K = z if binary else (lambda k: k)
        want = K(mid)
        out = []

        def walk(x, sub):
            if isinstance(x, dict):
                if x.get(K('id')) == want and K('params') in x:
                    out.append((sub, x))
                    return
                if K('models') in x and K('name') in x:
                    sub = s_(x[K('name')])
                for v in x.values():
                    walk(v, sub)
            elif isinstance(x, list):
                for v in x:
                    walk(v, sub)
        walk(o, None)
        return out

    def bin_occ(self, mid):
        return self.occurrences(self.cat_bin, mid, True)

    def json_occ(self, mid):
        return self.occurrences(self.cat_json, mid, False)


# ---------------------------------------------------------------- display types

def e3_sig(p, level):
    m = p['meta']
    base = (p['type'], m.get('displayType'), m.get('units'), m.get('valueMinString'))
    if level == 0:
        return base
    base += (labels_of(p),)
    if level == 1:
        return base
    return base + ((round(value_of(p, 'min'), 4), round(value_of(p, 'max'), 4)) if p['type'] == 3
                   else (value_of(p, 'min'), value_of(p, 'max')))


def learn_display(stock, cat):
    """{(level, Entry 3 signature): {HX Edit displayType: count}} from every stock knob whose name HX Edit's catalog
    has at the same place: what HX Edit shows for knobs the firmware describes alike."""
    table = {}
    for m in stock:
        names = cat.sym.get(m['name'])
        did = cat.defs_id(m['name'])
        if names is None or did is None or len(names) != len(m['params']):
            continue
        dp = {s_(p[z('symbolicID')]): p for p in cat.def_params(did)}
        for p, n in zip(m['params'], names):
            d = dp.get(n)
            if d is None:
                continue
            dt = s_(d.get(z('displayType')))
            for lv in (0, 1, 2):
                c = table.setdefault((lv, e3_sig(p, lv)), {})
                c[dt] = c.get(dt, 0) + 1
    return table


INDEX_TYPE = 'hxtra_index'       # a float knob the firmware shows as a list it fills itself (NAM's Model: a slot)
MS_UNITS = 0xFFFF1063            # Entry 3 units the Stomp's formatter shows as " ms" (no string; DI Delay)
TENTHS_MS_TYPE = 'hxtra_tenths_ms'   # tenths knob holding ms: HX Edit's time_ms wants seconds, tenths_no_units no unit
SHARED_MODES = ('model', 'keep', 'donor')  # model: relabel with the image model's display types (default); keep:
                                           # no relabel (--keep-xenomorph); donor: relabel, donor's types (only
                                           # copies patched before 2026-12-02, whose note has no or this mode)


def own_type_name(labels):
    return 'hxtra_' + '_'.join(re.sub(r'[^0-9a-z]+', '', x.lower()) or 'x' for x in labels)


def display_type(p, learned, cat, labels_mode, new_types):
    """HX Edit display type for an Entry 3 knob; may add an own type to new_types."""
    lab = labels_of(p)
    if p['type'] == 2 and lab:
        same = sorted(k for k, v in cat.controls.items() if isinstance(v, dict) and v.get('format') == list(lab))
        for lv in (2, 1):
            c = learned.get((lv, e3_sig(p, lv)))
            if c:
                best = max(c, key=lambda k: (c[k], k is not None, k or ''))
                if best in same:
                    return best
        if same:
            return same[0]
        if labels_mode == 'own':
            name = own_type_name(lab)
            new_types[name] = {'isDiscrete': True, 'controlType': 'segmented', 'format': list(lab)} if len(lab) <= 8 \
                else {'isDiscrete': True, 'format': list(lab)}
            return name
        n = sorted(k for k, v in cat.controls.items() if isinstance(v, dict) and v.get('controlType') == 'segmented'
                   and isinstance(v.get('format'), list) and len(v['format']) == len(lab))
        return 'off_on' if len(lab) == 2 and 'off_on' in cat.controls else (n[0] if n else None)
    m = p['meta']
    if p['type'] == 2 and m.get('displayType') == 'dynamicList' and labels_mode == 'own':
        return 'integer_slider'      # the Floor's NAM: an int; HX Edit draws no int knob whose type is not isDiscrete
    if p['type'] == 3 and m.get('displayType') == 'tenths' and m.get('units') == MS_UNITS:
        new_types[TENTHS_MS_TYPE] = {'dspToDisplayScale': 1, 'displayToWidgetScale': 10, 'format': '%.1f',
                                     'formatUnits': '%.1f ms', 'step': {'fine': 0.1, 'coarse': 1.0}}
        return TENTHS_MS_TYPE
    for lv in (2, 1, 0):
        c = learned.get((lv, e3_sig(p, lv)))
        if c:
            return max(c, key=lambda k: (c[k], k is not None, k or ''))
    if p['type'] == 3 and m.get('valueMinString'):      # "Off" at the minimum (Hold Sustain's levels): no stock knob's
        c = learned.get((0, (3, m.get('displayType'), m.get('units'), None)))     # Entry 3 says so; the type of the
        if c:                                                                    # same knob without it (dB: volume),
            return max(c, key=lambda k: (c[k], k is not None, k or ''))          # not generic_knob (shows dB x 10)
    if p['type'] == 3 and m.get('displayType') == 'dynamicList' and labels_mode == 'own':
        new_types[INDEX_TYPE] = {'format': '%.0f', 'step': {'fine': 1, 'coarse': 10}}     # the number the unit steps
        return INDEX_TYPE
    return {1: 'off_on', 3: 'generic_knob'}.get(p['type'])


# new knobs the image has no display name for, under the label HX Edit gives a stock knob of that name (Phones: as Send)
KNOB_LABELS = {'DryThru': 'Dry Thru'}


def knob_name(p):
    """What HX Edit should call a new knob: the image's display name, else KNOB_LABELS, else the name itself."""
    return p['displayName'] or KNOB_LABELS.get(p['name']) or p['name']


def shown_label(symbol, name):
    """The label of a { symbol: label } line of the edit view: null shows the symbol as it is, so only a name that
    differs is written (as in HX Edit's own { "DryThru": "Dry Thru" })."""
    return name if name != symbol else None


def def_entry(p, dtype, stereo_only):
    """A HelixModelDefs.bin knob for an Entry 3 knob (keys in the stock order)."""
    vt = {1: 2, 2: 0, 3: 1}[p['type']]
    on_off = p['type'] == 1          # Entry 3 keeps 0 as an on/off knob's limits; HX Edit wants False..True (all 318)
    e = {'name': knob_name(p), 'min': False if on_off else value_of(p, 'min'), 'valueType': vt,
         'symbolicID': p['name']}
    if dtype:
        e['displayType'] = dtype
    e['default'] = value_of(p, 'default')
    e['max'] = True if on_off else value_of(p, 'max')
    if stereo_only:
        e = {'stereo-only': True, **e}
    return e


# ---------------------------------------------------------------- models an HXtra build adds

# Where HX Edit's block browser lists a model only HXtra has (Entry 3 name: category, subcategory), and the stock
# model whose HelixModelDefs entry lends category and DSP load and whose browser entry lends picture and labels.
# Names only: every value comes from the user's files. HX Edit has no list of the unit's own folders (Volume/Pan >
# Metronome, Modulation > MIDI, Send/Return > Phones), so each goes into the Mono list nearest to it.
# tools/patch_click.py: the Metronome (Looper > Mono, a copy of a mono tremolo). tools/patch_midi.py: the MIDI block
# (Modulation > Mono, a tremolo's picture). tools/patch_phones.py: the Phones block (Send/Return > Mono, the Gain
# block's picture and load). tools/patch_hold_sustain.py: Hold Sustain (Pitch/Synth > Mono, a copy of Poly Pitch).
# The Floor's NAM A2 Lite (from Unbound's base) is an amp of its own, where the Stomp's sits on Xenomorph Fuzz's preset
# id (DONOR_PLACES): Amp > NAM as there, the list made if HX Edit has none.
NEW_MODEL_PLACES = {'HD2_ClickMetronomeMono': ('Looper', 'Mono', 'HD2_Tremolo60sBiasTrem'),
                    'HD2_Midi': ('Modulation', 'Mono', 'HD2_Tremolo60sBiasTrem'),
                    'HD2_Phone': ('Send/Return', 'Mono', 'HD2_VolPanGain'),
                    'HD2_PitchHoldSustainMono': ('Pitch/Synth', 'Mono', 'L6SPB_PolyPitch'),
                    'HD2_AmpNAMLite': ('Amp', 'NAM', 'HD2_AmpBritPlexiBrt')}
SYNC_PAIR = ('TempoSync1', 'SyncSelect1')


def new_model_symbol(name):
    """Helix.sym's symbol for a model of NEW_MODEL_PLACES: its image name, with Mono where the name has no suffix
    (upstream's HD2_Midi, HD2_Phone). HX Edit writes a block's definition id to .hlx files and finds a mono-only
    model's symbol again as id + Mono: under the bare name it drops the block on import and sends no knob changes
    to the unit (tested on the unit 2026-12-12). The unit knows models by preset id, so the name is HX Edit's own.
    An amp keeps its name: HX Edit's amps have neither the mono nor the stereo flag, and all 111 symbols are the bare id."""
    amp = NEW_MODEL_PLACES.get(name, ('',))[0] == 'Amp'
    return name if amp or name.endswith(SUFFIXES) else name + 'Mono'


# models shown on a donor's entry (donor_plan) that the unit lists elsewhere: the entry moves there, the subcategory
# is made if HX Edit has none (upstream's NAM A2 Lite: the Stomp lists it under Amp > NAM)
DONOR_PLACES = {'HD2_DistNAMLite': ('Amp', 'NAM')}

# A model that two units have under different names, on different preset ids and with their knobs in different orders:
# HX Edit's own entry for it takes the id and the knob keys of the other unit's (NEW_MODEL_PLACES: the Floor's NAM A2
# Lite), so a .hlx file of one copy is read by the other. HX Edit skips a knob it has no key for and gives one the file
# lacks its default; it converts number types. {Entry 3 name: (HelixModelDefs id, {Entry 3 knob: key})}; the knobs only
# the Stomp has get keys the Floor's does not use (its Presence is a shelf, the Stomp's High Cut a low-pass).
EXCHANGE = {'HD2_DistNAMLite': ('HD2_AmpNAMLite', {'Clipping': 'Polarity', 'Boost': 'Index', 'Ch1 Mid Freq': 'MidFreq',
                                                   'WaveShape': 'Q', 'Presence': 'HighCut'})}


def model_pids(hxf, models):
    """{Entry 3 model name: preset id} of an image's models (Table 1 of Entry 0)."""
    ids = preset_ids(hxf)
    return {m['name']: ids[m['words'][2]] for m in models if m['words'][2] in ids}


def sym_entries(cat):
    """Helix.sym's entries in list order (the index is the preset id): [(symbol, names)]."""
    out = [(json.loads('"' + mt.group(2) + '"'), json.loads('[' + mt.group(3) + ']')) for mt in SYM_LINE.finditer(cat.sym_text)]
    if len(out) != len(json.loads(cat.sym_text)):
        raise PatchError('Helix.sym: not every entry in the expected form')
    return out


def _subcategory(cat_obj, cname, sname, binary):
    K = z if binary else (lambda k: k)
    for c in cat_obj[K('categories')]:
        if c.get(K('name')) == K(cname):
            for s in c.get(K('subcategories'), []):
                if s.get(K('name')) == K(sname):
                    return s
    return None


def _subcategory_id(cat, cname, sname):
    """(id of the browser list cname > sname, is it there, None) or (None, None, why not); a list to be made gets the
    next free id."""
    ids, there = set(), set()
    for which, o in (('json', cat.cat_json), ('bin', cat.cat_bin)):
        subs = _subcategories(o, cname, which == 'bin')
        if subs is None:
            return None, None, f'no browser category {cname} with subcategories ({which})'
        K = z if which == 'bin' else (lambda k: k)
        have = next((x for x in subs if x.get(K('name')) == K(sname)), None)
        ids.add(have.get(K('id')) if have else max((x.get(K('id'), 0) for x in subs), default=0) + 1)
        there.add(have is not None)
    if len(ids) != 1 or len(there) != 1:
        return None, None, f'{cname} > {sname}: HX_ModelCatalog.json and .bin differ'
    return ids.pop(), there.pop(), None


def new_model_plan(m, pid, stock_pids, entries, cat, learned, labels_mode, types):
    """(entry for plan['add'], None) or (None, why not)."""
    place = NEW_MODEL_PLACES.get(m['name'])
    if place is None:
        return None, 'no place in the browser known'
    cname, sname, like = place
    base = next((m['name'][:-len(s)] for s in SUFFIXES if m['name'].endswith(s)), m['name'])
    like_def = cat.defs_by_id.get(like)
    like_occ = cat.json_occ(like)
    if pid is None:
        return None, 'no preset id in the image'
    if pid in stock_pids:
        return None, f'preset id {pid} is a stock model\'s'
    if pid >= len(entries):
        return None, f'preset id {pid} beyond Helix.sym ({len(entries)} entries)'
    if m['name'] in cat.sym or new_model_symbol(m['name']) in cat.sym or base in cat.defs_by_id or cat.json_occ(base):
        return None, 'HX Edit already has a model of that name'
    if like_def is None or not like_occ:
        return None, f'{like} not in HX Edit'
    amp = cname == 'Amp'                            # as HX Edit's amps: no mono flag, @bypassvolume, a list of its own
    sid, there, why = _subcategory_id(cat, cname, sname)
    if why or not (there or amp):
        return None, why or f'no browser list {cname} > {sname}'
    like_params = {s_(p[z('symbolicID')]): p for p in like_def[z('params')]}
    knobs = []
    for p in m['params']:
        lp = like_params.get(p['name'])             # a knob both have (the synced pair): its stock name and type
        e = def_entry(p, s_(lp.get(z('displayType'))) if lp else display_type(p, learned, cat, labels_mode, types), False)
        if lp and not (amp and p['displayName']):   # an amp's own label wins (NAM's Drive is "Input")
            e['name'] = s_(lp[z('name')])
        knobs.append(e)
    enabled = like_params.get('@enabled')
    if enabled is None:
        return None, f'{like} has no @enabled'
    # the browser entry: the knobs in order, a synced pair grouped with the knob it switches (as stock delays)
    like_labels = {}
    for e in like_occ[0][1]['params']:
        for d in (e if isinstance(e, list) else [e]):
            like_labels.update(d)
    names = [p['name'] for p in m['params']]
    synced = all(n in names for n in SYNC_PAIR)
    # a knob the like model has too is labeled as there
    label = lambda p: (like_labels.get(p['name']) if p['name'] in like_params
                       else shown_label(p['name'], knob_name(p)))
    shown = []
    for p in m['params']:
        if synced and p['name'] in SYNC_PAIR:
            continue
        if synced and p['meta'].get('sync') == '1' and p['meta'].get('coupledIndex'):
            shown.append([{n: like_labels.get(n)} for n in SYNC_PAIR] + [{p['name']: label(p)}])
        else:
            shown.append({p['name']: (p['displayName'] or None) if amp and p['displayName'] != p['name'] else label(p)})
    own = [q for n, q in like_params.items() if n.startswith('@')] if amp else [enabled]
    entry = {'pid': pid, 'symbol': new_model_symbol(m['name']), 'names': names, 'did': base, 'place': (cname, sname),
             'def': {'params': knobs, 'name': m.get('displayName') or base, 'symbolicID': base,
                     **({} if amp else {'stereo': False}), 'category': like_def.get(z('category')),
                     **({} if amp else {'mono': True}), 'load': like_def.get(z('load'))},
             'own': own, 'sid': None if there else sid, 'replaces': entries[pid][0],
             'model': {'id': base, 'name': m.get('displayName') or base, 'image': like_occ[0][1]['image'], 'params': shown}}
    return entry, None


def model_slots(o, did, binary):
    """Every list entry of the catalog with id did, in document order: {cat, sub, sid (the subcategory's id),
    parent (the list), i, m}. A full entry has params; a stub { id, use_subcategory } shows the entry of the
    subcategory with that id (HX Edit's Stereo lists point to Mono so)."""
    K = z if binary else (lambda k: k)
    out = []

    def walk(x, c, s):
        if isinstance(x, dict):
            if K('subcategories') in x:
                c = s_(x.get(K('name')))
            if K('models') in x and K('name') in x:
                s = x
            for v in x.values():
                walk(v, c, s)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                if isinstance(v, dict) and v.get(K('id')) == K(did):
                    out.append({'cat': c, 'sub': s_(s.get(K('name'))) if s else None, 'sid': s.get(K('id')) if s else None,
                                'parent': x, 'i': i, 'm': v})
                else:
                    walk(v, c, s)
    walk(o, None, None)
    return out


def donor_plan(m, pid, donor, entries, cat):
    """(relabel entry, None) or (None, why not) for a model only the image has that sits on a stock model's preset
    id with that model's value types (upstream's NAM A2 Lite on Xenomorph Fuzz Mono). HX Edit keeps such blocks
    as the donor; the relabel changes only what the block browser and edit view show for the donor's variant:
    the name and the knob labels (keys, value types and ranges stay the donor's, so .hlx files stay as they are).
    Other subcategories that point to that entry (use_subcategory) get a copy of the original, so they keep it."""
    if pid >= len(entries):
        return None, f'preset id {pid} beyond Helix.sym ({len(entries)} entries)'
    sym, names = entries[pid]
    did = cat.defs_id(sym)
    if did is None:
        return None, f'HX Edit does not know {sym} (Helix.sym[{pid}])'
    ip, dp = m['params'], donor['params']
    if not (len(names) == len(ip) == len(dp)):
        return None, f'{len(ip)} values, {donor["name"]} {len(dp)}, Helix.sym[{pid}] {len(names)}'
    if [p['type'] for p in ip] != [p['type'] for p in dp]:
        return None, f'value types differ from {donor["name"]}'
    sub = next((s for s in SUFFIXES if sym.endswith(s)), None)
    where = {}
    for which, o in (('json', cat.cat_json), ('bin', cat.cat_bin)):
        slots = model_slots(o, did, which == 'bin')
        P = z('params') if which == 'bin' else 'params'
        full = [k for k, s in enumerate(slots) if P in s['m'] and (s['sub'] == sub or sub is None)]
        if len(full) != 1:
            return None, f'{did}: {len(full)} browser entries for {sym} ({which})'
        f = slots[full[0]]
        if not all(isinstance(e, dict) for e in f['m'][P]):
            return None, f'{did}: edit view list is grouped'
        U = z('use_subcategory') if which == 'bin' else 'use_subcategory'
        stubs = [k for k, s in enumerate(slots) if P not in s['m'] and f['sid'] is not None and s['m'].get(U) == f['sid']]
        where[which] = {'full': full[0], 'stubs': stubs, 'count': len(slots)}
    labels = {names[i]: p['displayName'] or p['name'] for i, p in enumerate(ip)}
    dparams = {s_(q[z('symbolicID')]): q for q in cat.def_params(did)}
    warn = []
    for i, p in enumerate(ip):
        q = dparams.get(names[i])
        if q is None:
            return None, f'{did} has no definition of {names[i]}'
        lo, hi = q.get(z('min')), q.get(z('max'))
        a, b = value_of(p, 'min'), value_of(p, 'max')
        if all(isinstance(v, (int, float)) for v in (lo, hi, a, b)) and (a < lo or b > hi):
            warn.append(f'{labels[names[i]]} {a}..{b} outside {names[i]} {lo}..{hi}: HX Edit clamps')
    name = m.get('displayName') or m['name']
    place = None
    if m['name'] in DONOR_PLACES:
        cname, sname = DONOR_PLACES[m['name']]
        sid, _, why = _subcategory_id(cat, cname, sname)
        if why:
            return None, why
        place = (cname, sname, sid)
    return {'pid': pid, 'symbol': sym, 'donor': donor['name'], 'did': did, 'sub': sub, 'name': name,
            'labels': labels, 'where': where, 'warn': warn, 'place': place}, None


def exchange_model(m):
    """Model m of EXCHANGE with its knobs under the shared keys (their labels stay)."""
    keys = EXCHANGE[m['name']][1]
    return m | {'params': [p | {'name': keys.get(p['name'], p['name']), 'displayName': p['displayName'] or p['name']}
                           for p in m['params']]}


def exchange_plan(m, pid, donor, entries, cat, learned, labels_mode, types):
    """(entry for plan['add'], donor_plan's entry for plan['gone'], None) or (None, None, why not) for a model of EXCHANGE on
    a stock model's preset id: an entry of its own there, a mono effect as the donor (category, load, picture), and the
    donor's variant out of the browser, as the unit has it no more. The donor's other variant keeps its definition."""
    r, why = donor_plan(m, pid, donor, entries, cat)
    if r is None:
        return None, None, why
    did, x = EXCHANGE[m['name']][0], exchange_model(m)
    names = [p['name'] for p in x['params']]
    symbol = did + 'Mono'                           # HX Edit looks a mono-only model up as id + Mono
    if len(set(names)) != len(names):
        return None, None, f'a knob key twice: {names}'
    if did in cat.defs_by_id or cat.json_occ(did) or did in cat.sym or symbol in cat.sym:
        return None, None, 'HX Edit already has a model of that name'
    if r['sub'] != 'Mono':
        return None, None, f'{r["symbol"]} is not a mono variant'
    d = cat.defs_by_id[r['did']]
    like = {s_(q[z('symbolicID')]): q for q in d[z('params')]}
    if '@enabled' not in like:
        return None, None, f'{r["did"]} has no @enabled'
    shown = shared_types(m, entries[pid][1], cat, learned, labels_mode, types)
    knobs = [def_entry(p, shown.get(old) or s_(like[old].get(z('displayType'))), False)
             for p, old in zip(x['params'], entries[pid][1])]
    full = model_slots(cat.cat_json, r['did'], False)[r['where']['json']['full']]['m']
    cname, sname, sid = r['place']
    entry = {'pid': pid, 'symbol': symbol, 'names': names, 'did': did, 'place': (cname, sname), 'sid': sid,
             'def': {'params': knobs, 'name': r['name'], 'symbolicID': did, 'stereo': False,
                     'category': d.get(z('category')), 'mono': True, 'load': d.get(z('load'))},
             'own': [like['@enabled']], 'replaces': r['symbol'],
             'model': {'id': did, 'name': r['name'], 'image': full['image'],
                       'params': [{p['name']: None if p['displayName'] == p['name'] else p['displayName']}
                                  for p in x['params']]}}
    return entry, {**r, 'place': None}, None


def def_types(cat, did):
    """{knob key: display type} of a HelixModelDefs entry."""
    return {s_(q[z('symbolicID')]): s_(q.get(z('displayType'))) for q in cat.def_params(did)}


def shared_types(m, names, cat, learned, labels_mode, new_types):
    """{donor knob key: display type of the image model's knob there} (the default relabel): what HX Edit shows for each
    value of the donor's definition, taken from the model the image puts on the donor's preset id."""
    return {names[i]: display_type(p, learned, cat, labels_mode, new_types) for i, p in enumerate(m['params'])
            if labels_mode == 'own' or not (p['type'] == 3 and p['meta'].get('displayType') == 'dynamicList')}
            # --labels stock has no number type for Model: the donor's stays (a generic knob would show 10x)


def _subcategories(o, cname, binary):
    """The subcategory list of category cname in a catalog object, or None."""
    K = z if binary else (lambda k: k)
    c = next((c for c in o[K('categories')] if c.get(K('name')) == K(cname)), None)
    return c.get(K('subcategories')) if c else None


# ---------------------------------------------------------------- DSP load

def load_key(cat, sym):
    """(HelixModelDefs id, its key for the DSP load of variant sym): load_stereo for a stereo variant that has one
    and for a stereo-only model (FX Loop 1/2 has load_stereo, no load), else load."""
    did = cat.defs_id(sym)
    if did is None:
        return None, None
    d = cat.defs_by_id[did]
    if did != sym and sym.endswith('Stereo') and z('load_stereo') in d:
        return did, 'load_stereo'
    return did, 'load_stereo' if did == sym and z('load') not in d and z('load_stereo') in d else 'load'


def plan_loads(plan, cat, stock_costs, image_costs):
    """plan['load'] {defs id: {key: [old, new]}}: HX Edit counts a preset's DSP from each block's load (in %),
    the unit from Table 1 (in 1/100 %), and both agree for stock 3.80 up to HX Edit's rounding. Where the image's cost
    differs from stock (HXtra's extra costs, NAM on Xenomorph's preset id), the load moves by the same amount, so HX
    Edit keeps its rounding and never lets a preset through that the unit refuses; a model the image adds (the
    Metronome) gets its cost. plan['load_skipped'] {symbol or preset id: why}."""
    entries = sym_entries(cat)
    added = {a['pid']: a for a in plan['add'].values()}
    unknown = {pid: n for n, pid in plan.get('new_pids', {}).items() if pid not in stock_costs}
    want = {}
    for pid, cost in sorted(image_costs.items()):
        was = stock_costs.get(pid)
        if was == cost:
            continue
        if pid in added:
            a = added[pid]
            want.setdefault((a['did'], 'load'), {})[a['symbol']] = (None, round(cost / 100, 2))
            continue
        if pid >= len(entries):
            plan['load_skipped'][f'preset id {pid}'] = f'beyond Helix.sym ({len(entries)} entries)'
            continue
        sym = entries[pid][0]
        if pid in unknown:                       # Helix.sym has something else there: its load is not this model's
            plan['load_skipped'][unknown[pid]] = f'HX Edit has no entry for it (it takes preset id {pid} for {sym})'
            continue
        did, key = load_key(cat, sym)
        old = cat.defs_by_id[did].get(z(key)) if did else None
        if did is None:
            plan['load_skipped'][sym] = 'HX Edit does not know the model'
        elif old is None:
            plan['load_skipped'][sym] = 'HX Edit counts no DSP for it'
        else:
            new = old + (cost - was) / 100 if was is not None else cost / 100
            want.setdefault((did, key), {})[sym] = (old, round(new, 2))
    for (did, key), by_sym in want.items():
        news = {new for _, new in by_sym.values()}
        if len(news) > 1:
            for sym in by_sym:
                plan['load_skipped'][sym] = f'{did} {key}: variants would need different loads {sorted(news)}'
            continue
        old, new = next(iter(by_sym.values()))
        plan['load'].setdefault(did, {})[key] = [None if old is None else round(old, 4), new]


# ---------------------------------------------------------------- the plan

def plan_unhide(plan, cat, stock_listed, image_listed):
    """plan['unhide'] {catalog id: [preset ids]}: models stock lists in no browser list (it drops a preset with them) and
    HX Edit's catalog marks "hidden", which the image lists (tools/patch_transient_shaper.py): their entries lose
    "hidden", so HX Edit offers them as the unit does. Helix.sym's index is the preset id."""
    entries = sym_entries(cat)
    for pid in sorted(set(image_listed) - set(stock_listed)):
        if pid >= len(entries):
            continue
        did = cat.defs_id(entries[pid][0])
        if did and any(m.get('hidden') for _, m in cat.json_occ(did)):
            plan['unhide'].setdefault(did, []).append(pid)


def make_plan(stock, image, cat, labels_mode='own', pids=None, costs=None, shared='model', listed=None):
    """What to change, as a dict: per Helix.sym symbol its new list, per HelixModelDefs id the knobs to insert and
    where, per catalog id and occurrence the knob names to insert and where; skipped models with the reason.
    pids: (stock preset ids, {image model name: preset id}) to add the models only the image has (NEW_MODEL_PLACES).
    costs: (stock, image) {preset id: DSP cost} to set HX Edit's DSP loads (plan_loads).
    shared: 'model' gives a relabeled model's definition the image model's display types (shared_types), 'keep'
    relabels nothing (plan['kept']: the image's model shown as its donor), 'donor' relabels with the donor's types.
    listed: (stock, image) browser_pids, to show the models the image lists and stock hides (plan['unhide'])."""
    add = added_knobs(stock, image)
    learned = learn_display(stock, cat)
    plan = {'sym': {}, 'defs': {}, 'cat': {}, 'types': {}, 'skipped': {}, 'new_models': add.pop(None), 'models': {},
            'add': {}, 'relabel': {}, 'kept': {}, 'load': {}, 'load_skipped': {}, 'unhide': {}, 'gone': {}}
    if listed is not None:
        plan_unhide(plan, cat, *listed)
    if pids is not None:
        stock_pids, image_pids = pids
        entries = sym_entries(cat)
        by_name = {m['name']: m for m in image}
        st = {m['name']: m for m in stock}
        donor_at = {pid: st[n] for n, pid in stock_pids.items() if n in st and image_pids.get(n) != pid}
        for name in list(plan['new_models']):
            pid = image_pids.get(name)
            if name in NEW_MODEL_PLACES:
                e, why = new_model_plan(by_name[name], pid, set(stock_pids.values()), entries, cat, learned,
                                        labels_mode, plan['types'])
                target = plan['add']
            elif pid in donor_at and name in EXCHANGE and shared == 'model':
                e, gone, why = exchange_plan(by_name[name], pid, donor_at[pid], entries, cat, learned, labels_mode,
                                             plan['types'])
                target = plan['add']
                if e:
                    plan['gone'][name] = gone
            elif pid in donor_at:
                e, why = donor_plan(by_name[name], pid, donor_at[pid], entries, cat)
                target = plan['relabel']
            else:
                continue
            if e:
                target[name] = e
                plan['new_models'].remove(name)
            else:
                plan['skipped'][name] = why
        plan['new_pids'] = {n: image_pids[n] for n in plan['new_models'] if image_pids.get(n) is not None}
    by_def = {}
    for name, (sp, ip, extra) in add.items():
        names = cat.sym.get(name)
        did = cat.defs_id(name)
        why = None
        if names is not None:
            sp, ip, extra = as_listed(sp, ip, extra, names)
        if names is None or did is None:
            why = 'HX Edit does not know the model'
        elif len(names) != len(sp):
            why = f'HX Edit lists {len(names)} values, stock firmware {len(sp)}: positions unclear'
        else:
            new_names = [ip[i]['name'] for i in extra]
            taken = set(names) | set(cat.def_names(did))
            clash = [n for n in new_names if n in taken or new_names.count(n) > 1]
            if clash:
                why = f'name already used: {clash}'
        if why:
            plan['skipped'][name] = why
            continue
        rename = dict(zip([p['name'] for p in sp], names))          # Entry 3 name -> HX Edit's name of a stock knob
        plan['sym'][name] = [ip[i]['name'] if i in extra else rename[ip[i]['name']] for i in range(len(ip))]
        plan['models'][name] = {'stock': len(sp), 'patched': len(ip), 'new': [ip[i]['name'] for i in extra]}
        by_def.setdefault(did, {})[name] = (sp, ip, extra, rename)
    for did, variants in by_def.items():
        lists = {v: [ip[i]['name'] for i in extra] for v, (sp, ip, extra, _) in variants.items()}
        first = next(iter(variants.values()))
        if len({tuple(x) for x in lists.values()}) > 1:
            for v in variants:
                plan['skipped'][v] = f'variants of {did} get different knobs: {lists}'
                del plan['sym'][v], plan['models'][v]
            continue
        sp, ip, extra, rename = first
        dnames = cat.def_names(did)
        all_vars = [s for s in cat.sym if cat.defs_id(s) == did]
        stereo_only = all(v.endswith('Stereo') for v in variants) and any(v.endswith('Mono') for v in all_vars)
        after = set()                                   # HX Edit names of stock knobs after the first new one
        for v, (vsp, vip, vex, vre) in variants.items():
            after |= {vre[p['name']] for i, p in enumerate(vip) if i > vex[0] and i not in vex}
        at = next((k for k, n in enumerate(dnames) if n in after),
                  next((k for k, n in enumerate(dnames) if n.startswith('@')), len(dnames)))
        knobs = [ip[i] for i in extra]
        plan['defs'][did] = {'at': at, 'knobs': [def_entry(p, display_type(p, learned, cat, labels_mode, plan['types']),
                                                           stereo_only) for p in knobs]}
        # the edit view: per occurrence the variant it shows (subcategory Mono / Stereo, else the only one)
        for which, occ in (('bin', cat.bin_occ(did)), ('json', cat.json_occ(did))):
            for k, (sub, m) in enumerate(occ):
                var = did + sub if sub in SUFFIXES and did + sub in all_vars else (
                    all_vars[0] if len(all_vars) == 1 else None)
                if var is None:
                    var = next(iter(variants)) if len(variants) == len(all_vars) else None
                if var not in variants:
                    continue
                cur = [s_(next(iter(e))) for e in m[z('params') if which == 'bin' else 'params'] if isinstance(e, dict)]
                if len(cur) != len(m[z('params') if which == 'bin' else 'params']):
                    plan['skipped'].setdefault(var, 'edit view list is grouped; knobs not shown')
                    continue
                pos = next((j for j, n in enumerate(cur) if n in after), len(cur))
                plan['cat'].setdefault(did, {})[(which, k)] = {
                    'at': pos, 'names': [p['name'] for p in knobs],
                    'labels': [shown_label(p['name'], knob_name(p)) for p in knobs]}
    for name, r in list(plan['relabel'].items()):
        if r['did'] in plan['cat'] or r['did'] in plan['defs']:
            plan['skipped'][name] = f'{r["did"]} also gets new knobs: relabel and knob insert in one entry'
            del plan['relabel'][name]
    if shared not in SHARED_MODES:
        raise PatchError(f'shared mode {shared}: one of {", ".join(SHARED_MODES)}')
    if shared == 'keep':
        plan['kept'] = {name: r['donor'] for name, r in plan['relabel'].items()}
        plan['relabel'] = {}
    for name, r in plan['relabel'].items():
        r['shared_with'] = sorted(s for s in cat.sym if cat.defs_id(s) == r['did'] and s != r['symbol'])
        if shared == 'model':
            have = def_types(cat, r['did'])
            want = shared_types(by_name[name], entries[r['pid']][1], cat, learned, labels_mode, plan['types'])
            r['types'] = {k: [have.get(k), v] for k, v in want.items() if v and v != have.get(k)}
    if costs is not None:
        plan_loads(plan, cat, *costs)
    return plan


# ---------------------------------------------------------------- applying the plan

def apply_plan(plan, cat):
    """New file contents {file name: bytes or str} for the plan; nothing written."""
    out = {}
    # Helix.sym: only the lines of patched symbols change, and the entries of added models (by index: preset id)
    by_pid = {a['pid']: a for a in plan.get('add', {}).values()}
    index = iter(range(1 << 30))

    def sub(mt):
        i = next(index)
        sym = json.loads('"' + mt.group(2) + '"')
        if i in by_pid:
            a = by_pid[i]
            head = mt.group(1)[:mt.start(2) - mt.start(1)] + json.dumps(a['symbol'])[1:-1] + mt.group(1)[mt.end(2) - mt.start(1):]
            return head + ', '.join(json.dumps(n) for n in a['names']) + mt.group(4)
        if sym not in plan['sym']:
            return mt.group(0)
        return mt.group(1) + ', '.join(json.dumps(n) for n in plan['sym'][sym]) + mt.group(4)
    text = SYM_LINE.sub(sub, cat.sym_text)
    syms = json.loads(text)
    for a in by_pid.values():
        if syms[a['pid']] != {'symbol': a['symbol'], 'parameters': a['names']}:
            raise PatchError(f'Helix.sym: entry {a["pid"]} not written as planned')
    out['Helix.sym'] = text
    for a in plan.get('add', {}).values():
        d = a['def']
        cat.defs.append({z('params'): [{z(k): (z(v) if isinstance(v, str) else v) for k, v in e.items()}
                                       for e in d['params']] + a['own'],
                         **{z(k): (z(v) if isinstance(v, str) else v) for k, v in d.items() if k != 'params'}})
        cat.defs_by_id[a['did']] = cat.defs[-1]
        _place_list(cat.cat_bin, a, True)[z('models')].append(_zcat(a['model']))
    # HelixModelDefs.bin
    for did, d in plan['defs'].items():
        cat.def_params(did)[d['at']:d['at']] = [{z(k): (z(v) if isinstance(v, str) else v) for k, v in e.items()}
                                                for e in d['knobs']]
    for r in plan.get('relabel', {}).values():
        for q in cat.def_params(r['did']):
            k = s_(q[z('symbolicID')])
            if k in r.get('types', {}):
                q[z('displayType')] = z(r['types'][k][1])
    for did, keys in plan.get('load', {}).items():
        for key, (_, new) in keys.items():
            cat.defs_by_id[did][z(key)] = float(new)
    out['HelixModelDefs.bin'] = pack(cat.defs)
    # HX_ModelCatalog.bin
    for did, occ in plan['cat'].items():
        bo = cat.bin_occ(did)
        for (which, k), c in occ.items():
            if which == 'bin':
                bo[k][1][z('params')][c['at']:c['at']] = [_zcat({n: v}) for n, v in zip(c['names'], c['labels'])]
    for r in plan.get('relabel', {}).values():
        _relabel_obj(model_slots(cat.cat_bin, r['did'], True), r, True)
        if r.get('place'):
            _move_obj(cat.cat_bin, r, True)
    for r in plan.get('gone', {}).values():
        _drop_obj(cat.cat_bin, r, True)
    for did in plan.get('unhide', {}):
        for _, m in cat.bin_occ(did):
            m.pop(z('hidden'), None)
    out['HX_ModelCatalog.bin'] = pack(cat.cat_bin)
    # HX_ModelCatalog.json: the params block after the k-th '"id": "<did>",' of the text, regenerated in place
    text = cat.cat_text
    for did, occ in plan['cat'].items():
        jobs = sorted(((k, c) for (which, k), c in occ.items() if which == 'json'), key=lambda kc: -kc[0])
        heads = [h for h in (mt.start() for mt in re.finditer(re.escape(f'"id": {json.dumps(did)},'), text))
                 if _is_model(text, h)]
        if len(heads) != len(cat.json_occ(did)):
            raise PatchError(f'HX_ModelCatalog.json: {did} occurs {len(heads)} times in the text, '
                             f'{len(cat.json_occ(did))} times as a model')
        for k, c in jobs:
            text = _json_insert(text, heads[k], c)
    for r in plan.get('relabel', {}).values():
        text = _json_relabel(text, r)
        if r.get('place'):
            text = _json_move(text, r)
    for r in plan.get('gone', {}).values():
        text = _json_drop(text, r)
    want = json.loads(text)
    for a in plan.get('add', {}).values():
        new = _subcategory(want, *a['place'], False) is None
        _place_list(want, a, False)['models'].append(a['model'])
        text = _json_new_list(text, *a['place'], a['sid'], lambda ind, step: _json_model(a['model'], ind, step)) if new \
            else _json_append_model(text, *a['place'], a['model'])
    if json.loads(text) != want:
        raise PatchError('HX_ModelCatalog.json: added model not where planned')
    for did in plan.get('unhide', {}):
        text = _json_unhide(text, did)
    out['HX_ModelCatalog.json'] = text
    # HelixControls.json: own display types before the closing brace
    if plan.get('pad'):
        pad_def(cat)[z('max')] = len(plan['pad']) - 1
        out['HelixModelDefs.bin'] = pack(cat.defs)
        cat.controls_text = _json_control(cat.controls_text, PAD_TYPE, {'isDiscrete': True, 'format': plan['pad']})
        out['HelixControls.json'] = cat.controls_text
    if plan['types']:
        text = cat.controls_text.rstrip()
        if not text.endswith('}'):
            raise PatchError('HelixControls.json: unexpected end')
        add = ''.join(',\n  ' + json.dumps(k) + ': ' + json.dumps(v, indent=2).replace('\n', '\n  ')
                      for k, v in plan['types'].items() if k not in cat.controls)
        text = text[:-1].rstrip() + add + '\n}' + cat.controls_text[len(cat.controls_text.rstrip()):]
        json.loads(text)
        out['HelixControls.json'] = text
    return out


def _json_unhide(text, did):
    """The catalog text without the "hidden": true line of each model entry did (between its id and its params)."""
    want = json.loads(text)
    for _, m in Catalog.occurrences(want, did, False):
        m.pop('hidden', None)
    heads = [mt.start() for mt in re.finditer(re.escape(f'"id": {json.dumps(did)},'), text)]
    for h in reversed([h for h in heads if _is_model(text, h)]):
        end = text.index('"params"', h)
        mt = re.compile(r'\n[ \t]*"hidden": true,[ \t]*(?=\r?\n)').search(text, h, end)
        if mt:
            text = text[:mt.start()] + text[mt.end():]
    if json.loads(text) != want:
        raise PatchError(f'HX_ModelCatalog.json: "hidden" of {did} not removed as planned')
    return text


def _zcat(o):
    """A catalog value in HX_ModelCatalog.bin's form: strings NUL-terminated, null stays nil."""
    if isinstance(o, dict):
        return {z(k): _zcat(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_zcat(v) for v in o]
    return z(o) if isinstance(o, str) else o


def _json_close(text, at):
    """Index of the bracket that closes the one at text[at] (strings skipped)."""
    depth, i, in_str = 0, at, False
    while i < len(text):
        c = text[i]
        if in_str:
            if c == '\\':
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c in '[{':
            depth += 1
        elif c in ']}':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise PatchError('HX_ModelCatalog.json: unbalanced brackets')


def _place_list(o, a, binary):
    """The browser list of an added model (plan['add']), made with its id if HX Edit has none."""
    K = z if binary else (lambda k: k)
    sub = _subcategory(o, *a['place'], binary)
    if sub is None:
        sub = {K('name'): K(a['place'][1]), K('id'): a['sid'], K('models'): []}
        _subcategories(o, a['place'][0], binary).append(sub)
    return sub


def _json_model(model, ind, step):
    """A catalog entry's text, its lines indented by ind and step."""
    ent = lambda d: '{ ' + ', '.join(f'{json.dumps(k)}: {json.dumps(v)}' for k, v in d.items()) + ' }'
    rows = [ind + step * 2 + ('[ ' + ', '.join(ent(d) for d in e) + ' ]' if isinstance(e, list) else ent(e))
            for e in model['params']]
    return (ind + '{\n' + ''.join(f'{ind}{step}{json.dumps(k)}: {json.dumps(model[k])},\n' for k in ('id', 'name', 'image'))
            + f'{ind}{step}"params": [\n' + ',\n'.join(rows) + f'\n{ind}{step}]\n{ind}}}')


def _json_new_list(text, cname, sname, sid, body):
    """The text with a new browser list cname > sname behind the category's last one, laid out as that; body(indent, step)
    is its one entry's text."""
    target = _subcategories(json.loads(text), cname, False)
    hits = []
    for mt in re.finditer(re.escape(f'"name": {json.dumps(cname)},'), text):
        lb = text.find('[', text.find('"subcategories":', mt.end()))
        if lb >= 0 and json.loads(text[lb:_json_close(text, lb) + 1]) == target:
            hits.append(lb)
    if len(hits) != 1 or not target:
        raise PatchError(f'HX_ModelCatalog.json: subcategories of {cname} not found once')
    so, se = _json_entries(text, hits[0])[-1]
    sind = text[text.rfind('\n', 0, so) + 1:so]
    k = text.index('"name"', so)
    step = text[text.rfind('\n', 0, k) + 1:k][len(sind):]
    block = (f'{sind}{{\n{sind}{step}"name": {json.dumps(sname)},\n{sind}{step}"id": {sid},\n'
             f'{sind}{step}"models": [\n{body(sind + step * 2, step)}\n{sind}{step}]\n{sind}}}')
    return text[:se] + ',\n' + block + text[se:]


def _json_append_model(text, cname, sname, model):
    """The text with model appended to the list cname > sname, laid out as the entry before it."""
    obj = json.loads(text)
    target = _subcategory(obj, cname, sname, False)['models']
    hits = []
    for mt in re.finditer(re.escape(f'"name": {json.dumps(cname)},'), text):
        s = text.find(f'"name": {json.dumps(sname)},', mt.end())
        lb = text.find('[', text.find('"models":', s)) if s >= 0 else -1
        if lb >= 0 and json.loads(text[lb:_json_close(text, lb) + 1]) == target:
            hits.append(lb)
    if len(hits) != 1 or not target:
        raise PatchError(f'HX_ModelCatalog.json: list {cname} > {sname} not found once')
    i, first = hits[0] + 1, None
    while True:                                    # the list's entries, in order: the last one's span
        while text[i] in ' \t\r\n,':
            i += 1
        if text[i] == ']':
            break
        first, last = i, _json_close(text, i)
        i = last + 1
    line0 = text.rfind('\n', 0, first) + 1
    ind = re.match(r'[ \t]*', text[line0:]).group(0)
    inner = re.match(r'[ \t]*', text[text.find('\n', first) + 1:]).group(0)
    return text[:last + 1] + ',\n' + _json_model(model, ind, inner[len(ind):]) + text[last + 1:]


def _is_model(text, head):
    """A '"id": …' that opens a model: its "params" come before the next "id"."""
    p = text.find('"params": [', head)
    n = text.find('"id": ', head + 1)
    return p >= 0 and (n < 0 or p < n)


def _json_params(text, head, fn):
    """The text with the params block of the model at head rewritten as fn(entries), one entry per line as before."""
    at = text.index('"params": [', head) + len('"params": [')
    end = text.index(']', at)                       # entries are { "X": null } or { "X": "Label" }: no ']' inside
    body = text[at:end]
    lines = [ln for ln in body.split('\n') if ln.strip()]
    ents = json.loads('[' + body + ']')
    indent = lines[0][:len(lines[0]) - len(lines[0].lstrip())]
    close = body[len(body.rstrip()):]               # the line break and indent before ']'
    fmt = lambda e: indent + '{ ' + ', '.join(f'{json.dumps(k)}: {json.dumps(v)}' for k, v in e.items()) + ' }'
    if '\n' + ',\n'.join(fmt(e) for e in ents) + close != body:
        raise PatchError('HX_ModelCatalog.json: params block not in the expected form')
    return text[:at] + '\n' + ',\n'.join(fmt(e) for e in fn(ents)) + close + text[end:]


def _json_insert(text, head, c):
    new = [{n: v} for n, v in zip(c['names'], c['labels'])]
    return _json_params(text, head, lambda ents: ents[:c['at']] + new + ents[c['at']:])


def _relabel_obj(slots, r, binary):
    """The relabel of plan['relabel'] on the catalog object (json or bin form): the stubs that point to the donor's
    entry become copies of it, then the entry gets the new name and labels (keys unchanged)."""
    K = z if binary else (lambda k: k)
    w = r['where']['bin' if binary else 'json']
    if len(slots) != w['count']:
        raise PatchError(f'HX_ModelCatalog: {r["did"]} occurs {len(slots)} times, planned {w["count"]}')
    f = slots[w['full']]['m']
    orig = json.loads(json.dumps(f)) if not binary else unpack(pack(f))
    for k in w['stubs']:
        s = slots[k]
        s['parent'][s['i']] = json.loads(json.dumps(orig)) if not binary else unpack(pack(orig))
    f[K('name')] = K(r['name'])
    for e in f[K('params')]:
        (key,) = e.keys()
        if s_(key) in r['labels']:
            e[key] = K(r['labels'][s_(key)])


def _json_relabel(text, r):
    """The relabel as a text edit of HX_ModelCatalog.json: only the donor's entry and its stubs change."""
    want = json.loads(text)
    _relabel_obj(model_slots(want, r['did'], False), r, False)
    heads = [mt.start() for mt in re.finditer(re.escape(f'"id": {json.dumps(r["did"])},'), text)]
    w = r['where']['json']
    if len(heads) != w['count']:
        raise PatchError(f'HX_ModelCatalog.json: {r["did"]} occurs {len(heads)} times in the text, planned {w["count"]}')
    spans = []
    for h in heads:
        o = text.rfind('{', 0, h)
        if text[o + 1:h].strip():
            raise PatchError(f'HX_ModelCatalog.json: {r["did"]} not the first key of its entry')
        line0 = text.rfind('\n', 0, o) + 1
        if text[line0:o].strip():
            raise PatchError(f'HX_ModelCatalog.json: {r["did"]} entry not on a line of its own')
        spans.append((o, _json_close(text, o) + 1, text[line0:o]))
    fo, fc, find = spans[w['full']]
    full = text[fo:fc]
    edits = []
    for k in w['stubs']:
        so, sc, sind = spans[k]
        lines = full.split('\n')
        if not all(ln.startswith(find) for ln in lines[1:]):
            raise PatchError('HX_ModelCatalog.json: donor entry not indented as expected')
        edits.append((so, sc, '\n'.join([lines[0]] + [sind + ln[len(find):] for ln in lines[1:]])))
    n = full.index('"name": ')
    if n > full.index('"params": ['):
        raise PatchError('HX_ModelCatalog.json: donor entry has no name before its params')
    v0 = n + len('"name": ')
    _, v1 = json.JSONDecoder().raw_decode(full, v0)
    new = full[:v0] + json.dumps(r['name']) + full[v1:]
    new = _json_params(new, 0, lambda ents: [{k: r['labels'].get(k, v) for k, v in e.items()} for e in ents])
    edits.append((fo, fc, new))
    for o, c, t in sorted(edits, reverse=True):
        text = text[:o] + t + text[c:]
    if json.loads(text) != want:
        raise PatchError(f'HX_ModelCatalog.json: relabel of {r["did"]} not as planned')
    return text


def _take_obj(o, r, binary):
    """The relabeled entry, out of its list."""
    K = z if binary else (lambda k: k)
    shown = [x for x in model_slots(o, r['did'], binary) if K('params') in x['m'] and x['m'].get(K('name')) == K(r['name'])]
    if len(shown) != 1:
        raise PatchError(f'HX_ModelCatalog: {len(shown)} entries of {r["did"]} show "{r["name"]}"')
    x = shown[0]
    return x['parent'].pop(x['i'])


def _drop_obj(o, r, binary):
    """The donor's entry of plan['gone'] out of its list; stubs that point to it become copies of it."""
    _relabel_obj(model_slots(o, r['did'], binary), r, binary)
    _take_obj(o, r, binary)


def _move_obj(o, r, binary):
    """The relabeled entry out of its list into r['place'] (category > subcategory, made with its id if missing)."""
    K = z if binary else (lambda k: k)
    cname, sname, sid = r['place']
    m = _take_obj(o, r, binary)
    subs = _subcategories(o, cname, binary)
    sub = next((t for t in subs if t.get(K('name')) == K(sname)), None)
    if sub is None:
        sub = {K('name'): K(sname), K('id'): sid, K('models'): []}
        subs.append(sub)
    sub[K('models')].append(m)


def _json_entries(text, lb):
    """[(start, end)] of the entries of the JSON list whose '[' is at text[lb]."""
    out, i = [], lb + 1
    while True:
        while text[i] in ' \t\r\n,':
            i += 1
        if text[i] == ']':
            return out
        e = _json_close(text, i) + 1 if text[i] in '[{' else json.JSONDecoder().raw_decode(text, i)[1]
        out.append((i, e))
        i = e


def _json_take(text, r):
    """_take_obj as a text edit of HX_ModelCatalog.json: (the text without the entry, the entry's text, its indent)."""
    spans = []
    for mt in re.finditer(re.escape(f'"id": {json.dumps(r["did"])},'), text):
        o = text.rfind('{', 0, mt.start())
        c = _json_close(text, o) + 1
        e = json.loads(text[o:c])
        if 'params' in e and e.get('name') == r['name']:
            spans.append((o, c))
    if len(spans) != 1:
        raise PatchError(f'HX_ModelCatalog.json: {len(spans)} entries of {r["did"]} show "{r["name"]}"')
    o, c = spans[0]
    line0 = text.rfind('\n', 0, o) + 1
    ind = text[line0:o]
    if ind.strip():
        raise PatchError(f'HX_ModelCatalog.json: {r["did"]} entry not on a line of its own')
    entry = text[o:c]
    before = text[:line0].rstrip()
    if before.endswith(','):                       # not the first entry: drop it with the comma before it
        text = text[:len(before) - 1] + text[c:]
    else:                                          # the first: drop it with the comma after it, if any
        j = c
        while text[j] in ' \t\r\n':
            j += 1
        if text[j] == ',':
            text = text[:line0] + text[text.rfind('\n', 0, _json_skip(text, j + 1)) + 1:]
        else:
            text = text[:len(before)] + text[c:]
    return text, entry, ind


def _json_drop(text, r):
    """_drop_obj as a text edit of HX_ModelCatalog.json."""
    want = json.loads(text)
    _drop_obj(want, r, False)
    text = _json_take(_json_relabel(text, r), r)[0]
    if json.loads(text) != want:
        raise PatchError(f'HX_ModelCatalog.json: {r["symbol"]} not taken out as planned')
    return text


def _json_move(text, r):
    """_move_obj as a text edit of HX_ModelCatalog.json: the entry's lines leave its list and go, indented as
    there, into the subcategory (a new one laid out as the subcategory before it)."""
    want = json.loads(text)
    _move_obj(want, r, False)
    cname, sname, sid = r['place']
    text, entry, ind = _json_take(text, r)
    lines, entry = entry.split('\n'), json.loads(entry)
    obj = json.loads(text)
    if any(t.get('name') == sname for t in _subcategories(obj, cname, False)):
        text = _json_append_model(text, cname, sname, entry)
    else:
        if not all(ln.startswith(ind) for ln in lines[1:]):
            raise PatchError('HX_ModelCatalog.json: entry not indented as expected')
        text = _json_new_list(text, cname, sname, sid, lambda eind, _: '\n'.join([eind + lines[0]] + [eind + ln[len(ind):] for ln in lines[1:]]))
    if json.loads(text) != want:
        raise PatchError(f'HX_ModelCatalog.json: move of {r["did"]} to {cname} > {sname} not as planned')
    return text


def _json_skip(text, i):
    while text[i] in ' \t\r\n':
        i += 1
    return i


# ---------------------------------------------------------------- the app

def md5(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def layout(app):
    """'mac' for an HX Edit app bundle (catalog in Contents/Resources), 'win' for an HX Edit folder as Windows installs
    it (HX Edit.exe next to res/, which holds the same catalog files). Decided by the files, not by the system this
    runs on, so a Windows copy can be patched (and tested) anywhere."""
    if os.path.isfile(os.path.join(app, 'Contents', 'Resources', 'HelixModelDefs.bin')):
        return 'mac'
    if os.path.isfile(os.path.join(app, 'res', 'HelixModelDefs.bin')):
        return 'win'
    raise PatchError(f'{app}: not HX Edit (no Contents/Resources/HelixModelDefs.bin, no res/HelixModelDefs.bin)')


def resources(app):
    return os.path.join(app, 'Contents', 'Resources') if layout(app) == 'mac' else os.path.join(app, 'res')


def installed(app):
    """Is APP the installed HX Edit (patch a copy instead)?"""
    if layout(app) == 'win':
        return os.path.exists(os.path.join(app, WIN_UNINSTALLER))
    return os.path.realpath(app) == '/Applications/HX Edit.app'


def copy_app(src, dst):
    """Copy HX Edit SRC to DST: ditto on the Mac (keeps the bundle as it is), a plain copy of the folder on Windows
    without the uninstaller (it would remove the installed HX Edit)."""
    if os.path.exists(dst):
        raise PatchError(f'{dst} exists; --from makes a new copy')
    if layout(src) == 'mac':
        subprocess.run(['ditto', src, dst], check=True)
    else:
        shutil.copytree(src, dst, ignore=lambda d, names: [n for n in names if n == WIN_UNINSTALLER])


def require_stock(stock):
    """Raise unless STOCK is Line 6's own 3.80 file: a base with changes of its own (Unbound's for the Floor) hides them,
    so its models would be missing in the copy and nothing would say so (NAM A2 Lite, 2026-12-23)."""
    if md5(stock) not in STOCK_MD5:
        raise PatchError(f'--stock {os.path.basename(stock)} is not a 3.80.0 file from Line 6 (MD5 {md5(stock)}): take the '
                         'stock .hxf of the unit, also for a Floor build on Unbound\'s base')


def require_pair(stock, image):
    """Raise unless STOCK is Line 6's own file (require_stock) of the unit IMAGE is for."""
    require_stock(stock)
    ds, di = device_name(stock), device_name(image)
    if ds != di:
        raise PatchError(f'stock is a {ds} image, the build a {di} image: take the stock of the same unit')


def plan_inputs(stock, image):
    """make_plan's stock models, image models and preset ids, from the two .hxf."""
    require_pair(stock, image)
    sm, im = e3_models(stock), e3_models(image)
    return sm, im, (model_pids(stock, sm), model_pids(image, im))


def pad_labels(image):
    """The values IMAGE gives a preset's Guitar Pad ('Global', 'Off', 'On', '-12.0dB', ...), from its value texts in Entry 0
    (Instrument Level, tools/features/inst_level.py; on the Floor from its hooks); None for an image that leaves it as stock."""
    kp = _fw()
    l6 = kp.load_l6ia_from_any(image)[0]
    e0 = bytes(kp.get_entry_swapped(l6, 0))
    if _device(l6)['name'] == 'Helix Floor':
        segs = kp._parse_e0_segments(e0)
        at = [kp._e0_vaddr_to_foff(segs, va) for va in FLOOR_PAD_JUMPS]
        return [t.decode() for t in PAD_STOCK] + PAD_LEVELS if all(e0[a:a + 4] == FLOOR_PAD_JUMP for a in at) else None
    head = b''.join(t.ljust(PAD_TEXT_LEN, b'\0') for t in PAD_STOCK)
    level = re.compile(rb'([+-]\d+\.\d)dB\0+')
    at = -1
    while (at := e0.find(head, at + 1)) >= 0:      # stock may keep the three texts too: the ones with levels behind them
        out, i, last = [t.decode() for t in PAD_STOCK], at + len(head), None
        while (mt := level.fullmatch(e0[i:i + PAD_TEXT_LEN])) and (last is None or float(mt.group(1)) > last):    # rising: not
            last = float(mt.group(1))                                                       # the next table's levels
            out.append(mt.group(1).decode() + ' dB')
            i += PAD_TEXT_LEN
        if last is not None:
            return out
    return None


def pad_def(cat):
    """HX Edit's definition of a preset's Guitar Pad, a preset setting: a dict of HelixModelDefs' @global_params."""
    if '@global_params' in cat.defs_by_id:
        for q in cat.def_params('@global_params'):
            if s_(q[z('symbolicID')]) == '@guitarpad':
                return q
    return None


def plan_pad(plan, cat, image):
    """plan['pad']: the image's Guitar Pad values where they are not stock's."""
    labels = pad_labels(image)
    if not labels:
        return
    q = pad_def(cat)
    if q is None or s_(q[z('displayType')]) != PAD_TYPE or cat.controls.get(PAD_TYPE, {}).get('format') != [
            t.decode() for t in PAD_STOCK]:
        plan['skipped']['Guitar Pad'] = 'not in the expected form'
        return
    plan['pad'] = labels


def _json_control(text, name, value):
    """HelixControls.json with the entry NAME replaced by VALUE, every other line as it is."""
    heads = list(re.finditer(rf'^  {re.escape(json.dumps(name))}: ', text, re.M))
    if len(heads) != 1:
        raise PatchError(f'HelixControls.json: {name} occurs {len(heads)} times')
    at = heads[0].end()
    _, n = json.JSONDecoder().raw_decode(text[at:])
    new = text[:at] + json.dumps(value, indent=2).replace('\n', '\n  ') + text[at + n:]
    if json.loads(new) != json.loads(text) | {name: value}:
        raise PatchError(f'HelixControls.json: {name} not written as planned')
    return new


def takes_rows(image):
    """Does the unit with IMAGE take presets with blocks on both rows from HX Edit (KEEPS_SERIAL)?"""
    kp = _fw()
    return KEEPS_SERIAL in bytes(kp.get_entry_swapped(kp.load_l6ia_from_any(image)[0], 0))


def program(app):
    """The path of the copy's program: Contents/MacOS/HX Edit, on Windows HX Edit.exe."""
    return os.path.join(app, WIN_EXE if layout(app) == 'win' else PROGRAM)


def patch_rows(app, image, write=True):
    """Both block rows in the copy's program (hxedit_rows), for an image that takes them: 'both', or why the copy shows
    the top row only; None for an image without them. WRITE False: only say it."""
    if not takes_rows(image):
        return None
    path = program(app)
    if not os.path.isfile(path):
        return 'the program is not here (a setup page loaded before 2026-12-27 patches the catalog only: load it again)'
    import hxedit_rows                                # here: only a copy with HX Edit's program needs it
    with open(path, 'rb') as f:
        data = f.read()
    try:
        new, _, why = hxedit_rows.patch(data)
    except hxedit_rows.RowsError as e:
        return f'not a program this knows ({e})'
    if write:
        hxedit_rows.replace_file(path, new)
    left = {a: w for a, w in why.items() if w}
    if not left:
        return 'both'
    return ('both on ' + ', '.join(f'{a} ({hxedit_rows.WHERE[a]})' for a, w in why.items() if not w) + '; the top row '
            'only on ' + '; '.join(f'{a} ({hxedit_rows.WHERE[a]}): not a code this knows ({w})' for a, w in left.items()))


def keeps_names(image):
    """Does the unit with IMAGE keep its instruments' names in the global settings (src/m4/inst_names.s)?"""
    kp = _fw()
    return bool(INST_NAMES_CODE.search(bytes(kp.get_entry_swapped(kp.load_l6ia_from_any(image)[0], 0))))


def patch_names(app, image, write=True):
    """The instruments' names through Restore From Backup in the copy's program (hxedit_globals), for an image that has them:
    'kept', or why a restore loses them; None for an image without them. WRITE False: only say it."""
    if not keeps_names(image):
        return None
    path = program(app)
    if not os.path.isfile(path):
        return 'the program is not here (a setup page loaded before 2026-12-27 patches the catalog only: load it again)'
    import hxedit_globals
    from hxedit_rows import WHERE, RowsError, replace_file
    with open(path, 'rb') as f:
        data = f.read()
    try:
        new, why = hxedit_globals.patch(data)
    except RowsError as e:
        return f'not a program this knows ({e})'
    left = [f'{a} ({WHERE[a]}): {w}' for a, w in why.items() if w]
    if write and len(left) < len(why):
        replace_file(path, new)
    return 'not on ' + '; '.join(left) if left else 'kept'


def takes_six(image):
    """Does the unit with IMAGE answer a copy that asks the HX Stomp for six snapshots (src/m4/hxedit_snapshots.s's mark)?"""
    kp = _fw()
    return SIX_SNAPSHOTS in bytes(kp.get_entry_swapped(kp.load_l6ia_from_any(image)[0], 0))


def patch_snaps(app, image, write=True):
    """Six snapshots for the HX Stomp in the copy's program and menu bar (hxedit_snaps), for an image that answers them:
    'six', or where it is six and why three elsewhere; None for an image without them. WRITE False: only say it."""
    if not takes_six(image):
        return None
    import hxedit_snaps
    nib = os.path.join(resources(app), 'Base.lproj', 'MainMenu.nib') if layout(app) == 'mac' else None
    return hxedit_snaps.patch_copy(program(app), nib, write)


def snaps_untried(app, image):
    """patch's line on the six snapshots where no Mac of that kind ran them, or None: the program's x86_64 code, if it has
    them. Told by the program (hxedit_snaps.state), not by patch_snaps' text."""
    if layout(app) != 'mac' or not takes_six(image) or not os.path.isfile(program(app)):
        return None
    import hxedit_snaps
    from hxedit_rows import RowsError
    with open(program(app), 'rb') as f:
        data = f.read()
    try:
        six = hxedit_snaps.state(data).get('x86_64') is True
    except RowsError:
        return None
    return 'snapshots on x86_64 (Intel Mac, Rosetta): ran under Rosetta on a Mac with Apple silicon, not tried on an Intel Mac' if six else None


def check_snaps(app, image):
    """check's part for the snapshots: (problems, its line or None)."""
    import hxedit_snaps
    return hxedit_snaps.check(program(app), takes_six(image))


def names_state(app):
    """{arch: True (a restore keeps the names), False or why neither} of the copy's program; {} without one it can read."""
    path = program(app)
    if not os.path.isfile(path):
        return {}
    import hxedit_globals
    from hxedit_rows import RowsError
    with open(path, 'rb') as f:
        data = f.read()
    try:
        return hxedit_globals.state(data)
    except RowsError:
        return {}


def names_said(app, image):
    """check's line on the instruments' names, or None for an image without them or a copy without its program."""
    state = names_state(app)
    if not state or not keeps_names(image):
        return None
    if all(v is True for v in state.values()):
        return "instrument names: Restore From Backup brings them back"
    return "instrument names: Restore From Backup loses them; a new copy keeps them"


def read_note(app):
    """The copy's note (MARKER); {} without one. One that cannot be read says 'unfinished': the run that wrote it broke off."""
    mk = os.path.join(resources(app), MARKER)
    if not os.path.exists(mk):
        return {}
    try:
        with open(mk, encoding='utf-8') as f:
            note = json.load(f)
    except ValueError:                                    # no JSON, or no UTF-8
        note = None
    return note if isinstance(note, dict) else {'unfinished': True}


def write_note(app, note):
    """NOTE as the copy's note, whole or not at all."""
    from hxedit_rows import replace_file
    replace_file(os.path.join(resources(app), MARKER), json.dumps(note, indent=1).encode())


def half_patched(app, note):
    """Why the copy with NOTE is no finished one, or None. The signature seals the note, so the note is written first and says
    that it counts with a signature only ('signed'): a run killed between the two leaves a copy whose signature does not hold."""
    if note.get('unfinished'):
        return 'is half patched, an earlier run broke off'
    if note.get('signed') and layout(app) == 'mac' and sys.platform == 'darwin' and subprocess.run(
            ['codesign', '--verify', '--deep', app], capture_output=True).returncode:
        return 'is half patched or was changed since: its signature does not hold'
    return None


def check_names(app, image):
    """check's part for the names: a copy whose note says 'kept' has the change in every code."""
    if read_note(app).get('names') != 'kept' or not keeps_names(image):
        return []
    return [f'{MARKER} says the instrument names are kept, but {a} is not changed' for a, v in names_state(app).items() if v is not True]


def patch_settings(app, image, write=True):
    """The window "Global Settings" in the copy (hxedit_settings): 'shown', or why the copy has none. WRITE False: only say
    whether this computer can make it for this program."""
    if layout(app) == 'win' or sys.platform not in ('darwin', 'emscripten'):      # emscripten: the setup page
        return 'only a copy of the Mac\'s HX Edit gets it, made on a Mac or by the setup page'
    path = program(app)
    if not os.path.isfile(path):
        return 'the program is not here'
    import hxedit_settings
    try:
        if write:
            hxedit_settings.install(path, resources(app), image)
        else:
            hxedit_settings.prepared(path)
            hxedit_settings.catalog(image)
    except ImportError as e:
        return f'it needs the Python package {e.name} (pip install {e.name})'
    except hxedit_settings.SettingsError as e:
        return str(e)
    return 'shown'


def check_settings(app):
    """check's part for the window: a copy whose note says 'shown' has all of it."""
    if read_note(app).get('settings') != 'shown':
        return []
    import hxedit_settings
    return [] if hxedit_settings.installed(program(app), resources(app)) else [f'{MARKER} says it has the window Global Settings, but parts are missing']


def patch_app(app, image, stock, labels_mode='own', sign=True, log=print, name=None, shared='model', icon='make'):
    """Patch the copy APP for IMAGE and name it NAME (None: copy_name; brand_app, ICON as there). Returns the plan; a second call for
    the same image changes nothing."""
    res = resources(app)
    note = {'image': os.path.basename(image), 'image_md5': md5(image), 'labels': labels_mode, 'shared': shared}
    if os.path.exists(os.path.join(res, MARKER)):
        old = read_note(app)
        half = half_patched(app, old)
        if half:
            raise PatchError(f'{app} {half}: start from an unpatched copy')
        if all(old.get(k, 'donor' if k == 'shared' else None) == v for k, v in note.items()):
            log(f'{app}: already patched for this image; nothing to do')
            if old.get('rows') in (None, 'not on Windows yet') and takes_rows(image):   # Windows: before 2026-12-21
                log('! made before the patch showed both block rows: make a new copy for that')
            if 'slot_names' not in old and INDEX_TYPE in old.get('types', ()):              # before 2026-12-28
                log('! made before Model showed the capture\'s name: make a new copy for that')
            return None
        raise PatchError(f'{app} is patched for {old.get("image")} (--labels {old.get("labels")}, shared mode '
                         f'{old.get("shared", "donor")}): start from an unpatched copy')
    cat = Catalog(res)
    sm, im, pids = plan_inputs(stock, image)
    plan = make_plan(sm, im, cat, labels_mode, pids, (dsp_costs(stock), dsp_costs(image)), shared,
                     (browser_pids(stock), browser_pids(image)))
    plan_pad(plan, cat, image)
    import hxedit_irnames                                 # here, as the program's other changes: a page may lack it
    hxedit_irnames.plan_names(plan, im, program(app), INDEX_TYPE)
    files = apply_plan(plan, cat)
    from hxedit_rows import replace_file
    write_note(app, {**note, 'unfinished': True})         # until the last write below: a run that breaks off leaves this
    for n, data in files.items():
        replace_file(os.path.join(res, n), data if isinstance(data, bytes) else data.replace('\n', cat.eol.get(n, '\n')).encode('utf-8'))
    note['models'] = plan['models']
    note['added'] = {n: {'preset_id': a['pid'], 'replaces': a['replaces'], 'browser': ' > '.join(a['place'])}
                     for n, a in plan['add'].items()}
    note['relabeled'] = {n: {'preset_id': r['pid'], 'shown_on': r['symbol'], 'name': r['name'], 'labels': r['labels'],
                             'copies': len(r['where']['json']['stubs']),
                             'browser': ' > '.join(map(str, r['place'][:2])) if r.get('place') else None,
                             'display_types': r.get('types', {}), 'shared_with': r['shared_with']}
                         for n, r in plan['relabel'].items()}
    note['kept'] = plan['kept']
    note['unhidden'] = plan['unhide']
    note['skipped'] = plan['skipped']
    note['dsp_load'] = {f'{did} {key}': v for did, keys in plan['load'].items() for key, v in keys.items()}
    note['dsp_load_skipped'] = plan['load_skipped']
    note['types'] = sorted(plan['types'])
    note['guitar_pad'] = plan.get('pad')
    note['rows'] = plan['rows'] = patch_rows(app, image)             # first: it knows HX Edit.exe by its SHA-256
    note['names'] = plan['names'] = patch_names(app, image)
    hxedit_irnames.write(plan, program(app))
    note['slot_names'] = plan['slot_names']
    note['settings'] = plan['settings'] = patch_settings(app, image)
    note['snapshots'] = plan['snapshots'] = patch_snaps(app, image)
    if snaps_untried(app, image):
        log(snaps_untried(app, image))
    note['branded'] = brand_app(app, name or copy_name(image), log, icon)
    sign = sign and layout(app) == 'mac' and sys.platform == 'darwin'
    if sign:
        note['signed'] = True                             # the note counts with the signature only (half_patched)
    write_note(app, note)
    if sign:
        try:
            subprocess.run(['xattr', '-dr', 'com.apple.quarantine', app], check=False)
            subprocess.run(['codesign', '--force', '--deep', '-s', '-', app], check=True, capture_output=True)
            subprocess.run(['codesign', '--verify', '--deep', app], check=True, capture_output=True)
        except BaseException:
            write_note(app, {**note, 'unfinished': True})
            raise
    return plan


# ---------------------------------------------------------------- the copy's name and icon

def make_icon(app, icns, label=ICON_LABEL):
    """HX Edit's icon with a band reading LABEL, as an .icns (tools/hxedit_icon.js draws it with AppKit)."""
    with tempfile.TemporaryDirectory() as tmp:
        iconset = os.path.join(tmp, 'icon.iconset')
        subprocess.run(['osascript', '-l', 'JavaScript', os.path.join(_HERE, 'hxedit_icon.js'), app, iconset, label],
                       check=True, capture_output=True)
        subprocess.run(['iconutil', '-c', 'icns', iconset, '-o', icns], check=True, capture_output=True)


def make_icon_win(exe, ico, label=ICON_LABEL):
    """HX Edit's icon with a band reading LABEL, as an .ico (tools/hxedit_icon.ps1 draws it with Windows'
    System.Drawing)."""
    subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
                    os.path.join(_HERE, 'hxedit_icon.ps1'), exe, ico, label], check=True, capture_output=True)


def win_shortcuts(app, name=APP_NAME):
    """Where brand_win puts the copy's shortcut: in the copy and in the user's Start menu."""
    out = [os.path.join(app, name + '.lnk')]
    if os.environ.get('APPDATA'):
        out.append(os.path.join(os.environ['APPDATA'], 'Microsoft', 'Windows', 'Start Menu', 'Programs', name + '.lnk'))
    return out


def make_shortcut(lnk, exe, ico, name):
    """A Windows shortcut LNK that starts EXE in its folder, with the icon ICO (WScript.Shell, no extra module)."""
    cmd = ('$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:HXE_LNK); $s.TargetPath = $env:HXE_EXE; '
           '$s.WorkingDirectory = $env:HXE_DIR; $s.IconLocation = $env:HXE_ICO + \',0\'; '
           '$s.Description = $env:HXE_NAME; $s.Save()')
    env = dict(os.environ, HXE_LNK=lnk, HXE_EXE=exe, HXE_DIR=os.path.dirname(exe), HXE_ICO=ico, HXE_NAME=name)
    subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', cmd], check=True, capture_output=True,
                   env=env)


def brand_win(app, name=APP_NAME, log=print, icon='make'):
    """brand_app for a Windows copy. HX Edit.exe's resources stay as they are, so its window keeps the title HX Edit;
    the copy gets instead
      <ICON_FILE>.ico   HX Edit's icon with a band 'LoXtra' (make_icon_win; left out with a note if that fails)
      <name>.lnk        a shortcut with that icon, in the copy and in the Start menu (win_shortcuts)
    Both need Windows; patching a Windows copy elsewhere leaves them out with a note. ICON 'later': the setup page's
    installer makes them (web/hxedit-web.js). Returns what was changed."""
    if icon == 'later':
        return [f'icon {ICON_FILE}.ico and shortcut {name}.lnk (made by the installer)']
    if sys.platform != 'win32':
        log(f'! no icon and no shortcut: they are made on Windows (the copy starts as {WIN_EXE})')
        return []
    done = []
    exe, ico = os.path.join(app, WIN_EXE), os.path.join(app, ICON_FILE + '.ico')
    try:
        make_icon_win(exe, ico)
        done.append(f'icon {ICON_FILE}.ico')
    except (OSError, subprocess.CalledProcessError) as e:
        log(f'! no own icon ({e}): the shortcut takes HX Edit\'s')
        ico = exe
    for lnk in win_shortcuts(app, name):
        try:
            make_shortcut(lnk, exe, ico, name)
            done.append(f'shortcut {lnk}')
        except (OSError, subprocess.CalledProcessError) as e:
            log(f'! no shortcut {lnk} ({e})')
    return done


def brand_app(app, name=APP_NAME, log=print, icon='make'):
    """Give the copy its own name and icon, so it is never taken for HX Edit (a Windows copy: brand_win):
      Info.plist      CFBundleName (macOS shows it in the menu bar and Dock; HX Edit reads it, next to its window's
                      status texts) and CFBundleDisplayName; CFBundleIconFile to the copy's icon, without
                      CFBundleIconName (that would take the icon from Assets.car, HX Edit's own)
      MainMenu.nib    the app menu: HX Edit, About/Hide/Quit HX Edit (help items keep HX Edit's name: its manual)
      <ICON_FILE>.icns  HX Edit's icon with a band 'LoXtra' (make_icon; left out with a note if that fails)
    CFBundleIdentifier stays: macOS then never runs the copy and HX Edit at once (LSMultipleInstancesProhibited,
    one USB connection to the unit) and both keep HX Edit's settings. ICON 'later': no .icns here, Info.plist names it
    all the same (the setup page's installer draws it on the Mac, web/hxedit-web.js). Returns what was changed."""
    if layout(app) == 'win':
        return brand_win(app, name, log, icon)
    done = []
    info = os.path.join(app, 'Contents', 'Info.plist')
    if not os.path.exists(info):
        return done
    res = resources(app)
    if icon == 'later':
        icon = True
        done.append(f'icon {ICON_FILE}.icns (made by the installer)')
    else:
        icon = True
        try:
            make_icon(app, os.path.join(res, ICON_FILE + '.icns'))
            done.append(f'icon {ICON_FILE}.icns')
        except (OSError, subprocess.CalledProcessError) as e:
            icon = False
            log(f'! no own icon ({e}): the copy keeps HX Edit\'s')
    with open(info, 'rb') as f:
        raw = f.read()
    fmt = plistlib.FMT_BINARY if raw.startswith(b'bplist') else plistlib.FMT_XML
    pl = plistlib.loads(raw)
    pl['CFBundleName'] = pl['CFBundleDisplayName'] = name
    if icon:
        pl['CFBundleIconFile'] = ICON_FILE
        pl.pop('CFBundleIconName', None)
    from hxedit_rows import replace_file
    replace_file(info, plistlib.dumps(pl, fmt=fmt))
    done.append(f'Info.plist {name}')
    nib = os.path.join(res, 'Base.lproj', 'MainMenu.nib')
    if os.path.exists(nib):
        with open(nib, 'rb') as f:
            arch = plistlib.load(f)
        menu = {t.format(STOCK_NAME): t.format(name) for t in ('{}', 'About {}', 'Hide {}', 'Quit {}')}
        objs = arch.get('$objects', [])
        n = 0
        for i, o in enumerate(objs):
            if isinstance(o, str) and o in menu:
                objs[i] = menu[o]
                n += 1
        if n:
            replace_file(nib, plistlib.dumps(arch, fmt=plistlib.FMT_BINARY))
            done.append(f'MainMenu.nib {n} menu items')
    return done


def report(plan, log=print):
    groups = {}
    for name, m in plan['models'].items():
        groups.setdefault(tuple(m['new']), []).append(f"{name} {m['stock']}->{m['patched']}")
    for new, names in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        log(f'+ {", ".join(new)}  ({len(names)} models): {"; ".join(names)}')
    types = {}
    for d in plan['defs'].values():
        for e in d['knobs']:
            types.setdefault(e['symbolicID'], set()).add(e.get('displayType'))
    log('display types: ' + ', '.join(f'{k} {"/".join(sorted(map(str, v)))}' for k, v in types.items()))
    if plan['types']:
        log('own types: ' + ', '.join(f'{k} {v["format"]}' for k, v in plan['types'].items()))
    for name, why in plan['skipped'].items():
        log(f'! not patched: {name}: {why}')
    for name, a in plan['add'].items():
        log(f'+ model {name} as preset id {a["pid"]} (was {a["replaces"]} in Helix.sym), browser '
            f'{" > ".join(a["place"])}: {", ".join(a["names"])}')
    for name, r in plan.get('gone', {}).items():
        log(f'~ {r["symbol"]} out of the browser: the unit has {r["name"]} in its place')
    for name, r in plan.get('relabel', {}).items():
        log(f'~ model {name} on {r["donor"]}\'s preset id {r["pid"]} ({r["symbol"]}): shown as "{r["name"]}" '
            f'({r["sub"] or "its entry"}{", moved to " + " > ".join(map(str, r["place"][:2])) if r.get("place") else ""}), knobs ' + ', '.join(f'{k} "{v}"' for k, v in r['labels'].items())
            + (f'; {len(r["where"]["json"]["stubs"])} other list(s) keep {r["did"]}' if r['where']['json']['stubs'] else ''))
        if r.get('types'):
            log(f'~ {r["did"]} shows {name}\'s values: '
                + ', '.join(f'{r["labels"].get(k, k)} {a} -> {b}' for k, (a, b) in r['types'].items())
                )
        elif r.get('shared_with'):
            log(f'~ {name}\'s values shown as {r["donor"]}\'s')
        if r.get('shared_with'):
            log(f'~ {", ".join(r["shared_with"])} share(s) the definition: HX Edit shows such blocks as "{r["name"]}" '
                f'too (--keep-xenomorph keeps {r["donor"]})')
        for w in r['warn']:
            log(f'! {name}: {w}')
    if plan.get('pad'):
        log(f"~ Guitar Pad of a preset: {', '.join(plan['pad'][:4])} ... {plan['pad'][-1]} ({len(plan['pad'])} values)")
    for did, pids in plan.get('unhide', {}).items():
        log(f'+ {did} shown in the browser (preset id {", ".join(map(str, pids))}; HX Edit hides it for stock)')
    for name, donor in plan.get('kept', {}).items():
        log(f'= model {name} on {donor}\'s preset id: shown as {donor} (--keep-xenomorph), as stock HX Edit does')
    if plan['new_models']:
        log(f'! models HX Edit has no entry for (not patched): {", ".join(plan["new_models"])}')
    moves = {}
    for did, keys in plan.get('load', {}).items():
        for key, (old, new) in keys.items():
            d = 'new' if old is None else f'{new - old:+.2f} %'
            moves.setdefault(d, []).append(f'{did}{" stereo" if key == "load_stereo" else ""} {new:g}')
    for d, items in sorted(moves.items(), key=lambda kv: -len(kv[1])):
        log(f'~ DSP load {d} ({len(items)}): ' + ', '.join(items))
    for name, why in plan.get('load_skipped', {}).items():
        log(f'! DSP load of {name} not changed: {why}')
    rows = plan.get('rows')
    if rows == 'both':
        log('+ both block rows shown and edited (More Blocks)')
    elif rows and rows.startswith('both on '):
        log(f'+ More Blocks: {rows}')
    elif rows:
        log(f'! More Blocks: the copy shows the top row only: {rows}')
    if plan.get('names') == 'kept':
        log('+ Restore From Backup brings the instrument names back (Instrument Level)')
    elif plan.get('names'):
        log(f'! Instrument Level: Restore From Backup loses the instrument names: {plan["names"]}')
    if plan.get('slot_names'):
        import hxedit_irnames
        log(hxedit_irnames.said(plan))
    if plan.get('settings') == 'shown':
        log('+ window Global Settings, with HXtra\'s settings')
    elif plan.get('settings'):
        log(f'! no window Global Settings: {plan["settings"]}')
    if plan.get('snapshots'):
        log(('+' if plan['snapshots'].startswith('six') else '!') + f' HX Edit snapshots: {plan["snapshots"]}')


def check_rows(app, image):
    """check's part for the block rows: a program that writes both rows needs an image that takes them."""
    path = program(app)
    if not os.path.isfile(path):
        return []
    state = rows_state(path)
    if True in state.values() and not takes_rows(image):
        return ['HX Edit writes both block rows, the image does not take them']
    if read_note(app).get('rows') == 'both':            # a copy made before the x86_64 code had it: make a new one
        return [f'{MARKER} says both block rows, but {_rows_why(a, v)}' for a, v in state.items() if v is not True]
    return []


def check_slot_names(app, cat):
    """check's part for a float knob that shows the names of the unit's slots (hxedit_irnames): the program has to know it."""
    import hxedit_irnames
    floats = [f'{did} {s_(q[z("symbolicID")])}' for did in cat.defs_by_id for q in cat.def_params(did)
              if s_(q.get(z('displayType'))) == hxedit_irnames.IR_SELECT and q.get(z('valueType')) == 1]
    return hxedit_irnames.problems(floats, program(app))


def rows_state(path):
    """{arch: True (both rows), False (the top row only) or why neither} for each code of the program at PATH
    (hxedit_rows.has_both); {'program': why} for one with neither."""
    import hxedit_rows
    with open(path, 'rb') as f:
        data = f.read()
    try:
        if hxedit_rows._pe(data):                       # known by its SHA-256: without the names' types (patch_names)
            import hxedit_globals                       # and the slots' names (hxedit_irnames)
            import hxedit_irnames
            data = hxedit_irnames.undo_win(data)
            if True in hxedit_globals.state(data).values():
                data = hxedit_globals.patch(data, undo=True)[0]
        return hxedit_rows.has_both(data)
    except hxedit_rows.RowsError as e:
        return {'program': str(e)}


def _rows_why(arch, v):
    import hxedit_rows
    where = f'{arch} ({hxedit_rows.WHERE[arch]})' if arch in hxedit_rows.WHERE else 'the program'
    return f'{where} shows the top row only' if v is False else f'{where} is neither HX Edit\'s nor fully patched ({v})'


def rows_said(app):
    """check's line on the block rows of the copy's program, per code (Apple silicon, Intel), or None without one."""
    path = program(app)
    if not os.path.isfile(path):
        return None
    state = rows_state(path)
    if True not in state.values():
        return 'block rows: the top row only'
    import hxedit_rows
    return 'block rows: both on ' + ', '.join(f'{a} ({hxedit_rows.WHERE[a]})' for a, v in state.items() if v is True) + ''.join(
        f'; {_rows_why(a, v)}' for a, v in state.items() if v is not True)


def check_labels(where, m, binary, knobs):
    """Problems if the catalog entry m shows new knobs under another name than knob_name (copies patched before
    2026-12-27 had no labels: HX Edit showed the symbol, "DIBlend")."""
    have = {s_(k): s_(v) for e in m[z('params') if binary else 'params']
            for d in (e if isinstance(e, list) else [e]) for k, v in d.items()}       # a list: a synced pair's group
    off = {p['name']: (have.get(p['name']), shown_label(p['name'], knob_name(p))) for p in knobs}
    off = {k: v for k, v in off.items() if v[0] != v[1]}
    return [f'{where}: knob labels (copy, image) {off}'] if off else []


def check(app, image, stock):
    """Problems of a patched copy against the image it is meant for (empty list: it fits). Per model the image
    changes: HX Edit names as many values as the image has, the new knobs at the image's places; per model it
    leaves alone: as many as stock. The edit view lists the new knobs in the subcategory of their variant only."""
    require_pair(stock, image)
    note = read_note(app)
    half = half_patched(app, note)
    if half:                                              # no more than that: a part may be missing
        return [f'the copy {half}: start from an unpatched copy']
    cat = Catalog(resources(app))
    st = {m['name']: m for m in e3_models(stock)}
    add = added_knobs(list(st.values()), e3_models(image))
    add.pop(None)
    bad = check_rows(app, image) + check_names(app, image) + check_settings(app)
    for name, names in cat.sym.items():
        if name not in st:
            continue
        if name in add:
            sp, ip, extra = add[name]
            sp, ip, extra = as_listed(sp, ip, extra, stock_listed(names, ip, extra))
            if len(names) != len(ip) or any(names[i] != ip[i]['name'] for i in extra):
                bad.append(f'{name}: Helix.sym {names}, image {[p["name"] for p in ip]}')
        elif name in note.get('models', {}):     # the counts can agree by chance (Output: a stock param HX Edit leaves out)
            bad.append(f'{name}: the copy has {note["models"][name]["new"]}, the image does not')
        elif len(names) != len(st[name]['params']) and any(n not in [p['name'] for p in st[name]['params']]
                                                            for n in names):
            bad.append(f'{name}: Helix.sym has names stock does not: {names}')
    for did in {cat.defs_id(n) for n in add}:
        if did is None:
            continue
        variants = [s for s in cat.sym if cat.defs_id(s) == did]
        for which, occ in (('bin', cat.bin_occ(did)), ('json', cat.json_occ(did))):
            for sub, m in occ:
                shown = [s_(next(iter(e))) for e in m[z('params') if which == 'bin' else 'params'] if isinstance(e, dict)]
                var = did + sub if sub in SUFFIXES and did + sub in variants else (variants[0] if len(variants) == 1 else None)
                if var is None:
                    continue
                want = [add[var][1][i]['name'] for i in add[var][2]] if var in add else []
                if var in add and not all(n in shown for n in want):
                    bad.append(f'{did} ({which}, {sub}): edit view lacks {[n for n in want if n not in shown]}')
                elif var in add:
                    bad += check_labels(f'{did} ({which}, {sub})', m, which == 'bin',
                                        [add[var][1][i] for i in add[var][2]])
                if var not in add and any(n in shown for v in variants if v in add
                                          for n in [add[v][1][i]['name'] for i in add[v][2]]):
                    bad.append(f'{did} ({which}, {sub}): edit view shows knobs {var} does not have')
    # models only the image has: Helix.sym at their preset id, a definition, a browser entry
    image_models = {m['name']: m for m in e3_models(image)}
    pids = model_pids(image, list(image_models.values()))
    entries = sym_entries(cat)
    for name in NEW_MODEL_PLACES:
        m = image_models.get(name)
        if m is None or name in st or pids.get(name) is None:
            continue
        pid, names = pids[name], [p['name'] for p in m['params']]
        base = next((name[:-len(s)] for s in SUFFIXES if name.endswith(s)), name)
        sym = new_model_symbol(name)
        if pid >= len(entries) or entries[pid] != (sym, names):
            bad.append(f'{name}: Helix.sym[{pid}] is {entries[pid] if pid < len(entries) else None}, '
                       f'want {(sym, names)}')
        if cat.defs_id(sym) != base or cat.def_names(base)[:len(names)] != names:
            bad.append(f'{name}: no HelixModelDefs entry {base} with its knobs')
        if not cat.json_occ(base) or not cat.bin_occ(base):
            bad.append(f'{name}: not in the block browser')
        like = cat.defs_by_id.get(NEW_MODEL_PLACES[name][2])         # a knob it has too is labeled as there
        theirs = {s_(p[z('symbolicID')]) for p in like[z('params')]} if like else set()
        for which, occ in (('bin', cat.bin_occ(base)), ('json', cat.json_occ(base))):
            for sub, mm in occ:
                bad += check_labels(f'{base} ({which}, {sub})', mm, which == 'bin',
                                    [p for p in m['params'] if p['name'] not in theirs])
    # models only the image has on a stock model's preset id, which the image gives that model no more (NAM on
    # Xenomorph Fuzz Mono): the donor's entry relabeled, no other list pointing to it
    stock_pids = model_pids(stock, list(st.values()))
    donor_at = {pid: st[n] for n, pid in stock_pids.items() if n in st and pids.get(n) != pid}
    foreign = set()                              # preset ids of models nothing here knows: the copy shows something else
    for name in image_models:
        pid = pids.get(name)
        if name not in st and name not in NEW_MODEL_PLACES and pid is not None and pid not in donor_at:
            foreign.add(pid)
            bad.append(f'{name}: the image has it at preset id {pid}, HX Edit has no entry for it'
                       + (f' (it takes the id for {entries[pid][0]})' if pid < len(entries) else ''))
    mode = note.get('shared', 'donor')
    for name, m in image_models.items():
        if name in st or name in NEW_MODEL_PLACES or pids.get(name) not in donor_at:
            continue
        if mode == 'keep':                       # --keep-xenomorph: no catalog entry shows the image's model
            shown = m.get('displayName') or name
            if any(s_(s['m'].get(K('name'))) == shown for which, K in (('json', lambda k: k), ('bin', z))
                   for s in model_slots(cat.cat_bin if which == 'bin' else cat.cat_json,
                                        cat.defs_id(entries[pids[name]][0]) or '', which == 'bin')):
                bad.append(f'{name}: shown as "{shown}" although the copy keeps {donor_at[pids[name]]["name"]}')
            continue
        if mode == 'model' and name in EXCHANGE:
            bad += _check_exchange(cat, m, pids[name], entries, donor_at[pids[name]]['name'])
            continue
        if name in DONOR_PLACES:
            bad += _check_moved(cat, m, pids[name], entries, DONOR_PLACES[name])
            continue
        r, why = donor_plan(m, pids[name], donor_at[pids[name]], entries, cat)
        if r is None:
            bad.append(f'{name}: shown as {donor_at[pids[name]]["name"]} ({why})')
            continue
        for which in ('json', 'bin'):
            K = z if which == 'bin' else (lambda k: k)
            slots = model_slots(cat.cat_bin if which == 'bin' else cat.cat_json, r['did'], which == 'bin')
            f = slots[r['where'][which]['full']]['m']
            shown = {s_(k): s_(v) for e in f[K('params')] for k, v in e.items()}
            if s_(f[K('name')]) != r['name'] or any(shown.get(k, v) != v for k, v in r['labels'].items()):
                bad.append(f'{name} ({which}): {r["did"]} shows "{s_(f[K("name")])}" {shown}, '
                           f'image "{r["name"]}" {r["labels"]}')
            if r['where'][which]['stubs']:
                bad.append(f'{name} ({which}): {len(r["where"][which]["stubs"])} other list(s) point to the '
                           f'{r["sub"]} entry of {r["did"]}')
            if any('params' in s['m'] or z('params') in s['m'] for k, s in enumerate(slots)
                   if k != r['where'][which]['full'] and s_(s['m'].get(K('name'))) == r['name']):
                bad.append(f'{name} ({which}): another entry of {r["did"]} shows "{r["name"]}" too')
    # the relabeled model's values on the donor's definition (default; copies patched before 2026-12-02: donor's)
    if mode == 'model':
        learned = learn_display(list(st.values()), cat)
        for name, m in image_models.items():
            if name in st or name in NEW_MODEL_PLACES or name in EXCHANGE or pids.get(name) not in donor_at:
                continue
            sym, names = entries[pids[name]]
            did = cat.defs_id(sym)
            if did is None:
                continue
            have = def_types(cat, did)
            import hxedit_irnames
            want = hxedit_irnames.as_planned(shared_types(m, names, cat, learned, note.get('labels', 'own'), {}), have, INDEX_TYPE)
            off = {k: (have.get(k), v) for k, v in want.items() if v and have.get(k) != v}
            if off:
                bad.append(f'{name}: {did} display types (copy, image) {off}')
    # a preset's Guitar Pad: as many values as the image's
    labels = pad_labels(image) or [t.decode() for t in PAD_STOCK]
    q = pad_def(cat)
    if q is not None and (q[z('max')] != len(labels) - 1 or cat.controls[PAD_TYPE]['format'] != labels):
        bad.append(f'Guitar Pad: HX Edit has values up to {q[z("max")]}, the image up to {len(labels) - 1}')
    if installed(app):
        bad.append(f'{app} is the installed HX Edit: patch a copy (--from)')
    info = os.path.join(app, 'Contents', 'Info.plist')
    if os.path.exists(info):
        with open(info, 'rb') as f:
            if plistlib.load(f).get('CFBundleName') == STOCK_NAME:
                bad.append(f'Info.plist: the copy is called {STOCK_NAME} (patch names it {copy_name(image)})')
    # DSP load: where the image's cost differs from stock, HX Edit counts at least what the unit reserves
    sc = dsp_costs(stock)
    for pid, cost in sorted(dsp_costs(image).items()):
        if sc.get(pid) == cost or pid >= len(entries) or pid in foreign:
            continue
        did, key = load_key(cat, entries[pid][0])
        v = cat.defs_by_id[did].get(z(key)) if did else None
        if v is not None and v * 100 < cost - 1.5:
            bad.append(f'{entries[pid][0]}: HX Edit counts {v:.2f} % DSP, the unit {cost / 100:.2f} %')
    # models the image lists and stock hides: shown (no "hidden" in either catalog file)
    probe = {'unhide': {}}
    plan_unhide(probe, cat, browser_pids(stock), browser_pids(image))
    for did in probe['unhide']:
        bad.append(f'{did}: the image lists it, HX Edit\'s catalog hides it')
    new = browser_pids(image) - browser_pids(stock)
    for did in {cat.defs_id(e[0]) for pid, e in enumerate(entries) if pid in new} - {None}:
        if any(m.get(z('hidden')) for _, m in cat.bin_occ(did)):
            bad.append(f'{did}: the image lists it, HX_ModelCatalog.bin hides it')
    bad += check_slot_names(app, cat)
    return bad


def _check_exchange(cat, m, pid, entries, donor):
    """Problems of the own entry of model m of EXCHANGE at its preset id: symbol, knob keys, definition, one browser entry
    with its labels, and the donor's variant in no list."""
    did, x = EXCHANGE[m['name']][0], exchange_model(m)
    names, sym = [p['name'] for p in x['params']], did + 'Mono'
    if pid >= len(entries) or entries[pid] != (sym, names):
        return [f'{m["name"]}: Helix.sym[{pid}] is {entries[pid] if pid < len(entries) else None}, want {(sym, names)}: '
                'make a new copy (its presets do not move between HX Stomp and Helix Floor)']
    bad = []
    d = cat.defs_by_id.get(did)
    if d is None or cat.def_names(did)[:len(names)] != names or not d.get(z('mono')) or d.get(z('stereo')):
        bad.append(f'{m["name"]}: no mono HelixModelDefs entry {did} with its knobs')
    theirs = next(s for s in SUFFIXES if donor.endswith(s))
    for which, occ, old in (('json', cat.json_occ(did), cat.json_occ(donor[:-len(theirs)])),
                            ('bin', cat.bin_occ(did), cat.bin_occ(donor[:-len(theirs)]))):
        if [s for s, _ in occ] != [DONOR_PLACES[m['name']][1]]:
            bad.append(f'{m["name"]} ({which}): in the browser lists {[s for s, _ in occ]}')
        for sub, mm in occ:
            bad += check_labels(f'{did} ({which}, {sub})', mm, which == 'bin', x['params'])
        if theirs in [s for s, _ in old]:
            bad.append(f'{m["name"]} ({which}): {donor} still listed, which the unit has no more')
    return bad


def _check_moved(cat, m, pid, entries, place):
    """Problems of a donor entry that should show model m in place (DONOR_PLACES): there once with m's name and
    labels, nowhere else as m or as the donor's variant, and no list pointing to a subcategory without it."""
    cname, sname = place
    if pid >= len(entries) or cat.defs_id(entries[pid][0]) is None:
        return [f'{m["name"]}: HX Edit does not know preset id {pid}']
    sym, names = entries[pid]
    did = cat.defs_id(sym)
    sub = next((x for x in SUFFIXES if sym.endswith(x)), None)
    name = m.get('displayName') or m['name']
    labels = {names[i]: p['displayName'] or p['name'] for i, p in enumerate(m['params']) if i < len(names)}
    bad = []
    for which in ('json', 'bin'):
        K = z if which == 'bin' else (lambda k: k)
        slots = model_slots(cat.cat_bin if which == 'bin' else cat.cat_json, did, which == 'bin')
        full = lambda x: K('params') in x['m']
        here = [x for x in slots if x['cat'] == cname and x['sub'] == sname and full(x)]
        if len(here) != 1:
            bad.append(f'{m["name"]} ({which}): {len(here)} entries of {did} in {cname} > {sname}')
        else:
            f = here[0]['m']
            shown = {s_(k): s_(v) for e in f[K('params')] for k, v in e.items()}
            if s_(f[K('name')]) != name or any(shown.get(k, v) != v for k, v in labels.items()):
                bad.append(f'{m["name"]} ({which}): {cname} > {sname} shows "{s_(f[K("name")])}" {shown}, '
                           f'image "{name}" {labels}')
        for x in slots:
            if here and x is here[0]:
                continue
            if full(x) and s_(x['m'].get(K('name'))) == name:
                bad.append(f'{m["name"]} ({which}): {x["cat"]} > {x["sub"]} shows "{name}" too')
            elif full(x) and sub is not None and x['sub'] == sub:
                bad.append(f'{m["name"]} ({which}): {x["cat"]} > {x["sub"]} still lists {did}, which the unit has '
                           f'no more (preset id {pid} is {name})')
            elif not full(x) and not any(full(y) and y['cat'] == x['cat'] and y['sid'] == x['m'].get(K('use_subcategory'))
                                         for y in slots):
                bad.append(f'{m["name"]} ({which}): {x["cat"]} > {x["sub"]} points to a list without {did}')
    return bad


# ---------------------------------------------------------------- probe on the unit

def probe_cases(stock, image, all_models=False, prefer=None):
    """One model per kind of change (the same new knobs, mono or stereo, at the end or before hidden ones), or all:
    [(name, patched values, stock values)], values typed (float, int, bool) and at their defaults. prefer(name):
    within a kind of change, take the first model it accepts (e.g. one whose block kind is known), else the first."""
    add = added_knobs(stock, image)
    add.pop(None)
    groups = {}
    for name, (sp, ip, extra) in add.items():
        key = (tuple(ip[i]['name'] for i in extra), name.endswith('Stereo'), extra[-1] == len(ip) - 1)
        groups.setdefault(key, []).append(name)
    pick = [n for names in groups.values()
            for n in (names if all_models else [next((x for x in names if prefer and prefer(x)), names[0])])]
    return [(n, [value_of(p, 'default') for p in add[n][1]], [value_of(p, 'default') for p in add[n][0]])
            for n in add if n in pick]


def fmt_value(v):
    return 'true' if v is True else 'false' if v is False else str(v) if isinstance(v, int) else repr(float(v))


def factory_blocks(stock, pids):
    """{preset id: (block kind, values)} of the first block of each model in the stock factory presets (hx_ctl
    reads them from the stock image); models no factory preset holds are missing (pass their kind with --kind)."""
    import hx_ctl
    out = {}
    for pid in pids:
        k, v = hx_ctl.find_kind_and_params({0: {22: []}}, pid, factory=stock)
        if k is not None:
            out[pid] = (k, v)
    return out


def preset_count(model):
    """Body key 3 of a block (the count the unit checks): Entry 3 presetParamCount, else the number of params.
    It leaves out hidden params a preset does not count (Killer Z, Bronze Master: Smart)."""
    c = model.get('meta', {}).get('presetParamCount')
    return int(c) if c else len(model['params'])



def block_values(values, stock_model, factory_values, model=None):
    """The values list of a block: the Entry 3 values of `model` (default: stock_model) without the params a preset
    does not store (slot >= 10000; HX Edit writes Killer Z as 8 values, seen 2026-11-27), then what the factory
    block carries past the stored stock params (FX Loop: a trailing bool, delays and reverbs: one value more)."""
    model = model or stock_model
    kept = [v for v, p in zip(values, model['params']) if p.get('slot', 0) < PRESET_HIDDEN_SLOT]
    stored = sum(p.get('slot', 0) < PRESET_HIDDEN_SLOT for p in stock_model['params'])
    tail = list(factory_values[stored:]) if factory_values else []
    return kept + tail


OUTPUT_MODEL = 'HelixStomp_AppDSPFlowOutputMain'     # path A's Output block to Main
OUTPUT_INDEX = 9                # its fixed place in preset[0][22]: no slot block, no preset id, no block kind
OUTPUT_TYPE, OUTPUT_MAIN = 1, 1  # entry key 19, body key 6 (all 121 factory preset block lists of the Stomp)


def output_entry(values, count):
    """The preset entry of path A's Output to Main: the first `count` values, as the unit stores them (stock Pan
    and Level; with DI Blend and DI Delay also the nameless select before them)."""
    vals = list(values[:count])
    return {19: OUTPUT_TYPE, 20: {6: OUTPUT_MAIN, 7: {2: len(vals), 3: len(vals), 4: vals}}}


def output_test_values(model, stock_model):
    """The Output's values for the probe: stock ones at their defaults, each added number a quarter up its range
    (DI Blend -87 dB, not heard). The unit fills an Output with its own defaults and reads them back, so defaults
    would look accepted even from a build that ignored them."""
    out = []
    for i, p in enumerate(model['params']):
        v, lo, hi = (value_of(p, w) for w in ('default', 'min', 'max'))
        new = i >= len(stock_model['params'])
        out.append(type(v)(lo + (hi - lo) / 4) if new and type(v) in (int, float) else not v if new else v)
    return out


def same_values(got, sent):
    return got is not None and len(got) == len(sent) and all(
        (x == y) if isinstance(y, bool) else abs(float(x) - float(y)) < 1e-4 for x, y in zip(got, sent))


MAX_WRITES = 60                 # preset writes per run of the probe; hx_ctl also counts those since the unit's start
CASE_WRITES = 2                 # a case writes once, a refused one again with the stock knobs


class NotReached:
    """The result of a case the write limit left out, neither accepted nor dropped; case is its number."""

    def __init__(self, case):
        self.case = case

    def __bool__(self):
        return False


class WriteBudget:
    """Counts preset writes against a limit."""

    def __init__(self, limit):
        self.limit, self.used = limit, 0

    def has(self, n):
        return self.used + n <= self.limit

    def spend(self):
        if not self.has(1):
            raise PatchError(f'the limit of {self.limit} preset writes is reached')
        self.used += 1


def block_kinds(cats, stock_cats, known):
    """{preset id: block kind}: `known` (the factory presets'), and for a model they do not hold its Entry 3 category's only
    kind among them. A preset ID the stock firmware has counts under its stock category: NAM A2 Lite is an effect on
    Xenomorph Fuzz's ID, and its category in the image, amp, is there for its symbol and color (features/nam_title.py)."""
    cats = {pid: stock_cats.get(pid) or c for pid, c in cats.items()}
    by_cat = {}
    for pid, c in cats.items():
        if pid in known:
            by_cat.setdefault(c, set()).add(known[pid])
    only = {c: next(iter(ks)) for c, ks in by_cat.items() if len(ks) == 1}
    return {pid: only[c] for pid, c in cats.items() if c in only} | known


def probe(image, stock, slot='0:2', all_models=False, log=print, hx_ctl=None, python=sys.executable, kinds=None,
          max_writes=MAX_WRITES, from_case=1):
    """Write each case into the edit buffer (current preset; select an empty test preset first) with the patched
    knobs and read it back; a dropped block is tried once more with the stock knobs, to tell a build without the
    knobs (stock accepted) from a wrong model id or block kind (both dropped). Each try is one write.
    The block is built here (hx_ctl's set_model, key 3 = presetParamCount, factory tail values) and sent with
    hx_ctl load-preset. Per kind of change it takes a model the factory presets hold (or kinds={pid: kind});
    a case whose kind is unknown is reported, not written. Path A's Output has a fixed place and an entry of its own
    (output_entry): its case keeps the preset's blocks and replaces that entry.
    Cases are counted from 1, in an order the two images fix; from_case leaves out those before it. A case starts only
    while max_writes, and what hx_ctl has left of its limit since the unit started, leave room for both its writes, so the
    rest is never written and never reads as dropped.
    Returns [(name, pid, patched count, accepted)], accepted True, False, None (block kind unknown) or a
    NotReached, for the cases from from_case on."""
    require_pair(stock, image)
    import copy
    import hx_ctl as H
    hx_cli = hx_ctl or os.path.join(TOOLS, 'hx_ctl.py')
    env = dict(os.environ, HX_STOMP_HXF=stock)
    unit = ['--pid', '0x4248'] if device_name(image) == 'Helix Floor' else []      # hx_ctl's own choice is a Stomp
    models = {m['name']: m for m in e3_models(image)}
    smodels = {m['name']: m for m in e3_models(stock)}
    pids = preset_ids(image)
    pid_of = {n: pids.get(m['words'][2]) for n, m in models.items()}
    fac = factory_blocks(stock, {p for p in pid_of.values() if p is not None})
    spids = preset_ids(stock)
    stock_cat = {spids.get(m['words'][2]): m.get('meta', {}).get('category') for m in smodels.values()}
    kind = block_kinds({pid_of[n]: m.get('meta', {}).get('category') for n, m in models.items() if pid_of[n] is not None},
                       stock_cat, {pid: k for pid, (k, _) in fac.items()})
    kind.update(kinds or {})
    cases = probe_cases(e3_models(stock), list(models.values()), all_models,
                        prefer=lambda n: pid_of.get(n) in fac)      # factory-held: kind and tail values known
    if max_writes < CASE_WRITES:
        raise PatchError(f'a case takes up to {CASE_WRITES} preset writes: a limit of {max_writes} allows none')
    if from_case != 1 and not 1 <= from_case <= len(cases):
        raise PatchError(f'no case {from_case}: this image has {len(cases)}')
    todo = cases[from_case - 1:]

    def run(*a):
        return subprocess.run([python, hx_cli, *unit, '--timeout', '8', *a], capture_output=True, text=True, env=env)

    g = run('writes')
    if g.returncode != 0:
        raise PatchError(f'writes failed: {g.stderr.strip()[-300:]}')
    left = re.search(r'(\d+) left', g.stdout)
    if not left and 'no limit' not in g.stdout:
        raise PatchError(f'cannot read from hx_ctl how many preset writes are left: {g.stdout.strip()[-300:]!r}')
    if left and int(left[1]) < CASE_WRITES:
        raise PatchError(f'no room for a case: {g.stdout.strip()}. Restart the unit with the same build')
    max_writes = min(max_writes, int(left[1])) if left else max_writes
    writes = WriteBudget(max_writes)
    log(f'cases {from_case} to {len(cases)} of {len(cases)}: up to {CASE_WRITES * len(todo)} preset writes, '
        f'at most {max_writes} in this run')
    results = []

    with tempfile.TemporaryDirectory() as tmp:
        cur, put_f = os.path.join(tmp, 'cur.json'), os.path.join(tmp, 'put.json')
        g = run('get-preset', '-o', cur)
        if g.returncode != 0:
            raise PatchError(f'get-preset failed: {g.stderr.strip()[-300:]}')
        base = json.load(open(cur))
        magic, sec0 = base.get('magic', 'l6-helix\0'), H.from_json(base['preset'])
        busy = [p for p in H.summarize(sec0) if p['path'] == 1]
        if busy or sec0[0].get(21, 0):
            # each case clears path B; in a preset with two rows the unit then drops the whole write, and every
            # case reads as dropped (a 16-block preset under More Blocks, 2026-12-21: 1 of 11, the same build in
            # an empty preset 11 of 11)
            raise PatchError(f'the edit buffer has {len(busy)} blocks in path B (routing {sec0[0].get(21, 0)}): '
                             'select an empty preset first, the probe clears path B and the unit drops such writes')
        path, pos = H._parse_slot(slot, sec0)

        def write(sec):
            json.dump({'magic': magic, 'preset': H.to_json(sec)}, open(put_f, 'w'))
            writes.spend()
            g = run('load-preset', put_f)
            if g.returncode not in (0, H.EXIT_DIFFERS):          # not written at all: that says nothing about the block
                raise PatchError(f'load-preset failed: {(g.stderr or g.stdout).strip()[-300:]}')
            g = run('get-preset', '-o', cur)
            if g.returncode != 0:
                raise PatchError(f'get-preset failed: {g.stderr.strip()[-300:]}')
            return H.from_json(json.load(open(cur))['preset'])

        def put_output(values, count):
            sec = copy.deepcopy(sec0)
            H.blocks(sec)[OUTPUT_INDEX] = output_entry(values, count)
            e = H.blocks(write(sec))[OUTPUT_INDEX]
            return e[20][7][4] if e.get(19) == OUTPUT_TYPE and e[20].get(6) == OUTPUT_MAIN else None

        def put(pid, values, count):
            sec = copy.deepcopy(sec0)
            H.set_model(sec, path, pos, pid, values, kind[pid], True, True, True)
            H.blocks(sec)[H.slot_index(path, pos)][20][11][3] = count
            body = H.blocks(write(sec))[H.slot_index(path, pos)].get(20)
            if isinstance(body, dict) and body.get(24, {}).get(25) == pid:      # the block at the written slot
                return body[11][4]
            return None

        for i, (name, values, stock_values) in enumerate(todo):
            if not writes.has(CASE_WRITES):
                results += [(n, pid_of.get(n), len(v), NotReached(from_case + j)) for j, (n, v, _) in enumerate(todo) if j >= i]
                log(f'cases {from_case + i} to {len(cases)}: not tested, limit reached ({writes.used} of {max_writes} preset writes)')
                break
            pid = pid_of.get(name)
            if pid is None:
                log(f'{name}: no preset id in the image (not in Table 1)')
                continue
            if name == OUTPUT_MODEL:
                m, sm = models[name], smodels[name]
                n, sn = preset_count(m), preset_count(sm)
                sent = output_test_values(m, sm)[:n]
                got = put_output(sent, n)
                ok = same_values(got, sent)
                msg = 'accepted' if ok else f'read back {got}, sent {sent}'
                if not ok:
                    g2 = put_output(stock_values, sn)
                    msg += ('; the unit keeps the stock values only: it runs a build without these knobs'
                            if g2 is not None and len(g2) == sn else f'; after the stock entry: {g2}')
                results.append((name, pid, len(values), ok))
                log(f'{name} (path A Output): {len(sent)} values ({sn} stock) -> {msg}')
                continue
            if '_AppDSPFlow' in name:             # in, out, split, join: fixed places, not a block to put in a slot
                results.append((name, pid, len(values), None))
                log(f'{name} (pid {pid}): NOT TESTED, part of the signal path, not a block')
                continue
            if pid not in kind:
                results.append((name, pid, len(values), None))
                log(f'{name} (pid {pid}): NOT TESTED, block kind unknown (no factory preset holds a model of this'
                    f' kind of change): pass --kind {pid}=<kind>')
                continue
            fv = fac.get(pid, (None, None))[1]
            sent = block_values(values, smodels[name], fv, models[name])
            got = put(pid, sent, preset_count(models[name]))
            ok = same_values(got, sent)
            msg = 'accepted' if ok else 'DROPPED' if got is None else f'read back {got}, sent {sent}'
            if not ok:
                ssent = block_values(stock_values, smodels[name], fv, smodels[name])
                g2 = put(pid, ssent, preset_count(smodels[name]))
                msg += ('; stock knobs accepted: the unit runs a build without these knobs' if g2 is not None
                        and len(g2) == len(ssent) else '; stock knobs dropped too: model id or block kind wrong')
            results.append((name, pid, len(values), ok))
            log(f'{name} (pid {pid}, kind {kind[pid]}): {len(sent)} values, count {preset_count(models[name])}'
                f' ({len(stock_values)} stock) -> {msg}')
    return results


# ---------------------------------------------------------------- CLI

KEEP_HELP = ('leave the stock model whose preset id the build gives its own model as it is: NAM A2 Lite shows as '
             'Xenomorph Fuzz with its knob names and values, as in stock HX Edit, and its .hlx files stay as stock '
             'HX Edit writes them. Default: NAM A2 Lite has an entry of its own, the one the Helix Floor\'s copy has')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--stock', default=os.environ.get('HX_STOMP_HXF'), help='stock 3.80 .hxf of the unit')
    sp = ap.add_subparsers(dest='cmd', required=True)
    a = sp.add_parser('plan', help='what would be patched (writes nothing)')
    a.add_argument('image')
    a.add_argument('--app', required=True, help='an HX Edit app, on Windows its folder (read only)')
    a.add_argument('--labels', choices=('own', 'stock'), default='own')
    a.add_argument('--keep-xenomorph', action='store_true', help=KEEP_HELP)
    a = sp.add_parser('patch', help='patch a copy of HX Edit')
    a.add_argument('app', help='the copy to patch (made from --from if it does not exist)')
    a.add_argument('image')
    a.add_argument('--from', dest='src', help='HX Edit to copy first (the .app, on Windows its folder)')
    a.add_argument('--labels', choices=('own', 'stock'), default='own')
    a.add_argument('--keep-xenomorph', action='store_true', help=KEEP_HELP)
    a.add_argument('--no-sign', action='store_true', help='leave it unsigned: sign it before its start')
    a.add_argument('--name', help=f'the copy\'s name in menu bar, Dock and window title (default: {APP_NAME} and the '
                                  'image\'s unit: Stomp, Stomp XL or Floor)')
    a = sp.add_parser('check', help='check a patched copy against an image (reads only)')
    a.add_argument('app')
    a.add_argument('image')
    a = sp.add_parser('probe', help='check on the unit that it runs this build (edit buffer only)')
    a.add_argument('image')
    a.add_argument('--slot', default='0:2')
    a.add_argument('--all', action='store_true', help='every patched model, not one per kind of change')
    a.add_argument('--kind', action='append', default=[], metavar='PID=KIND',
                   help='block kind of a model no factory preset holds (repeatable)')
    a.add_argument('--max-writes', type=int, default=MAX_WRITES, metavar='N',
                   help='preset writes in this run at most (default: %(default)s); the cases left are reported as not tested')
    a.add_argument('--from-case', type=int, default=1, metavar='N',
                   help='start at case N: the rest of a run that reached the limit, after a restart of the unit')
    args = ap.parse_args(argv)
    if not args.stock:
        ap.error('--stock (or HX_STOMP_HXF) is needed: the stock 3.80 .hxf of the unit')
    try:
        if args.cmd == 'plan':
            cat = Catalog(resources(args.app))
            sm, im, pids = plan_inputs(args.stock, args.image)
            plan = make_plan(sm, im, cat, args.labels, pids, (dsp_costs(args.stock), dsp_costs(args.image)),
                             'keep' if args.keep_xenomorph else 'model', (browser_pids(args.stock), browser_pids(args.image)))
            plan['rows'] = patch_rows(args.app, args.image, write=False)
            plan['names'] = patch_names(args.app, args.image, write=False)
            import hxedit_irnames
            hxedit_irnames.plan_names(plan, im, program(args.app), INDEX_TYPE)
            plan['settings'] = patch_settings(args.app, args.image, write=False)
            plan['snapshots'] = patch_snaps(args.app, args.image, write=False)
            report(plan)
        elif args.cmd == 'patch':
            if args.src:
                copy_app(args.src, args.app)
            elif installed(args.app):
                raise PatchError('that is the installed HX Edit: patch a copy (--from)')
            plan = patch_app(args.app, args.image, args.stock, args.labels, sign=not args.no_sign, name=args.name,
                             shared='keep' if args.keep_xenomorph else 'model')
            if plan:
                report(plan)
                signed = not args.no_sign and layout(args.app) == 'mac' and sys.platform == 'darwin'
                print(f'patched{" and signed" if signed else ""}: {args.app}')
        elif args.cmd == 'check':
            bad = check(args.app, args.image, args.stock)
            said = rows_said(args.app)
            bad6, said6 = check_snaps(args.app, args.image)
            bad += bad6
            for line in filter(None, (said, names_said(args.app, args.image), said6)):
                print(line)
            for b in bad:
                print('! ' + b)
            print(f'{args.app}: ' + ('fits the image' if not bad else f'{len(bad)} problems'))
            return 1 if bad else 0
        else:
            kinds = {int(a): int(b) for a, b in (kv.split('=') for kv in args.kind)}
            res = probe(args.image, args.stock, args.slot, args.all, kinds=kinds, max_writes=args.max_writes,
                        from_case=args.from_case)
            good, bad, untested = ([r for r in res if r[3] is x] for x in (True, False, None))
            rest = [r for r in res if isinstance(r[3], NotReached)]
            print(f'{len(good)} of {len(res)} accepted' + (f', {len(untested)} not tested' if untested else '')
                  + (f', {len(rest)} not tested, limit reached' if rest else '') + ('' if not bad else ': do not use this patch'))
            if args.from_case > 1:
                print(f'the {args.from_case - 1} cases before case {args.from_case} are not in this run')
            if rest:
                again = ['--stock', args.stock, 'probe', args.image, '--slot', args.slot, *(['--all'] if args.all else []),
                         *(x for kv in args.kind for x in ('--kind', kv)), '--max-writes', str(args.max_writes),
                         '--from-case', str(rest[0][3].case)]
                print('restart the unit with the same build, select the empty preset again, then:\n  python3 '
                      + shlex.join([sys.argv[0], *again]))
            return 1 if bad else 4 if untested else 3 if rest else 0     # 4: nothing dropped, but not all tested
    except PatchError as e:
        print(f'hxedit_patch: {e}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
