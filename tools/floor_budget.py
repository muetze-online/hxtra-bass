#!/usr/bin/env python3
"""floor_budget.py - what a Helix Floor base has room for, and whether a choice of features fits (floor_overlay runs it
before any feature, so a choice that does not fit is refused before a byte is written).

The Floor build starts from one of two bases (tools/floor_overlay.py, BASES): Line 6's stock image, or the HX Unbound
Floor image with its NAM A2 Lite, which fills nearly all of the SHARC's free Block 3. A feature lists what it takes
(NEEDS); the base gives what is free (free()); check() names every resource a choice overdraws.

Resources (unit):
  entry2   B  Entry 2 (SHARC boot stream) below its flash partition (partition_guard.floor_table)
  meta     B  Entry 4 (model metadata) below its partition
  db       B  Entry 5 (model database with Blob 0) below its partition
  blob0    W  Blob 0 below the SHARC's buffer once enlarged (patch_dist.FLOOR_BLOB0_SIZE, either base)
  block3   W  the SHARC's free Block 3 for a feature's DSP code, per DSP (both run the same Entry 2); pinned per base
  m4       B  the M4's code cave in SRAM segment 0 for a feature's M4 code (patch_floor_mirror.add_code); pinned per base
  mirror   x  the editor's command registrations (patch_floor_mirror): 1 free, 0 where the base has its own screen mirror
The first four are read from the image; block3, m4 and mirror come from the base's pin (floor_overlay.BASES), measured there.
Not a resource here: the M4 modules in the unused Entry 2 copy (tap_color, bpm, tuner, breathing_line, preset_color,
save_fix, blocks_off, menu, label_color's for the parameters, its, long_press's, click's and gr's jumps). Each has a fixed window at the copy's top, the same on both bases (Unbound's tables
take 0x28001000..0x2800e810 of the copy, the rest is stock, checked 2026-12-22), above the relocated tables' room (kit_patch_amp
FLOOR_E0.TABLES_TOP; tests/test_floor_transient_shaper.py checks every window lies above it).

NEEDS are measured on builds, the larger value of the two bases (each feature alone and every pair built against them 2026-12-23,
Werkzeuge/Firmware/floor_paare.py in the workshop repository); PLANNED are the HX Stomp features not ported yet,
with the Block 3 words they take on the Stomp, shown by the command below so the choice can be planned (they cannot be
built). Not checked here: a need that grows past its NEEDS value (partition_guard and patch_dist's Blob 0 limit still
refuse the finished image).

  floor_budget.py <base.hxf>     the base's free room and, per feature, whether it fits alone
Checked 2026-12-11: stock base and Unbound base read; tests/test_floor_overlay.py refuses a feature that overdraws
Block 3 (on the Unbound base until 2026-12-23, when the features with DSP code went beside its NAM, NAM_NEEDS). 2026-12-21 (every feature built alone on both bases without
the budget, Featureliste Floor § NAM-Option): dsp_meter's M4 code added (was not counted), auto_gain's M4 456 -> 472 B,
the mirror resource added; tests/test_floor_overlay.py test_m4_needs builds each feature and checks its segment 0 growth.
"""
import os
import itertools
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import floor_sharc  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import partition_guard  # noqa: E402
import patch_comp  # noqa: E402
import patch_dist  # noqa: E402

UNITS = dict(entry2='B', meta='B', db='B', blob0='W', block3='W', m4='B', mirror='x')

NEEDS = {
    # Distortion Mix (patch_dist): 58 models on 42 new composites; Blob 0 +14 205 W and Entry 4 +25 280 B measured
    # 2026-12-10 on the Unbound base (Entwicklungsweg Floor 7c; stock 2026-12-11: +14 198 W, +25 280 B); Entry 5 +843 536 B
    # on the stock base (the Unbound base's has dead copies, written compactly it shrinks by 1.17 MB); the stock
    # base's Entry 2 changes words only (patch_dist.floor_expand_blob0). With Dry Align (2026-12-20, a delay member and its
    # list entry per Mix composite): Blob 0 +15 435 W (stock +15 428 W), Entry 5 +867 608 B; Entry 4 as before,
    # +320 B when a feature after it copies the string section (SHARED), counted here (2026-12-23). With the Mix 50%
    # exponents that follow Gain and Auto-Gain's switch terms (2026-12-29): Entry 5 +963 616 B on the stock base, Blob 0
    # and Entry 4 as before
    'dist_mix': dict(blob0=15_435, meta=25_600, db=963_616),
    # the Auto-Gain setting (patch_floor_auto_gain): its M4 code, and dist_mix's hidden parameter in 57 models;
    # M4 at most 472 B (segment 0's growth, alignment included; 2026-12-28 less, its setting is virtual's)
    'auto_gain': dict(m4=472, meta=19_720, db=47_036),
    # DI Blend (patch_floor_diblend): DSP code in Block 3 and its LDR blocks, M4 code, the knob's records; Entry 4's string
    # section is copied to its end once (105 KB, patch_comp.e3_add_strings): a later feature's strings only add to it.
    # With DI Delay (2026-12-18): Block 3 414 -> 495 W, Entry 2 +336 B (the ring's zero fill among them), Entry 4 +424 B (its
    # record, meta and strings), M4 980 -> 1 196 B. The delayed block held on chip (2026-12-25): Block 3 526 W;
    # the ring emptied at Off (2026-12-30): Entry 2 2 520 B, Block 3 568 W
    'di_blend': dict(entry2=2_520, meta=105_856, block3=568, m4=1_196),
    # the Metronome (patch_floor_click): kernel in Block 3 and its LDR blocks, the model in Entry 4 (string section moved back
    # home), its blob and composite in Entry 5; measured 2026-12-15 on the stock base, alone and with every other feature
    # (Entry 5 +14 496 / +14 524 B, Blob 0 +3 274 / +3 281 W: the larger). Entry 0's tables go to SDRAM, not the M4 cave
    'click': dict(entry2=908, meta=50_444, db=14_524, blob0=3_281, block3=213),
    # the Phones and the MIDI block (patch_floor_phones, patch_floor_midi): no DSP code, so nothing in Block 3 or Entry 2; the model in
    # Entry 4 (a copy of the model table, SHARED), its blob in Entry 5 with, for Phones, two composites in Blob 0 and DSP 0's app
    # blob 9 KB longer (Dry and Input, 2026-12-24); M4: a list of texts, the module. Measured 2026-12-23 on both bases, alone, together and with every other feature
    'phones': dict(m4=208, meta=49_488, db=40_900, blob0=7_600),
    'midi_block': dict(m4=796, meta=49_860, db=1_260),
    # Off for the VOLUME knob (patch_floor_volume_off): a range and a text in place, nothing to count
    'volume_off': dict(),
    # Overload Guard (patch_floor_overload): DSP code in Block 3 and its LDR blocks, the notice's M4 code; measured 2026-12-31
    'overload_guard': dict(entry2=604, block3=146, m4=396),
    # I/O Meters (patch_floor_iometer): DSP code in Block 3 and its LDR blocks, the display's M4 code, both DSP apps' blobs in Entry 5; measured
    # 2026-12-26
    'io_meter': dict(entry2=900, block3=234, m4=2_612, db=21_800),
    # EXP Display (patch_floor_exp_display): its code behind segment 0 of Entry 0; measured 2027-01-01
    'exp_display': dict(m4=1_300),
    # the screen mirror with input and live poke (patch_floor_mirror): its code behind segment 0 of Entry 0
    'screen_mirror': dict(m4=1_572, mirror=1),
    # DSP Usage (patch_floor_dsp_meter, Unbound's meter): its code behind segment 0 of Entry 0; measured 2026-12-21 on the
    # stock base
    'dsp_meter': dict(m4=1_988),
    # BPM Display (patch_floor_bpm): its ring colours' table behind segment 0 of Entry 0; measured 2026-12-24 on both bases
    'bpm': dict(m4=420),
    # Long Press and the looper's footswitch (patch_floor_long_press, patch_floor_looper): their code behind segment 0 of Entry 0; measured
    # 2026-12-24 on both bases
    'long_press': dict(m4=1_664),
    'looper': dict(m4=208),
    # Instrument Level (patch_floor_inst_level): its code behind segment 0 of Entry 0; measured 2027-01-01 on both bases
    'inst_level': dict(m4=2_468),
    # the settings' pages (patch_floor_menu): their texts, tables and titles behind segment 0 of Entry 0, 16 B a choice: every setting
    # of 2027-01-02 with virtual_test makes 2 876 B, the rest is for more
    'menu': dict(m4=3_000),
    # virtual settings (patch_floor_virtual): the engine and 40 B a setting, for up to 30 of them; the features' 27 and virtual_test's 2 take 2 036 B (2027-01-02)
    'virtual': dict(m4=2_100),
    # Label Color (patch_floor_label_color): the settings' half behind segment 0 of Entry 0; measured 2027-01-02 on both bases
    'label_color': dict(m4=148),
    # Edit Keep (patch_floor_edit_keep): its code and its 32 notes (3 968 B) behind segment 0 of Entry 0; measured 2026-12-31 on
    # both bases
    'edit_keep': dict(m4=4_808),
    # the preset store's repair (patch_floor_store_repair): its code behind segment 0 of Entry 0; measured 2026-12-30
    'store_repair': dict(m4=132),
    # the update screen's check (patch_floor_update_screen): its code behind segment 0 of Entry 0; measured 2026-12-30
    'update_screen': dict(m4=36),
    # Hang Guard (patch_floor_hang_guard): its code and the Requests task's stack (8 192 B) behind segment 0 of Entry 0; measured 2027-01-01
    'hang_guard': dict(m4=8_704),
    # the NAM block's title (patch_floor_nam_title), on the Unbound base only; measured 2026-12-30
    'nam_title': dict(m4=168),
    # DSP costs in the model browser (patch_floor_dsp_browser): its code and its list's widgets behind segment 0 of Entry 0
    'dsp_browser': dict(m4=1_472),
    # the FX Loop gate (patch_floor_gate): DSP code in Block 3 and its LDR blocks, three knobs on twelve models in Entry 4
    # (alone with the string section's copy, SHARED), their blobs rewritten in Entry 5; measured 2026-12-17 on the stock base
    # (Entry 4 after di_blend +4 736 B, after click +4 584 B); Entry 2 since the sync with bass 2026-12-17: its zeroed data
    # as a zero-fill LDR block (patch_amp.pack_init_l32); entry2 and block3 measured 2027-01-02, its registry row changed in place
    'fx_gate': dict(entry2=1_128, meta=109_840, db=46_392, block3=350),
    # Input Sidechain (patch_floor_sidechain): DSP code in Block 3 and its LDR blocks, one knob on two models in Entry 4 (alone with
    # the string section's copy, SHARED), their blobs rewritten in Entry 5; measured 2026-12-17 on the stock base (Entry 4 after
    # di_blend +620 B); Entry 2 since the sync with bass 2026-12-17: zeroed data as a zero-fill LDR block;
    # entry2 and block3 measured 2027-01-02, its registry rows changed in place
    'gate_sidechain': dict(entry2=1_104, meta=105_720, db=4_576, block3=370),
    # the GR Meter (patch_floor_gr): its code behind segment 0 of Entry 0, three knobs on fourteen models in Entry 4 (alone with the
    # string section's copy, SHARED) and their blobs rewritten in Entry 5; measured 2026-12-20 on the stock base (Entry 4 alone
    # +115 876 B, after dist_mix +116 196 B, after di_blend, fx_gate or gate_sidechain +10 776 B). No DSP code;
    # 182 400 B of free SDRAM for the pixels under the lights (floor_gr.s, SAVE), not counted here
    'gr': dict(m4=5_392, meta=116_196, db=119_832),
}

# Beside the Unbound base's NAM (tools/floor_sharc.py): the DSP code in DDR2 instead of Block 3, with an on-chip guard's flag and
# LDR block; measured 2026-12-23, fx_gate and gate_sidechain 2027-01-02. All of them together leave 4 B of Entry 2's partition
NAM_NEEDS = {
    'di_blend': dict(entry2=2_520, block3=0),
    'click': dict(entry2=908, block3=0),
    'fx_gate': dict(entry2=1_200, block3=0),
    'gate_sidechain': dict(entry2=1_160, block3=0),
    'overload_guard': dict(entry2=28, block3=0),        # its code over dead stock code (floor_sharc.DEAD)
    'io_meter': dict(entry2=0, block3=0),               # likewise, its registry rows changed in place
}

SHARED = [            # (resource, amount, features, without): a copy each of the features makes when it is the first, so counted once,
                      # and not at all with one of `without`, after which none of them makes it
    # Entry 4's string section, copied to its end by the first feature adding strings (patch_comp.e3_add_strings): fx_gate
    # alone +109 840 B, after di_blend +4 736 B; gate_sidechain alone +105 720 B, after di_blend +620 B (2026-12-17); gr 2026-12-20.
    # click moves the section back home and the others' strings grow it there: every feature +111 572 B, measured 2026-12-20
    ('meta', 105_104, ('di_blend', 'fx_gate', 'gate_sidechain', 'gr'), ('click', 'phones', 'midi_block')),
    # Entry 4's model table, written at its end by the first feature adding a model: floor_block.add_model cuts out the one before.
    # phones and midi_block together +51 300 B, with click +54 088 B (stock base, 2026-12-23)
    ('meta', 47_800, ('click', 'phones', 'midi_block'), ()),
]

PLANNED = {           # HX Stomp feature -> Block 3 words on the Stomp (Featureliste Floor, measured on the Stomp)
    'auto_gain (Stomp way)': 144,
    'usb_monitor': 414,
}


def _entry_free(l6ia_bytes):
    table = partition_guard.floor_table(kp.get_entry_swapped(l6ia_bytes, 0))
    if table is None:
        raise SystemExit('floor_budget.py: not a Helix Floor image (no partition table in Entry 0)')
    return {i: table[i][1] * 512 - len(kp.get_entry_swapped(l6ia_bytes, i)) for i in (2, 4, 5)}


def free(l6ia_bytes, base):
    """{resource: free amount} of a Floor image built on (or being) base (a floor_overlay.BASES entry)."""
    dev = patch_dist.device(l6ia_bytes)
    e = _entry_free(l6ia_bytes)
    db = kp.get_entry_swapped(l6ia_bytes, dev['DB'])
    b0 = patch_dist.eb.blob(struct.unpack('<%dI' % (len(db) // 4), db), 0)
    return dict(entry2=e[2], meta=e[dev['META']], db=e[dev['DB']], blob0=dev['BLOB0_MAX'] - len(b0),
                block3=base['block3'], m4=base['m4'], mirror=base['mirror'],
                nam=floor_sharc.nam(floor_sharc.entry2(l6ia_bytes)),
                strings_back=strings_back(kp.get_entry_swapped(l6ia_bytes, dev['META'])))


def strings_back(e4):
    """The bytes Entry 4 shrinks by when a feature adds its first string: 0 on the stock base. The Unbound base has the string
    section and the model table past the stock end already (its add-model), so patch_comp.e3_add_strings puts the section back
    over its dead stock copy and moves the model table and all after it down to the section's place: 105 472 B on d2aa6b1."""
    h = struct.unpack_from('<10I', e4, 0)                    # h[3] the string section's offset, h[6] the model table's
    return h[6] - h[3] if patch_comp.STOCK_E3_END <= h[3] <= h[6] else 0


def shared(resource, names, back=0):
    """What NEEDS counts too much of resource for names: each SHARED copy but the first, and that one too with a feature that
    spares it. On a base that has moved Entry 4's strings itself (back, strings_back()) none of them makes a copy, and the
    first one gives back bytes besides, one that spares it (without) too, once: click beside dist_mix shrinks Entry 4 by 78 088 B
    (built 2026-12-23)."""
    names, out, gives = set(names), 0, 0
    for r, amount, group, without in SHARED:
        n = len(names & set(group))
        if r == resource and n:
            out += amount * (n - (not back and not names & set(without)))
            gives = back
    return out + gives


def needs_on(room):
    """NEEDS on the base with room (free())."""
    return {n: {**need, **NAM_NEEDS.get(n, {})} for n, need in NEEDS.items()} if room.get('nam') else NEEDS


def check(room, names, needs=None):
    """The problems of building names on a base with room (free()): one line per overdrawn resource."""
    needs = needs_on(room) if needs is None else needs
    bad = []
    for r, unit in UNITS.items():
        want = {n: needs.get(n, {}).get(r, 0) for n in names}
        total = sum(want.values()) - shared(r, names, room.get('strings_back', 0))
        if total > room[r]:
            who = ', '.join(f'{n} {v}' for n, v in want.items() if v)
            bad.append(f'{r}: {total} {unit} wanted ({who}), {room[r]} {unit} free')
    return bad


def tight(room, names, needs=None):
    """The resources some selection of names overdraws on a base with room (free()): for the features that share a copy (SHARED) each
    selection of them is counted, for the others all that take something at once; what a feature gives back counts for nothing."""
    needs = needs_on(room) if needs is None else needs
    out = []
    for r in UNITS:
        sharing = [n for n in names if any(r == row[0] and n in (*row[2], *row[3]) for row in SHARED)]
        rest = sum(max(0, needs.get(n, {}).get(r, 0)) for n in names if n not in sharing)
        most = max(sum(needs.get(n, {}).get(r, 0) for n in some) - shared(r, some, room.get('strings_back', 0))
                   for k in range(len(sharing) + 1) for some in itertools.combinations(sharing, k))
        if rest + max(0, most) > room[r]:
            out.append(r)
    return out


def report(room, names, needs=None):
    """Lines: per resource what is free, what the choice takes and what is left."""
    needs = needs_on(room) if needs is None else needs
    out = []
    for r, unit in UNITS.items():
        total = sum(needs.get(n, {}).get(r, 0) for n in names) - shared(r, names, room.get('strings_back', 0))
        out.append(f'  {r:7s} {room[r]:>9} {unit} free, {total:>7} {unit} for the features, '
                   f'{room[r] - total:>9} {unit} left' + ('  [!]' if total > room[r] else ''))
    return out


def main():
    import floor_overlay
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    name, base = floor_overlay.base_of(path)
    room = free(kp.load_l6ia_from_any(path)[0], base)
    print(f'{path}: base {name}')
    print('\n'.join(report(room, [])))
    for n in NEEDS:
        bad = check(room, [n])
        print(f'  feature {n}: ' + ('fits' if not bad else 'does not fit: ' + '; '.join(bad)))
    for n, w in PLANNED.items():
        print(f'  planned {n}: Block 3 {w} W on the Stomp -> ' + ('fits' if w <= room['block3'] else 'does not fit')
              + ' (not ported)')
    print(f'  planned, all together: {sum(PLANNED.values())} W of {room["block3"]} W')


if __name__ == '__main__':
    main()
