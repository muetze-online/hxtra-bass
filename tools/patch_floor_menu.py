#!/usr/bin/env python3
"""patch_floor_menu.py - HXtra's settings in the Helix Floor's Global Settings (floor_overlay feature menu, added by itself with
any feature that has settings). What belongs to a stock category is on pages of its own behind that category's stock page (BEHIND:
Footswitches, EXP Pedals, Displays), under the category's title; the rest is in a category of its own, a seventh icon, "LoXtra"
(PAGES), its pages titled "LoXtra: <group>". A page shows the settings whose feature the image has; a page without any is left out,
and so is the category when it has none.

How, the stock categories: their code reads a page's IDs from a table by category and page, also where there is only one page. So each
gets a longer table, its stock page first, by the three literals that name it (TABLE_REFS), and a page count to match (COUNTS_AT);
only the redraw after a change knows no page there, and jumps into src/m4/floor/floor_menu.s (REPAINT).
The category: the stock menu has six on a 3 x 2 grid and fixed switches over them. The grid code becomes 4 x 2 in place (CODE:
row x 4 for row x 3, 0xff for "no cell"), its positions move (GRID), the arrays it reads through literals get a seventh entry
(COUNTS_AT, LITERALS), and jumps (HOOKS) into the module handle category 6: its cell, pages, titles, knob turns and
presses. The icon is our own drawing (icon()), written over the stock "Info" pictures in Entry 9, which no
stock screen shows, at their sizes. The store, the knobs' steps, saving and Restore Global Settings stay the firmware's.

Settings with values of their own (INTS: Breathing Line's and the GR Meter's) get their range, default and value texts from the
module's table (jumps at the limits function and at the value-text function); RANGES (Instrument Level's) only their range and default,
their value texts are their feature's (text offset 0 in the table); the others keep the limits cases and value texts
of their features, whose jump at the value-text function the module goes on to. So the feature goes after all of those and
before label_color. An image tells which settings it has by their labels: the stock ones of the spare IDs are empty; the
virtual ones by the table of patch_floor_virtual. A setting
that already has a place on a stock page (the Unbound base's DSP meter) stays there.

The category half of the module, the addresses, the stock bytes and the grid's numbers are HX Unbound Floor's helix-floor/floor/
settings.py and m4/settings.s at a8e57c1 (github.com/Suddl3/hx-unbound-floor, by headnoodle, GPL-3.0). The module sits in the unused
Entry 2 copy right under the GR Meter's entries (patch_floor_gr.ENTRIES), its table, texts, pages and titles behind segment 0 or in the
Unbound base's hole (patch_floor_mirror.add_code): they grow with every setting, the window does not.
Checked 2026-12-20: tests/test_floor_menu.py (emulator, on the built image). On a unit 2026-12-29 (beside
NAM, by hand): the category LoXtra as meant."""
import hashlib
import math
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_floor_breathing_line as bl
import patch_floor_dsp_meter as dm
import patch_floor_gr as gr
import patch_floor_inst_level as il
import patch_floor_preset_color as pc
import patch_floor_tap_color as tc
import patch_floor_tuner as tu
import patch_floor_virtual as vs
from patch_floor_mirror import add_code, jump, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_menu.s')

INTS = {sid: (choices, default) for sid, _, choices, default in bl.SETTINGS + gr.SETTINGS + pc.SETTINGS}     # range, default and texts from here
RANGES = {sid: (top, default) for sid, _, top, default in il.SETTINGS}     # range and default from here, the texts the feature's
for sid, _, choices, default in vs.settings(vs.SETTINGS):     # the virtual settings: either
    (RANGES if isinstance(choices, int) else INTS)[sid] = choices, default
RANGES[il.PAD] = (il.PAD_TOP, 0)                # the stock's own setting, wider with inst_level (table)
WITH_SETTINGS = ('dsp_meter', 'tap_color', 'tuner', 'gr', 'breathing_line', 'preset_color', 'inst_level')   # features with settings in
# spare store IDs; those of patch_floor_virtual.SETTINGS have virtual ones
HX = 6                                          # HXtra's own category
PAGES = (                                       # its pages: title, IDs (at most six)
    (b'LoXtra: Instrument', (il.ACTIVE, il.LEVEL, vs.AUTO_GAIN[0][0])),
    (b'LoXtra: Tuner/Looper', (tu.ACTIVATE, tu.LOCK, *(s[0] for s in vs.LOOPER))),
    (b'LoXtra: Virtual Test', tuple(s[0] for s in vs.TEST_SETTINGS)),
)
FOOTSWITCHES, EXP_PEDALS, DISPLAYS = 3, 4, 5
BEHIND = {                                      # the pages behind a stock category's own: IDs (at most six)
    FOOTSWITCHES: (tuple(s[0] for s in vs.HOLDS[:5] + vs.HOLD_TIME), tuple(s[0] for s in vs.HOLDS[5:]), tuple(s[0] for s in vs.FUNCTIONS)),
    EXP_PEDALS: (tuple(s[0] for s in vs.EXP_SETTINGS),),
    DISPLAYS: (tuple(s[0] for s in (*bl.SETTINGS, *vs.LABEL)), (*(s[0] for s in vs.BPM), tc.ID, *(s[0] for s in pc.SETTINGS)),
               tuple(s[0] for s in gr.SETTINGS + dm.SETTINGS + vs.IO_SETTINGS)),
}
PER_PAGE, TITLE_MAX, CHOICE = 6, 63, 16         # knobs a page; the title's buffer less its NUL; a value text's field with its NUL

# Device block: Helix Floor 3.80.0, Entry 0
EMPTY = 0x17e
LABELS, LABEL_LEN = tc.LABELS, tc.LABEL_LEN
SPARE = (*range(58, 61), 63, 74, *range(118, 126), 129, 131, 132)     # main-store IDs with no stock label, reader or writer
TABLES = (0x280c3e2c, 0x280c3e8c, 0x280c3e5c, 0x280c3e20, 0x280c3e14, 0x280c3e08)   # the stock categories' page tables (u16, 6 a page)
TABLE_REFS = {                                  # the literals that name BEHIND's: the slot's ID, a knob's press, its turn
    FOOTSWITCHES: (0x280c2d6c, 0x280c382c, 0x280c3d0c), EXP_PEDALS: (0x280c2d70, 0x280c3830, 0x280c3d08),
    DISPLAYS: (0x280c2d5c, 0x280c381c, 0x280c3d04),
}
COUNTS, STOCK_COUNTS = 0x280c3e74, (4, 2, 2, 1, 1, 1)                # u32 pages by category
TITLES, STOCK_TITLES = 0x280c3ebc, (0x280c3dbc, 0x280c3dc8, 0x280c3dd4, 0x280c3de0, 0x280c3df0, 0x280c3dfc)
NAMES = {FOOTSWITCHES: 'Footswitches', EXP_PEDALS: 'EXP Pedals', DISPLAYS: 'Displays'}      # as the titles read, for the log
ICONS = 0x280c3ea4                              # u32 picture of the knob panel by category
LIMITS, LIMITS_STOCK = 0x2814ea2c, bytes.fromhex('4368b3f5bf7f80f2 5d83')       # ldr r3, [r0, #4]; cmp.w r3, #0x17e; bge.w
TEXT_FN, TEXT_STOCK = tc.TEXT_FN, tc.TEXT_STOCK
REPAINT = {0x280c3200: ('052b00f2ad81dfe8', 'mn_repaint')}      # as HOOKS, but in every image with settings
HOOKS = {                                       # site (word aligned, 8 bytes, no branch into it): (stock bytes, entry); for the category
    0x280c3f2c: ('caf784ff424b06eb', 'mn_hilite'), 0x280c4128: ('bde8f047caf78abe', 'mn_paint7'),
    0x280c41f0: ('084602b0bde87040', 'mn_show7'), 0x280c4420: ('bde8f04fc9f78cbd', 'mn_init7'),
    0x280c2d54: ('4ff4bf70704700bf', 'mn_slot'), 0x280c3b1c: ('052a09d8dfe802f0', 'mn_turn'),
    0x280c3740: ('052b25d8dfe803f0', 'mn_press'),
    0x280c2f54: ('334b53f822000af0', 'mn_title'),
}


def lsl2(rd, rm):
    """lsl.w rd, rm, #2: x 4 where the stock has add.w rd, rm, rm, lsl #1 (x 3)"""
    return struct.pack('<2H', 0xea4f, rd << 8 | 2 << 6 | rm).hex()


CODE = {                                        # in place, same size: {address: (stock, ours)}
    0x280c3ee0: ('09eb4903', lsl2(3, 9)), 0x280c3f1a: ('03eb4303', lsl2(3, 3)),     # row x 3 -> row x 4
    0x280c3fb4: ('09eb4909', lsl2(9, 9)), 0x280c3fd2: ('09eb4909', lsl2(9, 9)),
    0x280c3fea: ('03eb4303', lsl2(3, 3)), 0x280c401e: ('03eb4303', lsl2(3, 3)),
    0x280c3efa: ('4fea490a', lsl2(10, 9)),                                          # row x 2, then + row at two places -> row x 4
    0x280c3f94: ('ca44', '00bf'), 0x280c4002: ('ca44', '00bf'),
    0x280c3f14: ('012a', '022a'),                                                   # right: from columns 0..2
    0x280c3f9e: ('062b', 'ff2b'), 0x280c3fbe: ('062a', 'ff2a'),                     # no cell: 0xff, as 6 is HXtra
    0x280c3fdc: ('062a', 'ff2a'), 0x280c400c: ('062b', 'ff2b'),
    0x280c4450: ('0001020304050000', '00010203040506ff'),                           # the categories by cell
}
GRID = {                                        # u32[6] by category: (stock, ours)
    0x28083618: ((199, 400, 601, 199, 400, 601), (130, 310, 490, 670, 130, 310)),   # x
    0x28083630: ((124, 124, 124, 249, 249, 249), (124, 124, 124, 124, 249, 249)),   # the picture's y
    0x28083648: ((158, 158, 158, 283, 283, 283), (158, 158, 158, 158, 283, 283)),   # the label's y
}
COUNTS_AT = {0x280c301c: (COUNTS, 'mn_counts7'), 0x280c3b00: (COUNTS, 'mn_counts7')}      # in every image with settings
LITERALS = {0x280c31ec: (TITLES, 'mn_titles7'), 0x280c302c: (ICONS, 'mn_icons7'), 0x280c31f4: (ICONS, 'mn_icons7')}     # for the category
CODE_TOP = gr.ENTRIES                           # under the GR Meter's entries
ROOM = 0xa00                                    # the module's window below CODE_TOP
ROOM_MD5 = '612a6e2924f7bf3d8d64251c0202501c'                                   # its stock bytes (Entry 2's, as the copy has them)

# Device block: Entries 8 (the pictures' index) and 9 (their pixels, RGB555)
E_INDEX, E_PIXELS, PICTURE = 8, 9, 48           # a picture's record: +8 its pixel item, +20 width, +24 height
PICTURES = ((690, 35, 38, 12), (691, 35, 38, 31), (435, 28, 29, 31))    # the stock "Info": the grid's dim and lit one, the panel's


def icon(w, h, level):
    """Our icon, w x h RGB555 pixels: a rounded square with a plus in it, grey line art on black as the stock icons, at level (of 31)."""
    size, sub, half = 44.0, 4, 1.2              # the design square, samples a pixel and axis, half a stroke
    scale = min(w, h) / size
    ox, oy = (w / scale - size) / 2, (h / scale - size) / 2

    def on(x, y):
        dx, dy = abs(x - 22), abs(y - 22)
        qx, qy = dx - 11, dy - 11               # the square: 5..39, corners of radius 6
        square = math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - 6
        return abs(square) <= half or (dx <= 9 and dy <= half) or (dy <= 9 and dx <= half)
    out = bytearray()
    for py in range(h):
        for px in range(w):
            n = sum(on((px + (i + .5) / sub) / scale - ox, (py + (j + .5) / sub) / scale - oy) for i in range(sub) for j in range(sub))
            v = (n * level + sub * sub // 2) // (sub * sub)
            out += struct.pack('<H', v << 10 | v << 5 | v)
    return bytes(out)


def draw_icon(index, pixels):
    """Entry 9 with the icon over the stock Info pictures: same length, same items."""
    records, = struct.unpack_from('<I', index, 0x14)
    items, = struct.unpack_from('<I', pixels, 12)
    out = bytearray(pixels)
    for pic, w, h, level in PICTURES:
        item, = struct.unpack_from('<I', index, records + PICTURE * pic + 8)
        n, at = struct.unpack_from('<2I', pixels, items + 8 * item)
        if struct.unpack_from('<2I', index, records + PICTURE * pic + 20) != (w, h) or n != 2 * w * h:
            raise SystemExit(f'patch_floor_menu.py: picture {pic} is not the stock Info picture of {w} x {h}')
        out[at:at + n] = icon(w, h, level)
    return bytes(out)


def own(rd):
    """The IDs of the settings the image has beyond the stock's, ascending: the spare ones with a label, then the virtual ones."""
    return [sid for sid in SPARE if any(rd(table + LABEL_LEN * sid, 1) != b'\0' for table in LABELS)] + sorted(vs.installed(rd))


def stock_pages(rd):
    """[[the six IDs of a page] of each page] by stock category."""
    return [[list(struct.unpack(f'<{PER_PAGE}H', rd(at + 2 * PER_PAGE * k, 2 * PER_PAGE))) for k in range(n)]
            for at, n in zip(TABLES, struct.unpack('<6I', rd(COUNTS, 24)))]


def placed(rd):
    """The IDs on the stock categories' pages."""
    return {sid for own_ in stock_pages(rd) for page in own_ for sid in page} - {EMPTY}


def pages(ids):
    """[(title, its IDs)] of PAGES for an image with these settings."""
    return [(title, page) for title, page in ((t, [s for s in p if s in ids]) for t, p in PAGES) if page]


def behind(ids):
    """{stock category: [the IDs of each page behind its own]} of BEHIND for an image with these settings."""
    out = {cat: [page for page in ([s for s in p if s in ids] for p in own_) if page] for cat, own_ in BEHIND.items()}
    return {cat: own_ for cat, own_ in out.items() if own_}


def table(ids):
    """The table (its address at mn_tab): the INTS among ids, with their texts, and the RANGES, with offset 0 (texts the feature's). A setting
    whose texts run on inside another's (This Preset's None, Red .. White holds Preset LED Color's) shares them: longest first."""
    ids = [sid for sid in ids if sid in INTS or sid in RANGES] + ([il.PAD] if il.ACTIVE in ids else [])
    at, texts, where = 4 + 12 * len(ids), b'', {}
    for sid in sorted((sid for sid in ids if sid in INTS), key=lambda sid: -len(INTS[sid][0])):
        choices, default = INTS[sid]
        assert 0 <= default < len(choices) and all(0 < len(c) < CHOICE for c in choices), sid
        mine = b''.join(c.ljust(CHOICE, b'\0') for c in choices)
        found = next((i for i in range(0, len(texts) - len(mine) + 1, CHOICE) if texts[i:i + len(mine)] == mine), None)
        if found is None:
            found, texts = len(texts), texts + mine
        where[sid] = found
    entries = b''
    for sid in ids:
        if sid in RANGES:
            top, default = RANGES[sid]
            assert 0 <= default <= top, sid
            entries += struct.pack('<4HI', sid, top, default, 0, 0)
            continue
        choices, default = INTS[sid]
        entries += struct.pack('<4HI', sid, len(choices) - 1, default, 0, at + where[sid])
    return struct.pack('<I', len(ids)) + entries + texts


def data(ids, show, longer, va):
    """(the bytes at va: the titles' pointers, the table, the pages' IDs, those of the stock categories in longer ({category: its pages}),
    the titles; the addresses of the first three; {category: the address of its pages})"""
    tab = table(ids)
    at_tab = va + 4 * len(show)
    at_ids = at_tab + len(tab)
    pages_, at_longer = [page for _, page in show], {}
    for cat, own_ in longer.items():
        at_longer[cat] = at_ids + 2 * PER_PAGE * len(pages_)
        pages_ += own_
    assert all(len(page) <= PER_PAGE for page in pages_)
    strings, where = b'', []
    for title, _ in show:
        assert 0 < len(title) <= TITLE_MAX
        where.append(at_ids + 2 * PER_PAGE * len(pages_) + len(strings))
        strings += title + b'\0'
    out = struct.pack(f'<{len(show)}I', *where) + tab
    out += b''.join(struct.pack('<6H', *page, *[EMPTY] * (PER_PAGE - len(page))) for page in pages_) + strings
    return out + bytes(-len(out) % 4), va, at_tab, at_ids, at_longer


def build(show, longer, before_text, at_titles, at_tab, at_ids):
    """(the module's bytes, its address, its symbols) for show = pages(...) and data()'s longer, with data()'s addresses."""
    code, sym = m4asm.assemble_module(SRC)
    code = bytearray(code)
    va = (CODE_TOP - len(code)) & ~7
    struct.pack_into('<3I', code, sym['mn_hx_n'], len(show), at_ids, at_titles)
    struct.pack_into('<7I', code, sym['mn_titles7'], *STOCK_TITLES, va + sym['mn_hx_name'])
    struct.pack_into('<7I', code, sym['mn_counts7'], *(len(longer[c]) if c in longer else n for c, n in enumerate(STOCK_COUNTS)), len(show))
    struct.pack_into('<I', code, sym['mn_next'], before_text)
    struct.pack_into('<I', code, sym['mn_tab'], at_tab)
    assert len(code) <= ROOM, len(code)
    return bytes(code), va, sym


def patch(l6ia_bytes, log=print):
    """The image with HXtra's settings in the menu (Entry 0, with a category of HXtra's Entry 9 too)."""
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new

    def need(va, want, what):
        if rd(va, len(want)) != want:
            raise SystemExit(f'patch_floor_menu.py: {va:#x} ({what}) is not stock: {rd(va, len(want)).hex()}')
    need(LIMITS, LIMITS_STOCK, 'the limits function')
    for va, (stock, name) in (HOOKS | REPAINT).items():
        need(va, bytes.fromhex(stock), f"the menu code at {name}'s jump")
    for va, (stock, _) in CODE.items():
        need(va, bytes.fromhex(stock), "the menu's grid")
    for va, (stock, _) in GRID.items():
        need(va, struct.pack('<6I', *stock), "the grid's positions")
    for va, (stock, _) in (LITERALS | COUNTS_AT).items():
        need(va, struct.pack('<I', stock), 'a literal of the menu')
    for cat, sites in TABLE_REFS.items():
        for va in sites:
            need(va, struct.pack('<I', TABLES[cat]), "a literal of a category's pages")
    need(COUNTS, struct.pack('<6I', *STOCK_COUNTS), 'the page counts')
    need(TITLES, struct.pack('<6I', *STOCK_TITLES), 'the titles')
    text = rd(TEXT_FN, 8)
    if text == TEXT_STOCK:
        before_text = 0
    elif text[:4] == jump(0)[:4]:               # the features' value texts (tu_text, tc_text, dm_text)
        before_text = struct.unpack('<I', text[4:])[0]
    else:
        raise SystemExit(f'patch_floor_menu.py: the value-text function is neither stock nor a jump: {text.hex()}')
    if hashlib.md5(rd(CODE_TOP - ROOM, ROOM)).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_menu.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')
    ids = own(rd)
    free = set(ids) - placed(rd)
    show, more = pages(free), behind(free)
    if not show and not more:
        raise SystemExit('patch_floor_menu.py: the image has no setting for the menu (menu goes with '
                         f'{", ".join([*vs.SETTINGS, *WITH_SETTINGS])})')

    stock_ = stock_pages(rd)
    longer = {cat: stock_[cat] + own_ for cat, own_ in more.items()}
    size = len(data(ids, show, longer, 0)[0])
    out, at = add_code(bytes(e0), b'\xff' * size)     # its place, then what depends on it
    e0 = bytearray(out)
    texts, *places, at_longer = data(ids, show, longer, at)
    put(at, texts)
    code, va, sym = build(show, longer, before_text, *places)
    put(va, code)
    put(LIMITS, jump(va + sym['mn_limits']))
    put(TEXT_FN, jump(va + sym['mn_text']))
    for cat, where in at_longer.items():
        for site in TABLE_REFS[cat]:
            put(site, struct.pack('<I', where))
    for site, (_, name) in (REPAINT | (HOOKS if show else {})).items():
        put(site, jump(va + sym[name]))
    for site, (_, name) in (COUNTS_AT | (LITERALS if show else {})).items():
        put(site, struct.pack('<I', va + sym[name]))
    entries = {0: e0}
    if show:
        for site, (_, new) in CODE.items():
            put(site, bytes.fromhex(new))
        for site, (_, new) in GRID.items():
            put(site, struct.pack('<6I', *new))
        entries[E_PIXELS] = draw_icon(kp.get_entry_swapped(l6ia_bytes, E_INDEX), kp.get_entry_swapped(l6ia_bytes, E_PIXELS))
    named = [(f'{NAMES[cat]} {len(stock_[cat]) + k + 1}', p) for cat, own_ in more.items() for k, p in enumerate(own_)]
    named += [(t.decode(), p) for t, p in show]
    log(f'[+] Helix Floor: Global Settings, {len(code)} B of M4 code at {va:#x}, {size} B of texts and tables at {at:#x}; '
        + '; '.join(f'{t}: {", ".join(map(str, p))}' for t, p in named)
        + f'; value text {"before " + hex(before_text) if before_text else "jump"}')
    return l6ia.rebuild_archive(l6ia_bytes, {k: bytes(e) for k, e in entries.items()})[0]
