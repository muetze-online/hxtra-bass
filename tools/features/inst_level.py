"""Instrument Level: Global Settings > LoXtra, for a player with several basses. Active Instr. picks one of seven instruments,
Instr. Level sets that instrument's own level (-15..+15 dB in 0.5 dB steps, a click 0 dB), so every preset gets the same signal
from each. A preset's Guitar Pad (Input block) can hold a level too, -12..+12 dB, instead of the pad. M4 only: src/m4/inst_level.s
sends the sum (at most +20 dB) to the app's inputGain.0 and .1, which the stock firmware has and never sets, for each path whose
source is the instrument input; Return and USB stay at 0 dB (docs/research/features/inst-level.md).

A press on Active Instr. opens the stock name editor for the picked instrument (src/m4/inst_names.s): eight characters, shown as
its choices and kept in records of the main settings store (setting_ids.INST_NAMES). A command of HX Edit's editor service reads
and sets them too (src/m4/inst_names_usb.inc), for the Global Settings window of a patched HX Edit.

One virtual ID serves the seven levels: its table entry in src/m4/virtual_settings.s names a container and a first bit, and
inst_level.s points it at the picked instrument's field. tools/setting_ids.py holds the seven fields (FIELDS)."""
import struct

import patch_menu as pm
import setting_ids
import usb_commands
from features import Setting, io_meter

FLAG = 'HX_INST_LEVEL'
TITLE = 'Instrument'
ORDER = 120                         # after io_meter, whose input side takes the level
MODULE = 'src/m4/inst_level.s'
NAMES_MODULE = 'src/m4/inst_names.s'
VIRTUAL_MODULE = 'src/m4/virtual_settings.s'
INSTRUMENTS = 7
LEVEL_DB = tuple(i / 2 for i in range(-30, 31))


def db_text(db):
    return b'0.0dB' if db == 0 else b'%+.1fdB' % db


SETTINGS = (
    Setting('instrument', b'Instr.\nActive', tuple(b'Inst %d' % (i + 1) for i in range(INSTRUMENTS))),
    Setting('level', b'Level\nInstr.', tuple(db_text(db) for db in LEVEL_DB), default=LEVEL_DB.index(0), from_default=True),
)

PAD_ID = 0x86                       # a preset's Guitar Pad
PAD_DB = tuple(i / 2 for i in range(-24, 25) if i)
WIDENS = ((PAD_ID, Setting('guitar_pad', b'Guitar Pad', (b'Global', b'Off', b'On') + tuple(db_text(db) for db in PAD_DB))),)

SELECT, SELECT_STOCK = 0x28df56c8, bytes.fromhex('f0b5 85b0')       # (ctx, app, path, source); push {r4-r7, lr}; sub sp, #0x14
STORE, STORE_STOCK = 0x28e1f0d8, bytes.fromhex('2de9 f041')         # the main store's write (ID, ...); push.w {r4-r8, lr}
CHANGED, CHANGED_STOCK = 0x28dceb30, bytes.fromhex('70b5 1029')     # Global Settings' repaint of a changed slot (view, ID)
PAGE, PAGE_STOCK = 0x28dce854, bytes.fromhex('2de9 f047')           # and of a page (view), as after a click's reset
RESET_CALL, RESET = 0x28dcf346, 0x28e1fe98                          # the Global Settings reset's last step
UPLOAD_TAKEN_CALL, UPLOAD_TAKEN = 0x28e1bf5e, 0x28d9625c            # HX Edit's Global Settings write (0x56): once it is taken
UPLOAD_REPLY_CALL, UPLOAD_REPLY = 0x28e1bed6, 0x28e160f0            # and its reply, taken or not
EDIT_LOAD_CALL, EDIT_LOAD = 0x28df1fca, 0x28deb1f4                  # a preset from HX Edit: its settings go past the store's write
# The names: the press of a knob in Global Settings (view, slot), the name editor's buttons (event, panel) and cursor (editor, place),
# and the main store's save (in the save worker) and load (at boot)
CLICK, CLICK_STOCK = 0x28dcee60, bytes.fromhex('30b5 837a')         # push {r4, r5, lr}; ldrb r3, [r0, #0xa]
KEY, KEY_STOCK = 0x28dcaddc, bytes.fromhex('30b5 4368')             # push {r4, r5, lr}; ldr r3, [r0, #4]
CURSOR, CURSOR_STOCK = 0x28dcb734, bytes.fromhex('30b5 0f29')       # push {r4, r5, lr}; cmp r1, #0xf
SAVE_CALL, SAVE = 0x28e1eece, 0x28de994c
LOAD_CALL, LOAD = 0x28e206f6, 0x28de9c8c
SLOT_ID, EDITOR, SET_TEXT = 0x28dce650, 0x28d960d4, 0x10002124      # (view, slot) -> ID; -> the editor; (widget, text, length)
SHOW_VIEW, SHOW_PANEL = 0x28d96320, 0x28d9638c
CHAR_SET_LIT = 0x28dcb004           # points at the editor's 81 characters
CHAR_SET = b' ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_+=!@#$&()?:\'",./'
PARAM_FIND, PARAM_SEND = 0x28df35a0, 0x28df35e8
REGISTER_ALL_CALL, REGISTER_ALL = 0x28d96adc, 0x28e1661c           # the boot's call of the editor's command registrations
NO_PARAMS, SEND = 0x28e19204, 0x28e15b30                            # the check of a command without parameters; (stream, seq, status, data, size)
SETTINGS_CTX, SETTER = 0x28e007ec, 0x28e1f8f4                       # () -> its first argument; (it, ID, {type, value}, source)


def level_fields():
    """(container, first bit) of each instrument's level: the setting's own field is the first instrument's."""
    cid, bit, _ = setting_ids.packing()[setting_ids.by_name()['inst_level.level']]
    return [(cid, bit)] + [(c, b) for c, b, _, name, _ in setting_ids.FIELDS if name.startswith('inst_level.level')]


def f32(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def inst_inc(level_entry, io_level=0):
    """level_entry: Instr. Level's table entry; io_level: the I/O Meters' two words for the input's gain, 0 without them."""
    words = {'PARAM_FIND': PARAM_FIND | 1, 'PARAM_SEND': PARAM_SEND | 1, 'GET_VALUE': pm.GET_VALUE | 1, 'CHANGED': CHANGED | 1,
             'SETTINGS_CTX': SETTINGS_CTX | 1, 'SETTER': SETTER | 1, 'LEVEL_ENTRY': level_entry,
             'IO_LEVEL': io_level, 'STEP_UP': f32(10 ** (0.5 / 20)), 'STEP_DOWN': f32(10 ** (-0.5 / 20)),
             'PAD_VALUE': pm.VIRTUAL_ADDRESSES['RECORDS'] + 40 * PAD_ID + 8}
    return ''.join(f'.equ {name}, {value:#x}\n' for name, value in words.items()) + \
        '.macro IL_FIELDS\n' + ''.join(f'    .byte {c}, {b}\n' for c, b in level_fields()) + '.endm\n'


def names_inc(names, char_set, click_stock, key_stock, cursor_stock):
    words = {'SLOT_ID': SLOT_ID | 1, 'EDITOR': EDITOR | 1, 'SET_TEXT': SET_TEXT | 1, 'SHOW_VIEW': SHOW_VIEW | 1,
             'SHOW_PANEL': SHOW_PANEL | 1, 'CLICK_STOCK': click_stock | 1, 'KEY_STOCK': key_stock | 1,
             'CURSOR_STOCK': cursor_stock | 1, 'GET_VALUE': pm.GET_VALUE | 1, 'NAMES': names, 'CHAR_SET': char_set,
             'REGISTER': usb_commands.REGISTER | 1, 'NO_PARAMS': NO_PARAMS | 1, 'SEND': SEND | 1, 'UNSAVED': pm.VIRTUAL_ADDRESSES['DIRTY'],
             'RECORDS_FIRST': pm.VIRTUAL_ADDRESSES['RECORDS'] + 40 * setting_ids.INST_NAMES.start + 8}
    return ''.join(f'.equ {name}, {value:#x}\n' for name, value in words.items())


def apply(p):
    io = p.modules.get(io_meter.MODULE)
    m = p.module(MODULE, inc={'inst_level.inc': inst_inc(p.virt_entries[p.id('inst_level.level')], io['io_level'] if io else 0)})
    p.chain_entry(SELECT, SELECT_STOCK, after=m['il_select'])
    p.chain_entry(STORE, STORE_STOCK, after=m['il_stored'])
    p.chain_entry(CHANGED, CHANGED_STOCK, after=m['il_changed'])
    p.chain_entry(PAGE, PAGE_STOCK, before=m['il_page_before'], after=m['il_page'])
    p.chain_bl(RESET_CALL, RESET, after=m['il_reset'])
    p.chain_bl(UPLOAD_REPLY_CALL, UPLOAD_REPLY, before=m['il_restored'])
    p.setting_received(m['il_restored'])
    p.chain_bl(EDIT_LOAD_CALL, EDIT_LOAD, after=m['il_loaded'])
    char_set = p.u32(CHAR_SET_LIT)
    p.expect(char_set, CHAR_SET, "the name editor's characters")
    click = p.own_entry(CLICK, CLICK_STOCK, "a knob's press in Global Settings")
    key = p.own_entry(KEY, KEY_STOCK, "the name editor's buttons")
    cursor = p.own_entry(CURSOR, CURSOR_STOCK, "the name editor's cursor")
    n = p.module(NAMES_MODULE, inc={'usb.inc': usb_commands.inc('inst_level'), 'inst_names.inc': names_inc(p.value_texts[p.id('inst_level.instrument')], char_set,
                                                                 click.stock, key.stock, cursor.stock)})
    click.to(n['in_click'])
    key.to(n['in_key'])
    cursor.to(n['in_cursor'])
    p.chain_bl(SAVE_CALL, SAVE, before=n['in_save'])
    p.chain_bl(LOAD_CALL, LOAD, after=n['in_loaded'])
    p.chain_bl(RESET_CALL, RESET, after=n['in_reset'])
    p.chain_bl(UPLOAD_TAKEN_CALL, UPLOAD_TAKEN, before=n['in_restored'])
    p.chain_bl(REGISTER_ALL_CALL, REGISTER_ALL, after=n['nu_register'])
