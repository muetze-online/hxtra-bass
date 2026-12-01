"""Auto-Gain: Global Settings > Distortion > Mix Auto-Gain turns the Distortion crossover's auto gain (tools/patch_dist.py: the
Mix knob lowers the wet signal by the model's measured gain step, so a turn of Mix keeps the level) On (the default) or Off (the
wet signal as loud as the stock block's, for players who level their presets themselves).

src/m4/auto_gain.s sends the setting inside USB Input Trim (trim + 10000 * (1 + off)) after each send of path A's destination,
after USB Monitor's own trim send (tools/features/usb_monitor.py, whose codes stay below 5000), and at once when the setting
turns; src/sharc/auto_gain.asm takes the band off again and posts it to every auto mixer (tools/patch_autogain.py,
patch_dist.AG_KEY). Without HX_DIST_XOVER no mixer listens, and the setting does nothing. A checkbox in the web page's DSP
features (WEB 'dsp': its DSP code takes Block 3 room, tools/block3.py) and HX_AUTO_GAIN for build.py."""
from features import Setting

FLAG = 'HX_AUTO_GAIN'
WEB = 'dsp'
TITLE = 'Distortion'
SETTINGS = (     # a label's last line shows on top
    Setting('mix', b'Dist Mix\nAuto-Gain', (b'On', b'Off')),
)

SEND_FN = 0x28df5760                # (ctx, app, path, value): a path's destination to the DSP (USB Monitor owns its start)
REBUILD_SEND_A = 0x28dffcc4         # an app's rebuild: bl SEND_FN for path A (path B's follows at 0x28dffcee)
ROUTE = 0x28e002a8                  # (ctx, path, dsp, value): a path's destination of app dsp, checked, then on to SEND_FN
ROUTE_STOCK = bytes.fromhex('41f6ff4c')             # movw r12, #0x1cff
CHANGED = 0x28dceb30                # (view, ID): the Global Settings slot repaint after a change, stock or virtual
CHANGED_STOCK = bytes.fromhex('70b5 1029')          # push {r4-r6, lr}; cmp r1, #0x10
PAGE = 0x28dce854                   # (view): the Global Settings page repaint, as after a click's reset
PAGE_STOCK = bytes.fromhex('2de9 f047')             # push.w {r4-r10, lr}


def apply(p):
    m = p.module('src/m4/auto_gain.s')
    p.chain_bl(REBUILD_SEND_A, SEND_FN, after=m['ag_sent'])
    p.chain_entry(ROUTE, ROUTE_STOCK, after=m['ag_routed'])
    p.chain_entry(CHANGED, CHANGED_STOCK, after=m['ag_changed'])
    p.chain_entry(PAGE, PAGE_STOCK, after=m['ag_page'])
