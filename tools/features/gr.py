"""In every build, no switch: the gain-reduction meter on the Home screen and a compressor's Edit view (src/m4/gr.s), set by each compressor block's own
Mtr knobs (tools/patch_comp.py).

Global Settings > GR Meter (HX Stomp only): Segment Size draws it, on Home and in the Edit view, as the ten lights (Large), as 24
segments of 1 dB (Small), or as the reduction alone in tenths, -18.1dB (Number); Show dB adds it in whole dB, -24dB. Each of the first
two compressors has its own number (a 3-Band Comp the largest of its bands), at its bars' end, in a box of its own through numbox.s
(tools/numbox.py). Nothing goes in the DSP: the meter subscribes to each compressor's own GainEvent* events, as the Helix Floor's
meter does, and reads its knobs through the UI's knob getter."""
import types

import numbox
import patch_menu as pm
from features import Setting

XL_PORTED = True
TITLE = 'GR Meter'
SETTINGS = (     # a label's last line shows on top
    Setting('seg_size', b'Size\nSegment', (b'Large', b'Small', b'Number')),
    Setting('show_db', b'Show dB', (b'Off', b'On')),
)
XL_SETTINGS = ()                    # the XL meter keeps its lights alone
ORDER = 90                          # before the breathing line and EXP display, which read this module's state
MODULE = 'src/m4/gr.s'
REPAINT = 16                        # data + 16: nonzero asks for a repaint
SHOWN = 20                          # data + 20 in the module: nonzero while the meter shows
LAYOUT = 40                         # data + 40, while SHOWN: Position (POSITIONS) in bits 8..15, Mtr Size in px in bits 24..30
DRAWN = 48                          # data + 48: the layout on the screen this paint (a bar at Middle first; 0x10 with the number), or 0
STACK, STACK_DROP = 0x80, 5         # the layout's bit for a 3-Band Comp's bars; at Middle they start that far under a single bar
HELD = 64                           # data + 64 (HX Stomp): nonzero while Footswitch View's screen shows; the repaint waits
BARS, BAR, BAR_OFFSET = 6, 32, 8     # btab in the module (NBAR, BAR): a bar's layout, 0 for none, and at + 8 its offset on Home
BOX = (86, 22)                      # nbox (HX Stomp): each compressor's number, NBOX_W x NBOX_H, BOX_ROOM bytes with its text
BOX_ROOM = numbox.size(*BOX) + 12
POSITIONS = ('Middle', 'Top', 'Left', 'Bottom', 'Right')
SIZES = (5, 10, 15, 20)             # Mtr Size S, M, L and XL in px
STACK_SIZES = (3, 5, 6, 7)          # each bar of a 3-Band Comp's stack, 2 px apart

RX_CB_LIT, RX_CB = 0x28da6134, 0x10001095                   # the receive callback of the DSP stream (frames of 256 words)
HOME_CTOR_CALL, HOME_CTOR = 0x28d96c44, 0x28dc91d0          # bl to the Home view's constructor at boot
HOME_PAINT_LIT, HOME_PAINT = 0x28d96e28, 0x28dc8d39         # the Home view's paint function, as registered
EDIT_PAINT_LIT, EDIT_PAINT = 0x28d96da0, 0x28dc27f9         # the Edit view top half's paint (list B), shared with dsp_meter
VIEW_PAINT_LIT, VIEW_PAINT = 0x28d96e38, 0x28d947c9         # the generic list A paint: the Edit view's bottom half and nine others

EVENTS = ('GainEvent', 'GainEventLow', 'GainEventMid', 'GainEventHigh')   # Entry 3 strings: the events a compressor publishes
# The firmware functions gr.s calls for the events and knobs, with their first bytes: {name: (Stomp, XL)}; the XL's found by these
# bytes near where the known Stomp/XL pairs put them
CALLED = {
    'event': ((0x28e00780, 0x28e068a0), '2de9f04182b0', "the block's event record of a name (Helix Floor 0x28125f08)"),
    'subscribe': ((0x28df3614, 0x28df9738), '084611461a46009b', 'the subscribe (Helix Floor 0x281167e8)'),
    'unsubscribe': ((0x28df3620, 0x28df9744), '0846', 'the unsubscribe (Helix Floor 0x281167f4)'),
    'ctx': ((0x28e0eb84, 0x28e14fac), '014b18687047', "the UI's model context"),
    'knob_get': ((0x28e11338, 0x28e17760), '2de9f04385b0', "the Edit view's knob drawer's parameter getter"),
}

STOMP = types.SimpleNamespace(layout=pm.STOMP_MENU, rx_cb_lit=RX_CB_LIT, rx_cb=RX_CB, redraw=0x28db8509, repaint_shift=28,
                                        selected=0x28df0281, dsp_ptr=0x28449e78, dsp_lock=0x28e07845,
                                        dsp_unlock=0x28e0785d)
XL = types.SimpleNamespace(rx_cb_lit=0x28da90b4, rx_cb=RX_CB, redraw=0x28dbb631, repaint_shift=26,
                           selected=0x28df62bd, dsp_ptr=0x2844c5e8, dsp_lock=0x28e0db89,
                                    dsp_unlock=0x28e0dba1, layout=pm.XL_MENU, play_paint_lit=0x28d99a44, play_paint=0x28dcc98d,
                           edit_paint_lit=0x28d99a38, edit_paint=0x28dc5939)
# The XL's panel byte, and the panels its views paint under: Edit's own, and Pedal Edit's over Play (Play's own is 0); while another,
# such as the Menu, has the screen, the views' paints run on under it and the meter stays off
XL_PANEL, XL_EDIT_PANEL, XL_PEDAL_PANEL = 0x28128550, 1, 14
# The XL Play view's middle line is 36 rows above Edit's (breathing_line.py); 37 centres the lights on it, and a 13-row gap between the
# preset name and the tiles takes at most M's 10 px there
XL_PLAY_LIFT, XL_PLAY_MAX = 37, 10
# The XL's Pedal Edit view, MODE held: its tiles are where Play's are, so Play's drawing fits it
PEDAL_PAINT_LIT, PEDAL_PAINT = 0x28d99a60, 0x28dcf911
# Its transitions lock widgets then the view-list mutex, the paint task's reverse: the recursive mutex goes first, as for Play (bpm.py)
PEDAL_LOCKS, PEDAL_SYNCS, WIDGET_LOCK, VIEW_SYNC = (0x28dcf876, 0x28dcf896), (0x28dcf87e, 0x28dcf89e), 0x28e2ad40, 0x28dbb67c
VIEW_MUTEX, MUTEX_LOCK, MUTEX_UNLOCK = 0x281f5d80, 0x28e2af31, 0x28e2ad69


def pedal_edit(p, paint, lock, unlock):
    """paint (if any) after XL Pedal Edit's paint; lock and unlock, the view-list mutex, around its transitions' locking."""
    if paint is not None:
        p.chain_ptr(PEDAL_PAINT_LIT, PEDAL_PAINT, after=paint)
    for site in PEDAL_LOCKS:
        p.chain_bl(site, WIDGET_LOCK, before=lock)
    for site in PEDAL_SYNCS:
        p.chain_bl(site, VIEW_SYNC, after=unlock)


def xl_play_middle_rows(t):
    """middle_rows in the XL Play and Pedal Edit views, as top-down screen rows: lifted XL_PLAY_LIFT rows, at most XL_PLAY_MAX px high."""
    t = min(t, XL_PLAY_MAX)
    bottom = (t + 1) // 2 + 118 - t + XL_PLAY_LIFT
    return 239 - (bottom + t - 1), 239 - bottom


def middle_rows(t):
    """The lowest and highest row the lights cover at Middle and Mtr Size t px: gr.s's layout puts each at y (t + 1) // 2 + 118,
    t px high, and a rectangle widget's layer 6 fills rows [y - t, y)."""
    top = (t + 1) // 2 + 117
    return top - t + 1, top


def stack_rows(t):
    """The lowest and highest row of a stack's three bars of t px at Middle."""
    low = middle_rows(t)[0] - STACK_DROP
    return low, low + 3 * t + 3


def comp_names(e3):
    """The Entry 3 string index of each metered compressor model's name: a block object's model, as the M4 keeps it."""
    import patch_comp as pc
    index = pc.e3_strings(e3)[3]
    return [index[name] for name in pc.COMP_MODELS]


def comp_knobs(e3):
    """Each metered compressor's first GR knob (Mtr Position), as a parameter index: after the model's own parameters."""
    import patch_comp as pc
    import patch_amp as pa
    info = pa.parse_entry3_full(e3)
    out = []
    for name in pc.COMP_MODELS:
        names = [q['name'] for q in pa.find_model(info, name)['params']]
        out.append(names.index(pc.GR_KNOBS[0][0]) if pc.GR_KNOBS[0][0] in names else len(names))
    return out


def event_names(e3):
    import patch_comp as pc
    index = pc.e3_strings(e3)[3]
    return [index[n] for n in EVENTS]


def inc(names, knobs=None, events=None):
    """gr.inc: the compressor models the meter measures, their first GR knobs and the events' names."""
    knobs = knobs if knobs is not None else [0] * len(names)
    events = events if events is not None else [0] * len(EVENTS)
    return {'gr.inc': '@ gr.inc - generated by tools/features/gr.py from the stock Entry 3\n'
                      f'.equ COMP_COUNT, {len(names)}\n.macro COMP_NAMES\n    .hword {", ".join(map(str, names))}\n.endm\n'
                      f'.macro COMP_KNOBS\n    .byte {", ".join(map(str, knobs))}\n.endm\n'
                      f'.equ EV_COUNT, {len(events)}\n.macro EVENTS\n    .hword {", ".join(map(str, events))}\n.endm\n'}


def reader_inc(meter=None, boxes=True):
    """What a module that draws beside the meter reads of it, on the HX Stomp (meter: gr.s's Module; None: a build without it, all 0):
    its bars (btab: GR_BAR_COUNT records, the layout first, 0 for none), its numbers' boxes (nbox, numbox.s) and the word that asks
    for a repaint. Every bar counts: GR_LAYOUT is the first one's alone."""
    at = {'GR_SHOWN': ('data', SHOWN), 'GR_REPAINT': ('data', REPAINT), 'GR_BARS': ('btab', 0), 'GR_BOXES': ('nbox', 0)}
    values = {name: meter[sym] + off if meter else 0 for name, (sym, off) in at.items()}
    values.update({'GR_BAR_COUNT': BARS, 'GR_BAR_SIZE': BAR, 'GR_BAR_OFFSET': BAR_OFFSET, 'GR_BOX_ROOM': BOX_ROOM, 'GR_BOX_H': BOX[1]})
    if boxes:                       # a module with numbox.inc has these
        values.update({f'NB_{k}': numbox.FIELDS[k] for k in ('DRAWN', 'X', 'ROW', 'W')})
    return ''.join(f'.equ {k}, {v:#x}\n' for k, v in values.items())


def profile_inc(profile):
    values = {'GR_XL': int(profile is XL), 'GR_REDRAW': profile.redraw, 'GR_REPAINT_SHIFT': profile.repaint_shift,
              'GR_SELECTED': profile.selected, 'GR_DSP_PTR': profile.dsp_ptr,
              'GR_DSP_LOCK': profile.dsp_lock, 'GR_DSP_UNLOCK': profile.dsp_unlock}
    if profile is XL:
        values.update({'GR_VIEW_MUTEX': VIEW_MUTEX, 'GR_MUTEX_LOCK': MUTEX_LOCK, 'GR_MUTEX_UNLOCK': MUTEX_UNLOCK,
                       'GR_PANEL': XL_PANEL, 'GR_EDIT_PANEL': XL_EDIT_PANEL, 'GR_PEDAL_PANEL': XL_PEDAL_PANEL,
                       'GR_PLAY_LIFT': XL_PLAY_LIFT, 'GR_PLAY_MAX': XL_PLAY_MAX})
    values.update({f'GR_{name.upper()}': va[profile is XL] + 1 for name, (va, _, _) in CALLED.items()})
    return ''.join(f'.equ {name}, {address:#x}\n' for name, address in values.items())


def apply(p):
    profile = XL if getattr(p, 'layout', pm.STOMP_MENU).base == pm.XL_MENU.base else STOMP
    for va, stock, what in CALLED.values():
        p.expect(va[profile is XL], bytes.fromhex(stock), what)
    e3 = p.load(3)
    box = numbox.inc(None if profile is XL else numbox.build(p))     # the number's box: HX Stomp only
    m = p.module(MODULE, inc={**inc(comp_names(e3), comp_knobs(e3), event_names(e3)), 'gr_profile.inc': profile_inc(profile), **box})
    p.chain_ptr(profile.rx_cb_lit, profile.rx_cb, before=m['frame'])
    if profile is XL:
        p.chain_ptr(profile.play_paint_lit, profile.play_paint, after=m['gr_play'])
        p.chain_ptr(profile.edit_paint_lit, profile.edit_paint, after=m['gr_edit'])
        pedal_edit(p, m['gr_play'], m['gr_view_lock'], m['gr_view_unlock'])
        return
    p.chain_bl(HOME_CTOR_CALL, HOME_CTOR, after=m['construct'])
    p.chain_ptr(HOME_PAINT_LIT, HOME_PAINT, before=m['erase'], after=m['draw'])
    p.chain_ptr(EDIT_PAINT_LIT, EDIT_PAINT, after=m['edit_top'])
    p.chain_ptr(VIEW_PAINT_LIT, VIEW_PAINT, after=m['edit_params'])
