# HX Edit with HXtra knobs

HX Edit knows each block's knobs from its own catalog. Knobs HXtra adds (Distortion Crossover's Frequency, Mix or Dry/Wet Level and Mode, the GR meter's position, direction and thickness, the FX Loop gate, Input Sidechain) aren't in that catalog, so HX Edit doesn't show them, and its exports (`.hlx`, `.hls`) drop them. Import such an export again and those knobs are back at their defaults.

`tools/hxedit_patch.py` adds the knobs your build has to a **copy** of HX Edit. The copy then shows them, exports them and imports them again. The installed HX Edit stays as it is.

**Status:** ran on an HX Stomp with HX Edit 3.82 on macOS. With v1.2.1-bass.2 (every feature ticked, run from RAM): the probe accepted every block, and HX Edit showed the new knobs with the values set on the unit. With a development build that has Distortion Crossover's Mix knob: the same, plus a preset exported, changed, imported and read back on the unit, exported again with the same values, and a setlist export (`.hls`) with the knobs.

## What you need

- A Mac. The patched copy is signed ad hoc with `codesign`, which only macOS has. Windows is not supported yet.
- HX Edit for firmware 3.80 (tested with HX Edit 3.82). After an HX Edit update, patch a new copy of it.
- Python 3.10 or newer with `msgpack`, and for the check on the unit `pyusb`: `pip install msgpack pyusb`.
- This repository (`git clone -b bass https://github.com/muetze-online/hxtra-bass.git`).
- Line 6's stock firmware `HX_Stomp_v3.80.0_0x103966115.hxf` (see [Building](building.md#requirements)).
- **The `.hxf` you installed** (from the setup page or `build.py`). The patch must fit that build exactly, so keep that file.

## Patch a copy

```sh
cd hxtra-bass
export HX_STOMP_HXF=path/to/HX_Stomp_v3.80.0_0x103966115.hxf

# what would change (writes nothing)
python3 tools/hxedit_patch.py plan path/to/HXtra_v1.2.1.hxf --app "/Applications/HX Edit.app"

# copy HX Edit and patch the copy
python3 tools/hxedit_patch.py patch "$HOME/Applications/HX Edit (HXtra knobs).app" path/to/HXtra_v1.2.1.hxf --from "/Applications/HX Edit.app"

# check the copy against the build (reads only)
python3 tools/hxedit_patch.py check "$HOME/Applications/HX Edit (HXtra knobs).app" path/to/HXtra_v1.2.1.hxf
```

`patch` refuses the installed HX Edit and patches a copy only. It removes the copy's quarantine flag and signs it ad hoc. A note in the copy (`Contents/Resources/hxtra-knobs.json`) records which build it was patched for: patching the same copy again changes nothing, and patching it for another build is refused. For a new build or a new HX Edit, make a new copy.

## Check it on the unit first

A patched HX Edit sends every block of a patched model with the patched number of knobs. Firmware that doesn't have those knobs drops the **whole preset** (an empty preset after an import). So before you use the copy, let `probe` check that the unit runs the build you patched for:

1. Quit HX Edit (any copy). The probe talks to the HX Stomp over USB.
2. On the HX Stomp, select a preset you can spare, best an empty one. The probe writes into its edit buffer only and saves nothing. To restore the preset afterwards, select it again.
3. Run:

```sh
python3 tools/hxedit_patch.py probe path/to/HXtra_v1.2.1.hxf
```

It writes one block for each kind of change and reads it back. "N of N accepted" means the copy fits. Any block dropped: don't use the copy, and check that the `.hxf` is the one installed.

## What it changes

If your build has the Metronome block, the copy also gets it: HX Edit lists it under Looper > Mono and its exports and imports keep its values. It takes preset ID 181, which HX Edit uses for an output block of the Helix Floor, so the copy no longer knows that one.

NAM A2 Lite sits on Xenomorph Fuzz Mono's preset ID with Xenomorph's value types, so HX Edit keeps its blocks without a patch but shows them as Xenomorph Fuzz. The copy shows them as NAM A2 Lite with NAM's knob names (Input, Treble, Output, Polarity, Bass, Mid, Model, Mid Freq, Q, High Cut), in the edit view and in the block browser (Distortion > Mono). Only that list entry changes: the knob keys, ranges and value types stay Xenomorph's, so `.hlx` files are the same as from stock HX Edit, and Xenomorph Fuzz under Distortion > Stereo stays as it was. The same works for any build model that takes over a stock model's preset ID with its value types.

Only files in `Contents/Resources` of the copy: `Helix.sym`, `HelixModelDefs.bin`, `HX_ModelCatalog.bin`, `HX_ModelCatalog.json` and `HelixControls.json`. Every value comes from your own files when you patch: the knobs are the ones your `.hxf` has beyond stock 3.80 (Entry 3 of both images), and each new knob gets the display type that stock knobs with the same range use (dB, Hz with Off, percent, on/off). List knobs whose labels no stock knob has, such as Mode (Full/Xover), get a display type of their own. With `--labels stock` they take a stock type with as many labels instead (Off/On for Full/Xover).

## Limits

- Tap command footswitches need no patch: HX Edit exports and imports them as they are (tested with the Command Center on FS1 and FS2).
- NAM A2 Lite in exports: `.hlx` files name it `HD2_DistXenomorphFuzzMono` with Xenomorph's knob keys, as stock HX Edit does. Its list knobs (Polarity, Q) show Xenomorph's value names, because the copy keeps Xenomorph's definition. Stock HX Edit shows NAM blocks as Xenomorph Fuzz.
- Bank B (snapshots 4–6) and the preset colour travel only in the unit's own preset files. HX Edit never sees them: exports lose them, and HX Edit's Save or Import writes the preset without them.
- A stereo block shows the mono block's new knobs at their defaults, because HX Edit has one list for both. That's harmless: the unit gets the stereo block's own knobs only.
- HX Edit rounds percent knobs to whole percent (Blend 30 % can come back as 29 %) and writes that value when it saves.

## Don't share the patched app

It is Line 6's program with changed files. Patch your own copy and keep it to yourself, as with the firmware. This repository holds no Line 6 data: the tool reads everything from your files on your computer.
