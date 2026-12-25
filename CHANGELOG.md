# Changelog

HXtra has version numbers. Each release is a git tag with its notes on [GitHub Releases](https://github.com/wisemandenny/hxtra/releases): v1.0.0, v1.1.0, v1.1.1, v1.2.0 and v1.2.1, with v2.0.0 next. A tag is the exact source of that release's firmware build and setup page.

**Building on HXtra?** Pin a release tag (for example `git checkout v1.2.1`), not a date or a branch: `main` moves with every release and `next` with every merge.

## Before the releases: NAM A2 Lite history

These entries come from the upstream NAM A2 Lite project, before HXtra had version numbers, so each is dated and names its commit. Status labels follow its README of the time: "ran on" means a person ran that build on that unit.

## 2026-12-25

- **`hxedit_patch.py probe` has a write limit** ([docs/hx-edit.md](docs/hx-edit.md#check-it-on-the-unit-first)): `--all` wrote up to two presets for each of 80 and more blocks in one run. The probe now says before it starts how many writes a run can take, stops at 60 (`--max-writes`), reports the blocks left as not tested instead of dropped, with exit status 3, and prints the command that goes on with them after a restart (`--from-case`). Run on an HX Stomp with a limit of 12, in two parts of 11 writes with a restart between them; the cases from 24 on have not been run this way.
- **`hx_devtest.py` leaves the unit on the preset it found**: a case that ended on another preset left it loaded. The run now compares setlist and preset at the end, also after an error, and loads the first one again. When no footswitch mode shows a TAP/TUNER label, the cases that press footswitches are skipped, since in Preset mode they load presets; the upper knob is only turned once the Home screen is gone. Exit status 3 when cases were skipped. Checked on an HX Stomp, with the preset changed by a footswitch during a case, with and without an error, and with unsaved changes at the start.
- **Fix: the setup page's HX Stomp XL build is `build.py`'s again**: the page packed Entry 4 (`tools/e4_compact.py`) for the XL too, `build.py` for the HX Stomp only, so the page's XL file differed from the one the release's checks name, and the page said it was not the tested file (v1.2.1-bass.6 too). Both now give the same bytes, compared offline; not run on an XL. A new test compares the page's steps with `build.py`'s, per unit, for every combination the page offers.

## 2026-12-23

- **Fix: the setup page's HXtra bass Edit step stopped on Windows** ([docs/hx-edit.md](docs/hx-edit.md)): it reads `HX Edit.exe` for the block rows since 2026-12-21, but did not load `tools/hxedit_rows.py` ("No module named 'hxedit_rows'"). The page on the site is older than that and was not affected.
- **Upstream's Overload Guard, Hang Guard and Edit Keep are in HXtra bass** ([docs/research/features/overload-guard.md](docs/research/features/overload-guard.md), [hang-guard.md](docs/research/features/hang-guard.md), [edit-keep.md](docs/research/features/edit-keep.md)), merged from `next` 34153d42, in every build of the setup page and without a setting. Past 100% DSP load the unit keeps answering and the screen says "DSP Overload!". The knobs HXtra adds keep their values when HX Edit writes the whole preset, Distortion Mix's and the GR meter's included; on Killer Z and Bronze Master the Distortion Mix knobs go back to their defaults. Ran from RAM on an HX Stomp: the unit answered after every preset write past the limit, and the added knobs came back after the write HX Edit sends, here sent by a script. The sound during an overload was not recorded, and HX Edit itself was not run.

## 2026-12-22

- **Instrument Level** ([web/features.html](web/features.html#instrument-level), `HX_INST_LEVEL=1`): Global Settings > Instrument holds seven instruments with a name and a level from −15 to +15 dB each, and a preset's Guitar Pad also takes a level from −12 to +12 dB. Both set the stock app's own input gain at the instrument input, so there is no new DSP code. The I/O Meters show the input with the level. Ran from RAM on an HX Stomp with a test build that takes USB 5/6 as the instrument: the levels are within 0.1 dB of the setting; flashed, the values and names stay across a power cycle. A copy of HX Edit made with `tools/hxedit_patch.py patch` or the setup page lists the Guitar Pad's levels too and keeps them through export and import (run on macOS). The installed HX Edit knows only Global, Off and On: it shows a level as On and exports it as On. Guitar Pad levels measured from the instrument jack on a flashed HX Stomp: within 0.001 dB of the setting.

## 2026-12-21

- **GR meter: in the Edit view a number at Top sits at the middle line** ([web/features.html](web/features.html#gr-meter)): the Edit view's top row holds the page count (such as 2/75), and a number at Top (Show dB or Segment Size Number) at its bar's end overlapped it, both unreadable. In the Edit view it now sits at the middle line's right end (left in Reverse), as at Middle, and the middle line and the Breathing Line give way to it there; the bars stay at Top, and on the Home screen the number stays at its bar's end.
- **The Breathing Line runs beside a GR number** ([web/features.html](web/features.html#gr-meter)): with Show dB or Segment Size Number, the line hid at every Mtr Pos, since the number used to sit on the middle line. Each number now sits at its bars' end, so the line runs at Top, Bottom, Left and Right as with the lights alone, and still yields at Middle.
- **Docs: a serial preset comes back parallel after a `.hlx` export and import** ([docs/hx-edit.md](docs/hx-edit.md#more-blocks-both-rows)): the file has no place for it; all blocks and values come back. Ran on an HX Stomp with HXtra bass Edit: a serial preset with 15 blocks came back parallel, a parallel one with 16 unchanged. After the import, set the Output block to Serial at the unit.
- **HXtra bass Edit shows both block rows on Windows too** ([docs/hx-edit.md](docs/hx-edit.md#more-blocks-both-rows)), not yet run on a Windows PC: for a build whose More Blocks takes both rows, `tools/hxedit_patch.py patch` and the setup page change the copy's `HX Edit.exe` of HX Edit 3.82 (51 instructions and two small functions of our own in padding, the same places as on the Mac, by address in this one file, known by its SHA-256). Line 6's signature is taken off the copy's `HX Edit.exe`, as the change breaks it; the installed HX Edit stays as it is. Any other `HX Edit.exe` stays as it is and shows the top row only. `check` says which code shows both rows.
- **HXtra bass Edit shows both block rows on Intel Macs too** ([docs/hx-edit.md](docs/hx-edit.md#more-blocks-both-rows)): `tools/hxedit_patch.py patch` now changes the x86_64 code of HX Edit 3.82 as well (63 instructions, in place, found by function name and the instructions around them), so a copy shows and edits both rows on an Intel Mac and under Rosetta. `check` says which code shows both rows. Ran on an HX Stomp under Rosetta: both rows shown, paste into an empty place (parallel and serial), a move to the bottom row, and a model set at the unit in an empty place. Windows still shows the top row only.
- **Auto-Gain is Off by default again, as upstream** ([web/features.html](web/features.html#distortion-crossover)): a new unit behaves like stock firmware until the player turns Global Settings > Distortion > Dist Mix Auto-Gain on, once. The setting reads Off after the update, also on a unit that had it On in v1.2.1-bass.6 (that build kept it at another place).
- **GR meter: a number for each compressor, at its bar's end** ([web/features.html](web/features.html#gr-meter)): Number and Show dB now show each compressor's own reduction (a 3-Band Comp: the largest of its bands) at the end of its bar, instead of the largest of all at the middle line's end. Middle, Top and Bottom: beside the right end, the left in Reverse; Left and Right: beside the bar's bottom end, its top in Reverse; always on the screen. Two numbers at the same position move apart just far enough not to touch; at Left or Right they sit side by side. The Edit view shows the selected compressor's number alone. The HX Stomp now meters the preset's first two compressors, as the Helix Floor does (it was three; the XL keeps three). Ran on an HX Stomp from RAM: two compressors show two numbers at every position and size, apart at Middle; a third compressor gets none; one compressor's number stands at its bar's end at every position. Not verified on an HX Stomp XL.
- **Fix: the Breathing Line no longer leaves a coloured strip beside a GR meter at Middle** ([web/features.html](web/features.html#gr-meter)): loading a preset, the meter could read as off for a moment while its lights still had the middle line's four segments. The line was then drawn at the lights' height across the whole width and stayed to the right of the lights and in their gaps until the next full repaint. On the Home screen the line now draws only while all four segments are the stock middle line's, 80 px wide.
- **Fix: paste a block into an empty place with 15 blocks** ([docs/hx-edit.md](docs/hx-edit.md#more-blocks-both-rows)): HXtra bass Edit refused to paste a copied block into the last empty place of a More Blocks preset that takes both rows. HX Edit gives a pasted block a free number and searched only the HX Stomp's 8; `tools/hxedit_patch.py patch` now lets it search all 16 (67 instructions changed instead of 66). Ran on an HX Stomp from RAM: with 15 blocks, a block pasted into the empty place of the top or the bottom row arrives as HX Edit shows it, the other blocks unchanged. Copies made before refuse the paste; `check` names them, make a new copy.
- **Fix: a model set at the unit in an empty place shows in HX Edit with 15 blocks** ([docs/hx-edit.md](docs/hx-edit.md#more-blocks-both-rows)): with 8 or more blocks in a More Blocks preset, choosing a model at the HX Stomp for an empty place while HXtra bass Edit was open left that place empty in HX Edit, though the unit had the block. HX Edit gives such a block a free number the same way as a paste and searched only the HX Stomp's 8; `tools/hxedit_patch.py patch` now lets it search all 16 (68 instructions changed). Ran on an HX Stomp from RAM: with 15 blocks, a model set at the unit in the empty place of the bottom row shows in HX Edit at once. Changing the model of a block already there worked before. Copies made before 2026-12-21 (also those with the paste fix) are named by `check`: make a new copy.

## 2026-12-20

- **`hxedit_patch.py probe` tests path A's Output block** ([docs/hx-edit.md](docs/hx-edit.md#check-it-on-the-unit-first)): DI Blend and DI Delay sit in a block with a fixed place, which the probe reported as "NOT TESTED, block kind unknown". It now writes that block with values other than the defaults and reads it back. Run on an HX Stomp, builds started from RAM: 11 of 11 accepted on a build with DI Blend and DI Delay; the same image probed on a build without them: the Output block is refused, 10 of 11.
- **HXtra bass Edit shows and edits both block rows of More Blocks** ([docs/hx-edit.md](docs/hx-edit.md#more-blocks-both-rows)): for a build whose More Blocks takes both rows from HX Edit, `tools/hxedit_patch.py patch` also changes the copy's program (Macs with Apple silicon, HX Edit 3.82). Ran on an HX Stomp from RAM with parallel and serial presets: blocks dragged between others arrive as HX Edit shows them, and a serial preset stays serial. The setup page's copy, Intel Macs and Windows show the top row only, as before.
- **GR meter for several compressors, in every build** ([web/features.html](web/features.html#gr-meter)): the meter now reads the gain reduction each compressor already reports (its stock `GainEvent` events) instead of measuring it with code of its own on the DSP. Each compressor with Mtr Size on gets its own bar, at its own position, direction and size; the 3-Band Comp is new and has a bar for each band. Six bars at most, from the first three compressors in the preset. Ran on an HX Stomp from RAM with every DSP feature in the build: the Deluxe Comp's bar and the 3-Band Comp's three bars follow the signal and clear after it. No switch any more (`HX_GR` does nothing), no DSP code: 732 words of Block 3 and 3,300 bytes of Entry 2 are free again, so NAM A2 Lite keeps all its blocks beside it. Off by default, as before. On the HX Stomp XL only the first bar shows, not verified on a unit. Also open upstream as [#352](https://github.com/wisemandenny/hxtra/pull/352).
- **Merged upstream `next` at `c2ca903`**: I/O Meters, Hold Time and the blink after a hold (Foot Switch Long Press), tail presets in More Blocks (row B's blocks after the Merge), MIDI CC 20..24 pressing FS6..FS10 once, the Footswitch View's Menu, XL tuner note names with sharps. `next` now has Distortion Mix too (a port of this fork's): HXtra bass takes its Auto-Gain (one DSP box with the knobs, `HX_DIST_XOVER`; `HX_AUTO_GAIN` is gone) and keeps Dry Align (and kept Auto-Gain on by default until 2026-12-21, above). The I/O Meters are a DSP box here (`next` has them in every build), as beside 2 NAM slots they don't fit with every other DSP feature. The setup page offers 2 NAM slots at most, as `next` does. A whole preset HX Edit writes over a tail preset is refused, also from HXtra bass Edit. The GR meter stays this fork's own (bars from `GainEvent`, several compressors) and takes over `next`'s number, below.
- **GR meter: Segment Size Number and a new Show dB** ([web/features.html](web/features.html#gr-meter)), from upstream `next`: Number shows the reduction alone in tenths (`-18.1dB`); Show dB adds it in whole dB (`-8dB`). Both stand in the knob values' font at the right end of the middle line (the left end in Reverse), wherever the meter is, and replace the small `-08db` readouts beside each bar. With several bars on the screen the number is the largest reduction among them, for a 3-Band Comp of its three bands. Large's lights are 23 px wide instead of 30 at Middle, Top and Bottom, so all ten stay clear of the number and keep their width with and without it; Small's 24 segments are evenly spaced. A 3-Band Comp's three bars stand as a thin stack (3, 5, 6 or 7 px each) round the middle line. HX Stomp only. Ran on an HX Stomp from RAM at every position and size. The one number for all bars is replaced on 2026-12-21, above.

## 2026-12-18

- **Dry Align for Distortion Mix** ([web/features.html](web/features.html#distortion-crossover)): the clean path of the Mix knob is delayed by the wet path's own latency, fixed per block (a few samples, 1 sample on Zero Amp and Bronze Master), so clean and drive add in step and Mix has no comb filter. Measured: Mix 0 % matches the stock delay of all 24 blocks checked (deviation 0 samples). Mix 50 % is 0.5 dB quieter at every block measured, the ends are unchanged. Mix knob stays as before; no new knob.
- **Transient Shaper** ([web/features.html](web/features.html#transient-shaper)): the stock firmware's hidden Dynamics block (preset IDs 586 mono, 587 stereo) in the browser at the end of Dynamics > Mono and Stereo. The stock preset load takes a block's kind only from the browser lists, so stock firmware can't add the block and drops a preset that holds it; `tools/patch_transient_shaper.py` adds one browser item per model (Entry 0 data, no code; build.py `HX_TRANSIENT_SHAPER=1`, in every web page build). `tools/hxedit_patch.py` removes the `"hidden"` HX Edit's catalog gives a model the image lists and stock does not, so HXtra bass Edit shows it.
- **DI Delay** ([web/features.html](web/features.html#di-blend)): a fifth knob on path A's Output block, on its second page, plays DI Blend's signal 0 to 20 ms later in 0.1 ms steps (a ring in DDR2 memory). Amps, cabs and some effects delay the processed sound, most of all in the lows; a DI delayed by about as much lines up with it again. Saved with the preset, presets without it load with 0 ms; HXtra bass Edit shows and keeps it. Ran on an HX Stomp from RAM and installed: the DI came exactly that many samples later at every setting tested, per snapshot too, after a cold start and through an HX Edit export and import.
- **Merged upstream `next` at `666b562`** (2026-12-17): Lit Snapshot Switches, More Snapshots' CC 69 out, more Hold values for Long press, More Blocks' Lower Knob switch in place, EXP Display holding MIDI CC 1/2, virtual settings kept through HX Edit's Global Settings upload, HX Stomp XL fixes. `next` now has DI Blend too (a port of this fork's); HXtra bass takes its Path A Out handling (no DI on Send/USB and USB Only; without USB monitoring in the build, Path A Out reads as Main) and keeps DI Delay on top.
- **Fix: Distortion Mix's Auto-Gain with the Phones block** (in v1.2.1-bass.6): in a build with both, the Phones block's codes on the USB Input Trim channel (trim + 1000 · K, K 5 to 24) fell in Auto-Gain's band (5000 to 24999) and could be read as Auto-Gain settings. Auto-Gain's band is now trim + 10000 · (5 + off), 50000 and 60000, clear of USB monitoring, the Phones block, USB In 3/4 Trim and DI Blend. Found by upstream's `test_usb34_trim`. Ran on an HX Stomp from RAM: the level step between Auto-Gain On and Off is the same (13.2 dB on a Teemah! at Mix 100 %) at all five Phones Monitor settings, with and without the Phones block.
- **Setup page says what an HX Stomp XL build holds (#4):** an XL build has no choices; it always holds every feature ported to the XL (the GR meter, the FX Loop gate, the gate's input sidechain, the metronome, USB monitoring and the display features). DI Blend, Distortion Mix with auto-gain, the MIDI and Phones blocks and Hold Sustain are HX Stomp only. The page used to show an empty step 2 on the XL without saying why; step 1 and step 2 say it now, in every language.

## 2026-12-12: v1.2.1-bass.6

- **Release v1.2.1-bass.6:** built on upstream `next` at `33e40e1` (2026-12-11), not on the release v1.2.1, so it already holds changes for the next upstream release (1.3.0, not out yet). From `next`: the MIDI and Phones blocks, Hold Sustain, Volume Off, Phones Monitor Dry and Input, Main+Snd, the Phones block sending to the phones only in HP Block mode, Metronome and Hold Sustain starting off, More snapshots' bank B fixes, Breathing Line Thick, the GR meter's Segment Size and Show dB, Label Color in Global Settings > Displays, Footswitch View tiles for Command Center commands, Long Press with the Command Center, more Block 3 room, and the HX Stomp XL on the setup page. From HXtra bass: the Save Fix in every build (also merged upstream).
- **HXtra bass Edit knows the MIDI, Phones and Hold Sustain blocks:** HX Edit's browser lists them under Modulation › Mono, Send/Return › Mono and Pitch/Synth › Mono, and a dB knob that reads Off at its minimum (Hold Sustain's levels) shows its real value instead of ten times it. HX Edit knows the MIDI and Phones blocks as HD2_MidiMono and HD2_PhoneMono, the form it looks for when it reads an `.hlx` file and sends a knob change; under the unit's bare names it dropped both blocks on import and its knob changes never reached the unit. Ran on an HX Stomp with v1.2.1-bass.6 installed and HXtra bass Edit for Mac: export, import and live knob changes keep all three blocks.

## 2026-12-11

- **Known issues corrected again:** HX Edit's full backup (`.hxb`) doesn't fail because of firmware 3.80. On a Mac it shows nothing when the backup folder it remembers is missing; the README says how to fix that.

## 2026-12-10

- **Save Fix: saved presets no longer come back one byte short** (in every build, no setting). Before a save, the stock firmware copies each snapshot controller's live value into the snapshot; when that read fails it stores whatever was on the stack, and a value of an unknown type is then written as nothing. The preset is one byte short from there on and HX Edit and the unit can no longer read it. Seen with HX Edit's Save on a preset with two NAM blocks (8 saves of 9), on stock 3.80 too, and only by chance not on the unit's own save, which runs the same code. HXtra now sets the value to nil before the read, which is what a failed read leaves. Tested in unicorn against the stock code (`tests/test_save_fix.py`). Ran on an HX Stomp, installed: 10 HX Edit saves of the same two-NAM preset, all 10 complete and byte for byte the same as a good save on stock (stock before: 8 of 9 one byte short).

## 2026-12-06

- **DI Blend on one page with Pan and Level.** Path A's Output block now shows Pan, Level and DI Blend as its three knobs; the stock `select` knob, which only says which output the block feeds, is hidden on the unit. Presets keep all four values, so nothing changes in sound or in saved files. The screen redraws the knob when its value changes (a first build changed the sound but left the number standing). Ran on an HX Stomp from RAM: knob 3 turns DI Blend and the screen follows, `select` stays as saved, and the levels match those of v1.2.1-bass.4.
- **HXtra bass Edit on Windows** (new, tested on few computers so far): drop or pick the `HX Edit` folder on the setup page, then run `Install HXtra bass Edit.cmd` from the zip. It copies HX Edit to `%LOCALAPPDATA%\Programs\HXtra bass Edit`, lays in the patched files and makes a Start-menu shortcut; `HX Edit.exe` itself is never changed ([docs/hx-edit.md](docs/hx-edit.md)).
- **The release builds in parallel:** `release.py --jobs` builds the setup page's combinations on every core but two at once, each in its own directory (`build.py --work`); the files come out the same.

## 2026-12-05

- **DI Blend** ([web/features.html](web/features.html#di-blend)): a fourth knob on path A's Output block, next to Pan and Level, mixes the unprocessed input under the processed sound, like a second DI track. Off (the default) or −120 to +12 dB; the DI's level is DI Blend plus Output Level. It goes to Main L/R, the phones and USB 1/2 with no delay against the processed sound and has no filter. Saved with the preset; presets without it load with DI Blend Off; a value per snapshot needs the knob assigned to the Snapshot controller. A DSP feature on the setup page (`HX_DI_BLEND`); HXtra bass Edit shows the knob and keeps it in exports.
- Ran on an HX Stomp, installed and from RAM: the DI level matched to 0.001 dB at every setting tested (knob, Output Level, snapshots, preset changes by footswitch, a cold start, an HX Edit export and import), and a listening test with a bass passed.

## 2026-12-03

- **Known issue: don't save presets during a RAM run.** On the first RAM run of v1.2.1-bass.3 after power-on, saved presets came back empty or with blocks from other presets, and a save can still reach the unit. Installed, the same build saved and reloaded every preset normally. README, [RAM_RUN.md](RAM_RUN.md), `docs/building.md` and the setup page no longer say that nothing is written to the unit.

## 2026-12-02

- **Distortion Mix: one Mix knob with Auto-Gain** (`ba4d15e`, [web/features.html](web/features.html#distortion-crossover)). The mono distortions get Frequency, Mode and Mix in place of Dry Level and Wet Level (Blend on Megaphone and Bitcrusher, which have a Mix of their own; Minotaur gets Mix too, Obsidian 7000 keeps Frequency and Mode). Mix 0 % is the clean input alone, 100 % the drive alone. Auto-Gain lowers the drive by as much as it sounds louder than its input, measured per block over its Gain knob with a bass riff and weighted by ear, so a block keeps about the same loudness at every Mix. Regal Bass DI stays stock.
- **Auto-Gain switch:** Global Settings > Distortion > Dist Mix Auto-Gain (On by default). Off leaves the drive at the block's own level, so Mix 100 % is as loud as on stock firmware. A DSP feature of its own on the setup page (`HX_AUTO_GAIN`).
- Ran on an HX Stomp from RAM: Mix 100 % has the latency of stock, Mix 0 % equals the dry input; a listening test of Auto-Gain, the Mix curve and the comb filtering at in-between Mix values passed.
- **Presets from v1.2.1-bass.2** with a mono distortion or Regal Bass DI don't load on v1.2.1-bass.3: the HX Stomp drops the whole preset (tested from RAM with the unit's edit buffer). Export them with the installed HX Edit before the update ([Known issues](README.md#known-issues)).

## 2026-12-01

- **The patched copy is HXtra bass Edit.** `hxedit_patch.py` names the copy HXtra bass Edit (menu bar, Dock, app menu; `--name` for another) and gives it HX Edit's icon with an orange "bass" band, drawn on your Mac from your own HX Edit. It keeps HX Edit's bundle ID, so the two never run at the same time.
- **First start on the Mac:** the copy is signed ad hoc, so macOS blocks its first start and offers only Move to Trash or Done. Click Done, then Open Anyway under System Settings > Privacy & Security (far down, under Security), and enter your password ([docs/hx-edit.md](docs/hx-edit.md#first-start-on-the-mac)).
- **HX Edit counts DSP as the build does.** The copy takes each block's DSP cost from your `.hxf` and raises HX Edit's figure by what the build adds: NAM A2 Lite 22.75 % instead of Xenomorph Fuzz's 10 %, Distortion Mix 1 % per distortion, the FX Loop gate and Input Sidechain their few tenths. So HX Edit no longer lets through a preset the unit refuses.
- **NAM A2 Lite under Amp > NAM** in the copy's block browser, where the HX Stomp lists it, instead of Distortion > Mono. `.hlx` files stay as before.
- **NAM A2 Lite's values read right:** Polarity Normal/Inverted, Q 0.7/1.4/2.8, Model as a number. HX Edit shows both Xenomorph Fuzz variants through one entry, so a Xenomorph Fuzz Stereo block shows as NAM A2 Lite too. `--keep-xenomorph` leaves Xenomorph Fuzz as it is; NAM A2 Lite then shows as Xenomorph Fuzz, as in stock HX Edit.
- Checked against the files and HX Edit 3.82's catalog with an upstream HXtra build and v1.2.1-bass.2. Ran on an HX Stomp with v1.2.1-bass.2 from RAM and HX Edit 3.82 on macOS: the name, Amp > NAM and NAM's values, a copy patched with `--keep-xenomorph` showing both Xenomorph Fuzz variants as stock does, the icon in the Dock, and the DSP count: the copy greys out a block the unit refuses, which stock HX Edit offers. With the copy, a preset with two NAM A2 Lite blocks and every HXtra knob was exported, changed, imported and read back on the unit, with v1.2.1-bass.2 and with an upstream HXtra build; moving a NAM A2 Lite block in HX Edit keeps both blocks and their values.

## 2026-11-30

- **HX Edit shows NAM A2 Lite by name.** `hxedit_patch.py` gives the copy's Xenomorph Fuzz Mono entry NAM's name and knob names (edit view and block browser), and keeps Xenomorph Fuzz under Stereo as it was. Values and `.hlx` files stay as before ([docs/hx-edit.md](docs/hx-edit.md)).

## 2026-11-28

- **Features page: HX Edit with HXtra knobs** has its own card and a row under HXtra bass, in every language. Distortion Mix, FX Loop Noise Gate and Noise Gate Input Sidechain now say that the installed HX Edit drops their knobs and a patched copy keeps them.

## 2026-11-27

- **HX Edit with HXtra knobs** ([docs/hx-edit.md](docs/hx-edit.md)). `tools/hxedit_patch.py` teaches a copy of HX Edit the knobs your build adds (Distortion Mix, GR meter, FX Loop gate, Input Sidechain), so it shows them and its `.hlx` and `.hls` exports keep them. It reads the knobs from your `.hxf` and holds no Line 6 data; `probe` checks on the unit that the copy fits the running build. Ran on an HX Stomp with v1.2.1-bass.2 from RAM and HX Edit 3.82 on macOS.
- **HX Edit keeps the Metronome block.** `hxedit_patch.py` also adds the Metronome (preset ID 181) to the copy: HX Edit lists it under Looper > Mono, shows its knobs, and its exports and imports keep it. Without this, HX Edit exported the block with no values and an import dropped it. The copy loses the Helix Floor output model that HX Edit kept under 181; the HX Stomp doesn't use it. Ran on an HX Stomp with v1.2.1-bass.2 from RAM and HX Edit 3.82 on macOS: exported, imported with changed values, read back on the unit.
- **Known issues corrected:** HX Edit's full backup (`.hxb`) fails with firmware 3.80 on stock firmware too, so it isn't caused by HXtra.

## 2026-11-06

- **Loudness normalisation.** The converter (`tools/nam2ir.py` and the web page) stores a capture's loudness in the `.wav`, and the amp brings its output to −18 dB, as the NAM plugin's Normalized mode does. `.wav` files from older converters play as before. A capture converted again plays at a new volume. The converter also refuses captures not trained at 48 kHz and models that aren't the A2 shape. Builds: HX Stomp a37659d0 (ran on an HX Stomp from RAM; test suite 48 pass, 0 fail, 1 skip), HX Stomp XL 8918ab60 (not run on an XL), HX Effects 2efb9879 (not run on an HX Effects).
- **HX Effects: the capture's name in overview mode** (`26271c2`, PR #9 by Jerry Chuang). The scribble strip shows "Model: name" while Model turns, and the strips and parameter view show Model as a slot number (1..128). This build (MD5 4d2a4a8a) ran on an HX Effects.
- **README and setup page name all three units** (HX Stomp, HX Stomp XL, HX Effects), with a table of what differs between them.

## 2026-11-05

- **On-unit QA tools** (`eecdc60`, [QA.md](QA.md)). `tools/hx_smoke.py` runs a build from RAM and tests it over USB: NAM blocks, knobs, presets, the DSP budget, a stock block of each category, and the recorded audio. It also adds the USB control (`hx_ctl.py`), a one-step RAM run (`hx_ramrun.sh`), a reamp tool and the factory-preset sweep. The suite from this repository ran on an HX Stomp against the Stomp build (MD5 e6431a5f): 48 pass, 0 fail, 1 skip.
- **Research notes** (`388ecc3`, [docs/research/](docs/research/README.md)). Measurements and studies from the work: DSP load, the two-amp limit, why HX Edit dropped NAM blocks, input calibration, the factory-preset sweep. They also cover NAM A2 Full and the Helix Floor, both stopped.
- **HX Effects: NAM under Distortion → Mono** (`675c333`, PR #6 by Jerry Chuang). NAM now sits in Xenomorph Fuzz Mono's own place in the list, and Mid Freq and Q make room for the capture's name. This build ran on an HX Effects. The scribble strips still show the Model number, not the name.

## 2026-11-04

- **Ten knobs and a tone stack** (`f88f347`). Bass, a sweepable Mid with Q, Treble and High Cut come after the model, each ±12 dB and flat at 5.0. The knobs are in live order, with Input, Treble and Output on page 1.
  - NAM moves to Xenomorph Fuzz Mono's preset ID (555), so HX Edit keeps the blocks. MM4 Frequency Shifter is back.
  - **Presets saved with an earlier build don't open NAM in this one:** re-add the block.
- **HX Effects support** (`f88f347`), under Distortion → NAM. There is no RAM run for the HX Effects.

## 2026-11-03

- **HX Edit keeps NAM blocks** (`e091746`). HX Edit rewrites a whole preset for some edits and leaves out any model it doesn't know. NAM therefore took MM4 Frequency Shifter's preset ID (461), with four knobs: Model, Polarity, Input and Output. It moved from 147/148 to 461, so older presets need the block re-added.
- **No tone bands, DSP cost 2220** (`90f5ab5`). The four-knob layout came to the HX Stomp XL too.

## 2026-10-31

- **23.1% of the DSP a block** (`0ebc830`, `b59c8a0`). The far layers' rings moved into the block's own DM and PM memory. DSP cost is now 2275, and three NAM blocks leave room for a stereo Simple Delay.

## 2026-10-30

- **Up to three NAM blocks** (`0f31004`, `362ad2e`). The third goes under Distortion → NAM (preset ID 148), so the two-amp limit doesn't stop it. The kernel dropped from 26.9% to 24% a block.

## 2026-10-29

- **Several NAM blocks, each with its own capture, and the IR name in the block title** (`d5e3010`). The Model knob picks the User IR slot.
- **Knob changes** (`aedc853`, `7f3c9a7`, `387954e`). A Polarity knob was added, and Drive is shown as Input. The built-in model is gone: captures come only from the User IR slots.

## 2026-10-28

- **Run a build from RAM** (`6b340c3`, [RAM_RUN.md](RAM_RUN.md)). You can try a build from the setup page (WebUSB) or from `tools/hxf_ram.py`, and nothing is written to the eMMC. It ran on an HX Stomp, and on an XL from the setup page.
- **Input level from the capture** (`4cd7f15`, `1b280ef`). The kernel trims the input by 11.5 dBu minus the capture's `input_level_dbu`.

## 2026-10-27

- **Setup page** (`4508be0`, `a4f30e3`). It builds the firmware in the browser and guides you through the whole setup, in 10 languages.
- **HX Stomp XL build** (`6e42562`).
- **Smooth model changes** (`358a04f`, `b2d0b6e`). Changing the model crossfades with no gap, and there's no pop when you change it in silence.
- **Tests and CI** (`ba8e0b7`): a pytest suite, run by GitHub Actions.

## 2026-10-26

- **First release** (`9703157`, `3a77d6f`). NAM A2 Lite is built into the stock HX Stomp 3.80.0 firmware, and a web converter turns a `.nam` capture into a User IR.
