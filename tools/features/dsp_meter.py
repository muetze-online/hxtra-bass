"""DSP meter: each block in the Edit view shows its share of the DSP in per cent, and the top right corner the blocks' total as used/75;
the model browser shows each listed model's share between its icon and name.

Global Settings > Meters: DSP Meter Browser and DSP Meter Blocks (On, Off) turn the numbers on or off in the model browser and
the Edit view's blocks; DSP Meter Total (Small, Large, Off) the corner's used/75: Small, the default, draws it in the meter's 3x5 digits at 2x, Large in the title's font, as before these settings,
Off not at all, leaving the corner to the title.

The numbers on the blocks and in the browser are in the firmware's hx21_regularFont, whose digits the build takes from the image's own
image store (Entries 7 and 8); dsp_meter.s draws them itself, as the stock text widget has no smooth edges on a coloured ground."""
import struct
import types

import image_store
import patch_menu as pm
from features import Setting

FLAG = 'HX_DSP_METER'
TITLE = 'DSP Usage Display'
XL_PORTED = True
SETTINGS = (
    Setting('browser', b'Browser\nModel', (b'On', b'Off')),     # On first: 0 is what a unit that set 0xd1 reads here
    Setting('blocks', b'Blocks\nEdit', (b'On', b'Off')),
    Setting('total', b'Total', (b'Small', b'Large', b'Off')),     # Small first: 0 is what a unit that set 0xd1 reads here
)
XL_SETTINGS = SETTINGS

EDIT_PAINT_LIT, EDIT_PAINT = 0x28d96da0, 0x28dc27f9     # the Edit view top half's paint function (block slots), as registered
BROWSER_PAINT_LIT, BROWSER_PAINT = 0x28d96df0, 0x28dc4dd1   # the model browser's paint function, as registered
XL_EDIT_PAINT_LIT, XL_EDIT_PAINT = 0x28d99a38, 0x28dc5939
NAMES_X = 0x28d90f72                # the browser constructor's movs r3, #44: its name list's x
NAMES_X_STOCK, NAMES_X_LABELLED = bytes([44, 0x23]), bytes([60, 0x23])     # room for the labels browser draws

STOMP = types.SimpleNamespace(dsp_ptr=0x28449e78, dsp_lock=0x28e07845, dsp_unlock=0x28e0785d,
                                        slot_model=0x2812c590, widget_lock=0x28e24971, widget_unlock=0x28e24ae9,
                              browser_level=0x28df0281, browser_count=0x28e0edcd,
                              browser_item=0x28e01205, browser_cost=0x28e01d51,
                              browser_paint_lit=BROWSER_PAINT_LIT, browser_paint=BROWSER_PAINT,
                              names_x=NAMES_X, names_x_stock=NAMES_X_STOCK, names_x_labelled=NAMES_X_LABELLED,
                                        text_init=0x28e249d1, text_pos=0x28e24a69, text_anchor=0x28e24ac9,
                                        text_font=0x28e249e9, text_color=0x28e24a29, text_set=0x28e24bc1,
                                        text_visible=0x28e24bc9, text_erase=0x28e24c91, text_draw=0x28e24c31)
XL = types.SimpleNamespace(dsp_ptr=0x2844c5e8, dsp_lock=0x28e0db89, dsp_unlock=0x28e0dba1,
                                    slot_model=0x2812d3cc, widget_lock=0x28e2ad41, widget_unlock=0x28e2adf1,
                           browser_level=0x28df62bd, browser_count=0x28e151f5,
                           browser_item=0x28e07325, browser_cost=0x28e07e71,
                           browser_paint_lit=0x28d99ab4, browser_paint=0x28dc7f11,
                           names_x=0x28d93722, names_x_stock=NAMES_X_STOCK, names_x_labelled=NAMES_X_LABELLED,
                                    text_init=0x28e2b009, text_pos=0x28e2af01, text_anchor=0x28e2ade9,
                                    text_font=0x28e2ae41, text_color=0x28e2ae79, text_set=0x28e2adc9,
                                    text_visible=0x28e2ae89, text_erase=0x28e2aef1, text_draw=0x28e2ae39,
                           panel=0x28128550)
# XL panels: the Edit view's own is 1 and the browser's 3; the Menu (2) and the others replace it while the view's paint runs on
XL_EDIT_PANEL, XL_BROWSER_PANEL = 1, 3


FONT = b'hx21_regularFont'
BIG_H, BIG_COLUMNS = 16, 10         # the digits' rows, and the columns of the widest


def digits(e7, e8):
    """Per digit of FONT its columns from the left, each 16 steps 0..15 of its brightness, the lowest row first."""
    image_store.check(e7, e8)
    _, table = image_store.font(e7, FONT)
    cells = []
    for c in '0123456789':
        h, w, item = image_store.glyph(e7, table, ord(c))
        if item == image_store.EMPTY_GLYPH:
            raise SystemExit(f'dsp_meter: {FONT.decode()} has no {c}')
        px = struct.unpack_from(f'<{w * h}H', e8, image_store.item(e8, item)[0])
        cells.append([[round(max(image_store.pixel_rgb(v)) / 17) for v in px[x * h:(x + 1) * h]] for x in range(w)])
    rows = {y for cell in cells for column in cell for y, v in enumerate(column) if v}
    if not rows or max(rows) - min(rows) + 1 != BIG_H or max(map(len, cells)) > BIG_COLUMNS:
        raise SystemExit(f'dsp_meter: the digits of {FONT.decode()} are not {BIG_H} rows high and at most {BIG_COLUMNS} columns wide')
    low = min(rows)
    return [[column[low:low + BIG_H] for column in cell] for cell in cells]


def glyph_inc(cells):
    """digits() for dsp_meter.s: the macro BIG_GLYPHS, two words a column."""
    words = []
    for cell in cells:
        for column in cell + [[0] * BIG_H] * (BIG_COLUMNS - len(cell)):
            words += [sum(v << 4 * i for i, v in enumerate(column[at:at + 8])) for at in (0, 8)]
    rows = ''.join(f'    .word {", ".join(map(hex, words[i:i + 8]))}\n' for i in range(0, len(words), 8))
    return (f'.equ BIG_H, {BIG_H}\n.equ BIG_BYTES, {8 * BIG_COLUMNS}\n.macro BIG_GLYPHS\nbig_columns:\n'
            f'    .byte {", ".join(str(len(cell)) for cell in cells)}\n.balign 4\nbig_pixels:\n{rows}.endm\n')


def dsp_meter_inc(profile, cells):
    return glyph_inc(cells) + ''.join(f'.equ {name}, {value:#x}\n' for name, value in (
        ('DSP_XL', int(profile is XL)), ('DSP_PANEL', getattr(profile, 'panel', 0)),
        ('EDIT_PANEL', XL_EDIT_PANEL), ('BROWSER_PANEL', XL_BROWSER_PANEL),
        ('DSP_PTR', profile.dsp_ptr), ('DSP_LOCK', profile.dsp_lock), ('DSP_UNLOCK', profile.dsp_unlock),
        ('SLOT_MODEL', profile.slot_model), ('WIDGET_LOCK', profile.widget_lock), ('WIDGET_UNLOCK', profile.widget_unlock),
        ('BROWSER_LEVEL', profile.browser_level), ('BROWSER_COUNT', profile.browser_count),
        ('BROWSER_ITEM', profile.browser_item), ('BROWSER_COST', profile.browser_cost),
        ('TEXT_INIT', profile.text_init), ('TEXT_POS', profile.text_pos), ('TEXT_ANCHOR', profile.text_anchor),
        ('TEXT_FONT', profile.text_font), ('TEXT_COLOR', profile.text_color), ('TEXT_SET', profile.text_set),
        ('TEXT_VISIBLE', profile.text_visible), ('TEXT_ERASE', profile.text_erase), ('TEXT_DRAW', profile.text_draw)))


def apply(p):
    profile = XL if getattr(p, 'layout', pm.STOMP_MENU).base == pm.XL_MENU.base else STOMP
    m = p.module('src/m4/dsp_meter.s', inc={'dsp_meter.inc': dsp_meter_inc(profile, digits(p.entry(7).data, p.entry(8).data))})
    if profile is XL:
        p.chain_ptr(XL_EDIT_PAINT_LIT, XL_EDIT_PAINT, after=m['dsp_paint_xl'])
        p.chain_ptr(profile.browser_paint_lit, profile.browser_paint, after=m['dsp_browser'])
        p.expect(profile.names_x, profile.names_x_stock, 'the XL model browser name list\'s x')
        p.put(profile.names_x, profile.names_x_labelled, 'the XL model browser name list\'s x')
        return
    p.chain_ptr(EDIT_PAINT_LIT, EDIT_PAINT, after=m['dsp_paint'])
    p.chain_ptr(BROWSER_PAINT_LIT, BROWSER_PAINT, after=m['dsp_browser'])
    p.expect(NAMES_X, NAMES_X_STOCK, 'the model browser name list\'s x')
    p.put(NAMES_X, NAMES_X_LABELLED, 'the model browser name list\'s x')
