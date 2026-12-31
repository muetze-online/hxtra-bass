"""menu_order - where the features' settings sit in the HX Stomp's and the HX Stomp XL's Global Settings, apart from the features.

A feature's ORDER is the order of its code hooks, so the menu cannot follow it. A setting named here ('<feature>.<key>') goes where
this file says; every other one goes where its module's MENU says (tools/features/__init__.py), so a new feature shows up without a
line here. A feature the build lacks leaves no gap: a page without a setting is left out, and so is a category without a page.

  STOCK      a stock category's name (patch_menu.STOCK_CATEGORIES) -> its groups. Each group starts a page after the category's own
             ones and after those of the modules' MENU, but one that starts with JOIN goes on in the empty slots of the last page, and
             one that starts with FIT does so when they hold all of it.
  SECTIONS   the categories of our own, last in the menu: (title, icon, groups). The icon is a drawing, icon(w, h, level) -> pixels.
  LABELS     a setting's label here, where the module's own needs its section's title to be understood. As there, the last line
             shows on top; at most 8 characters before the newline and 9 after it.

A module with REPLACES or BESIDE keeps its own placement: none of its settings may be named here. Both units share this file: where a
module's XL_SETTINGS differ from its SETTINGS, it names the keys of both, and each unit shows those it has."""
import math
import struct

JOIN, FIT = 'join', 'fit'

STOCK = {
    'Preferences': ((JOIN, 'more_blocks.enabled'),),
    'Footswitches': ((JOIN, *(f'long_press.fs{n}' for n in range(1, 6)), *(f'long_press.fs{n}_hold' for n in (6, 7, 8)),   # 6..8: XL
                      'long_press.hold_time', *(f'long_press.fs{n}_function' for n in range(6, 11))),       # FS9..FS13 on the XL
                     (FIT, 'looper.stop_play', 'looper.dbl_press'), (JOIN, 'more_snapshots.bank_switch')),
    'EXP Pedals': (('exp_display.left', 'exp_display.right'),),
    'Displays': (('bpm.font', 'bpm.color', 'bpm.dot'),
                 ('breathing_line.motion', 'breathing_line.color', 'breathing_line.speed', 'breathing_line.thickness',
                  'breathing_line.views')),
}
LABELS = {
    'bpm.font': b'Size\nBPM Font', 'bpm.color': b'Color\nBPM', 'bpm.dot': b'Position\nBPM Dot',
    'breathing_line.motion': b'Type\nBreathing', 'breathing_line.color': b'Color\nBreathing',
    'breathing_line.speed': b'Speed\nBreathing', 'breathing_line.thickness': b'Size\nBreathing',
    'gr.seg_size': b'Size\nGR Meter', 'gr.show_db': b'dB\nGR Meter',
    'dsp_meter.browser': b'Browser\nDSP Meter', 'dsp_meter.blocks': b'Blocks\nDSP Meter', 'dsp_meter.total': b'Total\nDSP Meter',
}

DESIGN, HALF, SAMPLES = 44.0, 0.75, 4           # an icon's design square, half a stroke in pixels (the stock icons', at both sizes),
                                                # samples a pixel and axis


def _box(x, y, cx, cy, w, h, r):
    """The distance of (x, y) from the edge of a w x h box around (cx, cy) with corners of radius r, below 0 inside."""
    qx, qy = abs(x - cx) - w / 2 + r, abs(y - cy) - h / 2 + r
    return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r


def _plus(x, y, half):
    """The Floor's LoXtra icon (tools/patch_floor_menu.py icon): a rounded square with a plus in it."""
    dx, dy = abs(x - 22), abs(y - 22)
    return abs(_box(x, y, 22, 22, 34, 34, 6)) <= half or (dx <= 9 and dy <= half) or (dy <= 9 and dx <= half)


def _bars(x, y, half):
    """Three level bars on one base line."""
    return any(abs(_box(x, y, cx, 39 - h / 2, 8, h, 2)) <= half for cx, h in ((9, 16), (22, 34), (35, 24)))


def _drawing(on):
    def icon(w, h, level):
        """w x h RGB565 pixels, column by column from the bottom as Entry 8 has them: grey line art on black, level 0..1."""
        scale = min(w, h) / DESIGN
        ox, oy = (w / scale - DESIGN) / 2, (h / scale - DESIGN) / 2
        half = HALF / scale
        steps = [(i + .5) / SAMPLES for i in range(SAMPLES)]
        out = bytearray()
        for px in range(w):
            for py in reversed(range(h)):
                n = sum(on((px + i) / scale - ox, (py + j) / scale - oy, half) for i in steps for j in steps)
                v = level * n / SAMPLES ** 2
                out += struct.pack('<H', round(31 * v) << 11 | round(63 * v) << 5 | round(31 * v))
        return bytes(out)
    return icon


SECTIONS = (
    ('Meters', _drawing(_bars), (('gr.seg_size', 'gr.show_db'), ('dsp_meter.browser', 'dsp_meter.blocks', 'dsp_meter.total'),
                                 ('io_meter.show', 'io_meter.number'))),
    ('LoXtra', _drawing(_plus), (('inst_level.instrument', 'inst_level.level', 'dist_xover.auto_gain'),)),
)


def placed():
    """Every setting named here, in menu order."""
    groups = [g for gs in STOCK.values() for g in gs] + [g for _, _, gs in SECTIONS for g in gs]
    return [name for g in groups for name in g if name not in (JOIN, FIT)]
