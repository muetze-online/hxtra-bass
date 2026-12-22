"""Instrument Level: Global Settings > Instrument, for a player with several basses. Active Instr. picks one of seven instruments,
Instr. Level sets that instrument's own level (-15..+15 dB in 0.5 dB steps, a click 0 dB), so every preset gets the same signal
from each. A preset's Guitar Pad (Input block) can hold a level too, -12..+12 dB, instead of the pad. M4 only: src/m4/inst_level.s
sends the sum (at most +20 dB) to the app's inputGain.0 and .1, which the stock firmware has and never sets, for each path whose
source is the instrument input; Return and USB stay at 0 dB (docs/research/features/inst-level.md).

One virtual ID serves the seven levels: its table entry in src/m4/virtual_settings.s names a container and a first bit, and
inst_level.s points it at the picked instrument's field. tools/setting_ids.py holds the seven fields (FIELDS)."""
import patch_menu as pm
import setting_ids
from features import Setting

FLAG = 'HX_INST_LEVEL'
TITLE = 'Instrument'
ORDER = 120
MODULE = 'src/m4/inst_level.s'
VIRTUAL_MODULE = 'src/m4/virtual_settings.s'
INSTRUMENTS = 7
LEVEL_DB = tuple(i / 2 for i in range(-30, 31))


def db_text(db):
    return b'0.0dB' if db == 0 else b'%+.1fdB' % db


SETTINGS = (
    Setting('instrument', b'Instr.\nActive', tuple(b'Inst %d' % (i + 1) for i in range(INSTRUMENTS))),
    Setting('level', b'Level\nInstr.', tuple(db_text(db) for db in LEVEL_DB), default=LEVEL_DB.index(0), from_default=True),
)

SELECT, SELECT_STOCK = 0x28df56c8, bytes.fromhex('f0b5 85b0')       # (ctx, app, path, source); push {r4-r7, lr}; sub sp, #0x14
STORE, STORE_STOCK = 0x28e1f0d8, bytes.fromhex('2de9 f041')         # the main store's write (ID, ...); push.w {r4-r8, lr}
CHANGED, CHANGED_STOCK = 0x28dceb30, bytes.fromhex('70b5 1029')     # Global Settings' repaint of a changed slot (view, ID)
PAGE, PAGE_STOCK = 0x28dce854, bytes.fromhex('2de9 f047')           # and of a page (view), as after a click's reset
PAD_ID = 0x86                       # a preset's Guitar Pad
RESET_CALL, RESET = 0x28dcf346, 0x28e1fe98                          # the Global Settings reset's last step
PARAM_FIND, PARAM_SEND = 0x28df35a0, 0x28df35e8


def level_fields():
    """(container, first bit) of each instrument's level: the setting's own field is the first instrument's."""
    cid, bit, _ = setting_ids.packing()[setting_ids.by_name()['inst_level.level']]
    return [(cid, bit)] + [(c, b) for c, b, _, name, _ in setting_ids.FIELDS if name.startswith('inst_level.level')]


def inst_inc(level_entry):
    words = {'PARAM_FIND': PARAM_FIND | 1, 'PARAM_SEND': PARAM_SEND | 1, 'GET_VALUE': pm.GET_VALUE | 1, 'CHANGED': CHANGED | 1,
             'LEVEL_ENTRY': level_entry}
    return ''.join(f'.equ {name}, {value:#x}\n' for name, value in words.items()) + \
        '.macro IL_FIELDS\n' + ''.join(f'    .byte {c}, {b}\n' for c, b in level_fields()) + '.endm\n'


def apply(p):
    m = p.module(MODULE, inc={'inst_level.inc': inst_inc(p.virt_entries[p.id('inst_level.level')])})
    p.chain_entry(SELECT, SELECT_STOCK, after=m['il_select'])
    p.chain_entry(STORE, STORE_STOCK, after=m['il_stored'])
    p.chain_entry(CHANGED, CHANGED_STOCK, after=m['il_changed'])
    p.chain_entry(PAGE, PAGE_STOCK, before=m['il_page_before'], after=m['il_page'])
    p.chain_bl(RESET_CALL, RESET, after=m['il_reset'])
