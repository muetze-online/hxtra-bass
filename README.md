<div align="center">

<a href="https://muetze-online.github.io/loxtra/web/"><img src="docs/assets/banner.svg" alt="LoXtra: build your own firmware" width="100%"></a>

**[Setup page](https://muetze-online.github.io/loxtra/web/)** · **[All features, with videos](https://muetze-online.github.io/loxtra/web/features.html)** · **[Release notes](https://github.com/muetze-online/loxtra/releases/latest)**

[![Release](https://img.shields.io/github/v/release/muetze-online/loxtra?style=flat-square&color=0097e4&label=release)](https://github.com/muetze-online/loxtra/releases/latest)
[![License: GPL-3.0](https://img.shields.io/github/license/muetze-online/loxtra?style=flat-square&color=blue)](LICENSE)
[![Last commit](https://img.shields.io/github/last-commit/muetze-online/loxtra/bass?style=flat-square)](https://github.com/muetze-online/loxtra/commits/bass)

<p><a href="https://muetze-online.github.io/loxtra/web/features.html#distortion-crossover"><img src="docs/assets/loxtra-stomp.jpg" width="560" alt="muetze's blue HX Stomp running LoXtra: Distortion Mix on a Teemah!, with the added knobs Mode and Mix"></a></p>

</div>

**BYOFX: build your own firmware.** Works with the Line 6 HX Stomp, HX Stomp XL and, new in LoXtra 2.0, the Helix Floor. Based on [HXtra](https://github.com/wisemandenny/hxtra) by wisemandenny.

> [!CAUTION]
> **HX Stomp XL: NOT TESTED.** muetze has not tested LoXtra on an HX Stomp XL. Use it there at your own risk.

> **LoXtra 2.0, by muetze** (called HXtra bass until v1.2.1-bass.6; from 2.0 on LoXtra counts its own versions, so LoXtra 2.0 is not HXtra v2.0.0)**:** a bass player's fork of [HXtra](https://github.com/wisemandenny/hxtra) by wisemandenny, built on upstream [`next` @ `687a396`](https://github.com/wisemandenny/hxtra/commit/687a396) (2026-12-31, after v1.2.1). Three things set it apart:
>
> - **[LoXtra features](#loxtra-features):** [Instrument Level](#-instrument-level) (a global setting: one level per instrument for all presets), [Preset Input Level](#-preset-input-level) (an input level of its own for each preset), [Distortion Mix + Auto-Gain](#-distortion-mix--auto-gain) and [DI Blend](#-di-blend) with the clean and the processed sound lined up in time (HXtra's `next` has different, simpler versions of these two), the [Transient Shaper](#-transient-shaper), a hidden block of the stock firmware, and [LoXtra Edit](#loxtra-edit-hx-edit-with-loxtra-knobs), a copy of HX Edit that knows the new knobs.
> - **[Done differently](#done-differently-in-loxtra):** a [gain reduction meter](#-compressor-gain-reduction-meter) for two compressors at once, and [More Blocks](#-more-blocks) and [More Snapshots](#-more-snapshots-4-6) shown in full in LoXtra Edit.
> - **The Helix Floor:** muetze ported all of it, [the features from HXtra](#from-hxtra-by-wisemandenny) included. NAM A2 Lite and DSP Usage Display there are from [Suddl3](https://github.com/Suddl3/hx-unbound-floor). The Floor's firmware has only about a quarter of the HX Stomp's free DSP memory for added features, so Hold Sustain doesn't fit; all the features offered for the Floor fit together, with NAM A2 Lite too.
>
> Not an official HXtra release; report bugs in it [here](https://github.com/muetze-online/loxtra/issues), not upstream. [Release notes](https://github.com/muetze-online/loxtra/releases/tag/v2.0.0) · [Try it from RAM first](RAM_RUN.md)

## LoXtra and HXtra compared

As of 2027-01-01. [HXtra v1.2.1](https://github.com/wisemandenny/hxtra/releases/tag/v1.2.1) is wisemandenny's current release (2026-11-19), `next` its development version, not released yet ([`fe9f0a7`](https://github.com/wisemandenny/hxtra/commit/fe9f0a77), 2026-12-31). The LoXtra column is LoXtra 2.0, which holds `next` up to [`687a396`](https://github.com/wisemandenny/hxtra/commit/687a396) and two later fixes.

| | HXtra v1.2.1 | HXtra `next` | LoXtra |
|---|---|---|---|
| [Helix Floor](https://muetze-online.github.io/loxtra/web/features.html#helix-floor) | – | – | ✓ ported by muetze |
| All features of HXtra v1.2.1, such as BPM Display, Metronome, More Snapshots and NAM A2 Lite | ✓ | ✓ | ✓ |
| HXtra's newer features, such as More Blocks, EXP Display, I/O Meters, MIDI Block and Phones Block | – | ✓ | ✓ |
| HX Stomp XL, with most of the features | – | ✓ | ✓ **not tested** |
| [Instrument Level](https://muetze-online.github.io/loxtra/web/features.html#instrument-level) | – | – | ✓ |
| [Preset Input Level](https://muetze-online.github.io/loxtra/web/features.html#preset-input-level) | – | – | ✓ |
| [Distortion Mix + Auto-Gain](https://muetze-online.github.io/loxtra/web/features.html#distortion-crossover) | – | ✓ | ✓ and Dry Align (clean and drive line up in time); a more exact Mix curve, which with Frequency on also follows Gain; Auto-Gain measured again for Clawthorn Drive, Deez One Mod and Prize Drive |
| [DI Blend](https://muetze-online.github.io/loxtra/web/features.html#di-blend) | – | ✓ | ✓ and DI Delay, 0–20 ms |
| [Transient Shaper](https://muetze-online.github.io/loxtra/web/features.html#transient-shaper) | – | – | ✓ |
| [Save Fix](https://muetze-online.github.io/loxtra/web/features.html#save-fix) | – | ✓, from muetze | ✓ |
| [Gain reduction meter](https://muetze-online.github.io/loxtra/web/features.html#gr-meter) | one meter | one meter | one per compressor (the first two), 3-Band Comp included, with no DSP code of its own |
| The added knobs in HX Edit, also in exports and imports | – | – | ✓ [LoXtra Edit](docs/hx-edit.md) |
| Global Settings in a window on the Mac, saved to a file of their own and restored from it | – | – | ✓ [LoXtra Edit](docs/hx-edit.md#global-settings-on-the-mac) |
| HX Edit's Restore From Backup brings the added global settings back | – | – | ✓ |
| An imported or pasted preset doesn't take knob values from the preset before it (Edit Keep) | no Edit Keep | – | ✓, but for a preset with exactly the same blocks |

- Presets with knobs or blocks HXtra doesn't have may not load there.
- What `next` got after that isn't in LoXtra 2.0 yet. On the HX Stomp XL that includes Edit Keep and Overload Guard, which LoXtra has on the HX Stomp and the Helix Floor only.
- The two have different aims: LoXtra follows what muetze needs as a bass player, and it runs on the Helix Floor.
- HXtra is the original: the features LoXtra takes from it were built and tried there by their authors.

## LoXtra features

*By muetze, for bass, on the HX Stomp and the Helix Floor. Each feature was measured on a real HX Stomp, reamped over USB against the stock blocks, and run from RAM before it was installed and played on bass. HXtra's `next` has Distortion Mix and DI Blend too, each in a different, simpler version.*

### <img src="docs/assets/icons/instrument-level.svg" width="28" height="28" align="top" alt=""> Instrument Level

*Global Settings › LoXtra, on the HX Stomp and the Helix Floor*

**A global setting: one level per instrument, for all presets.** Set a level for each instrument once in the Global Settings and choose the one you are playing; the presets then get about the same input level from each. No block and no DSP needed.

- A level from −15 to +15 dB for each of up to seven basses or guitars. Pick the one you play in **Active Instr.**, and every preset gets it at about the same level.
- Press **Active Instr.** to name it, up to eight characters.
- It adds to a preset's own [Preset Input Level](#-preset-input-level), to at most +20 dB.
- It acts before the Input block's gate, so the gate reacts to it: with your instruments evened out, one Threshold suits them all.
- Only the instrument input changes; Return, USB and the dry signal on USB 5/6 stay as they are. At 0 dB everything sounds as on stock firmware.
- The I/O Meters show the input with the level, as the preset gets it; red still shows a clipped input at any level.

<a href="https://muetze-online.github.io/loxtra/web/features.html#instrument-level"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/preset-input-level.svg" width="28" height="28" align="top" alt=""> Preset Input Level

*Guitar Pad on the Input block. HX Stomp and Helix Floor*

**One input level per preset, saved with it.** Push the amp harder in one preset and back off in the next, with no Gain block and no DSP. A feature of its own beside [Instrument Level](#-instrument-level), which evens out your instruments for all presets; use either one or both.

- **Guitar Pad** goes on after Global, Off and On: from −12 to +12 dB. With a level the pad itself is off, even while the global Guitar Pad is on.
- It adds to the instrument's level, to at most +20 dB, and works at the instrument input only.
- It acts before the Input block's gate too: at +6 dB the gate opens at a signal 6 dB softer. A Noise Gate with Input Sidechain on and DI Blend take the signal before both levels.
- The installed HX Edit shows such a level as On and exports it as On; LoXtra Edit keeps it.

<a href="https://muetze-online.github.io/loxtra/web/features.html#preset-input-level"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/dist-xover.svg" width="28" height="28" align="top" alt=""> Distortion Mix + Auto-Gain

*Frequency, Mode and Mix knobs on the mono distortions*

**By muetze, simpler in HXtra:** HXtra's `next` has Distortion Mix in a different, simpler version. LoXtra adds Dry Align. A drive delays its signal by a few samples; mixed with a clean signal that comes earlier, some frequencies cancel out (phase cancellation) and the sound turns hollow. So LoXtra delays the clean signal to match, block by block. The Mix curve is more exact as well: with Frequency on, it also follows Gain, while HXtra's is the same at every Gain. With Auto-Gain on, Mix 50 % is off its aim by 0.3 dB on average (57 distortions measured).

- Clean lows under a driven top, for bass and for parallel drive: only the input above Frequency goes into the drive, and the clean input is mixed back in after the block.
- **Frequency** (Off, 20–1000 Hz) sets where the drive starts. **Mode** sets what the clean signal carries: the full range (Full) or only what lies below Frequency (Xover, a 4th-order Linkwitz-Riley crossover), so the clean lows and the driven top meet at Frequency.
- **Mix** (0–100 %) sets the balance: 0 % is the clean input alone, 100 % the drive alone. The block's own Level still sets the volume of the whole block.
- **Auto-Gain** is a global setting, On or Off for all presets (Global Settings > LoXtra > Auto-Gain Dist Mix, on the Helix Floor Dist Mix Auto-Gain, **Off by default**, as in upstream HXtra). Off, the drive keeps its stock level. On, the block stays about as loud as its clean input, whatever Gain, Frequency and Mix are set to. How it works: a drive sounds louder than the clean input, and more so the higher its Gain. Mix lowers the drive by that much, measured on each block over its Gain knob and weighted by ear, so the block stays about as loud as its input at every Mix and Gain, and turning Mix or Gain changes the sound more than the volume. How far depends on the block (second graph); with Frequency on, the drive's share is raised again for the lows it no longer gets. Every block has its own curves: Gain, Frequency and Mix were measured on all 57 distortions with Auto-Gain, and the curves for Frequency and Mix also follow Gain.
- At the defaults (Frequency Off, Mix 100 %, Full, Auto-Gain Off) a block sounds as on stock firmware. With Auto-Gain On it sits at the volume of its clean input: for the stock volume, turn its Level up by the drop in the second graph.
- Where Auto-Gain is off the mark: between Gain 0 and 1.25 on Valve Driver, Pocket Fuzz, Classic Distortion and Deranged Master, whose drive is silent at Gain 0. With Mix in between, the block is quieter there than its input: at Gain 0.6 and Mix 50 % by about 2.5 dB with Frequency at 300 Hz in Full, and by about 9 dB at 200 Hz in Xover (Valve Driver and Pocket Fuzz, measured). And Auto-Gain is matched to a bass at playing level: played much softer, a drive distorts less and loses more to Frequency than Auto-Gain gives back. Pocket Fuzz at Drive 5 and Frequency 500 Hz loses 5 dB at playing level and 13.5 dB played 16 dB softer, and gets 5 dB back either way. Both are known and stay as they are.
- **Dry Align** (LoXtra 2.0): the clean path of the Mix knob is delayed by the drive's own latency, fixed per block (a few samples), so clean and drive add in step and Mix makes no comb filter. Mix 0 % matches the stock block's delay; Mix 50 % is 0.5 dB quieter than in v1.2.1-bass.6, the ends are unchanged. No new knob.
- Every mono distortion, the 17 legacy ones included. Obsidian 7000, which mixes a clean path of its own, gets Frequency and Mode only; Minotaur gets Mix as well. Pillars names the new Mode knob Crossover. Kinky Boost, Vital Boost, Regal Bass DI and the stereo distortions stay stock; Xenomorph Fuzz gets the knobs only in a build without NAM A2 Lite.
- Each of these blocks then counts 1% more toward the DSP limit. It goes with every choice on the setup page, 3 NAM A2 Lite blocks included.

<img src="docs/assets/dist-mix-levels.svg" width="760" alt="Loudness of drive and clean over Mix with Auto-Gain, Teemah!, the same at every Gain">

<img src="docs/assets/dist-autogain.svg" width="760" alt="Auto-Gain: wet level at Mix 100 % over Gain, median of all blocks with Mix, the three most different ones, Teemah! and Clawthorn Drive">

The graphs are drawn from the same curves the firmware writes (`tools/patch_dist.py`), not from a recording.

<a href="https://muetze-online.github.io/loxtra/web/features.html#distortion-crossover"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/di-blend.svg" width="28" height="28" align="top" alt=""> DI Blend

*Path A's Output block, knob DI Blend (next to Pan and Level); DI Delay on the next page*

**By muetze, simpler in HXtra:** HXtra's `next` has DI Blend in a different, simpler version, as a level knob. LoXtra adds DI Delay, to line the DI up with your chain and reduce phase cancellation.

- Mixes the unprocessed input under the processed sound, like a second DI track: Off (the default) or −120 to +12 dB, saved with the preset.
- The DI's level is DI Blend plus Output Level, so the balance stays when you turn Output Level. It goes to Main L/R, the phones and USB 1/2. With Path A Out on Send/USB or USB Only it stays silent.
- The DI comes straight from the input and skips every block. The processed sound comes later: how much depends on how many blocks are on and on the sum of their latencies. Mixed, the two can cancel each other in places, which makes the sound thin.
- **DI Delay**, on the Output block's second page, lets the DI wait for the chain: 0 to 20 ms in 0.1 ms steps. Presets without the knob load with 0 ms.
- Full range on purpose, no filter: with a cab block it brings back the lows and highs the cab cuts. Presets without the knob load with DI Blend Off.

<a href="https://muetze-online.github.io/loxtra/web/features.html#di-blend"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/transient-shaper.svg" width="28" height="28" align="top" alt=""> Transient Shaper

*Model browser: Dynamics > Mono and Dynamics > Stereo, after Autoswell*

- A hidden block: the stock firmware 3.80 holds a complete Transient Shaper, Line 6's own code and knobs, but lists it in no browser. Line 6 has not enabled it, presumably for a reason; which one isn't known. On stock firmware it can't be added, and a preset that holds it doesn't load. LoXtra lists it (`tools/patch_transient_shaper.py`, Entry 0 data only).
- Knobs as stock: Attack and Sustain −30 to +30 dB, Gain ±12 dB, Sensitivity, Mix, Level −60 to +6 dB. DSP as stock reserves it: 21.5 % mono, 39.5 % stereo.
- LoXtra Edit shows it too (stock HX Edit's catalog hides it). Presets with it load on this build only. In every build; on the HX Stomp XL not yet tested on the unit.
- **Stereo:** both channels are shaped. In Line 6's block Attack and Sustain reach the left channel only; LoXtra connects them to the right one too (`tools/patch_stereo_links.py`), and mends the same kind of fault in four more of Line 6's stereo blocks: see [CHANGELOG.md](CHANGELOG.md).

<a href="https://muetze-online.github.io/loxtra/web/features.html#transient-shaper"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### LoXtra Edit: HX Edit with LoXtra knobs

HX Edit only knows the knobs in its own catalog, so it hides the ones LoXtra adds and leaves them out of `.hlx` and `.hls` exports. `tools/hxedit_patch.py` teaches a **copy** of HX Edit, named LoXtra Edit, the knobs of your build: the copy shows them, its exports and imports keep them, and it counts DSP as your build does. It runs on a Mac and needs the `.hxf` you installed. Easiest: step 5 of the [setup page](https://muetze-online.github.io/loxtra/web/#hx-edit) patches it in the browser and gives you an installer to double-click, no command line. Step by step, and from the command line: [docs/hx-edit.md](docs/hx-edit.md).

Since LoXtra 2.0, LoXtra Edit also shows and edits both block rows of More Blocks (up to 16 blocks), on a Mac or on Windows (HX Edit 3.82), made with the command line or the setup page. Ran on an HX Stomp from RAM with parallel and serial presets; see [docs/hx-edit.md](docs/hx-edit.md#more-blocks-both-rows).

In a build with More Snapshots, LoXtra Edit also shows six snapshots on the HX Stomp: select, edit, rename, color, copy and paste snapshots 4–6 as you do 1–3, and Save Preset, preset and setlist exports and imports and a backup keep all six. The setup page builds what it needs into every HX Stomp build (`HX_EDIT_SNAPSHOTS=1` from the command line). With HX Edit 3.82 on a Mac with Apple silicon; the copy's Intel code ran under Rosetta, not on an Intel Mac, and the Windows copy stays at three. Ran on an HX Stomp with the build installed; see [docs/hx-edit.md](docs/hx-edit.md#snapshots-46).

**Your Global Settings as a file:** on a Mac, LoXtra Edit has a window for the unit's Global Settings, Line 6's and those LoXtra adds. **Back Up…** saves them to a file, with the names of your instruments, and **Restore…** brings them back, for example after trying something out or after a firmware update. A file fits the kind of unit it came from. Ran on an HX Stomp and a Helix Floor; what a restore leaves out is in [docs/hx-edit.md](docs/hx-edit.md#global-settings-on-the-mac).

## Done differently in LoXtra

HXtra has these too, some of them in its development version `next`. Each section says what LoXtra does its own way.

### <img src="docs/assets/icons/gr-meter.svg" width="28" height="28" align="top" alt=""> Compressor Gain Reduction Meter

*In every build. New settings on the Deluxe, LA Studio, Kinky, Ampeg Opto, Rochester, Red Squeeze and 3-Band compressors; HX Stomp: Global Settings › Meters, page 1; Helix Floor: Global Settings › Displays, page 4*

**Different from HXtra:** HXtra measures one compressor, the one whose meter was turned on last, with DSP code of its own. LoXtra reads the values the compressors report anyway: the DSP stays with your sound, two compressors get a bar each, and the 3-Band Comp has one too.

- **Mtr Size** (Off, S, M, L, XL): the meter's thickness. Each size is an additional 5px; off disables the meter.
- **Mtr Pos** (Middle, Top, Left, Bottom, Right): Location of the meter on the Home screen and on the compressor's edit screen. Middle takes the place of the line across the middle, and disables breathing line.
- **Mtr Dir** (Normal, Reverse): Normal fills left to right or top to bottom; Reverse the other way. Useful for Left/Right position settings.
- **GR Meter Size** (Large, Small, Number), a global setting: Large draws the ten lights; Small draws 24 evenly spaced segments of 1 dB; Number shows the reduction alone in tenths (e.g. -18.1dB), in the knob values' font, where the bar's end would be. Small and Number at Middle hide the middle line while they show; it comes back when they're off. The Breathing Line runs with them as with the lights: off at Middle, on at the other positions. On the Home screen and in the compressor's Edit view.
- **GR Meter dB** (Off, On), a global setting: adds the reduction in whole dB (e.g. -8dB), in the knob values' font, at the end of the compressor's bar: at Middle, Top and Bottom beside its right end (the left in Reverse), at Left and Right beside its bottom end (the top in Reverse), always on the screen. At Middle it hides the middle line, which comes back when it's off; at the other positions the Breathing Line keeps running.
- Each compressor has its own number (Number or GR Meter dB); a 3-Band Comp the largest reduction of its three bands. The Edit view shows the selected compressor's number alone. In the Edit view a number at Top sits at the middle line's end instead, as at Middle, since the page count holds the top row; the middle line and the Breathing Line give way to it there. Two numbers at the same position move apart just far enough not to touch; at Left or Right they sit side by side.
- The HX Stomp XL has neither GR Meter Size nor GR Meter dB: its meter always draws the ten lights.

The first two compressors in the preset each get their own bar when their Mtr Size is on, the 3-Band Comp one per band, six at most on the Home screen. The HX Stomp XL draws one bar, for the first compressor (not tested on an XL). The meter also shows while you edit the compressor, so you can dial in Threshold, Ratio, Attack and Release while you play.

<a href="https://muetze-online.github.io/loxtra/web/features.html#gr-meter"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/more-blocks.svg" width="28" height="28" align="top" alt=""> More Blocks

*Global Settings › Preferences, page 4; the Edit view; the Lower Knob on the Output or the Merge block. HX Stomp only*

**Different from HXtra:** HXtra's `next` has More Blocks too, but HX Edit shows only the top row there. LoXtra Edit shows and edits both rows.

Up to 16 blocks a preset, on the two rows of eight the Edit view already has: the top row, and the bottom row between the Split and the Merge.

- **More Blocks** (Off, On): On lets you put blocks on both rows of a column and make a preset serial or tail, as below. Off, the default, keeps a preset with one block in each column working as stock; presets made with it On still open, play and can be edited with it Off.
- **Parallel**, as stock: the two rows play side by side. Between the Split and the Merge, the Upper Knob stops on both rows' cells, empty ones too, so you can put a block on either row there from the model list; elsewhere it stops as on stock. To make the bottom row longer, move a block down with the Path knob in move mode, as on stock.
- **Serial**: the bottom row plays after the top row, one chain of up to 16 blocks, drawn as a Z. Select the Output block and turn the Lower Knob right; turn it left for parallel again. A serial preset's Output reads Serial Main L/R, and the Upper Knob steps through every cell of both rows, empty ones too.
- **Tail**: the bottom row's cells after the Merge play after the top row's, one chain after the Mixer, drawn on past the Merge. With the Merge after column 4 to 7, select it and turn the Lower Knob right; turn it left for parallel again. The Merge reads Mixer + Serial and stays where it is while the preset is a tail one: turn tail off to move it.
- **Move mode** moves the selected block within its own row. The Path knob moves it to the other row when that row's cell is empty.
- A preset with no Split looks and works as stock.
- **HX Edit**, as installed, shows the top row's 8 blocks only. While a preset has two blocks in a column, or is serial or tail with a block on the bottom row, the HX Stomp refuses HX Edit's drags that would rewrite the whole preset ("Failed to move item(s)"), so nothing on the bottom row is lost. Edit those presets on the HX Stomp or in LoXtra Edit.
- **[LoXtra Edit](docs/hx-edit.md#more-blocks-both-rows)** shows and edits both rows when it is made with `tools/hxedit_patch.py` or the setup page, on a Mac (Apple silicon or Intel) or on Windows (HX Edit 3.82, not yet run on a Windows PC), for a build whose More Blocks takes both rows from HX Edit (LoXtra 2.0). A serial preset shows as two rows with a Split and a Merge and stays serial. In a build with DI Blend the Output block's knob **Rows** (Parallel, Serial, Tail) shows how the preset plays and switches it, and exported `.hlx` files keep it. Move the blocks of a preset with a tail on the HX Stomp.

<a href="https://muetze-online.github.io/loxtra/web/features.html#more-blocks"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/snapshots.svg" width="104" height="32" align="top" alt=""> More Snapshots (4-6)

*Global Settings › Footswitches, page 6 (HX Stomp XL: no setting)*

**Different from HXtra:** HXtra has snapshots 4–6 on the unit too, but HX Edit's exports hold only 1–3. LoXtra Edit on a Mac shows, edits, exports and imports all six.

- Six snapshots per preset: hold FS1 or FS2 for 1 s and the snapshot footswitches select snapshots 1–3 or 4–6, then tap one to select it. A hold changes no sound.
- **Snapshot BankSel** (Hold, Tap): Hold, the default, works as above. With Tap, press the lit snapshot footswitch again to flip between 1–3 and 4–6.
- The first time you go to a preset's 4–6, each starts as a copy of its counterpart in 1–3 (4 of 1, 5 of 2, 6 of 3), then keeps its own sound.
- On 4–6, the preset list's snapshot knob (Knob 2) shows 4, 5 or 6 and the CC 69 value that selects it, so you can rename 4–6 there as you do 1–3. Clear Snapshot Name gives back SNAPSHOT 4, 5 or 6.
- Once a preset has snapshots 4–6, next and previous snapshot (SnpshtUp, SnpshtDn, MIDI CC 69) step through all six: next on 3 goes to 4, and next on 6 back to 1.
- MIDI CC 69 selects any of the six directly: values 0–2 for snapshots 1–3, 3–5 for 4–6.
- With the snapshot CC send on in Global Settings, selecting a snapshot sends MIDI CC 69 out with the same values, so other gear can tell 4–6 from 1–3 (on the HX Stomp XL, 5–8 send 4–7). A save sends none. A preset saved on snapshot 4–6 (5–8 on the HX Stomp XL) sends its CC 69 when it loads; on 1–3 it sends none, as stock does.
- A preset opens on the snapshot it was saved on, 4–6 included (5–8 on the HX Stomp XL). One saved in 4–6 with an earlier HXtra opens in 1–3 (on the HX Stomp XL, 5–8 in 1–4) until you save it again.
- In Hold, a snapshot change from MIDI CC 69 or HX Edit switches the sound but leaves the footswitches on the bank they show; hold a footswitch to move them.
- The Command Center's Snpsht selects within the bank you hear, as HX Edit's snapshot buttons do: SNAP 1 selects 4 in 4–6, and its Next and Prev stay within the bank. With Tap, SNAP on the lit snapshot flips between 1–3 and 4–6, as the lit footswitch does: on 4, SNAP 1 selects 1.
- **HX Stomp XL**: snapshots 1–4 and 5–8. Press the lit snapshot footswitch again to switch banks; MIDI CC 69 values 0–7 select 1–8. Snapshot BankSel, the copy of 1–3 and the preset list's 4–6 are HX Stomp only.

<a href="https://muetze-online.github.io/loxtra/web/features.html#more-snapshots"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

<a href="https://muetze-online.github.io/loxtra/web/#recovery"><img src="docs/assets/safe.svg" alt="100% safe for your HX Stomp: LoXtra never touches the bootloader, so the stock firmware can always go back on." width="100%"></a>

<table>
<tr>
<td width="33%" valign="top">

&nbsp;

<img src="docs/assets/icons/try.svg" width="40" height="40" align="absmiddle" alt=""> **[Try before you install](https://muetze-online.github.io/loxtra/web/#try-without-installing)**

Run LoXtra from the HX Stomp's memory for one session. The firmware isn't installed, and a power-cycle brings back what you had. Don't save presets during the session (see [Known issues](#known-issues)).

&nbsp;

</td>
<td width="33%" valign="top">

&nbsp;

<img src="docs/assets/icons/recover.svg" width="40" height="40" align="absmiddle" alt=""> **[Always recoverable](https://muetze-online.github.io/loxtra/web/#recovery)**

If an install ever stops at the splash screen, hold Page Right while powering on and reinstall stock with Line 6 Updater. Every feature muetze added ran on a real HX Stomp before release; the parts from upstream `next` were tried on the unit by their authors.

&nbsp;

</td>
<td width="33%" valign="top">

&nbsp;

<img src="docs/assets/icons/install.svg" width="40" height="40" align="absmiddle" alt=""> **[Install from your browser](https://muetze-online.github.io/loxtra/web/)**

The setup page builds LoXtra locally from your own firmware file, right in your browser. Your firmware file never leaves your computer, and there's no software to set up.

&nbsp;

</td>
</tr>
</table>

## Installation

<p align="center"><a href="https://muetze-online.github.io/loxtra/web/"><img src="docs/assets/install-loxtra.svg" alt="Install LoXtra" width="60%"></a></p>

LoXtra runs on the HX Stomp, the HX Stomp XL and the Helix Floor. **muetze has not tested the HX Stomp XL build on an HX Stomp XL: use it at your own risk.** It has most of the features: see the [FAQ](#faq) for what it gets.

## From HXtra, by wisemandenny

Ideas and HX Stomp versions by wisemandenny and the HXtra contributors, from [HXtra v1.2.1](https://github.com/wisemandenny/hxtra/releases/tag/v1.2.1) and the unreleased upstream [`next` @ `687a396`](https://github.com/wisemandenny/hxtra/commit/687a396); LoXtra has all of them. The Helix Floor versions are muetze's port. The [Save Fix](https://muetze-online.github.io/loxtra/web/features.html#save-fix) went the other way: muetze found and fixed it, and HXtra's `next` has it now.

<div align="center">

<!-- demo: tour, a short loop of the virtual HX Stomp from tools/hx_mirror.py -->
<p><img src="https://github.com/user-attachments/assets/99592c3e-ca54-4d37-9175-e349437fe3bb" width="480" alt="A tour of LoXtra on the HX Stomp: the BPM display, the Breathing Line, DSP usage in the Edit view, six snapshots and the Rainbow TAP LED"></p>

</div>

LoXtra's settings and block knobs have teal labels, so you can tell them from the stock ones at a glance. On the HX Stomp, Label Color (Global Settings > Displays, beside Tap LED Color) picks another colour, or White for stock labels.

The page numbers named with the features are those of a build with all features: with fewer features pages are left out, and the ones after them move up. The HX Stomp XL has the HX Stomp's places unless another is named.

<sub>*Demos were recorded from a real HX Stomp's screen, along with its audio and button presses, then overlaid on a simulated HX Stomp.*</sub>

### <img src="docs/assets/icons/tuner.svg" width="28" height="28" align="top" alt=""> Extra tuner settings

*HX Stomp: the tuner's own third page. Helix Floor: Global Settings › LoXtra, page 2, as Tuner Activation and Lock Tuner Settings*

- **Tuner button** (Hold, Press): "Hold" opens the tuner when you hold TAP (stock behavior); "Press" opens it with a press, and TAP no longer taps the tempo.
- **Tuner lock** (Off, On): On locks the tuner's other settings (Output, Reference, Type, Trails, Offsets).
- **Note names** (Flats, Sharps): "Flats" names the notes between two letters with a flat, as the stock tuner does (Db, Eb, Gb, Ab, Bb); "Sharps" with a sharp (C#, D#, F#, G#, A#).

<a href="https://muetze-online.github.io/loxtra/web/features.html#tuner-settings"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/bpm.svg" width="40" height="28" align="top" alt=""> BPM Display

*HX Stomp and Helix Floor: Global Settings › Displays, page 3*

- **BPM Font Size** (XL, L, M, S, Off): the size of the tempo text at the top left of the Home screen. Off hides it.
- **BPM Color** (White, Gray, Red, Orange, Yellow, Green, Cyan, Blue, Purple, Tempo): the tempo text's and the beat dot's colour. Tempo follows the TAP footswitch's colour (Tap LED Color).
- **BPM Dot Position** (Left, Right, Off): where the beat dot blinks with TAP, beside the preset number. Off hides it; with both Off the BPM display is off.

<a href="https://muetze-online.github.io/loxtra/web/features.html#bpm"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/breathing-line.svg" width="28" height="28" align="top" alt=""> Breathing Line

*HX Stomp: Global Settings › Displays, pages 4 and 5. Helix Floor: Global Settings › Displays, page 2*

- **Breathing Color** (White, Red, Green, Blue, Fire, Ice, Sunset, Ocean, Aurora, Neon, Rainbow): the colour or gradient of the divider.
- **Breathing Type** (Off, Steady, Breathe, Cylon, Comet, Heart, Sparkle): how it moves; Off gives back the stock line.
- **Breathing Speed** (1–10, Tempo): the speed of the animation. 1 = 8s/cycle, 10 = 0.8s/cycle; Tempo follows the tempo.
- **Breathing Size** (Normal, S, M, L, XL): the line's thickness. S–XL add 1–4 pixels to the stock line; these sizes differ from the GR meter's.
- **Show Line Views** (Home on Stomp, Play on XL, Edit, Both; not on the Helix Floor): where the line appears. Stomp defaults to Home; XL defaults to Both.

<a href="https://muetze-online.github.io/loxtra/web/features.html#breathing-line"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/dsp-usage.svg" width="32" height="32" align="top" alt=""> DSP Usage Display

*HX Stomp: Global Settings › Meters, page 2 (HX Stomp XL: page 1). Helix Floor: Global Settings › Displays, page 4*

- Each block shows its share of the DSP, in the Edit view and in the model browser, and the top right corner the total.
- **DSP Meter Browser** (On, Off; not on the Helix Floor): the shares in the model browser.
- **DSP Meter Blocks** (On, Off): the shares on the Edit view's blocks.
- **DSP Meter Total** (Small, Large, Off; on the Helix Floor **DSP Meter Paths**: Off, Meters, Numbers): the total in the top right corner. Small, the default, draws it in the meter's small digits; Large in the title's font; Off leaves the corner to the title, so a long preset name isn't covered.

<a href="https://muetze-online.github.io/loxtra/web/features.html#dsp-usage-display"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/exp-display.svg" width="28" height="28" align="top" alt=""> EXP Display

*HX Stomp and Helix Floor: Global Settings › EXP Pedals, page 2. Not on the HX Stomp XL*

- Shows where EXP 1 and EXP 2 are on the Home screen: a bar at each edge of the screen, from 0 at the bottom to 100 just under the line across the middle, and above that line, beside the signal flow, EXP1 or EXP2 over the value from 0 to 100, in the pedal's colour (EXP 1 red, EXP 2 green, as TogglEXP lights them).
- **Home EXP Left** and **Home EXP Right** (Off, EXP 1, EXP 2; on the Helix Floor **Home EXP Upper** and **Home EXP Lower**: Off, EXP 1, EXP 2, EXP 3, Auto): what each side shows; both Off to start with, so the Home screen stays stock until you turn a side on.
- The value is the one your blocks get, so MIDI CC 1 and 2 move it too. With EXP 1 or EXP 2 Position saved per preset or per snapshot (Global Settings › EXP Pedals), changing preset, or snapshot when it is per snapshot, gives your blocks the saved position: the bar then shows only its outline until you move the pedal, while the value shows where the pedal is. The outline is about your blocks: a Command Center EXP MIDI CC has no saved position, and a preset change sends nothing for it. With TogglEXP and one pedal, the side the pedal no longer moves turns grey and keeps its last value. With no pedal (or its jack set to a footswitch), a side moved by MIDI CC 1 or 2 keeps the last value, as your blocks do, until you change preset (or snapshot, when that Position is saved per snapshot); otherwise it shows an empty bar and --.
- With the gain reduction meter on the Home screen, the bars and values move aside for it.

<a href="https://muetze-online.github.io/loxtra/web/features.html#exp-display"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/io-meter.svg" width="28" height="28" align="top" alt=""> I/O Meters

*HX Stomp: Global Settings › Meters, page 3. Helix Floor: Global Settings › Displays, page 4*

- Two peak meters side by side, the input on the left and the Main output on the right, each 16 segments from −75 to 0 dBFS in 5 dB steps: green, yellow from −15 dBFS, red at 0 dBFS (a full-scale sample). A bar jumps up at once and falls at 30 dB a second, with no peak hold.
- **I/O Meters** (Off, Home, Edit, Both; on the Helix Floor **I/O Meter Source**: Off, 1/4", XLR, Digital, USB, the output shown): where they show: just under the line across the middle of the Home screen, between the blocks and the knobs in the Edit view, or both. Off to start with.
- **I/O Number** (Off, Live, Max 10s; on the Helix Floor **I/O Meter Number**): each side's loudness beside its meter, in LUFS as ITU-R BS.1770 measures it (K-weighted, over the last 400 ms). Live, or the loudest of the last 10 seconds, which starts again when you change preset; below −70 it shows --.-. In the Edit view the meters get shorter to make room; on the Home screen a number gives way to the EXP readout on its side. Off to start with.
- Input is what reaches path A's Input block, before its gate; output is the Main output as USB 1/2 record it, before Global EQ and the volume knob.
- With the gain reduction meter at Middle with Mtr Size L or XL, the meters leave the Home screen to it. They also give way to its Number or GR Meter dB readout, and in the Edit view to its meter at Middle; with it at Left or Right, the number on that side gives way.
- HX Stomp only. A DSP box on the setup page: they take 363 words of the DSP's spare memory, so leave them out when a large set beside 2 NAM A2 Lite blocks doesn't fit.

<a href="https://muetze-online.github.io/loxtra/web/features.html#io-meters"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/long-press.svg" width="28" height="28" align="top" alt=""> Virtual Footswitches (FS6-10)

*HX Stomp: Global Settings › Footswitches, pages 4 and 5 (HX Stomp XL: pages 7 and 8). Helix Floor: Global Settings › Footswitches, page 4*

- **Assign a block**: in the block's Bypass Assign, press Page › once to see MIDI In, then turn MIDI In up from Off: FS6 is one click up, FS10 five
- **Parameters**: assign one to the same FS in Controller Assign, and it follows the footswitch too.
- **MIDI**: **underneath, FS6 … FS10 are MIDI CC 20 … 24.** HX Edit shows them that way. Each message on one of those CCs presses its footswitch once, whatever the value, and its FS6 … FS10 Function runs as on a hold. With Stomp, the default, each message toggles the blocks: they no longer turn on at 64 … 127 and off at 0 … 63. A controller that sends 127 on press and 0 on release presses twice, so set it to send one message per press (a latching or toggle mode). HX Stomp only: on the HX Stomp XL, these CCs still turn the blocks on and off by the value.
- **Command Center**: it has slots for FS1 … FS5 only. To send MIDI from FS6 … FS10, assign a MIDI Block to it.
- **HX Stomp XL**: the virtual footswitches are FS9 … FS13, on the same MIDI CC 20 … 24.

<a href="https://muetze-online.github.io/loxtra/web/features.html#virtual-footswitches"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/long-press.svg" width="28" height="28" align="top" alt=""> Foot Switch Long Press

*HX Stomp: Global Settings › Footswitches, pages 2, 3 and 4 (HX Stomp XL: pages 4, 5 and 6). Helix Floor: Global Settings › Footswitches, pages 2 and 3, as Hold FS1 and so on*

- **FS1 … FS5 Hold** (Off, Tuner, FS4, FS5, FS6 … FS10, PresetUp, PresetDn, SnpshtUp, SnpshtDn, FS Mode&gt;, GlobalEQ): what holding that footswitch for Hold Time (a second by default) does while it's a Stomp switch, for FS1 … FS3 only outside Preset and Snapshot mode and for FS4 and FS5 in every footswitch mode. FS6 … FS10 are virtual footswitches: assign blocks to them in Bypass Assign. PresetUp … GlobalEQ run that function themselves, as an FS6 … FS10 Function set to it would, with no virtual footswitch.
- **FS6 … FS10 Function** (Tuner, Stomp, Bank Up, Bank Dn, PresetUp, PresetDn, SnpshtUp, SnpshtDn, FS Mode&gt;, &lt;FS Mode, AllBypas, TogglEXP, GlobalEQ): what that virtual footswitch does, as FS3 … FS5 Function do for the real ones. Stomp, the default, toggles its blocks; GlobalEQ opens Global EQ, and any footswitch press goes back to Home.
- **Switch a virtual footswitch**: hold the footswitch whose Hold is set to that FS. By default, holding FS1 switches FS6, and so on up to FS5 and FS10.
- **Hold Time** (0.4 s … 1.0 s): how long a footswitch is held before its hold acts. Every footswitch hold follows it, the stock ones too (the tuner on TAP, the looper's undo); 1.0 s is stock.
- When a hold action lands, the held switch's LED blinks twice in its own colour; Tuner shows its own screen instead. The HX Stomp XL has no blink.
- **HX Stomp XL**: FS1 … FS8 Hold (Off by default) choose from Off, Tuner, FS4, FS5 and FS9 … FS13, and work only outside Preset and Snapshot mode. PresetUp … GlobalEQ, and FS4 and FS5 holding in every mode, are HX Stomp only.

<a href="https://muetze-online.github.io/loxtra/web/features.html#long-press"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/looper.svg" width="28" height="28" align="top" alt=""> Looper

*HX Stomp: Global Settings › Footswitches, page 6 (HX Stomp XL: page 9). Helix Floor: Global Settings › LoXtra, page 2. The HX Stomp XL port has been tested offline, but not yet on an XL unit.*

- **Looper Stop&gt;Ply** (Press, Release): when a press of the 1 Switch Looper's footswitch starts a stopped loop. Press, the default, plays it at once, as stock, so holding the footswitch to clear the loop plays it for a second first. Release plays it when you lift the footswitch instead: a tap plays the loop, later than on stock by as long as your foot is down, a 1 s hold clears it without playing it, and a quick double press still stops. While a loop plays, a double press whose second press you hold already clears it without playing it again, as stock: Release is for clearing a stopped loop without hearing it.
- **Looper DblPress** (Release, Stock): how long a quick double press stops the loop. On stock, the second press has to come within about 0.2 s of the first press, while a press on a playing loop starts an overdub about 0.2 s after you lift it, so a second press between the two starts the overdub instead of stopping. Release lets the second press stop the loop until about 0.2 s after you lift the first press, the moment that overdub would start, whenever the loop is playing as you lift it (also after a press that closes the loop or ends an overdub); after the press that starts recording, and in play once, the timing stays stock. Stock, the default, keeps the stock timing. Everything else the footswitch does stays as stock.

<a href="https://muetze-online.github.io/loxtra/web/features.html#looper"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/snapshots.svg" width="104" height="32" align="top" alt=""> Lit Snapshot Switches

*Stomp mode: footswitches with a Command Center Snpsht command, on the HX Stomp and HX Stomp XL. No settings*

- A footswitch whose Snpsht Press value differs from snapshot to snapshot steps through them (for example 1 → 2 → 3 → 1). Stock lights it for the snapshot its next press calls, dimmed. HXtra lights its LED and label for the snapshot that is playing, in that snapshot's colour, whenever that switch calls it.
- A switch with one snapshot on Press and another on Release (Prs/Rel, Prs/Hld) is lit while either plays; stock lights it only for the Press one.
- While a snapshot the switch never calls is playing, it looks as stock. Only the display changes: presses, holds, HX Edit and saves work as before.

<a href="https://muetze-online.github.io/loxtra/web/features.html#cycling-snapshots"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/tap-command.svg" width="28" height="28" align="top" alt=""> Tap Command

*Menu › Command Center, on FS1 … FS5*

- **Tap** (a Command for an FS slot, after Hotkey): the footswitch taps the tempo as TAP does, only in the presets where you put it, and its ring blinks the tempo. The footswitch must be a Stomp switch (Global Settings › Footswitches for FS3 … FS5). On stock firmware the footswitch doesn't tap.

<a href="https://muetze-online.github.io/loxtra/web/features.html#tap-command"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/tap-color.svg" width="28" height="28" align="top" alt=""> TAP LED Color

*HX Stomp: Global Settings › Displays, page 1. Helix Floor: Global Settings › Displays, page 3*

- **Tap LED Color** (Red, DkOrange, LtOrange, Yellow, Green, Teal, Blue, Violet, Pink, White, Rainbow, Random, Off): the colour of the TAP footswitch's blinking LED ring, and the icon and label of TAP/TUNER on the Home screen. Rainbow fades the ring a small step through the rainbow on each beat; Random picks a new colour at each beat. Both keep the label white. Off stops the blink: it takes the place of the stock Tap Tempo LED setting.

<a href="https://muetze-online.github.io/loxtra/web/features.html#tap-led-color"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/preset-color.svg" width="28" height="28" align="top" alt=""> Preset Mode LED Color

*HX Stomp: Global Settings › Displays, page 2. Helix Floor: Global Settings › Displays, page 3*

- **This Preset** (None, Red, DkOrange, LtOrange, Yellow, Green, Teal, Blue, Violet, Pink, White): the current preset's own colour, kept when you save the preset. In Preset footswitch mode its ring and its switch icon on the Home screen are lit in that colour while it is selected, and dimmed while it is not.
- **Preset LED Color** (Red, DkOrange, LtOrange, Yellow, Green, Teal, Blue, Violet, Pink, White): the colour of a preset without its own while it is selected. Such a preset's ring stays off while it is not, as stock.
- A Command Center Preset command in Stomp mode keeps the stock red ring and icon.

<a href="https://muetze-online.github.io/loxtra/web/features.html#preset-led-color"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/metronome.svg" width="35" height="28" align="top" alt=""> Metronome

*New block: Volume/Pan › Metronome*

- **Time** (a note value, synced to the tempo): the beat, as a delay's Time.
- **Level** (−60 … +6 dB): the click's volume.
- **Accent** (Off, 2 … 12): every nth beat is a downbeat, a higher click.
- **Thru** (Off, On): On plays your signal with the click under it; Off plays the click alone.
- The Metronome loads off and snapshots leave it alone on both units. On the HX Stomp XL this is checked offline, not yet on a unit.

<a href="https://muetze-online.github.io/loxtra/web/features.html#metronome"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/usb-monitor.svg" width="28" height="28" align="top" alt=""> USB & Send Routing

*Global Settings › Ins/Outs, page 4 › Path A Out and USB In 3/4 Trim*

- **Path A Out**: where path A's output goes, in every preset.
  - **Main L/R**: as stock.
  - **Send/USB**: to your computer on USB 3/4, so you monitor through your DAW. Main and the phones play what the computer sends back. The Send jacks get it too.
  - **USB Only**: to your computer only; the Send jacks stay silent.
  - **Main+Snd**: Main L/R as usual, plus a copy to the Send jacks and USB 3/4, taken before Global EQ and the Volume knob: a front-of-house feed.
- **USB In 3/4 Trim**, right after Path A Out: the level of the computer's USB 3/4 playback on the Send jacks, and on the phones when Phones Monitor is Send (−60 … +18 dB in 0.5 dB steps; 0 dB leaves the sound as before). The HX Stomp XL port has been tested offline, but not yet on an XL unit.
- Don't use Send/USB or Main+Snd in a preset with an FX Loop block: it feeds back.

### <img src="docs/assets/icons/footswitch-view.svg" width="28" height="28" align="top" alt=""> Footswitch View

*The VIEW button. HX Stomp only*

- **VIEW** steps Play › Edit › Footswitches › Play. The Footswitches screen shows your switches as the HX Stomp XL does: FS6, FS7 and FS8 on top, FS1, FS2 and FS3 below, each with its block's name, lit in the block's colour when it's on and dimmed when it's off. A Command Center command shows its name, or the preset number a Preset command selects.
- **FS6 … FS8** are the virtual footswitches: they show the blocks whose Bypass Assign has MIDI In set to FS6 … FS8 (MIDI CC 20 … 22).
- The footswitches and knobs work as in Play while the screen is up. Leaving it any other way (the tuner, the Menu) turns it off, so you come back to Play.

<a href="https://muetze-online.github.io/loxtra/web/features.html#footswitch-view"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/midi-block.svg" width="28" height="28" align="top" alt=""> MIDI Block

*New block: Modulation › MIDI. On the setup page: the DSP features' MIDI and Phones blocks box, off until ticked. HX Stomp only*

Sends a MIDI message out of MIDI Out and USB when the block turns on or off (a footswitch, Bypass Assign, a snapshot) and when a preset loads with it. Your sound passes through unchanged.

- **Chan** (All, 1 … 16): the MIDI channel. All sends on every channel.
- **Type** (CC, PC): CC sends CC Num with On when the block turns on and with Off when it turns off; PC sends program change Num when it turns on.
- **Num** (0 … 127): the CC or program number.
- **On**, **Off** (0 … 127): the CC's value as the block turns on and off.

### <img src="docs/assets/icons/phones-block.svg" width="28" height="28" align="top" alt=""> Phones Block

*New block: Send/Return › Phones, and Global Settings › Ins/Outs, page 3 › Phones Monitor (Helix Floor: Headphones Monitor). On the setup page: the DSP features' MIDI and Phones blocks box, off until ticked. Not on the HX Stomp XL*

- **Phones Monitor** (Main L/R, Send, HP Block, Dry, Input): HP Block makes the phones play only what the Phones blocks send them, Dry the guitar inputs as USB 5/6 carries them, and Input path A's Input block after its noise gate, all still through the Volume knob: Dry and Input make the HX Stomp a splitter without a block. Main L/R, the Send jacks and USB play as usual. Main L/R and Send are the stock choices.
- **Level** (−60 … +6 dB): what the block sends to the phones. **Dry Thru** (−60 … +6 dB): what it passes on down the chain. −60 dB is off.
- It works beside USB & Send Routing: both settings ride to the DSP in one word.

### <img src="docs/assets/icons/volume-off.svg" width="28" height="28" align="top" alt=""> Volume Off

*Global Settings › Ins/Outs, page 3 › Volume Controls (Helix Floor: Volume Knob Controls)*

- **Volume Controls** (Phones, Main+HP, Off): Off makes the VOLUME knob do nothing. The phones and Main L/R both play at unity (0 dB), the level of the knob fully up, from power-up on. With Phones Monitor it makes the HX Stomp a signal splitter with no block. Phones and Main+HP are the stock choices; switching back from Off returns to where the knob is. HX Edit shows Off as Phones.

### <img src="docs/assets/icons/real-names.svg" width="28" height="28" align="top" alt=""> Real Block Names

*No settings*

- Renames blocks to the gear they were based on: e.g. Deez One Mod becomes Boss DS-1 Mod.

<a href="https://muetze-online.github.io/loxtra/web/features.html#real-block-names"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/fx-gate.svg" width="28" height="28" align="top" alt=""> FX Loop Noise Gate

*Gate, Threshold and Decay knobs on the FX Loop and Return blocks*

- A noise gate on what comes back from the loop, like the Input block's, so a noisy pedal in the loop no longer takes a Noise Gate block.
- Each FX Loop and Return block then counts 0.2% (mono) or 0.4% (stereo) more toward the DSP limit.

<a href="https://muetze-online.github.io/loxtra/web/features.html#fx-loop-gate"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/gate-sidechain.svg" width="28" height="28" align="top" alt=""> Noise Gate Input Sidechain

*Input Sidechain knob on the Noise Gate block*

- On, the Noise Gate opens and closes on your guitar as it comes in, so a gate after a high-gain drive follows the clean guitar.
- Each Noise Gate block then counts 0.1% (mono) or 0.2% (stereo) more toward the DSP limit.
- *Experimental:* tested with recorded signals, not yet with a played instrument, so it may need tuning. It works only with a cable in the HX Stomp's guitar input.

<a href="https://muetze-online.github.io/loxtra/web/features.html#gate-sidechain"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/hold-sustain.svg" width="28" height="28" align="top" alt=""> Hold Sustain

*New block: Pitch/Synth › Mono › Hold Sustain. HX Stomp only*

- Turn the block on and the sound you just played rings on, as if frozen; turn it off and it fades out.
- **Attack** (0.01 … 4 s) and **Release** (0.05 … 10 s): how long the held sound takes to come in and to fade out.
- **FX Level** and **Dry Level** (−60 … +6 dB): the held sound's volume, and your signal's while it plays.
- The stock Poly Sustain holds a sound too, with pitch shift and modulation, but counts 40% toward the DSP limit; Hold Sustain has its own dry level and always opens off, so the first press holds.
- The block counts 8.0% toward the DSP limit, whether it is on or off, and fits in a build with 1 NAM A2 Lite block or none.

<a href="https://muetze-online.github.io/loxtra/web/features.html#hold-sustain"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

### <img src="docs/assets/icons/nam.svg" width="28" height="28" align="top" alt=""> NAM A2 Lite

- [Neural Amp Modeler](https://www.neuralampmodeler.com) captures on the HX Stomp's own DSP, from [hx-stomp-nam-lite](https://github.com/nocaseguy/hx-stomp-nam-lite). The setup page converts your `.nam` files.

<a href="https://muetze-online.github.io/loxtra/web/features.html#nam-a2-lite"><img src="docs/assets/icons/watch-demo.svg" width="124" height="28" alt="Watch demo"></a>

<div align="center">

<a href="https://muetze-online.github.io/loxtra/web/features.html"><img src="docs/assets/feature-guide.svg" alt="Read the feature guide" width="45%"></a>

</div>

## Engineering

The build system below is HXtra's; LoXtra's features plug into it the same way.

<table>
<tr>
<td width="50%" valign="top">

### <img src="docs/assets/icons/dev-module.svg" width="28" height="28" align="top" alt=""> Feature modules
Each feature is one Python module in `tools/features/` with its Cortex-M4 code in `src/m4/`, and the build automatically finds it.

&nbsp;

</td>
<td width="50%" valign="top">

### <img src="docs/assets/icons/dev-hooks.svg" width="28" height="28" align="top" alt=""> Hook layer
Features reach the firmware only through hooks that the patcher, `tools/patch_menu.py`, lets them share, and every write checks the stock bytes first, so a clash fails the build, not the unit.

&nbsp;

</td>
</tr>
<tr>
<td valign="top">

### <img src="docs/assets/icons/dev-settings.svg" width="28" height="28" align="top" alt=""> Virtual global settings
The patcher makes up its own setting IDs and packs their values into unused records the HX Stomp already saves, increasing the capacity from 10 settings to 46.

&nbsp;

</td>
<td valign="top">

### <img src="docs/assets/icons/dev-pipeline.svg" width="28" height="28" align="top" alt=""> From Python to HX Stomp/XL
`tools/m4asm.py` assembles each feature's code with `clang`, the patcher places it in free space in the firmware and points the hooked stock calls at it, and `tools/hxf.py` packs the result into a new `.hxf`.

&nbsp;

</td>
</tr>
<tr>
<td valign="top">

### <img src="docs/assets/icons/dev-tested.svg" width="28" height="28" align="top" alt=""> Emulated first
Every feature's M4 code runs on an emulated Cortex-M4 ([unicorn](https://www.unicorn-engine.org), `tests/m4emu.py`) before it runs on a unit, and a pinned MD5 of the whole build catches any byte that changes by accident.

&nbsp;

</td>
<td valign="top">

### <img src="docs/assets/icons/dev-mirror.svg" width="28" height="28" align="top" alt=""> Screen mirror and demo videos
A developer build streams the HX Stomp's screen over USB, and `tools/hx_mirror.py` records it with every control event and renders the demo videos on the [feature tour](https://muetze-online.github.io/loxtra/web/features.html).

&nbsp;

</td>
</tr>
</table>

<div align="center">

<a href="docs/architecture.md"><img src="docs/assets/engineering-guide.svg" alt="Read the engineering guide" width="51%"></a>

</div>

## Why use AI?

<table>
<tr>
<td width="50%" valign="top">

### 100% reverse engineered
The HX Stomp has no SDK, no documentation, no source code and no debug symbols. Everything LoXtra changes had to be found first by reading raw disassembly of a stripped binary that runs on two processors: the Cortex-M4 that runs the screen and footswitches, and the SHARC DSP that processes the audio.

&nbsp;

</td>
<td valign="top">

### AI only writes code
In LoXtra, I chose Distortion Mix, DI Blend and LoXtra Edit and how each behaves, measured every step on my own HX Stomp by reamping it over USB (`tools/hx_freqresp.py`) against the stock blocks, ran each build from RAM before installing it, and judged the sound by ear on bass. AI wrote the code.

HXtra works the same way: one person, wisemandenny, chose every feature and decided how each should look, feel and behave, and shelved ideas that were unsafe or not worth the risk. Every test build went onto wisemandenny's own HX Stomp, was played through with an eye on the screen, which is where most bugs were caught, and animation speeds, colours and the click's volume were tuned by eye and ear. All AI did is write the code.

&nbsp;

</td>
</tr>
</table>

## FAQ

<table>
<tr>
<td width="50%" valign="top">

### <img src="docs/assets/icons/faq-stock.svg" width="28" height="28" align="top" alt=""> How do I go back to stock firmware?
[See the recovery guide on the setup page](https://muetze-online.github.io/loxtra/web/#recovery)

&nbsp;

### <img src="docs/assets/icons/faq-xl.svg" width="28" height="28" align="top" alt=""> Does LoXtra run on the HX Stomp XL?
**Not tested: muetze has not tested LoXtra on an HX Stomp XL, so use it there at your own risk.** There is a build for it, with fewer features than on the HX Stomp.

- Pick HX Stomp XL in the setup page's first step and give it your own HX Stomp XL 3.80.0 firmware file. The page builds every feature the HX Stomp XL has, with 2 NAM A2 Lite blocks; Real block names is the one choice.
- **On the HX Stomp XL**: NAM A2 Lite, BPM Display, Breathing Line, DSP Usage Display, the gain reduction meter (without its Global Settings), Label Color, Foot Switch Long Press and Virtual Footswitches, More Snapshots (1–4 and 5–8), Lit Snapshot Switches, Preset Mode LED Color, Real Block Names, TAP LED Color, Tap Command, the tuner settings, Volume Off, USB & Send Routing, the Looper settings, the Metronome, FX Loop Noise Gate and Noise Gate Input Sidechain.
- **HX Stomp only**: EXP Display, I/O Meters, Footswitch View, More Blocks, the MIDI and Phones blocks, Hold Sustain, DI Blend, Instrument Level, Preset Input Level and Distortion Mix.
- **Not tested by muetze**: LoXtra's HX Stomp XL builds are checked by automated tests only. For HXtra, HX Stomp XL owners report test runs on [#272](https://github.com/wisemandenny/hxtra/issues/272). Its open issues are under [Known issues](#known-issues).

&nbsp;

</td>
<td width="50%" valign="top">

### <img src="docs/assets/icons/faq-presets.svg" width="28" height="28" align="top" alt=""> Will this break my presets?
- **No.** Presets made on stock firmware open in LoXtra.
- A preset saved with snapshots 4–6 still loads on stock firmware, as snapshots 1–3.
- A preset that uses a block your build leaves out, such as the Metronome or NAM A2 Lite, opens with no blocks on that build and on stock firmware. Don't save it there: it is still stored as it was, and opens again on a build with that block.
- A preset with 3 NAM blocks, saved on a build with 3 NAM slots, plays only 2 of them on a build with 2, the setup page's most: the third passes its input through, as any NAM block beyond a build's slots does. A build with `HX_NAM_SLOTS=3` ([build it yourself](docs/building.md)) plays all three again.
- A preset with more than 8 blocks opens with no blocks on stock firmware and on older HXtra releases, and a serial or tail one plays as parallel there. Exports from [LoXtra Edit](docs/hx-edit.md#more-blocks-both-rows) keep all blocks, but a serial preset comes back parallel; backups haven't been checked.
- HX Edit opens, exports and imports LoXtra presets. Its exports (`.hlx`, `.hls`) hold snapshots 1–3 only, and they keep the knobs LoXtra adds only with a [patched copy of HX Edit](docs/hx-edit.md); the copy's exports hold [all six snapshots](docs/hx-edit.md#snapshots-46) too. HX Edit's full backup (`.hxb`) needs a backup folder that exists (see [Known issues](#known-issues)); what a restore brings back of LoXtra's settings is in [docs/hx-edit.md](docs/hx-edit.md#global-settings-in-a-backup).
- FX Loop Noise Gate, Noise Gate Input Sidechain, the GR meter and Distortion Mix add knobs to stock blocks. Once you save a preset with such a block on a build with that feature, it opens with no blocks on stock firmware and on a build without the feature, even with the added knobs at Off. Don't save it there: it is still stored as it was, and opens again on a build with the feature. A preset you haven't saved on such a build still opens on stock firmware. Checked on stock firmware on an HX Stomp, in [HXtra's pull request 546](https://github.com/wisemandenny/hxtra/pull/546).
- HX Edit drops the Metronome block: its exports hold the block with no values, and importing one leaves that slot empty. Add the Metronome again after an import.
- Presets made with an older release of [hx-stomp-nam-lite](https://github.com/nocaseguy/hx-stomp-nam-lite) won't load their NAM blocks in LoXtra, so add NAM to those presets again. Presets from its current release open as they are.

&nbsp;

</td>
</tr>
<tr>
<td valign="top">

### <img src="docs/assets/icons/faq-dsp.svg" width="28" height="28" align="top" alt=""> Does LoXtra use up extra DSP?
LoXtra itself doesn't: it runs on the processor that drives the screen and footswitches. A few features put code on the DSP and use a little:

- **Compressor Gain Reduction Meter**, on the compressors that have it
- **Metronome**, while the block is in a preset
- **Hold Sustain**, while the block is in a preset
- **DI Blend**, a little all the time, and a little more while the knob is not Off
- **Distortion Mix**, 1% on each mono distortion block, when ticked on the setup page, and a little for the Auto-Gain setting
- **FX Loop Noise Gate**, on each FX Loop and Return block
- **Noise Gate Input Sidechain**, on each Noise Gate block
- **USB & Send Routing**, to move path A's output, and to trim USB 3/4's playback on the Send jacks while USB In 3/4 Trim is not at 0 dB
- **MIDI Block**, while the block is in a preset
- **Phones Block**, while the block is in a preset, and on the phones' two gains and the Input blocks' outputs while Phones Monitor is HP Block, Dry or Input
- **NAM A2 Lite** blocks, like any amp block

If you hear crackling, leave those out on the setup page.

&nbsp;

</td>
<td valign="top">

### <img src="docs/assets/icons/faq-choose.svg" width="28" height="28" align="top" alt=""> Can I choose which features I get?
Partly. On the setup page you pick the **DSP features**: how many NAM A2 Lite blocks (2, 1 or none), the Metronome, the FX Loop gate, USB & Send Routing, Input Sidechain, the MIDI and Phones blocks (one box), Hold Sustain, DI Blend, Distortion Mix and the I/O meters. They share the HX Stomp's spare DSP memory, so the page shows what's left as you tick, and fewer NAM blocks leave room for more of the others. Real block names is a box too. Every other feature is always in; to leave one of those out, [build it yourself](docs/building.md).

&nbsp;

</td>
</tr>
<tr>
<td valign="top">

### <img src="docs/assets/icons/faq-platforms.svg" width="28" height="28" align="top" alt=""> Which operating systems are supported?
*Only macOS and Windows are fully supported.*

- The setup page builds LoXtra on Windows, macOS and Linux, in any modern browser.
- Its Run from RAM step needs Chrome or Edge.
- Installing uses Line 6 Updater, which runs on Windows and macOS.
- Building from the command line needs clang to assemble the features' code: Apple's Command Line Tools on a Mac, or clang on Linux and WSL (`apt install clang`). Both give the same build, MD5 included.

&nbsp;

</td>
<td valign="top">

### <img src="docs/assets/icons/faq-legal.svg" width="28" height="28" align="top" alt=""> Is this legal?
*This isn't legal advice, and where you live matters.*

- **No locks are broken.** The firmware isn't encrypted or signed, so LoXtra doesn't violate copy protection. That is what anti-circumvention laws such as the US DMCA (§1201) forbid.
- **Reverse engineering for compatible software is protected** in the US (*Sega v. Accolade*), the EU (Software Directive, Articles 5(3) and 6), the UK (CDPA ss. 50B and 50BA) and Canada (Copyright Act s. 30.61).
- **This repo does not contain Line 6 IP.** The patcher holds only addresses, table layouts and a few short runs of stock bytes it checks before writing. You bring your own copy of the official firmware, and the build changes it on your computer.
- **HX Edit is patched the same way.** `tools/hxedit_patch.py` holds no Line 6 data: it reads the knobs from your `.hxf` and changes catalog files in your own copy of HX Edit. Don't share the patched app, for the same reason as the `.hxf`.
- **Changing the firmware on your own unit** is private use. US law lets the owner of a program's copy adapt it to run it on their machine (17 U.S.C. §117), other countries are less clear, and Line 6's license terms may forbid it: that is a contract matter between you and Line 6.
- **Don't share the built `.hxf`.** It is Line 6's firmware with changes, and passing it on would infringe their copyright.
- No NAM captures are included either; you bring your own.

&nbsp;

</td>
</tr>
</table>

## Roadmap

**Next**

- ⬜ **Metronome in stereo**, with a choice of where it goes.

**Later**

- ⬜ **LFO knobs for the synth filters.**
- ⬜ **Crossover for mod blocks:** only the signal above an adjustable frequency goes into the effect; the frequencies below pass unchanged.
- ⬜ **Sample player:** a note on the bass plays a sound of your own at the pitch you play, in unison or octaves. A side project, with no date.

**Done**

- ✅ **The Helix Floor** (LoXtra 2.0), muetze's port: the HX Stomp's features, those the Floor lacks and has room for, with and without NAM A2 Lite. See [Helix Floor](https://muetze-online.github.io/loxtra/web/features.html#helix-floor).
- ✅ **Distortion Mix** (v1.2.1-bass.2, one Mix knob with Auto-Gain since v1.2.1-bass.3): drive above an adjustable frequency, the clean lows underneath. See [Distortion Mix](https://muetze-online.github.io/loxtra/web/features.html#distortion-crossover).
- ✅ **LoXtra Edit** (v1.2.1-bass.3, on Windows since v1.2.1-bass.5, both rows of More Blocks since LoXtra 2.0): a copy of HX Edit that knows the added knobs. See [docs/hx-edit.md](docs/hx-edit.md).
- ✅ **DI blend at the output** (v1.2.1-bass.4, DI Delay since LoXtra 2.0): the HX Stomp's input signal, unprocessed, mixed into the output at an adjustable level. See [DI Blend](https://muetze-online.github.io/loxtra/web/features.html#di-blend).
- ✅ **Instrument Level** (LoXtra 2.0): one input level for each bass, which every preset follows. See [Instrument Level](https://muetze-online.github.io/loxtra/web/features.html#instrument-level).
- ✅ **Preset Input Level** (LoXtra 2.0): an input level of its own for each preset. See [Preset Input Level](https://muetze-online.github.io/loxtra/web/features.html#preset-input-level).
- ✅ **Transient Shaper** (LoXtra 2.0): the stock firmware's hidden block, in the browser; in stereo it shapes both channels since 2027-01-02. See [Transient Shaper](https://muetze-online.github.io/loxtra/web/features.html#transient-shaper).
- ✅ **Save Fix** (v1.2.1-bass.6): the stock firmware can save a preset so that it no longer loads; found and fixed here, now in HXtra's `next` too. See [Save Fix](https://muetze-online.github.io/loxtra/web/features.html#save-fix).
- ✅ **Gain reduction meters for two compressors at once** (LoXtra 2.0): one bar each, one per band for the 3-Band Comp, with no DSP code of its own. See [Compressor Gain Reduction Meter](https://muetze-online.github.io/loxtra/web/features.html#gr-meter).
- ✅ **Snapshots 4–6 in LoXtra Edit** (LoXtra 2.0, on a Mac): shown, edited, exported and imported. See [docs/hx-edit.md](docs/hx-edit.md#snapshots-46).
- ✅ **The unit's Global Settings in LoXtra Edit** (LoXtra 2.0, on a Mac): Line 6's and those LoXtra adds, with backup and restore. See [docs/hx-edit.md](docs/hx-edit.md#global-settings-on-the-mac).

## Known issues

- **Export your presets before you go back to stock firmware.** Going back deletes the presets you changed on LoXtra (seen on an HX Stomp, 2026-11-25). Export them in HX Edit first (a preset as `.hlx`, a setlist as `.hls`). Exports from the installed HX Edit don't keep the knobs LoXtra adds, so set them again after an import; exports from a [patched copy](docs/hx-edit.md) keep them. Exports from the installed HX Edit and from LoXtra Edit on Windows hold snapshots 1–3 only; those from [LoXtra Edit on a Mac](docs/hx-edit.md#snapshots-46) hold all six.
- **Quit HX Edit before you play on snapshots 4–6.** While HX Edit is connected it reads the preset again and again, and each read briefly switches the HX Stomp to snapshots 1–3 and back. On snapshots 4–6 that chops every block that differs from snapshots 1–3, which sounds like a buzz, on a reverb for example. Closing HX Edit's window isn't enough; quit it completely. [LoXtra Edit](docs/hx-edit.md#snapshots-46) on a Mac reads the preset without that switch (measured on an HX Stomp, 2026-12-30). Not fixed yet for the installed HX Edit, in HXtra either ([#164](https://github.com/wisemandenny/hxtra/issues/164), [#203](https://github.com/wisemandenny/hxtra/issues/203)).
- HX Edit's full backup (File > Create Backup..., `.hxb`) shows nothing at all on a Mac when the backup folder HX Edit remembers for that unit no longer exists, or when none is set: it then fails silently instead of falling back to a default folder. This isn't caused by LoXtra and happens on stock firmware too. Fix: with HX Edit closed, create that folder again, or in `~/Library/Application Support/Line 6/HX Edit/HX Edit.prefs` set `BackupDir` under your unit's key (`0x00210006` HX Stomp, `0x00210001` Helix Floor) to a folder that exists. Keep that folder afterwards. With that, the backup worked on an HX Stomp with stock 3.80, and the dialog showed on a Helix Floor (2026-12-11). Under LoXtra the full backup ran through twice on an HX Stomp, with builds started from RAM (2026-12-27); an earlier try under such a build crashed the unit.
- With the breathing line on, the BPM beat dot sometimes draws half lit.
- Tapping the tempo doesn't yet move the Metronome's beat onto your taps.
- A preset made before 1.2 (on stock firmware or an earlier HXtra) that is close to the DSP limit may open empty. With FX Loop Noise Gate in your build, each FX Loop and Return block counts 0.2% more (0.4% stereo); with Input Sidechain, each Noise Gate block counts 0.1% more (0.2% stereo). With Distortion Mix, each mono distortion block counts 1% more, which takes three factory presets over the limit: 13B, 18A and 29C open empty. To fix it, remove a block from the preset on stock firmware, or untick those features on the setup page.
- Distortion Mix: the installed HX Edit doesn't show the new knobs (Frequency, Mode, Mix; it has its own list of each block's knobs). A [patched copy](docs/hx-edit.md) does.
- **Presets from v1.2.1-bass.2 with a mono distortion or Regal Bass DI don't load on v1.2.1-bass.3.** bass.2 stored Dry Level and Wet Level where bass.3 has Mix, and the HX Stomp drops the whole preset, not just the block. Before you update, export those presets with the installed HX Edit (not a patched copy) and import them afterwards: the blocks stay, and the crossover knobs start at their defaults. The full round trip is not tested yet.
- **Don't save presets while LoXtra runs from RAM** (setup page or `tools/hxf_ram.py`). A save can still reach the HX Stomp's preset memory, and on the first RAM run after power-on a saved preset came back empty or with blocks from other presets (seen on an HX Stomp with v1.2.1-bass.3, 2026-12-03). Installed, the same build saved and reloaded every preset normally.
- After loading a preset that's over the DSP limit (it loads empty), Path A Out acts as Main L/R until you change Path A Out (turn it away and back).
- Parts from upstream `next` (the MIDI and Phones blocks, Hold Sustain, Volume Off and more) are not in an upstream release yet. Their authors tried them on the unit; muetze has not tried all of them.
- HX Stomp XL: the Breathing Line stops moving while the TAP tempo pop-up or a header notice is up ([#387](https://github.com/wisemandenny/hxtra/issues/387)).
- HX Stomp XL: with the gain reduction meter at Middle, its band covers the tails of g, j, p and y in the preset name on the Play view ([#483](https://github.com/wisemandenny/hxtra/issues/483)).

Found something else? [Open an issue](https://github.com/muetze-online/loxtra/issues/new/choose).

## Acknowledgements

LoXtra would not exist without the work of others. Thank you to:

- **[wisemandenny](https://github.com/wisemandenny)**, for [HXtra](https://github.com/wisemandenny/hxtra), which this fork is built on: LoXtra is built from its code, and the features [from HXtra](#from-hxtra-by-wisemandenny) and the first versions of some of those [done differently](#done-differently-in-loxtra) come from there.
- **[Derek Bui (nocaseguy)](https://github.com/nocaseguy)**, for [hx-stomp-nam-lite](https://github.com/nocaseguy/hx-stomp-nam-lite), the foundation HXtra is forked from. It brought the SHARC assembler and simulator, the NAM A2 Lite kernel, the firmware container tools, the RAM loader and the setup page, and it showed that the HX Stomp's firmware can be changed safely.
- **[Suddl3](https://github.com/Suddl3)**, for [HX Unbound Floor](https://github.com/Suddl3/hx-unbound-floor): NAM A2 Lite on the Helix Floor is theirs, built on [savedadodo's port](https://github.com/savedadodo/helix-floor-nam-lite). Our builds run its scripts unchanged (`unbound/`). The DSP Usage display on the Floor is theirs too, unchanged (`src/m4/floor/floor_dsp_meter.s`), and the settings page there builds on their code (`tools/patch_floor_menu.py`).
- **[ghidra-sharc](https://github.com/roblg/ghidra-sharc)**, whose SHARC opcode tables the assembler adapts.
- **[Neural Amp Modeler](https://github.com/sdatkinson/neural-amp-modeler)**, by Steven Atkinson.
- **[Jason Shimmy](https://jasonshimmy.com/)**, for [HelixHelp](https://helixhelp.com/), whose model list gives Real block names the gear each model is based on.

## License

LoXtra is [GPL-3.0-or-later](LICENSE). Third-party notices are in [NOTICE](NOTICE). This is a modified version of HXtra v1.2.1: Distortion Mix was added in November 2026, LoXtra Edit and DI Blend in December 2026; the changes since v1.2.1 are in the fork's [release notes](https://github.com/muetze-online/loxtra/releases). Line 6, Helix, HX Stomp, HX Effects and HX Edit are trademarks of Yamaha Guitar Group, Inc. LoXtra is not affiliated with, endorsed by or supported by Line 6 or Yamaha Guitar Group.
