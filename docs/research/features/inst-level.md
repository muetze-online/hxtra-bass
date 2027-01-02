# Instrument Level (`HX_INST_LEVEL=1`, `tools/features/inst_level.py`, `src/m4/inst_level.s`, `src/m4/inst_names.s`)

A level for each of seven instruments, picked in Global Settings, and a preset's own Guitar Pad level in dB. Both act at the instrument input only. Status tags as in [conventions.md](../conventions.md).

## What it does

- **Global Settings > LoXtra**: Active Instr. (seven names, `Inst 1`..`Inst 7` at first; a press opens the stock name editor, eight characters), Instr. Level (-15..+15 dB in 0.5 dB steps, a press sets 0 dB). The Helix Floor has the same two knobs.
- **Guitar Pad of a preset** (Input block, setting `0x86`): Global, Off, On as in the stock firmware, then -12..-0.5 and +0.5..+12 dB. With a dB value the analog pad is off, even while the global one is on.
- **The sum** of both goes to the DSP, at most +20 dB. Return and USB as a path's source get 0 dB, and the dry USB pair (5/6) stays as it comes from the converter.
- Everything at its default sends 0 dB, the value the stock app has.

## How it works

- **The gain** [verified on unit]: the DSP app has `inputGain.0` and `.1` (IDs 4192 and 4193, float dB, -120..+20, one per path), which the stock M4 never sets. `il_select` runs after the stock send of a path's source (`0x28df56c8`), keeps the context and the source, and sends the path's gain. So there is no new DSP code.
- **One ID for seven levels**: Instr. Level is one virtual setting (`0xf8`). Its table entry in `virtual_settings.s` names a container and a first bit, and `il_sync` points it at the picked instrument's field (`FIELDS` in `tools/setting_ids.py`), so the engine's turn, press and text act on that instrument.
- **Preset level**: `0x86` keeps its record, only its maximum and texts are wider. The pad's switch treats every value but Global and On as Off. `il_stored` follows the main store's write (`0x28e1f0d8`).
- **A preset HX Edit sends** [verified on unit]: its settings go into the records directly, past the store's write, so the level came one load late. `il_loaded`, after the call at `0x28df1fca`, sends it at once.
- **An error from a send never goes back to the preset loader**: the loader would stop there.

## The names

- A press on Active Instr. opens the stock name editor in a mode of its own (4), which only `inst_names.s` answers. `in_click` owns the press (`0x28dcee60`), as the stock one would go back to Inst 1. OK writes the texts of Active Instr. in place, Cancel leaves them. A save of the settings in the middle of OK's write, or an OK in the middle of a save, keeps the new name: the save reads the texts with interrupts off and encodes them again when a name came in meanwhile, and `nu_put` marks the names as edited once more after the text is in place [verified offline: `tests/test_inst_names.py`]. Before, the save could take the half-written name or drop the mark.
- They are kept in the main store's records of IDs 33..44 (Variax settings, which the store write refuses and no preset takes): 60 characters in base 81, five to a record, the last four a check. The stock Globals file holds them, so there is no second file. A restore that writes the records back bit for bit as integers brings the names back [verified offline: `tests/test_inst_names.py`]. **Stock HX Edit's Restore From Backup does not bring them back** [verified on unit, 2026-12-27, stock 3.80 from RAM, HX Edit with only Global Settings ticked, records read with `0x55`]: the backup file holds all twelve integers unchanged, but HX Edit sends each setting in its own type. 34, 37 and 39..44 came back bit for bit, 33 and 38 as a bool (`True`), 35 and 36 as a float (16777217 as 16777216.0, 123456789 as 123456792.0). Such a set fails the check, so the next save writes the unit's own names again [verified offline: `tests/test_inst_names.py`]: a restore leaves the names on the unit as they are, and after an installation, which clears them, they have to be typed again. HX Edit takes the types from a table in its program (ID, type, default); `tools/hxedit_globals.py` makes the four integers in the copy `hxedit_patch.py patch` makes, see [hx-edit.md](../../hx-edit.md). With such a copy a backup and a restore bring all twelve back bit for bit [verified on unit, 2026-12-27, HX Edit 3.82 on Apple Silicon, an Instrument Level build from RAM whose own saves were off, records read with `0x55`: seven test names, then other names written over them, then the restore]. The names show at once (`in_restored`, after HX Edit's write is taken); before that hook Active Instr. showed the old ones until the next save of the global settings.
- The levels and the active instrument come back from a restore with any HX Edit (the engine turns the containers' floats into ints again, [settings.md](../m4/settings.md)) [verified on unit, 2026-12-27, a build from RAM, HX Edit 3.82: test values in 105, 106, 108, 111 (worth 1) and 114, others written over them, then a restore with only Global Settings ticked: all came back bit for bit, Active Instr. and Instr. Level showed them at once; with floats sent through `0x56` the output changed by the level's -2.00 dB]. While the write re-applies the settings, the Guitar Pad's among them, the containers are floats and the level would read 0 dB, so `il_restored` sends the gain again before the reply, also when the write is refused.
- Restore Global Settings puts the first names back.
- **Over USB** (`src/m4/inst_names_usb.inc`, both units): editor command `0x2c`, parameter `{instrument 0..6: name}` with the eight characters as one 64-bit number, the first its highest byte, as HX Edit hands a command numbers only. 0 or blanks give the default name; any other instrument only reads. The reply is always all seven names, a string of 56 bytes. A name from the computer is taken like one from the unit's editor, so it is saved with the next save of the settings. Stock `0x19` can't do it: the HX Stomp refuses the records of the names (-21), and on the Helix Floor those IDs are real Variax settings. The Global Settings window of a patched HX Edit uses it ([hx-edit.md](../../hx-edit.md#global-settings-on-the-mac)). Checked on an HX Stomp and on a Helix Floor with NAM, started from RAM: all seven names set, read back and given back, seven malformed parameters refused (-3). The number is free on HX Unbound Floor too, unlike `0x4f`.

## Measured on the unit [2026-12-22, from RAM, a test image that takes USB 5/6 as the instrument]

| step | expected | read |
|---|---|---|
| Instr. Level -15 / -6 / -0.5 / +0.5 / +6 / +15 dB, 3 takes each | the setting | -15.00 / -6.00 / -0.50 / +0.50 / +6.00 / +15.00 dB, spread up to 0.002 dB |
| press on Instr. Level | 0 dB | 0.00 dB |
| preset at +12 dB, against Off | +12 dB | +11.99 dB |
| preset at -6 dB, against Off | -6 dB | -6.05 dB |
| dry USB pair, USB as the source | no change | no change |
| Instr. Level +6 dB through snapshots 2, 3 and 1 | stays | -34.04 dBFS each, as before the change |
| presets sent over USB, Guitar Pad Off / +12 / Off / +12 / +12 / Off | at once | -40.05 / -28.05 / -40.05 / -28.05 / -28.05 / -40.05 dBFS, the same over 6 s |
| I/O Number (Live), noise at -30 dBFS, Instr. Level 0 / +6 dB | output +6 | input -23.9 / -23.9 LUFS, output -23.9 / -17.9 LUFS |
| DI Blend at 0 dB, path A muted, Guitar Pad Off / +12 / -6 dB | no change | -40.05 dBFS each |
| Noise Gate's threshold (-6 dB point, noise), Instr. Level at -6 dB, Input Sidechain Off, Guitar Pad Off / +12 dB | +12 dB | -35.8 / -23.6 dB, within 0.5 dB |
| the same with Input Sidechain On | no change | -29.2 / -29.2 dB, within 0.5 dB; a Gain block at +12 dB before the gate instead of the pad: -29.2 dB |
| the Input block's own gate On (Threshold -40 dB), noise in 2 dB steps: source level where it lowers the output by 6 dB, Guitar Pad Off / +12 / -12 dB (2026-12-31) | moves by -12 / +12 dB | -50.54 / -62.53 / -38.54 dBFS: moved by -12.00 / +12.00 dB |
| change of instrument by 6 dB, sine of 100 Hz at -26 / -20 dBFS | no step | nothing above -75 dBFS over 1 kHz, for 19 to 28 ms, six changes |

The DSP reads the I/O Meters' input before Instr. Level and Guitar Pad, the output after them. The row above is from before the M4 added the level to the input side: `il_send` writes path A's gain into `io_level` of `io_meter.s`, see [io-meters.md](io-meters.md). With it, the same noise reads -29.9 / -23.9 / -17.9 LUFS on both sides at -6 / 0 / +6 dB (within 0.1), and a sine at full scale fills the input bar to red at -6 dB while the output bar stays two segments short; 3 dB lower both bars are equal. The Input block's gate comes after the level and reacts to it: the level is the block's hidden `gain` (`0x80`), between the meters and the gate composite `0x600014`, in both Input blocks of the Helix Floor as well [verified offline there]. DI Blend and the Noise Gate's Input Sidechain take the signal before the level, too: a change of the level changes DI Blend's share of the sound, and not the sidechain's threshold.

The names were changed, kept and cancelled on the unit with an image whose save does nothing.

On the flashed unit the levels, the active instrument, the names and the preset levels are kept across a power cycle.

From the instrument jack [verified on unit, flashed `1387cccd`, 2026-12-23]: the wet USB track against the dry one of the same recording, 10 sections per step. Guitar Pad at -12 / -6 / -0.5 / +0.5 / +6 / +12 dB gives -12.000 / -6.000 / -0.500 / +0.500 / +6.000 / +12.000 dB (deviation under 0.001 dB). The input was quiet, dry peaks -72 to -33 dBFS.

The installed HX Edit 3.82 [verified on unit, 2026-12-23]: it shows a Guitar Pad of +6 dB as On and writes `@guitarpad` 2 into the exported preset, so an import sets On. Opening the preset leaves the one on the unit as it is.

HX Edit 3.82 defines `@guitarpad` in `HelixModelDefs.bin` (`@global_params`, 0..2) and shows it with the type `guitar_pad` of `HelixControls.json` (three segments). `tools/hxedit_patch.py patch` gives its copy the image's values: the maximum from the value texts in Entry 0, the type as a list. Run on macOS with the unit (2026-12-23): it shows +6 dB, a level picked in the list reaches the unit at once, and an export (`@guitarpad` 21 for -3 dB) and import keep it.

## Tests

`tests/test_inst_level.py` (the settings, the sum and its limit, the sources, preset loads, the reset) and `tests/test_inst_names.py` (the editor, the store, a restored backup), both in `tests/m4emu.py`.
