#!/usr/bin/env python3
"""patch_dist.py IN OUT [--models NAME,...] [--cost N] [--donor STOCK.hxf]

Mono distortions with Freq, Mix and Mode (test build D's knobs, docs/research/sharc/cores/teemah.md, Test build D, with
Mix in place of Dry and Wet Level), every model in one pass: the core mono distortions, the
legacy ones and Bronze Master (candidates), but SKIP:

  Full      (Mode 0): y = w * T(HP(x)) + d * L * x        (the low-passes type 0)
  Crossover (Mode 1): y = w * T(HP(x)) + d * L * LP(x)

T is the stock block with its own Level, HP and LP a 4th-order Linkwitz-Riley crossover at Freq (two 0x102 sections
a side), w and d the mixer's two gains from Mix (MIX_WET, MIX_DRY: 0 % the clean input at 0 dB, 100 % the stock
block, 50 % both equally loud), L the change of the block's Level from its default (the model's own Level curve, 0 dB
at the default), so Level sets the volume of both and Mix their ratio. The knobs follow the stock ones: Freq (Off,
20..1000 Hz), Mode (Full / Xover), Mix (0..100 %, Megaphone's record; named per model, MIX_NAMES), Mix last because
its expressions read Freq and Mode and an expression reads only knobs on lower slots; the defaults (Off, Full, 100 %) sound like the stock block: at Freq's "Off" end (19.9 Hz, as stock Low Cut) the high-passes
take type 0 and pass the drive path through (an op 0x40 test of Freq into an op 0x2a select, Rollout D9).

Groups (docs/research/sharc/cores/teemah.md, Rollout D6):
  mix    the stock root nested whole in a new composite (outer_members): in-port, tap into the dry buffer, HP, the
         stock root, LP and the delay (DRY_ALIGN) on the dry buffer, the 0x84 mixer, out-port. The stock members keep their buffers, taps and
         connections, out of the dry path's reach. Dry follows Level where Level writes one gain member through one
         curve or in dB (plan_model); LEVEL names other Level knobs, None where there is no single one (Dry alone).
  xover  Obsidian 7000, whose Blend mixes its own clean path: Freq and Mode only, HP on the drive path, LP on the
         clean path right after the member that splits them; no tap, no mixer (build_xover)

  Entry 4  Blob 0: one copy of the composite table for all new composites, one new composite per stock root (models
           that share a root share it); the record of the nested stock root sums its members (sub_record). Model
           blobs rebuilt with patch_teemah.Blob: group mix nested one level down in the stock form (nest_blob: a new
           root map passes each stock knob on to the nested stock map), group xover renumbered; three input nodes,
           new members registered. Written by e4_write: the whole Entry 4 laid out again without gaps (directory at
           word 6, blobs in index order), so no dead copy takes room in the partition; no blob is lost.
  Entry 3  per model the three parameters in one pass (e3_add_params): the parameter and state tables are copied once;
           Freq is the Auto Filter's record, Mode a list of stock strings sharing one meta table, Mix Megaphone's.
  Entry 2  the SHARC's Blob 0 buffer enlarged (kit_patch_amp.expand_sharc_blob0_buffer, a no-op when done before).
  Entry 0  per model the UI row counts n + 3 and the Static Model Table cost + --cost (100: fits 8 Pocket Fuzz or 6 Dark Dove on the unit).

Entry numbers above are the HX Stomp's. The Helix Floor (tools/floor_overlay.py, feature dist_mix, on the Floor's
stock image or the HX Unbound Floor base) takes the same steps on its own entries and tables, from the device block
below: metadata Entry 4, model database Entry 5, Table 1 and 2 where the init's literals point (stock: flash, Unbound:
SRAM), composite ids + 1, Entry 2's Blob 0 buffer enlarged as Unbound does (a no-op on its base), no move home of Entry 3's tables; auto
gain always on.

Run it after every step that adds models and before patch_comp.py (build.py, HX_DIST_XOVER)."""
import argparse
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (HERE, os.path.join(HERE, 'sharc')) if p not in sys.path]
import kit_patch_amp as kp  # noqa: E402
import entry4_blob as eb  # noqa: E402
import l6ia  # noqa: E402
import patch_comp  # noqa: E402
import patch_gate  # noqa: E402
import partition_guard  # noqa: E402
import patch_teemah as pt  # noqa: E402
import pmap  # noqa: E402

# Device block (Wissen: Geräteabhängiges bündeln). The device is told by Entry 0: the Helix Floor's carries its
# partition table (partition_guard.floor_table), the HX Stomp's (and XL's) does not. Everything else in this file
# reads the device through these names.
#   META, DB      the L6IA entries of the model metadata (Stomp Entry 3) and the model database with Blob 0 (Entry 4);
#                 on the Floor every entry from 3 on is one higher (its Entry 3 is the UI MCU's program)
#   COMP_SHIFT    the Floor's composite ids are the Stomp's + 1 (all of them from Teemah!'s on; checked on the image
#                 by Teemah!'s root, outer_members)
#   E0            Entry 0's Table 1 (Static Model Table, 12 B rows) and Table 2 (UI Model Info Table, 44 B rows):
#                 the literal holding each table's start and the movw loading its row count. Stomp: kit_patch_amp's
#                 E0_DEVICES. Floor (stock: tables in flash, Table 1 at 0x2813520c, 823 rows; HX Unbound Floor base:
#                 both moved to SRAM at 0x1001xxxx, 824 rows; the code reading them is the same on both): the
#                 Table 1 init 0x28134d84 loads its start from 0x28134d70 and its count (movw r0) at 0x28134dc0; the
#                 Table 2 reader 0x280e01d4 its start from 0x280e027c and its count (movw r12) at 0x280e01dc (found
#                 2026-12-10 by running the reader in unicorn and matching its reads; checked in e0_tables: the
#                 counts agree with Table 1's end literal 0x28134db8, on the Unbound base also Table 2's start)
#   BLOB0_MAX     the SHARC's Blob 0 buffer (words). Stomp: expand_sharc_blob0_buffer sets it (Entry 2). Floor, on
#                 either base (tools/floor_overlay.py): FLOOR_BLOB0_SIZE. The Unbound base has enlarged it already;
#                 on the stock base floor_expand_blob0 does the same three changes Unbound makes (FLOOR_E2), so both
#                 bases end with one layout: the stock buffer (0x7a612 words) is full with the stock Blob 0
#   E4_MAX        the model database's partition; Floor: None, floor_overlay's partition guard checks every entry
#   RECLAIM       patch_comp.e3_add_strings(home=True) first (the Stomp: NAM's dead stock tables, else past E3_MAX). Floor: no, the
#                 metadata has room on either base (Unbound 55 672 B free, stock 211 980; this step adds about 25 000)
# The Auto-Gain setting: the Stomp's DSP code would reach only the Floor's DSP0. There, with floor_overlay's auto_gain
# (patch_dist's hidden_ag), every auto-gain distortion gets a hidden parameter AG_PARAM the M4 sets
# (tools/patch_floor_auto_gain.py), and its mixer reads that instead of AG_KEY. Without it the Floor's mixers read AG_KEY,
# which nothing posts there, and take its 0.0 for On (ag_off_1), the other way round than the HX Stomp's: always on
# (muetze 2026-12-10). AG_PARAM is as the Stomp's key: 0.0 Off, the default, 1.0 On (muetze 2026-12-28).
# STATE: word 1 of every state record of the meta entry (the Stomp's 7 023 stock records and the Floor's 7 077 each have one value)
STOMP_DEV = dict(name='HX Stomp', META=3, DB=4, COMP_SHIFT=0, E0=None, E4_MAX=kp.E4_MAX, RECLAIM=True, STATE=0x80b98)
FLOOR_DEV = dict(name='Helix Floor', META=4, DB=5, COMP_SHIFT=1, E4_MAX=None, RECLAIM=False, STATE=0x81d8c,
                 E0=dict(TAB1_BASE_PTR=0x28134d70, TAB1_END_PTR=0x28134db8, TAB1_CNT_INSN=0x28134dc0,
                         TAB2_BASE_PTR=0x280e027c, TAB2_CNT_INSN=0x280e01dc))
FLOOR_BLOB0_SIZE = 0x92946            # the Floor's Blob 0 buffer once enlarged (either base, FLOOR_E2)
SHARC_LOAD_R0 = (0x0f000000, 0x1901)  # Entry 2: the 48-bit "R0 = imm32" as two words (kit_patch_amp step 1's form)
# The Floor's Entry 2 (its SHARC boot stream, firmware 3.80.0): the Blob 0 buffer and Heap 6 behind it, as the Stomp's
# expand_sharc_blob0_buffer, at the word indices HX Unbound Floor found (helix-floor/docs/FINDINGS.md, "DSP program
# (Entry 2)"; GPL-3.0, addresses only). {word index: (stock, enlarged)}; the enlarged words are the Unbound base's:
#   38846/38847  R0 = buffer size        0x7a612 -> 0x92946 (to Heap 7 at 0x2af64c, the buffer starting at 0x21cd06)
#   43531        R23 = Heap 6 start      0x297318 -> 0x30dac0 (DDR2 past the stock code, which ends at 0x30dabf)
#   43536        R19 = Heap 6 end        0x2af64b -> 0x325df3 (the same 0x18334 words; Heap c starts at 0x328000)
#   43540/43541  R4 = Heap 6 clear start 0x297318 -> 0x30dac0
# Checked 2026-12-11 on both pinned bases: every word is the stock one on the stock base and the enlarged one on the
# Unbound base, and no LDR block of either writes past 0x30dac0 below 0x328000. The enlarged layout ran on the unit
# with the Unbound base (Entwicklungsweg Floor 7c0, 7c).
FLOOR_E2 = {38846: (0x0f000007, 0x0f000009), 38847: (0xa6121901, 0x29461901),
            43531: (0x00297318, 0x0030dac0), 43536: (0x002af64b, 0x00325df3),
            43540: (0x0f040029, 0x0f040030), 43541: (0x7318727e, 0xdac0727e)}


def device(l6ia_bytes):
    """STOMP_DEV or FLOOR_DEV for an image, with BLOB0_MAX filled in."""
    e0 = kp.get_entry_swapped(l6ia_bytes, 0)
    if partition_guard.floor_table(e0) is None:
        return dict(STOMP_DEV, BLOB0_MAX=kp.SHARC_BLOB0_MAX_WORDS)
    e = l6ia.parse(l6ia_bytes)[2]
    floor_expand_blob0(l6ia_bytes[e['payload_off']: e['payload_off'] + e['payload_len']])   # asserts the words
    return dict(FLOOR_DEV, BLOB0_MAX=FLOOR_BLOB0_SIZE)


def floor_expand_blob0(e2_raw):
    """(Entry 2 raw bytes with the Floor's Blob 0 buffer enlarged and Heap 6 moved (FLOOR_E2), changed?). Every patch
    point must hold all stock or all enlarged words (the Unbound base: unchanged), else not a known Floor base."""
    w = list(struct.unpack('<%dI' % (len(e2_raw) // 4), e2_raw))
    have = tuple(w[i] for i in FLOOR_E2)
    stock, big = (tuple(v[k] for v in FLOOR_E2.values()) for k in (0, 1))
    if have not in (stock, big):
        raise SystemExit(f'Floor Entry 2: the Blob 0 buffer and Heap 6 words are {[hex(x) for x in have]}, neither '
                         f'the stock nor the enlarged ones: not a known Floor base')
    for i, (_, v) in FLOOR_E2.items():
        w[i] = v
    hi, lo = SHARC_LOAD_R0
    assert (w[38846], w[38847]) == (hi | FLOOR_BLOB0_SIZE >> 16, (FLOOR_BLOB0_SIZE & 0xffff) << 16 | lo)
    return struct.pack('<%dI' % len(w), *w), have == stock


def _e0_segments(e0):
    """[(file offset, length, address)] of Entry 0's segments, any count (Stomp 7, Floor 4)."""
    out, off = [], 0x34
    for _ in range(struct.unpack_from('<I', e0, 16)[0]):
        n, dst, nxt = struct.unpack_from('<3I', e0, off)
        out.append((off + 12, n, dst))
        off = nxt
    return out


def e0_tables(e0):
    """(fo, Table 1 start, its rows, Table 2 start, its rows) of an Entry 0, either unit; fo(address, length) is the
    file offset."""
    segs = _e0_segments(e0)

    def fo(va, ln=4):
        for p, n, d in segs:
            if d <= va and va + ln <= d + n:
                return p + va - d
        raise SystemExit(f'Entry 0 address {va:#x} (+{ln}) not in its segments')
    lit = lambda va: struct.unpack_from('<I', e0, fo(va))[0]                     # noqa: E731
    cnt = lambda va: kp._decode_thumb_movw(e0[fo(va): fo(va) + 4])[1]           # noqa: E731
    if partition_guard.floor_table(e0) is None:
        A = kp.e0_device(kp._parse_e0_segments(e0))
        t = dict(TAB1_BASE_PTR=A.TAB1_BASE_PTRS[0], TAB1_CNT_INSN=A.TAB1_CNT_INSN, TAB2_BASE_PTR=A.TAB2_BASE_PTR,
                 TAB2_CNT_INSN=A.TAB2_CNT_INSN)
    else:
        t = FLOOR_DEV['E0']
    t1, n1, t2, n2 = lit(t['TAB1_BASE_PTR']), cnt(t['TAB1_CNT_INSN']), lit(t['TAB2_BASE_PTR']), cnt(t['TAB2_CNT_INSN'])
    if 'TAB1_END_PTR' in t:
        assert lit(t['TAB1_END_PTR']) == t1 + 12 * n1, 'Floor Table 1: its count and end literal disagree'
        assert n2 == n1, f'Floor: Table 2 has {n2} rows, Table 1 {n1}'
    return fo, t1, n1, t2, n2


def e0_set_param_counts(e0, name_idx, old, new, hidden_ok=False, hidden=0):
    """patch_comp.e0_set_param_counts on either unit (e0_tables): the model's Table 2 row counts (bytes 24..35: shown,
    saved, all); hidden more parameters count in the last only, as stock's Smart and IrData."""
    e0 = bytearray(e0)
    fo, _, _, tab, cnt = e0_tables(e0)
    rows = [tab + 44 * i for i in range(cnt) if struct.unpack_from('<I', e0, fo(tab + 44 * i))[0] == name_idx]
    assert len(rows) == 1, f'{len(rows)} rows for string {name_idx} in the UI Model Info Table'
    r = fo(rows[0] + 24, 12)
    c = struct.unpack_from('<3I', e0, r)
    assert c == (old,) * 3 or (hidden_ok and c[0] <= c[1] <= c[2] == old), f'row counts {c}, not {old}'
    struct.pack_into('<3I', e0, r, *(x + new - old + h for x, h in zip(c, (0, 0, hidden))))
    return bytes(e0)


def e0_add_cost(e0, name_idx, cost):
    """patch_gate.e0_add_cost on either unit (e0_tables): the model's Table 1 cost + cost. Returns (Entry 0, old)."""
    e0 = bytearray(e0)
    fo, t1, cnt, _, _ = e0_tables(e0)
    rows = [t1 + 12 * i for i in range(cnt) if struct.unpack_from('<I', e0, fo(t1 + 12 * i))[0] == name_idx]
    assert len(rows) == 1, f'{len(rows)} rows for string {name_idx} in the Static Model Table'
    r = fo(rows[0] + 8)
    old = struct.unpack_from('<I', e0, r)[0]
    struct.pack_into('<I', e0, r, old + cost)
    return bytes(e0), old

MODELS = None                                          # every candidate (candidates) but SKIP
# The legacy distortions, all mono, in the order of the unit's Distortion > Legacy browser list (Entry 0 list 10):
# fifteen HD2_DM4*, Bronze Master (its own Blend "mixture") and Killer Z, the last two on one root with a hidden
# Smart (slot 10000, no state, writes nothing); not Bass Octaver (pitch) nor Boost Comp and the other DM4 compressors
# (dynamics). Their volume knob is Output, Level (Bronze Master) or Gain (Killer Z, shown as "Level"), so LEVEL
# names it per model. Their Entry 3
# meta carries displayParamCount (Bronze Master, Killer Z also presetParamCount, without Smart); e3_show_all raises
# both by the new knobs, as Entry 0's row (rollout D5, docs/research/sharc/cores/teemah.md).
BRONZE, KILLER_Z = 'Line6BronzeMaster', 'KillerZ'
LEGACY = (
    'HD2_DM4TubeDrive', 'HD2_DM4Screamer', 'HD2_DM4Overdrive', 'HD2_DM4ClassicDistortion', 'HD2_DM4HeavyDistortion',
    'HD2_DM4ColorDrive', 'HD2_DM4BuzzSaw', 'HD2_DM4FacialFuzz', 'HD2_DM4JumboFuzz', 'HD2_DM4FuzzPi', 'HD2_DM4JetFuzz',
    'HD2_DM4Line6Drive', 'HD2_DM4Line6Distortion', 'HD2_DM4SubOctFuzz', 'HD2_DM4OctaveFuzz', BRONZE, KILLER_Z)
SKIP = {                                               # candidates left as they are, and why
    'HD2_DistKinkyBoostMono': 'a clean boost with no drive to split off, and no single Level (2026-11-22)',
    'HD2_DistVitalBoostMono': 'a clean boost with no drive to split off, and no single Level (2026-11-22)',
    'HD2_DistRegalBassDIMono': 'a clean bass DI with no drive to split off (2026-11-25)',
}
LEVEL_KNOBS = ('Level', 'Volume')                      # Entry 3 names; Volume shows as "Level"
LEVEL = {                                              # the Level knob where not LEVEL_KNOBS; None: no single one
    'HD2_DistAlpacaRougeMono': 'Volume',
    'HD2_DistLegendaryDriveMono': 'Volume',
    'HD2_DistToneSovereignMono': 'Level 2',            # Level 2 writes its last gain member
    'HD2_DistClawthornDriveMono': None,
    BRONZE: 'Level',
    KILLER_Z: 'Gain',                                  # Gain shows as "Level" and writes the last 0x80
}
LEVEL.update({n: 'Output' for n in LEGACY if n not in LEVEL})
GAIN = {'0x80': 'db', '0x225': 'lin'}                 # members whose pid 1 the Level knob sets: dB, linear
# Group xover, Freq and Mode only, and the form of its clean path (plan_model): 'split' (Obsidian 7000, whose Blend
# mixes its own clean path): a member splits the drive path off the in-port's buffer, which goes on clean;
# 'parallel' (Minotaur, Gain fading its clean paths): members read the in-port's buffer one after the other, the clean
# paths into buffers of their own, then the drive path (the one with the clipper 0x832) in place, nested composites
# all, so the mix group's nesting would put them three levels deep (silent on the unit, 2026-11-22)
XOVER = {'HD2_DistObsidian7000Mono': 'split', 'HD2_DistMinotaurMono': 'parallel'}
# group xover models that get a Mix as well (2026-11-29: Mix 0 the plain input as on every other block): two
# LR4 low-passes from the in-port's buffer into one buffer more than stock (before the high-pass) are the dry and follow
# Mode, the wet is copied to the buffer below it and a 0x84 mixer [wet copy, dry] feeds the out-port; nothing nested,
# so the composites stay two levels deep
XOVER_MIX = {'HD2_DistMinotaurMono'}
# in slot order: Mode before Mix, so the mixer's expressions can read Mode (an expression reads only knobs on lower
# slots, Blob.add_param; 2026-11-29: Frequency, Mode, Mix)
ALL_KNOBS, XOVER_KNOBS = ('freq', 'mode', 'mix'), ('freq', 'mode')
# (parameter, state) names of the Mode knob; the second (stock strings of the Split XOver) where the model has a Mode
# of its own (Pillars), shown as "Crossover" / "Xover" there
MODE_NAMES = ((pt.MODE_NAME, pt.MODE_NAME + 'State'), ('Xover', 'XoverState'))
MODE_DISP2 = ('Crossover', 'Xover')
FREQ, DRY, WET, MODE = 19.9, pt.LEVEL_MIN, 0.0, 0      # defaults: the stock sound (Freq Off)
MIX_DEFAULT = 1.0                                         # Mix's default: wet alone, the stock sound
# Dry align (muetze 2026-12-17): the dry path runs through a stock delay line, primitive 0x2396 (the Rochester Comp's
# look-ahead: pid 1 the time in s, pid 2 the feedback in dB, -120 off; whole samples, no interpolation; its buffer is
# the list entry its record word 19 names), so dry and wet line up at Mix's middle values and the comb filter there
# goes; Mix 0 % then has the block's latency. DRY_ALIGN: the delay in samples per model, the wet path's latency
# against the dry one measured with Mix 100 % (split runs 2026-12-02: the 1-8 kHz phase rounded where the coherence is
# >= 0.5, else the cross-correlation's whole lag). Wringer: 10, its lag at -24 dBFS (10) and -10 dBFS (12) on 2026-12-04,
# the -40 dBFS lag (2321) a side peak; ZeroAmp Bass DI 1 (-0.83, its filter phase leads); Bronze Master 1, its lag
# follows level and gain (5 at Gain 1/8, 104 at -24 dBFS and 223 at -40 / -10 dBFS with Drive min), no one value fits.
# 1, not 0: time 0 delays by the whole list entry (2026-12-18, both lagged 1024 samples at Mix 0).
# Eight models moved 1.6..4 samples between Gain 1/8 and Drive min (Triangle, Heavy Dist, Swedish Chainsaw, Killer Z,
# Dark Dove, ..): the delay follows Gain there. Provisional: to be refined per model by the notch at Mix 50 %.
DLY_PRIM, DLY_BUF, FS = 0x2396, 1024, 48000            # the delay's list entry: the Rochester Comp's 1024
DRY_ALIGN = {
    'HD2_DistArbitratorFuzzMono': 3, 'HD2_DistCompulsiveDriveMono': 5, 'HD2_DistHedgehogD9Mono': 3,
    'HD2_DistIndustrialFuzzMono': 5, 'HD2_DistMegaphoneMono': 6, 'HD2_DistMinotaurMono': 4,
    'HD2_DistScream808Mono': 3, 'HD2_DistTopSecretODMono': 3, 'HD2_DistTriangleFuzzMono': 13,
    'HD2_DistTycoctaviaFuzzMono': 3, 'HD2_DistValveDriverMono': 7, 'HD2_DistVerminDistMono': 5, 'HD2_DistKWBMono': 5,
    'HD2_DistBitcrusherMono': 37, 'HD2_DistTeemahMono': 3, 'HD2_DistWringerFuzzMono': 10, 'HD2_DistStuporODMono': 3,
    'HD2_DistClawthornDriveMono': 3, 'HD2_DistThrifterFuzzMono': 6, 'HD2_DM4BuzzSaw': 3,
    'HD2_DM4ClassicDistortion': 5, 'HD2_DM4ColorDrive': 3, 'HD2_DM4FacialFuzz': 6, 'HD2_DM4FuzzPi': 5,
    'HD2_DM4HeavyDistortion': 10, 'HD2_DM4JetFuzz': 11, 'HD2_DM4JumboFuzz': 5, 'HD2_DM4Line6Distortion': 7,
    'HD2_DM4Line6Drive': 10, 'HD2_DM4OctaveFuzz': 3, 'HD2_DM4Overdrive': 4, 'HD2_DM4Screamer': 3,
    'HD2_DM4SubOctFuzz': 10, 'HD2_DM4TubeDrive': 5, 'HD2_DistDeezOneModMono': 5, 'HD2_DistDeezOneVintageMono': 7,
    'HD2_DistDerangedMasterMono': 4, 'HD2_DistAmpegScramblerODMono': 12, 'HD2_DistZeroAmpBassDIMono': 1,
    'HD2_DistDhyanaDriveMono': 3, 'HD2_DistHeirApparentMono': 6, 'HD2_DistToneSovereignMono': 12,
    'HD2_DistAlpacaRougeMono': 4, 'HD2_DistXenomorphFuzzMono': 41, 'HD2_DistLegendaryDriveMono': 11,
    'HD2_DistRamsHeadMono': 11, 'HD2_DistHorizonDriveMono': 7, 'HD2_DistSwedishChainsawMono': 6,
    'HD2_DistBallisticFuzzMono': 18, 'HD2_DistPocketFuzzMono': 3, 'HD2_DistRatatouilleDistMono': 8,
    'Line6BronzeMaster': 1, 'KillerZ': 8, 'HD2_DistVitalDistMono': 14, 'HD2_DistPillarsMono': 3,
    'HD2_DistDarkDoveFuzzMono': 12, 'HD2_DistPrizeDriveMono': 14,
}
# Mix m (0..1, shown in percent) writes both gains of the 0x84 mixer through 9-point curves (op 0x3, linear between
# m = 0, 1/8, .., 1): wet dB = C_w(m), dry dB = C_d(m) + w(m) * D(gain) + L(Level). C_w = dB(sin(pi m / 2) ^ 1.5) and
# C_d = dB(cos(pi m / 2) ^ 1.5), the curves in linear amplitude and op 0x28 to dB after them (curves in dB put the
# far end's -120 dB on a straight line to m = 1/8 and lose the first and last eighth: wet at m = 1/16 -71 dB instead
# of -30; in amplitude the error is 0.3 dB from m = 1/8 on and 3 dB at 1/16), a -4.5 dB law (each -4.5 dB at m = 0.5: between the -3 dB of uncorrelated and the
# -6 dB of correlated signals, as dry and driven share their fundamental), 0 (-120 dB) at the far end; w(m) = sin(pi m)
# up to m = 0.5, then 1, raises the dry signal by D (how much louder the drive is than the clean input, dB) on the
# way to the middle, so at 50 % both are equally loud and at 0 % the dry signal is the input at 0 dB. D is a curve
# on the model's gain knob (GAIN_KNOBS): MIX_DELTAS where measured, else constant MIX_DELTA. Where D is measured
# (auto gain, plan['auto']), with Global Setting Auto-Gain On (AG_KEY; Off, the default, keeps the stock level and
# no rise), the wet signal is lowered by D instead: wet dB = C_w(m) - D(gain), dry dB = C_d(m) +
# L(Level), so at the reference level the block is as loud as its input at every Mix and Gain; Level raises both.
MIX_FLOOR = -120.0                                     # op 0x28's dB for 0
MIX_END = 0.001                                        # Mix below (above 1 - it): wet (dry) at MIX_FLOOR
MIX_DELTA = pt.DRY_MAX                                 # 18 dB, the old Dry Level's top
# D measured per model at the gain knob's 9 points 0, 1/8 .. 1 (0..1 knob): a bass riff recorded through the unit
# (peak -24.4 dBFS, -40.3 LUFS) played into USB 5/6 (tools/hx_xover_resp.py --signal), Freq Off, Mode Full, loudness
# (ITU-R BS.1770-4, LUFS integrated) of Mix 100 % against Mix 0 %. White noise at -24 dBFS gave far less (Teemah! at
# gain 1: 6.5 dB in the bass band, 16.0 LU with the riff), likely because a decaying bass note spends most of its time below its
# peak, where the drive still saturates, and the drive's harmonics land where loudness weighs most (2026-11-26)
MIX_DELTAS = {'HD2_DistTeemahMono': [0.5, 2.0, 5.6, 8.2, 10.2, 12.6, 14.4, 15.4, 16.0]}
MIX_LAW = 1.5                                          # exponent: sin^1.5 / cos^1.5, each -4.5 dB at 50 %


def mix_curves(law=MIX_LAW):
    """(wet, dry) 9-point curves in linear amplitude for the exponent `law`: 2 is -6 dB at 50 % (amplitudes sum
    to 1: dry and wet correlated), 1 is -3 dB (powers sum to 1: uncorrelated)."""
    return ([max(math.sin(math.pi * k / 16), 0.0) ** law for k in range(9)],
            [max(math.cos(math.pi * k / 16), 0.0) ** law if k < 8 else 0.0 for k in range(9)])


MIX_WET, MIX_DRY = mix_curves()
# the exponent per model where measured: the law that keeps the 50 % sum at the wet end's level, from the dry/wet
# correlation rho in the bass (L = 10 log10(2 (1 + rho)) dB each); Teemah! rho 0.97..0.80 over Gain, best L 5.6..6.0
# dB (measured 2026-11-25)
MIX_LAWS = {'HD2_DistTeemahMono': 2.0}
# All other mix models (M3, 2026-11-27/28): D as above (Riff, LUFS, Wet at Mix 100 % against Dry at Mix 0 %); the
# exponent per gain point (a 9-point curve on the gain knob, mix_exprs: dB(sin^p) = p * dB(sin)) from the loudness of
# the unit's own 50 % sum at gains 0, 1/2, 1, never from summed takes: P(z) = a^2 P(x) + b^2 P(w) + 2ab rho sqrt(P(x)
# P(w)) gives the effective correlation rho, p = ln(1 / sqrt(2 + 2 rho)) / ln(cos 45 deg), rho linear in between and
# at most 1, p at least 0.5, to 0.05 (Werkzeuge/Messung/mixlaw_power.py). Within 1 LU of the dry signal at every Mix
# and Gain but Tycoctavia Fuzz (2.3 LU) and DM4 Buzz Saw (1.1 LU), whose wet cancels part of the dry fundamental
# (rho down to -0.58). Valve Driver, DM4 Classic Distortion, Deranged Master and Pocket Fuzz are silent at gain 0:
# D there is D at 1/8. Clawthorn Drive (on ODGain), Bitcrusher (on Gain / 48) and Xenomorph Fuzz (a build without NAM
# A2 Lite) the same way (M5, 2026-11-28), within 0.15 LU at every Mix and Gain.
# Clawthorn Drive (Low Boost, Fuzz), Deez One Mod (Clipping) and Prize Drive (Bass Cut) have switches that are on in a
# new block. Their constants in every table here (MIX_DELTAS, MIX_LAWS, MIX_SONE, MIX_FREQ, MIX_SONE_FREQ) are measured
# with those switches on (2026-12-25; before, off: Clawthorn Drive came out up to 19 dB too loud). With the switches off
# they do not fit. These takes ran with Dry Align, so MIX_P_SHIFT is already taken off their exponents.
# Their dlaw, dp_full and dp_xover had a second step (2026-12-25): what a check on the unit with Auto-Gain On left over at
# Mix 50% (up to 1.4 dB too loud), divided by 3.01 dB.
MIX_DELTAS.update({
    'HD2_DistArbitratorFuzzMono': [-0.1, 0.0, 0.1, 0.2, 0.2, 0.4, 0.5, 0.6, 0.7],
    'HD2_DistCompulsiveDriveMono': [-7.8, 0.0, 2.1, 3.1, 3.8, 4.3, 4.7, 5.0, 5.3],
    'HD2_DistHedgehogD9Mono': [4.3, 5.8, 6.9, 7.6, 8.4, 8.9, 9.2, 9.5, 9.6],
    'HD2_DistIndustrialFuzzMono': [9.1, 9.2, 9.3, 9.5, 9.6, 9.7, 9.8, 9.7, 9.5],
    'HD2_DistMegaphoneMono': [-8.2, -9.4, -9.7, -9.8, -9.9, -9.9, -10.0, -10.1, -10.2],
    'HD2_DistScream808Mono': [2.1, 2.5, 3.4, 4.4, 5.4, 6.7, 8.0, 8.9, 9.6],
    'HD2_DistTopSecretODMono': [-0.9, 0.5, 2.4, 4.5, 6.1, 6.9, 7.7, 8.3, 8.5],
    'HD2_DistTriangleFuzzMono': [-5.7, 2.7, 3.6, 4.1, 4.5, 5.0, 5.3, 5.7, 6.1],
    'HD2_DistTycoctaviaFuzzMono': [12.8, 13.0, 13.2, 13.5, 13.8, 14.0, 14.2, 14.2, 13.9],
    'HD2_DistValveDriverMono': [-27.7, -27.7, 4.0, 9.1, 10.9, 11.9, 13.3, 14.0, 14.1],
    'HD2_DistVerminDistMono': [-24.7, -0.1, 6.1, 8.6, 9.7, 10.6, 11.1, 11.4, 11.6],
    'HD2_DistKWBMono': [-13.0, -12.3, -9.0, -4.6, -1.3, 0.3, 1.6, 2.7, 3.1],
    'HD2_DistWringerFuzzMono': [6.1, 6.7, 7.3, 7.9, 8.3, 8.8, 9.2, 9.5, 9.7],
    'HD2_DistStuporODMono': [-7.9, -2.5, 2.8, 4.5, 5.4, 6.2, 6.8, 7.3, 7.6],
    'HD2_DistThrifterFuzzMono': [3.6, 3.9, 4.1, 4.0, 4.2, 4.5, 4.7, 5.0, 5.4],
    'HD2_DM4BuzzSaw': [-4.7, -3.4, -2.3, -1.4, -0.9, -0.4, 0.0, 0.0, 3.1],
    'HD2_DM4ClassicDistortion': [-21.1, -21.1, -7.3, 4.4, 7.8, 10.0, 10.9, 11.2, 11.4],
    'HD2_DM4ColorDrive': [-9.2, -7.0, -4.8, -3.3, -1.8, 2.8, 6.6, 7.7, 8.3],
    'HD2_DM4FacialFuzz': [10.2, 10.6, 11.3, 12.0, 12.9, 14.1, 15.2, 15.8, 16.3],
    'HD2_DM4FuzzPi': [-4.7, -0.5, 3.9, 6.0, 7.4, 8.2, 9.1, 9.7, 10.0],
    'HD2_DM4HeavyDistortion': [1.3, 7.7, 10.0, 12.2, 13.7, 14.4, 15.0, 15.2, 15.3],
    'HD2_DM4JetFuzz': [10.4, 12.0, 12.8, 13.3, 13.7, 13.9, 14.1, 14.2, 14.2],
    'HD2_DM4JumboFuzz': [-1.1, 1.4, 3.6, 5.9, 7.2, 8.6, 9.9, 10.7, 11.4],
    'HD2_DM4Line6Distortion': [2.8, 9.5, 12.2, 14.3, 15.7, 16.2, 16.7, 17.0, 17.3],
    'HD2_DM4Line6Drive': [-4.9, -2.7, 2.5, 7.5, 9.6, 13.1, 14.9, 17.2, 18.0],
    'HD2_DM4OctaveFuzz': [3.1, 5.1, 6.7, 7.3, 7.7, 7.7, 7.7, 7.6, 7.4],
    'HD2_DM4Overdrive': [-4.2, 0.7, 3.5, 8.6, 9.9, 11.2, 11.9, 12.0, 12.4],
    'HD2_DM4Screamer': [0.1, 3.0, 5.5, 7.1, 7.9, 9.1, 10.4, 11.4, 11.9],
    'HD2_DM4SubOctFuzz': [-21.8, -7.7, 0.5, 8.8, 12.3, 13.8, 14.6, 15.0, 15.3],
    'HD2_DM4TubeDrive': [-18.1, -9.2, -0.2, 8.2, 12.1, 13.8, 16.9, 18.9, 19.5],
    'HD2_DistDeezOneModMono': [2.2, 2.5, 3.1, 3.6, 4.4, 5.3, 6.3, 7.8, 8.7],
    'HD2_DistDeezOneVintageMono': [4.0, 4.3, 4.6, 5.3, 6.0, 6.7, 7.6, 8.8, 9.1],
    'HD2_DistDerangedMasterMono': [-27.0, -27.0, -10.8, -5.5, -1.6, 5.7, 14.4, 18.7, 19.9],
    'HD2_DistAmpegScramblerODMono': [-7.3, -6.2, -4.6, -3.3, -2.2, -1.3, 3.2, 5.3, 5.9],
    'HD2_DistZeroAmpBassDIMono': [-6.9, -6.7, -6.5, -6.0, -5.0, -2.3, 3.5, 6.3, 7.7],
    'HD2_DistDhyanaDriveMono': [-10.2, -4.2, 5.0, 8.3, 9.2, 9.7, 10.2, 10.4, 10.5],
    'HD2_DistHeirApparentMono': [-1.2, 0.4, 2.0, 3.9, 5.7, 7.6, 9.4, 11.1, 13.3],
    'HD2_DistToneSovereignMono': [-4.5, -2.9, -1.2, 0.8, 2.8, 5.2, 7.3, 9.5, 12.1],
    'HD2_DistAlpacaRougeMono': [15.8, 16.6, 19.8, 21.5, 22.5, 23.1, 23.6, 23.8, 23.8],
    'HD2_DistLegendaryDriveMono': [-11.7, 7.8, 13.3, 15.7, 16.3, 16.6, 17.1, 17.1, 17.1],
    'HD2_DistRamsHeadMono': [5.3, 9.2, 9.7, 9.9, 10.0, 10.2, 10.3, 10.6, 10.7],
    'HD2_DistHorizonDriveMono': [1.7, 6.7, 8.5, 9.3, 9.7, 10.1, 10.3, 10.5, 10.5],
    'HD2_DistSwedishChainsawMono': [-3.6, 3.4, 3.8, 3.9, 4.0, 4.5, 4.9, 5.2, 5.5],
    'HD2_DistBallisticFuzzMono': [-2.5, -0.5, 1.8, 2.5, 2.8, 3.1, 3.4, 3.7, 3.8],
    'HD2_DistPocketFuzzMono': [0.8, 0.8, 3.8, 5.7, 6.5, 6.9, 7.3, 7.6, 7.6],
    'HD2_DistRatatouilleDistMono': [-9.1, -7.8, 0.6, 3.2, 4.4, 5.1, 6.1, 6.4, 6.5],
    'Line6BronzeMaster': [-4.4, 2.1, 7.0, 9.3, 9.5, 9.7, 10.1, 10.8, 10.8],
    'KillerZ': [-1.6, 3.1, 4.5, 7.2, 8.1, 8.5, 8.9, 9.0, 9.1],
    'HD2_DistVitalDistMono': [-24.2, -8.9, -0.5, 3.1, 4.5, 6.9, 11.4, 12.8, 13.1],
    'HD2_DistPillarsMono': [-5.3, -3.6, 0.4, 2.6, 3.9, 6.2, 7.5, 8.2, 8.3],
    'HD2_DistDarkDoveFuzzMono': [-1.4, 3.6, 5.6, 6.3, 6.7, 7.1, 7.6, 7.8, 8.0],
    'HD2_DistPrizeDriveMono': [-14.5, -7.4, -0.2, 1.5, 2.1, 2.8, 5.3, 5.9, 5.7],
    'HD2_DistClawthornDriveMono': [-0.2, 0.8, 2.2, 4.1, 4.9, 6.1, 7.0, 7.3, 7.5],
    'HD2_DistBitcrusherMono': [0.2, 5.9, 10.7, 14.0, 16.2, 17.8, 18.8, 19.5, 19.9],
    'HD2_DistXenomorphFuzzMono': [-0.9, 1.5, 1.8, 1.9, 2.0, 2.1, 2.2, 2.4, 2.5],
})
MIX_LAWS.update({
    'HD2_DistArbitratorFuzzMono': [1.75, 1.75, 1.75, 1.75, 1.75, 1.75, 1.75, 1.75, 1.7],
    'HD2_DistCompulsiveDriveMono': [1.9, 1.8, 1.75, 1.65, 1.55, 1.55, 1.55, 1.55, 1.55],
    'HD2_DistHedgehogD9Mono': [1.35, 1.35, 1.4, 1.4, 1.4, 1.4, 1.4, 1.4, 1.4],
    'HD2_DistIndustrialFuzzMono': [0.95, 1.05, 1.15, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7],
    'HD2_DistMegaphoneMono': [1.7, 1.7, 1.75, 1.75, 1.8, 1.8, 1.8, 1.8, 1.8],
    'HD2_DistScream808Mono': [1.75, 1.7, 1.7, 1.7, 1.65, 1.65, 1.6, 1.6, 1.6],
    'HD2_DistTopSecretODMono': [2.0, 1.95, 1.9, 1.85, 1.8, 1.7, 1.55, 1.4, 1.2],
    'HD2_DistTriangleFuzzMono': [1.55, 1.55, 1.6, 1.6, 1.6, 1.55, 1.5, 1.45, 1.4],
    'HD2_DistTycoctaviaFuzzMono': [0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5],
    'HD2_DistValveDriverMono': [1.3, 1.3, 1.3, 1.3, 1.3, 1.25, 1.25, 1.25, 1.25],
    'HD2_DistVerminDistMono': [2.0, 1.95, 1.9, 1.8, 1.7, 1.7, 1.65, 1.65, 1.6],
    'HD2_DistKWBMono': [2.0, 2.0, 2.0, 1.95, 1.95, 1.85, 1.7, 1.55, 1.35],
    'HD2_DistWringerFuzzMono': [0.65, 0.7, 0.75, 0.75, 0.8, 0.8, 0.85, 0.85, 0.85],
    'HD2_DistStuporODMono': [0.55, 0.7, 0.8, 0.9, 1.05, 1.0, 1.0, 1.0, 1.0],
    'HD2_DistThrifterFuzzMono': [1.75, 1.7, 1.7, 1.7, 1.65, 1.65, 1.6, 1.6, 1.6],
    'HD2_DM4BuzzSaw': [0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5],
    'HD2_DM4ClassicDistortion': [1.1, 1.1, 1.1, 1.1, 1.1, 1.15, 1.25, 1.3, 1.4],
    'HD2_DM4ColorDrive': [1.35, 1.35, 1.35, 1.35, 1.35, 1.15, 0.9, 0.6, 0.5],
    'HD2_DM4FacialFuzz': [1.9, 1.9, 1.85, 1.85, 1.85, 1.8, 1.75, 1.7, 1.65],
    'HD2_DM4FuzzPi': [1.7, 1.65, 1.6, 1.6, 1.55, 1.5, 1.45, 1.4, 1.35],
    'HD2_DM4HeavyDistortion': [1.6, 1.6, 1.6, 1.55, 1.55, 1.55, 1.55, 1.55, 1.55],
    'HD2_DM4JetFuzz': [1.35, 1.3, 1.3, 1.3, 1.3, 1.3, 1.3, 1.3, 1.3],
    'HD2_DM4JumboFuzz': [1.05, 1.0, 0.95, 0.9, 0.9, 0.85, 0.85, 0.8, 0.8],
    'HD2_DM4Line6Distortion': [0.85, 0.9, 1.0, 1.05, 1.1, 1.15, 1.2, 1.2, 1.25],
    'HD2_DM4Line6Drive': [0.95, 0.95, 0.95, 0.95, 0.95, 0.95, 1.0, 1.05, 1.1],
    'HD2_DM4OctaveFuzz': [0.55, 0.55, 0.6, 0.6, 0.6, 0.65, 0.7, 0.7, 0.75],
    'HD2_DM4Overdrive': [1.85, 1.85, 1.8, 1.75, 1.75, 1.6, 1.45, 1.3, 1.15],
    'HD2_DM4Screamer': [1.3, 1.3, 1.3, 1.3, 1.3, 1.3, 1.3, 1.3, 1.3],
    'HD2_DM4SubOctFuzz': [1.8, 1.75, 1.75, 1.7, 1.7, 1.7, 1.65, 1.65, 1.65],
    'HD2_DM4TubeDrive': [1.25, 1.25, 1.25, 1.25, 1.25, 1.25, 1.3, 1.3, 1.35],
    'HD2_DistDeezOneModMono': [1.297, 1.298, 1.298, 1.299, 1.3, 1.228, 1.157, 1.085, 1.014],
    'HD2_DistDeezOneVintageMono': [1.7, 1.7, 1.65, 1.65, 1.65, 1.6, 1.55, 1.55, 1.5],
    'HD2_DistDerangedMasterMono': [0.85, 0.85, 0.85, 0.85, 0.85, 0.85, 0.85, 0.85, 0.85],
    'HD2_DistAmpegScramblerODMono': [1.8, 1.8, 1.8, 1.8, 1.8, 1.75, 1.7, 1.7, 1.65],
    'HD2_DistZeroAmpBassDIMono': [1.9, 1.9, 1.9, 1.9, 1.9, 1.85, 1.8, 1.8, 1.75],
    'HD2_DistDhyanaDriveMono': [2.0, 1.95, 1.9, 1.8, 1.75, 1.75, 1.75, 1.75, 1.75],
    'HD2_DistHeirApparentMono': [1.8, 1.75, 1.7, 1.65, 1.65, 1.5, 1.35, 1.2, 1.05],
    'HD2_DistToneSovereignMono': [1.4, 1.35, 1.35, 1.3, 1.25, 1.15, 1.0, 0.85, 0.7],
    'HD2_DistAlpacaRougeMono': [1.85, 1.85, 1.85, 1.85, 1.85, 1.85, 1.85, 1.85, 1.85],
    'HD2_DistLegendaryDriveMono': [0.8, 0.75, 0.7, 0.6, 0.5, 0.6, 0.65, 0.75, 0.8],
    'HD2_DistRamsHeadMono': [1.45, 1.5, 1.5, 1.55, 1.6, 1.6, 1.55, 1.55, 1.55],
    'HD2_DistHorizonDriveMono': [1.7, 1.65, 1.6, 1.5, 1.45, 1.45, 1.4, 1.4, 1.4],
    'HD2_DistSwedishChainsawMono': [1.55, 1.4, 1.3, 1.2, 1.05, 1.0, 1.0, 0.95, 0.95],
    'HD2_DistBallisticFuzzMono': [1.75, 1.75, 1.75, 1.7, 1.7, 1.7, 1.7, 1.7, 1.7],
    'HD2_DistPocketFuzzMono': [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.05],
    'HD2_DistRatatouilleDistMono': [2.0, 1.95, 1.9, 1.85, 1.75, 1.75, 1.75, 1.75, 1.75],
    'Line6BronzeMaster': [0.9, 0.9, 0.85, 0.85, 0.85, 0.85, 0.85, 0.85, 0.85],
    'KillerZ': [1.1, 1.15, 1.15, 1.2, 1.2, 1.2, 1.2, 1.2, 1.2],
    'HD2_DistVitalDistMono': [1.8, 1.75, 1.75, 1.7, 1.65, 1.65, 1.65, 1.65, 1.65],
    'HD2_DistPillarsMono': [1.6, 1.55, 1.5, 1.45, 1.45, 1.45, 1.45, 1.45, 1.45],
    'HD2_DistDarkDoveFuzzMono': [1.55, 1.55, 1.55, 1.55, 1.6, 1.55, 1.55, 1.55, 1.5],
    'HD2_DistPrizeDriveMono': [1.536, 1.446, 1.356, 1.265, 1.175, 1.177, 1.18, 1.182, 1.184],
    'HD2_DistClawthornDriveMono': [1.35, 1.429, 1.508, 1.587, 1.667, 1.666, 1.666, 1.665, 1.665],
    'HD2_DistBitcrusherMono': [1.75, 1.75, 1.75, 1.75, 1.75, 1.75, 1.7, 1.7, 1.65],
    'HD2_DistXenomorphFuzzMono': [1.4, 1.45, 1.45, 1.45, 1.5, 1.45, 1.45, 1.45, 1.45],
})
# Minotaur (XOVER_MIX, 2026-11-29, mino3: dry 0.00 LU at gains 0, 1/2, 1): its wet keeps much of the clean bass, rho
# 0.46..1.00 at Mix 50 %, so p near 2 below gain 1
MIX_DELTAS['HD2_DistMinotaurMono'] = [-0.9, 2.8, 3.4, 3.4, 4.2, 5.1, 7.2, 9.8, 14.8]
MIX_LAWS['HD2_DistMinotaurMono'] = [2.0, 1.95, 1.95, 1.95, 1.9, 1.9, 1.85, 1.8, 1.55]
# Auto gain with Freq on (M2, 2026-11-29): above the high-pass at Freq the drive gets less of the bass and the block
# turns quieter (Mix 100 %, Riff, Mode Full: median over the models 5 dB at gain 0 / 200 Hz, 19 dB at 500 Hz). With Freq
# on the wet signal is raised by E(g, f) on top of D, at most MIX_FREQ_CAP (2026-11-28: 6 dB, above it the highs
# turn too loud and hiss): E = -(Delta100(f) - Delta100(Off)) measured at gains 0, 1/2, 1 and Freq 100, 200, 300,
# 500, 700, 1000 Hz (a silent take: the cap), linear in g, in f a least-squares fit of the log-f interpolation, so
# E(g, u) = sum_j E_HATS[j](g) * e[j](u), exact on the gain points, within 0.61 dB at the measured ones (mean 0.40).
# Valve Driver and Pocket Fuzz are silent at gain 0 even with Freq Off, so E there has no meaning of its own but sets
# the line down from gain 1/2: their gain-0 row is the least-squares fit to E measured at gains 1/8, 1/4 and 3/8
# (2026-12-27; the cap in its place had turned them up to 4.4 dB too loud below gain 1/2, 100..300 Hz).
# u = MIX_WARP(Freq / 1000) bends the 125 Hz grid of the 9-point curves toward 100..300 Hz, where E rises (its
# points at 0, 100, 150, 200, 250, 300, 500, 700, 1000 Hz). The exponent with Freq on: p_full(u) per model, from the
# measured 50 % sum at gain 1/2 (200, 500, 1000 Hz; 100 and 300 Hz (p200 + p500) / 2, as Teemah! measured), within
# 0.1..2 (at the high-pass's corner dry and drive cancel in part, rho down to -0.46: p near 0, both near full);
# Mode Xover MIX_P_XOVER (Teemah!'s, provisional until measured per model). Teemah! (pid 302, measured at five gains)
# keeps its own rank-3 sum on t = Freq / 1000 and its curves. Bitcrusher: below 8 bits its level moves with BitDepth
# (Freq Off, Mix 100 %: up to +3.9 LU at Gain 0, -16 LU at Gain 48), so its wet also takes
# sum_j E_HATS[j](g) * bits.e[j](BitDepth / 8) below 8 bits (D was measured at 8), uncapped like D.
# Mix balance (2026-11-29, from playing: Xover is set near 50 % and wants a fine middle, its ends matter little;
# Full wants a fine middle and fine ends below 10 %, a little drive under the clean signal being easy to hear, while
# above 90 % a little dry under the drive is hard to hear, so there the dry comes in faster). The exponent p tied the
# feel of the knob to the loudness (the middle's steepness was 0.27 p dB per %), so the balance R = wet - dry takes a
# curve of its own per Mode, the same for every Freq: R(Mix) = k(Mix) (dB(Mix) - dB(1 - Mix)), k on the nine points
# (MIX_BAL_K; Freq Off takes Full's). Wet and dry are the power-complementary pair of that balance, wet = k dB(Mix) + A,
# dry = k dB(1 - Mix) + A, A = N(Mix) + K s, N = -10 lg(Mix^2k + (1 - Mix)^2k), s = 2 w0 d0 (1 at 50 %, 0 at the
# ends), and K = 3.0103 (1 - p) the measured p's loudness term: at Mix 50 % both are p * -3.01 dB as before, at the ends
# the plain wet and dry; in between the sum stays within 0.4 dB for p 0.1..2 (0.36 at p 0.1, rho -0.48). s comes from x = dB(s) on a
# 6 dB grid (MIX_BAL_SX), on the Mix grid it was 1 dB off near 95 %. K is built from p's own curves (3.0103 (1 - p)
# on each), 2 N + 6.02 and its scaled form as curves of their own: fewer flat constants (Entry 4).
# Loudness by ear (2026-11-30, stage A: Mix 100 %, Freq Off, Full, the riff at 85 dB SPL): c in dB by which the wet
# sounds louder than the dry signal at equal LUFS, mean of ISO 532-1 N5 and ISO 532-3 (long-term loudness maximum),
# on D's 9 gain points; silent takes at gain 0 take their neighbour's value. D rises by k c; k = 2/3 by a
# listening test 2026-11-30 (k 1 and 3/4: distortion a bit too quiet at Mix 100 %, 1/2: too loud). HX_MIX_SONE = k
# overrides it, 0 gives D by LUFS alone
MIX_SONE = {
    'HD2_DM4BuzzSaw': [7.7, 8.0, 8.4, 8.8, 8.9, 9.1, 9.3, 9.3, 10.7],
    'HD2_DM4ClassicDistortion': [7.2, 7.2, 6.8, 7.5, 8.8, 9.7, 8.9, 8.9, 8.6],
    'HD2_DM4ColorDrive': [1.1, 1.1, 1.1, 1.1, 1.1, 2.0, 4.7, 8.5, 9.9],
    'HD2_DM4FacialFuzz': [-1.5, -1.3, -1.0, -0.7, -0.2, 0.3, 1.8, 3.2, 4.7],
    'HD2_DM4FuzzPi': [-1.3, 0.1, 2.3, 4.3, 6.2, 7.4, 9.0, 10.4, 11.2],
    'HD2_DM4HeavyDistortion': [-1.3, -0.1, 1.4, 3.5, 4.8, 5.6, 6.3, 6.5, 6.6],
    'HD2_DM4JetFuzz': [2.3, 3.4, 4.0, 4.4, 4.8, 5.0, 5.3, 5.5, 5.6],
    'HD2_DM4JumboFuzz': [0.6, 1.5, 2.5, 4.0, 5.3, 6.9, 8.6, 9.6, 10.3],
    'HD2_DM4Line6Distortion': [2.6, 3.3, 5.0, 6.2, 6.7, 7.0, 7.0, 7.0, 6.9],
    'HD2_DM4Line6Drive': [-0.6, -0.6, -0.6, -0.4, 0.0, 1.8, 3.5, 5.5, 6.2],
    'HD2_DM4OctaveFuzz': [5.9, 7.0, 8.1, 8.8, 9.0, 9.1, 9.7, 10.1, 10.4],
    'HD2_DM4Overdrive': [-1.1, -0.8, -0.3, 1.5, 2.5, 4.8, 7.3, 8.9, 9.2],
    'HD2_DM4Screamer': [2.9, 3.0, 3.3, 3.5, 4.0, 4.5, 5.2, 5.6, 5.9],
    'HD2_DM4SubOctFuzz': [-3.1, -3.1, -3.2, -1.7, 0.5, 2.2, 3.0, 3.6, 4.3],
    'HD2_DM4TubeDrive': [1.1, 1.1, 1.0, 1.6, 1.9, 2.5, 4.2, 5.3, 5.4],
    'HD2_DistAlpacaRougeMono': [-1.9, -1.8, -1.4, -0.9, -0.5, -0.2, 0.0, 0.1, 0.2],
    'HD2_DistAmpegScramblerODMono': [-1.4, -1.3, -1.1, -1.0, -0.9, -0.8, 0.1, 1.6, 2.3],
    'HD2_DistArbitratorFuzzMono': [6.8, 7.0, 7.2, 7.3, 7.5, 7.8, 8.2, 8.4, 8.6],
    'HD2_DistBallisticFuzzMono': [-1.7, 4.0, 7.2, 7.6, 7.9, 8.0, 8.0, 8.2, 8.2],
    'HD2_DistBitcrusherMono': [5.9, 3.9, 2.9, 3.0, 3.4, 4.2, 5.3, 6.4, 7.2],
    'HD2_DistClawthornDriveMono': [7.6, 7.0, 6.4, 5.5, 5.3, 5.0, 4.8, 4.8, 4.7],
    'HD2_DistCompulsiveDriveMono': [2.9, 4.8, 5.6, 6.0, 6.2, 6.4, 6.4, 6.4, 6.4],
    'HD2_DistDarkDoveFuzzMono': [1.3, 3.7, 4.3, 4.3, 4.5, 4.8, 5.3, 5.8, 6.3],
    'HD2_DistDeezOneModMono': [4.9, 5.2, 5.6, 6.1, 6.8, 7.5, 8.5, 10.1, 11.3],
    'HD2_DistDeezOneVintageMono': [4.3, 4.4, 4.9, 5.3, 5.7, 6.2, 7.1, 8.6, 9.1],
    'HD2_DistDerangedMasterMono': [5.8, 5.8, 5.9, 5.9, 5.9, 5.9, 5.9, 5.9, 5.9],
    'HD2_DistDhyanaDriveMono': [-1.4, 0.6, 3.0, 3.3, 3.7, 3.9, 4.0, 4.2, 4.2],
    'HD2_DistHedgehogD9Mono': [3.2, 3.7, 4.3, 4.7, 5.0, 5.2, 5.3, 5.3, 5.4],
    'HD2_DistHeirApparentMono': [1.3, 1.4, 1.7, 1.7, 1.8, 2.1, 2.6, 3.5, 4.9],
    'HD2_DistHorizonDriveMono': [2.2, 4.0, 5.3, 6.0, 6.4, 6.6, 6.7, 6.7, 6.8],
    'HD2_DistIndustrialFuzzMono': [11.8, 11.6, 11.5, 11.2, 11.0, 10.9, 10.6, 10.4, 9.8],
    'HD2_DistKWBMono': [-0.1, -0.1, -0.0, 0.1, 0.8, 1.8, 3.3, 6.7, 8.8],
    'HD2_DistLegendaryDriveMono': [2.6, 2.6, 4.6, 5.2, 5.5, 5.7, 6.2, 6.9, 7.3],
    'HD2_DistMegaphoneMono': [9.7, 9.8, 10.0, 10.0, 10.1, 10.1, 10.2, 10.3, 10.4],
    'HD2_DistMinotaurMono': [0.4, 2.1, 2.0, 2.1, 2.4, 2.7, 3.3, 4.0, 5.8],
    'HD2_DistPillarsMono': [2.9, 3.0, 3.1, 3.6, 4.2, 5.7, 6.7, 7.1, 7.2],
    'HD2_DistPocketFuzzMono': [4.3, 4.3, 6.2, 7.8, 8.3, 8.7, 9.0, 9.2, 9.3],
    'HD2_DistPrizeDriveMono': [0.9, 1.8, 2.4, 3.3, 3.8, 4.0, 5.2, 5.5, 5.4],
    'HD2_DistRamsHeadMono': [2.4, 5.0, 4.9, 4.8, 5.0, 5.0, 5.3, 5.9, 6.7],
    'HD2_DistRatatouilleDistMono': [-0.0, 0.9, 5.2, 7.1, 8.2, 8.9, 9.3, 8.7, 8.5],
    'HD2_DistScream808Mono': [2.0, 2.1, 2.3, 2.7, 3.0, 3.6, 4.3, 4.8, 5.1],
    'HD2_DistStuporODMono': [2.4, 3.4, 4.4, 4.9, 5.3, 5.3, 5.5, 5.6, 5.6],
    'HD2_DistSwedishChainsawMono': [5.4, 10.3, 10.6, 10.7, 10.7, 11.0, 11.3, 11.6, 11.7],
    'HD2_DistTeemahMono': [-0.8, 0.4, 1.8, 2.8, 3.8, 4.5, 5.1, 5.5, 5.5],
    'HD2_DistThrifterFuzzMono': [4.0, 5.1, 6.1, 7.2, 8.0, 8.5, 9.0, 9.3, 9.3],
    'HD2_DistToneSovereignMono': [1.5, 1.6, 1.8, 1.8, 1.9, 1.9, 2.3, 3.0, 4.5],
    'HD2_DistTopSecretODMono': [0.4, 0.7, 1.3, 2.1, 3.2, 4.4, 6.3, 8.8, 10.2],
    'HD2_DistTriangleFuzzMono': [-0.8, 2.3, 2.7, 3.2, 3.4, 3.9, 4.5, 5.5, 7.6],
    'HD2_DistTycoctaviaFuzzMono': [5.4, 5.5, 5.7, 6.0, 6.4, 7.4, 8.9, 10.1, 11.3],
    'HD2_DistValveDriverMono': [2.9, 2.9, 3.1, 4.4, 5.0, 5.5, 6.0, 5.9, 5.9],
    'HD2_DistVerminDistMono': [2.4, 2.8, 5.3, 6.5, 7.4, 8.2, 8.3, 8.0, 7.7],
    'HD2_DistVitalDistMono': [4.2, 10.1, 6.8, 6.2, 6.3, 6.2, 6.8, 7.1, 7.2],
    'HD2_DistWringerFuzzMono': [5.9, 6.4, 6.8, 7.1, 7.6, 7.9, 8.3, 8.6, 8.8],
    'HD2_DistXenomorphFuzzMono': [9.5, 9.1, 9.1, 9.2, 9.4, 9.8, 10.1, 10.5, 11.1],
    'HD2_DistZeroAmpBassDIMono': [-3.7, -3.8, -3.8, -3.8, -4.0, -4.1, -4.1, -3.5, -3.1],
    'KillerZ': [0.2, 1.6, 2.9, 6.5, 7.6, 8.3, 8.8, 9.1, 9.0],
    'Line6BronzeMaster': [-0.6, 1.5, 6.6, 9.3, 10.4, 10.7, 10.6, 10.4, 10.4],
}
MIX_SONE_K = float(os.environ.get('HX_MIX_SONE', '0.6667'))
if MIX_SONE_K:
    for _n, _c in MIX_SONE.items():
        MIX_DELTAS[_n] = [round(d + MIX_SONE_K * x, 2) for d, x in zip(MIX_DELTAS[_n], _c)]
MIX_BALANCE = set(MIX_DELTAS)                         # every auto-gain model (2026-11-29)
MIX_BAL_K = {'full': [1.2, 1.2, 1.05, 0.9, 0.7, 0.86, 0.85, 0.7, 0.5],
             'xover': [1.0, 1.0, 0.9, 0.8, 0.7, 0.8, 0.9, 1.0, 1.0]}
MIX_BAL_SX = [0.0] + [round(10 ** ((-48 + 6 * j) / 20), 6) for j in range(1, 9)]   # s at dB(s) = -48, -42 .. 0


def mix_bal_n(k):
    """N on the Mix grid for the balance curve k: -10 lg(Mix^2k + (1 - Mix)^2k), k taken on the grid."""
    return [round(-10 * math.log10((j / 8) ** (2 * k[j]) + (1 - j / 8) ** (2 * k[j])), 4) + 0.0 for j in range(9)]
MIX_FREQ_CAP = 6.0
E_HATS = ([1.0, 0.75, 0.5, 0.25, 0.0, 0.0, 0.0, 0.0, 0.0], [0.0, 0.25, 0.5, 0.75, 1.0, 0.75, 0.5, 0.25, 0.0],
          [0.0, 0.0, 0.0, 0.0, 0.0, 0.25, 0.5, 0.75, 1.0])
MIX_BITS_TOP = 8.0                                     # BitDepth from which D holds (its default)
MIX_WARP = [0.0, 0.1875, 0.5, 0.6719, 0.75, 0.8281, 0.8958, 0.9479, 1.0]
MIX_P_XOVER = [0.502, 0.665, 1.136, 1.248, 1.258, 1.176, 1.118, 1.08, 1.047]
MIX_FREQ = {
    'HD2_DistTeemahMono': {'e_gain': [[-16.1914, -16.1609, -16.1303, -15.9991, -15.8679, -15.5075, -15.0962, -14.8759, -14.5217], [1.9345, 1.7704, 1.6062, 0.9015, 0.1968, -0.6718, -1.587, -2.1074, -2.5934], [0.6719, 0.4905, 0.3091, -0.4696, -1.2484, -0.7475, 0.0122, 0.3439, 0.6763]],
                           'e_freq': [[0.0, -0.1239, -0.3174, -0.3819, -0.3842, -0.3842, -0.3842, -0.3842, -0.3842], [0.0, 0.6657, 0.6753, -0.0979, -0.1351, -0.1351, -0.1351, -0.1351, -0.1351], [0.0, 0.7356, -0.6629, -0.0017, 0.0624, 0.0624, 0.0624, 0.0624, 0.0624]],
                           'p_full': [0.5, 0.5, 0.5, 0.739, 1.074, 1.103, 1.103, 1.069, 1.04], 'p_xover': [0.502, 0.665, 1.136, 1.248, 1.258, 1.176, 1.118, 1.08, 1.047]},
    'HD2_DistArbitratorFuzzMono': {'e': [[0.12, -0.7, -0.68, -0.61, 0.12, 1.83, 5.95, 6.0, 5.99], [0.17, -1.01, -1.04, -1.0, -0.56, 0.62, 3.73, 6.0, 5.96], [0.22, -1.35, -1.7, -1.86, -2.04, -1.78, -0.41, 1.44, 3.78]],
        'p_full': [0.727, 0.745, 0.535, 0.397, 0.599, 0.813, 1.063, 1.072, 1.069]},
    'HD2_DistCompulsiveDriveMono': {'e': [[-0.22, 1.73, 4.36, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [0.04, -0.02, 1.15, 1.9, 3.34, 4.74, 5.95, 6.0, 5.99], [0.04, -0.03, 1.01, 1.69, 2.84, 4.19, 5.95, 6.0, 5.99]],
        'p_full': [0.735, 0.759, 0.48, 0.297, 0.565, 0.849, 1.179, 1.121, 1.047]},
    'HD2_DistHedgehogD9Mono': {'e': [[-0.15, 1.16, 2.65, 3.54, 5.1, 6.0, 5.96, 6.0, 5.99], [0.14, -0.61, 0.6, 1.38, 2.79, 4.29, 5.95, 6.0, 5.99], [0.08, -0.35, 0.45, 0.99, 2.21, 3.73, 5.95, 6.0, 5.99]],
        'p_full': [0.882, 0.901, 0.681, 0.537, 0.748, 0.972, 1.231, 1.16, 1.077]},
    'HD2_DistIndustrialFuzzMono': {'e': [[-0.01, 0.03, -0.17, -0.28, -0.05, 0.54, 2.18, 5.04, 5.99], [0.02, -0.16, -0.36, -0.47, -0.36, 0.06, 1.38, 4.09, 6.0], [0.05, -0.33, -0.55, -0.66, -0.9, -0.73, 0.55, 3.13, 6.0]],
        'p_full': [0.973, 0.989, 0.801, 0.678, 0.858, 1.051, 1.272, 1.159, 1.037]},
    'HD2_DistScream808Mono': {'e': [[-0.04, 0.59, 2.67, 3.97, 5.25, 6.0, 5.96, 6.0, 5.99], [0.04, 0.04, 1.46, 2.32, 4.65, 6.0, 5.94, 6.0, 5.99], [0.04, -0.14, 0.47, 0.87, 1.97, 3.48, 5.95, 6.0, 5.99]],
        'p_full': [0.694, 0.72, 0.422, 0.226, 0.513, 0.816, 1.169, 1.122, 1.057]},
    'HD2_DistTopSecretODMono': {'e': [[-0.14, 1.29, 4.19, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [0.04, 0.02, 1.46, 2.34, 4.52, 6.0, 5.94, 6.0, 5.99], [0.06, -0.28, -0.05, 0.13, 0.75, 1.78, 3.91, 6.0, 5.96]],
        'p_full': [0.575, 0.599, 0.32, 0.137, 0.405, 0.689, 1.02, 1.043, 1.049]},
    'HD2_DistTriangleFuzzMono': {'e': [[0.01, 0.31, 2.38, 3.68, 5.14, 6.0, 5.96, 6.0, 5.99], [0.08, -0.32, 0.44, 0.95, 2.21, 3.76, 5.95, 6.0, 5.99], [0.04, -0.18, -0.03, 0.08, 0.68, 1.78, 4.22, 6.0, 5.97]],
        'p_full': [0.641, 0.651, 0.535, 0.459, 0.57, 0.688, 0.827, 0.99, 1.142]},
    'HD2_DistTycoctaviaFuzzMono': {'e': [[-0.44, 2.87, 4.58, 5.59, 5.85, 6.0, 5.99, 6.0, 6.0], [-0.21, 1.42, 2.39, 2.92, 4.87, 6.0, 5.95, 6.0, 5.99], [-0.17, 0.93, 0.53, 0.27, -0.02, 0.14, 1.66, 5.64, 5.95]],
        'p_full': [0.458, 0.451, 0.53, 0.581, 0.506, 0.425, 0.335, 0.632, 0.926]},
    'HD2_DistValveDriverMono': {'e': [[-0.02, 0.66, 3.72, 5.68, 5.87, 6.0, 5.99, 6.0, 6.0], [0.17, -0.86, 0.1, 0.72, 2.65, 4.46, 5.93, 6.0, 5.99], [0.0, 0.04, 0.13, 0.21, 0.73, 1.96, 5.01, 6.0, 5.98]],
        'p_full': [0.862, 0.881, 0.661, 0.517, 0.728, 0.952, 1.212, 1.145, 1.067]},
    'HD2_DistVerminDistMono': {'e': [[-0.26, 1.99, 4.47, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [0.06, -0.25, 0.49, 0.98, 1.99, 3.43, 5.95, 6.0, 5.99], [0.11, -0.68, -0.75, -0.76, -0.51, -0.06, 0.91, 2.76, 6.0]],
        'p_full': [0.685, 0.708, 0.435, 0.257, 0.519, 0.797, 1.12, 1.082, 1.028]},
    'HD2_DistKWBMono': {'e': [[-0.29, 2.11, 4.52, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [-0.33, 2.35, 4.62, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [0.08, -0.34, 0.39, 0.88, 2.04, 3.56, 5.95, 6.0, 5.99]],
        'p_full': [0.52, 0.543, 0.273, 0.1, 0.356, 0.631, 0.951, 0.978, 0.989]},
    'HD2_DistWringerFuzzMono': {'e': [[-0.03, 0.31, 0.99, 1.41, 2.95, 4.48, 5.95, 6.0, 5.99], [0.0, 0.14, 0.93, 1.48, 1.76, 2.86, 5.97, 6.0, 6.0], [0.05, -0.15, 0.74, 1.33, 1.74, 2.24, 3.07, 6.0, 5.95]],
        'p_full': [0.397, 0.392, 0.452, 0.491, 0.434, 0.372, 0.304, 0.551, 0.795]},
    'HD2_DistStuporODMono': {'e': [[0.02, 0.25, 2.31, 3.6, 5.11, 6.0, 5.96, 6.0, 5.99], [0.06, -0.18, 0.73, 1.3, 2.96, 4.56, 5.94, 6.0, 5.99], [0.05, -0.18, 0.48, 0.9, 2.23, 3.81, 5.95, 6.0, 5.99]],
        'p_full': [1.098, 1.08, 1.293, 1.433, 1.228, 1.01, 0.758, 0.845, 0.943]},
    'HD2_DistClawthornDriveMono': {'e': [[-0.02, 0.18, 0.43, 0.6, 1.14, 2.15, 4.42, 6.0, 5.97], [0.08, -0.37, 0.09, 0.42, 1.39, 2.95, 5.95, 6.0, 5.99], [0.06, -0.34, -0.24, -0.14, 0.47, 1.81, 5.02, 6.0, 5.98]],
        'p_full': [0.301, 0.333, 0.1, 0.1, 0.1, 0.287, 0.685, 0.379, 0.1]},
    'HD2_DistThrifterFuzzMono': {'e': [[0.13, -0.45, 1.37, 2.51, 4.71, 6.0, 5.94, 6.0, 5.99], [0.21, -1.16, -0.55, -0.11, 1.18, 2.97, 5.94, 6.0, 5.99], [0.23, -1.36, -1.22, -1.06, -0.45, 0.88, 4.1, 6.0, 5.96]],
        'p_full': [0.372, 0.379, 0.306, 0.259, 0.329, 0.401, 0.49, 0.732, 0.964]},
    'HD2_DM4BuzzSaw': {'e': [[0.1, -0.3, 1.35, 2.37, 4.67, 6.0, 5.94, 6.0, 5.99], [0.16, -0.73, 0.36, 1.04, 3.35, 5.22, 5.93, 6.0, 5.99], [0.12, -0.63, -0.33, -0.1, 1.11, 2.87, 5.94, 6.0, 5.99]],
        'p_full': [1.036, 1.045, 0.945, 0.879, 0.975, 1.078, 1.196, 1.099, 0.998]},
    'HD2_DM4ClassicDistortion': {'e': [[-0.04, 0.57, 2.42, 3.56, 5.1, 6.0, 5.96, 6.0, 5.99], [0.06, -0.3, 0.13, 0.44, 1.26, 2.73, 5.8, 6.0, 5.99], [0.02, -0.14, -0.22, -0.26, -0.03, 0.49, 1.79, 4.02, 6.0]],
        'p_full': [0.857, 0.876, 0.659, 0.517, 0.725, 0.946, 1.202, 1.13, 1.047]},
    'HD2_DM4ColorDrive': {'e': [[-0.1, 1.04, 3.58, 5.19, 5.69, 6.0, 5.99, 6.0, 6.0], [-0.1, 1.05, 3.59, 5.2, 5.7, 6.0, 5.99, 6.0, 6.0], [0.11, -0.53, 0.0, 0.38, 1.39, 2.98, 5.95, 6.0, 5.99]],
        'p_full': [0.775, 0.798, 0.531, 0.357, 0.613, 0.885, 1.2, 1.105, 0.997]},
    'HD2_DM4FacialFuzz': {'e': [[0.05, 0.28, 3.5, 5.57, 5.83, 6.0, 5.99, 6.0, 6.0], [0.03, 0.18, 2.31, 3.65, 5.13, 6.0, 5.96, 6.0, 5.99], [0.06, -0.31, 0.01, 0.23, 0.67, 1.54, 3.63, 6.0, 5.96]],
        'p_full': [0.499, 0.513, 0.341, 0.228, 0.394, 0.569, 0.775, 0.889, 0.991]},
    'HD2_DM4FuzzPi': {'e': [[-0.1, 1.12, 4.12, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [0.08, -0.27, 0.98, 1.77, 3.47, 4.98, 5.94, 6.0, 5.99], [0.08, -0.47, -0.35, -0.25, 0.09, 0.56, 1.38, 2.04, 2.86]],
        'p_full': [0.682, 0.7, 0.487, 0.347, 0.552, 0.769, 1.023, 1.058, 1.079]},
    'HD2_DM4HeavyDistortion': {'e': [[-0.12, 1.22, 4.16, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [-0.02, 0.46, 2.57, 3.88, 5.22, 6.0, 5.96, 6.0, 5.99], [-0.03, 0.44, 2.12, 3.18, 4.3, 5.31, 5.96, 6.0, 5.99]],
        'p_full': [0.755, 0.766, 0.635, 0.548, 0.675, 0.809, 0.966, 1.043, 1.111]},
    'HD2_DM4JetFuzz': {'e': [[0.03, 0.08, 1.6, 2.56, 4.06, 5.32, 5.95, 6.0, 5.99], [0.0, 0.14, 0.99, 1.55, 2.03, 2.9, 4.79, 6.0, 5.98], [0.0, 0.12, 0.79, 1.22, 1.41, 1.78, 2.59, 4.29, 6.0]],
        'p_full': [0.767, 0.775, 0.681, 0.619, 0.709, 0.805, 0.918, 1.065, 1.202]},
    'HD2_DM4JumboFuzz': {'e': [[0.07, -0.03, 2.15, 3.53, 5.09, 6.0, 5.96, 6.0, 5.99], [0.09, -0.4, 0.18, 0.54, 2.8, 4.76, 5.93, 6.0, 5.99], [0.11, -0.73, -1.02, -1.16, -0.65, 0.48, 3.29, 6.0, 5.95]],
        'p_full': [0.887, 0.906, 0.683, 0.537, 0.751, 0.978, 1.241, 1.17, 1.087]},
    'HD2_DM4Line6Distortion': {'e': [[-0.05, 0.76, 3.59, 5.38, 5.76, 6.0, 5.99, 6.0, 6.0], [0.03, 0.01, 1.16, 1.87, 3.51, 4.98, 5.95, 6.0, 5.99], [0.0, 0.15, 1.03, 1.6, 2.51, 3.69, 5.54, 6.0, 5.99]],
        'p_full': [0.828, 0.844, 0.665, 0.548, 0.72, 0.902, 1.113, 1.086, 1.048]},
    'HD2_DM4Line6Drive': {'e': [[-0.02, 0.59, 3.21, 4.88, 5.58, 6.0, 5.98, 6.0, 6.0], [-0.02, 0.48, 2.76, 4.19, 5.33, 6.0, 5.97, 6.0, 6.0], [-0.01, 0.14, 0.72, 1.1, 1.99, 3.21, 5.24, 6.0, 5.98]],
        'p_full': [0.887, 0.905, 0.701, 0.568, 0.763, 0.971, 1.212, 1.109, 0.997]},
    'HD2_DM4OctaveFuzz': {'e': [[0.06, 0.02, 2.13, 3.46, 5.06, 6.0, 5.96, 6.0, 5.99], [-0.14, 0.97, 1.78, 2.28, 2.2, 2.34, 3.19, 6.0, 5.95], [-0.09, 0.74, 1.82, 2.49, 2.29, 1.97, 1.3, 2.28, 5.49]],
        'p_full': [0.541, 0.538, 0.57, 0.59, 0.56, 0.528, 0.493, 0.7, 0.904]},
    'HD2_DM4Overdrive': {'e': [[-0.2, 1.67, 4.34, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [0.04, 0.0, 1.45, 2.33, 4.65, 6.0, 5.94, 6.0, 5.99], [0.06, -0.31, -0.02, 0.19, 0.89, 2.14, 4.77, 6.0, 5.97]],
        'p_full': [0.59, 0.613, 0.343, 0.167, 0.426, 0.701, 1.02, 1.033, 1.029]},
    'HD2_DM4Screamer': {'e': [[-0.04, 0.62, 2.75, 4.08, 5.29, 6.0, 5.97, 6.0, 5.99], [0.05, -0.09, 1.23, 2.03, 4.49, 6.0, 5.93, 6.0, 5.99], [0.06, -0.24, 0.33, 0.71, 1.83, 3.38, 5.95, 6.0, 5.99]],
        'p_full': [0.8, 0.823, 0.559, 0.387, 0.64, 0.909, 1.22, 1.146, 1.057]},
    'HD2_DM4SubOctFuzz': {'e': [[-0.19, 1.6, 4.31, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [0.05, 0.06, 2.12, 3.42, 5.05, 6.0, 5.95, 6.0, 5.99], [0.09, -0.39, 0.58, 1.22, 2.21, 3.61, 5.95, 6.0, 5.99]],
        'p_full': [0.595, 0.606, 0.481, 0.398, 0.519, 0.646, 0.796, 0.904, 1.001]},
    'HD2_DM4TubeDrive': {'e': [[-0.05, 0.72, 3.07, 4.55, 5.46, 6.0, 5.97, 6.0, 6.0], [0.08, -0.13, 1.98, 3.32, 5.01, 6.0, 5.95, 6.0, 5.99], [0.04, -0.16, 0.41, 0.8, 1.73, 3.2, 5.95, 6.0, 5.99]],
        'p_full': [0.78, 0.803, 0.539, 0.367, 0.62, 0.889, 1.2, 1.12, 1.027]},
    'HD2_DistDeezOneModMono': {'e': [[0.01, 0.24, 1.97, 3.04, 4.91, 6.0, 5.95, 6.0, 5.99], [0.08, -0.28, 0.86, 1.58, 3.46, 5.06, 5.94, 6.0, 5.99], [0.03, -0.17, -0.12, -0.09, 0.07, 0.35, 0.95, 1.84, 3.27]],
        'p_full': [0.119, 0.116, 0.146, 0.155, 0.469, 0.603, 0.28, 0.116, 0.1]},
    'HD2_DistDeezOneVintageMono': {'e': [[0.05, -0.01, 1.63, 2.64, 4.77, 6.0, 5.94, 6.0, 5.99], [0.03, 0.03, 1.25, 2.01, 3.86, 5.35, 5.94, 6.0, 5.99], [0.01, 0.05, 0.63, 1.01, 1.63, 2.49, 3.93, 5.27, 6.0]],
        'p_full': [0.66, 0.683, 0.425, 0.257, 0.504, 0.766, 1.071, 1.072, 1.058]},
    'HD2_DistDerangedMasterMono': {'e': [[-0.01, 0.41, 2.33, 3.52, 5.08, 6.0, 5.96, 6.0, 5.99], [-0.02, 0.42, 2.34, 3.53, 5.09, 6.0, 5.96, 6.0, 5.99], [-0.02, 0.42, 2.34, 3.53, 5.09, 6.0, 5.96, 6.0, 5.99]],
        'p_full': [0.923, 0.939, 0.763, 0.648, 0.817, 0.996, 1.203, 1.109, 1.007]},
    'HD2_DistAmpegScramblerODMono': {'e': [[-0.23, 1.81, 4.4, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [-0.22, 1.76, 4.38, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [0.2, -0.79, 1.52, 3.0, 4.89, 6.0, 5.95, 6.0, 5.99]],
        'p_full': [0.566, 0.586, 0.351, 0.197, 0.423, 0.663, 0.942, 0.973, 0.989]},
    'HD2_DistZeroAmpBassDIMono': {'e': [[-0.52, 3.35, 5.03, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [-0.52, 3.35, 5.03, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [-0.26, 1.95, 4.45, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0]],
        'p_full': [0.447, 0.455, 0.361, 0.299, 0.389, 0.484, 0.598, 0.791, 0.973]},
    'HD2_DistDhyanaDriveMono': {'e': [[-0.29, 2.14, 4.53, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [0.01, 0.11, 1.08, 1.68, 3.28, 4.77, 5.95, 6.0, 5.99], [0.04, -0.12, 0.72, 1.26, 2.51, 3.98, 5.95, 6.0, 5.99]],
        'p_full': [0.685, 0.708, 0.447, 0.277, 0.527, 0.792, 1.101, 1.113, 1.109]},
    'HD2_DistHeirApparentMono': {'e': [[-0.11, 1.07, 3.61, 5.21, 5.7, 6.0, 5.99, 6.0, 6.0], [-0.05, 0.7, 3.05, 4.53, 5.45, 6.0, 5.97, 6.0, 6.0], [0.07, -0.29, 0.38, 0.83, 2.08, 3.65, 5.95, 6.0, 5.99]],
        'p_full': [0.679, 0.704, 0.416, 0.226, 0.504, 0.798, 1.139, 1.081, 1.007]},
    'HD2_DistToneSovereignMono': {'e': [[-0.06, 0.71, 2.93, 4.33, 5.38, 6.0, 5.97, 6.0, 6.0], [-0.04, 0.6, 2.7, 4.01, 5.26, 6.0, 5.96, 6.0, 5.99], [0.07, -0.3, 0.38, 0.83, 2.12, 3.7, 5.95, 6.0, 5.99]],
        'p_full': [0.802, 0.821, 0.601, 0.457, 0.668, 0.892, 1.152, 1.091, 1.018]},
    'HD2_DistAlpacaRougeMono': {'e': [[-0.37, 2.56, 4.7, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [-0.04, 0.66, 2.97, 4.42, 5.41, 6.0, 5.97, 6.0, 6.0], [0.01, 0.3, 2.3, 3.55, 5.09, 6.0, 5.96, 6.0, 5.99]],
        'p_full': [0.574, 0.588, 0.425, 0.318, 0.475, 0.641, 0.835, 0.924, 1.001]},
    'HD2_DistLegendaryDriveMono': {'e': [[-0.05, 0.74, 3.26, 4.85, 5.57, 6.0, 5.98, 6.0, 6.0], [-0.03, 0.33, 1.29, 1.91, 2.91, 4.15, 5.96, 6.0, 5.99], [-0.06, 0.41, 0.74, 0.95, 1.47, 2.27, 3.82, 5.49, 5.99]],
        'p_full': [0.989, 0.98, 1.089, 1.161, 1.056, 0.944, 0.814, 0.85, 0.891]},
    'HD2_DistRamsHeadMono': {'e': [[0.05, -0.09, 1.23, 2.04, 4.15, 5.74, 5.94, 6.0, 5.99], [0.09, -0.45, -0.03, 0.28, 0.89, 2.02, 4.5, 6.0, 5.97], [0.08, -0.45, -0.26, -0.11, 0.27, 0.92, 2.3, 3.89, 5.79]],
        'p_full': [0.631, 0.64, 0.543, 0.479, 0.572, 0.671, 0.788, 0.981, 1.163]},
    'HD2_DistHorizonDriveMono': {'e': [[0.0, 0.32, 2.11, 3.22, 4.98, 6.0, 5.95, 6.0, 5.99], [0.02, -0.06, 0.39, 0.71, 1.5, 2.84, 5.53, 6.0, 5.99], [0.01, -0.02, 0.3, 0.52, 1.18, 2.24, 4.39, 6.0, 5.97]],
        'p_full': [0.727, 0.746, 0.523, 0.377, 0.591, 0.818, 1.082, 1.108, 1.119]},
    'HD2_DistSwedishChainsawMono': {'e': [[0.12, -0.46, 0.94, 1.81, 4.32, 6.0, 5.93, 6.0, 5.99], [0.06, -0.36, -0.44, -0.47, -0.14, 0.56, 2.3, 4.53, 6.0], [0.05, -0.36, -0.72, -0.93, -0.92, -0.8, -0.39, 0.48, 1.84]],
        'p_full': [0.823, 0.839, 0.645, 0.518, 0.704, 0.903, 1.133, 1.106, 1.068]},
    'HD2_DistBallisticFuzzMono': {'e': [[0.0, 0.42, 2.96, 4.57, 5.47, 6.0, 5.97, 6.0, 6.0], [0.09, -0.44, 0.01, 0.32, 0.96, 1.95, 3.88, 5.8, 5.97], [0.07, -0.39, -0.09, 0.12, 0.58, 1.24, 2.43, 3.52, 4.8]],
        'p_full': [0.68, 0.681, 0.668, 0.66, 0.672, 0.684, 0.701, 0.874, 1.043]},
    'HD2_DistPocketFuzzMono': {'e': [[0.02, -0.03, 0.5, 0.82, 2.47, 4.17, 5.94, 6.0, 5.99], [-0.04, 0.2, 0.11, 0.08, 0.27, 1.41, 4.96, 6.0, 5.98], [-0.04, 0.23, 0.12, 0.07, 0.15, 0.89, 3.43, 6.0, 5.95]],
        'p_full': [0.883, 0.899, 0.711, 0.588, 0.768, 0.96, 1.183, 1.141, 1.088]},
    'HD2_DistRatatouilleDistMono': {'e': [[-0.28, 2.06, 4.5, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [0.07, -0.33, 0.35, 0.82, 1.75, 3.21, 5.95, 6.0, 5.99], [0.09, -0.54, -0.63, -0.66, -0.49, -0.13, 0.72, 2.24, 4.72]],
        'p_full': [0.676, 0.697, 0.443, 0.277, 0.521, 0.78, 1.081, 1.072, 1.048]},
    'Line6BronzeMaster': {'e': [[-0.43, 2.89, 4.84, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0], [-0.13, 0.93, 1.87, 2.43, 3.95, 5.25, 5.95, 6.0, 5.99], [-0.17, 1.11, 1.79, 2.19, 3.08, 4.21, 5.96, 6.0, 5.99]],
        'p_full': [0.772, 0.767, 0.83, 0.871, 0.811, 0.746, 0.674, 0.859, 1.044]},
    'KillerZ': {'e': [[-0.04, 0.67, 3.12, 4.66, 5.5, 6.0, 5.98, 6.0, 6.0], [0.01, 0.1, 1.07, 1.68, 2.84, 4.19, 5.95, 6.0, 5.99], [0.01, 0.09, 0.84, 1.32, 1.93, 2.76, 4.19, 5.46, 6.0]],
        'p_full': [0.838, 0.854, 0.675, 0.558, 0.73, 0.912, 1.124, 1.127, 1.119]},
    'HD2_DistVitalDistMono': {'e': [[0.33, -1.37, 1.85, 3.96, 5.24, 6.0, 5.96, 6.0, 5.99], [0.48, -2.59, -1.08, -0.01, 1.47, 3.31, 5.94, 6.0, 5.99], [0.06, -0.24, 0.38, 0.82, 0.94, 1.73, 4.24, 6.0, 5.97]],
        'p_full': [0.584, 0.609, 0.324, 0.137, 0.411, 0.701, 1.04, 1.053, 1.048]},
    'HD2_DistPillarsMono': {'e': [[-0.06, 0.73, 2.97, 4.38, 5.4, 6.0, 5.97, 6.0, 6.0], [0.06, -0.11, 1.45, 2.41, 4.68, 6.0, 5.94, 6.0, 5.99], [0.08, -0.37, 0.06, 0.38, 1.39, 2.97, 5.95, 6.0, 5.99]],
        'p_full': [0.765, 0.789, 0.51, 0.327, 0.595, 0.879, 1.209, 1.131, 1.037]},
    'HD2_DistDarkDoveFuzzMono': {'e': [[0.01, 0.27, 2.13, 3.28, 5.0, 6.0, 5.95, 6.0, 5.99], [0.05, -0.14, 0.82, 1.46, 2.54, 3.91, 5.95, 6.0, 5.99], [0.02, -0.04, 0.59, 1.0, 1.71, 2.78, 4.79, 6.0, 5.98]],
        'p_full': [0.64, 0.652, 0.511, 0.418, 0.554, 0.697, 0.866, 1.02, 1.162]},
    'HD2_DistPrizeDriveMono': {'e': [[-0.13, 1.22, 4.01, 5.77, 5.91, 6.0, 6.0, 6.0, 6.0], [0.06, -0.13, 1.23, 2.07, 4.23, 5.82, 5.94, 6.0, 5.99], [0.01, 0.1, 1.0, 1.57, 2.67, 4.01, 5.95, 6.0, 5.99]],
        'p_full': [0.1, 0.1, 0.109, 0.157, 0.476, 0.595, 0.208, 0.1, 0.1]},
    'HD2_DistXenomorphFuzzMono': {'e': [[-0.01, 0.19, 1.1, 1.67, 2.37, 3.14, 4.07, 4.98, 6.0], [0.01, -0.03, 0.18, 0.33, 0.75, 1.52, 3.26, 5.63, 5.97], [0.0, 0.03, 0.06, 0.08, 0.17, 0.4, 0.98, 2.19, 6.0]],
        'p_full': [0.832, 0.828, 0.872, 0.901, 0.858, 0.813, 0.762, 0.862, 0.962]},
    'HD2_DistMegaphoneMono': {'e': [[-0.08, 0.57, 1.18, 1.56, 1.99, 2.63, 3.91, 6.0, 5.96], [-0.03, 0.36, 1.51, 2.25, 3.03, 3.99, 5.39, 6.0, 5.99], [-0.01, 0.27, 1.67, 2.55, 3.73, 4.89, 5.96, 6.0, 5.99]],
        'p_full': [0.888, 0.893, 0.83, 0.789, 0.85, 0.913, 0.988, 0.996, 1.0]},
    'HD2_DistBitcrusherMono': {'e': [[-0.24, 1.84, 4.28, 5.8, 5.92, 6.0, 6.0, 6.0, 6.0], [0.03, 0.08, 1.64, 2.59, 4.75, 6.0, 5.94, 6.0, 5.99], [0.12, -0.68, -0.51, -0.37, 0.11, 1.0, 2.99, 5.56, 5.97]],
        'p_full': [0.759, 0.75, 0.859, 0.931, 0.826, 0.713, 0.586, 0.784, 0.984],
        'bits': {'knob': 'BitDepth', 'e': [[-3.93, -3.93, -3.82, -3.58, -3.34, -1.68, -0.02, -0.01, 0.0], [11.96, 11.96, 12.07, 10.98, 9.88, 6.33, 2.78, 1.39, 0.0], [15.77, 15.77, 15.88, 13.08, 10.29, 6.57, 2.84, 1.42, 0.0]]}},
}
# Minotaur (2026-11-29, mino3, b: gains 0, 1/2, 1 x 100..1000 Hz): at gain 0 its clean paths carry the bass, E under
# 0.7 dB; gain 1/2 capped from 200 Hz. The silent take at gain 0 / 300 Hz (-186.6 dBFS between audible neighbours) is
# log-f interpolated, not capped. p_xover from its own Xover takes at gain 1/2 (c: 100..500 Hz, its dry the low-passed
# input at Mix 0), log-f between them, p(100) below and p(500) above
MIX_FREQ['HD2_DistMinotaurMono'] = {
    'e': [[-0.11, 0.62, 0.57, 0.53, 0.49, 0.44, 0.38, 0.38, 0.38], [-0.73, 4.5, 5.5, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0],
          [-0.07, 0.49, 1.08, 1.45, 2.61, 4.0, 5.95, 6.0, 5.99]],
    'p_full': [1.589, 1.607, 1.399, 1.264, 1.463, 1.674, 1.92, 1.952, 1.971],
    'p_xover': [2.0, 1.898, 1.8, 1.924, 1.96, 1.96, 1.96, 1.96, 1.96]}
# -- MIX_SONE_FREQ (from the stage D, C and M3 loudness takes, sone/konst_sone.py)
# Loudness by ear with Freq and at Mix 50 % (2026-11-30, mino4 / bal2 images, gain 1/2 unless noted): de, added
# to E on the gain points 0, 1/2, 1 (u grid; Teemah!: t grid, as three more pairs): -k (c(g, Freq) - c(g, Off)),
# E + de within MIX_FREQ_CAP (gains 0, 1/2, 1 x 100..1000 Hz); dlaw, dp_full, dp_xover: the exponents' change that
# brings the 50 % sum to (1 - k) of its c, the sum of wet and dry taken as 10/a lg(10^(a Lw/10) + 10^(a Ld/10)) with
# a from the measured 50 % take (LUFS's power sum puts too little of the sum's loudness on the drive). Off: gains
# 0, 1/2, 1 on MIX_LAWS; Full: 100..1000 Hz; Xover: 100..500 Hz, its dry the low-passed input. Computed for
# k = 0.6667; HX_MIX_SONE scales them by k / 0.6667, 0 leaves them out
MIX_SONE_FREQ = {
    'HD2_DM4BuzzSaw': {'de': [[-0.06, 0.29, -0.17, -0.44, -1.1, -1.21, 0.06, 0, 0.01], [-0.01, 0.1, 0.2, 0.28, -0.45, -0.73, 0.07, 0, 0.01], [-0.02, 0.13, 0.29, 0.39, 0.2, -0.09, -0.56, 0, 0]],
        'dlaw': [0.315, 0.332, 0.348, 0.365, 0.381, 0.408, 0.435, 0.462, 0.489],
        'dp_full': [-0.43, -0.472, 0.017, 0.334, 0.426, 0.517, 0.593, 0.538, 0.479],
        'dp_xover': [-0.112, -0.148, -0.077, 0.106, 0.28, 0.279, 0.279, 0.279, 0.279]},
    'HD2_DM4ClassicDistortion': {'de': [[-0.89, 5.01, 3.53, 2.44, 0.9, 0, 0.04, -0.01, 0.01], [-0.02, 0.09, 0, -0.07, -0.38, -0.85, -1.66, -0.18, 0], [0.04, -0.24, -0.27, -0.29, -0.41, -0.59, -0.92, -1.33, -0.48]],
        'dlaw': [-0.624, -0.41, -0.196, 0.018, 0.232, 0.201, 0.171, 0.14, 0.109],
        'dp_full': [-0.153, -0.18, 0.127, 0.326, 0.383, 0.441, 0.492, 0.542, 0.587],
        'dp_xover': [-0.26, -0.233, -0.024, 0.104, 0.258, 0.256, 0.256, 0.256, 0.256]},
    'HD2_DM4ColorDrive': {'de': [[0.05, -0.38, -0.94, -1.32, -0.39, 0, -0.01, 0, 0], [0.05, -0.41, -0.98, -1.35, -0.42, 0, -0.02, 0, 0], [-0.01, 0.02, -0.1, -0.18, -0.53, -0.91, -1.31, 0, -0.01]],
        'dlaw': [0.002, 0.003, 0.004, 0.006, 0.007, 0.097, 0.188, 0.278, 0.368],
        'dp_full': [-0.046, -0.065, 0.152, 0.289, 0.258, 0.159, -0.119, -0.19, -0.256],
        'dp_xover': [-0.194, -0.19, -0.023, -0.112, -0.247, -0.235, -0.238, -0.237, -0.238]},
    'HD2_DM4FacialFuzz': {'de': [[0.07, -0.47, -0.79, -1, -0.31, 0, -0.01, 0, 0], [0.09, -0.58, -0.75, -0.87, -0.06, 0, 0.02, 0, 0.01], [0.05, -0.38, -0.89, -1.22, -1.35, -1.68, -2.56, -2.91, -0.38]],
        'dlaw': [-0.153, -0.158, -0.163, -0.169, -0.174, -0.142, -0.109, -0.077, -0.045],
        'dp_full': [0.537, 0.544, 0.471, 0.426, 0.215, -0.011, -0.276, -0.39, -0.489],
        'dp_xover': [-0.169, -0.167, -0.055, -0.308, -0.589, -0.573, -0.577, -0.576, -0.576]},
    'HD2_DM4FuzzPi': {'de': [[0.05, -0.37, -0.76, -1.02, -0.37, 0, -0.02, 0, 0], [0.08, -0.51, -0.82, -0.99, -1.2, -1.03, 0.06, 0, 0.01], [0.05, -0.34, -0.63, -0.81, -1.06, -1.36, -1.78, -1.6, -0.98]],
        'dlaw': [-0.077, -0.037, 0.002, 0.042, 0.082, 0.124, 0.166, 0.208, 0.25],
        'dp_full': [0.375, 0.374, 0.389, 0.403, 0.284, 0.22, 0.291, 0.143, 0.003],
        'dp_xover': [-0.33, -0.268, 0.049, 0.14, 0.244, 0.244, 0.244, 0.244, 0.244]},
    'HD2_DM4HeavyDistortion': {'de': [[0.08, -0.56, -1.03, -1.33, -0.48, 0, -0.02, 0, 0], [0.07, -0.6, -1.54, -2.11, -2.55, -2.59, -1.51, 0, -0.01], [0.07, -0.54, -1.41, -1.95, -2.61, -3.14, -3.32, -2.48, -0.97]],
        'dlaw': [-0.12, -0.067, -0.014, 0.039, 0.093, 0.1, 0.108, 0.116, 0.123],
        'dp_full': [0.328, 0.326, 0.35, 0.371, 0.319, 0.332, 0.502, 0.418, 0.336],
        'dp_xover': [-0.317, -0.281, -0.023, 0.142, 0.316, 0.313, 0.314, 0.314, 0.314]},
    'HD2_DM4JetFuzz': {'de': [[0.04, -0.29, -0.62, -0.82, -0.68, -0.44, 0.04, 0, 0.01], [0.05, -0.37, -0.89, -1.22, -1.35, -1.55, -1.89, -1.09, 0.02], [0.05, -0.36, -0.82, -1.1, -1.27, -1.48, -1.79, -2.1, -1.72]],
        'dlaw': [0.052, 0.061, 0.071, 0.08, 0.09, 0.092, 0.094, 0.096, 0.098],
        'dp_full': [0.245, 0.241, 0.293, 0.333, 0.204, 0.182, 0.429, 0.336, 0.249],
        'dp_xover': [-0.337, -0.319, -0.073, 0.064, 0.162, 0.165, 0.164, 0.165, 0.165]},
    'HD2_DM4JumboFuzz': {'de': [[-0.07, 0.35, 0.03, -0.21, 0.2, 0, 0.03, 0, 0.01], [0.04, -0.17, 0.22, 0.47, 0.54, 0.48, 0.07, 0, 0.01], [0.05, -0.25, -0.05, 0.09, 0.09, -0.03, -0.52, -0.35, 0.05]],
        'dlaw': [0.135, 0.161, 0.187, 0.214, 0.24, 0.282, 0.325, 0.367, 0.41],
        'dp_full': [-0.132, -0.153, 0.087, 0.239, 0.254, 0.175, -0.148, -0.242, -0.33],
        'dp_xover': [-0.127, -0.161, -0.053, -0.12, -0.282, -0.266, -0.271, -0.27, -0.27]},
    'HD2_DM4Line6Distortion': {'de': [[0.05, -0.42, -1.21, -1.72, -0.88, -0.22, -0.02, 0, 0], [0.01, -0.17, -0.68, -0.99, -1.82, -2.43, -2.46, -1.45, -0.31], [0.03, -0.23, -0.65, -0.92, -1.53, -2.28, -3.37, -3.32, -2.58]],
        'dlaw': [0.266, 0.298, 0.33, 0.363, 0.395, 0.375, 0.355, 0.335, 0.314],
        'dp_full': [0.173, 0.16, 0.314, 0.417, 0.347, 0.323, 0.414, 0.597, 0.779],
        'dp_xover': [-0.181, -0.209, -0.1, 0.072, 0.213, 0.215, 0.214, 0.214, 0.214]},
    'HD2_DM4Line6Drive': {'de': [[0.03, -0.23, -0.7, -1.01, -0.24, 0, 0, 0, 0], [0.04, -0.29, -0.71, -0.99, -0.16, 0, 0.01, 0, 0], [0.03, -0.19, -0.45, -0.61, -1.17, -1.86, -2.88, -2.57, -1.15]],
        'dlaw': [0.15, 0.162, 0.174, 0.186, 0.198, 0.225, 0.253, 0.28, 0.308],
        'dp_full': [-0.073, -0.088, 0.084, 0.191, 0.155, 0.039, -0.281, -0.345, -0.403],
        'dp_xover': [-0.145, -0.216, -0.175, -0.25, -0.464, -0.444, -0.45, -0.448, -0.449]},
    'HD2_DM4OctaveFuzz': {'de': [[0.08, -0.53, -0.93, -1.18, -0.51, -0.02, 0.02, 0, 0.01], [0.12, -0.85, -1.53, -1.95, -1.99, -2.1, -2.43, -3.13, -1.26], [0.06, -0.45, -0.98, -1.31, -1.25, -1.22, -1.23, -1.68, -2.88]],
        'dlaw': [0.062, 0.12, 0.178, 0.236, 0.294, 0.308, 0.322, 0.336, 0.35],
        'dp_full': [0.568, 0.57, 0.55, 0.538, 0.566, 0.585, 0.587, 0.597, 0.605],
        'dp_xover': [-0.156, -0.145, -0.014, -0.016, 0.013, 0.015, 0.014, 0.014, 0.014]},
    'HD2_DM4Overdrive': {'de': [[0.1, -0.65, -0.98, -1.19, -0.43, 0, -0.02, 0, 0], [0.08, -0.5, -0.62, -0.66, -0.88, -0.8, 0.06, 0, 0.01], [0, 0.02, -0.04, -0.08, -0.35, -0.79, -1.66, -0.98, 0.03]],
        'dlaw': [-0.112, -0.112, -0.112, -0.112, -0.112, -0.019, 0.075, 0.168, 0.262],
        'dp_full': [0.343, 0.342, 0.355, 0.362, 0.274, 0.16, -0.018, -0.136, -0.244],
        'dp_xover': [-0.19, -0.186, 0.041, 0.024, -0.088, -0.074, -0.078, -0.077, -0.077]},
    'HD2_DM4Screamer': {'de': [[0.03, -0.25, -0.74, -1.05, -0.73, -0.39, 0.02, 0, 0.01], [0, -0.02, -0.31, -0.46, -1.13, -1.23, 0.07, 0, 0.01], [-0.01, 0.04, -0.04, -0.09, -0.51, -0.95, -1.38, 0, -0.01]],
        'dlaw': [0.048, 0.051, 0.055, 0.059, 0.063, 0.075, 0.087, 0.098, 0.11],
        'dp_full': [-0.114, -0.14, 0.15, 0.335, 0.386, 0.402, 0.319, 0.216, 0.115],
        'dp_xover': [-0.171, -0.171, 0.027, 0.138, 0.202, 0.207, 0.206, 0.206, 0.206]},
    'HD2_DM4SubOctFuzz': {'de': [[0.1, -0.61, -0.66, -0.69, -0.25, 0, -0.01, 0, 0], [0.07, -0.45, -0.76, -0.95, -0.48, -0.1, 0.03, 0, 0.01], [0.08, -0.57, -1.21, -1.61, -1.87, -2.16, -2.42, -0.82, 0.01]],
        'dlaw': [-0.132, -0.118, -0.104, -0.09, -0.076, -0.062, -0.048, -0.034, -0.02],
        'dp_full': [0.52, 0.526, 0.45, 0.4, 0.292, 0.119, -0.216, -0.351, -0.472],
        'dp_xover': [-0.247, -0.239, -0.027, -0.222, -0.518, -0.497, -0.503, -0.501, -0.502]},
    'HD2_DM4TubeDrive': {'de': [[0.03, -0.26, -0.73, -1.05, -0.35, 0, 0.01, 0, 0], [0, -0.1, -0.56, -0.84, -0.71, -0.47, 0.04, 0, 0.01], [0.01, -0.08, -0.21, -0.29, -0.65, -1.15, -1.9, -0.04, -0.01]],
        'dlaw': [0.018, 0.009, 0.001, -0.008, -0.017, 0.01, 0.038, 0.065, 0.092],
        'dp_full': [-0.121, -0.141, 0.087, 0.231, 0.244, 0.189, -0.044, -0.134, -0.222],
        'dp_xover': [-0.161, -0.17, 0.003, -0.006, -0.088, -0.076, -0.08, -0.079, -0.079]},
    'HD2_DistAlpacaRougeMono': {'de': [[0.16, -0.95, -0.94, -0.92, -0.34, 0, -0.02, 0, 0], [0.15, -0.99, -1.6, -1.96, -1.41, -0.79, 0.01, 0, 0], [0.16, -1.04, -1.61, -1.94, -1.92, -1.48, 0.03, 0, 0.01]],
        'dlaw': [-0.117, -0.119, -0.122, -0.125, -0.128, -0.129, -0.13, -0.131, -0.132],
        'dp_full': [0.444, 0.451, 0.372, 0.322, 0.211, 0.109, 0.029, -0.119, -0.257],
        'dp_xover': [-0.216, -0.222, -0.04, -0.05, -0.133, -0.121, -0.124, -0.123, -0.123]},
    'HD2_DistAmpegScramblerODMono': {'de': [[0.11, -0.71, -0.98, -1.15, -0.42, 0, -0.02, 0, 0], [0.12, -0.73, -1.02, -1.19, -0.44, 0, -0.02, 0, 0], [0.03, -0.21, -0.53, -0.74, -0.37, -0.08, 0.04, 0, 0.01]],
        'dlaw': [-0.122, -0.14, -0.158, -0.175, -0.193, -0.18, -0.166, -0.152, -0.139],
        'dp_full': [0.272, 0.268, 0.32, 0.357, 0.124, -0.088, -0.242, -0.313, -0.369],
        'dp_xover': [-0.216, -0.165, -0.088, -0.357, -0.476, -0.476, -0.476, -0.476, -0.476]},
    'HD2_DistArbitratorFuzzMono': {'de': [[0.11, -0.7, -1.01, -1.19, -1.58, -2.23, -3.43, -1.76, 0.01], [0.12, -0.77, -1.1, -1.3, -1.67, -2.23, -3.25, -3.25, -1.59], [0.14, -0.87, -1.27, -1.5, -1.78, -2.15, -2.76, -3.29, -3.63]],
        'dlaw': [-0.008, -0.009, -0.01, -0.011, -0.011, -0.011, -0.011, -0.011, -0.011],
        'dp_full': [0.45, 0.456, 0.392, 0.356, 0.228, 0.179, 0.333, 0.519, 0.703],
        'dp_xover': [-0.169, -0.194, -0.083, 0.07, 0.198, 0.2, 0.199, 0.199, 0.199]},
    'HD2_DistBallisticFuzzMono': {'de': [[0.2, -1.28, -1.91, -2.31, -0.98, -0.03, -0.01, 0, -0.01], [0.04, -0.38, -1.21, -1.74, -2.01, -2.43, -3.22, -3.44, -1.54], [0.05, -0.41, -1.27, -1.81, -2.12, -2.52, -3.16, -3.33, -2.82]],
        'dlaw': [-0.087, -0.067, -0.047, -0.027, -0.007, -0.007, -0.006, -0.005, -0.004],
        'dp_full': [0.56, 0.568, 0.473, 0.412, 0.364, 0.36, 0.476, 0.607, 0.736],
        'dp_xover': [-0.22, -0.189, 0.008, 0.099, 0.233, 0.23, 0.231, 0.231, 0.231]},
    'HD2_DistBitcrusherMono': {'de': [[0.11, -0.83, -1.98, -2.71, -2.3, -2.08, -2.33, -2.43, -1.87], [0.14, -0.9, -1.22, -1.37, -1.81, -1.64, 0.06, 0, 0.01], [0.1, -0.68, -1.15, -1.44, -1.69, -2.13, -3.04, -3.72, -2.16]],
        'dlaw': [-0.144, -0.137, -0.13, -0.124, -0.117, -0.113, -0.11, -0.106, -0.102],
        'dp_full': [0.516, 0.527, 0.399, 0.316, 0.368, 0.459, 0.642, 0.458, 0.273],
        'dp_xover': [-0.111, -0.13, -0.014, 0.09, 0.172, 0.175, 0.174, 0.174, 0.174]},
    'HD2_DistClawthornDriveMono': {'de': [[0.02, -0.17, -0.39, -0.53, -0.81, -1.19, -1.83, -1.21, 0.03], [-0.01, -0.03, -0.44, -0.7, -1.15, -1.71, -2.45, -0.67, 0.0], [0.03, -0.25, -0.54, -0.73, -1.03, -1.58, -2.73, -1.66, 0.02]],
        'dlaw': [0.148, 0.107, 0.067, 0.026, -0.015, -0.026, -0.038, -0.049, -0.062],
        'dp_full': [0.679, 0.68, 0.524, 0.465, 0.473, 0.519, 0.431, 0.691, 0.912],
        'dp_xover': [-0.337, -0.315, -0.108, -0.017, 0.079, 0.08, 0.08, 0.08, 0.08]},
    'HD2_DistCompulsiveDriveMono': {'de': [[0.11, -0.79, -1.47, -1.9, -0.94, -0.21, -0.03, 0, 0], [0.02, -0.17, -0.56, -0.79, -1.27, -1.51, -1.05, 0, -0.01], [0.02, -0.2, -0.58, -0.82, -1.25, -1.63, -1.76, -0.13, -0.01]],
        'dlaw': [-0.085, -0.048, -0.01, 0.027, 0.065, 0.067, 0.069, 0.07, 0.072],
        'dp_full': [0.129, 0.118, 0.248, 0.334, 0.323, 0.344, 0.439, 0.448, 0.455],
        'dp_xover': [-0.305, -0.277, -0.029, 0.146, 0.321, 0.32, 0.32, 0.32, 0.32]},
    'HD2_DistDarkDoveFuzzMono': {'de': [[0.08, -0.46, -0.45, -0.45, 0.13, 0, 0.04, 0, 0.01], [0.14, -0.95, -1.68, -2.12, -2.31, -2.44, -2.3, -0.55, 0], [0.1, -0.71, -1.3, -1.66, -1.95, -2.42, -3.31, -2.99, -1.01]],
        'dlaw': [-0.062, -0.057, -0.052, -0.047, -0.042, -0.031, -0.02, -0.009, 0.002],
        'dp_full': [0.458, 0.464, 0.398, 0.36, 0.284, 0.277, 0.439, 0.348, 0.261],
        'dp_xover': [-0.314, -0.259, 0.032, 0.149, 0.286, 0.284, 0.285, 0.285, 0.285]},
    'HD2_DistDeezOneModMono': {'de': [[0.02, -0.13, -0.38, -0.52, -0.84, -0.83, 0.0, 0.0, 0.0], [-0.01, 0.01, -0.24, -0.38, -0.88, -0.97, 0.01, 0.0, 0.0], [0.0, 0.0, -0.14, -0.24, -0.44, -0.68, -0.98, -0.93, -0.88]],
        'dlaw': [0.156, 0.164, 0.173, 0.181, 0.189, 0.254, 0.317, 0.382, 0.445],
        'dp_full': [0.629, 0.64, 0.52, 0.447, 0.395, 0.478, 0.908, 0.858, 0.651],
        'dp_xover': [-0.402, -0.53, -0.114, -0.118, -0.141, -0.136, -0.138, -0.137, -0.137]},
    'HD2_DistDeezOneVintageMono': {'de': [[0.02, -0.2, -0.62, -0.86, -1.26, -1.19, 0.06, 0, 0.01], [0.03, -0.25, -0.67, -0.91, -1.44, -1.59, -0.75, 0, 0], [0.02, -0.18, -0.56, -0.8, -1.22, -1.75, -2.56, -2.77, -2.37]],
        'dlaw': [-0.064, -0.042, -0.02, 0.003, 0.025, 0.062, 0.098, 0.135, 0.172],
        'dp_full': [0.33, 0.325, 0.374, 0.407, 0.329, 0.308, 0.428, 0.427, 0.428],
        'dp_xover': [-0.231, -0.224, -0.006, 0.188, 0.348, 0.349, 0.349, 0.349, 0.349]},
    'HD2_DistDerangedMasterMono': {'de': [[-0.92, 5.16, 3.61, 2.47, 0.92, 0, 0.04, -0.01, 0.01], [0.03, -0.26, -0.81, -1.13, -1.31, -1.12, 0.04, 0, 0.01], [0.03, -0.26, -0.81, -1.14, -1.31, -1.11, 0.04, 0, 0.01]],
        'dlaw': [-0.436, -0.25, -0.064, 0.122, 0.308, 0.308, 0.308, 0.308, 0.307],
        'dp_full': [-0.279, -0.315, 0.084, 0.341, 0.425, 0.492, 0.503, 0.446, 0.386],
        'dp_xover': [-0.127, -0.143, -0.01, 0.147, 0.279, 0.28, 0.28, 0.28, 0.28]},
    'HD2_DistDhyanaDriveMono': {'de': [[0.14, -0.84, -0.98, -1.07, -0.39, 0, -0.02, 0, 0], [0.03, -0.2, -0.24, -0.24, -0.52, -0.55, 0.05, 0, 0.01], [0.04, -0.25, -0.31, -0.34, -0.56, -0.63, -0.31, 0, 0.01]],
        'dlaw': [-0.142, -0.132, -0.122, -0.112, -0.102, -0.099, -0.095, -0.092, -0.088],
        'dp_full': [0.208, 0.199, 0.3, 0.366, 0.292, 0.235, 0.21, 0.046, -0.112],
        'dp_xover': [-0.223, -0.209, 0.02, 0.115, 0.166, 0.172, 0.17, 0.17, 0.17]},
    'HD2_DistHedgehogD9Mono': {'de': [[0.11, -0.68, -0.94, -1.07, -1, -0.73, 0.03, 0, 0.01], [-0.01, -0.03, -0.35, -0.55, -1.06, -1.34, -1, 0, 0], [0, -0.06, -0.31, -0.46, -1.01, -1.51, -1.82, -0.2, 0]],
        'dlaw': [0.152, 0.146, 0.141, 0.135, 0.129, 0.129, 0.129, 0.129, 0.129],
        'dp_full': [0.027, 0.011, 0.198, 0.32, 0.31, 0.318, 0.364, 0.341, 0.318],
        'dp_xover': [-0.398, -0.336, -0.029, 0.092, 0.241, 0.239, 0.24, 0.239, 0.24]},
    'HD2_DistHeirApparentMono': {'de': [[0.06, -0.43, -0.99, -1.37, -0.45, 0, -0.01, 0, 0], [0.05, -0.36, -0.91, -1.26, -0.65, -0.17, 0.01, 0, 0], [-0.01, 0.05, -0.09, -0.18, -0.66, -1.04, -1.08, 0, -0.01]],
        'dlaw': [-0.205, -0.193, -0.18, -0.168, -0.155, -0.073, 0.01, 0.093, 0.175],
        'dp_full': [-0.015, -0.033, 0.18, 0.318, 0.297, 0.216, -0.028, -0.11, -0.186],
        'dp_xover': [-0.14, -0.139, 0.043, -0.001, -0.109, -0.097, -0.101, -0.099, -0.1]},
    'HD2_DistHorizonDriveMono': {'de': [[0.01, -0.15, -0.55, -0.79, -0.8, -0.62, 0.04, 0, 0.01], [0, -0.01, -0.11, -0.18, -0.56, -1.12, -2.09, -1.04, 0.01], [0, 0, -0.07, -0.11, -0.47, -0.95, -1.74, -1.6, -0.08]],
        'dlaw': [-0.157, -0.098, -0.039, 0.021, 0.08, 0.087, 0.094, 0.101, 0.108],
        'dp_full': [0.145, 0.132, 0.278, 0.374, 0.342, 0.341, 0.42, 0.517, 0.612],
        'dp_xover': [-0.259, -0.228, -0.027, 0.076, 0.219, 0.217, 0.217, 0.217, 0.217]},
    'HD2_DistIndustrialFuzzMono': {'de': [[-0.02, 0.1, -0.07, -0.19, -0.53, -1, -1.86, -2.76, -1.96], [-0.03, 0.14, -0.09, -0.24, -0.53, -0.98, -1.85, -2.82, -2.61], [0, -0.09, -0.69, -1.09, -1.21, -1.53, -2.41, -3.35, -3.73]],
        'dlaw': [0.374, 0.35, 0.325, 0.3, 0.276, 0.216, 0.156, 0.096, 0.036],
        'dp_full': [0.077, 0.065, 0.203, 0.294, 0.272, 0.274, 0.342, 0.473, 0.6],
        'dp_xover': [-0.234, -0.205, -0.02, 0.071, 0.208, 0.205, 0.206, 0.205, 0.206]},
    'HD2_DistKWBMono': {'de': [[0.13, -0.82, -1.06, -1.21, -0.44, 0, -0.02, 0, 0], [0.15, -0.96, -1.27, -1.47, -0.54, 0, -0.03, 0, 0], [-0.02, 0.08, -0.14, -0.28, -0.74, -1.21, -1.63, -0.32, 0]],
        'dlaw': [-0.234, -0.228, -0.221, -0.214, -0.207, -0.112, -0.017, 0.078, 0.173],
        'dp_full': [0.398, 0.395, 0.426, 0.444, 0.272, 0.102, -0.06, -0.164, -0.257],
        'dp_xover': [-0.121, -0.109, -0.01, -0.157, -0.269, -0.263, -0.264, -0.264, -0.264]},
    'HD2_DistLegendaryDriveMono': {'de': [[0.04, -0.35, -0.98, -1.4, -0.73, -0.21, 0, 0, 0], [0.04, -0.3, -0.8, -1.1, -1.63, -2.07, -2.26, -0.89, 0.01], [0.07, -0.43, -0.65, -0.77, -1.18, -1.67, -2.44, -3.08, -2.89]],
        'dlaw': [-0.343, -0.23, -0.116, -0.003, 0.11, 0.115, 0.119, 0.123, 0.127],
        'dp_full': [0.114, 0.114, 0.108, 0.104, 0.188, 0.299, 0.477, 0.578, 0.67],
        'dp_xover': [-0.116, -0.219, -0.465, -0.379, -0.202, -0.208, -0.206, -0.207, -0.206]},
    'HD2_DistMegaphoneMono': {'de': [[0.03, -0.17, -0.12, -0.08, 0.02, 0.18, 0.45, 0, 0.04], [0.04, -0.28, -0.46, -0.57, -0.58, -0.53, -0.26, 0, 0], [0.04, -0.27, -0.52, -0.67, -0.83, -0.81, -0.3, 0, 0.01]],
        'dlaw': [0.137, 0.113, 0.088, 0.064, 0.039, 0.042, 0.044, 0.047, 0.049],
        'dp_full': [0.494, 0.491, 0.537, 0.568, 0.622, 0.7, 0.823, 0.662, 0.5],
        'dp_xover': [-0.02, 0.003, 0.21, 0.349, 0.505, 0.503, 0.503, 0.503, 0.503]},
    'HD2_DistMinotaurMono': {'de': [[0.01, -0.07, -0.01, 0.03, 0.03, 0.04, 0.1, 0.17, 0.24], [0.27, -1.65, -1.93, -2.05, -1.86, -1.54, -0.87, -0.17, -0.01], [0.03, -0.21, -0.35, -0.43, -0.88, -1.28, -1.48, -0.19, 0]],
        'dlaw': [-0.133, -0.156, -0.179, -0.202, -0.225, -0.172, -0.12, -0.067, -0.015],
        'dp_full': [-0.233, -0.233, -0.235, -0.237, -0.235, -0.232, -0.229, -0.277, -0.324],
        'dp_xover': [-0.993, -0.789, -0.371, -0.387, -0.315, -0.319, -0.318, -0.319, -0.318]},
    'HD2_DistPillarsMono': {'de': [[0.04, -0.31, -0.84, -1.18, -0.75, -0.34, 0.01, 0, 0], [0.01, -0.07, -0.26, -0.37, -0.7, -0.71, 0.06, 0, 0.01], [-0.01, 0.05, 0.04, 0.03, -0.2, -0.51, -0.98, 0, 0]],
        'dlaw': [0.032, 0.042, 0.051, 0.061, 0.071, 0.078, 0.085, 0.093, 0.1],
        'dp_full': [0.004, -0.019, 0.247, 0.417, 0.436, 0.403, 0.226, 0.146, 0.07],
        'dp_xover': [-0.082, 0.074, 0.51, 0.293, 0.186, 0.187, 0.187, 0.187, 0.187]},
    'HD2_DistPocketFuzzMono': {'de': [[-0.02, 0.12, 0, 0.01, 0, 0, 0, 0, 0], [0.03, -0.15, 0.01, 0.11, 0.2, 0.09, -0.53, 0, 0.01], [0.02, -0.09, 0.01, 0.08, 0.15, 0.07, -0.41, -0.72, 0.05]],
        'dlaw': [0, 0.085, 0.169, 0.254, 0.339, 0.332, 0.324, 0.317, 0.31],
        'dp_full': [0.07, 0.054, 0.241, 0.363, 0.352, 0.363, 0.427, 0.363, 0.301],
        'dp_xover': [-0.106, -0.143, -0.1, 0.034, 0.171, 0.171, 0.171, 0.171, 0.171]},
    'HD2_DistPrizeDriveMono': {'de': [[0.01, -0.2, -0.98, -1.5, -0.55, 0.0, -0.03, 0.0, 0.0], [-0.01, 0.01, -0.36, -0.57, -1.36, -1.5, 0.01, 0.0, 0.0], [0.01, -0.11, -0.47, -0.7, -1.24, -1.77, -2.21, -0.85, 0.01]],
        'dlaw': [0.085, 0.123, 0.159, 0.196, 0.233, 0.237, 0.24, 0.244, 0.25],
        'dp_full': [0.463, 0.462, 0.459, 0.41, 0.393, 0.504, 0.933, 0.82, 0.59],
        'dp_xover': [-0.402, -0.565, -0.207, -0.219, -0.258, -0.25, -0.253, -0.253, -0.253]},
    'HD2_DistRamsHeadMono': {'de': [[0.07, -0.42, -0.39, -0.35, -0.46, -0.4, 0.06, 0, 0.01], [0.13, -0.96, -2, -2.64, -2.89, -3.3, -4.14, -3.79, -1.54], [0.11, -0.77, -1.65, -2.2, -2.54, -3.03, -3.89, -4.36, -4.3]],
        'dlaw': [-0.021, -0.03, -0.039, -0.047, -0.056, -0.047, -0.037, -0.028, -0.019],
        'dp_full': [0.493, 0.497, 0.452, 0.427, 0.349, 0.328, 0.457, 0.55, 0.643],
        'dp_xover': [-0.318, -0.248, 0.019, 0.077, 0.217, 0.212, 0.213, 0.213, 0.213]},
    'HD2_DistRatatouilleDistMono': {'de': [[0.13, -0.78, -1.04, -1.21, -0.44, 0, -0.02, 0, 0], [0.05, -0.36, -0.68, -0.87, -1.29, -1.83, -2.67, -1.38, -0.02], [0.07, -0.47, -0.81, -1.01, -1.22, -1.48, -1.86, -2.24, -2.42]],
        'dlaw': [-0.309, -0.227, -0.146, -0.064, 0.018, -0.001, -0.019, -0.038, -0.056],
        'dp_full': [0.335, 0.331, 0.392, 0.435, 0.365, 0.349, 0.477, 0.668, 0.857],
        'dp_xover': [-0.142, -0.13, 0.038, 0.165, 0.314, 0.312, 0.312, 0.312, 0.312]},
    'HD2_DistScream808Mono': {'de': [[0.03, -0.28, -0.73, -1.03, -0.64, -0.28, 0.03, 0, 0.01], [0, -0.05, -0.33, -0.48, -0.95, -0.99, 0.06, 0, 0.01], [-0.01, 0.03, -0.06, -0.12, -0.52, -0.93, -1.28, 0, -0.01]],
        'dlaw': [-0.115, -0.105, -0.094, -0.083, -0.072, -0.058, -0.043, -0.029, -0.014],
        'dp_full': [0.06, 0.042, 0.246, 0.376, 0.384, 0.347, 0.186, 0.07, -0.041],
        'dp_xover': [-0.132, -0.138, 0.052, 0.106, 0.091, 0.101, 0.098, 0.099, 0.098]},
    'HD2_DistStuporODMono': {'de': [[0.01, -0.13, -0.66, -1, -0.9, -0.63, 0.03, 0, 0.01], [-0.03, 0.12, -0.19, -0.38, -0.98, -1.31, -0.9, 0, 0], [-0.02, 0.1, -0.12, -0.26, -0.8, -1.26, -1.45, -0.02, -0.01]],
        'dlaw': [-0.132, -0.113, -0.094, -0.075, -0.056, -0.046, -0.036, -0.025, -0.015],
        'dp_full': [0.28, 0.289, 0.17, 0.091, 0.231, 0.382, 0.563, 0.489, 0.408],
        'dp_xover': [-0.093, -0.132, -0.132, -0.043, 0.077, 0.076, 0.076, 0.076, 0.076]},
    'HD2_DistSwedishChainsawMono': {'de': [[-0.01, 0, -0.21, -0.32, -0.88, -0.98, 0.07, 0, 0.01], [0, 0.03, 0.02, 0.02, -0.07, -0.29, -0.86, -1.16, -0.59], [-0.03, 0.17, 0.24, 0.28, 0.2, 0.09, -0.1, 0.03, 0.27]],
        'dlaw': [-0.029, 0.062, 0.152, 0.242, 0.332, 0.352, 0.372, 0.392, 0.412],
        'dp_full': [0.029, 0.015, 0.184, 0.294, 0.341, 0.393, 0.46, 0.627, 0.786],
        'dp_xover': [-0.227, -0.218, -0.042, 0.08, 0.205, 0.205, 0.205, 0.205, 0.205]},
    'HD2_DistTeemahMono': {'de': [[-0.1, -1.25, -0.16, 0, -0.03, -0.01, -0.01, -0.01, -0.06], [0.1, -0.87, -1.5, -0.74, 0, -0.01, 0, 0, -0.05], [0, -0.76, -1.54, -2.06, -1.81, -0.75, -0.15, -0.11, -0.02]],
        'dlaw': [-0.151, -0.17, -0.19, -0.209, -0.229, -0.219, -0.208, -0.198, -0.188],
        'dp_full': [0.262, 0.174, 0.264, 0.468, 0.306, 0.211, 0.147, 0.13, 0.114],
        'dp_xover': [-0.123, -0.089, 0.12, 0.131, 0.165, 0.167, 0.166, 0.167, 0.167]},
    'HD2_DistThrifterFuzzMono': {'de': [[0.16, -0.91, -0.88, -0.86, 0.07, 0, 0.04, 0, 0.01], [0.06, -0.32, -0.14, -0.02, 0.05, 0.1, 0.06, 0, 0.01], [0.04, -0.23, -0.38, -0.47, -0.55, -0.76, -1.2, 0, 0.02]],
        'dlaw': [-0.049, -0.051, -0.052, -0.054, -0.056, -0.04, -0.025, -0.01, 0.006],
        'dp_full': [0.714, 0.729, 0.551, 0.438, 0.269, 0.141, 0.113, -0.165, -0.428],
        'dp_xover': [-0.068, -0.101, -0.042, -0.147, -0.301, -0.288, -0.291, -0.29, -0.291]},
    'HD2_DistToneSovereignMono': {'de': [[0.03, -0.28, -0.71, -1, -0.42, -0.01, 0.01, 0, 0], [0.03, -0.24, -0.67, -0.94, -0.53, -0.18, 0.03, 0, 0.01], [0, -0.04, -0.15, -0.21, -0.65, -0.93, -0.74, 0, 0]],
        'dlaw': [-0.078, -0.062, -0.046, -0.03, -0.014, 0.07, 0.155, 0.239, 0.324],
        'dp_full': [-0.085, -0.107, 0.147, 0.309, 0.318, 0.255, 0.007, -0.073, -0.148],
        'dp_xover': [-0.167, -0.176, 0.002, -0.035, -0.157, -0.143, -0.147, -0.146, -0.146]},
    'HD2_DistTopSecretODMono': {'de': [[0.09, -0.6, -1.16, -1.53, -0.56, 0, -0.03, 0, 0], [0.12, -0.73, -0.99, -1.1, -1.53, -1.41, 0.06, 0, 0.01], [-0.01, 0.01, -0.09, -0.17, -0.5, -0.96, -1.76, -2.02, -0.8]],
        'dlaw': [-0.166, -0.142, -0.119, -0.095, -0.072, 0.014, 0.099, 0.184, 0.27],
        'dp_full': [0.428, 0.427, 0.44, 0.45, 0.397, 0.357, 0.348, 0.213, 0.084],
        'dp_xover': [-0.159, -0.153, 0.067, 0.177, 0.232, 0.238, 0.236, 0.236, 0.236]},
    'HD2_DistTriangleFuzzMono': {'de': [[0.07, -0.45, -0.61, -0.72, -0.13, 0, 0.02, 0, 0.01], [0.09, -0.61, -1.09, -1.37, -1.56, -1.56, -1.03, 0, -0.01], [0.02, -0.14, -0.42, -0.61, -0.92, -1.41, -2.34, -2.24, -0.15]],
        'dlaw': [-0.089, -0.079, -0.068, -0.058, -0.047, -0.011, 0.026, 0.062, 0.098],
        'dp_full': [0.388, 0.39, 0.364, 0.35, 0.294, 0.289, 0.409, 0.192, -0.017],
        'dp_xover': [-0.329, -0.274, 0.002, 0.12, 0.274, 0.271, 0.272, 0.271, 0.271]},
    'HD2_DistTycoctaviaFuzzMono': {'de': [[0.25, -1.55, -1.83, -1.99, -0.74, 0, -0.02, 0, -0.01], [0.23, -1.39, -1.59, -1.66, -1.62, -1.23, 0.04, 0, 0.01], [0.07, -0.42, -0.49, -0.53, -0.61, -0.83, -1.5, -2.99, -1.79]],
        'dlaw': [-0.28, -0.288, -0.296, -0.303, -0.311, -0.2, -0.089, 0.021, 0.132],
        'dp_full': [0.461, 0.46, 0.464, 0.466, 0.573, 0.664, 0.703, 0.365, 0.031],
        'dp_xover': [-0.091, -0.236, -0.376, -0.19, -0.128, -0.117, -0.12, -0.119, -0.12]},
    'HD2_DistValveDriverMono': {'de': [[0, 0, 0, 0, 0, 0, 0, 0, 0], [-0.04, 0.22, -0.03, -0.18, -0.9, -1.27, -0.71, 0, 0], [-0.02, 0.07, -0.13, -0.26, -0.89, -1.71, -2.99, -2.31, -0.91]],
        'dlaw': [0, 0.018, 0.036, 0.054, 0.071, 0.086, 0.1, 0.114, 0.129],
        'dp_full': [-0.07, -0.088, 0.122, 0.258, 0.282, 0.313, 0.351, 0.328, 0.302],
        'dp_xover': [-0.383, -0.325, -0.006, 0.117, 0.243, 0.242, 0.242, 0.242, 0.242]},
    'HD2_DistVerminDistMono': {'de': [[0.14, -0.89, -1.4, -1.73, -0.71, 0, -0.03, 0, 0], [0.04, -0.27, -0.53, -0.68, -1.08, -1.49, -1.85, -0.47, 0.01], [0.05, -0.35, -0.5, -0.59, -0.75, -0.95, -1.25, -1.71, -2.05]],
        'dlaw': [-0.101, -0.07, -0.039, -0.008, 0.023, 0.012, 0.001, -0.01, -0.021],
        'dp_full': [0.232, 0.223, 0.334, 0.408, 0.368, 0.373, 0.49, 0.6, 0.708],
        'dp_xover': [-0.138, -0.13, 0.033, 0.177, 0.342, 0.339, 0.34, 0.34, 0.34]},
    'HD2_DistVitalDistMono': {'de': [[0.09, -0.67, -1.57, -2.14, -1.34, -0.59, 0.01, 0, 0.01], [-0.02, -0.1, -1.23, -1.95, -3.01, -4.08, -5.11, -3.63, -2.03], [0.08, -0.6, -1.3, -1.73, -2.04, -2.5, -3.32, -2.58, -0.54]],
        'dlaw': [-0.199, -0.182, -0.165, -0.148, -0.131, -0.127, -0.123, -0.118, -0.114],
        'dp_full': [0.266, 0.273, 0.177, 0.114, 0.212, 0.325, 0.481, 0.685, 0.878],
        'dp_xover': [-0.148, -0.142, 0.026, 0.16, 0.301, 0.3, 0.3, 0.3, 0.3]},
    'HD2_DistWringerFuzzMono': {'de': [[0.12, -0.66, -0.45, -0.28, -0.33, -0.27, 0.05, 0, 0.01], [0.1, -0.63, -0.85, -0.97, -0.78, -0.65, -0.65, 0, -0.01], [0.07, -0.48, -0.84, -1.06, -1.08, -1.09, -1.16, -1.9, 0.05]],
        'dlaw': [0.346, 0.346, 0.345, 0.345, 0.344, 0.336, 0.328, 0.32, 0.313],
        'dp_full': [0.543, 0.543, 0.54, 0.538, 0.601, 0.657, 0.685, 0.324, -0.032],
        'dp_xover': [-0.098, -0.126, -0.126, -0.17, -0.175, -0.172, -0.173, -0.173, -0.173]},
    'HD2_DistXenomorphFuzzMono': {'de': [[-0.02, 0.28, 1.21, 1.77, 2.73, 2.86, 1.9, 1.02, -0.02], [-0.04, 0.21, 0.14, 0.08, 0.11, 0.04, -0.3, -0.56, 0.03], [-0.04, 0.25, 0.28, 0.28, 0.18, -0.02, -0.47, -0.86, -2.16]],
        'dlaw': [0.173, 0.152, 0.131, 0.11, 0.088, 0.106, 0.123, 0.141, 0.158],
        'dp_full': [0.481, 0.49, 0.393, 0.331, 0.288, 0.249, 0.23, 0.195, 0.164],
        'dp_xover': [-0.256, -0.248, -0.178, -0.183, -0.103, -0.106, -0.105, -0.105, -0.105]},
    'HD2_DistZeroAmpBassDIMono': {'de': [[0.23, -1.25, -0.6, -0.14, -0.06, 0, 0, 0, 0], [0.23, -1.27, -0.57, -0.08, -0.04, 0, 0, 0, 0], [0.21, -1.26, -1.31, -1.31, -0.48, 0, -0.02, 0, 0]],
        'dlaw': [0.011, 0.004, -0.003, -0.01, -0.017, -0.045, -0.074, -0.102, -0.13],
        'dp_full': [0.773, 0.787, 0.628, 0.532, 0.186, -0.067, -0.082, -0.306, -0.507],
        'dp_xover': [-0.136, -0.099, -0.313, -0.729, -0.765, -0.781, -0.777, -0.778, -0.778]},
    'KillerZ': {'de': [[0.05, -0.41, -1.1, -1.55, -0.89, -0.33, 0, 0, 0], [0.03, -0.23, -0.65, -0.91, -1.53, -2.08, -2.4, -0.9, 0.01], [0.03, -0.23, -0.61, -0.85, -1.31, -1.86, -2.65, -2.82, -1.91]],
        'dlaw': [0.089, 0.129, 0.17, 0.21, 0.251, 0.254, 0.257, 0.26, 0.263],
        'dp_full': [0.003, -0.015, 0.19, 0.325, 0.286, 0.292, 0.405, 0.483, 0.559],
        'dp_xover': [-0.169, -0.2, -0.112, 0.047, 0.184, 0.185, 0.185, 0.185, 0.185]},
    'Line6BronzeMaster': {'de': [[0.14, -0.78, -0.32, 0, 0, 0, 0, 0, 0], [0.01, -0.1, -0.2, -0.3, 0.61, 0.75, 0.03, 0, 0], [0.06, -0.42, -0.66, -0.8, -0.69, -0.47, 0.03, 0, 0.01]],
        'dlaw': [0.206, 0.203, 0.2, 0.196, 0.193, 0.167, 0.141, 0.116, 0.09],
        'dp_xover': [-0.036, -0.12, -0.159, -0.589, -1.158, -1.068, -1.018, -0.979, -0.947]},
}
if MIX_SONE_K:
    _s = MIX_SONE_K / 0.6667
    _p = lambda v, dv: [round(min(max(x + _s * y, 0.1), 2.0), 3) for x, y in zip(v, dv)]
    for _n, _v in MIX_SONE_FREQ.items():
        _fc = MIX_FREQ[_n]
        if 'de' in _v and 'e' in _fc:
            _fc['e'] = [[round(min(x + _s * y, MIX_FREQ_CAP), 2) for x, y in zip(r, dr)] for r, dr in zip(_fc['e'], _v['de'])]
        elif 'de' in _v:                                  # Teemah!: on its t grid, three more pairs
            _fc['e_gain'] = list(_fc['e_gain']) + list(E_HATS)
            _fc['e_freq'] = list(_fc['e_freq']) + [[round(_s * y, 2) for y in dr] for dr in _v['de']]
        if 'dlaw' in _v:
            _l = MIX_LAWS.get(_n, MIX_LAW)
            MIX_LAWS[_n] = _p(_l if isinstance(_l, list) else [float(_l)] * 9, _v['dlaw'])
        if 'dp_full' in _v:
            _fc['p_full'] = _p(_fc['p_full'], _v['dp_full'])
        if 'dp_xover' in _v:
            _fc['p_xover'] = _p(_fc.get('p_xover', MIX_P_XOVER), _v['dp_xover'])
# -- end MIX_SONE_FREQ
# -- MIX_SONE_P50 (second and third step of the exponents at Mix 50 %, sone/konst_iter2.py, konst_iter3.py)
# At Mix 50 % wet and dry both take p * -3.01 dB behind the drive, so a change dp moves the whole take by -3.01 dp dB:
# dp = r / 3.0103 exactly, r the rest of the control takes (2026-12-01, gain 1/2 and 1 Off, gain 1/2 Full 100, 200,
# 500 and 1000 Hz, Xover 300 Hz) above their aim (1 - k) c. dlaw: 0 at gain 0, linear to the gains 1/2 and 1; dp_full:
# log-f between the measured points, held below and above; dp_xover: one point, on the whole curve. Third step (k2
# control) added on top of the second. Rests under 0.2 dB stay. Computed for k = 0.6667, scaled and left out with
# MIX_SONE_FREQ
MIX_SONE_P50 = {
    'HD2_DM4BuzzSaw': {'dlaw': [0, 0.048, 0.095, 0.143, 0.191, 0.193, 0.194, 0.196, 0.198],
        'dp_full': [0.298, 0.298, 0.124, 0, 0, 0, 0, -0.063, -0.125]},
    'HD2_DM4ClassicDistortion': {'dp_full': [0.293, 0.293, 0.171, 0.085, 0.043, -0.014, -0.085, -0.085, -0.085]},
    'HD2_DM4ColorDrive': {'dlaw': [0, 0, 0, 0, 0, 0.056, 0.111, 0.167, 0.222]},
    'HD2_DM4FuzzPi': {'dlaw': [0, 0, 0, 0, 0, 0.018, 0.037, 0.055, 0.073],
        'dp_full': [0.166, 0.166, 0.166, 0.166, 0.126, 0.07, 0, -0.057, -0.113],
        'dp_xover': [0.075, 0.075, 0.075, 0.075, 0.075, 0.075, 0.075, 0.075, 0.075]},
    'HD2_DM4HeavyDistortion': {'dp_full': [0.161, 0.161, 0.161, 0.161, 0.122, 0.067, 0, 0, 0],
        'dp_xover': [0.094, 0.094, 0.094, 0.094, 0.094, 0.094, 0.094, 0.094, 0.094]},
    'HD2_DM4JetFuzz': {'dp_full': [0, 0, 0, 0, -0.017, -0.041, -0.07, -0.07, -0.07],
        'dp_xover': [-0.081, -0.081, -0.081, -0.081, -0.081, -0.081, -0.081, -0.081, -0.081]},
    'HD2_DM4JumboFuzz': {'dlaw': [0, 0, 0, 0, 0, 0.028, 0.055, 0.083, 0.111],
        'dp_full': [0.162, 0.162, 0.067, 0, 0, 0, 0, -0.035, -0.068],
        'dp_xover': [0.081, 0.081, 0.081, 0.081, 0.081, 0.081, 0.081, 0.081, 0.081]},
    'HD2_DM4Line6Distortion': {'dp_full': [0.166, 0.166, 0.166, 0.166, 0.126, 0.07, 0, 0, 0],
        'dp_xover': [0.131, 0.131, 0.131, 0.131, 0.131, 0.131, 0.131, 0.131, 0.131]},
    'HD2_DM4Line6Drive': {'dp_xover': [0.087, 0.087, 0.087, 0.087, 0.087, 0.087, 0.087, 0.087, 0.087]},
    'HD2_DM4OctaveFuzz': {'dlaw': [0, 0.054, 0.109, 0.163, 0.218, 0.207, 0.196, 0.185, 0.174],
        'dp_full': [0.212, 0.212, 0.212, 0.212, 0.222, 0.236, 0.253, 0.174, 0.097],
        'dp_xover': [0.181, 0.181, 0.181, 0.181, 0.181, 0.181, 0.181, 0.181, 0.181]},
    'HD2_DM4SubOctFuzz': {'dp_xover': [0.087, 0.087, 0.087, 0.087, 0.087, 0.087, 0.087, 0.087, 0.087]},
    'HD2_DistArbitratorFuzzMono': {'dp_full': [0.108, 0.108, 0.179, 0.229, 0.173, 0.096, 0, 0, 0],
        'dp_xover': [0.128, 0.128, 0.128, 0.128, 0.128, 0.128, 0.128, 0.128, 0.128]},
    'HD2_DistBallisticFuzzMono': {'dp_full': [0.114, 0.114, 0.114, 0.114, 0.086, 0.048, 0, 0, 0],
        'dp_xover': [0.106, 0.106, 0.106, 0.106, 0.106, 0.106, 0.106, 0.106, 0.106]},
    'HD2_DistCompulsiveDriveMono': {'dp_full': [0.086, 0.086, 0.086, 0.086, 0.065, 0.036, 0, -0.044, -0.087]},
    'HD2_DistDarkDoveFuzzMono': {'dp_full': [0.063, 0.063, 0.117, 0.155, 0.098, 0.02, -0.076, -0.076, -0.076]},
    'HD2_DistDeezOneVintageMono': {'dp_full': [0.12, 0.12, 0.12, 0.12, 0.09, 0.05, 0, -0.038, -0.075],
        'dp_xover': [0.08, 0.08, 0.08, 0.08, 0.08, 0.08, 0.08, 0.08, 0.08]},
    'HD2_DistHorizonDriveMono': {'dp_full': [0.121, 0.121, 0.05, 0, -0.019, -0.047, -0.08, -0.08, -0.08]},
    'HD2_DistIndustrialFuzzMono': {'dp_full': [0.224, 0.224, 0.224, 0.224, 0.169, 0.094, 0, 0, 0],
        'dp_xover': [0.086, 0.086, 0.086, 0.086, 0.086, 0.086, 0.086, 0.086, 0.086]},
    'HD2_DistLegendaryDriveMono': {'dlaw': [0, 0.042, 0.084, 0.127, 0.169, 0.163, 0.157, 0.152, 0.146],
        'dp_xover': [0.143, 0.143, 0.143, 0.143, 0.143, 0.143, 0.143, 0.143, 0.143]},
    'HD2_DistMegaphoneMono': {'dp_full': [0.125, 0.125, 0.125, 0.125, 0.094, 0.052, 0, -0.046, -0.091]},
    'HD2_DistPocketFuzzMono': {'dp_full': [0.155, 0.155, 0.11, 0.077, 0.041, -0.009, -0.072, -0.072, -0.072]},
    'HD2_DistRamsHeadMono': {'dp_full': [0.065, 0.065, 0.118, 0.155, 0.117, 0.065, 0, 0, 0],
        'dp_xover': [0.089, 0.089, 0.089, 0.089, 0.089, 0.089, 0.089, 0.089, 0.089]},
    'HD2_DistRatatouilleDistMono': {'dp_full': [0.159, 0.159, 0.159, 0.159, 0.12, 0.067, 0, -0.034, -0.068]},
    'HD2_DistStuporODMono': {'dp_full': [-0.072, -0.072, -0.072, -0.072, -0.055, -0.03, 0, 0, 0]},
    'HD2_DistSwedishChainsawMono': {'dlaw': [0, 0.019, 0.039, 0.058, 0.077, 0.08, 0.083, 0.086, 0.089],
        'dp_full': [0.345, 0.345, 0.282, 0.238, 0.18, 0.099, 0, -0.043, -0.085],
        'dp_xover': [0.084, 0.084, 0.084, 0.084, 0.084, 0.084, 0.084, 0.084, 0.084]},
    'HD2_DistTeemahMono': {'dp_full': [0.086, 0.032, -0.061, -0.025, 0, -0.032, -0.059, -0.081, -0.1]},
    'HD2_DistThrifterFuzzMono': {'dp_full': [0.054, 0.054, 0.145, 0.21, 0.176, 0.13, 0.073, 0.036, 0],
        'dp_xover': [0.112, 0.112, 0.112, 0.112, 0.112, 0.112, 0.112, 0.112, 0.112]},
    'HD2_DistToneSovereignMono': {'dp_full': [-0.069, -0.069, -0.069, -0.069, -0.052, -0.029, 0, 0, 0],
        'dp_xover': [0.069, 0.069, 0.069, 0.069, 0.069, 0.069, 0.069, 0.069, 0.069]},
    'HD2_DistTycoctaviaFuzzMono': {'dlaw': [0, 0.135, 0.271, 0.406, 0.541, 0.524, 0.508, 0.491, 0.474],
        'dp_full': [0.104, 0.104, 0.104, 0.104, 0.078, 0.043, 0, 0, 0],
        'dp_xover': [0.327, 0.327, 0.327, 0.327, 0.327, 0.327, 0.327, 0.327, 0.327]},
    'HD2_DistVerminDistMono': {'dp_full': [0.175, 0.175, 0.175, 0.175, 0.132, 0.073, 0, -0.05, -0.098]},
    'HD2_DistVitalDistMono': {'dp_full': [0.148, 0.148, 0.318, 0.438, 0.331, 0.183, 0, 0, 0]},
    'HD2_DistWringerFuzzMono': {'dlaw': [0, 0.019, 0.038, 0.057, 0.076, 0.079, 0.082, 0.086, 0.089],
        'dp_full': [0.175, 0.175, 0.175, 0.175, 0.173, 0.171, 0.168, 0.079, -0.006],
        'dp_xover': [0.181, 0.181, 0.181, 0.181, 0.181, 0.181, 0.181, 0.181, 0.181]},
    'HD2_DistXenomorphFuzzMono': {'dp_full': [0.074, 0.074, 0.074, 0.074, 0.094, 0.121, 0.155, 0.118, 0.083],
        'dp_xover': [0.145, 0.145, 0.145, 0.145, 0.145, 0.145, 0.145, 0.145, 0.145]},
    'HD2_DistZeroAmpBassDIMono': {'dp_xover': [-0.075, -0.075, -0.075, -0.075, -0.075, -0.075, -0.075, -0.075, -0.075]},
    'KillerZ': {'dlaw': [0, 0, 0, 0, 0, 0.018, 0.036, 0.053, 0.071],
        'dp_full': [0.178, 0.178, 0.178, 0.178, 0.135, 0.075, 0, -0.035, -0.069],
        'dp_xover': [0.122, 0.122, 0.122, 0.122, 0.122, 0.122, 0.122, 0.122, 0.122]},
    'Line6BronzeMaster': {'dlaw': [0, 0.053, 0.106, 0.159, 0.212, 0.232, 0.252, 0.272, 0.293],
        'dp_full': [0.578, 0.578, 0.538, 0.51, 0.289, -0.017, -0.395, -0.549, -0.698],
        'dp_xover': [0.272, 0.272, 0.272, 0.272, 0.272, 0.272, 0.272, 0.272, 0.272]},
}
if MIX_SONE_K:
    for _n, _v in MIX_SONE_P50.items():
        _fc = MIX_FREQ[_n]
        if 'dlaw' in _v:
            MIX_LAWS[_n] = _p(MIX_LAWS[_n] if isinstance(MIX_LAWS.get(_n), list) else [float(MIX_LAWS.get(_n, MIX_LAW))] * 9, _v['dlaw'])
        if 'dp_full' in _v:
            _fc['p_full'] = _p(_fc['p_full'], _v['dp_full'])
        if 'dp_xover' in _v:
            _fc['p_xover'] = _p(_fc.get('p_xover', MIX_P_XOVER), _v['dp_xover'])
# -- end MIX_SONE_P50
# Mix 50 % level (Dry Align, 2026-12-18): with the comb notch closed the sum at Mix 50 % rose ~1.3 dB. HX_MIX_P_SHIFT
# adds one constant to every exponent p (Off, Full, Xover: K = 3.0103 (1 - p), so wet and dry each fall by 3.0103 d at
# Mix 50 %, nothing at the ends); 1/6 (the default, muetze 2026-12-18 after measuring m3 against m4) is -0.5 dB each (the "-4.5 to -5 dB" step); 0 gives the m3 sound.
MIX_P_SHIFT = float(os.environ.get('HX_MIX_P_SHIFT', '0.1667'))
if MIX_P_SHIFT:
    # p = 2 is the correlated limit (-6 dB each at Mix 50 %), the test's and the curves' cap
    _sh = lambda v: [round(min(x + MIX_P_SHIFT, 2.0), 4) for x in (v if isinstance(v, list) else [float(v)] * 9)]
    for _n in MIX_DELTAS:                                 # the auto-gain models: every one has its MIX_LAWS entry
        MIX_LAWS[_n] = _sh(MIX_LAWS.get(_n, MIX_LAW))
    for _fc in MIX_FREQ.values():
        for _k in ('p_full', 'p_xover'):
            if _k in _fc:
                _fc[_k] = _sh(_fc[_k])
    MIX_P_XOVER = _sh(MIX_P_XOVER)
# Fourth step of the exponents (2026-12-26): every auto-gain model measured again at Mix 50 % with Auto-Gain On and Dry
# Align, now also with Freq on at gains 0 and 1. The rest above the aim is taken out exactly, dp = rest / 3.0103: dlaw at
# Freq Off, dp_full and dp_xover at gain 1/2, on top of everything above (MIX_P_SHIFT too). g_full and g_xover make the
# exponent with Freq on follow the gain too: pairs (a, b) of nine points each, a on the gain knob (0 at gain 1/2), b on
# the grid of p_full or p_xover: p(g, f) = p(1/2, f) + sum a(g) b(f), the rank-2 fit of the exponents wanted at the
# gains 0, 1/8, 1/4, 1/2, 3/4, 1 (1/8 since 2026-12-29: between 0 and 1/4 the level turns too fast to interpolate, up
# to 3.7 dB off there). Below 100 Hz, the lowest Freq measured, p used to hold its value there and jumped by up to 1 from
# Off to 20 Hz; now it runs to the Off curve's value at 0 Hz (Full, where the high-pass takes nothing away) and to 0.1
# (Xover, where the dry signal is gone). Computed for k = 0.6667
MIX_GAIN_P = {
    'HD2_DistArbitratorFuzzMono': {'dlaw': [-0.147, -0.157, -0.168, -0.169, -0.17, -0.188, -0.206, -0.19, -0.174],
        'dp_full': [0.284, -0.181, -0.232, -0.258, -0.273, -0.262, -0.192, -0.305, -0.416],
        'g_full': [[[-0.302, -0.258, -0.352, -0.176, 0, 0.327, 0.653, 0.827, 1], [-0.053, 0.049, 0.082, 0.098, 0.122, 0.116, 0.04, 0.089, 0.136]], [[-0.041, -0.056, 1, 0.5, 0, 0.266, 0.532, 0.255, -0.022], [-0.013, 0.001, 0.023, 0.033, 0.03, -0.012, -0.149, -0.062, 0.024]]],
        'dp_xover': [-0.528, -0.36, -0.195, -0.187, -0.193, -0.193, -0.193, -0.193, -0.193],
        'g_xover': [[[-0.174, -0.214, 0.125, 0.062, 0, -0.5, -1, -0.378, 0.244], [0, -0.014, -0.008, -0.03, -0.028, -0.03, -0.029, -0.03, -0.03]], [[-0.379, -0.499, -1, -0.5, 0, 0.068, 0.136, 0.25, 0.363], [0, 0.029, 0.018, -0.003, -0.002, -0.003, -0.003, -0.003, -0.003]]]},
    'HD2_DistCompulsiveDriveMono': {'dlaw': [-0.135, -0.264, -0.277, -0.211, -0.145, -0.149, -0.153, -0.154, -0.156],
        'dp_full': [0.52, -0.273, -0.187, -0.141, -0.121, -0.154, -0.32, -0.363, -0.404],
        'g_full': [[[-1, -0.321, 0.022, 0.011, 0, 0.047, 0.094, 0.104, 0.113], [-0.193, 0.14, 0.213, 0.258, 0.236, 0.291, 0.536, 0.548, 0.558]], [[0.356, -1, -0.641, -0.32, 0, 0.148, 0.295, 0.24, 0.186], [0.036, 0.091, -0.045, -0.119, -0.151, -0.132, 0.017, 0.066, 0.113]]],
        'dp_xover': [-0.264, -0.315, -0.185, -0.28, -0.392, -0.388, -0.389, -0.389, -0.389],
        'g_xover': [[[-1, -0.579, 0.697, 0.348, 0, 0.189, 0.378, 0.245, 0.113], [0, -0.211, -0.07, 0.256, 0.43, 0.433, 0.432, 0.432, 0.432]], [[-0.142, -0.976, -1, -0.5, 0, -0.024, -0.048, 0.008, 0.063], [0, -0.325, -0.198, -0.06, -0.035, -0.029, -0.031, -0.03, -0.03]]]},
    'HD2_DistHedgehogD9Mono': {'dlaw': [-0.162, -0.157, -0.182, -0.167, -0.151, -0.149, -0.148, -0.148, -0.147],
        'dp_full': [0.469, -0.26, -0.181, -0.141, -0.113, -0.154, -0.367, -0.452, -0.535],
        'g_full': [[[-1, -0.743, -0.202, -0.101, 0, 0.144, 0.287, 0.305, 0.323], [0.041, 0.17, 0.081, 0.035, 0.034, 0.092, 0.298, 0.329, 0.357]], [[0.23, 0.124, -1, -0.5, 0, -0.022, -0.045, 0.183, 0.411], [0.006, -0.015, -0.003, 0.004, -0.035, -0.066, -0.074, 0.005, 0.085]]],
        'dp_xover': [-0.171, -0.34, -0.163, -0.274, -0.393, -0.389, -0.39, -0.39, -0.39],
        'g_xover': [[[-1, -0.84, 0.653, 0.326, 0, 0.314, 0.628, 0.46, 0.292], [0, -0.063, 0.011, 0.192, 0.327, 0.325, 0.325, 0.325, 0.325]], [[-0.478, -0.472, -1, -0.5, 0, -0.119, -0.238, -0.242, -0.245], [0, -0.148, 0.036, 0.034, -0.013, -0.009, -0.01, -0.009, -0.01]]]},
    'HD2_DistIndustrialFuzzMono': {'dlaw': [-0.147, -0.175, -0.208, -0.186, -0.163, -0.143, -0.124, -0.14, -0.157],
        'dp_full': [0.139, -0.371, -0.251, -0.185, -0.163, -0.152, -0.17, -0.222, -0.274],
        'g_full': [[[-0.835, -0.726, -0.419, -0.21, 0, 0.4, 0.799, 0.9, 1], [0.216, 0.099, -0.052, -0.134, -0.17, -0.173, -0.093, -0.053, -0.015]], [[-0.977, -0.784, -0.355, -0.178, 0, -0.5, -1, -0.867, -0.734], [0.058, -0.139, -0.066, -0.025, -0.008, 0.012, 0.039, 0.024, 0.009]]],
        'dp_xover': [-0.421, -0.398, -0.243, -0.257, -0.219, -0.224, -0.222, -0.223, -0.222],
        'g_xover': [[[-0.82, -0.568, -0.99, -0.495, 0, -0.257, -0.514, 0.243, 1], [0, 0.081, 0.095, 0.072, 0.092, 0.089, 0.09, 0.089, 0.089]], [[-0.252, -0.284, -0.321, -0.16, 0, -0.306, -0.612, -0.806, -1], [0, -0.09, 0.043, -0.005, 0.011, 0.006, 0.008, 0.007, 0.007]]]},
    'HD2_DistMegaphoneMono': {'dlaw': [-0.238, -0.214, -0.243, -0.237, -0.231, -0.23, -0.23, -0.224, -0.217],
        'dp_full': [0.095, -0.292, -0.307, -0.316, -0.299, -0.285, -0.282, -0.399, -0.514],
        'g_full': [[[-1, -0.489, 0.292, 0.146, 0, 0.423, 0.845, 0.826, 0.808], [0.006, -0.033, -0.026, -0.023, -0.013, -0.015, -0.05, -0.063, -0.075]], [[0.821, 0.514, 1, 0.5, 0, 0.465, 0.93, 0.462, -0.006], [-0.007, 0.025, 0.035, 0.04, 0.022, -0.012, -0.079, -0.023, 0.034]]],
        'dp_xover': [-0.549, -0.237, -0.167, -0.216, -0.223, -0.226, -0.225, -0.225, -0.225],
        'g_xover': [[[-0.501, -0.67, 0.1, 0.05, 0, 0.5, 1, 0.04, -0.92], [0, -0.022, -0.017, 0.027, 0.043, 0.044, 0.044, 0.044, 0.044]], [[0.343, 0.32, 1, 0.5, 0, 0.129, 0.259, 0.115, -0.03], [0, -0.017, -0.067, -0.011, -0.008, -0.004, -0.005, -0.005, -0.005]]]},
    'HD2_DistMinotaurMono': {'dlaw': [-0.016, -0.044, -0.033, 0.003, 0.039, -0.023, -0.084, -0.104, -0.123],
        'dp_full': [0.358, -0.231, -0.045, 0.056, 0.075, 0.049, -0.086, -0.141, -0.193],
        'g_full': [[[-1, 0.16, 0.256, 0.128, 0, 0.283, 0.566, 0.614, 0.662], [-0.124, -0.681, -0.673, -0.666, -0.515, -0.376, -0.28, -0.342, -0.411]], [[-0.204, -1, -0.527, -0.264, 0, -0.206, -0.412, 0.039, 0.491], [-0.076, -0.146, -0.081, -0.044, 0.021, 0.086, 0.154, 0.16, 0.161]]],
        'dp_xover': [-1.074, -0.375, -0.209, -0.282, -0.29, -0.294, -0.293, -0.293, -0.293],
        'g_xover': [[[-1, -0.642, -0.465, -0.233, 0, -0.138, -0.276, -0.287, -0.298], [0, 0.983, 1.049, 0.773, 0.635, 0.633, 0.634, 0.634, 0.634]], [[1, -0.952, -0.545, -0.273, 0, 0.036, 0.072, -0.223, -0.518], [0, 0.186, -0.105, -0.075, -0.001, -0.007, -0.005, -0.005, -0.005]]]},
    'HD2_DistScream808Mono': {'dlaw': [-0.021, 0.005, -0.015, -0.026, -0.036, -0.046, -0.057, -0.09, -0.124],
        'dp_full': [0.788, -0.194, -0.08, -0.02, -0.001, -0.064, -0.331, -0.404, -0.472],
        'g_full': [[[-0.537, -0.511, -0.176, -0.088, 0, 0.333, 0.665, 0.833, 1], [-0.091, 0.054, 0.048, 0.047, 0.054, 0.122, 0.342, 0.349, 0.352]], [[-0.811, -0.926, -1, -0.5, 0, -0.091, -0.182, -0.573, -0.963], [-0.022, -0.041, 0.019, 0.049, 0.1, 0.103, -0.013, -0.02, -0.027]]],
        'dp_xover': [-0.437, -0.291, -0.19, -0.326, -0.509, -0.5, -0.502, -0.502, -0.502],
        'g_xover': [[[-0.582, -0.543, 0.485, 0.242, 0, 0.451, 0.903, 0.951, 1], [0, -0.067, -0.024, 0.178, 0.381, 0.374, 0.376, 0.375, 0.376]], [[-0.654, -0.868, -1, -0.5, 0, 0.08, 0.159, -0.176, -0.511], [0, -0.02, 0.101, 0.089, -0.014, -0.005, -0.007, -0.007, -0.007]]]},
    'HD2_DistTopSecretODMono': {'dlaw': [-0.044, -0.03, -0.042, -0.071, -0.1, -0.115, -0.129, -0.134, -0.14],
        'dp_full': [0.625, -0.033, -0.072, -0.095, -0.135, -0.209, -0.371, -0.455, -0.533],
        'g_full': [[[-0.595, -0.589, -0.49, -0.245, 0, 0.213, 0.426, 0.713, 1], [-0.275, -0.186, 0.116, 0.282, 0.416, 0.532, 0.611, 0.712, 0.803]], [[-0.719, -0.699, -0.243, -0.121, 0, 0.049, 0.098, -0.451, -1], [0.019, 0.093, -0.021, -0.088, 0.04, 0.134, 0.137, -0.004, -0.148]]],
        'dp_xover': [-0.41, -0.236, -0.094, -0.24, -0.45, -0.439, -0.442, -0.441, -0.441],
        'g_xover': [[[-1, -0.947, -0.207, -0.103, 0, 0.236, 0.472, 0.389, 0.305], [0, -0.114, 0.196, 0.536, 0.617, 0.629, 0.626, 0.627, 0.626]], [[-0.05, -0.256, -1, -0.5, 0, -0.229, -0.458, -0.692, -0.927], [0, 0.083, 0.33, 0.208, -0.065, -0.047, -0.052, -0.051, -0.051]]]},
    'HD2_DistTriangleFuzzMono': {'dlaw': [-0.1, -0.073, -0.115, -0.127, -0.139, -0.137, -0.135, -0.155, -0.175],
        'dp_full': [0.385, -0.188, -0.199, -0.206, -0.182, -0.164, -0.164, -0.384, -0.6],
        'g_full': [[[-1, -0.476, -0.315, -0.157, 0, 0.139, 0.277, 0.603, 0.928], [-0.014, 0.061, 0.022, 0.006, 0.011, 0.121, 0.496, 0.652, 0.629]], [[0.221, 1, 0.673, 0.336, 0, 0.259, 0.518, 0.671, 0.825], [-0.046, -0.027, 0.13, 0.212, 0.247, 0.176, -0.158, -0.034, 0.077]]],
        'dp_xover': [-0.24, -0.323, -0.127, -0.201, -0.249, -0.249, -0.249, -0.249, -0.249],
        'g_xover': [[[-1, -0.352, 0.294, 0.147, 0, 0.067, 0.134, 0.088, 0.041], [0, -0.058, 0.071, 0.576, 1.101, 1.081, 1.087, 1.085, 1.086]], [[0.219, -1, -0.448, -0.224, 0, -0.027, -0.054, 0.045, 0.144], [0, -0.216, -0.366, -0.208, 0.033, 0.02, 0.024, 0.023, 0.023]]]},
    'HD2_DistTycoctaviaFuzzMono': {'dlaw': [-0.092, -0.226, -0.342, -0.437, -0.532, -0.483, -0.435, -0.358, -0.281],
        'dp_full': [-0.825, -0.101, -0.163, -0.197, -0.234, -0.272, -0.316, -0.401, -0.482],
        'g_full': [[[-0.321, -0.353, -0.304, -0.152, 0, 0.254, 0.508, 0.754, 1], [0.533, 0.416, 0.421, 0.424, 0.417, 0.407, 0.389, 0.53, 0.669]], [[-0.552, -0.763, -0.711, -0.356, 0, 0.332, 0.664, -0.168, -1], [-0.104, 0.049, 0.058, 0.064, 0.058, 0.061, 0.086, -0.023, -0.13]]],
        'dp_xover': [-0.805, -0.576, -0.615, -0.682, -0.875, -0.86, -0.865, -0.863, -0.864],
        'g_xover': [[[-0.834, -0.804, 0.367, 0.184, 0, 0.46, 0.92, 0.96, 1], [0, 0.036, 0.083, 0.204, 0.35, 0.343, 0.345, 0.345, 0.345]], [[1, 0.132, -0.963, -0.481, 0, 0.166, 0.333, 0.66, 0.988], [0, 0.081, 0.122, 0.021, -0.008, -0.011, -0.01, -0.011, -0.01]]]},
    'HD2_DistValveDriverMono': {'dlaw': [-1.367, -0.131, -0.155, -0.153, -0.151, -0.127, -0.103, -0.138, -0.174],
        'dp_full': [0.428, -0.27, -0.117, -0.035, -0.016, -0.079, -0.346, -0.44, -0.53],
        'g_full': [[[-1, -0.152, -0.167, -0.083, 0, 0.028, 0.056, 0.088, 0.121], [1.215, 0.628, 0.714, 0.755, 1.009, 1.217, 1.302, 1.164, 1.015]], [[0.298, -1, -0.164, -0.082, 0, 0.246, 0.492, 0.624, 0.756], [-0.177, 0.11, -0.116, -0.24, -0.192, -0.097, 0.118, 0.218, 0.31]]],
        'dp_xover': [-0.186, -0.364, -0.218, -0.334, -0.464, -0.459, -0.46, -0.46, -0.46],
        'g_xover': [[[-1, -0.335, -0.079, -0.04, 0, 0.067, 0.134, 0.136, 0.138], [0, -0.046, 0.816, 1.075, 1.114, 1.053, 0.999, 0.967, 0.938]], [[0.419, -1, 0.237, 0.119, 0, 0.215, 0.431, 0.379, 0.328], [0, -0.13, -0.413, -0.071, 0.04, 0.072, 0.085, 0.097, 0.105]]]},
    'HD2_DistVerminDistMono': {'dlaw': [-0.054, -0.113, -0.205, -0.187, -0.17, -0.179, -0.188, -0.181, -0.174],
        'dp_full': [0.461, -0.345, -0.257, -0.21, -0.153, -0.126, -0.176, -0.214, -0.253],
        'g_full': [[[-0.977, -1, -0.435, -0.217, 0, 0.145, 0.29, 0.209, 0.127], [-0.208, -0.005, 0.269, 0.423, 0.457, 0.538, 0.741, 0.841, 0.934]], [[0.164, 0.022, 0.027, 0.014, 0, 0.115, 0.23, 0.615, 1], [-0.116, 0.12, 0.111, 0.109, -0.011, -0.107, -0.142, -0.025, 0.095]]],
        'dp_xover': [-0.431, -0.27, -0.174, -0.21, -0.235, -0.235, -0.235, -0.235, -0.235],
        'g_xover': [[[-0.907, -1, -0.011, -0.006, 0, 0.073, 0.147, 0.024, -0.099], [0, -0.093, 0.117, 0.463, 0.675, 0.675, 0.675, 0.675, 0.675]], [[0.622, -0.472, 0.604, 0.302, 0, -0.001, -0.003, -0.501, -1], [0, 0.132, 0.073, 0.04, -0.006, -0.004, -0.004, -0.004, -0.004]]]},
    'HD2_DistKWBMono': {'dlaw': [0.064, 0.061, 0.047, 0.033, 0.018, -0.014, -0.047, -0.103, -0.159],
        'dp_full': [0.843, 0.085, -0.038, -0.106, -0.186, -0.27, -0.366, -0.447, -0.522],
        'g_full': [[[-0.081, -0.079, -0.08, -0.04, 0, 0.093, 0.187, 0.593, 1], [-0.414, -0.421, 0.082, 0.357, 0.593, 0.784, 0.864, 0.941, 1.004]], [[-0.951, -1, -0.802, -0.401, 0, -0.182, -0.363, -0.258, -0.152], [-0.031, -0.057, -0.007, 0.02, 0.032, 0.028, -0.016, -0.03, -0.043]]],
        'dp_xover': [-0.448, -0.174, -0.204, -0.468, -0.532, -0.542, -0.539, -0.54, -0.54],
        'g_xover': [[[-0.082, -0.075, 0.122, 0.061, 0, 0.135, 0.27, 0.635, 1], [0, -0.214, -0.016, 0.496, 0.761, 0.766, 0.765, 0.765, 0.765]], [[-0.312, -0.318, -1, -0.5, 0, -0.237, -0.475, -0.137, 0.201], [0, 0.019, 0.222, 0.044, 0.001, -0.006, -0.004, -0.005, -0.004]]]},
    'HD2_DistBitcrusherMono': {'dlaw': [0.175, 0.18, 0.17, 0.13, 0.09, 0.062, 0.035, 0.018, 0.001],
        'dp_full': [0.448, -0.168, -0.534, -0.738, -0.628, -0.478, -0.233, -0.4, -0.572],
        'g_full': [[[-0.891, -0.065, 0.306, 0.153, 0, -0.256, -0.512, -0.756, -1], [0.088, -0.055, -0.227, -0.323, -0.287, -0.249, -0.216, -0.477, -0.735]], [[-0.131, 0.171, 1, 0.5, 0, 0.297, 0.595, 0.351, 0.107], [-0.004, -0.06, 0.141, 0.257, 0.007, -0.228, -0.414, -0.143, 0.136]]],
        'dp_xover': [-0.458, -0.156, 0.005, -0.118, -0.291, -0.282, -0.285, -0.284, -0.284],
        'g_xover': [[[-0.232, 0.888, 1, 0.5, 0, -0.383, -0.767, -0.597, -0.427], [0, -0.173, -0.352, -0.389, -0.378, -0.381, -0.38, -0.38, -0.38]], [[-0.773, -0.426, -0.943, -0.472, 0, -0.466, -0.932, -0.966, -1], [0, 0.064, 0.225, 0.134, -0.085, -0.07, -0.074, -0.073, -0.073]]]},
    'HD2_DistTeemahMono': {'dlaw': [-0.013, -0.019, -0.036, -0.052, -0.069, -0.113, -0.157, -0.18, -0.203],
        'dp_full': [0.854, -0.201, -0.158, -0.145, -0.38, -0.364, -0.377, -0.38, -0.385],
        'g_full': [[[-1, -0.781, -0.306, -0.153, 0, 0.196, 0.391, 0.42, 0.448], [-0.143, -0.22, 0.312, 0.522, 0.573, 0.582, 0.582, 0.585, 0.586]], [[-0.372, -0.278, -0.286, -0.143, 0, -0.292, -0.585, -0.792, -1], [0.023, -0.253, 0.131, 0.18, -0.018, -0.033, -0.068, -0.09, -0.112]]],
        'dp_xover': [-0.446, -0.146, -0.154, -0.383, -0.501, -0.503, -0.502, -0.503, -0.503],
        'g_xover': [[[-1, -0.751, -0.063, -0.031, 0, 0.235, 0.469, 0.463, 0.457], [0, -0.046, 0.247, 0.514, 0.642, 0.645, 0.644, 0.645, 0.645]], [[-0.275, -0.35, -1, -0.5, 0, -0.282, -0.563, -0.65, -0.736], [0, 0.094, 0.293, 0.077, -0.031, -0.034, -0.034, -0.034, -0.034]]]},
    'HD2_DistWringerFuzzMono': {'dlaw': [-0.007, -0.036, -0.065, -0.089, -0.113, -0.124, -0.134, -0.125, -0.116],
        'dp_full': [-0.008, -0.049, -0.148, -0.204, -0.2, -0.218, -0.295, -0.367, -0.438],
        'g_full': [[[-0.751, -0.586, -0.239, -0.119, 0, 0.273, 0.547, 0.773, 1], [0.081, 0.123, 0.19, 0.231, 0.217, 0.257, 0.435, 0.482, 0.527]], [[-0.918, -0.706, 0.014, 0.007, 0, -0.092, -0.183, -0.592, -1], [0.055, 0.074, 0.018, -0.012, -0.021, 0.015, 0.155, 0, -0.153]]],
        'dp_xover': [-0.652, -0.407, -0.366, -0.431, -0.466, -0.467, -0.467, -0.467, -0.467],
        'g_xover': [[[-1, -0.805, -0.042, -0.021, 0, 0.217, 0.434, 0.481, 0.528], [0, 0.036, 0.23, 0.408, 0.578, 0.572, 0.574, 0.573, 0.573]], [[-0.052, -0.719, 1, 0.5, 0, -0.148, -0.295, -0.584, -0.874], [0, -0.024, -0.094, -0.045, 0.016, 0.013, 0.014, 0.014, 0.014]]]},
    'HD2_DistStuporODMono': {'dlaw': [-0.415, -0.29, -0.131, -0.213, -0.296, -0.258, -0.221, -0.235, -0.249],
        'dp_full': [-0.608, -0.073, -0.199, -0.271, -0.299, -0.355, -0.482, -0.506, -0.526],
        'g_full': [[[-1, -0.586, -0.116, -0.058, 0, 0.08, 0.16, 0.136, 0.112], [0.685, 0.277, 0.201, 0.16, 0.173, 0.233, 0.412, 0.469, 0.522]], [[0.013, -0.037, -1, -0.5, 0, -0.347, -0.694, -0.408, -0.122], [0.062, 0.008, -0.04, -0.067, -0.053, -0.052, -0.081, -0.008, 0.063]]],
        'dp_xover': [-0.476, -0.271, -0.231, -0.329, -0.421, -0.418, -0.419, -0.419, -0.419],
        'g_xover': [[[-1, -0.573, 0.459, 0.23, 0, 0.182, 0.364, 0.191, 0.017], [0, 0.058, 0.153, 0.337, 0.463, 0.462, 0.462, 0.462, 0.462]], [[0.871, -0.387, 0.61, 0.305, 0, 0.5, 1, 0.658, 0.317], [0, -0.025, -0.073, -0.033, 0.012, 0.01, 0.01, 0.01, 0.01]]]},
    'HD2_DistClawthornDriveMono': {'dlaw': [0, 0.051, 0.045, 0.022, 0, -0.006, -0.012, -0.006, 0],
        'dp_full': [0.672, -0.022, -0.01, -0.003, -0.02, -0.027, -0.006, -0.004, -0.001],
        'g_full': [[[-1, -0.663, -0.329, -0.165, 0, -0.118, -0.236, -0.306, -0.376], [0.134, 0.154, 0.015, -0.062, -0.089, -0.094, -0.042, -0.107, -0.169]], [[0.207, 0.256, 0.312, 0.156, 0, -0.217, -0.434, -0.717, -1], [0.004, -0.097, -0.061, -0.044, 0.059, 0.114, 0.049, -0.049, -0.15]]],
        'dp_xover': [-0.232, 0.003, 0.014, -0.004, 0.001, -0.001, 0, 0, 0],
        'g_xover': [[[-0.616, -0.506, -1, -0.5, 0, -0.14, -0.28, -0.317, -0.354], [0, 0.073, 0.115, 0.086, 0.071, 0.071, 0.071, 0.071, 0.071]], [[1, -0.089, -0.754, -0.377, 0, 0.132, 0.264, 0.287, 0.31], [0, -0.041, -0.018, -0.004, 0.016, 0.015, 0.015, 0.015, 0.015]]]},
    'HD2_DistThrifterFuzzMono': {'dlaw': [-0.17, -0.137, -0.167, -0.178, -0.189, -0.188, -0.188, -0.208, -0.227],
        'dp_full': [0.265, -0.073, -0.175, -0.233, -0.211, -0.214, -0.282, -0.412, -0.539],
        'g_full': [[[-0.716, -0.614, -0.366, -0.183, 0, 0.182, 0.365, 0.682, 1], [-0.1, -0.013, 0.139, 0.225, 0.285, 0.38, 0.562, 0.483, 0.328]], [[-0.821, -0.592, -0.163, -0.082, 0, -0.015, -0.03, -0.515, -1], [-0.074, 0.067, 0.103, 0.122, 0.116, 0.093, 0.025, -0.091, -0.221]]],
        'dp_xover': [-0.613, -0.31, -0.127, -0.244, -0.441, -0.43, -0.433, -0.432, -0.433],
        'g_xover': [[[-0.887, -0.854, 0.292, 0.146, 0, 0.253, 0.506, 0.753, 1], [0, -0.027, 0.071, 0.47, 0.769, 0.724, 0.688, 0.665, 0.639]], [[1, 0.298, 0.631, 0.316, 0, 0.153, 0.306, 0.554, 0.803], [0, 0.007, -0.1, -0.19, -0.024, -0.002, 0.039, 0.059, 0.078]]]},
    'HD2_DM4BuzzSaw': {'dlaw': [-0.24, -0.249, -0.254, -0.3, -0.345, -0.359, -0.374, -0.309, -0.245],
        'dp_full': [-0.177, -0.522, -0.294, -0.171, -0.149, -0.2, -0.427, -0.421, -0.414],
        'g_full': [[[-0.343, -0.345, -0.116, -0.058, 0, 0.06, 0.12, 0.56, 1], [0.244, 0.295, 0.122, 0.027, 0.006, 0.016, 0.102, 0.111, 0.118]], [[0.079, -0.064, -0.93, -0.465, 0, -0.5, -1, -0.491, 0.017], [0.003, -0.011, 0.1, 0.161, 0.112, 0.033, -0.116, -0.05, 0.019]]],
        'dp_xover': [-0.457, -0.366, -0.347, -0.397, -0.465, -0.461, -0.462, -0.462, -0.462],
        'g_xover': [[[-0.382, -0.627, 0.888, 0.444, 0, -0.295, -0.589, 0.205, 1], [0, 0.031, 0.052, 0.057, 0.078, 0.077, 0.077, 0.077, 0.077]], [[-0.126, -0.173, -0.705, -0.352, 0, -0.5, -1, -0.56, -0.12], [0, 0.012, 0.102, 0.053, -0.025, -0.021, -0.022, -0.022, -0.022]]]},
    'HD2_DM4ClassicDistortion': {'dlaw': [-0.486, 0.285, 0.11, -0.028, -0.165, -0.161, -0.156, -0.164, -0.172],
        'dp_full': [0.17, -0.49, -0.245, -0.109, -0.083, -0.068, -0.083, -0.188, -0.291],
        'g_full': [[[-1, -0.007, -0.119, -0.059, 0, 0.03, 0.061, 0.029, -0.003], [1.181, 0.487, 0.618, 0.69, 0.909, 1.163, 1.503, 1.464, 1.354]], [[0.035, -1, -0.248, -0.124, 0, -0.01, -0.021, -0.079, -0.138], [0.151, -0.536, -0.525, -0.518, -0.317, -0.072, 0.28, 0.266, 0.241]]],
        'dp_xover': [-0.309, -0.336, -0.268, -0.261, -0.225, -0.228, -0.227, -0.227, -0.227],
        'g_xover': [[[-1, -0.149, -0.143, -0.071, 0, 0.044, 0.089, 0.065, 0.042], [0, -0.091, 0.847, 1.144, 1.359, 1.277, 1.223, 1.186, 1.155]], [[0.216, -1, -0.503, -0.252, 0, -0.018, -0.037, -0.033, -0.03], [0, -1.146, -0.361, -0.088, 0.026, 0.044, 0.053, 0.059, 0.065]]]},
    'HD2_DM4ColorDrive': {'dlaw': [-0.055, -0.061, -0.046, -0.05, -0.053, -0.145, -0.238, -0.276, -0.314],
        'dp_full': [0.575, -0.266, -0.104, -0.015, -0.061, -0.157, -0.378, -0.414, -0.445],
        'g_full': [[[-0.003, 0.003, 0.032, 0.016, 0, 0.079, 0.159, 0.579, 1], [-0.567, 0.06, 0.226, 0.321, 0.383, 0.513, 0.815, 0.844, 0.866]], [[-0.019, -0.01, -0.358, -0.179, 0, -0.5, -1, -0.415, 0.17], [0.218, 0.124, 0.203, 0.249, 0.12, 0.002, -0.085, -0.025, 0.04]]],
        'dp_xover': [-0.375, -0.278, -0.271, -0.473, -0.549, -0.554, -0.552, -0.553, -0.552],
        'g_xover': [[[-0.005, -0.002, 0.271, 0.135, 0, -0.074, -0.149, 0.426, 1], [0, -0.086, -0.104, 0.333, 0.685, 0.678, 0.68, 0.68, 0.68]], [[-0.017, -0.009, -0.156, -0.078, 0, -0.5, -1, -0.553, -0.106], [0, 0.183, 0.376, 0.135, 0.004, 0.002, 0.003, 0.003, 0.003]]]},
    'HD2_DM4FacialFuzz': {'dlaw': [-0.028, -0.042, -0.001, -0.027, -0.054, -0.077, -0.1, -0.131, -0.162],
        'dp_full': [0.586, 0.088, -0.051, -0.128, -0.15, -0.174, -0.209, -0.331, -0.449],
        'g_full': [[[-0.1, -0.097, -0.118, -0.059, 0, 0.097, 0.194, 0.597, 1], [-0.205, -0.083, 0.139, 0.264, 0.348, 0.481, 0.742, 1.004, 1.254]], [[-1, -0.91, -0.766, -0.383, 0, 0.081, 0.162, -0.074, -0.309], [-0.069, -0.008, -0.016, -0.025, 0.113, 0.171, 0.026, -0.031, -0.092]]],
        'dp_xover': [-0.4, -0.184, -0.1, -0.323, -0.491, -0.488, -0.489, -0.489, -0.489],
        'g_xover': [[[-0.135, -0.125, 0.06, 0.03, 0, 0.199, 0.399, 0.699, 1], [0, -0.209, 0.04, 0.627, 1.112, 1.101, 1.094, 1.085, 0.983]], [[-1, -0.955, -0.941, -0.47, 0, 0.026, 0.052, -0.084, -0.219], [0, -0.025, 0.215, 0.202, -0.005, 0.014, -0.022, -0.047, -0.064]]]},
    'HD2_DM4FuzzPi': {'dlaw': [-0.051, -0.116, -0.122, -0.13, -0.139, -0.151, -0.163, -0.189, -0.215],
        'dp_full': [0.27, -0.286, -0.237, -0.21, -0.211, -0.221, -0.258, -0.315, -0.37],
        'g_full': [[[-0.919, -0.772, -0.53, -0.265, 0, 0.379, 0.759, 0.879, 1], [-0.032, 0.116, 0.223, 0.282, 0.399, 0.513, 0.621, 0.711, 0.791]], [[-0.71, -0.509, -0.018, -0.009, 0, -0.036, -0.072, -0.536, -1], [-0.013, 0.008, -0.057, -0.094, 0.012, 0.131, 0.269, 0.005, -0.259]]],
        'dp_xover': [-0.314, -0.34, -0.177, -0.29, -0.408, -0.404, -0.405, -0.405, -0.405],
        'g_xover': [[[-1, -0.844, -0.164, -0.082, 0, 0.176, 0.351, 0.281, 0.211], [0, -0.135, 0.361, 0.894, 1.037, 1.054, 1.049, 1.051, 1.037]], [[0.068, -0.093, -1, -0.5, 0, -0.079, -0.157, -0.36, -0.563], [0, -0.041, 0.253, 0.136, -0.048, -0.039, -0.041, -0.041, -0.04]]]},
    'HD2_DM4HeavyDistortion': {'dlaw': [-0.096, -0.132, -0.156, -0.149, -0.141, -0.14, -0.139, -0.141, -0.142],
        'dp_full': [0.258, -0.427, -0.345, -0.3, -0.287, -0.289, -0.33, -0.473, -0.612],
        'g_full': [[[-1, -0.79, -0.641, -0.32, 0, 0.203, 0.407, 0.414, 0.421], [0.111, 0.285, 0.34, 0.375, 0.375, 0.455, 0.737, 0.876, 0.99]], [[0.424, 0.204, 0.003, 0.002, 0, 0.204, 0.407, 0.704, 1], [-0.025, -0.009, 0.007, 0.013, 0.02, -0.026, -0.197, -0.018, 0.16]]],
        'dp_xover': [-0.346, -0.403, -0.317, -0.42, -0.489, -0.489, -0.489, -0.489, -0.489],
        'g_xover': [[[-1, -0.754, 0.079, 0.039, 0, 0.111, 0.222, 0.148, 0.074], [0, -0.194, 0.059, 0.667, 0.996, 1, 0.999, 0.999, 0.999]], [[0.731, -1, 0.294, 0.147, 0, -0.085, -0.17, -0.146, -0.122], [0, -0.075, -0.174, -0.086, 0.013, 0.009, 0.01, 0.01, 0.01]]]},
    'HD2_DM4JetFuzz': {'dlaw': [-0.123, -0.127, -0.101, -0.114, -0.126, -0.134, -0.142, -0.144, -0.146],
        'dp_full': [0.252, -0.196, -0.2, -0.206, -0.056, 0.048, 0.024, -0.24, -0.504],
        'g_full': [[[-1, -0.633, -0.465, -0.232, 0, 0.137, 0.273, 0.335, 0.396], [-0.004, 0.055, 0.008, -0.009, -0.106, -0.023, 0.514, 0.778, 1.028]], [[0.4, -0.127, 0.678, 0.339, 0, 0.437, 0.874, 0.937, 1], [-0.004, -0.054, 0.063, 0.126, 0.08, -0.018, -0.238, -0.04, 0.159]]],
        'dp_xover': [-0.167, -0.197, -0.174, -0.196, -0.088, -0.1, -0.096, -0.097, -0.097],
        'g_xover': [[[-1, -0.463, 0.071, 0.035, 0, -0.051, -0.103, -0.054, -0.005], [0, 0.125, -0.007, 0.314, 0.958, 0.917, 0.929, 0.925, 0.927]], [[0.348, -0.878, -1, -0.5, 0, -0.055, -0.111, -0.139, -0.168], [0, 0.042, -0.124, -0.135, 0.017, 0.003, 0.007, 0.006, 0.006]]]},
    'HD2_DM4JumboFuzz': {'dlaw': [-0.109, -0.124, -0.132, -0.113, -0.094, -0.138, -0.182, -0.207, -0.232],
        'dp_full': [0.129, -0.43, -0.137, 0.021, 0.078, 0.037, -0.249, -0.332, -0.413],
        'g_full': [[[-0.344, -0.262, -0.143, -0.072, 0, 0.188, 0.377, 0.688, 1], [0.031, 0.205, 0.154, 0.131, 0.149, 0.277, 0.678, 0.754, 0.822]], [[-0.958, -0.775, -1, -0.5, 0, -0.037, -0.075, -0.361, -0.648], [-0.003, -0.108, -0.019, 0.027, 0.126, 0.157, 0.017, -0.015, -0.05]]],
        'dp_xover': [-0.523, -0.448, -0.334, -0.411, -0.589, -0.577, -0.58, -0.579, -0.58],
        'g_xover': [[[-0.433, -0.329, 0.019, 0.009, 0, 0.25, 0.5, 0.75, 1], [0, 0, 0.158, 0.451, 0.781, 0.767, 0.771, 0.77, 0.771]], [[-0.439, -0.555, -1, -0.5, 0, 0.066, 0.133, -0.144, -0.42], [0, -0.12, 0.194, 0.167, -0.039, -0.021, -0.027, -0.025, -0.026]]]},
    'HD2_DM4Line6Distortion': {'dlaw': [-0.282, -0.322, -0.294, -0.273, -0.253, -0.242, -0.231, -0.202, -0.172],
        'dp_full': [0.075, -0.413, -0.322, -0.274, -0.217, -0.2, -0.285, -0.371, -0.457],
        'g_full': [[[-1, -0.859, -0.517, -0.259, 0, 0.063, 0.126, 0.166, 0.206], [0.422, 0.505, 0.32, 0.222, 0.182, 0.227, 0.49, 0.663, 0.831]], [[0.25, -0.166, 0.395, 0.197, 0, 0.423, 0.847, 0.923, 1], [0.049, 0.069, 0.06, 0.055, 0.031, 0.007, -0.017, -0.044, -0.069]]],
        'dp_xover': [-0.519, -0.465, -0.368, -0.361, -0.418, -0.413, -0.414, -0.414, -0.414],
        'g_xover': [[[-1, -0.878, 0.138, 0.069, 0, 0.11, 0.221, 0.236, 0.252], [0, -0.026, 0.107, 0.362, 0.477, 0.481, 0.48, 0.481, 0.48]], [[0.176, -0.463, -1, -0.5, 0, -0.079, -0.157, -0.194, -0.23], [0, -0.147, -0.028, 0.032, -0.01, -0.003, -0.005, -0.004, -0.004]]]},
    'HD2_DM4Line6Drive': {'dlaw': [-0.153, -0.16, -0.171, -0.192, -0.212, -0.173, -0.134, -0.173, -0.212],
        'dp_full': [0.122, -0.368, -0.119, 0.016, -0.003, -0.093, -0.363, -0.442, -0.514],
        'g_full': [[[-0.026, -0.025, 0.004, 0.002, 0, 0.15, 0.3, 0.65, 1], [0.288, 0.352, 0.169, 0.074, 0.09, 0.257, 0.806, 1.084, 1.348]], [[-0.253, -0.157, 1, 0.5, 0, 0.252, 0.503, 0.169, -0.166], [0.044, 0.06, -0.1, -0.192, -0.085, 0.013, 0.084, 0.014, -0.06]]],
        'dp_xover': [-0.511, -0.437, -0.495, -0.597, -0.686, -0.684, -0.685, -0.684, -0.684],
        'g_xover': [[[-0.064, -0.062, 0.026, 0.013, 0, 0.26, 0.52, 0.76, 1], [0, 0.116, 0.323, 0.7, 1.05, 1.039, 1.043, 1.042, 1.042]], [[-0.208, -0.314, -0.84, -0.42, 0, 0.5, 1, 0.234, -0.531], [0, 0.095, 0.151, 0.086, -0.027, -0.021, -0.023, -0.022, -0.022]]]},
    'HD2_DM4OctaveFuzz': {'dlaw': [0.064, 0.117, -0.028, -0.11, -0.192, -0.202, -0.213, -0.203, -0.194],
        'dp_full': [-0.401, -0.124, -0.183, -0.216, -0.207, -0.203, -0.216, -0.307, -0.396],
        'g_full': [[[-1, -0.864, -0.515, -0.258, 0, 0.064, 0.129, 0.107, 0.085], [0.181, 0.366, 0.367, 0.372, 0.344, 0.407, 0.702, 0.867, 1.025]], [[0.57, -0.07, -1, -0.5, 0, 0.003, 0.005, -0.036, -0.077], [-0.063, -0.069, -0.121, -0.149, -0.136, -0.094, 0.026, 0.08, 0.131]]],
        'dp_xover': [-0.594, -0.419, -0.257, -0.281, -0.27, -0.272, -0.271, -0.272, -0.272],
        'g_xover': [[[-1, -0.901, 0.183, 0.091, 0, -0.044, -0.088, -0.026, 0.036], [0, -0.08, 0.17, 0.596, 0.907, 0.903, 0.904, 0.904, 0.904]], [[0.75, -1, -0.618, -0.309, 0, 0.309, 0.618, 0.544, 0.471], [0, -0.028, -0.134, -0.061, 0.014, 0.012, 0.012, 0.012, 0.012]]]},
    'HD2_DM4Overdrive': {'dlaw': [-0.033, -0.047, -0.01, -0.053, -0.095, -0.126, -0.158, -0.151, -0.143],
        'dp_full': [0.61, -0.034, -0.034, -0.037, -0.021, -0.063, -0.249, -0.351, -0.449],
        'g_full': [[[-0.422, -0.427, -0.415, -0.207, 0, 0.353, 0.706, 0.853, 1], [-0.288, -0.191, 0.132, 0.309, 0.48, 0.634, 0.751, 0.816, 0.87]], [[-0.68, -0.884, -0.952, -0.476, 0, -0.042, -0.084, -0.542, -1], [-0.026, 0.103, 0.044, 0.005, 0.134, 0.181, 0.02, -0.066, -0.155]]],
        'dp_xover': [-0.379, -0.27, -0.102, -0.242, -0.47, -0.457, -0.461, -0.46, -0.46],
        'g_xover': [[[-1, -0.961, -0.488, -0.244, 0, 0.4, 0.799, 0.836, 0.873], [0, -0.067, 0.227, 0.484, 0.545, 0.554, 0.551, 0.552, 0.552]], [[-0.253, -0.451, -0.937, -0.469, 0, -0.17, -0.34, -0.67, -1], [0, 0.083, 0.395, 0.275, -0.097, -0.069, -0.077, -0.075, -0.076]]]},
    'HD2_DM4Screamer': {'dlaw': [-0.039, -0.047, -0.056, -0.062, -0.068, -0.074, -0.08, -0.092, -0.104],
        'dp_full': [0.609, -0.312, -0.138, -0.046, -0.018, -0.079, -0.365, -0.428, -0.487],
        'g_full': [[[-0.783, -0.673, -0.069, -0.034, 0, 0.349, 0.698, 0.849, 1], [0.001, 0.088, 0.015, -0.024, -0.004, 0.069, 0.271, 0.279, 0.283]], [[-0.78, -0.791, -0.432, -0.216, 0, -0.123, -0.247, -0.623, -1], [-0.014, -0.047, 0.002, 0.027, 0.096, 0.118, 0.022, -0.003, -0.029]]],
        'dp_xover': [-0.398, -0.329, -0.226, -0.347, -0.514, -0.506, -0.508, -0.508, -0.508],
        'g_xover': [[[-0.916, -0.791, 0.548, 0.274, 0, 0.5, 1, 0.909, 0.818], [0, -0.047, 0.016, 0.172, 0.304, 0.301, 0.302, 0.301, 0.301]], [[-0.672, -0.739, -1, -0.5, 0, -0.093, -0.185, -0.378, -0.57], [0, -0.038, 0.107, 0.096, -0.02, -0.01, -0.013, -0.012, -0.012]]]},
    'HD2_DM4SubOctFuzz': {'dlaw': [-0.039, 0.002, -0.015, -0.06, -0.105, -0.102, -0.099, -0.129, -0.159],
        'dp_full': [0.404, -0.059, -0.163, -0.221, -0.24, -0.255, -0.269, -0.437, -0.596],
        'g_full': [[[-0.405, -0.448, -0.543, -0.272, 0, 0.246, 0.492, 0.746, 1], [-0.112, 0.079, 0.243, 0.333, 0.452, 0.563, 0.627, 0.639, 0.636]], [[-0.673, -0.777, -0.902, -0.451, 0, -0.112, -0.224, -0.612, -1], [-0.073, 0.058, 0.095, 0.107, 0.258, 0.289, -0.01, -0.16, -0.371]]],
        'dp_xover': [-0.409, -0.366, -0.164, -0.328, -0.533, -0.524, -0.526, -0.526, -0.526],
        'g_xover': [[[-0.407, -0.414, -0.424, -0.212, 0, 0.285, 0.57, 0.785, 1], [0, 0.016, 0.45, 0.854, 0.981, 0.929, 0.889, 0.863, 0.841]], [[-0.734, -0.823, -1, -0.5, 0, -0.13, -0.259, -0.588, -0.917], [0, 0.045, 0.493, 0.432, -0.056, -0.09, -0.147, -0.175, -0.204]]]},
    'HD2_DM4TubeDrive': {'dlaw': [0.026, 0.039, 0.046, 0.021, -0.003, -0.034, -0.065, -0.109, -0.153],
        'dp_full': [0.571, -0.289, -0.057, 0.069, 0.07, -0.006, -0.275, -0.338, -0.396],
        'g_full': [[[-0.267, -0.273, -0.16, -0.08, 0, 0.271, 0.541, 0.771, 1], [0.025, 0.19, 0.069, 0.007, 0.007, 0.115, 0.491, 0.537, 0.577]], [[-0.296, -0.431, -1, -0.5, 0, -0.019, -0.038, -0.187, -0.336], [-0.098, -0.097, 0.079, 0.175, 0.189, 0.148, -0.028, -0.004, 0.02]]],
        'dp_xover': [-0.408, -0.311, -0.273, -0.424, -0.556, -0.552, -0.553, -0.553, -0.553],
        'g_xover': [[[-0.308, -0.303, 0.084, 0.042, 0, 0.341, 0.682, 0.841, 1], [0, -0.13, 0.068, 0.368, 0.624, 0.617, 0.619, 0.619, 0.619]], [[-0.196, -0.427, -1, -0.5, 0, 0.111, 0.221, -0.018, -0.257], [0, 0.132, 0.21, 0.113, -0.017, -0.01, -0.012, -0.012, -0.012]]]},
    'HD2_DistDeezOneModMono': {'dlaw': [0, -0.002, 0.006, 0, -0.007, 0.006, 0.019, 0.009, 0],
        'dp_full': [0.734, 0.021, 0.004, -0.006, -0.009, -0.009, -0.002, -0.001, 0],
        'g_full': [[[-0.331, -0.294, -0.184, -0.092, 0, 0.079, 0.158, 0.579, 1], [-0.003, 0.269, 0.374, 0.438, 0.294, 0.221, 0.338, 0.574, 0.809]], [[-1, -0.885, -0.453, -0.227, 0, 0.097, 0.193, -0.256, -0.705], [0.027, 0.144, 0.024, -0.043, -0.012, 0.036, 0.119, 0.011, -0.098]]],
        'dp_xover': [-0.167, 0.001, 0.008, -0.02, -0.007, -0.01, -0.009, -0.009, -0.009],
        'g_xover': [[[-1, -0.876, -0.416, -0.208, 0, -0.081, -0.162, 0.288, 0.739], [0, -0.06, 0.059, 0.197, 0.287, 0.286, 0.286, 0.286, 0.286]], [[-0.149, -0.269, -0.704, -0.352, 0, -0.189, -0.379, -0.689, -1], [0, 0.039, 0.113, 0.066, -0.015, -0.01, -0.012, -0.011, -0.011]]]},
    'HD2_DistDeezOneVintageMono': {'dlaw': [-0.102, -0.113, -0.095, -0.117, -0.139, -0.128, -0.116, -0.137, -0.158],
        'dp_full': [0.426, -0.28, -0.242, -0.223, -0.202, -0.218, -0.327, -0.39, -0.451],
        'g_full': [[[-0.415, -0.365, -0.242, -0.121, 0, 0.017, 0.033, 0.517, 1], [-0.018, 0.177, 0.227, 0.257, 0.179, 0.129, 0.158, 0.368, 0.577]], [[-1, -0.837, -0.368, -0.184, 0, 0.376, 0.751, -0.042, -0.835], [0.003, 0.031, -0.027, -0.059, -0.065, -0.041, 0.058, 0.038, 0.017]]],
        'dp_xover': [-0.418, -0.369, -0.227, -0.322, -0.463, -0.455, -0.458, -0.457, -0.457],
        'g_xover': [[[-0.822, -0.771, 1, 0.5, 0, 0.221, 0.441, 0.377, 0.313], [0, -0.04, -0.072, 0.06, 0.211, 0.205, 0.207, 0.206, 0.206]], [[-0.132, -0.169, 0.393, 0.197, 0, -0.5, -1, -0.804, -0.609], [0, 0.056, 0.111, 0.081, 0.002, 0.007, 0.006, 0.006, 0.006]]]},
    'HD2_DistDerangedMasterMono': {'dlaw': [-0.423, 0.378, 0.187, 0.002, -0.184, -0.183, -0.182, -0.18, -0.177],
        'dp_full': [0.33, -0.506, -0.275, -0.149, -0.157, -0.234, -0.483, -0.522, -0.557],
        'g_full': [[[-1, 0.3, 0.195, 0.097, 0, 0.001, 0.003, 0.002, 0.002], [0.873, 0.518, 0.742, 0.865, 0.988, 1.083, 1.106, 0.994, 0.802]], [[-0.387, -1, -0.451, -0.225, 0, 0.054, 0.107, 0.053, -0.001], [0.276, -0.838, -0.494, -0.305, -0.077, 0.124, 0.262, 0.276, 0.252]]],
        'dp_xover': [-0.442, -0.336, -0.346, -0.466, -0.529, -0.53, -0.529, -0.53, -0.53],
        'g_xover': [[[-1, 0.204, 0.369, 0.184, 0, 0.046, 0.092, 0.046, 0], [0, 0.618, 0.844, 0.948, 1.018, 0.948, 0.899, 0.867, 0.838]], [[-0.333, -1, -0.38, -0.19, 0, 0.06, 0.12, 0.059, -0.002], [0, -1.036, -0.192, 0.073, 0.19, 0.172, 0.156, 0.146, 0.137]]]},
    'HD2_DistAmpegScramblerODMono': {'dlaw': [-0.048, -0.033, -0.029, -0.017, -0.004, 0.007, 0.019, -0.024, -0.067],
        'dp_full': [0.765, -0.091, -0.134, -0.16, -0.165, -0.199, -0.312, -0.446, -0.575],
        'g_full': [[[-0.315, -0.225, -0.151, -0.076, 0, 0.051, 0.101, 0.551, 1], [-0.152, -0.052, 0.077, 0.144, 0.287, 0.359, 0.256, 0.247, 0.233]], [[-0.508, -0.377, -0.295, -0.148, 0, -0.5, -1, -0.594, -0.188], [0.036, 0.099, 0.055, 0.032, 0.002, -0.01, 0.024, 0.005, -0.011]]],
        'dp_xover': [-0.353, -0.237, -0.258, -0.538, -0.541, -0.557, -0.552, -0.554, -0.553],
        'g_xover': [[[-0.206, -0.16, 0.265, 0.132, 0, 0.18, 0.36, 0.68, 1], [0, -0.21, 0.062, 0.349, 0.268, 0.292, 0.285, 0.287, 0.286]], [[-0.038, -0.023, -0.564, -0.282, 0, -0.5, -1, -0.251, 0.498], [0, 0.212, 0.276, 0.05, 0.014, 0.004, 0.007, 0.006, 0.006]]]},
    'HD2_DistZeroAmpBassDIMono': {'dlaw': [-0.08, -0.077, -0.09, -0.103, -0.115, -0.149, -0.183, -0.173, -0.163],
        'dp_full': [0.498, 0.164, -0.168, -0.349, -0.464, -0.484, -0.434, -0.49, -0.533],
        'g_full': [[[-0.044, -0.04, 0.093, 0.046, 0, 0.18, 0.36, 0.68, 1], [-0.285, -0.038, 0.091, 0.162, 0.137, 0.064, -0.018, 0.051, 0.112]], [[-0.128, -0.169, 0.028, 0.014, 0, 0.5, 1, 0.312, -0.375], [-0.074, -0.128, -0.074, -0.044, -0.049, -0.023, -0.089, -0.054, -0.024]]],
        'dp_xover': [-0.358, -0.115, -0.332, -0.511, -0.485, -0.387, -0.333, -0.294, -0.261],
        'g_xover': [[[-0.085, -0.099, 0.386, 0.193, 0, 0.5, 1, 0.504, 0.008], [0, -0.342, -0.323, 0.001, 0.001, 0, 0, 0, 0]], [[-0.061, -0.047, 0.074, 0.037, 0, -0.015, -0.03, -0.515, -1], [0, 0.067, -0.071, -0.077, -0.129, -0.015, 0, 0, 0]]]},
    'HD2_DistDhyanaDriveMono': {'dlaw': [-0.017, -0.072, -0.174, -0.132, -0.091, -0.096, -0.102, -0.112, -0.123],
        'dp_full': [0.664, -0.09, -0.066, -0.054, -0.048, -0.087, -0.246, -0.351, -0.452],
        'g_full': [[[-1, -0.571, 0.02, 0.01, 0, 0.041, 0.082, 0.091, 0.1], [-0.274, -0.302, -0.029, 0.116, 0.427, 0.673, 0.752, 0.622, 0.479]], [[0.558, -0.721, -0.359, -0.179, 0, 0.322, 0.643, 0.822, 1], [-0.012, 0.094, 0.029, -0.005, -0.055, -0.063, 0.036, 0.052, 0.068]]],
        'dp_xover': [-0.346, -0.302, -0.151, -0.252, -0.406, -0.398, -0.401, -0.4, -0.4],
        'g_xover': [[[-1, -0.672, 0.345, 0.173, 0, 0.167, 0.335, 0.274, 0.213], [0, -0.211, 0.197, 0.694, 0.851, 0.865, 0.861, 0.862, 0.861]], [[0.065, 0.647, 1, 0.5, 0, 0.176, 0.352, 0.261, 0.171], [0, 0.279, 0.011, -0.071, 0.034, 0.02, 0.024, 0.023, 0.023]]]},
    'HD2_DistHeirApparentMono': {'dlaw': [0.045, 0.055, 0.059, 0.04, 0.022, 0.026, 0.029, -0.04, -0.108],
        'dp_full': [0.853, -0.163, -0.041, 0.025, 0.001, -0.083, -0.317, -0.385, -0.447],
        'g_full': [[[-0.233, -0.187, -0.096, -0.048, 0, 0.097, 0.195, 0.597, 1], [-0.42, -0.08, 0.097, 0.198, 0.249, 0.349, 0.57, 0.556, 0.536]], [[-0.288, -0.297, -0.947, -0.473, 0, -0.5, -1, -0.509, -0.019], [0.006, -0.043, 0.069, 0.131, 0.098, 0.042, -0.071, -0.044, -0.014]]],
        'dp_xover': [-0.429, -0.259, -0.254, -0.444, -0.545, -0.546, -0.546, -0.546, -0.546],
        'g_xover': [[[-0.196, -0.151, 0.336, 0.168, 0, 0.124, 0.249, 0.624, 1], [0, -0.238, -0.168, 0.213, 0.48, 0.477, 0.478, 0.478, 0.478]], [[-0.238, -0.315, -0.481, -0.24, 0, -0.5, -1, -0.342, 0.316], [0, 0.03, 0.135, 0.048, 0.009, 0.008, 0.008, 0.008, 0.008]]]},
    'HD2_DistToneSovereignMono': {'dlaw': [-0.084, -0.086, -0.142, -0.143, -0.144, -0.154, -0.164, -0.219, -0.275],
        'dp_full': [0.444, -0.34, -0.056, 0.098, 0.083, -0.013, -0.311, -0.418, -0.519],
        'g_full': [[[-0.198, -0.148, -0.041, -0.021, 0, 0.055, 0.111, 0.555, 1], [-0.374, 0.129, 0.141, 0.151, 0.174, 0.27, 0.545, 0.503, 0.458]], [[-0.261, -0.205, -0.843, -0.422, 0, -0.5, -1, -0.503, -0.006], [-0.009, -0.038, 0.135, 0.233, 0.136, 0.032, -0.087, -0.057, -0.02]]],
        'dp_xover': [-0.471, -0.418, -0.433, -0.568, -0.659, -0.658, -0.658, -0.658, -0.658],
        'g_xover': [[[-0.111, -0.076, 0.383, 0.191, 0, 0.012, 0.023, 0.512, 1], [0, -0.1, -0.085, 0.211, 0.465, 0.459, 0.46, 0.46, 0.46]], [[-0.168, -0.124, 0.016, 0.008, 0, 0.5, 1, 0.471, -0.057], [0, -0.097, -0.199, -0.09, -0.002, -0.004, -0.003, -0.004, -0.003]]]},
    'HD2_DistAlpacaRougeMono': {'dlaw': [-0.02, -0.028, -0.05, -0.061, -0.072, -0.076, -0.08, -0.078, -0.076],
        'dp_full': [0.632, 0.144, 0.01, -0.063, -0.152, -0.227, -0.269, -0.371, -0.467],
        'g_full': [[[-0.929, -1, -0.706, -0.353, 0, 0.15, 0.3, 0.361, 0.421], [-0.052, 0.048, 0.13, 0.174, 0.253, 0.308, 0.304, 0.268, 0.229]], [[0.165, -0.525, -0.086, -0.043, 0, -0.019, -0.038, -0.519, -1], [-0.009, 0.013, 0.029, 0.037, 0.05, 0.038, -0.04, -0.045, -0.049]]],
        'dp_xover': [-0.353, -0.208, -0.124, -0.331, -0.498, -0.495, -0.496, -0.496, -0.496],
        'g_xover': [[[-1, -0.984, -0.123, -0.061, 0, 0.379, 0.758, 0.627, 0.497], [0, -0.012, 0.258, 0.498, 0.504, 0.517, 0.513, 0.514, 0.511]], [[0.119, 0.356, 1, 0.5, 0, 0.281, 0.562, 0.449, 0.335], [0, -0.041, -0.308, -0.145, 0.065, 0.056, 0.059, 0.058, 0.059]]]},
    'HD2_DistXenomorphFuzzMono': {'dlaw': [-0.258, -0.261, -0.243, -0.227, -0.212, -0.195, -0.177, -0.21, -0.243],
        'dp_full': [-0.011, -0.419, -0.449, -0.464, -0.382, -0.249, 0.007, -0.164, -0.338],
        'g_full': [[[-1, -0.437, -0.462, -0.231, 0, -0.022, -0.043, 0.166, 0.376], [0.057, 0.061, -0.041, -0.091, -0.048, 0.129, 0.641, 0.758, 0.864]], [[0.446, -0.8, -0.937, -0.468, 0, -0.45, -0.9, -0.95, -1], [0.008, -0.011, -0.111, -0.162, -0.193, -0.155, 0.055, 0.001, -0.052]]],
        'dp_xover': [-0.458, -0.436, -0.241, -0.202, -0.13, -0.134, -0.133, -0.133, -0.133],
        'g_xover': [[[-1, -0.157, 0.162, 0.081, 0, -0.028, -0.056, -0.015, 0.026], [0, -0.122, 0.255, 0.874, 1.236, 1.15, 1.097, 1.061, 1.03]], [[0.081, -1, -0.513, -0.257, 0, -0.048, -0.097, -0.025, 0.047], [0, -0.107, -0.352, -0.202, 0.047, 0.038, 0.046, 0.047, 0.05]]]},
    'HD2_DistLegendaryDriveMono': {'dlaw': [0.012, -0.038, -0.006, -0.06, -0.113, -0.139, -0.164, -0.125, -0.087],
        'dp_full': [-0.437, -0.082, -0.15, -0.189, -0.191, -0.227, -0.351, -0.376, -0.399],
        'g_full': [[[-0.976, -1, -0.384, -0.192, 0, 0.116, 0.232, 0.363, 0.493], [0.215, -0.095, -0.058, -0.038, 0.056, 0.161, 0.298, 0.418, 0.529]], [[0.225, 0.053, 0.743, 0.371, 0, 0.139, 0.278, 0.639, 1], [0.174, 0.208, 0.166, 0.145, 0.079, 0.041, 0.07, 0, -0.065]]],
        'dp_xover': [-0.596, -0.304, -0.318, -0.345, -0.396, -0.393, -0.394, -0.394, -0.394],
        'g_xover': [[[-0.795, -1, 0.709, 0.355, 0, 0.106, 0.213, 0.308, 0.402], [0, 0.057, 0.058, 0.269, 0.375, 0.377, 0.377, 0.377, 0.377]], [[0.543, 0.192, 1, 0.5, 0, -0.112, -0.224, -0.159, -0.094], [0, 0.177, 0.143, 0.024, -0.011, -0.015, -0.013, -0.014, -0.014]]]},
    'HD2_DistRamsHeadMono': {'dlaw': [-0.129, -0.08, -0.042, -0.087, -0.132, -0.109, -0.086, -0.11, -0.135],
        'dp_full': [0.223, -0.179, -0.24, -0.273, -0.235, -0.171, -0.049, -0.239, -0.428],
        'g_full': [[[-1, -0.305, -0.186, -0.093, 0, 0.022, 0.044, 0.078, 0.112], [0.102, 0.334, 0.164, 0.082, -0.115, -0.103, 0.447, 0.911, 1.367]], [[0.426, -1, -0.86, -0.43, 0, -0.137, -0.274, -0.258, -0.242], [-0.016, -0.056, -0.226, -0.316, -0.399, -0.392, -0.155, -0.039, 0.075]]],
        'dp_xover': [-0.34, -0.357, -0.158, -0.204, -0.166, -0.173, -0.171, -0.172, -0.171],
        'g_xover': [[[-1, 0.351, 0.626, 0.313, 0, 0.043, 0.086, 0.044, 0.001], [0, 0.178, 0.352, 0.557, 0.785, 0.779, 0.782, 0.781, 0.782]], [[-0.645, -1, -0.463, -0.232, 0, -0.026, -0.053, -0.016, 0.021], [0, -0.109, -0.381, -0.267, 0.097, 0.067, 0.075, 0.073, 0.074]]]},
    'HD2_DistHorizonDriveMono': {'dlaw': [-0.002, -0.072, -0.134, -0.142, -0.151, -0.144, -0.138, -0.153, -0.169],
        'dp_full': [0.386, -0.334, -0.159, -0.062, -0.027, -0.003, -0.01, -0.166, -0.32],
        'g_full': [[[-1, -0.599, -0.331, -0.166, 0, 0.036, 0.071, 0.104, 0.136], [-0.165, 0.06, 0.06, 0.069, -0.013, 0.052, 0.484, 0.714, 0.936]], [[0.79, -0.771, -1, -0.5, 0, 0.089, 0.179, 0.033, -0.113], [0.001, -0.055, -0.064, -0.067, -0.106, -0.112, -0.032, 0.001, 0.033]]],
        'dp_xover': [-0.31, -0.337, -0.216, -0.228, -0.211, -0.213, -0.213, -0.213, -0.213],
        'g_xover': [[[-1, -0.38, 0.38, 0.19, 0, -0.004, -0.008, -0.007, -0.007], [0, -0.137, -0.063, 0.231, 0.568, 0.554, 0.558, 0.557, 0.557]], [[-0.035, -0.909, -1, -0.5, 0, 0.022, 0.043, 0.043, 0.043], [0, -0.139, -0.219, -0.148, 0.007, -0.003, 0, -0.001, -0.001]]]},
    'HD2_DistSwedishChainsawMono': {'dlaw': [-0.128, -0.252, -0.274, -0.248, -0.221, -0.229, -0.237, -0.235, -0.232],
        'dp_full': [0.041, -0.425, -0.255, -0.16, -0.152, -0.154, -0.179, -0.188, -0.196],
        'g_full': [[[-1, 0.269, 0.152, 0.076, 0, 0.043, 0.085, 0.119, 0.152], [-0.147, 0.352, 0.447, 0.505, 0.386, 0.346, 0.486, 0.709, 0.906]], [[-0.38, -1, -0.555, -0.277, 0, -0.038, -0.076, -0.104, -0.132], [-0.023, 0.138, 0.027, -0.028, -0.28, -0.433, -0.257, 0.013, 0.357]]],
        'dp_xover': [-0.426, -0.399, -0.307, -0.326, -0.311, -0.314, -0.313, -0.313, -0.313],
        'g_xover': [[[-0.379, 1, 0.688, 0.344, 0, 0.006, 0.012, 0.025, 0.038], [0, 0.046, 0.427, 0.576, 0.58, 0.588, 0.586, 0.587, 0.586]], [[-1, -0.283, -0.14, -0.07, 0, 0.015, 0.029, 0.026, 0.022], [0, -0.139, -0.276, -0.174, 0.089, 0.07, 0.076, 0.074, 0.075]]]},
    'HD2_DistBallisticFuzzMono': {'dlaw': [-0.04, -0.071, -0.141, -0.138, -0.135, -0.133, -0.13, -0.138, -0.146],
        'dp_full': [0.204, -0.254, -0.293, -0.314, -0.245, -0.139, 0.052, -0.095, -0.245],
        'g_full': [[[-1, -0.665, -0.221, -0.11, 0, 0, 0, 0.023, 0.045], [-0.068, -0.164, 0.072, 0.205, 0.387, 0.626, 1.016, 1.362, 1.647]], [[0.283, -0.101, -1, -0.5, 0, -0.155, -0.31, -0.209, -0.107], [0.007, 0.068, -0.166, -0.289, -0.36, -0.295, 0.108, 0.102, 0.091]]],
        'dp_xover': [-0.455, -0.347, -0.169, -0.203, -0.18, -0.184, -0.183, -0.183, -0.183],
        'g_xover': [[[-1, -0.437, 0.359, 0.179, 0, 0.006, 0.013, 0.009, 0.004], [0, -0.082, 0.144, 0.69, 1.252, 1.231, 1.237, 1.235, 1.236]], [[-0.012, -0.792, -1, -0.5, 0, 0.013, 0.025, 0.027, 0.028], [0, -0.088, -0.288, -0.208, 0.041, 0.022, 0.028, 0.026, 0.027]]]},
    'HD2_DistPocketFuzzMono': {'dlaw': [-1.067, -0.07, -0.055, -0.101, -0.148, -0.132, -0.116, -0.131, -0.146],
        'dp_full': [0.083, -0.408, -0.237, -0.143, -0.125, -0.114, -0.122, -0.295, -0.464],
        'g_full': [[[-1, -0.256, -0.131, -0.066, 0, 0.009, 0.017, 0.035, 0.053], [1.211, 0.789, 0.856, 0.888, 1.011, 1.192, 1.532, 1.289, 1.039]], [[0.354, -1, -0.596, -0.298, 0, 0.113, 0.225, 0.266, 0.306], [-0.131, 0.068, -0.095, -0.178, -0.254, -0.213, 0.116, 0.237, 0.356]]],
        'dp_xover': [-0.463, -0.301, -0.235, -0.242, -0.246, -0.246, -0.246, -0.246, -0.246],
        'g_xover': [[[-1, -0.535, -0.002, -0.001, 0, 0.018, 0.036, 0.024, 0.012], [0, 0.256, 0.763, 1.039, 1.254, 1.186, 1.142, 1.112, 1.087]], [[0.536, -1, 0.059, 0.03, 0, 0.019, 0.039, -0.007, -0.053], [0, -0.059, -0.196, -0.126, 0.008, 0.033, 0.06, 0.075, 0.089]]]},
    'HD2_DistRatatouilleDistMono': {'dlaw': [0.129, 0.092, -0.059, -0.116, -0.174, -0.188, -0.203, -0.182, -0.16],
        'dp_full': [0.424, -0.33, -0.272, -0.241, -0.189, -0.151, -0.155, -0.235, -0.315],
        'g_full': [[[-1, -0.944, -0.424, -0.212, 0, 0.073, 0.147, 0.097, 0.048], [-0.234, -0.148, 0.16, 0.331, 0.502, 0.694, 0.947, 1.155, 1.346]], [[0.342, -0.326, 0.225, 0.113, 0, 0.279, 0.558, 0.779, 1], [-0.043, 0.199, 0.211, 0.218, 0.117, 0.017, -0.077, -0.051, -0.018]]],
        'dp_xover': [-0.427, -0.26, -0.16, -0.191, -0.199, -0.2, -0.2, -0.2, -0.2],
        'g_xover': [[[-1, -0.956, 0.002, 0.001, 0, 0.032, 0.064, 0.021, -0.022], [0, -0.062, 0.254, 0.727, 0.973, 0.978, 0.976, 0.977, 0.977]], [[0.48, -0.509, 1, 0.5, 0, -0.091, -0.182, -0.176, -0.171], [0, 0.177, 0.038, 0.016, -0.003, -0.002, -0.002, -0.002, -0.002]]]},
    'Line6BronzeMaster': {'dlaw': [-0.162, -0.29, -0.414, -0.311, -0.208, -0.196, -0.183, -0.202, -0.221],
        'dp_full': [-0.303, -0.176, -0.177, -0.187, -0.022, -0.014, -0.346, -0.377, -0.413],
        'g_full': [[[-1, -0.918, -0.685, -0.343, 0, 0.276, 0.552, 0.431, 0.31], [0.175, 0.114, 0.609, 0.87, 1.085, 0.862, 0.059, 0.062, 0]], [[-0.328, -0.234, -0.094, -0.047, 0, -0.269, -0.538, -0.769, -1], [0.091, 0.142, 0.145, 0.14, 0.069, -0.184, -0.22, -0.237, 0]]],
        'dp_xover': [-0.805, -0.522, -0.321, -0.646, -0.439, -0.447, -0.439, -0.44, -0.439],
        'g_xover': [[[-0.43, -0.422, -0.421, -0.211, 0, 0.5, 1, 0.99, 0.981], [0, 0.158, 0.658, 0.777, 0.491, 0.503, 0.495, 0.496, 0.495]], [[-1, -0.967, -0.966, -0.483, 0, -0.181, -0.362, -0.631, -0.9], [0, 0.222, 0.73, 0.026, -0.214, -0.219, -0.215, -0.216, -0.216]]]},
    'KillerZ': {'dlaw': [-0.107, -0.173, -0.169, -0.168, -0.167, -0.169, -0.171, -0.186, -0.202],
        'dp_full': [0.265, -0.332, -0.232, -0.178, -0.14, -0.123, -0.164, -0.315, -0.464],
        'g_full': [[[-1, -0.837, -0.737, -0.368, 0, 0.165, 0.329, 0.331, 0.333], [0.194, 0.44, 0.279, 0.196, 0.117, 0.167, 0.547, 0.753, 0.955]], [[0.27, 0.297, 0.119, 0.06, 0, 0.417, 0.833, 0.917, 1], [-0.023, -0.021, 0.018, 0.037, 0.064, 0.042, -0.098, -0.019, 0.058]]],
        'dp_xover': [-0.522, -0.459, -0.374, -0.353, -0.369, -0.366, -0.367, -0.367, -0.367],
        'g_xover': [[[-1, -0.777, -0.046, -0.023, 0, 0.061, 0.121, 0.111, 0.101], [0, -0.036, 0.038, 0.413, 0.724, 0.717, 0.719, 0.719, 0.719]], [[0.654, -1, -0.148, -0.074, 0, -0.389, -0.778, -0.563, -0.349], [0, -0.064, -0.078, -0.029, 0.004, 0.003, 0.004, 0.004, 0.004]]]},
    'HD2_DistVitalDistMono': {'dlaw': [-0.057, -0.168, -0.163, -0.134, -0.104, -0.128, -0.151, -0.15, -0.15],
        'dp_full': [0.417, -0.329, -0.231, -0.179, -0.087, -0.033, -0.08, -0.208, -0.338],
        'g_full': [[[-1, -0.374, 0.244, 0.122, 0, -0.057, -0.113, -0.118, -0.122], [-0.093, -0.089, 0.137, 0.259, 0.491, 0.711, 0.906, 1.091, 1.257]], [[0.205, -1, -0.871, -0.436, 0, -0.016, -0.032, -0.178, -0.324], [0.024, 0.012, -0.29, -0.454, -0.43, -0.311, 0.043, 0.172, 0.292]]],
        'dp_xover': [-0.421, -0.211, -0.109, -0.188, -0.204, -0.208, -0.207, -0.207, -0.207],
        'g_xover': [[[-1, -0.493, 0.753, 0.377, 0, 0.024, 0.048, -0.003, -0.053], [0, -0.021, 0.213, 0.567, 0.765, 0.795, 0.807, 0.807, 0.807]], [[-0.308, -0.872, -1, -0.5, 0, 0.185, 0.37, 0.206, 0.041], [0, -0.086, -0.275, -0.14, 0.079, 0.033, 0.021, 0.02, 0.021]]]},
    'HD2_DistPillarsMono': {'dlaw': [-0.113, -0.104, -0.106, -0.109, -0.111, -0.117, -0.122, -0.135, -0.148],
        'dp_full': [0.641, -0.331, -0.193, -0.121, -0.1, -0.164, -0.436, -0.49, -0.54],
        'g_full': [[[-0.35, -0.403, -0.205, -0.103, 0, 0.5, 1, 0.992, 0.984], [-0.036, 0.183, 0.127, 0.098, 0.1, 0.158, 0.355, 0.333, 0.309]], [[-0.481, -0.613, -1, -0.5, 0, 0.105, 0.21, -0.317, -0.845], [-0.054, -0.034, 0.05, 0.093, 0.129, 0.107, -0.06, -0.04, -0.02]]],
        'dp_xover': [-0.487, -0.063, 0.039, -0.178, -0.409, -0.4, -0.403, -0.402, -0.402],
        'g_xover': [[[-0.248, -0.233, 0.155, 0.078, 0, 0.5, 1, 0.865, 0.729], [0, 0.969, 0.118, 0.535, 0.781, 0.828, 0.865, 0.87, 0.87]], [[-0.051, -0.113, -1, -0.5, 0, -0.239, -0.477, 0.168, 0.814], [0, 0.365, 0.1, 0.094, -0.078, -0.097, -0.112, -0.114, -0.114]]]},
    'HD2_DistDarkDoveFuzzMono': {'dlaw': [-0.154, -0.137, -0.099, -0.128, -0.157, -0.166, -0.175, -0.152, -0.129],
        'dp_full': [0.24, -0.205, -0.245, -0.267, -0.2, -0.117, -0.004, -0.209, -0.414],
        'g_full': [[[-1, -0.658, -0.389, -0.195, 0, 0.124, 0.248, 0.323, 0.398], [0.041, 0.157, 0.087, 0.057, 0.005, 0.129, 0.698, 0.87, 1.014]], [[0.079, -0.356, -0.991, -0.495, 0, -0.5, -1, -0.868, -0.736], [0.03, 0.061, -0.09, -0.17, -0.184, -0.121, 0.126, 0.022, -0.08]]],
        'dp_xover': [-0.255, -0.275, -0.095, -0.171, -0.21, -0.211, -0.21, -0.21, -0.21],
        'g_xover': [[[-1, -0.52, 0.252, 0.126, 0, 0.059, 0.119, 0.072, 0.026], [0, 0.003, 0.104, 0.647, 1.235, 1.212, 1.219, 1.216, 1.197]], [[0.326, -1, -0.825, -0.412, 0, 0.026, 0.053, 0.172, 0.291], [0, -0.098, -0.166, -0.108, 0.019, 0.01, 0.013, 0.012, 0.017]]]},
    'HD2_DistPrizeDriveMono': {'dlaw': [-0.016, -0.032, -0.131, -0.073, -0.014, -0.011, -0.008, -0.009, -0.009],
        'dp_full': [0.831, -0.004, -0.013, -0.017, -0.012, -0.011, -0.019, -0.02, -0.022],
        'g_full': [[[-1, -0.737, -0.351, -0.175, 0, 0.332, 0.664, 0.712, 0.761], [-0.103, 0.047, 0.095, 0.124, 0.168, 0.247, 0.41, 0.484, 0.551]], [[-0.833, -0.419, 0.145, 0.072, 0, -0.249, -0.498, -0.749, -1], [-0.13, -0.182, -0.096, -0.053, 0.093, 0.182, 0.126, -0.019, -0.167]]],
        'dp_xover': [-0.167, -0.04, -0.008, -0.017, -0.015, -0.016, -0.016, -0.016, -0.016],
        'g_xover': [[[-1, -0.776, -0.251, -0.125, 0, 0.116, 0.232, 0.332, 0.432], [0, -0.255, 0.045, 0.374, 0.523, 0.528, 0.526, 0.527, 0.526]], [[0.25, -0.14, -1, -0.5, 0, 0.348, 0.697, 0.034, -0.629], [0, -0.044, 0.088, 0.051, -0.015, -0.012, -0.013, -0.012, -0.013]]]},
}
if MIX_SONE_K:
    for _n, _v in MIX_GAIN_P.items():
        _fc = MIX_FREQ[_n]
        if 'dlaw' in _v:
            MIX_LAWS[_n] = _p(MIX_LAWS[_n], _v['dlaw'])
        if 'dp_full' in _v:
            _fc['p_full'] = _p(_fc['p_full'], _v['dp_full'])
        if 'dp_xover' in _v:
            _fc['p_xover'] = _p(_fc.get('p_xover', MIX_P_XOVER), _v['dp_xover'])
        for _k in ('g_full', 'g_xover'):
            if _k in _v:
                _fc[_k] = [(a, [round(_s * x, 3) for x in b]) for a, b in _v[_k]]
# -- end MIX_GAIN_P
# Switches of the stock block that change its level by more than a player would put up with: every table above holds with
# them on, as a new block has them. 'off' maps the other settings (a digit a switch, in the order of 'knobs', 1 = on) to
# what they add: 'd' to D over the gain, 'e' to E with Freq on (E_HATS over the grid of MIX_FREQ's 'e'). The exponents stay.
MIX_SWITCH = {
    'HD2_DistClawthornDriveMono': {'knobs': ('ODLowBoost', 'Fuzz'), 'off': {
        '00': {'d': [-19.16, -15.66, -12.31, -9.5, -8.1, -6.13, -4.63, -3.79, -3.45],
            'e': [[0, 0.92, 2.76, 3.74, 4.82, 5.04, 3.38, 1.21, -0.03],
                  [0, 0.22, 1.4, 2.12, 2.83, 3.15, 2.47, 0.67, -0.01],
                  [0, 0.49, 1.28, 1.7, 2.06, 2.62, 3.67, 1.66, -0.04]]},
        '01': {'d': [-0.07, -0.2, -0.44, -0.61, -0.56, -0.34, -0.01, 0.31, 0.43],
            'e': [[0, 0.03, 0.02, 0.01, 0, -0.01, 0, 0, 0],
                  [0, 0.21, 0.44, 0.54, 0.65, 0.75, 0.78, 0.39, 0],
                  [0, 0.49, 0.89, 1.05, 1.2, 1.46, 1.96, 0.97, -0.02]]},
        '10': {'d': [-14.86, -10.73, -7.82, -5.07, -4.3, -3.34, -2.74, -2.35, -2.24],
            'e': [[0, 1.03, 2.85, 3.79, 4.84, 5.04, 3.38, 1.21, -0.03],
                  [0, -0.23, 1.0, 1.84, 2.61, 3.03, 2.47, 0.67, -0.02],
                  [0, -0.27, 0.33, 0.8, 1.13, 1.66, 2.6, 1.28, -0.03]]},
    }},
    'HD2_DistDeezOneModMono': {'knobs': ('Clipping',), 'off': {
        '0': {'d': [-2.35, -2.36, -2.45, -2.59, -2.82, -3.0, -3.34, -3.91, -4.41],
            'e': [[0, -0.39, -0.62, -0.68, -0.82, -0.7, 0.05, 0, 0.01],
                  [0, -0.14, -0.49, -0.67, -0.91, -0.83, 0.05, 0, 0.01],
                  [0, 0.02, -0.03, -0.08, -0.1, -0.19, -0.48, -0.89, -1.28]]},
    }},
    'HD2_DistPrizeDriveMono': {'knobs': ('Bass Cut',), 'off': {
        '0': {'d': [1.0, 1.24, 1.01, 0.22, 0.49, 0.22, -0.01, -0.11, -0.06],
            'e': [[0, -0.05, 0.08, 0.16, 0.25, 0, 0.03, 0, 0],
                  [0, 0.08, 0.8, 1.22, 1.71, 1.62, 0.05, 0, 0.01],
                  [0, -0.25, 0.01, 0.25, 0.4, 0.72, 1.43, 0.71, -0.01]]},
    }},
}
# -- end MIX_SWITCH
MIX_RISE = [math.sin(math.pi * min(k / 8, 0.5)) for k in range(9)]
MIX_NAMES = ('Mix', 'Blend')                           # Entry 3 name: Blend where the model has a Mix of its own
GAIN_KNOBS = ('Gain', 'Drive', 'Fuzz', 'Sustain', 'Grit', 'Dist')   # D's knob: the first of these the model has
GAIN_KNOB = {'HD2_DistToneSovereignMono': 'Gain 2', 'HD2_DistClawthornDriveMono': 'ODGain',   # else; None: D constant
             KILLER_Z: 'Dist'}                         # Killer Z's Gain is its Level
# Freq's "Off" end (as stock Low Cut, 19.9 Hz): the high-passes take type 0 (through) while Freq <= FREQ_ON, so the
# drive path is the stock block; above it they are the LR4 high-pass at Freq
FREQ_OFF, FREQ_ON = 19.9, 19.95
HP_TYPE, LP_TYPE, Q = 4, 3, 0.7071                     # LR4: two 2nd-order sections a side (patch_teemah)
# ... and the clean side's low-passes go to LP_OFF (through for the bass), so "Off" is no crossover in either Mode
# (Xover at 19.9 Hz would leave the clean side silent below Mix 100 %)
LP_OFF = 20000.0
LP_FREQ = ('expr', ('sel', ('gt', ('in',), FREQ_ON), ('const', LP_OFF), ('in',)))
N_KNOBS = 3
COST = 100
f2u = pt.f2u


def dly_secs(n):
    """0x2396's pid 1 for a delay of n samples: a quarter sample over n, so that rounding and truncating to whole
    samples both give n (the unit: whole samples, 2026-12-18). n >= 1: time 0 gives the whole list entry."""
    assert 1 <= n < DLY_BUF, n
    return (n + 0.25) / FS


def dly_inits(n):
    """0x2396's init pairs for n samples: the time, no feedback."""
    return [(1, f2u(dly_secs(n))), (2, f2u(-120.0))]


def dly_expr(n):
    """The Mix knob's writer of 0x2396's pid 1: dly_secs(n) whatever the knob (op 0x2a with both data words that
    constant, its test 0x40 never true for Mix in 0..1). The init record alone did not reach the unit for Prize Drive
    (2026-12-18: Mix 0 lagged 1024 samples, the whole list entry, i.e. time 0; Bitcrusher and 23 others gave
    DRY_ALIGN exactly); a writer reaches every member, as the mixer's own behind it shows."""
    s = dly_secs(n)
    return ('expr', ('sel', ('gt', ('in',), 2.0), ('const', s), ('const', s)))


def dly_record(b0):
    """A stock record of the delay primitive (DLY_PRIM), the first in composite order; its list entry is set by the
    caller (record word 19)."""
    ct = b0[0x10]
    for c in range(b0[0xf]):
        h = b0[ct + 7 * c: ct + 7 * c + 7]
        for k in range(h[2]):
            r = list(b0[h[3] + 20 * k: h[3] + 20 * k + 20])
            if r[6] == DLY_PRIM and r[4] == 0:
                return r
    raise SystemExit(f'no {DLY_PRIM:#x} member in Blob 0')


class Fw:
    """pmap.Firmware over the entries of an image in memory."""
    def __init__(self, e3, w4):
        self.e3, self.w4, self.b0 = kp.parse_entry3_full(e3), w4, eb.blob(w4, 0)

    blob = pmap.Firmware.blob
    comp = pmap.Firmware.comp


def _knobs(e, acc):
    if isinstance(e, dict):
        if 'knob' in e:
            acc.add(e['knob'])
        for v in e.values():
            _knobs(v, acc)
    return acc


def core_mono(info, rows=None):
    """Entry 3 names of the core mono distortions (HD2_Dist*Mono; the legacy ones are LEGACY). With rows (the name
    string indices that have a Static Model Table row, table1_names) only those: an HXtra build removes Xenomorph Fuzz
    Mono's row for NAM A2 Lite (preset_id 555), so the model is no longer reachable."""
    return tuple(m['name'] for m in info['models'] if m['name'].startswith('HD2_Dist') and m['name'].endswith('Mono')
                 and (rows is None or m['words'][2] in rows))


def candidates(info, rows=None):
    """Entry 3 names of every model patch_dist may build (SKIP included): the core mono distortions, then LEGACY, each as Entry 3 has it and, with rows, a Static Model Table row (core_mono)."""
    have = {m['name']: m for m in info['models']}
    rest = tuple(n for n in LEGACY if n in have and (rows is None or have[n]['words'][2] in rows))
    return core_mono(info, rows) + rest


def table1_names(e0):
    """Set of the name string indices in Entry 0's Static Model Table (Table 1), either unit."""
    fo, t1, cnt, _, _ = e0_tables(e0)
    return {struct.unpack_from('<I', e0, fo(t1 + 12 * i))[0] for i in range(cnt)}


def _level_terms(e, disp):
    """The Level knob's own terms in a gain writer's expression: ('curve', 9 values) for an op 0x3 curve on the
    knob, ('direct',) for the knob itself; through sums (0x14, 0x1b) and port 2 of the selects 0x2a, 0x2b (Wringer
    Fuzz, Ram's Head, Dark Dove: Level above 0.001 ? curve : -120 dB)."""
    if not isinstance(e, dict):
        return []
    if e.get('knob') == disp:
        return [('direct',)]
    op, ins = e.get('op'), e.get('ins', {})
    if op == '0x3' and ins.get('0', {}).get('knob') == disp:
        return [('curve', e['table'])]
    if op in ('0x14', '0x1b'):
        return _level_terms(ins.get('0'), disp) + _level_terms(ins.get('1'), disp)
    if op in ('0x2a', '0x2b'):
        return _level_terms(ins.get('2'), disp)
    return []


def plan_model(fw, m):
    """{'group', 'root', 'knobs', 'level', 'at'} of a model. Group 'mix': the stock root nested in a new composite
    with the crossover and the mixer around it (outer_members); 'level' = (Level's parameter slot, its curve shifted
    to 0 dB at its default, or None for a Level knob in dB with default 0), by which the dry signal follows Level, or
    None (LEVEL: no single Level knob). Group 'xover' (XOVER): its 'form', `at` the slot after which the filters go,
    'drive' the buffer the high-pass takes and 'clean' those the low-pass takes (build_xover). A model that does
    not fit: SystemExit."""
    r = pmap.model_report(fw, m)
    top = [c for c in r['chain'] if c['depth'] == 0]
    root = int(r['root'], 16)
    assert top[0]['type'] == 'in-port' and top[-1]['type'] == 'out-port', f"{m['name']}: ports"
    if m['name'] in XOVER:
        wet_in = top[0]['out']
        plan = {'group': 'xover', 'root': root, 'knobs': XOVER_KNOBS, 'level': None, 'form': XOVER[m['name']]}
        if XOVER[m['name']] == 'split':
            split = [c for c in top[1:-1] if c['in'] == wet_in and c['out'] != wet_in]
            if not split or len(split[0]['out']) != 1:
                raise SystemExit(f"{m['name']}: no member splits a drive path off the in-port's buffer")
            xp = dict(plan, at=split[0]['path'][0], drive=split[0]['out'], clean=wet_in)
        else:
            par = [c for c in top[1:-1] if c['in'] == wet_in]
            k = next((i for i, c in enumerate(par) if c['out'] == wet_in), None)
            clean = [b for c in par[:k] for b in c['out']] if k else []
            if (not k or par[k]['path'][0] != par[k - 1]['path'][0] + 1 or [c['path'][0] for c in par[:k]] !=
                    list(range(2, 2 + k)) or len(clean) != k or len(set(clean) | {wet_in[0]}) != k + 1):
                raise SystemExit(f"{m['name']}: not clean paths off the in-port's buffer and then a drive path in place")
            xp = dict(plan, at=par[k]['path'][0] - 1, drive=wet_in, clean=clean)
        if m['name'] not in XOVER_MIX:
            return xp
        base = dict(xp, knobs=ALL_KNOBS)
    else:
        base = {'group': 'mix', 'root': root, 'knobs': ALL_KNOBS, 'level': None, 'at': None}
    names = {p['name']: p['slot'] for p in m['params']}
    gname = GAIN_KNOB.get(m['name'], next((n for n in GAIN_KNOBS if n in names), None))
    plan = {**base,
            'gain': None if gname is None else names[gname], 'delta': MIX_DELTAS.get(m['name'], [MIX_DELTA] * 9), 'law': MIX_LAWS.get(m['name'], MIX_LAW)}
    if m['name'] in MIX_DELTAS:
        g = next(p for p in r['params'] if p['name'] == gname)
        assert g['min'] == 0.0 < g['max'], f"{m['name']}: measured D on {gname}, not a 0..max knob"
        plan['gain_max'] = g['max']                        # Bitcrusher's Gain 0..48: D's curves on Gain / 48
        plan['auto'] = True                                # auto gain: the wet signal lowered by D (mix_exprs)
        plan['gain_default'] = g['default'] / g['max']    # the mixer's init values (mix_init), on the 0..1 scale
        plan['freq'] = MIX_FREQ.get(m['name'])            # E and p with Freq on (mix_exprs)
        plan['balance'] = m['name'] in MIX_BALANCE
        bits = (plan['freq'] or {}).get('bits')
        if bits:                                           # Bitcrusher: E over BitDepth, read by the mixer
            b = next(p for p in r['params'] if p['name'] == bits['knob'])
            assert b['min'] <= 1.0 and MIX_BITS_TOP < b['max'] and b['default'] == MIX_BITS_TOP, \
                f"{m['name']}: {bits['knob']} {b['min']}..{b['max']}, default {b['default']}"
            plan['bits'] = b['slot']
        sw = MIX_SWITCH.get(m['name'])
        if sw:                                             # switches Auto-Gain reads (mix_exprs): bools (no range), on by default
            q = [next(p for p in r['params'] if p['name'] == n) for n in sw['knobs']]
            assert all((x['min'], x['max'], x['default']) == (0, 0, 1) for x in q), f"{m['name']}: {sw['knobs']} not switches, on by default"
            plan['switch'] = {'slots': [x['slot'] for x in q], 'off': sw['off']}
    lname = LEVEL.get(m['name'], LEVEL_KNOBS)
    if lname is None:
        return plan
    level = [p for p in r['params'] if p['name'] in ((lname,) if isinstance(lname, str) else lname)]
    if len(level) != 1:
        raise SystemExit(f"{m['name']}: no single Level knob ({[p['name'] for p in r['params']]})")
    lv = level[0]
    gain = [w for w in r['writes'] if w['type'] in GAIN and w['pid'] == 1 and lv['disp'] in _knobs(w['expr'], set())]
    terms = [t for w in gain for t in _level_terms(w['expr'], lv['disp'])]
    if len(gain) != 1 or len(terms) != 1:
        raise SystemExit(f"{m['name']}: Level reaches {len(gain)} gain members through {len(terms)} terms, not one")
    if terms[0][0] == 'curve':
        assert (lv['min'], lv['max']) == (0.0, 1.0), f"{m['name']}: Level is not a 0..1 knob"
        table = terms[0][1]
        if GAIN[gain[0]['type']] == 'lin':                 # the legacy models' 0x225: linear gain, its 9 points in dB
            ref = pt.curve_at(table, lv['default'])        # the dry gain interpolates it linearly as the unit does
            plan['level_lin'] = [round(v / ref, 6) + 0.0 for v in table]
            table, ref = [20 * math.log10(v) if v > 1e-6 else -120.0 for v in table], 20 * math.log10(ref)
        else:
            ref = pt.curve_at(table, lv['default'])
        plan['level'] = (lv['slot'], [v - ref for v in table])
    else:
        assert lv['min'] < 0.0 <= lv['max'] and lv['default'] == 0.0, f"{m['name']}: Level in dB, default not 0"
        plan['level'] = (lv['slot'], None)
    assert plan['gain'] != lv['slot'], f"{m['name']}: the gain knob is its Level"
    return plan


def _composite(b0, cid):
    """(header, [(record, inputs, outputs, init pairs, connection)]) of composite cid. A member's connection (record
    word 1 its length, word 2 its offset) is either none or, in every core mono distortion that has one (Alpaca Rouge,
    Bitcrusher, Clawthorn, KWB, Obsidian 7000, Pocket Fuzz, Swedish Chainsaw), the 3 words [2, offset of the next two,
    0] and those two words [id, 0]; it is returned as the two words. The ids are the composite's own (header word 0
    counts them), not member slots, so they are copied as they are."""
    ct = b0[0x10]
    h = b0[ct + 7 * (cid - 0x600000): ct + 7 * (cid - 0x600000) + 7]
    old = []
    for k in range(h[2]):
        r = list(b0[h[3] + 20 * k: h[3] + 20 * k + 20])
        assert r[2] == r[12] + 2 * r[11] or r[2] == max(r[8] + r[7], r[10] + r[9], r[12] + 2 * r[11]), \
            f'{cid:#x} member {k}: connection list not after its data'
        conn = None
        if r[1]:
            w = list(b0[r[2]: r[2] + 5])
            assert r[1] == 3 and w[0] == 2 and w[1] == r[2] + 3 and w[2] == 0, \
                f'{cid:#x} member {k}: connection {r[1]} words {w}, not the one form patch_dist copies'
            conn = w[3:5]
        old.append((r, list(b0[r[8]: r[8] + r[7]]), list(b0[r[10]: r[10] + r[9]]),
                    [tuple(b0[r[12] + 2 * j: r[12] + 2 * j + 2]) for j in range(r[11])], conn))
    return h, old


def build_xover(b0, root, plan, shift=0):
    """(members, slot map old -> new, {'hp': slots, 'lp': slots, 'mix': None, 'buffers': n, ..}) of group xover's
    new composite: the stock members and, right after slot plan['at'], HP on the drive buffer and LP on each clean
    one (XOVER: the splitter's drive output and the in-port's buffer, or the in-port's buffer that the drive path
    then takes in place and the buffers the clean paths wrote); no tap, no mixer."""
    h, old = _composite(b0, root)
    _, tmpl = _composite(b0, pt.STOCK_COMP + shift)         # Teemah!'s: in-port, 0x102, 0x80 records to copy
    assert [t[0][6] for t in tmpl][:2] == [0, 0x102] and tmpl[5][0][6] == 0x80
    assert old[0][0][4] == 4 and old[-1][0][4] == 8, f'{root:#x}: no in-port first and out-port last'
    assert all(o[0][4] not in (4, 8) for o in old[1:-1]), f'{root:#x}: a port inside'
    assert len(old[0][2]) == 1, f'{root:#x}: in-port writes {old[0][2]}: not mono'
    L = plan['at']
    assert 2 <= L <= len(old), f'{root:#x}: splitter slot {L}'
    wet_in = old[0][2][0]

    def prim(rec, ins, outs, init, typ=None, flags=0):
        r = list(rec)
        r[4], r[1], r[3] = flags, 0, 0
        if typ is not None:
            r[6] = typ
        return (r, ins, outs, init, None)                  # no connection, as Teemah!'s members

    def biquad(typ, buf, lp=False):
        typ = 0 if typ == HP_TYPE and FREQ <= FREQ_ON else typ
        f = LP_OFF if lp and FREQ <= FREQ_ON else FREQ
        return prim(tmpl[1][0], [buf], [buf], [(1, typ), (2, f2u(f)), (3, f2u(0.0)), (4, f2u(Q))])

    lp_t = LP_TYPE if MODE else 0
    drive, clean = plan['drive'], plan['clean']
    if plan['form'] == 'split':
        assert old[L - 1][2] == drive and old[L - 1][1] == clean == [wet_in], f'{root:#x}: splitter {old[L - 1][1:3]}'
    else:
        assert drive == [wet_in] and old[L][1] == old[L][2] == drive, f'{root:#x}: drive path {old[L][1:3]}'
    assert len(drive) == 1 and drive[0] not in clean and len(set(clean)) == len(clean), f'{root:#x}: {drive} {clean}'
    assert all(b < h[1] for b in drive + clean), f'{root:#x}: a buffer beyond its {h[1]}'
    mixed = 'mix' in plan['knobs']                         # XOVER_MIX: a dry path in buffer h[1] and a mixer
    dry = [h[1]] if mixed else []
    # the dry path starts with a low-pass from the in-port's buffer, not a copy: a tap of a buffer that a member then
    # works on in place carried its final, driven content on the unit (Rollout D3, Clawthorn Drive, 2026-11-20);
    # first in record order, before the high-passes work on that buffer
    lp_dry = []
    if mixed:
        a = biquad(lp_t, wet_in, True)
        lp_dry = [(a[0], [wet_in], dry, a[3], None), biquad(lp_t, dry[0], True)]
    new = lp_dry + [biquad(HP_TYPE, drive[0]) for _ in (0, 1)] + [biquad(lp_t, b, True) for b in clean for _ in (0, 1)]
    n, t = len(new), len(lp_dry)
    tail, port = [], old[-1:]
    if mixed:
        # a member with several inputs reads them as consecutive buffers from its first (every stock one does:
        # Minotaur's tap [0, 1] -> [3, 4], its mixer [2, 3, 4]): a mixer [2, 5] read buffer 3 on the unit, the driven
        # copy (mino1, mino2 2026-11-29: Mix 0 silent at Gain 0). So the wet output is copied to the buffer just below
        # the dry one (free after the stock members), and the 0x84 mixer and out-port take that one
        out = old[-1][1]
        w = h[1] - 1
        assert len(out) == 1 and out[0] != w, f'{root:#x}: out-port reads {out}'
        cp = prim(tmpl[0][0], [out[0]], [w], [], typ=0, flags=1)
        mix = prim(tmpl[5][0], [w, h[1]], [w], [(1, f2u(WET)), (2, f2u(DRY))], typ=0x84)
        mix[0][13], mix[0][14] = 2, 2                      # 0x84: DM 2, PM 2 (registry row 0x200340)
        dly = prim(dly_record(b0), dry, dry, dly_inits(1))  # the dry delay (DRY_ALIGN, per model) on its own list entry
        dly[0][19] = h[4] + 1
        tail = [cp, dly, mix]
        port = [(old[-1][0], [w], [], old[-1][3], old[-1][4])]
    members = old[:L] + new + old[L:-1] + tail + port
    smap = {s: s if s <= L else s + n + (len(tail) if s == len(old) else 0) for s in range(1, len(old) + 1)}
    slots = {'hp': (L + 1 + t, L + 2 + t), 'lp': tuple(range(L + 1, L + 1 + t)) + tuple(range(L + 3 + t, L + 1 + n)),
             'mix': len(old) + n + len(tail) - 1 if mixed else None, 'dly': len(old) + n + 1 if mixed else None,
             'buffers': h[1] + len(dry), 'head': h[0],
             'list': ([list(b0[h[5] + 4 * k: h[5] + 4 * k + 4]) for k in range(h[4])] + [[h[4] + 1, 1, 0, DLY_BUF]]
                      if mixed else (h[4], h[5]))}
    assert len(members) == len(old) + n + len(tail) and all(members[s - 1][0][6] == 0x102 for s in slots['hp'] + slots['lp'])
    assert not mixed or (members[slots['mix'] - 1][0][6] == 0x84 and members[L][1:3] == ([wet_in], dry)
                         and members[slots['dly'] - 1][0][6] == DLY_PRIM)
    return members, smap, slots


S, HP, LP, DLY, MIX = 5, (3, 4), (6, 7), 8, 9          # group mix: slots of the outer composite (outer_members)
# A writer's data is {path, pid, kind}: kind 1 a parameter, 0 a switch of a composite (header word 0 counts them; a
# member's connection names one); an init record's word 3 is 1 for a parameter, 2 for a switch. Clawthorn Drive (Low
# Boost) and Bitcrusher (Low Cut, High Cut off) switch members of their stock root this way.
SWITCH, SWITCH_PIN = 0, 2


def sub_record(b0, cid):
    """Record words 13..18 of a member that is composite cid: DM (+1 per list entry), PM, word 15 (+ each list
    entry's word 3), 1 instance, its member count and list count, the counts of nested composites added (38 of the
    46 stock sub-composite members; the others are 2-member placeholders and two lists whose entries have word 1 = 16).
    A record that copied a 0x6000c2 member's words left the model silent on the unit (2026-11-22)."""
    ct = b0[0x10]
    h = b0[ct + 7 * (cid - 0x600000): ct + 7 * (cid - 0x600000) + 7]
    rs = [b0[h[3] + 20 * k: h[3] + 20 * k + 20] for k in range(h[2])]
    lst = [b0[h[5] + 4 * k: h[5] + 4 * k + 4] for k in range(h[4])]
    if any(e[1] != 1 for e in lst):
        raise SystemExit(f'{cid:#x}: list {lst}: record words unknown for that form')
    sub = [r for r in rs if r[4] == 0 and 0x600000 <= r[6] < 0x700000]
    return [sum(r[13] for r in rs) + h[4], sum(r[14] for r in rs), sum(r[15] for r in rs) + sum(e[3] for e in lst),
            1 + sum(r[16] for r in sub), len(rs) + sum(r[17] for r in sub), h[4] + sum(r[18] for r in sub)]


def outer_members(b0, root, shift=0):
    """Members of group mix's new composite around stock root `root` (Teemah! test build D's layout, its stock
    members now the one composite member at slot S): 1 in-port -> [0], 2 tap [0] -> [1], 3, 4 HP on [0], 5 the
    stock root [0] -> [0], 6, 7 LP on [1], 8 the dry delay 0x2396 on [1] (list entry 1, DRY_ALIGN), 9 0x84 [wet 0,
    dry 1] -> [0], 10 out-port [0]. The stock root stays as
    it is, with its own buffers, taps and connections, so nothing it does reaches the dry buffer: on the unit
    Thrifter Fuzz and Screamer lost the dry path and Pocket Fuzz's followed the high-pass while their members shared
    one composite with it (2026-11-22, measured: dry 0 dB flat, Xover an LR4 low-pass, off -58 dB)."""
    _, old = _composite(b0, root)
    _, tmpl = _composite(b0, pt.STOCK_COMP + shift)  # Teemah!: in-port, 0x102, 0x6000c2, .., 0x80, out-port
    assert [t[0][6] for t in tmpl][:3] == [0, 0x102, 0x6000c2 + shift] and tmpl[5][0][6] == 0x80
    assert old[0][0][4] == 4 and old[-1][0][4] == 8, f'{root:#x}: no in-port first and out-port last'
    assert len(old[0][2]) == 1 and len(old[-1][1]) == 1, f'{root:#x}: not mono'

    def prim(rec, ins, outs, init, typ=None, flags=0):
        r = list(rec)
        r[4], r[1], r[3] = flags, 0, 0
        if typ is not None:
            r[6] = typ
        return (r, ins, outs, init, None)                  # no connection, as Teemah!'s members

    def biquad(typ, buf, lp=False):
        typ = 0 if typ == HP_TYPE and FREQ <= FREQ_ON else typ
        f = LP_OFF if lp and FREQ <= FREQ_ON else FREQ
        return prim(tmpl[1][0], [buf], [buf], [(1, typ), (2, f2u(f)), (3, f2u(0.0)), (4, f2u(Q))])

    lp_t = LP_TYPE if MODE else 0
    nest = prim(tmpl[2][0], [0], [0], [], typ=root)
    nest[0][13:19] = sub_record(b0, root)
    mix = prim(tmpl[5][0], [0, 1], [0], [(1, f2u(WET)), (2, f2u(DRY))], typ=0x84)
    mix[0][13], mix[0][14] = 2, 2                          # 0x84: DM 2, PM 2 (registry row 0x200340)
    dly = prim(dly_record(b0), [1], [1], dly_inits(1))      # per model: DRY_ALIGN
    dly[0][19] = 1                                         # the outer composite's list entry 1 (mix_slots['list'])
    members = [(old[0][0], [], [0], old[0][3], None), prim(tmpl[0][0], [0], [1], [], typ=0, flags=1),
               biquad(HP_TYPE, 0), biquad(HP_TYPE, 0), nest, biquad(lp_t, 1, True), biquad(lp_t, 1, True), dly, mix,
               (old[-1][0], [0], [], old[-1][3], None)]
    assert members[S - 1][0][6] == root and members[MIX - 1][0][6] == 0x84 and members[DLY - 1][0][6] == DLY_PRIM
    assert all(members[k - 1][0][6] == 0x102 for k in HP + LP)
    return members


def f_row(pm, off):
    """Words 2..7 of the table F row for the map at pm offset `off`: its own s12, s13, nF, s14, s15, s16 + s17 plus
    the same words of each of its own filled F rows (148 rows in 74 stock model blobs; only the app harnesses, filled
    at run time, differ). A row of the map's own words alone left Minotaur, with three nested maps under the stock
    one, silent and hung the unit (2026-11-22)."""
    h = pm[off: off + 24]
    w = [h[12], h[13], h[23], h[14], h[15], h[16] + h[17]]
    for k in range(h[23]):
        r = pm[h[10] + 8 * k: h[10] + 8 * k + 8]
        if r[0]:
            w = [a + b for a, b in zip(w, r[2:8])]
    return w


def nest_blob(blob, outer_id):
    """Model blob `blob` (patch_teemah.Blob) one level down, in the stock form of a nested composite (Teemah!'s
    drive at slot 3): the root on outer_id with one child, slot S, holding the stock children; every stock member
    path (k, ..) -> (S, k, ..), init records, writers and listeners (Blob.listener_keys) of all maps included; the
    stock map, shifted by the new root map's 24-word header, the nested map of table F's first row; a new root map with an input per stock knob
    (stock node order and Entry 3 indices kept) written on to (S,) pid slot, a hidden one (Bronze Master's Smart:
    no state, writes nothing) kept as its stock node without edges; init records (S,) slot with the knob defaults;
    sub-bindings (S, ..) -> (1, ..). Writers to the root's switches and their init records go to (S,), the stock
    root that holds the switched members (SWITCH; the stock App harness writes the switches of its child
    composites the same way)."""
    old = list(blob.pm)
    writers = list(blob.writer_data())
    listeners = list(blob.listener_keys())                 # Horizon Drive's gate hears its follower, member (7,)
    member = {old[d] for d in writers + listeners} | {r[0] for r in blob.pins} | {p for p, _ in blob.sub}
    moved = {}
    for w in sorted(member):
        p = blob.path(w)
        if p != (0,):
            moved[w] = blob.add(len(p) + 1, S, *p)
    D = 24
    nested = list(old)

    def shift(base):                                       # pm-relative offsets of a map and its nested maps
        for k in (0, 2, 4, 6, 8, 10):
            nested[base + k] += D
        for k in range(old[base + 18]):
            nested[old[base] + 10 * k] += D
        for k in range(old[base + 19]):
            nested[old[base + 2] + 6 * k] += D
        f = old[base + 10]
        for k in range(old[base + 23]):
            if old[f + 8 * k]:
                nested[f + 8 * k] += D
                shift(old[f + 8 * k])
    shift(0)
    switches = []                                          # writers to the root's switches: on to the stock root
    for d in writers:
        if blob.path(old[d]) == (0,):
            assert old[d + 2] == SWITCH, f'a writer to the root with kind {old[d + 2]}, not a switch'
            switches.append(d)
        else:
            nested[d] = moved[old[d]]
    for d in listeners:                                    # left at (7,) the gate heard the outer low-pass: never
        nested[d] = moved[old[d]]
    blob.reloc = [(t, r, o + D if r == 'pm' else o) for t, r, o in blob.reloc]
    frow = [D, 0] + f_row(old, 0)
    a, dn, ne = old[0], old[21], old[22]
    drows = [old[old[6] + 4 * k: old[6] + 4 * k + 4] for k in range(dn)]
    erows = [old[old[8] + 4 * k: old[8] + 4 * k + 4] for k in range(ne)]
    slot_of = {r[0]: r[2] for r in drows}
    pm = [0] * D + nested
    sp = blob.add(1, S)
    for d in switches:
        pm[D + d] = sp
    nodes, ct, new_id = [], [], {}
    for r in erows:                                        # an input and its writer per stock input, node order
        n = old[a + 10 * r[0]: a + 10 * r[0] + 10]
        assert n[8] == 1 and r[0] in slot_of, f'E row {r}: not an input with a slot'
        data = len(pm)
        pm += [sp, slot_of[r[0]], 1]
        i = new_id[r[0]] = len(nodes)
        nodes.append([data, 0, i, n[3], 1, 2, 0, 0, 1, 0])
        nodes.append([data, 0, i + 1, 1, 0, 3, 3, 3, 0, 0])
        ct.append([i, i + 1, 0, 0])
        blob.reloc.append((1, 'pm', data))
    for r in drows:                                        # a hidden knob: its stock node, no edges
        if r[0] not in new_id:
            assert r[2] >= pt.HIDDEN_SLOT, f'D row {r}: a shown knob without an input node'
            n = old[a + 10 * r[0]: a + 10 * r[0] + 10]
            new_id[r[0]] = len(nodes)
            nodes.append([n[0] + D, 0, len(nodes)] + n[3:])
    dt = [[new_id[r[0]], r[1], r[2], 0] for r in drows]
    et = [[new_id[r[0]], r[1], r[2], 0] for r in erows]
    pm[0] = len(pm); pm += [w for r in nodes for w in r]
    pm[2] = len(pm)
    pm[4] = len(pm); pm += [w for r in ct for w in r]
    pm[6] = len(pm); pm += [w for r in dt for w in r]
    pm[8] = len(pm); pm += [w for r in et for w in r]
    pm[10] = len(pm); pm += frow
    pm[18:24] = [len(nodes), 0, len(ct), len(dt), len(et), 1]
    pm[12:18] = patch_comp.pmap_sizes(pm)
    blob.pm = pm
    for r in blob.pins:
        if r[0] in moved:
            r[0] = moved[r[0]]
        elif blob.path(r[0]) == (0,) and r[3] == SWITCH_PIN:  # the root's switch inits go with its switches
            r[0] = sp
    shown = {slot_of[r[0]] for r in erows}
    for r in [r for r in blob.pins if blob.path(r[0]) == (0,) and r[1] in shown]:
        blob.pins.append([sp, r[1], r[2], 1])
        blob.reloc.append((1, 'pins', 4 * (len(blob.pins) - 1)))
    new_sub = [[sp, blob.add(1, 1)]]
    for p, q in blob.sub:
        pos = blob.path(q)
        new_sub.append([moved[p], blob.add(len(pos) + 1, 1, *pos)])
    blob.sub = new_sub
    blob.root = [blob.root[0], outer_id, [[S, 0xffffffff, blob.root[2]]]]


def append_composites(b0, composites, blob0_max=kp.SHARC_BLOB0_MAX_WORDS):
    """Blob 0 with one copy of the composite table, len(composites) entries longer, and the new composites after it;
    composites = [(members, n_buf, header word 0, (header words 4, 5))], members as _composite's (a connection is
    written after the member's init, its offset word pointing at its two words). Header words 4/5 are the stock
    root's list (count, offset; 4 words an entry) that members name by record word 19 (1..count): the new header
    points at the stock list, which stays where it is. A build that wrote 0 there left Megaphone's member 0x2396
    naming entry 1 of an empty list ([1, 1, 0, 0xbc00] in stock) and hung the unit after a run of model changes
    (2026-11-21). In place of (count, offset) a list of 4-word entries [index 1.., 1, 0, words] gives the composite
    a list of its own, written after its members (the dry delay's buffer, DRY_ALIGN). Returns (Blob 0, [new
    composite ids])."""
    b0 = list(b0)
    n_comp, ctab = b0[0xf], b0[0x10]
    new_ctab = len(b0)
    b0.extend(b0[ctab: ctab + 7 * n_comp])
    hdrs = len(b0)
    b0.extend([0] * (7 * len(composites)))
    ids = []
    for c, (members, n_buf, head, lst) in enumerate(composites):
        entries = None
        if isinstance(lst, list):                          # [[index, 1, 0, words], ..]: entries to write
            entries = lst
            assert [e[0] for e in entries] == list(range(1, len(entries) + 1)), f'composite {c}: list {entries}'
            n_list, list_off = len(entries), None
        else:
            n_list, list_off = lst
        mem_off = len(b0)
        b0.extend([0] * (20 * len(members)))
        for k, (rec, ins, outs, init, conn) in enumerate(members):
            r = list(rec)
            r[0] = r[5] = k
            r[7], r[8] = len(ins), len(b0); b0.extend(ins)
            r[9], r[10] = len(outs), len(b0); b0.extend(outs)
            r[11], r[12] = len(init), len(b0); b0.extend(w for p in init for w in p)
            r[1], r[2] = (3 if conn else 0), len(b0)
            if conn:
                b0.extend([2, len(b0) + 3, 0] + list(conn))
            if not ins:
                r[8] = r[10]
            b0[mem_off + 20 * k: mem_off + 20 * k + 20] = r
        refs = max(rec[19] for rec, *_ in members)
        assert refs <= n_list, f'composite {c}: a member names list entry {refs} of {n_list}'
        if entries is not None:                            # a list of its own, written after the members
            list_off = len(b0)
            b0.extend(w for e in entries for w in e)
        b0[hdrs + 7 * c: hdrs + 7 * c + 7] = [head, n_buf, len(members), mem_off, n_list,
                                              list_off if n_list else len(b0), 0]
        ids.append(0x600000 + n_comp + c)
    b0[0xf], b0[0x10] = n_comp + len(composites), new_ctab
    err = kp.sharc_blob0_check(b0, blob0_max)
    if err is not None:
        raise SystemExit(f'the SHARC would refuse this Blob 0 ({len(b0)} words): {err}')
    return b0, ids


def mode_meta(e3, disp=pt.MODE_NAME, short=pt.MODE_NAME):
    """Entry 3 with the Mode list's meta table appended once, for every model's Mode record. (Entry 3, offset, S)"""
    e3 = bytearray(e3)
    _, _, _, S = patch_comp.e3_strings(e3)
    keys = ['displayName', 'displayNameShort', 'displayType', 'list', disp, short]
    keys += [n for pair in MODE_NAMES for n in pair]
    keys += [str(k) for k in range(len(pt.D_MODE_LABELS))] + list(pt.D_MODE_LABELS)
    missing = [s for s in keys if s not in S]
    assert not missing, f'Entry 3 lacks the strings {missing}'
    e3 += bytes((-len(e3)) % 4)
    meta = [('displayName', disp), ('displayNameShort', short)]
    meta += [(str(k), v) for k, v in enumerate(pt.D_MODE_LABELS)] + [('displayType', 'list')]
    off = len(e3)
    e3 += b''.join(struct.pack('<3I', S[k], 7, S[v]) for k, v in meta)
    struct.pack_into('<I', e3, 8, len(e3))
    return bytes(e3), (off, len(meta)), S


def freq_meta(e3):
    """Entry 3 with the Freq knob's meta table appended once: Auto Filter Frequency's (displayType hz, its short name)
    and valueMinString "Off", as stock Low Cut knobs show their 19.9 Hz end. (Entry 3, (offset, count))"""
    e3 = bytearray(e3)
    _, _, _, S = patch_comp.e3_strings(e3)
    assert {'valueMinString', 'Off'} <= set(S), 'Entry 3 lacks valueMinString or Off'
    src = kp.find_model(kp.parse_entry3_full(bytes(e3)), pt.FREQ_SRC[0])
    j = [p['name'] for p in src['params']].index(pt.FREQ_SRC[1])
    n, off = struct.unpack_from('<2I', e3, src['words'][11] + 32 * j)
    rows = bytes(e3[off: off + 12 * n])
    assert all(struct.unpack_from('<3I', rows, 12 * k)[0] != S['valueMinString'] for k in range(n))
    e3 += bytes((-len(e3)) % 4)
    at = len(e3)
    e3 += rows + struct.pack('<3I', S['valueMinString'], 7, S['Off'])
    struct.pack_into('<I', e3, 8, len(e3))
    return bytes(e3), (at, n + 1)


def e3_add_params(e3, model_name, meta, S, knobs=ALL_KNOBS, mode_names=MODE_NAMES[0], fmeta=None, state=STOMP_DEV['STATE']):
    """Entry 3 with Freq, Mode and Mix (those of `knobs`, in their order, on consecutive slots; Mode named
    mode_names) added to model_name's parameters (at insert_at: before a hidden one on a slot from HIDDEN_SLOT, so
    the shown ones stay first) and appended to its states, its tables copied once (patch_comp.e3_add_knobs's layout);
    records as patch_teemah.e3_add_param / e3_add_list write them; state: the unit's state word (the device block's STATE)
    for Mode's new state record. Returns (Entry 3, first new slot)."""
    assert knobs in (ALL_KNOBS, XOVER_KNOBS)
    e3 = bytearray(e3)
    info = kp.parse_entry3_full(bytes(e3))
    m = kp.find_model(info, model_name)
    assert m['name'] == model_name
    d = list(m['words'])
    n_par, n_st = d[7], d[6]
    old = [p['slot'] for p in m['params']]
    at = insert_at(m['params'])
    assert n_par == len(old) and old == sorted(set(old)), f'{model_name}: parameters not one per slot'
    assert n_st in (n_par, at), f'{model_name}: {n_st} states for {n_par} parameters, not one each but hidden ones'
    first = old[at - 1] + 1                                 # slot ids may have gaps (252 stock models): after the last
    mix_name = mix_name_of(m)
    new = [n for n in (pt.FREQ_SRC[1], mix_name, mode_names[0])]
    assert not {p['name'] for p in m['params']} & set(new), f'{model_name} has {new} already'
    params, states = [], []
    floats = {'freq': pt.FREQ_SRC + (FREQ, None), 'mix': pt.MIX_SRC + (MIX_DEFAULT, None)}
    n_new = len(knobs)
    meta_off, n_meta = meta
    for k, x in enumerate(knobs):
        if x == 'mode':
            params.append(struct.pack('<5I3i', n_meta, meta_off, S[mode_names[0]], 2, first + k, 0,
                                      len(pt.D_MODE_LABELS) - 1, MODE))
            states.append(struct.pack('<5I', 0, state, S[mode_names[1]], 2, n_st + k))
            continue
        src_model, src_param, dflt, top = floats[x]
        src = kp.find_model(info, src_model)
        j = [p['name'] for p in src['params']].index(src_param)
        prec = list(struct.unpack_from('<8I', e3, src['words'][11] + 32 * j))
        srec = list(struct.unpack_from('<5I', e3, src['words'][10] + 20 * j))
        assert prec[3] == 3 and srec[3] == 3 and srec[4] == j, f'{src_model}.{src_param} is not a float of state {j}'
        prec[4], prec[7] = first + k, f2u(dflt)
        if src_param == pt.FREQ_SRC[1] and fmeta is not None:     # the "Off" end below Auto Filter's 20 Hz
            prec[0], prec[1], prec[5] = fmeta[1], fmeta[0], f2u(FREQ_OFF)
        if top is not None:
            prec[6] = f2u(top)
        if src_param == pt.MIX_SRC[1] and mix_name != src_param:
            prec[2] = S[mix_name]
        srec[4] = n_st + k
        params.append(struct.pack('<8I', *prec))
        states.append(struct.pack('<5I', *srec))
    e3 += bytes((-len(e3)) % 4)
    d[10] = len(e3)
    e3 += bytes(e3[m['words'][10]: m['words'][10] + 20 * n_st]) + b''.join(states)
    d[11] = len(e3)
    po = m['words'][11]
    e3 += bytes(e3[po: po + 32 * at]) + b''.join(params) + bytes(e3[po + 32 * at: po + 32 * n_par])
    d[6], d[7] = n_st + n_new, n_par + n_new
    struct.pack_into('<14I', e3, m['off'], *d)
    struct.pack_into('<I', e3, 8, len(e3))
    return bytes(e3), first


def mix_name_of(m):
    """The Mix knob's Entry 3 name for model m: Mix, or Blend where m has a Mix of its own (Megaphone, Bitcrusher)."""
    have = {p['name'] for p in m['params']}
    return next(n for n in MIX_NAMES if n not in have)


def _sum(terms):
    """('add', ..) of the trees `terms`, left to right."""
    out = terms[0]
    for x in terms[1:]:
        out = ('add', out, x)
    return out


# Global Setting Auto-Gain (src/m4/dist_xover.s, src/sharc/dist_xover.asm): the DSP posts 1.0 on this message key while it
# is On, 0 while Off; every auto mixer's wet gain takes it in an op 0x2 node and adds -D, E and Bitcrusher's BitDepth term
# only while it is 1. A reader holds 0 until a post, so a block nothing has posted to is Off: the stock block's level at
# Mix 100 %, whatever its Gain, Freq and BitDepth.
# Stock keys are (1, odd 13..111, 0 or 1) (docs/research/sharc/model-blobs.md, Messages)
AG_KEY = (1, 201, 1)
# The Floor's way (hidden_ag): a hidden float parameter, 0.0 Off (its default), 1.0 On, last in the model's list behind a
# stock Smart (slot 10000). Not saved, not shown, not counted in a block's parameters, so blocks and presets stay the
# Stomp's. Its name is an Entry 3 string no stock model has a parameter by.
AG_PARAM, AG_SLOT = 'AutoState', pt.HIDDEN_SLOT + 1


def mix_exprs(plan):
    """('expr', tree) for the mixer's wet gain (pid 1) and dry gain (pid 2) from the Mix knob (mix_curves of plan['law'],
    plan['delta'] on the gain knob); the dry signal follows Level as Dry Level did (plan['level']). plan['auto'] (a
    measured delta): the wet signal lowered by D at every Mix, so the block stays as loud as its input at the
    reference level; else the dry signal raised by D along MIX_RISE. plan['freq'] (MIX_FREQ): with Freq on, the wet
    signal raised by E_cap(g, Freq) (the drive path lost the lows below Freq) and the exponent p taken from Freq and
    Mode (p_full, MIX_P_XOVER, with g_full and g_xover also from the gain) in place of the Off curve; Bitcrusher adds its BitDepth term (plan['bits']) below
    MIX_BITS_TOP, a model in MIX_SWITCH what its switches change (plan['switch']). All of these only with Auto-Gain On (AG_KEY). Freq Off leaves both gains as they
    were."""
    m = ('in',)
    law = plan.get('law', MIX_LAW)
    wcur, dcur = mix_curves(1.0 if plan.get('auto') or isinstance(law, list) else law)
    if plan.get('auto'):
        g = ('knob', plan['gain'])
        if plan['gain_max'] != 1.0:                        # the curves take 0..1: the knob times 1 / max, the
            g = ('mul', g, ('curve', [1.0 / plan['gain_max']] * 9, m))   # constant as a flat curve (see floor)
        z = lambda v: [x + 0.0 for x in v]                 # no -0.0 (the sign bit alone reads as an int in pmap)
        kk = lambda v: z([round(3.0103 * (1.0 - x), 6) for x in v])   # K = 3.0103 (1 - p) on p's own points
        pv = law if isinstance(law, list) else [float(law)] * 9
        p = ('curve', z(pv), g)                            # the exponent at Freq Off
        kp = ('curve', kk(pv), g)
        e = None

        def on_gain(c, d, x, scale=1.0):                   # the exponent's curve c plus its gain terms (MIX_GAIN_P)
            return _sum([c] + [('mul', ('curve', z(h), g), ('curve', z([round(scale * v, 6) for v in r]), x))
                               for h, r in d or () if any(r)])
        fc = plan.get('freq')
        if fc:
            kf = ('knob', plan['slots']['freq'])
            on = ('gt', kf, FREQ_ON)
            t = ('mul', kf, ('curve', [0.001] * 9, m))     # Freq / 1000 Hz
            if 'e' in fc:                                  # E on the gain points 0, 1/2, 1 over u = MIX_WARP(t)
                u = ('curve', MIX_WARP, t)
                pairs, x, pf = zip(E_HATS, fc['e']), u, ('curve', z(fc['p_full']), u)
                pxv = fc.get('p_xover', MIX_P_XOVER)          # M3: the model's own Xover exponent where measured
                px = ('curve', z(pxv), t)
                kf_, kx_ = ('curve', kk(fc['p_full']), u), ('curve', kk(pxv), t)
            else:                                          # Teemah!: its rank-3 sum and curves on t
                pairs, x, pf = zip(fc['e_gain'], fc['e_freq']), t, ('curve', z(fc['p_full']), t)
                px = ('curve', fc['p_xover'], t)
                kf_, kx_ = ('curve', kk(fc['p_full']), t), ('curve', kk(fc['p_xover']), t)
            gf, gx = fc.get('g_full'), fc.get('g_xover')
            pf, px = on_gain(pf, gf, x), on_gain(px, gx, t)
            kf_, kx_ = on_gain(kf_, gf, x, -3.0103), on_gain(kx_, gx, t, -3.0103)
            e = _sum([('mul', ('curve', z(a), g), ('curve', z(b), x)) for a, b in pairs if any(b)])
            # Mode (an int, 0 Full, 1 Xover) as the select's condition, as its own writes take it
            p = ('sel', on, p, ('sel', ('knob', plan['slots']['mode']), pf, px))
            kp = ('sel', on, kp, ('sel', ('knob', plan['slots']['mode']), kf_, kx_))
        floor = ('curve', [MIX_FLOOR] * 9, m)
        if plan.get('balance'):                            # the balance curve per Mode, p only in K (MIX_BALANCE)
            kn = (lambda a, b: a if not fc else ('sel', on, a, ('sel', ('knob', plan['slots']['mode']), a, b)))
            bf, bx = MIX_BAL_K['full'], MIX_BAL_K['xover']
            k = kn(('curve', z(bf), m), ('curve', z(bx), m))
            nf, nx = mix_bal_n(bf), mix_bal_n(bx)
            nn = kn(('curve', nf, m), ('curve', nx, m))
            mc = lambda n: z([round((2 * v + 6.0206) / 48 + 1.0, 6) for v in n])        # (2 N + dB 4) / 48 + 1
            wk = ('mul', k, ('todb', ('curve', [j / 8 for j in range(9)], m)))          # k dB(Mix)
            dk = ('mul', k, ('todb', ('curve', [1.0 - j / 8 for j in range(9)], m)))    # k dB(1 - Mix)
            us = ('add', ('mul', ('add', wk, dk), ('curve', [1.0 / 48] * 9, m)), kn(('curve', mc(nf), m), ('curve', mc(nx), m)))
            us = ('sel', ('gt', us, 0.0), ('const', 0.0), us)                           # dB(s) / 48 + 1, 0 at the ends
            a = ('add', nn, ('mul', ('curve', MIX_BAL_SX, us), kp))                     # N + K s
            wdb = ('sel', ('gt', m, MIX_END), floor, ('add', wk, a))
            ddb = ('sel', ('gt', m, 1.0 - MIX_END), ('add', dk, a), floor)
        else:
            # exponent p: dB(sin^p) = p * dB(sin); the far end's -120 dB times p would be -60 dB at p = 0.5, so the
            # ends are set to -120 by Mix itself (the floor as a flat curve, not a data word: pmap reads a select's
            # data words as integers)
            wdb = ('sel', ('gt', m, MIX_END), floor, ('mul', ('todb', ('curve', wcur, m)), p))
            ddb = ('sel', ('gt', m, 1.0 - MIX_END), ('mul', ('todb', ('curve', dcur, m)), p), floor)
        ag = ('curve', z([0.0 - d for d in plan['delta']]), g)      # Auto-Gain: -D, and with Freq on its E
        if e is not None:
            ag = ('add', ag, ('sel', on, ('const', 0.0), e))
        if plan.get('bits') is not None:                   # Bitcrusher below 8 bits (MIX_BITS_TOP), else 0
            kb = ('knob', plan['bits'])
            b = ('mul', kb, ('curve', [1.0 / MIX_BITS_TOP] * 9, m))
            eb = _sum([('mul', ('curve', z(a), g), ('curve', z(r), b)) for a, r in zip(E_HATS, fc['bits']['e']) if any(r)])
            ag = ('add', ag, ('sel', ('gt', kb, MIX_BITS_TOP), eb, ('const', 0.0)))
        if plan.get('switch'):                             # MIX_SWITCH: a select per switch, 0 with all of them on
            def off(st):
                if len(st) < len(plan['switch']['slots']):
                    return ('sel', ('knob', plan['switch']['slots'][len(st)]), off(st + '0'), off(st + '1'))
                v = plan['switch']['off'].get(st)
                if v is None:
                    return ('const', 0.0)
                o = ('curve', z([0.0 - d for d in v['d']]), g)
                oe = [('mul', ('curve', z(a), g), ('curve', z(b), x)) for a, b in zip(E_HATS, v.get('e', ())) if any(b)]
                return ('add', o, ('sel', on, ('const', 0.0), _sum(oe))) if oe else o
            ag = ('add', ag, off(''))
        if plan.get('ag_off_1'):                           # the Floor without the setting: nothing posts AG_KEY, always on
            sw = ('sel', ('recv', AG_KEY), ag, ('const', 0.0))
        else:
            sw = ('sel', ('knob', AG_SLOT) if plan.get('hidden_ag') else ('recv', AG_KEY), ('const', 0.0), ag)
        wet = ('add', wdb, sw)                             # Global Setting Auto-Gain Off: none
        dry = ddb
    else:
        delta = (('curve', plan['delta'], ('knob', plan['gain'])) if plan.get('gain') is not None
                 else ('curve', plan['delta'], m))
        wet = ('todb', ('curve', wcur, m))
        dry = ('add', ('todb', ('curve', dcur, m)), ('mul', ('curve', MIX_RISE, m), delta))
    lv = plan['level']
    if lv is not None:
        kl = ('knob', lv[0])
        dry = ('add', dry, kl if lv[1] is None else ('todb', ('curve', plan['level_lin'], kl)) if plan.get('level_lin')
               else ('curve', lv[1], kl))
    return ('expr', wet), ('expr', dry)



def mix_init(plan):
    """The mixer's init values [(pid, word)] for an auto-gain model: what mix_exprs gives at the knob defaults (Mix
    MIX_DEFAULT, the gain knob at its default, Level at its default: 0 dB) with Auto-Gain Off, as nothing has posted
    yet. The unit evaluates the expressions only when a knob moves or a post arrives; a block inserted on the unit
    starts from these values (2026-11-28), and with Auto-Gain On src/sharc/dist_xover.asm posts On to its new reader.
    A preset load evaluates them at once."""
    assert MIX_DEFAULT > 1.0 - MIX_END, 'mix_init assumes Mix at its wet end'
    # without the setting the Floor's auto gain is always on (ag_off_1): the wet gain begins at -D, or a new block is D too loud
    wet = 0.0 - pt.curve_at(plan['delta'], plan['gain_default']) if plan.get('ag_off_1') else 0.0
    return [(1, f2u(wet)), (2, f2u(MIX_FLOOR))]

HIDDEN_SLOT = pt.HIDDEN_SLOT                           # Bronze Master's Smart: hidden, no state, writes nothing
SHOWN_META = ('displayParamCount', 'presetParamCount')


def insert_at(params):
    """Index in a model's parameter list where patch_dist's knobs go: before the hidden ones on a slot from
    HIDDEN_SLOT (Entry 3 lists them last), else at the end. label_color colours the knobs from there."""
    at = len(params)
    while at and params[at - 1]['slot'] >= HIDDEN_SLOT:
        at -= 1
    return at


def e3_show_all(e3, model_name, k, S):
    """Entry 3 with model_name's meta displayParamCount and presetParamCount (where it has them) k higher, so the new
    knobs are shown and saved: its meta table copied once with those values replaced (strings of Entry 3). Core
    models have neither."""
    e3 = bytearray(e3)
    m = kp.find_model(kp.parse_entry3_full(bytes(e3)), model_name)
    if not any(key in SHOWN_META for _, key, *_ in m['meta_recs']):
        return bytes(e3)
    recs = []
    for off, key, kt, kv, val in m['meta_recs']:
        if key in SHOWN_META:
            assert kt == 7 and str(int(val) + k) in S, f'{model_name}: {key} {val!r} + {k} is no Entry 3 string'
            kv = S[str(int(val) + k)]
        recs.append(struct.pack('<3I', struct.unpack_from('<I', e3, off)[0], kt, kv))
    d = list(m['words'])
    e3 += bytes((-len(e3)) % 4)
    d[1] = len(e3)
    e3 += b''.join(recs)
    struct.pack_into('<14I', e3, m['off'], *d)
    struct.pack_into('<I', e3, 8, len(e3))
    return bytes(e3)


def e3_add_hidden(e3, model_name, S):
    """Entry 3 with the hidden parameter AG_PARAM at the end of model_name's list: a float 0..1, default 0, without a
    state and without units (Smart's meta), its parameter and meta tables copied once. The meta gets displayParamCount and
    presetParamCount where the model has none (HX Edit counts every parameter then), the parameters without the hidden ones."""
    e3 = bytearray(e3)
    info = kp.parse_entry3_full(bytes(e3))
    m = kp.find_model(info, model_name)
    assert all(p['slot'] < AG_SLOT and p['name'] != AG_PARAM for p in m['params']), f'{model_name} has {AG_PARAM} already'
    smart = kp.find_model(info, KILLER_Z)
    j = [p['slot'] for p in smart['params']].index(HIDDEN_SLOT)
    n_meta, meta_off = struct.unpack_from('<2I', e3, smart['words'][11] + 32 * j)
    d = list(m['words'])
    e3 += bytes((-len(e3)) % 4)
    have, shown = {key for _, key, *_ in m['meta_recs']}, str(insert_at(m['params']))
    new = [key for key in SHOWN_META if key not in have]
    if new:
        rows = bytes(e3[d[1]: d[1] + 12 * d[0]])
        d[0], d[1] = d[0] + len(new), len(e3)
        e3 += rows + b''.join(struct.pack('<3I', S[key], 7, S[shown]) for key in new)
    params = bytes(e3[d[11]: d[11] + 32 * d[7]])
    d[7], d[11] = d[7] + 1, len(e3)
    e3 += params + struct.pack('<5I3f', n_meta, meta_off, S[AG_PARAM], 3, AG_SLOT, 0.0, 1.0, 0.0)
    struct.pack_into('<14I', e3, m['off'], *d)
    struct.pack_into('<I', e3, 8, len(e3))
    return bytes(e3)


def e4_write(e4, b0_new, blobs, limit=kp.E4_MAX):
    """Entry 4 with Blob 0 replaced by b0_new and each {index: words} of blobs replaced, laid out without gaps as
    e4_compact.compact does: the 6-word header, the directory at word 6, every blob in index order. Writing it compact
    keeps no dead copies (on a compact Entry 4 the old Blob 0 alone would leave ~2 MiB behind), so the partition check
    sees only live words; the build's last e4_compact changes nothing the blobs hold."""
    w = struct.unpack('<%dI' % (len(e4) // 4), e4)
    assert w[0] == 0x28267e5e and w[1] == 4 and w[5] == len(w)
    n, d = w[2], w[3]
    pairs = [(w[d + 2 * k], w[d + 2 * k + 1]) for k in range(n)]
    assert all(o + ln <= len(w) for ln, o in pairs), 'a blob reaches past the end of Entry 4'
    content = {k: blobs.get(k, w[o: o + ln]) for k, (ln, o) in enumerate(pairs)}
    content[0] = b0_new
    out = [0x28267e5e, 4, n, 6, 0, 0] + [0] * (2 * n)
    for k in range(n):
        out[6 + 2 * k: 8 + 2 * k] = [len(content[k]), len(out)]
        out.extend(content[k])
    out[4], out[5] = out[7], len(out)
    b = struct.pack('<%dI' % len(out), *out)
    if limit is not None and len(b) > limit:
        raise SystemExit(f'Entry 4 would be {len(b):#x} bytes; its partition holds {limit:#x}')
    return b


def patch_dist(l6ia_bytes, models=MODELS, cost=COST, log=print, hidden_ag=False):
    """The image with the crossover and Mix on models. hidden_ag (the Floor, device block): the auto-gain models get AG_PARAM."""
    dev = device(l6ia_bytes)
    META, DB = dev['META'], dev['DB']
    e0 = kp.get_entry_swapped(l6ia_bytes, 0)
    e3 = kp.get_entry_swapped(l6ia_bytes, META)
    if dev['RECLAIM']:
        e3 = patch_comp.e3_add_strings(e3, (), home=True)[0]   # NAM's dead stock tables, before appending
    e4 = kp.get_entry_swapped(l6ia_bytes, DB)
    w4 = struct.unpack('<%dI' % (len(e4) // 4), e4)
    fw = Fw(e3, w4)
    b0 = fw.b0
    info = fw.e3
    if models is None:
        reachable = candidates(info, table1_names(e0))
        for name in sorted(set(candidates(info)) - set(reachable)):
            log(f'[ ] {name}: no Static Model Table row (removed by this build), left as it is')
        models = tuple(n for n in reachable if n not in SKIP)
        for name in (n for n in reachable if n in SKIP):
            log(f'[ ] {name}: {SKIP[name]}, left as it is')
    ms = [kp.find_model(info, name) for name in models]
    assert [m['name'] for m in ms] == list(models)
    plans = {m['name']: plan_model(fw, m) for m in ms}
    for p in plans.values():
        p['hidden_ag'] = bool(hidden_ag and p.get('auto'))
        p['ag_off_1'] = dev['name'] == FLOOR_DEV['name'] and not hidden_ag
    roots = {}
    for name, p in plans.items():
        key = (p['group'] == 'xover', p['at'])
        assert roots.setdefault(p['root'], (key, p)) [0] == key, \
            f"{name}: {key} on root {p['root']:#x}, which another model has at {roots[p['root']][0]}"
    teemah = kp.find_model(info, pt.MODEL)
    assert int(pmap.model_report(fw, teemah)['root'], 16) == pt.STOCK_COMP + dev['COMP_SHIFT'], \
        f"{dev['name']}: Teemah!'s root is not {pt.STOCK_COMP + dev['COMP_SHIFT']:#x} (COMP_SHIFT)"
    mix_slots = {'hp': HP, 'lp': LP, 'mix': MIX, 'dly': DLY, 'buffers': 2, 'head': 0, 'list': [[1, 1, 0, DLY_BUF]]}
    built = {root: build_xover(b0, root, p, dev['COMP_SHIFT']) if p['group'] == 'xover' else (outer_members(b0, root, dev['COMP_SHIFT']), None, mix_slots)
             for root, (_, p) in roots.items()}
    b0_new, ids = append_composites(b0, [(mem, sl['buffers'], sl['head'], sl['list']) for mem, _, sl in built.values()],
                                     dev['BLOB0_MAX'])
    new_comp = dict(zip(built, ids))
    e3, meta, sm = mode_meta(e3)
    e3, fmeta = freq_meta(e3)
    meta2 = None
    blobs = {}
    for m in ms:
        p = plans[m['name']]
        root = p['root']
        members, smap, sl = built[root]
        n = len(m['params'])
        if MODE_NAMES[0][0] in {q['name'] for q in m['params']}:
            if meta2 is None:
                e3, meta2, _ = mode_meta(e3, *MODE_DISP2)
            e3, first = e3_add_params(e3, m['name'], meta2, sm, p['knobs'], MODE_NAMES[1], fmeta, state=dev['STATE'])
        else:
            e3, first = e3_add_params(e3, m['name'], meta, sm, p['knobs'], fmeta=fmeta, state=dev['STATE'])
        s = dict(zip(p['knobs'], range(first, first + len(p['knobs']))))
        blob = pt.Blob(eb.blob(w4, m['blob_index']))
        if p['group'] == 'xover':
            blob.renumber(smap, new_comp[root], old_comp=root)
        else:
            nest_blob(blob, new_comp[root])
        if p['hidden_ag']:                                 # first: Mix's expression reads it
            blob.add_param(AG_SLOT, f2u(0.0), [])
        blob.add_param(s['freq'], f2u(FREQ), [(k, 2, None) for k in sl['hp']] + [(k, 2, LP_FREQ) for k in sl['lp']] +
                       [(k, 1, ('gt_select', FREQ_ON, 0, HP_TYPE)) for k in sl['hp']])
        blob.add_param(s['mode'], MODE, [(k, 1, ('select', 0, LP_TYPE)) for k in sl['lp']],
                       input_op=patch_comp.INT_INPUT_OP)
        if 'mix' in s:                                     # last: its expressions read Freq and Mode (lower slots)
            wet, dry = mix_exprs(dict(p, slots=s))
            outs = [(sl['mix'], 1, wet), (sl['mix'], 2, dry)]
            if sl.get('dly'):                              # the dry delay's time as a constant the Mix knob writes
                outs.append((sl['dly'], 1, dly_expr(DRY_ALIGN[m['name']])))
            blob.add_param(s['mix'], f2u(MIX_DEFAULT), outs)
        new = sl['hp'] + sl['lp'] + ((sl['mix'],) if sl['mix'] else ())
        inits = {k: members[k - 1][3] for k in new}
        if sl.get('dly'):                                  # the dry delay, per model (models may share a composite)
            assert m['name'] in DRY_ALIGN, f"{m['name']}: no DRY_ALIGN value"
            inits[sl['dly']] = dly_inits(DRY_ALIGN[m['name']])
        if sl['mix'] and p.get('auto'):
            inits[sl['mix']] = mix_init(p)
        blob.register(inits)
        assert blob.sub_map() == blob.positions(), f"{m['name']}: sub-bindings do not match the node tree"
        blobs[m['blob_index']] = blob.assemble()
        e3 = e3_show_all(e3, m['name'], len(p['knobs']), sm)
        if p['hidden_ag']:
            e3 = e3_add_hidden(e3, m['name'], sm)
        e0 = e0_set_param_counts(e0, m['words'][2], n, n + len(p['knobs']), hidden_ok=True, hidden=int(p['hidden_ag']))
        e0, old_cost = e0_add_cost(e0, m['words'][2], cost)
        where = ((f"crossover after slot {p['at']}" + (f", tap and mixer at slot {sl['mix']}" if sl['mix'] else ''))
                 if p['group'] == 'xover' else f"stock root nested at slot {S}") + (', dry follows Level' if p['level'] else '')
        if sl.get('dly'):
            where += f", dry delayed {DRY_ALIGN[m['name']]} samples"
        log(f"[+] {m['displayName']} ({p['group']}): composite {new_comp[root]:#x} on {root:#x} ({len(members)} "
            f"members), {where}; {len(p['knobs'])} knobs on slots {first}..{first + len(p['knobs']) - 1}; "
            f"DSP cost {old_cost} -> {old_cost + cost}")
    e4 = e4_write(e4, b0_new, blobs, dev['E4_MAX'])
    chk = kp.parse_entry3_full(e3)
    for m in ms:
        c = kp.find_model(chk, m['name'])
        old = [p['slot'] for p in m['params']]
        k, at = len(plans[m['name']]['knobs']), insert_at(m['params'])
        assert [p['slot'] for p in c['params']] == old[:at] + list(range(old[at - 1] + 1, old[at - 1] + 1 + k)) + \
            old[at:] + [AG_SLOT] * plans[m['name']]['hidden_ag'], m['name']
        assert not kp.pmap_slots_without_param(e4, m['blob_index'], c['params']), f"{m['name']}: a slot without param"
    changes = {0: e0, META: e3, DB: e4}
    entries = l6ia.parse(l6ia_bytes)
    e2_raw = l6ia_bytes[entries[2]['payload_off']: entries[2]['payload_off'] + entries[2]['payload_len']]
    if dev['name'] == STOMP_DEV['name']:          # the SHARC's Blob 0 buffer enlarged, on the Floor's stock base too
        changes[2] = l6ia.swap32(kp.expand_sharc_blob0_buffer(e2_raw)[0])
    else:
        e2_new, changed = floor_expand_blob0(e2_raw)
        if changed:                                # the Unbound base: enlarged already, Entry 2 stays as it is
            changes[2] = l6ia.swap32(e2_new)
    lim = dev['BLOB0_MAX']
    log(f"[+] {dev['name']}: {len(ms)} models on {len(built)} new composites; Blob 0 {len(b0)} -> {len(b0_new)} "
        f"words (limit {lim}, {lim - len(b0_new)} free); Entry {META} "
        f"{len(kp.get_entry_swapped(l6ia_bytes, META)):#x} -> {len(e3):#x} bytes; Entry {DB} "
        f"{len(kp.get_entry_swapped(l6ia_bytes, DB))} -> {len(e4)} bytes (limit {dev['E4_MAX']})")
    new, _, _ = l6ia.rebuild_archive(l6ia_bytes, changes)
    return new


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', help='.hxf or L6IA')
    ap.add_argument('output')
    ap.add_argument('--models', help='comma-separated Entry 3 names (default: MODELS)')
    ap.add_argument('--cost', type=int, default=COST, help=f'DSP cost added per model (default {COST}, 8 Pocket Fuzz or 6 Dark Dove fit on the unit)')
    ap.add_argument('--donor', help='Stock .hxf of the unit, when input is a raw L6IA and output a .hxf')
    a = ap.parse_args()
    data, is_hxf = kp.load_l6ia_from_any(a.input)
    models = tuple(a.models.split(',')) if a.models else MODELS
    kp.save_l6ia_to_any(patch_dist(data, models, a.cost), a.output, donor_hxf=a.input if is_hxf else a.donor)
    print(f'[+] Wrote {a.output}')


if __name__ == '__main__':
    main()
