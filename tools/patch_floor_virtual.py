#!/usr/bin/env python3
"""patch_floor_virtual.py - virtual Global Settings on the Helix Floor (floor_overlay feature virtual, added by itself with a feature
that has some), as the HX Stomp's engine (tools/patch_menu.py, src/m4/virtual_settings.s): settings beyond the spare IDs of the
store, each a few bits of one saved record (floor_setting_ids).

src/m4/floor/floor_virtual.s, behind Entry 0's segment 0 or in the Unbound base's hole (patch_floor_mirror.add_code), answers the
firmware's accessors for the virtual IDs (JUMPS). Loading, saving, Restore Global Settings, HX Edit's backup and factory reset need
nothing: they carry the container's 32 bits, and the stock's default there reads as every setting's own.

For a feature with virtual settings:
1. a line for each in floor_setting_ids.VIRTUAL;
2. its settings as SETTINGS here: (ID, label, choices, default); choices a tuple of texts, or the highest value (then
   the feature has the value texts, like patch_floor_inst_level). patch_floor_menu takes range, default and texts from it;
3. a page or a place on one in patch_floor_menu.PAGES;
4. to read one: head(name) before its module (patch_floor_mirror.assemble) and there VIRTUAL_GET rd, rt, NAME - no call, no lock - or
   the firmware's own accessor 0x28150828 (ID, {type, value}).
A module that has to act on a change jumps over the setter 0x2814f448 after this feature; it gets the virtual ID there.

After inst_level (setter, knob) and before menu, which finds the settings by this module's table (installed).
Checked 2026-12-23: tests/test_floor_virtual.py (emulator, on the built images of both bases). On a unit 2026-12-27 and -28
(stock base, with virtual_test): the page, its knobs and presses, a cold start and a factory reset."""
import os
import struct

import floor_setting_ids as ids
import kit_patch_amp as kp
import l6ia
import m4asm
from features import label_color
from patch_floor_mirror import add_code, jump, offset
from patch_floor_preset_color import COLOURS

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_virtual.s')

# The test page's: every kind of field, for the emulator and a unit; no other use (feature virtual_test, not for a release)
TEST_SETTINGS = ((ids.field('virtual_test.choice')[0], b'Virtual\nChoice', tuple(b'Choice %d' % i for i in range(8)), 5),
                 (ids.field('virtual_test.switch')[0], b'Virtual\nSwitch', (b'Off', b'On'), 0))
BPM = ((ids.field('bpm.font')[0], b'BPM\nFont Size', (b'XL', b'L', b'M', b'S', b'Off'), 1),
       (ids.field('bpm.color')[0], b'BPM\nColor', (b'White', b'Gray', b'Red', b'Orange', b'Yellow', b'Green', b'Cyan', b'Blue', b'Purple', b'Tempo'), 0),
       (ids.field('bpm.dot')[0], b'BPM\nDot Position', (b'Left', b'Right', b'Off'), 0))
HOLD = (b'Off', b'Tuner', b'FS13', b'FS14', b'FS15', b'FS16', b'FS17', b'PresetUp', b'PresetDn', b'SnpshtUp', b'SnpshtDn', b'FS Mode', b'GlobalEQ')
FUNCTION = (b'Tuner', b'Stomp', b'Bank Up', b'Bank Dn', b'PresetUp', b'PresetDn', b'SnpshtUp', b'SnpshtDn', b'FS Mode', b'TogglEXP', b'GlobalEQ')
HOLDS = tuple((ids.field(f'long_press.fs{n}')[0], b'Hold\nFS%d' % n, HOLD, 0) for n in (1, 2, 3, 4, 5, 7, 8, 9, 10, 11))
FUNCTIONS = tuple((ids.field(f'long_press.fs{n}')[0], b'Function\nFS%d' % n, FUNCTION, 1) for n in range(13, 18))
HOLD_TIME = ((ids.field('long_press.time')[0], b'Hold Time', tuple(b'%d.%d s' % divmod(t, 10) for t in range(4, 11)), 6),)
LOOPER = ((ids.field('looper.stop_play')[0], b'Looper\nStop>Ply', (b'Press', b'Release'), 0),
          (ids.field('looper.dbl_press')[0], b'Looper\nDblPress', (b'Release', b'Stock'), 1))
IO_SETTINGS = ((ids.field('io_meter.show')[0], b'I/O Meter\nSource', (b'Off', b'1/4"', b'XLR', b'Digital', b'USB'), 0),
               (ids.field('io_meter.number')[0], b'I/O Meter\nNumber', (b'Off', b'Live', b'Max 10s'), 0))
AUTO_GAIN = ((ids.field('auto_gain.switch')[0], b'Dist Mix\nAuto-Gain', (b'Off', b'On'), 0),)
EXP = (b'Off', b'EXP 1', b'EXP 2', b'EXP 3', b'Auto')
EXP_SETTINGS = ((ids.field('exp_display.upper')[0], b'Home EXP\nUpper', EXP, 0), (ids.field('exp_display.lower')[0], b'Home EXP\nLower', EXP, 0))
LABEL = ((ids.field('label_color.color')[0], b'Label\nColor', tuple(COLOURS[i] for i in label_color.PALETTE), 0),)      # Turquoise first
SETTINGS = {'auto_gain': AUTO_GAIN, 'bpm': BPM, 'long_press': HOLDS + FUNCTIONS + HOLD_TIME, 'looper': LOOPER, 'io_meter': IO_SETTINGS,
            'exp_display': EXP_SETTINGS, 'label_color': LABEL,
            'virtual_test': TEST_SETTINGS}      # feature -> ((virtual ID, label, choices or highest value, default), ...)

# Device block: Helix Floor 3.80.0, Entry 0
JUMPS = (                                       # a firmware function's start, its first bytes, our entry, where one before us goes
    (0x28150828, 'b0f5bf7f06d33249', 'vs_get', None, "a setting's value"),
    (0x2814f2a8, '38b504462d480d46', 'vs_get2', None, "a setting's value, the setter's and the knob's own"),
    (0x28150be8, 'cb2810b50c4622d9', 'vs_limits', None, "a setting's record"),
    (0x28150bac, 'cb280dd9fa388328', 'vs_class', None, "a setting's store"),
    (0x28094020, '70b5a0f1be030d46', 'vs_label', None, "a setting's label"),
    (0x280940e4, '70b5a0f1be030d46', 'vs_short', None, "a setting's short label"),
    (0x2814f448, '2de9f04f0d468db0', 'vs_set', 'vs_set_else', "the Global Settings' setter"),
    (0x28150cb0, '2de9f04196b00e46', 'vs_turn', 'vs_turn_else', "a setting's knob"),
    (0x28150930, '10b5882982b01346', 'vs_click', 'vs_click_else', 'a setting to its default'),
)
STOCK = (                                       # what the module calls, by its first bytes
    (0x281567e0, '5ff800f0', "the mutex's lock"),
    (0x281569f8, '5ff800f0', "the mutex's unlock"),
    (0x28125f98, '014b18687047', "the DSP model's context"),
)
LABELS, LABEL_LEN = 0x28097c58, 27              # the main store's long labels: a container has none
LABEL_MAX = 27                                  # ... and ours at most, its NUL in the 28th byte
ENTRY = 40


def highest(choices):
    return choices if isinstance(choices, int) else len(choices) - 1


def settings(names):
    """The virtual settings of the features among names, in SETTINGS' order."""
    return [s for feature, own in SETTINGS.items() if feature in names for s in own]


def table(chosen):
    """What goes at vs_table."""
    where = {vid: (cid, bit, bits) for vid, cid, bit, bits, name, _ in ids.VIRTUAL if name}
    out = struct.pack('<I', len(chosen))
    for vid, label, choices, default in chosen:
        cid, bit, bits = where[vid]
        top = highest(choices)
        if not 0 <= default <= top < 1 << min(bits, 16) or len(label) > LABEL_MAX:
            raise SystemExit(f'patch_floor_virtual.py: setting {vid:#x} does not fit its {bits} bits, or its label {LABEL_MAX} characters')
        out += struct.pack('<4B2HI', vid, cid, bit, bits, top, default, ids.CONTAINERS[cid]) + label.ljust(ENTRY - 12, b'\0')
    return out


def installed(rd):
    """[virtual ID] of the image's engine, in its table's order; none without it. rd(address, size) -> bytes"""
    site, _, entry, _, _ = JUMPS[0]
    at = rd(site, 8)
    if at[:4] != jump(0)[:4]:
        return []
    _, sym = m4asm.assemble_module(SRC)
    tab = (struct.unpack('<I', at[4:])[0] & ~1) - sym[entry] + sym['vs_table']
    return [rd(tab + 4 + ENTRY * i, 1)[0] for i in range(struct.unpack('<I', rd(tab, 4))[0])]


def head(*names):
    """Lines for a feature's module: VIRTUAL_GET rd, rt, NAME puts the value of the setting ('<feature>.<key>', NAME its name in
    capitals with _ for the dot) into rd; rt is used, the flags too."""
    by_id = {s[0]: s for own in SETTINGS.values() for s in own}
    out = ''
    for name in names:
        vid, cid, bit, bits = ids.field(name)
        _, _, choices, default = by_id[vid]
        assert highest(choices) < 256
        for key, value in (('AT', ids.STORE + ids.RECORD * cid + ids.VALUE), ('PLAIN', ids.CONTAINERS[cid] ^ default << bit),
                           ('BIT', bit), ('BITS', bits), ('MAX', highest(choices)), ('DEFAULT', default)):
            out += f'.equ {name.upper().replace(".", "_")}_{key}, {value:#x}\n'
    return out + '''.macro VIRTUAL_GET rd, rt, name
    ldr \\rd, =\\name\\()_AT
    ldr \\rd, [\\rd]
    ldr \\rt, =\\name\\()_PLAIN
    eor \\rd, \\rd, \\rt
    ubfx \\rd, \\rd, #\\name\\()_BIT, #\\name\\()_BITS
    cmp \\rd, #\\name\\()_MAX
    it hi
    movhi \\rd, #\\name\\()_DEFAULT
.endm
'''


def patch(l6ia_bytes, names, log=print):
    """The image with the virtual settings of the features among names (Entry 0 only)."""
    chosen = settings(names)
    if not chosen:
        raise SystemExit(f'patch_floor_virtual.py: no feature with virtual settings (it goes with {", ".join(SETTINGS)})')
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new
    bad = ids.problems()
    if bad:
        raise SystemExit('patch_floor_virtual.py: floor_setting_ids: ' + '; '.join(bad))
    for va, want, what in STOCK:
        if rd(va, len(want) // 2).hex() != want:
            raise SystemExit(f'patch_floor_virtual.py: {va:#x} ({what}) is not stock: {rd(va, len(want) // 2).hex()}')
    for cid in ids.CONTAINERS:
        if rd(LABELS + LABEL_LEN * cid, 1) != b'\0':
            raise SystemExit(f'patch_floor_virtual.py: container {cid} is a setting of this image, it has a label')
    code, sym = m4asm.assemble_module(SRC)
    assert sym['vs_table'] == len(code)
    code = bytearray(code)
    for va, want, _, before, what in JUMPS:
        got = rd(va, 8)
        if got.hex() == want:
            continue
        if not before or got[:4] != jump(0)[:4]:
            raise SystemExit(f'patch_floor_virtual.py: {va:#x} ({what}) is not stock: {got.hex()}')
        code[sym[before]:sym[before] + 4] = got[4:]     # another feature's, which goes on to the stock one
    out, at = add_code(bytes(e0), bytes(code) + table(chosen))
    e0 = bytearray(out)
    for va, _, name, _, _ in JUMPS:
        put(va, jump(at + sym[name]))
    log(f'[+] Helix Floor: {len(chosen)} virtual settings ({", ".join(f"{s[0]:#x}" for s in chosen)}), '
        f'{len(code) + 4 + ENTRY * len(chosen)} B of M4 code at {at:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
