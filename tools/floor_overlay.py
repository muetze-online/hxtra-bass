#!/usr/bin/env python3
"""floor_overlay.py - LoXtra features for the Helix Floor 3.80.0, laid over one of two pinned base images.

The Floor build is a layer of features on a base, chosen by the file passed (BASES below, pinned by MD5):
  stock    Line 6's Helix Floor 3.80.0 (the default, muetze 2026-12-11): the SHARC's Block 3 keeps 3 430 words free
           per DSP for the features' DSP code
  unbound  an image built by HX Unbound Floor (github.com/Suddl3/hx-unbound-floor), for NAM: its NAM A2 Lite for the
           Floor's two DSPs fills Block 3 but 36 words, so DSP code goes to DDR2 there. tools/floor_unbound.py
           makes it from the stock file (the images of that project's own setup page carry its metronome and browsing
           settings, whose settings menu takes the places and store IDs of ours: refused)
Any other base is refused, so the addresses each feature checks hold.
On the Unbound base (NAM) every feature builds but screen_mirror (it has its own), all together too: the DSP code of click,
di_blend, fx_gate, gate_sidechain, overload_guard and io_meter goes to DDR2 there (tools/floor_sharc.py; run on a unit
2026-12-25 and -26).

  floor_overlay.py <base.hxf> -o <out.hxf> [--features a,b]   (HX_FLOOR_FEATURES: the same list)

Steps: unpack, the links the stock firmware lacks in seven stereo blocks (always, tools/patch_stereo_links.py), two USB faults
(always, tools/patch_usb_fix.py), the budget (tools/floor_budget.py: the chosen features against the base's free room, refused before
any change), each feature in FEATURES order (Entry 0 and the others as L6IA payloads), every integrity field
(tools/l6ia_verify.py), every entry against its flash partition (tools/partition_guard.py, the Floor's own table),
pack with the base as donor (Unbound sets the container header itself: with the stock file as donor the same payload
packs to a different file), then the container's dinf length set to the payload's (fix_dinf: hxf.py does that only
for the Stomp's two-dinf files, and the updater fails on a length that is too short). With no feature the output is the base with those links, every other byte kept (tests/test_floor_overlay.py).

Each feature is a function taking and returning the L6IA bytes, with its Floor addresses in its own module's device
block and an assert on the bytes it replaces (Bauen-und-Release: Geräteabhängiges bündeln):

  dist_mix   Distortion Mix (the Stomp's HX_DIST_XOVER, tools/patch_dist.py): Freq, Mode and Mix on the mono
             distortions, the same preset ids, knobs and ranges as on the Stomp, so a block copies between the units.
             On the stock base it enlarges the SHARC's Blob 0 buffer as Unbound does (the stock one is full).
             Without auto_gain its auto gain is always on (patch_dist device block).
  auto_gain  Global Settings > LoXtra > Dist Mix Auto-Gain, Off (the default) or On, for dist_mix (tools/patch_floor_auto_gain.py; the
             Stomp's HX_DIST_XOVER): the M4 sets it in every distortion block on both DSPs, no DSP code. A virtual setting; after virtual.
  di_blend   DI Blend (the Stomp's HX_DI_BLEND, tools/patch_floor_diblend.py): a knob on each of the four Output blocks
             that adds the unprocessed Input 1A to what the block sends on.
  fx_gate    the FX Loop gate (the Stomp's HX_FX_GATE, tools/patch_floor_gate.py): Gate (Off by default), Threshold and Decay
             after the own knobs of the twelve FX Loop and Return blocks (Mono 1..4, Stereo 1/2, 3/4), a noise gate on what each
             return brings in. After di_blend: it wraps what that one's reader runs.
  gate_sidechain  Input Sidechain on the Noise Gate block, Mono and Stereo (the Stomp's HX_GATE_SC, tools/patch_floor_sidechain.py):
             a knob after its own (Off by default); On, its gate is keyed by the input, each DSP by its Input block A (Input 1A for
             paths 1A and 1B, Input 2A for 2A and 2B), (L + R) / 2 before the input's gate.
             After di_blend: it wraps what that one's bus writer and meter run.
  click      the Metronome block (the Stomp's HX_CLICK, tools/patch_floor_click.py): Volume/Pan > Metronome, preset ID 381
             (the Stomp's 181 is taken on the Floor). With the Stomp's M4
             changes: its own block category and icon, LED, assign; added as a plain effect (not the EXP toe switch's).
  phones     the Phones block (the Stomp's HX_PHONES_BLOCK, tools/patch_floor_phones.py): Send/Return > Phones, preset ID 605, sends
             what it gets to the headphones and passes it on; Global Settings > Ins/Outs > Phones Monitor has HP Block too: the
             blocks alone; and with them Dry (the guitar jack) or Input (path 1's Input block), fed by DSP 0. Stock primitives, no DSP code, both bases.
  midi_block  the MIDI block (the Stomp's HX_MIDI_BLOCK, tools/patch_floor_midi.py): Modulation > MIDI, preset ID 518, sends a CC or
             PC when it turns on or off and when a preset loads with it. No DSP code, both bases.
  volume_off  Global Settings > Ins/Outs > Volume Knob Controls has Off too (the Stomp's HX_VOLUME_OFF,
             tools/patch_floor_volume_off.py): the VOLUME knob moves no output. Data only, both bases.
  overload_guard  past 100 % load a DSP gives audio blocks away instead of hanging screen and USB, and the Home screen says so (the
             Stomp's HX_OVERLOAD_GUARD, tools/patch_floor_overload.py). No setting; both bases.
  dsp_meter  DSP Usage (tools/patch_floor_dsp_meter.py): HX Unbound Floor's DSP meter, block costs under the icons and the
             paths' sums in the title bar, set in Global Settings > Displays (Blocks Off, On: HXtra's order, default On). Both bases
             (the Unbound one is built without NAM_DSP_METER, its own).
  dsp_browser  each model's DSP cost in whole per cent at the end of its row in the model browser (the Stomp's dsp_browser;
             tools/patch_floor_dsp_browser.py); "DSP Meter / Blocks" Off (dsp_meter's setting) hides them.
  tap_color  Global Settings > Displays > Tap LED Color (tools/patch_floor_tap_color.py; the Stomp's HX_TAP_COLOR, its ring
             half): the TAP footswitch's ring in a palette colour (default Red, the stock one), Rainbow or Random. The stock
             Tap Tempo LED keeps its Off. After dsp_meter: its value text goes before its.
  bpm        Global Settings > Displays, BPM Font Size to BPM Dot Position (tools/patch_floor_bpm.py; the Stomp's HX_BPM): the tempo as a whole BPM under
             the preset number and a dot lit with the TAP ring; Font Size, Color and Dot Position as on the Stomp, virtual
             settings. After dsp_meter (its paint runs the meter's first).
  tuner      Global Settings > LoXtra > Tuner Activation (Hold, the stock, or Press: TAP opens the tuner at once) and
             Lock Tuner Settings (On: the tuner's knobs neither turn nor reset its settings; tools/patch_floor_tuner.py; the
             Stomp's HX_TUNER, there on a tuner page; the Floor's two tuner pages are full). After dsp_meter,
             tap_color: its value texts go before theirs.
  gr         the GR Meter on the Home screen (tools/patch_floor_gr.py; the Stomp's tools/features/gr.py): ten lights on the line
             between the signal flow and the block panel for each compressor whose Mtr Size is on, two at once, a 3-Band Comp's as
             a stack of three; its knobs Mtr Position, Mtr Direction and Mtr Size (Off by default) after the compressors' own;
             Global Settings > Displays has GR Meter Size (Large, Small, Number) and GR Meter dB. The
             stock meter in a compressor's panel stays. After dsp_meter and bpm (it runs after their paints) and before breathing_line, which holds still under its Middle bars.
  breathing_line  Global Settings > Displays, Breathing Type to Size (tools/patch_floor_breathing_line.py; the Stomp's HX_BREATHING_LINE):
             the Home screen's divider (the block panel's page indicator at y 350) animated: Type (Off by default), Color (the
             selected block's by default), Speed and Size. After bpm (its tick runs BPM's first) and gr.
  preset_color  Global Settings > Displays > Preset LED Color (tools/patch_floor_preset_color.py; the Stomp's HX_PRESET_COLOR, its
             global half): the current preset's ring in Preset footswitch mode in a palette colour (default Red, the stock one).
             Before menu (its label) and label_color.
  long_press  Global Settings > Footswitches (tools/patch_floor_long_press.py; the Stomp's HX_LONG_PRESS): a Hold action for each
             of FS1..FS5 and FS7..FS11 (Off by default), Hold Time, and the virtual footswitches FS13..FS17 with a Function each, pressed
             by a hold or by MIDI CC 20..24; a Stomp footswitch with a Hold toggles on its release when tapped. Virtual settings.
  looper     Global Settings > LoXtra (tools/patch_floor_looper.py; the Stomp's HX_LOOPER): Looper Stop>Ply and DblPress for the
             1 Switch Looper's footswitch, both stock by default: a stopped loop plays on the release, so that a hold clears it unheard;
             the double-press window lasts until the overdub starts. Virtual settings.
  inst_level  Global Settings > LoXtra (tools/patch_floor_inst_level.py; the Stomp's HX_INST_LEVEL): Active Instr. picks one
             of seven instruments (pressed, it opens the name editor on its name), Instr. Level is its own level (-15..+15 dB), and a preset's Guitar Pad takes -12..+12 dB too;
             the sum goes to the input gain of every path whose source is Guitar or Multi. After the features
             with value texts, before virtual, auto_gain (reset) and menu, which gives its settings their range.
  io_meter   Global Settings > Displays > I/O Meter Source and Number (tools/patch_floor_iometer.py; the Stomp's I/O Meters): the peak of
             Input 1A and of the output picked (1/4", XLR, Digital, USB; behind the Output blocks' Level) as bars on the Home screen,
             beside them their loudness in LUFS. After di_blend,
             gate_sidechain and overload_guard (it wraps what their rows run, under them in Block 3), after every feature on the Home paint and
             after inst_level, whose level it adds to the input. Both bases.
  exp_display  Global Settings > EXP Pedals > Home EXP Upper and Lower (tools/patch_floor_exp_display.py; the Stomp's EXP
             Display): the positions of two of EXP 1, 2 and 3 as bars at the Home screen's right edge, with names and 0..100. After
             long_press and every feature on the Home paint.
  update_screen   an update started from normal use shows its text alone, not our Home displays beside it
             (tools/patch_floor_update_screen.py). After every feature on the Home paint. No setting; both bases.
  virtual    virtual Global Settings (tools/patch_floor_virtual.py; the Stomp's engine): settings beyond the store's spare IDs, each a
             few bits of a saved record (tools/floor_setting_ids.py). Added by itself with a feature that has some. After
             inst_level and before menu.
  virtual_test  Global Settings > LoXtra > Virtual Test: two virtual settings that do nothing, to try the engine on a unit. Not for
             a release.
  menu       the pages of the features' settings (tools/patch_floor_menu.py): behind the stock pages of Footswitches, EXP Pedals and
             Displays, the others in a category of its own, LoXtra, the seventh icon. Added by itself with any of them (WITH_SETTINGS).
  label_color  the labels of those settings and of the block parameters HXtra adds in the colour Global Settings > Displays > Label
             Color picks (Turquoise by default, White: as the stock ones; the Stomp's HX_LABEL_COLOR; tools/patch_floor_label_color.py).
             A virtual setting. Needs another feature with settings or parameters.
  transient_shaper   the stock firmware's hidden Transient Shaper (preset IDs 586 mono, 587 stereo) in the browser,
             Dynamics > Mono and Stereo after Autoswell, as the HX Stomp's HX_TRANSIENT_SHAPER (tools/patch_transient_shaper.py
             on kit_patch_amp's Floor branch: the two lists go into the tables' home, A.TABLE_HOME). Entry 0 data only; both bases.
  save_fix   a preset saved on the unit or from HX Edit no longer comes back one byte short and unreadable (the Stomp's save_fix;
             tools/patch_floor_save_fix.py). No setting; both bases.
  blocks_off  the Metronome loads off and snapshots leave it alone (the Stomp's blocks_off; tools/patch_floor_blocks_off.py). No
             setting. Needs click; both bases.
  edit_keep  the knobs HXtra adds to stock models keep their values when HX Edit writes the whole preset, as it does when a drag makes
             another block change places (the Stomp's edit_keep; tools/patch_floor_edit_keep.py). No setting; both bases.
  splash     the boot screen (tools/patch_floor_splash.py; the Stomp's tools/features/splash.py): LoXtra's picture
             (tools/splash_loxtra_floor.png) in place of the stock one, and our line of text under it in place of "Version 3.80.0"
             (HX_FLOOR_SPLASH_TEXT, default the Stomp's line and 3.80.0). Both bases.
  store_repair   presets from HX Edit's Import and Paste arrive whole (tools/patch_floor_store_repair.py): each open store
             file has a buffer of its own instead of the store's one, and the stock's repair of a store file no longer writes
             over one that is just being written and takes the file's own good copy. Both bases.
  hang_guard  a crash of the M4 restarts the unit instead of leaving it stopped until it is switched off, the third in a row within a
             minute of its boot stops it (the Stomp's hang_guard; tools/patch_floor_hang_guard.py). No setting; both bases.
  nam_title  the NAM block's panel is titled "NAM", in the Amp blocks' colour and icon, not "Amp" in the IR's
             (tools/patch_floor_nam_title.py). No setting; does nothing on the stock base, which has no NAM.
  screen_mirror   the screen on a computer, remote input and the live poke (tools/patch_floor_mirror.py): a development
             aid, to try M4 code without a flash. Stock base only: the Unbound base has it already. Its addresses go
             to <out.hxf>.live.json, in the form Unbound's host tools read (HX_LIVE_JSON); on the Unbound base the base's own
             mirror's addresses go there (BASES live). --no-mirror leaves that one out of use (tools/patch_floor_mirror_off.py),
             without the .live.json; tools/floor_choice.py passes it.
"""
import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import floor_budget  # noqa: E402
import hxf  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import partition_guard  # noqa: E402
import patch_dist  # noqa: E402
import patch_floor_auto_gain  # noqa: E402
import patch_floor_breathing_line  # noqa: E402
import patch_floor_blocks_off  # noqa: E402
import patch_floor_bpm  # noqa: E402
import patch_floor_click  # noqa: E402
import patch_floor_diblend  # noqa: E402
import patch_floor_dsp_browser  # noqa: E402
import patch_floor_dsp_meter  # noqa: E402
import patch_floor_edit_keep  # noqa: E402
import patch_floor_exp_display  # noqa: E402
import patch_floor_gate  # noqa: E402
import patch_floor_gr  # noqa: E402
import patch_floor_hang_guard  # noqa: E402
import patch_floor_inst_level  # noqa: E402
import patch_floor_iometer  # noqa: E402
import patch_floor_label_color  # noqa: E402
import patch_floor_long_press  # noqa: E402
import patch_floor_looper  # noqa: E402
import patch_floor_menu  # noqa: E402
import patch_floor_midi  # noqa: E402
import patch_floor_mirror  # noqa: E402
import patch_floor_mirror_off  # noqa: E402
import patch_floor_nam_title  # noqa: E402
import patch_floor_overload  # noqa: E402
import patch_floor_phones  # noqa: E402
import patch_floor_preset_color  # noqa: E402
import patch_floor_save_fix  # noqa: E402
import patch_floor_sidechain  # noqa: E402
import patch_floor_splash  # noqa: E402
import patch_floor_store_repair  # noqa: E402
import patch_floor_tap_color  # noqa: E402
import patch_floor_tuner  # noqa: E402
import patch_floor_update_screen  # noqa: E402
import patch_floor_virtual  # noqa: E402
import patch_floor_volume_off  # noqa: E402
import patch_stereo_links  # noqa: E402
import patch_transient_shaper  # noqa: E402
import patch_usb_fix  # noqa: E402
import value_guard  # noqa: E402

# The pinned bases (device block). block3 and m4 are floor_budget's pinned resources:
#   block3  words of the SHARC's Block 3 free for new code per DSP: the LDR stream's gaps in 0xe729a..0xe8000 (the
#           Floor's free Block 3 rest, Unbound FINDINGS "Floor SHARC memory map"), less the gaps the base's own code
#           addresses (the Unbound kernel's run-time buffers). Measured 2026-12-07/10: stock 3 430 (0xd66, as FINDINGS),
#           Unbound 36 (in four pieces: 2, 16, 17, 1, so no piece above 17)
#   m4      bytes of the M4's SRAM free for new code past segment 0 of Entry 0, up to 0x1001ff84: the end of code the
#           Unbound base booted on a unit (FINDINGS v5). stock: segment 0 ends at 0x10011870, and the Unbound base
#           runs with its tables in 0x10011870.. (so the stock M4 does not use that SRAM): 55 620, up to the end of
#           patch_floor_mirror.HOLE, where the Unbound base's tables ran on a unit (the 3 536 B from there to 0x1001ff84
#           stay unused: a longer segment 0 would be taken for the Unbound base's). Unbound: the zeros inside its
#           segment 0, patch_floor_mirror.HOLE: 55 312 (the 1 780 past the segment's end stay unused)
#   mirror  1 where screen_mirror can go, 0 where the base has its own (Unbound's NAM_SCREEN_MIRROR=1: the editor's command
#           registrations at 0x280ee594 are taken, patch_floor_mirror refuses them)
#   live    the base's own mirror addresses, for <out.hxf>.live.json (from the base's build, unbound-basis.hxf.live.json): an
#           image on the Unbound base has the mirror without the feature, at the same addresses (segment 0 grows behind them)
# unbound: HX Unbound Floor main at d2aa6b1e19d3 (2026-12-21) with the setup page's options all off, less its metronome and
# browsing settings: METRONOME=0 BROWSE=0 build_floor2.py <stock> --mix "" (muetze 2026-12-22). With either on, Unbound's settings
# menu takes the places of patch_floor_menu and the store IDs of the features' settings. Its NAM A2 Lite block has preset ID 380;
# its Table 1 (824 rows) and the browser lists lie in the unused Entry 2 copy, 0x28001000..0x2800e810. No published MD5
# exists for this choice of options; the same commit with both on gives the published one (359efba8...).
BASES = {
    'stock': dict(file="Helix_Floor_v3.80.0_0x7d01f5efb.hxf", md5="805caa03e8a30fd6ff7892f32ed5a9f4",
                  block3=3_430, m4=55_620, mirror=1),
    'unbound': dict(commit="d2aa6b1e19d3", md5="6f20f92115d3908f103d221ab5e06170", block3=36, m4=55_312, mirror=0,
                    live=dict(mirror=0x1001f208, fm_ptr=0x1001f5ec)),
}

LIVE = {}             # addresses of the image being built, for the host tools: <out.hxf>.live.json


def screen_mirror(l6ia_bytes):
    out, addresses = patch_floor_mirror.patch(l6ia_bytes)
    LIVE.update(addresses)
    return out


FEATURES = {          # name -> function(l6ia bytes) -> l6ia bytes, applied in this order
    'click': patch_floor_click.patch,                 # adds a model: before dist_mix, as on the Stomp (build.py)
    'phones': patch_floor_phones.patch,               # adds a model, as click
    'midi_block': patch_floor_midi.patch,             # adds a model, as click
    'volume_off': patch_floor_volume_off.patch,       # a stock setting's range and text, no other feature's bytes
    'dist_mix': patch_dist.patch_dist,
    'di_blend': patch_floor_diblend.patch,
    'fx_gate': patch_floor_gate.patch,                # after click, dist_mix (they add models) and di_blend (its reader wrapper)
    'gate_sidechain': patch_floor_sidechain.patch,    # after di_blend (its bus writer and meter wrappers); under fx_gate in Block 3
    'overload_guard': patch_floor_overload.patch,     # the audio task's wait and two pointers, no other feature's; under gate_sidechain in Block 3
    'dsp_meter': patch_floor_dsp_meter.patch,         # before the other features with value texts: theirs go on to the meter's
    'dsp_browser': patch_floor_dsp_browser.patch,     # the browser's paint literal, no other feature's
    'tap_color': patch_floor_tap_color.patch,         # after dsp_meter: its value text goes before its
    'bpm': patch_floor_bpm.patch,                     # after dsp_meter (paint)
    'tuner': patch_floor_tuner.patch,                 # after dsp_meter, tap_color: its value texts go before theirs
    'gr': patch_floor_gr.patch,                       # after every feature on the tick and the paints but breathing_line
    'breathing_line': patch_floor_breathing_line.patch,   # after bpm (tick) and gr, whose shown word it reads
    'preset_color': patch_floor_preset_color.patch,   # its setting's label before menu reads it; Home paint after any
    'long_press': patch_floor_long_press.patch,
    'looper': patch_floor_looper.patch,               # the 1 Switch Looper's state machine, no other feature's
    'inst_level': patch_floor_inst_level.patch,       # after every feature with value texts: its value texts go before theirs
    'io_meter': patch_floor_iometer.patch,            # after di_blend, gate_sidechain, overload_guard (DSP), every Home paint and inst_level
    'exp_display': patch_floor_exp_display.patch,     # after long_press (it checks a function this enters) and every Home paint
    'update_screen': patch_floor_update_screen.patch, # after every Home paint
    'virtual_test': lambda d: d,                      # two virtual settings on a page of their own, nothing else
    'virtual': patch_floor_virtual.patch,             # (with the features' names) after inst_level: the setter, the knob
    'auto_gain': patch_floor_auto_gain.patch,         # after dist_mix (its models' parameter), inst_level (its reset goes on to this one's) and virtual (the setting, the setter)
    'menu': patch_floor_menu.patch,                   # after every feature with settings: their category; its value texts go before theirs
    'label_color': patch_floor_label_color.patch,     # after every feature with settings or parameters
    # after every feature that adds a model (click, dist_mix): it moves the two Dynamics lists into the tables' home
    'transient_shaper': lambda d: patch_transient_shaper.patch(d, amp=kp),
    'save_fix': patch_floor_save_fix.patch,           # the save's two reads, no other feature's
    'blocks_off': patch_floor_blocks_off.patch,       # after click, whose block it is for
    'edit_keep': patch_floor_edit_keep.patch,         # two functions' entries, no other feature's
    'splash': patch_floor_splash.patch,               # Entries 0 (the boot text) and 9 (the picture), no other feature's bytes
    'store_repair': patch_floor_store_repair.patch,   # the preset store's open, no other feature's bytes
    'hang_guard': patch_floor_hang_guard.patch,       # the M4's fault vectors, no other feature's
    'nam_title': patch_floor_nam_title.patch,         # the Unbound base's title patch, no other feature's bytes
    'screen_mirror': screen_mirror,
}


WITH_SETTINGS = patch_floor_menu.WITH_SETTINGS      # these bring menu with them


def with_menu(names):
    """names, and menu with a feature that has settings, virtual with one that has virtual ones."""
    virtual = set(names) & set(patch_floor_virtual.SETTINGS)
    more = (['virtual'] if virtual else []) + (['menu'] if virtual or set(names) & set(WITH_SETTINGS) else [])
    return list(names) + [n for n in more if n not in names]


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def base_of(path):
    """(name, BASES entry) of a base file, by its MD5; any other file is refused."""
    got = md5(path)
    for name, b in BASES.items():
        if b["md5"] == got:
            return name, b
    sys.exit(f"{path}: MD5 {got}, not a pinned Floor base ("
             + ", ".join(f"{n} {b['md5']}" for n, b in BASES.items()) + ")")


def overlay(l6ia, names):
    """The base's L6IA with the named features applied, in FEATURES order."""
    unknown = sorted(set(names) - set(FEATURES))
    if unknown:
        raise SystemExit(f"floor_overlay.py: unknown feature(s) {', '.join(unknown)}; known: {', '.join(FEATURES) or 'none'}")
    names = with_menu(names)
    for name, fn in FEATURES.items():
        if name in names:
            if name == 'virtual':
                l6ia = fn(l6ia, names)
            else:
                l6ia = fn(l6ia, hidden_ag=True) if name == 'dist_mix' and 'auto_gain' in names else fn(l6ia)
    return l6ia


def fix_dinf(raw):
    """The .hxf bytes with the Floor's one dinf (kind 0, offset 0) as long as the payload HEAD names."""
    out = bytearray(raw)
    at = {c: pos + 8 for c, pos, _, _ in hxf._chunks(raw)}
    assert sum(c == b'dinf' for c, *_ in hxf._chunks(raw)) == 1, "not the Floor's one-dinf container"
    kind, _, off = struct.unpack_from('>III', raw, at[b'dinf'])
    assert (kind, off) == (0, 0), "the Floor's dinf should have kind 0 and offset 0"
    out[at[b'dinf'] + 12:at[b'dinf'] + 16] = raw[at[b'HEAD'] + 16:at[b'HEAD'] + 20]
    return bytes(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base", help="a pinned base image (.hxf): the Floor's stock file or the HX Unbound Floor base")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--features", default=os.environ.get("HX_FLOOR_FEATURES", ""))
    ap.add_argument("--no-mirror", action="store_true", help="the Unbound base without its own screen mirror")
    a = ap.parse_args()
    base_name, base = base_of(a.base)
    names = with_menu([n for n in a.features.split(",") if n])
    data, _ = kp.load_l6ia_from_any(a.base)
    data = patch_stereo_links.patch(data)           # always, and before the budget: it takes room in Entry 5
    data = patch_usb_fix.patch(data)                # always
    room = floor_budget.free(data, base)
    print(f"Base {base_name}; budget of {', '.join(names) or 'no feature'}:")
    print("\n".join(floor_budget.report(room, names)))
    bad = floor_budget.check(room, names)
    if bad:
        sys.exit(f"BUDGET ({base_name} base): " + "; ".join(bad))
    LIVE.clear()
    LIVE.update(base.get('live', {}))
    data = overlay(data, names)
    if a.no_mirror and "live" in base:
        data = patch_floor_mirror_off.patch(data, base["live"]["mirror"])
        LIVE.clear()
    work = a.out + ".l6ia"
    open(work, "wb").write(data)
    try:
        r = subprocess.run([sys.executable, os.path.join(HERE, "l6ia_verify.py"), work], capture_output=True, text=True)
        if "ALL OK" not in r.stdout:
            sys.exit("floor_overlay.py: the image failed its check\n" + r.stdout)
        bad, lines = partition_guard.check(data)
        print("\n".join(lines))
        if bad:
            sys.exit("PARTITION GUARD: " + "; ".join(bad))
        bad, lines = value_guard.check(data, kp.load_l6ia_from_any(a.base)[0])      # against the base, so Unbound's own models pass
        print("\n".join(lines))
        if bad:
            sys.exit("VALUE GUARD: " + "; ".join(bad))
        subprocess.run([sys.executable, os.path.join(HERE, "hxf.py"), "pack", work, a.out, "--donor", a.base], check=True)
        with open(a.out, "rb") as f:
            raw = f.read()
        with open(a.out, "wb") as f:
            f.write(fix_dinf(raw))
    finally:
        os.remove(work)
    if LIVE:
        with open(a.out + ".live.json", "w") as f:
            json.dump({**{k: f"{v:#x}" for k, v in LIVE.items()}, "hxf_md5": md5(a.out)}, f, indent=1)
    print(f"\nDone: {a.out} (base {base_name}, features: {', '.join(names) or 'none'}), MD5 {md5(a.out)}")


if __name__ == "__main__":
    main()
