# LoXtra Edit: HX Edit with LoXtra knobs

HX Edit knows each block's knobs from its own catalog. Knobs LoXtra adds (Distortion Mix's Frequency, Mix or Dry/Wet Level and Mode, the GR meter's position, direction and thickness, the FX Loop gate, Input Sidechain) aren't in that catalog, so HX Edit doesn't show them, and its exports (`.hlx`, `.hls`) drop them. Import such an export again and those knobs are back at their defaults.

`tools/hxedit_patch.py` adds the knobs your build has to a **copy** of HX Edit, called **LoXtra Edit** and the unit it is for (**LoXtra Edit Stomp**, **LoXtra Edit Stomp XL** or **LoXtra Edit Floor**). The copy shows them, exports them and imports them again, and it counts DSP as your build does. The installed HX Edit stays as it is.

**Status:** ran on an HX Stomp with HX Edit 3.82 on macOS. With v1.2.1-bass.2 (every feature ticked, run from RAM): the probe accepted every block, and HX Edit showed the new knobs with the values set on the unit. With a development build that has Distortion Mix's Mix knob: the same, plus a preset exported, changed, imported and read back on the unit, exported again with the same values, and a setlist export (`.hls`) with the knobs. With v1.2.1-bass.2 from RAM, the copy's name, NAM A2 Lite under Amp > NAM and NAM's values ran on the unit too, and a copy patched with `--keep-xenomorph` showed NAM A2 Lite and Xenomorph Fuzz Stereo blocks both as Xenomorph Fuzz with Xenomorph's values. With v1.2.1-bass.2 and with an upstream HXtra build from RAM: a preset with two NAM A2 Lite blocks, the FX Loop gate, the GR meter, Input Sidechain and the Metronome exported, changed, imported and read back on the unit; a NAM A2 Lite block moved in HX Edit kept both blocks and their values. The icon shows in the Dock, and the DSP count holds: the copy greyed out a block that the unit refused when stock HX Edit sent it. With v1.2.1-bass.3 installed (not from RAM): LoXtra Edit patched for it ran on the unit, and presets built on the unit or imported with HX Edit kept every block and the crossover knobs through saving, reloading and a power-cycle. With v1.2.1-bass.6 installed: the probe accepted every block it can test (all but the Output block), and a preset with the MIDI, Phones and Hold Sustain blocks exported, imported and changed knob by knob in LoXtra Edit read back on the unit with every block and value. With LoXtra 2.0 from RAM: the probe accepted all 11 blocks it tests, the Output block (DI Blend, DI Delay) among them, and both block rows of More Blocks ran with parallel and serial presets (section below). With a LoXtra 2.0 build with NAM A2 Lite from RAM: the probe accepted all 11 blocks, NAM's ten knobs read the same on the unit and in HX Edit in both directions, and in six cases near the DSP limit the copy greyed out exactly the blocks the unit refused (once each; saving and importing not tried with this build). Not tried on an HX Stomp XL or the Helix Floor.

## On the setup page (no command line)

Step 5 of the [setup page](https://muetze-online.github.io/hxtra-bass/web/#hx-edit) does the patch in the browser, right after it built your `.hxf`: click the box and choose HX Edit (or its `Contents` folder); or drag it there: in Chrome HX Edit itself from the Finder, in Safari its `Contents` folder (Show Package Contents); Safari doesn't take the dragged app, and Path Finder doesn't pass it on as a folder. The page reads HX Edit's catalog files and its program, patches them with `tools/hxedit_patch.py` (in Pyodide, as the firmware build) and offers `Install LoXtra Edit Stomp.zip`. Nothing of HX Edit leaves your computer, and the zip holds only the patched files and an installer.

The names below are the HX Stomp's; for a Helix Floor (step 4 there) read LoXtra Edit Floor. The page has the Helix Floor only where the release has firmware for it.

Unzip it and double-click `Install LoXtra Edit Stomp.command`. If macOS says it can't check the file (it didn't on macOS 26 with Chrome), click Done, then System Settings > Privacy & Security > Open Anyway, and Open. The installer finds the HX Edit you dropped (same files, checked by MD5; in `/Applications` or with Spotlight), asks in a window where the copy should go (suggested: `/Applications`; a folder you may not write to is refused), copies HX Edit there as `LoXtra Edit Stomp.app`, lays in the patched files, draws the icon, removes the quarantine flag, signs the copy ad hoc and opens it. An earlier copy of the same name in that folder goes to the Trash; another unit's copy stays, and so does one made before LoXtra 2.0, called HXtra bass Edit: delete that yourself. You type nothing; the copy then starts without the first-start steps below.

On Windows (new, tested on few computers so far) choose or drag the folder `HX Edit` instead, usually `C:\Program Files (x86)\Line6\HX Edit` (the one that holds `HX Edit.exe` and `res`). Extract the zip (right-click, Extract All) and double-click `Install LoXtra Edit Stomp.cmd`; if SmartScreen says it protected your PC, click More info, Run anyway. The installer (`install.ps1`, run by the `.cmd`) finds that HX Edit under Program Files (same files, checked by MD5), copies it without its uninstaller to `%LOCALAPPDATA%\Programs\LoXtra Edit Stomp`, lays in the patched files, draws the icon (`icon.ps1`, a copy of `tools/hxedit_icon.ps1`), makes a shortcut **LoXtra Edit Stomp** in that folder and in the Start menu, and starts the copy. An earlier copy there goes to the Recycle Bin; a folder there that this installer didn't make is left alone. The copy's window is still titled HX Edit; tell it apart by the Start-menu entry and the icon. Never run HX Edit and the copy at the same time: only one can talk to the unit, and Windows doesn't stop you.

The rest of this page is the same patch from the command line, plus the check on the unit (`probe`), which the page can't do.

## Two units, two copies

A copy fits one unit and one firmware file. With an HX Stomp and a Helix Floor, make one for each; the names keep them apart, and both can lie in the same folder.

- **Never use a copy with the other unit.** The two use some preset IDs for different blocks (380 is the MIDI block on the HX Stomp and NAM A2 Lite on the Floor; 381 is Phones and the Metronome), so the copy takes one block for another, and presets can get lost.
- **Run one copy at a time**, and connect only the unit it is for: HX Edit opens every unit it finds. On a Mac the copies can't run together, as they share HX Edit's bundle ID.
- **Presets move as `.hlx` files.** Export with one unit's copy, import with the other's, and edit on there: the file names the blocks, and the importing copy gives them its unit's IDs. Tested once in each direction with the Metronome, MIDI, Phones, Teemah! and Deluxe Comp, and DI Blend and DI Delay at the output: every value arrived, read back from the unit.
- **A single block moves with its preset.** Import the whole preset into an empty preset slot, copy the block there and paste it into the preset that should get it.
- **NAM A2 Lite moves too, without its capture.** The copies name the block and its knobs alike, though the two units store it under different preset IDs. Tried once in each direction, read back from the unit: Model, Input (Drive), Bass, Mid, Treble, Output (Ch Vol) and Polarity arrived with their values, and the block played.
  - **The capture stays behind.** The file holds only its slot number. Put the capture in the same slot on both units, or set Model again after the import.
  - **Knobs only one unit has are lost.** On the Floor, Mid Freq, Q and High Cut are gone and Presence stands at 5.0; on the HX Stomp, Presence is gone and Mid Freq stands at 650 Hz, Q at 0.7 and High Cut at its top. Going there and back doesn't restore them.
  - **It can sound different.** The two blocks come from two projects, and Bass and Treble are other filters. With the tone knobs in the middle both sound the same, but the Floor is about 5 dB quieter (one capture measured). The [features page](https://muetze-online.github.io/hxtra-bass/web/features.html#nam-a2-lite) compares every knob.
  - Files from HXtra bass Edit, stock HX Edit or a copy patched with `--keep-xenomorph` name the block another way; on the HX Stomp they arrive without NAM and without a message ([Limits](#limits)).
- Blocks and knobs the other unit's build doesn't have don't come along.

## What you need

- A Mac, or Windows (new, tested on few computers so far). On the Mac the patched copy is signed ad hoc with `codesign`; on Windows nothing is signed, and the icon and shortcut need Windows PowerShell (part of Windows).
- HX Edit for firmware 3.80 (tested with HX Edit 3.82). After an HX Edit update, patch a new copy of it.
- Python 3.10 or newer with `msgpack`, and for the check on the unit `pyusb`: `pip install msgpack pyusb`.
- This repository (`git clone -b bass https://github.com/muetze-online/hxtra-bass.git`).
- Line 6's stock firmware `HX_Stomp_v3.80.0_0x103966115.hxf` (see [Building](building.md#requirements)); for a Helix Floor build `Helix_Floor_v3.80.0_0x7d01f5efb.hxf`. Give Line 6's own file, not another project's build: the patcher refuses anything else, because knobs that file already has would be missing in the copy.
- **The `.hxf` you installed** (from the setup page or `build.py`). The patch must fit that build exactly, so keep that file.

## Patch a copy

```sh
cd hxtra-bass
export HX_STOMP_HXF=path/to/HX_Stomp_v3.80.0_0x103966115.hxf

# what would change (writes nothing)
python3 tools/hxedit_patch.py plan path/to/LoXtra_v2.0.0.hxf --app "/Applications/HX Edit.app"

# copy HX Edit and patch the copy
python3 tools/hxedit_patch.py patch "$HOME/Applications/LoXtra Edit Stomp.app" path/to/LoXtra_v2.0.0.hxf --from "/Applications/HX Edit.app"
# to keep NAM's .hlx files as stock HX Edit writes them (see Limits)
# ... --from "/Applications/HX Edit.app" --keep-xenomorph

# check the copy against the build (reads only)
python3 tools/hxedit_patch.py check "$HOME/Applications/LoXtra Edit Stomp.app" path/to/LoXtra_v2.0.0.hxf
```

On Windows (PowerShell) HX Edit is a folder: give the folder where a `.app` is named above, and a copy outside Program Files (you can't write there without admin rights):

```powershell
cd hxtra-bass
$env:HX_STOMP_HXF = "path\to\HX_Stomp_v3.80.0_0x103966115.hxf"
python tools\hxedit_patch.py patch "$env:LOCALAPPDATA\Programs\LoXtra Edit Stomp" path\to\LoXtra_v2.0.0.hxf --from "C:\Program Files (x86)\Line6\HX Edit"
python tools\hxedit_patch.py check "$env:LOCALAPPDATA\Programs\LoXtra Edit Stomp" path\to\LoXtra_v2.0.0.hxf
```

There `patch` copies the folder without `HX Edit Uninstaller.exe` (a folder with the uninstaller counts as the installed HX Edit and is refused), patches `res\`, keeps the files' line endings, leaves `HX Edit.exe` as it is, and adds `LoXtraEdit.ico` and the shortcut **LoXtra Edit Stomp** in the copy and in the Start menu. Start the copy from that shortcut. The note is `res\hxtra-knobs.json`.

`patch` refuses the installed HX Edit and patches a copy only. It removes the copy's quarantine flag and signs it ad hoc. A note in the copy (`Contents/Resources/hxtra-knobs.json`) records which build it was patched for: patching the same copy again changes nothing, and patching it for another build is refused. For a new build or a new HX Edit, make a new copy.

The copy is named after the unit your `.hxf` is for (**LoXtra Edit Stomp**, **LoXtra Edit Stomp XL**, **LoXtra Edit Floor**) in the menu bar, the Dock and the app menu, and its icon is HX Edit's with a blue "LoXtra" band, so you can't mistake it for HX Edit. `--name` picks another name. macOS still treats it as HX Edit (same bundle ID): the copy and HX Edit never run at the same time, which is right, as only one of them can talk to the unit, and both keep HX Edit's settings.

### First start on the Mac

The copy is signed ad hoc, not by Line 6 or Apple, so macOS blocks its first start (seen on macOS 26):

1. macOS shows **“LoXtra Edit Stomp” Not Opened** and offers only **Move to Trash** or **Done**. Click **Done**, not Move to Trash.
2. Open **System Settings > Privacy & Security** and scroll far down to **Security**. Next to **“LoXtra Edit Stomp” was blocked to protect your Mac.** click **Open Anyway**.
3. Enter your password (or use Touch ID). The copy starts.

From then on it starts like any app. A new copy (new build, new HX Edit) asks again.

## Check it on the unit first

A patched HX Edit sends every block of a patched model with the patched number of knobs. Firmware that doesn't have those knobs drops the **whole preset** (an empty preset after an import). So before you use the copy, let `probe` check that the unit runs the build you patched for:

1. Quit HX Edit (any copy). The probe talks to the HX Stomp over USB.
2. On the HX Stomp, select a preset you can spare, best an empty one. The probe writes into its edit buffer only and saves nothing. To restore the preset afterwards, select it again.
3. Run:

```sh
python3 tools/hxedit_patch.py probe path/to/LoXtra_v2.0.0.hxf
```

It writes one block for each kind of change and reads it back. The knobs on path A's Output block (DI Blend, DI Delay) are tested in that block, with values other than the defaults; the preset's other blocks stay. "N of N accepted" means the copy fits. Any block dropped: don't use the copy, and check that the `.hxf` is the one installed.

`--all` tests every patched block instead of one for each kind of change. Each takes one preset write, a dropped one two, and the probe stops at 60 writes (`--max-writes N`), or earlier when `hx_ctl.py` has fewer left since the unit started. It reports the rest as "not tested, limit reached", never as dropped, and prints the command that goes on from there (`--from-case N`). Before you run that, restart the unit with the same build and select the empty preset again. Exit status: 0 all accepted; 1 a block was dropped; 4 none was dropped, but a block could not be tested (its kind is unknown, or it is part of the signal path, like the Floor's Output); 3 all accepted so far, but the limit left some out. 4 goes before 3: the output still prints the command that goes on.

## What it changes

If your build has the Metronome block, the copy also gets it: HX Edit lists it under Looper > Mono and its exports and imports keep its values. It takes preset ID 181, which HX Edit uses for an output block of the Helix Floor, so the copy no longer knows that one.

The MIDI, Phones and Hold Sustain blocks (upstream's, in builds since v1.2.1-bass.6) get the same: MIDI under Modulation > Mono (preset ID 380), Phones under Send/Return > Mono (381) and Hold Sustain under Pitch/Synth > Mono (382); in stock HX Edit these IDs belong to input and output blocks of Helix Native and other devices, which the copy then no longer knows. The unit names MIDI and Phones without Mono; the copy lists them as `HD2_MidiMono` and `HD2_PhoneMono`, because HX Edit looks a mono block up by that name when it imports an `.hlx` file or sends a knob change. Hold Sustain's levels read in dB with Off at the minimum. Ran on an HX Stomp with v1.2.1-bass.6 installed: export, import and knob changes from HX Edit keep all three blocks and their values.

NAM A2 Lite sits on Xenomorph Fuzz Mono's preset ID with Xenomorph's value types, so HX Edit keeps its blocks without a patch but shows them as Xenomorph Fuzz. The copy shows them as NAM A2 Lite with NAM's knob names (Input, Treble, Output, Polarity, Bass, Mid, Model, Mid Freq, Q, High Cut), in the edit view and in the block browser under **Amp > NAM**, where the unit lists it too. NAM's values read as NAM's: Polarity Normal/Inverted, Q 0.7/1.4/2.8, Model as the slot's number and [the capture's name](#capture-names-on-nam-a2-lite). Distortion > Mono no longer lists Xenomorph Fuzz, as the unit no longer has it; Xenomorph Fuzz Stereo stays as it is. NAM A2 Lite has an entry of its own in the copy, with the name and knob keys the Helix Floor's copy uses, so `.hlx` files with it move [between the two units](#two-units-two-copies) but not from or to stock HX Edit ([Limits](#limits)). Another build model that takes over a stock model's preset ID with its value types gets that model's entry under its own name; its `.hlx` files stay the same as from stock HX Edit.

HX Edit adds up each block's DSP load from its own table and greys out what doesn't fit. Your build reserves more for some blocks than stock: NAM A2 Lite 22.75 % (Xenomorph Fuzz 10 %), Distortion Mix 1 % more on each distortion, the FX Loop gate 0.2 % (stereo 0.4 %), Input Sidechain on the Noise Gate 0.1 % (stereo 0.2 %). The copy takes each block's cost from your `.hxf` and raises HX Edit's figure by the difference, so it never lets through a preset the unit would refuse. `plan` lists every change.

Apart from the two block rows, the capture names, the window Global Settings and the names in a backup (next sections) only data files of the copy change: in `Contents/Resources` `Helix.sym`, `HelixModelDefs.bin`, `HX_ModelCatalog.bin`, `HX_ModelCatalog.json` and `HelixControls.json`, for the name `Contents/Info.plist` and `Base.lproj/MainMenu.nib`, and a new icon file `LoXtraEdit.icns`. The program itself stays Line 6's. Every value comes from your own files when you patch: the knobs are the ones your `.hxf` has beyond stock 3.80 (Entry 3 of both images), and each new knob gets the display type that stock knobs with the same range use (dB, Hz with Off, percent, on/off). List knobs whose labels no stock knob has, such as Mode (Full/Xover), get a display type of their own. With `--labels stock` they take a stock type with as many labels instead (Off/On for Full/Xover).

## Capture names on NAM A2 Lite

NAM A2 Lite's Model picks one of the unit's IR slots. The copy shows the slot's name next to the number, as HX Edit does on its IR blocks (`7: My Capture`), and `<EMPTY>` for a slot with nothing in it. The names are the ones HX Edit has read from the unit for its IR list. Tried on an HX Stomp and a Helix Floor with HX Edit 3.82 on an Apple silicon Mac: turning the knob, the list, saving, export and import. The Windows and Intel changes ran in an emulator only.

- Only the display changes: the saved value, the knob's key, type and range, and `.hlx` files stay as they are.
- The knob ends at 128, the last slot. A preset with a higher Model keeps it until you turn the knob in HX Edit, which shows 128 for it. 0 reads as `<EMPTY>`.
- An IR in the slot shows with its name too; NAM A2 Lite can't play it.
- On the HX Stomp, Model is a knob with decimals, and stock HX Edit puts names on whole-number lists only. `patch` therefore changes three places in the copy's program, for Apple silicon, Intel Macs and HX Edit 3.82's `HX Edit.exe`; `tools/hxedit_irnames.py` finds them by the instructions around them and changes all of them or none. A program it doesn't know stays as it is, and Model shows its number; `patch` and `check` say so. No knob of a stock model is changed by it.
- With `--keep-xenomorph` or `--labels stock` Model stays a number. A copy made before 2026-12-28 shows the number too; make a new one.

## More Blocks: both rows

Stock HX Edit shows the 8 blocks of the top row. If your build's More Blocks takes both rows from HX Edit (LoXtra 2.0 does; the tests below ran on an HX Stomp from RAM with that build), `patch` also changes the copy's program: the Edit view then shows up to 16 blocks on both rows, and you can add, delete and move blocks on the bottom row. `plan` and `patch` say so (`both block rows shown and edited`), `check` finds a copy that doesn't fit the build.

- **Parallel presets** are tested on an HX Stomp with HX Edit 3.82: add, delete, move, change the row, drag a block between two others, undo and redo.
- **Serial presets** show as two rows with a Split and a Merge, as HX Edit has no serial view. They stay serial. In a build with DI Blend the Output block has a knob **Rows** (Parallel, Serial, Tail) that says how the preset plays, and turning it switches the preset, as the Lower Knob on the unit does. Tail needs a parallel preset with the Merge behind column 4 to 7; otherwise the knob goes back. Rows is tested on an HX Stomp from RAM: Parallel and Serial with 16 blocks, Tail with 12, a refused Tail, undo and redo; undo of a turn from Tail to Serial leaves Serial, as the Merge has moved. Tested on an HX Stomp: add, delete, move, change the row, drag a block between two others, undo and redo.
- **Copy and paste** a block into an empty place works with up to 16 blocks: the pasted block gets a free number from all 16. Copies made before 2026-12-21 refuse the paste once 15 blocks are in the preset; `check` says so, make a new copy. Tested on an HX Stomp: with 15 blocks, a block pasted into the empty place on either row arrives as HX Edit shows it.
- **A model set at the unit** in an empty place shows in HX Edit with up to 16 blocks, as with a paste. Copies made before (also those with the paste fix) left the place empty in HX Edit once 8 blocks were in the preset; `check` says so, make a new copy. Tested on an HX Stomp: with 15 blocks, a model set in the empty place of the bottom row showed at once.
- A preset saved without the Rows knob that has blocks on both rows of a column becomes serial when it is sent to the unit while a serial preset is selected. Select another preset first.
- **Copies made before 2026-12-27** lose sight of blocks: when HX Edit reads an open preset again, after a turn of Rows or when the Split or the Merge changes at the unit, only the bottom row's block of a column stays in the view. The unit keeps every block. `check` names such a copy; make a new one.
- **Export and import** (`.hlx`) keep all 16 blocks and their values. With the Rows knob a serial or tail preset comes back as it was, since the file keeps the knob. The file's own layout has no place for it (`@topology0` is `SABJ`, as for a parallel preset with a Split and a Merge), so without the knob a serial preset comes back parallel: in builds without DI Blend, in files exported before, and for a serial preset saved by an older build and exported without being loaded; load and save it once on the unit first. To turn a parallel one serial again, set Rows to Serial, or select its Output block at the unit and turn the Lower Knob right (Serial Main L/R). Tested on an HX Stomp with the Rows knob (HX Edit 3.82, build run from RAM without Distortion Mix): a serial preset with 15 blocks and a tail preset with 16, saved, exported, overwritten and imported, came back with every block, every value, the routing and Rows. Before the Rows knob: a serial preset with 15 blocks came back with every block and value but parallel; a parallel one with 16 blocks came back unchanged.
- On a Mac `patch` and the setup page both change the copy's program, for Apple silicon and Intel Macs (also under Rosetta). A copy the setup page made before 2026-12-27 shows the top row only; make it anew. On Windows both change the copy's `HX Edit.exe` of HX Edit 3.82 the same way (not yet run on a Windows PC). That takes Line 6's signature off the copy's `HX Edit.exe`, since the change breaks it; the installed HX Edit keeps it. `check` says which of the program's codes (arm64, x86_64, win32) show both rows; a copy made before 2026-12-21 shows them on Apple silicon only, make it anew for an Intel Mac. So does a copy of an HX Edit version the patcher doesn't know; `patch` then says why.
- Use the copy only with the build it was made for: a build with the Rows knob needs a new copy, and older More Blocks builds and firmware without More Blocks can't take both rows.

`tools/hxedit_rows.py` finds the places by function names and the instructions around them, in the arm64 and the x86_64 code, and in each code changes all of them or none. `HX Edit.exe` has no function names: the patcher knows HX Edit 3.82's by its SHA-256 and changes the same places by address, all of them or none; any other `HX Edit.exe` stays as it is. No code of Line 6 is in this repository.

## Global Settings on the Mac

HX Edit has no page for the unit's Global Settings. A copy made with this script on a Mac gets a window of its own for them, **Global Settings…** in the menu Window, below Command Center: the pages of the unit's Global Settings on the left, their settings on the right, with the names and the lists of values the unit shows, Line 6's and those HXtra adds (Long Press, BPM Display, GR Meter, Instrument Level and so on, whatever your build has). `patch` and `plan` say `window Global Settings`.

The window goes into HX Edit 3.82 only: it reaches into HX Edit's own objects, whose layout another version may change. The patcher knows 3.82's program by the UUIDs in it, for Apple silicon and Intel; a copy of any other version is made without the window, and `patch` and `plan` say so.

- **Change a setting** and it is on the unit at once: the settings HXtra adds are applied as they arrive too (one that only changes what the screen shows, when the unit next draws it). The window writes that one setting only, in the type the unit holds it in, reads all of them back and says so if any other has changed. It reads the unit by itself a second after it comes to the front, and **Refresh** reads them again after a change at the unit. A change made at the unit while the window is in front is not announced to it: give the unit a second before you click there.
- **Name your instruments**: with Instrument Level in the build, each Inst Level has a field Name beside it, up to eight of the characters the unit's own name editor has, and Active Instr. lists the names. An emptied field gives the default name back. On the unit's own page of Global Settings a new name shows once the page is drawn anew.
- **Back Up…** saves every setting to a `.hxglobals` file, the instruments' names with them, **Restore…** brings them back. The file holds what the unit itself sent, so nothing is lost that HX Edit's own backup leaves out (see the next section). A restore takes a file of the same kind of unit with the same settings in the same types only, reads everything back and names what differs.
- **Before the first change** of a session the window saves a copy to `~/Library/Application Support/LoXtra Edit/Global Settings`.
- **A restore takes about a second for each setting that differs**; the window is locked meanwhile. It writes them one by one, not with the command that sends all at once (`0x56`): that makes the unit apply some 140 settings in one go, and an HX Stomp with stock firmware hung in it until it was switched off and on (with HXtra on it, 20 such uploads went through). Leave the unit a second after each change with tools of your own too, before you ask it anything.
- **If the unit does not say in time that it has taken a change** (HX Edit waits 5 seconds), the window asks it nothing by itself any more and shows no values until you click Refresh, which first waits out ten seconds. How long a unit may need then has not been measured.
- **On an HX Stomp the settings HXtra adds need an HXtra with this change** (or newer) on the unit: before, it took them from its own menu only, and the window says so. Line 6's settings work with any version, stock included.
- **Not restored**: what comes with the preset (the preset shown, the tempo of a preset, the volume knob's position), the tuner's own settings, which the unit takes from its menu only, and stores 3 and 4 of the unit's answer (the window's command reaches stores 0 to 2). The file holds those too, and the window names what differs there. It also names a setting that is not as in the file; a decimal the unit gives back with another last digit counts as the same.
- **Ring Polarity** makes an HX Stomp go to another preset, probably because the unit takes the turned polarity for a press of the switch. Save your edits first. The status line says so, after a restore too. Seen with stock 3.80 when the setting goes back to Normal.
- **If HX Edit loses the unit** during a change or a restore, the window waits up to 40 seconds for it to connect again and goes on.
- With two units connected the window takes the one the copy was made for.
- Left out: settings that belong to the preset (This Preset) and pages that aren't settings (Global EQ, MIDI, Wi-Fi). The instruments' names need firmware built from 2027-01-01 on, on the HX Stomp and the Helix Floor, and a copy made with its `.hxf`. A copy made for an older build has no Name fields, and its Restore… leaves the names on the unit as they are; so does a file without names.

It needs `pip install unicorn` and Apple's command line tools (`xcode-select --install`), because the window is compiled from `src/hxedit/settings_window.m` on your Mac and the list of settings is read out of your `.hxf` by running its menu code in an emulator. Without them the copy is made as before, without the window, and `patch` says why. A copy from the setup page and one for Windows don't have the window.

`tools/hxedit_settings.py` adds the window as a library beside the program and one load command to the program (arm64 and x86_64). The window finds HX Edit's functions by name and sends the editor's own commands: `0x55` reads all settings, `0x19` writes one. For the instruments' names it uses a command HXtra adds, `0x4f` (`src/m4/inst_names_usb.inc`), which the unit keeps apart from its settings.

## Global settings in a backup

Stock HX Edit's **File > Create Backup** saves the names of Instrument Level's instruments with the global settings, but its **Restore From Backup** loses them: it sends four of the twelve integers that hold them as on/off or a float. The unit then keeps the names it has. If your build has Instrument Level, `patch` makes those four integers in the copy's own table of the global settings (four bytes in each of the program's codes), so a restore with **Global Settings** ticked brings the names back, also from a backup stock HX Edit made. Tried on an HX Stomp with HX Edit 3.82 on Apple Silicon: all seven names came back into the unit's settings; Active Instr. shows them at once (firmware built before 2026-12-27: after its next save of the global settings). `patch` and `check` say so (`Restore From Backup brings them back`); a copy made before 2026-12-27 doesn't have it, make a new one.

- The levels, the active instrument and the other settings HXtra adds come back too, with stock HX Edit as well as with the copy, on firmware built from 2026-12-27 on. Older firmware keeps the ones on the unit. Turn the unit off and on after the restore, so every feature takes its settings over.
- A backup of stock firmware, or one made before you changed any of a feature's settings, has none of them: the restore leaves the ones on the unit.
- `patch` and the setup page both make the change; a Mac copy the setup page made before 2026-12-27 doesn't have it. Intel Macs and Windows' `HX Edit.exe` get the same change (tested offline only).
- On a Mac the window above has a backup of its own that carries all settings of the unit, whatever HX Edit's table knows, and the names with firmware built from 2027-01-01 on. On the Helix Floor it is the only backup that holds the names.
- `tools/hxedit_globals.py` finds the table by its rows, in each code exactly one, or that code stays as it is.

## Snapshots 4–6

Stock HX Edit knows three snapshots on an HX Stomp, so it never shows bank B. A build with More Snapshots and `HX_EDIT_SNAPSHOTS=1` (see [building](building.md#snapshots-46-in-hx-edit); the setup page builds both into every HX Stomp build) answers a patched copy with all six, and `patch` then changes the copy's program for the HX Stomp: its snapshot field and the menu bar's Snapshots menu list six (⌘1 to ⌘6), and you can select, edit, rename, colour, copy and paste snapshots 4–6, save the preset with them, and export and import it. `plan`, `patch` and `check` say so (`snapshots: six for the HX Stomp`). Stock HX Edit and stock firmware are answered as before.

Tested on an HX Stomp from RAM with HX Edit 3.82 on Apple silicon (2026-12-28 and 2026-12-29): six snapshots shown with names in the field and the menu, switching, a block bypassed in snapshot 4 only, a rename, Save Preset, Copy Snapshot in 5 and Paste Snapshot in 2, Export Preset and Import Preset; the unit held the same six afterwards, also after loading the preset again. With a build installed (2026-12-30): Export Preset, Create Backup and Restore From Backup; and the copy's Intel code under Rosetta.

- **Export and import (`.hlx`) carry all six.** The copy reads and writes preset files with six snapshots through commands of its own. On the unit the file keeps its list of three, as stock firmware and stock HX Edit read it, and snapshots 4–6 follow under a key of HXtra's, the way More Snapshots stores its bank B. Snapshots 4–6 that hold no sound, no name and no colour are not stored: such a preset is the file stock firmware would write. A preset saved while on snapshot 4, 5 or 6 is exported on snapshot 1, 2 or 3, the one three below: the unit stores its blocks with that snapshot's values, and HX Edit takes the current snapshot's values from the blocks. All six are in the export as they were saved, and an import brings the preset back on that lower snapshot. A file the unit can't store this way is refused, for one snapshots 4–6 of more than 3072 bytes together (HX Edit's own names and values stay far below): the place keeps its preset and its name in the preset list (ran on an HX Stomp, 2026-12-31).
- An `.hlx` from the copy lists `snapshot0` to `snapshot5`. Stock HX Edit imported one and restored a backup the copy had made (2026-12-30): the preset with six came back with its first three, their names and colours, and without bank B. Both files named snapshot 5 as the current one, so the unit was on a snapshot 5 that stock HX Edit shows without a name; exports from a build with the fix below name one of the first three. A backup of the same unit from stock HX Edit and one from the copy differed, apart from date and program name, only in what the copy adds: snapshots 4–6 and the current snapshot of a preset that has them, and the settings HXtra gives a model.
- **Fixed 2026-12-30: an export or backup of a preset saved on snapshot 4–6 gave that snapshot the values of the one three below** (a block bypassed in snapshot 5 came out with snapshot 2's state), and an import stored it so. The build read such a file as being on snapshot 4–6 while its blocks held the lower snapshot's values. The preset on the unit was right all along. Exports and backups of such presets made with an earlier build are wrong in that one snapshot: make them again. On an HX Stomp (2026-12-30), a preset with a block on in snapshots 1–3 and bypassed in 4–6, saved on snapshot 6: the copy's export had the block on in snapshot 6 with the build before, and with the fix, run from RAM, bypassed in 4–6 and the preset on snapshot 3. That export imported again: the preset came back on snapshot 3 with the block on, and bypassed on snapshot 6 (a sine measured 20 dB apart, as the block's gain is).
- Setlists and copying or renaming a preset in the list go the same way. On a unit run from RAM (2026-12-29): Export Setlist lists six snapshots for every preset; Import Setlist stores a preset with six as its list of three and the key, and one without bank B as a preset of three; a preset copied and pasted onto its own place keeps its six; a rename leaves them alone. With the build installed (2026-12-29): Export Setlist and Create Backup hold six snapshots for every preset; Import Setlist onto the loaded preset, stored with three before, stores it as its list of three and the key, the edit buffer shows all six at once, and after a power cycle every preset file reads back the same. Restore From Backup, presets only (2026-12-30): the preset with six came back with its six, and after a power cycle all 126 preset files read back the same. The copy's restore stored the presets as stock HX Edit's restore of the same backup did, with one difference: a model that HXtra gives more settings is stored with them, at their defaults. (Either program stores some presets in another form than they had, here 62 of 126.)
- **A preset without bank B** stays as it is while you only look at it or change single values. Undo, Redo and anything else that sends the whole preset give it a bank B of three unused snapshots, as selecting snapshot 4 on the unit would.
- While the copy is connected, the unit no longer switches to snapshots 1–3 for each read, which is what chopped the sound on snapshots 4–6. Measured on an HX Stomp (2026-12-30) with a sine through a block that is on in snapshots 1–3 only, the unit on snapshot 5: ten reads with the stock command made ten dips of about 20 ms, ten reads with the copy's command none, and with the copy connected there was none in a minute. With stock HX Edit the dips stay, each time it reads the preset; left alone it read none in a minute.
- **Intel Macs** (also Rosetta) get the same change in the copy's x86_64 code. It ran under Rosetta on a Mac with Apple silicon (2026-12-30): six snapshots with their names in the field and the menu, switching, a rename of snapshot 6 and Save Preset, and the unit held the new name. Not tried on an Intel Mac. **Windows'** `HX Edit.exe` stays at three snapshots.
- **A snapshot selected on the unit is announced to HX Edit like any other.** Stock firmware tells a connected HX Edit that the snapshot will change, then that it has. More Snapshots' own select (a footswitch, MIDI CC 69, also for snapshots 1–3) sent only the second message, and HX Edit takes that alone for a new preset: it reads the preset again and forgets a copied snapshot. The build now sends both, for stock HX Edit as well. Read back on an HX Stomp from RAM (2026-12-30) for HX Edit's own select and for More Snapshots'; in the copy, Paste Snapshot stayed available after a select and pasted. Not tried: a footswitch pressed while HX Edit is connected.
- Use the copy only with a build that has the option, and patch it against that build: `check` compares the two. Firmware without the option does not know the copy's five commands, and the copy then reads and writes nothing.

`tools/hxedit_snaps.py` finds the places by function names and the instructions around them and changes all of them or none, in each of the two codes; its own instructions go into unused bytes of the program. No code of Line 6 is in this repository.

## Helix Floor

LoXtra has no release for the Helix Floor yet; this describes the patcher with development builds. It works as for the HX Stomp, with the Floor's own stock file:

```sh
python3 tools/hxedit_patch.py --stock path/to/Helix_Floor_v3.80.0_0x7d01f5efb.hxf patch "$HOME/Applications/LoXtra Edit Floor.app" path/to/your-floor-build.hxf --from "/Applications/HX Edit.app"
```

- **One copy per unit and build.** The HX Stomp and the Floor use some preset IDs for different blocks (380 is the MIDI block on the HX Stomp and NAM A2 Lite on the Floor), so a copy made for one doesn't fit the other ([Two units, two copies](#two-units-two-copies)). `check`, `patch` and `probe` refuse the mix.
- **NAM A2 Lite** is a block of its own on the Floor (preset ID 380), listed under **Amp > NAM** with its eight knobs. Model reads as a number from 1 to 128 with the capture's name next to it ([Capture names on NAM A2 Lite](#capture-names-on-nam-a2-lite)).
- **Metronome, MIDI and Phones** are blocks of their own too (preset IDs 381, 518 and 605; Phones had 517 in development builds until 2026-12-30), listed under Looper, Modulation and Send/Return.
- **Guitar Pad** shows a preset's level in dB when the build has Instrument Level.
- **Both block rows** and eight snapshots are stock on the Floor and need no patch.
- **`probe`** talks to the Floor when it gets a Floor build (with the Floor's stock file, as above). It doesn't test NAM A2 Lite.
- **Import and paste need a Floor build with `store_repair`.** Without it the target preset ends up empty, only its name arrives, with stock HX Edit too: the unit reads other presets into the buffer it is still writing the new one from. `store_repair` gives each open preset file its own buffer. Save, load, export and moving blocks work without it.

Ran on a Helix Floor with HX Edit 3.82 on macOS and a development build installed (NAM A2 Lite, Distortion Mix, GR meter, Instrument Level): `probe` accepted all 7 blocks it tests; NAM, Distortion Mix, the GR meter's knobs and Guitar Pad at -3 dB showed the values set on the unit; saving, reloading and export kept them; moving a NAM and a distortion block kept every value; and with two NAM blocks on a path the copy greyed out a third, which the Floor refuses too. With a development build that has `store_repair` installed: importing a preset with a distortion, NAM A2 Lite, a dynamics block and Guitar Pad at +6 dB, and copying and pasting it, kept every block and value, read back from the unit (once each).

With a later development build installed (NAM A2 Lite, Metronome, MIDI and Phones blocks, FX Loop gate, Input Sidechain, DI Blend, DI Delay, Instrument Level): `probe` accepted all 10 blocks it tests (not the Output block). Metronome, MIDI and Phones went in from HX Edit's browser on both paths, and their knobs, the FX Loop gate, Input Sidechain, DI Blend, DI Delay, NAM and Guitar Pad read back from the unit with the values set in HX Edit; values set on the unit showed right in HX Edit. Saving, reloading, exporting, importing, copying and pasting kept every block and value, and so did moving a Noise Gate and an FX Loop block, the latter to the other path (once each). The Metronome loads off, as on the unit. That copy showed some new knobs without spaces (DIBlend, DryThru, GateDecay); since 2026-12-27 the patcher writes the names as the unit does.

## Limits

- Tap command footswitches need no patch: HX Edit exports and imports them as they are (tested with the Command Center on FS1 and FS2).
- NAM A2 Lite in exports: the copy's `.hlx` files name it `HD2_AmpNAMLite`, on both units. Stock HX Edit, HXtra bass Edit and copies patched with `--keep-xenomorph` name the HX Stomp's block `HD2_DistXenomorphFuzz`, with Xenomorph's knob keys. The two don't mix. The new copy for the HX Stomp imports such a file without a message, but the NAM block is missing; the other blocks arrive with their values (tried twice on an HX Stomp). The other way round, an older copy refused the whole preset from the new copy (seen on the unit). On the Floor such a file gives a real Xenomorph Fuzz with NAM's values on its knobs. Presets on the unit aren't affected: export them again with the new copy.
- `--keep-xenomorph` leaves HX Edit's Xenomorph Fuzz as it is: NAM A2 Lite then shows as Xenomorph Fuzz under Distortion > Mono, as in stock HX Edit, and its `.hlx` files stay as stock HX Edit writes them, so NAM can't move to the Helix Floor. You need it only to exchange NAM presets with stock HX Edit or older copies. Builds without NAM aren't affected.
- Bank B (snapshots 4–6) travels only in the unit's own preset files. Stock HX Edit never sees it (a copy for a build with `HX_EDIT_SNAPSHOTS` shows and edits snapshots 4–6, see above): exports lose it, and an import has none. From HXtra 1.3 on ([wisemandenny/hxtra#325](https://github.com/wisemandenny/hxtra/pull/325), not yet in v1.2.1-bass.6), the unit keeps bank B when HX Edit writes a preset back, so a Save keeps snapshots 4–6.
- The preset colour (This Preset) stays when HX Edit saves a preset or changes it. On the HX Stomp it also goes through exports and imports, with stock HX Edit too: firmware with Preset LED Color built from this change on writes it a second time into the preset's six Variax string tunings, which HX Edit carries and the HX Stomp doesn't use. A preset saved with older firmware needs one save on the unit (or in HX Edit) first. An imported preset shows its colour once selected, and dimmed beside another preset after its next save. A preset with Variax tunings of its own keeps those, and its export has no colour. The HX Stomp XL keeps the colour on a Save only.
- A stereo block shows the mono block's new knobs at their defaults, because HX Edit has one list for both. That's harmless: the unit gets the stereo block's own knobs only.
- On stock firmware, HX Edit's Save Preset can store a preset one byte short (seen with two NAM blocks), and neither HX Edit nor the unit can load it again. The unit's own save runs the same code. LoXtra builds include the [Save Fix](https://muetze-online.github.io/hxtra-bass/web/features.html#save-fix), which prevents it; a preset already saved short stays broken.
- HX Edit rounds percent knobs to whole percent (Blend 30 % can come back as 29 %) and writes that value when it saves.

## Don't share the patched app

It is Line 6's program with changed files. Patch your own copy and keep it to yourself, as with the firmware. This repository holds no Line 6 data: the tool reads everything from your files on your computer.
