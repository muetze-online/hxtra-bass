#!/usr/bin/env python3
"""patch_floor_gr.py - the GR Meter on the Helix Floor's Home screen (floor_overlay feature gr, both bases): ten lights on
the line between the signal flow and the block panel, or at a screen edge, for each compressor whose Mtr Size is on, the first two in
path order, as the HX Stomp's tools/features/gr.py; a 3-Band Comp has a stack of three thin bars. The stock meter in a compressor's panel stays as it is.

  Entry 4, 5, 0  the knobs Mtr Position, Mtr Direction and Mtr Size (Off by default) after the own ones of the fourteen compressors
                 (patch_comp.py's records, blobs and counts; the state records' second word the Floor's, STATE_TAG)
  Entry 0        src/m4/floor/floor_gr.s behind segment 0 (patch_floor_mirror.add_code), entered by
                 gr_tick   the beat task's 1 ms sleep call (SLEEP_SITE), before what was there: the meter's clock
                 gr_panel  the block panel's paint call (PAINT_SITE), after what was there
                 gr_home   the Home view's paint pointer (PAINT_LIT), after what was there
The two calls are out of a bl's reach of segment 0, so they go over ENTRIES, two jumps in the unused Entry 2 copy under Breathing
Line's window. After the second one comes the address of the module's gr_covered (nonzero while lights are at Middle, over
the line), by which patch_floor_breathing_line.py finds it: the line holds still then, as on the Stomp. So the feature goes after every other one that
takes these places (dsp_meter, bpm) and before breathing_line.

Mtr Position: Middle (on the line), Top, Left, Bottom, Right. Global Settings > Displays, as the Stomp's GR Meter section:
"GR Meter / Size" Large (the default, the ten lights), Small (24 segments of 1 dB) or Number (the reduction in tenths of a dB, no bar),
"GR Meter / dB" Off (the default) or On (the bars and the reduction in whole dB). SETTINGS gives them to patch_floor_menu.py, which makes
their limits, value texts and page. Each compressor has its own number, a 3-Band Comp its largest band's, at the end its bars fill
toward; two at one Position move apart. At Left and Right they stand in the free rows between the paths' blocks, one above the other,
as the Home view's input images say where the paths are; with Number at the edge itself. At Top they stand under the title bar's
snapshot icon in either Direction, two side by side, the first compressor's left. I/O Meters' strip has those rows while it shows:
patch_floor_iometer.py writes where its setting is into gr_io, the word before gr_top, and the number stays at its bars' end then.

With EXP Display in the firmware patch_floor_exp_display.py writes where its two settings are into gr_exp, the word before gr_covered:
while one shows a pedal, Right's bars and numbers end left of its columns.

Other than on the Stomp: the Home screen shows the selected block's panel too, so there is no Edit view with rules of its own; at
Middle a stack is no lower than a single bar, whose lowest row is 354 (355 on is the stock meter's scale), its bars are 1 px apart
there, and a number stays above that row; at Left and Right a number lies beyond both compressors' bars, not at their end.

The module holds the Stomp's code for the subscriptions, the knobs and the bars line for line, but for the Floor's offsets in the
DSP model, its 32 blocks with their IDs, its own unsubscribe and a slot gone silent (CHANGES): selecting another block takes the
subscriptions with the stock meter's, so the meter subscribes again after about half a second and holds its last value until then.
shared() makes those blocks from src/m4/gr.s; patch() refuses a module they are not in. A change of the Stomp's blocks goes into
floor_gr.s too (drifted() names them).
Floor functions (CALLED) and what the module relies on were read in the stock image (Ghidra, disassembly) and on a unit
2026-12-20. Checked: tests/test_floor_gr.py (emulator, on the built images of both bases)."""
import hashlib
import os
import struct
import types

import kit_patch_amp as kp
import l6ia
import patch_amp as pa
import patch_comp
import patch_dist
import patch_floor_bpm as bpm
import patch_floor_breathing_line as bl
import patch_floor_gate
import patch_floor_tap_color as tc
from features import gr
from patch_floor_mirror import add_code, assemble, jump, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_gr.s')
STOMP_MODULE = 'src/m4/gr.s'
STOMP_SRC = os.path.join(ROOT, STOMP_MODULE)

# Device block: Helix Floor 3.80.0, Entry 0
FLOOR = types.SimpleNamespace(redraw=0x2808a061, repaint_shift=26, dsp_ptr=0x284e5758, dsp_lock=0x2813e63d, dsp_unlock=0x2813e655)
CALLED = {           # gr.CALLED's on the Floor: {name: (address, first bytes, what)}
    'event': (0x28125f08, '2de9f04383b0', "the block's event record of a name"),
    'subscribe': (0x281167e8, '084611461a46009b', 'the subscribe'),
    'ctx': (0x281474c0, '014b18687047', "the UI's model context"),
    'knob_get': (0x2814a834, '2de9f04385b0', "the knobs' parameter getter"),
}
STOCK = (            # what else the module relies on: (address, bytes, what)
    (0x1000fc7c, '70b503681e68b4690546306879f0aefa', "the unsubscribe gr_unlink stands in for: a block's list at its handle + 0x18, "
                                                     'its lock *handle'),
    (0x100891e8, 'f8b50746fff7f0ff', "the list's lock"),
    (0x1008929c, '70b50446fff78aff', "the list's unlock"),
    (0x2813e63c, '20b9044b18680830', "the DSP model's lock"),
    (0x2813e654, '20b9044b18680830', '... and its unlock'),
    (0x2808ee28, '20b1002201230262', "DIRTY, as patch_floor_breathing_line's"),
    (0x2808ee38, '0148c7f0d1bc', 'WLOCK'),
    (0x2808ee44, '0148c7f0d7bd', 'WUNLOCK'),
    (0x2808a060, '70b50e4e05463046', 'the redraw request'),
)
SEG_SIZE, SHOW_DB = gr.SETTINGS
SETTINGS = (         # spare main-store IDs (HX Unbound Floor FINDINGS), as patch_floor_breathing_line.SETTINGS; their records: floor_gr.s
    (132, b'GR Meter\nSize', SEG_SIZE.values, SEG_SIZE.default),
    (119, b'GR Meter\ndB', SHOW_DB.values, SHOW_DB.default),
)
SLEEP_SITE, SLEEP_ARG, SLEEP = bpm.SLEEP_SITE, bpm.SLEEP_ARG, bpm.SLEEP
PAINT_SITE, PAINT_BEFORE, PANEL_PAINT = bl.PAINT_SITE, bl.PAINT_BEFORE, bl.PANEL_PAINT
PAINT_LIT = bpm.PAINT_LIT
ENTRIES, ENTRIES_LEN = bl.GR_PANEL - 8, 0x20   # gr_tick's jump, gr_panel's jump, gr_covered's address
ENTRIES_MD5 = '162f8df5978330fb0bb9f6b28133e7bf'            # its stock bytes (Entry 2's, as the copy has them)

# gr.s's blocks in floor_gr.s: name -> (first line's start, the start of the line after the last)
BLOCKS = {
    'equates': ('.equ MAXC, 2', '.if GR_XL'),
    'frame': ('frame:', 'stockdiv:'),                       # with barword
    'repaint': ('repaint:', 'layout:'),
    'lights': ('lights:', '.if !GR_XL'),                    # with colours
    'segcolours': ('segcolours:', '.endif'),
    'names': ('comps:', 'data:'),
    'abo_at': ('abo_at:', '.if !GR_XL'),
    'barat': ('barat:', 'barbufs:'),
    'bars': ('bars:', 'live:'),                             # with fdb, fstep and knob
    'live': ('live:', 'drop:'),
    'drop': ('drop:', '.thumb_func'),
    'event': ('event:', 'sync:'),
    'sync': ('sync:', '.ltorg'),
}
CHANGES = {          # what differs on the Floor, in these blocks: name -> [(the Stomp's text, the Floor's, how often)]
    'equates': [
        ('.endif\n', '', 1),           # of the Stomp's and the XL's MAXC
        ('@ the first two in path order, as the Helix Floor meters them\n', '@ compressors metered: the first two in path order\n', 1),
        ('.equ STALE, 1024                    @ a slot silent that long reads 0 dB and has sync subscribe afresh (about 1 s: [hypothesis] ~1 kHz frames)\n',
         '.equ STALE, 384                     @ a slot silent that long has sync subscribe afresh, silent twice as long it reads 0 dB (0.5 to 0.7 s:\n'
         '                                    @ 570 to 760 frames/s; its events come every 100 ms, 306 ms apart at most [verified on unit, 2026-12-20])\n', 1),
    ],
    'frame': [
        ('    orr r0, r0, #0x70\n', '    orr r0, r0, #0x70\n'
         "    orrs r0, r4                     @ of a stack: gr_draw's lowest row\n", 1),
    ],
    'bars': [             # the meter after the stock meter's end took our subscriptions: shorter, and the last value instead of dark
        ('    ldr r1, [r6, #S_AGE]\n'
         '    cmp r1, #STALE\n'
         "    bhs bquiet                      @ silent for a second: 0 dB, as sync's resubscribing will bring the events back\n"
         '    adds r1, #1\n'
         '    str r1, [r6, #S_AGE]\n'
         '    ldr r0, [r6, #S_VAL]\n'
         '    cmp r1, #STALE\n'
         '    bne bread\n',
         '    ldr r1, [r6, #S_AGE]\n'
         '    adds r1, #1\n'
         '    str r1, [r6, #S_AGE]\n'
         '    ldr r0, [r6, #S_VAL]\n'
         '    cmp.w r1, #2 * STALE\n'
         '    bhs bquiet                      @ silent after the new subscription too: 0 dB, and from the start again\n'
         '    cmp.w r1, #STALE\n'
         "    bne bread                       @ the last value stays until the new subscription's first event\n", 1),
        ('bquiet:\n'
         '    movs r0, #0\n',
         'bquiet:\n'
         '    movs r0, #0\n'
         '    str r0, [r6, #S_VAL]\n'
         '    str r0, [r6, #S_AGE]\n', 1),
    ],
    'live': [
        ('    add.w r2, r0, #0x4400\n    ldr r2, [r2]\n', '    add.w r2, r0, #0x5000\n    ldr r2, [r2, #0x60]\n', 1),
        ('    cmp r4, #16\n', '    cmp r4, #32\n', 1),
    ],
    'drop': [
        ('    ldr r3, =GR_UNSUBSCRIBE\n    blx r3\n', '    bl gr_unlink\n', 1),
    ],
    'sync': [
        ('    add.w r1, r5, #0x4400\n    ldr r1, [r1]\n', '    add.w r1, r5, #0x5000\n    ldr r1, [r1, #0x60]\n', 1),
        ('    cmp r4, #8\n    ite lo\n    addlo r0, r4, #1                @ IDs 1..8 are records 0..7, 11..18 records 8..15 (selected)\n'
         '    addhs r0, r4, #3\n',
         '    and r0, r4, #15                 @ record 16 p + k is ID 20 p + k + 1 on path p\'s first row, + 3 on its second\n'
         '    cmp r0, #8\n    ite lo\n    addlo r0, #1\n    addhs r0, #3\n    lsr.w r12, r4, #4\n'
         '    add.w r12, r12, r12, lsl #2\n    add.w r0, r0, r12, lsl #2\n', 1),
        ('    cmp r4, #16\n', '    cmp r4, #32\n', 1),
        ('    add.w r0, r5, #0x4400\n    ldr r8, [r0, #8]\n', '    add.w r0, r5, #0x5000\n    ldr r8, [r0, #0x68]\n', 1),
        ("    add.w r0, r5, #0x4400\n    ldr r8, [r0, #8]                @ the events' owner table, the app's word 0x1102\n",
         "    add.w r0, r5, #0x5000\n    ldr r8, [r0, #0x68]             @ the events' owner table\n", 1),
        ('    str r0, [r11]\n'
         '    ldr r0, [r11, #0x20]\n'
         '    str r0, [r11, #4]\n'
         '    ldrb r0, [r11, #0x1c]\n'
         '    strb r0, [r11, #8]\n'
         '    movs r0, #0\n'
         '    str r0, [r11, #S_VAL]\n'
         '    str r0, [r11, #S_AGE]\n',
         '    ldr r1, [r11]\n'
         '    str r0, [r11]\n'
         '    subs r1, r1, r0                 @ 0: the event this slot had before, whose last value stays until the next one comes\n'
         '    ldr r0, [r11, #0x20]\n'
         '    ldr r2, [r11, #4]\n'
         '    str r0, [r11, #4]\n'
         '    subs r2, r2, r0\n'
         '    orrs r1, r2\n'
         '    ldrb r0, [r11, #0x1c]\n'
         '    ldrb r2, [r11, #8]\n'
         '    strb r0, [r11, #8]\n'
         '    subs r2, r2, r0\n'
         '    orrs r1, r2\n'
         '    beq subkept\n'
         '    movs r0, #0\n'
         '    str r0, [r11, #S_VAL]\n'
         '    str r0, [r11, #S_AGE]\n'
         'subkept:\n', 1),
    ],
}


def block(text, name):
    """The lines of BLOCKS[name] in the source text."""
    first, after = BLOCKS[name]
    lines = text.splitlines(keepends=True)
    start = [i for i, ln in enumerate(lines) if ln.startswith(first)]
    if len(start) != 1:
        raise SystemExit(f'patch_floor_gr.py: {len(start)} lines start with {first!r} in {STOMP_MODULE}')
    end = next((i for i in range(start[0] + 1, len(lines)) if lines[i].startswith(after)), None)
    if end is None:
        raise SystemExit(f'patch_floor_gr.py: no {after!r} after {first!r} in {STOMP_MODULE}')
    return ''.join(lines[start[0]:end])


def shared(text=None):
    """{name: its text in floor_gr.s}: the Stomp's blocks with CHANGES."""
    text = open(STOMP_SRC).read() if text is None else text
    out = {}
    for name in BLOCKS:
        b = block(text, name)
        for old, new, n in CHANGES.get(name, ()):
            if b.count(old) != n:
                raise SystemExit(f'patch_floor_gr.py: {name} of {STOMP_MODULE} has {b.count(old)} times, not {n}: {old!r}')
            b = b.replace(old, new)
        out[name] = b
    return out


def drifted(floor=None, text=None):
    """The shared blocks floor_gr.s does not have as they are now in the Stomp's source."""
    floor = open(SRC).read() if floor is None else floor
    return [name for name, b in shared(text).items() if floor.count(b) != 1]


def head(meta):
    """What goes before floor_gr.s: gr.inc's macros from the Floor's Entry 4, and the Floor's addresses as gr.profile_inc() names them."""
    inc, = gr.inc(gr.comp_names(meta), gr.comp_knobs(meta), gr.event_names(meta)).values()
    values = {'GR_XL': 0, 'GR_REDRAW': FLOOR.redraw, 'GR_REPAINT_SHIFT': FLOOR.repaint_shift, 'GR_DSP_PTR': FLOOR.dsp_ptr,
              'GR_DSP_LOCK': FLOOR.dsp_lock, 'GR_DSP_UNLOCK': FLOOR.dsp_unlock}
    values.update({f'GR_{name.upper()}': va + 1 for name, (va, _, _) in CALLED.items()})
    return inc + ''.join(f'.equ {name}, {value:#x}\n' for name, value in values.items())


def module(meta):
    """(code, symbols) for the image with this Entry 4; the code's gr_else words are the stock's."""
    return assemble(SRC, head(meta))


def add_knobs(e0, e3, e4, log=print):
    """(Entry 0, Entry 4, Entry 5) with the knobs on each compressor (patch_comp.patch_comp's steps at the Floor's entries)."""
    before, before_e3 = kp.parse_entry3_full(e3), e3
    e3, S = patch_comp.e3_add_strings(e3, patch_comp.knob_strings())
    assert patch_comp.models_view(before) == patch_comp.models_view(kp.parse_entry3_full(e3)), 'the string move changed a model'
    assert patch_comp.slot_lists(before_e3) == patch_comp.slot_lists(e3), 'the string move changed a slot list'
    n = len(patch_comp.GR_KNOBS)
    for name in patch_comp.COMP_MODELS:
        m = kp.find_model(kp.parse_entry3_full(e3), name)
        assert m['name'] == name, name
        e3, first, old = patch_comp.e3_add_knobs(e3, name, S)
        e3 = patch_floor_gate.state_tags(e3, m['idx'], old)
        w4 = struct.unpack('<%dI' % (len(e4) // 4), e4)
        b = patch_comp.blob_add_knobs(pa.entry4_blob.blob(w4, m['blob_index']), first)
        e4 = patch_comp.e4_replace_blob(e4, m['blob_index'], b)
        e0 = patch_dist.e0_set_param_counts(e0, m['words'][2], old, old + n)
        chk = kp.parse_entry3_full(e3)['models'][m['idx']]
        assert [p['slot'] for p in chk['params']] == list(range(1, old + 1 + n))
        assert not pa.pmap_slots_without_param(e4, m['blob_index'], chk['params'])
        log(f'[+] Helix Floor: {name}: Mtr Position, Direction, Size on slots {first}..{first + n - 1}')
    return e0, e3, e4


def patch_code(e0, meta, log=print):
    """Entry 0 with the module and its three places, for the Entry 4 it goes with."""
    bad = drifted()
    if bad:
        raise SystemExit(f'patch_floor_gr.py: floor_gr.s differs from {STOMP_MODULE} in {", ".join(bad)}')

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    for va, want, what in (*CALLED.values(), *STOCK):
        want = bytes.fromhex(want)
        if rd(va, len(want)) != want:
            raise SystemExit(f'patch_floor_gr.py: {va:#x} ({what}) is not stock: {rd(va, len(want)).hex()}')
    before = []
    for site, arg, what in ((SLEEP_SITE, SLEEP_ARG, "the beat task's sleep"), (PAINT_SITE, PAINT_BEFORE, "the panel paint's call")):
        word = rd(site, 4)
        if rd(site - 4, 4) != arg or word[1] & 0xf8 != 0xf0 or word[3] & 0xd0 != 0xd0:
            raise SystemExit(f'patch_floor_gr.py: {site:#x} is not {what}: {rd(site - 4, 8).hex()}')
        before.append(bl.bl_target(site, word) | 1)
    before += struct.unpack('<I', rd(PAINT_LIT, 4))
    if not before[2] & 1:
        raise SystemExit(f"patch_floor_gr.py: the Home view's paint is no code address: {before[2]:#x}")
    rd(before[2] & ~1, 2)
    if hashlib.md5(rd(ENTRIES, ENTRIES_LEN)).hexdigest() != ENTRIES_MD5:
        raise SystemExit(f'patch_floor_gr.py: {ENTRIES:#x}..{ENTRIES + ENTRIES_LEN:#x} in the Entry 2 copy is in use')

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new
    e0 = bytearray(e0)
    bl.put_labels(rd, put, SETTINGS, 'patch_floor_gr.py')
    code, sym = module(meta)
    code = bytearray(code)
    struct.pack_into('<3I', code, sym['gr_else'], *before)
    e0, va = add_code(bytes(e0), bytes(code))
    e0 = bytearray(e0)
    for at, new in ((ENTRIES, jump(va + sym['gr_tick'])), (ENTRIES + 8, jump(va + sym['gr_panel'])),
                    (ENTRIES + 16, struct.pack('<I', va + sym['gr_covered'])),
                    (SLEEP_SITE, tc.bl(SLEEP_SITE, ENTRIES)), (PAINT_SITE, tc.bl(PAINT_SITE, ENTRIES + 8)),
                    (PAINT_LIT, struct.pack('<I', (va + sym['gr_home']) | 1))):
        put(at, new)
    log(f'[+] Helix Floor: GR Meter, {len(code)} B of M4 code at {va:#x}; after the tick {before[0]:#x}, the panel paint '
        f'{before[1]:#x} and the Home paint {before[2]:#x}')
    return bytes(e0)


def patch(l6ia_bytes, log=print):
    """The feature: the knobs, then the meter."""
    i_meta, i_db = patch_dist.FLOOR_DEV['META'], patch_dist.FLOOR_DEV['DB']
    e0, e3, e4 = add_knobs(*(kp.get_entry_swapped(l6ia_bytes, i) for i in (0, i_meta, i_db)), log=log)
    return l6ia.rebuild_archive(l6ia_bytes, {0: patch_code(e0, e3, log), i_meta: e3, i_db: e4})[0]
