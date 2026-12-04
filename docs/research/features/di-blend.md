# DI Blend (planned, `HX_DI_BLEND`)

A knob on path A's Output block that adds the unprocessed input under the processed sound, as a second DI would: per preset, in dB, Off by default (bottom of its range), the processed sound unchanged. Path A and path B stay free; with a split the DI comes in after the merge. Status tags as in [conventions.md](../conventions.md). This note holds the offline analysis (M1, 2026-12-03); nothing here has run on a unit yet.

## Why not in the app graph

- The app graph (blob 1, `HelixStomp_App`) cannot change: every image that edited it froze at boot ([../sharc/usb-routing.md](../sharc/usb-routing.md), "Blob 1 cannot change"). So no new mixer and no new writer.
- An empty path B (split first, merge last, the merge's B Level as DI) would take the preset's only split ([../m4/split-routing.md](../m4/split-routing.md)). Dropped: both paths must stay usable.
- The Output block's parameter map (Pan, Level, select) runs inside blob 1 (nested map 58, [../sharc/usb-routing.md](../sharc/usb-routing.md)), so a new Output knob gets no writer there. The M4 has to forward its value itself (below).

## Where path A's output goes [verified offline, Entry 4 blob 0 root list and Entry 2 disassembly, 2026-12-03]

- Blob 0's root list (header words 10/11; blob 1's node tree overrides some members, slot 83 → `0x60000a`) in list order. The I/O composite `0x600000` is slot 1. Output composites (`0x60000a`, `0x600009`, `0x600013`) have inputs and **no outputs**: they hand their audio on through buses.
- **The buses**: `0x25e6` (registry `0x200390`, process `0x8db2a`) adds its 16 samples into mono bus `DM(0,I0)` at PM `0xe45ba + 16 * idx` (count at DM `0xc73d5`, an index at or above it sends nothing). `0x25e8` (`0x200398`, `0x8db42`) adds 2 × 16 into stereo bus `idx` at PM `0xe467a + 32 * idx` (count DM `0xc73d6`). `0x2618` (`0x2002d8`, `0x8d872`) reads mono bus `idx` into its output and clears it, `0x261a` (`0x2002e0`, `0x8d88a`) the same for a stereo bus. So these are mix buses, not only meter taps: several senders add up, one reader takes the sum and empties it for the next block.
- In `0x60000a` (Output A): `[2]`/`[3]` `0x225` gains (R, L: Level × pan law, written by the Output map), `[4]` `0x2391` L + R at −6 dB each, `[7]`/`[9]` `0x25e6` into mono buses 0 and 1 (Send), `[11]` `0x25e8` into **stereo bus 2** (init 2), `[10]`/`[12]` meters `0x2390`. The root writes pid 1 (select 6, Send) and pid 2 (select 1 or 5, Main) choose which send carries audio.
- In the app: slot 86/87 `0x2618` idx 0/1 read the Send bus → USB 3/4 (`0x2aac` ch 2/3, slots 92/93). **Slot 89 `0x261a` idx 2 reads the Main bus** → buffers 5/6 → USB 1/2 (`0x2aac` ch 0/1, slots 90/91) → `0x600012` (Global EQ, see [usb-monitor.md](usb-monitor.md): USB out comes before Global EQ) → mixers with the computer's playback → Main writers `0x2aa8` (slots 126/127); slot 108 `0x25e8` idx 1 → slot 132 `0x261a` idx 1 → phones `0x2aab`.
- `0x261a` occurs only in the app (slots 89, idx 2, and 132, idx 1), in no blob 0 composite. **So a wrapper of `0x261a`'s process code that acts on `DM(0,I0) == 2` touches exactly the Main bus, once a block.**

## Where the input can be taken [verified offline]

- The I/O composite `0x600000` (app slot 1, so the first thing in a block): `[34]`/`[37]` `0x23a1` read the selected input (jack or USB, by `select`) into buffers 0/1, `[35]`/`[38]` the meters `0x2390` read them, `[36]`/`[39]` `0x80` (the Input block's hidden `gain`), `[40]` the Input gate `0x600014` (skipped with Input Gate Off, [../sharc/cores/gates.md](../sharc/cores/gates.md)), `[41]` out-port.
- Gate Sidechain already captures `(L + R) / 2` at those two meters (`SC_CAP`, [gate-sidechain.md](gate-sidechain.md)): the mono path's own input (the mono path takes (L + R) / 2 of its input too). Its arm, the jack reader `0x2a94`, is skipped with no cable in input L.
- **A cable-free arm**: `0x2aac` (USB out) with `DM(0,I0)` = 5 (USB 6, the dry input to the computer) is member `[19]` of `0x600000` and occurs nowhere else; it runs with nothing plugged in (USB 5/6 carry digital zero then). The next two `0x2390` calls after it are `[35]` and `[38]`, with no other meter between. **[hypothesis]** that list order is call order inside a composite, as Gate Sidechain's arm already assumes.
- The capture is before the Input gate. With Input Gate On the DI carries the hiss the gate removes from path A. Post-gate would need the gate cores (Gate Sidechain wraps `0x2720` already) and nothing with Input Gate Off; not planned.
- Taken in slot 1 and added in slot 89 of the same block, the DI has no block delay against path A's input. Path A's own latency (blocks' filter and lookahead delays, about 2.2 samples measured for a Distortion block) decides where comb notches fall: f_k = (2k + 1) / (2τ).

## Getting the value to the DSP [verified offline for the path; the M4 side not yet]

- USB Input Trim (`usbInGain0_1`) is the one app parameter whose float reaches DSP code untouched: members [99] and [105], Level gains `0x80`, pid 1 ([usb-monitor.md](usb-monitor.md)). USB monitoring rides its mode on it (trim + 1000 × (mode + 1), codes up to 3 consumed, higher ones passed on to the stock function).
- Plan: the M4 sends the DI gain as its own code on the same parameter, well above the monitor's codes, after each preset load, Output change and trim send; a control wrapper of `0x80` keeps it in a DSP word and passes nothing of it on. The M4 adds the Output Level (dB) to the DI level before sending, so the DI follows Output Level and the processed-to-DI ratio stays as set; Pan does not reach the DI (centred).
- **The bands on `0x80`'s control chain** [verified offline, `src/sharc/usb_monitor.asm`, `src/sharc/auto_gain.asm`, 2026-12-04]: Auto Gain (outermost so far) takes values above 5000 whose round(v / 10000) − 1 is 0 or 1 (5000 ≤ v < 25 000) and hands everything else on; USB monitoring takes values above 500 whose round(v / 1000) − 1 is 0..3 (up to 4500) and hands **everything else to the stock function as a Level in dB**. A DI code above 25 000 reaching the stock function would set the gains [99] and [105] to that many dB. So DI Blend's control wrapper must be the outermost (patched after `tools/patch_autogain.py`) and consume its whole band, passing none of it on.
- **Proposed code** [design]: v = 100 000 + 100 × (DI dB + 300) for a DI level from −300 to +40 dB (DI knob plus Output Level), so 100 000 ≤ v ≤ 134 000; a float there resolves 0.008, i.e. below 0.0001 dB. Off: v = 100 000 (−300 dB, gain 0). The trim is not in the code: the stock function keeps the last trim it got. Whether the app hands such a large float on unclamped is [hypothesis]; Auto Gain's 20 000 arrives [verified on unit].
- **How the M4 sends block knobs** [verified offline, M4 disassembly, 2026-12-04]:
  - Every parameter value the M4 sends to the DSP goes through `0x28da82c0` (thunk `0x28df35e8`, one value) or `0x28da83d8` (thunk `0x28df35f4`, a batch); both end in the link's send `0x28da6d68`. No other sender exists.
  - The batch `0x28dfb24c(dsp, node handle, list, count)` takes 16-byte entries `{sub, index, value}`, looks the handle up in the node's parameter table (node + `0x48` + `0x2c` × index, count at node + `0x3c`), and sends all entries in one message. **An index at or past the node's count fails the whole batch (−3) and sends nothing.**
  - The request dispatcher `0x28dfd15c(dsp, request, with_params)` picks the node by request type: for path p's Output block `[path struct + 0x2a4]` (path structs `0x150` bytes, preset struct `0x6484`; the destination setter `0x28df5760` writes the same struct), then sends the request's list (`+0x2c`, count `+0x24`) with `0x28dfb24c`.
  - Not yet traced: where the list for a knob turn or a preset load is filled (`0x28e09784` fills it for one node kind) and whether it holds every Entry 3 parameter of the model or only those the node knows.
- **Risk for the DI knob** [inference from the above and [../sharc/model-blobs.md](../sharc/model-blobs.md): a model's parameter count must agree in Entry 3, the blob's parameter map and Entry 0]: the Output block's node is the app's member [83] with nested map 58 (3 slots, in blob 1, which cannot change). If the M4 puts all Entry 3 parameters into the batch, a fourth parameter on model 856 makes every batch for the Output block fail, and Pan and Level stop reaching the DSP.
- **Where the knob can sit** [verified offline, 2026-12-04]: map 58 writes `select` from slot 3, so the knob goes to slot 4, after it (a knob in front would be sent as `select`). Entry 0 counts the model (shown, saved, all) = (2, 2, 3) and Entry 3 has `displayParamCount` = `presetParamCount` = 2, so the UI shows and saves the first slots only: a shown slot 4 brings the nameless `select` along as knob 3.
- **Decision on the unit (M2, probe B)**: `tools/patch_diblend.py --probe-knob hidden|shown` adds only the knob (slot 4, a copy of Send's Dry Thru at −120 dB, no DSP code): `hidden` counts (2, 2, 4), the knob neither shown nor saved, which asks only whether the M4 batches every Entry 3 parameter; `shown` counts (4, 4, 4) and sets both meta counts to 4. On each: Output Level still sets the level (measured), Pan still pans, no hang; with `shown` the preset keeps the fourth value (`hx_ctl`). If Level stops working with `hidden`, the knob cannot live on the Output block; then the DI level goes in a preset key of its own in the preset file (`p.preset_key`, as [preset-color.md](preset-color.md) keeps its colour) with a page of its own, sent on the trim code from the M4. If only `shown` fails, the batch takes the shown or saved parameters only: also a key of its own, unless an M4 patch keeps slot 4 out of the batch.
- **Hooks for M3** (if probe B passes): preset load and Output changes reach `0x28dfd15c` with the Output request type; the M4 part reads the DI value there (or after `um_send`, which runs after every path A destination send) and sends the code on USB Input Trim.

## Wrapping primitives other features wrap [verified offline, tools]

- `patch_amp.wrap_primitive` asserts the stock process (and control) address. `0x2390` is wrapped by Gate Sidechain (process), `0x2aac` and `0x80` (control) by USB monitoring. DI Blend needs a chain: wrap whatever the registry entry holds after the earlier features, its `ORIG` taken from the image at patch time. Or one shared input-capture module that Gate Sidechain and DI Blend both use (then Gate Sidechain also loses its cable dependency, option (B) in its note, but changes behaviour of a released feature).
- `0x261a` is wrapped by no feature yet.

## Storage and HX Edit [verified offline, stock HX Edit's Resources]

- The knob: a new parameter on `HelixStomp_AppDSPFlowOutputMain` (model 856, slots 1 Pan, 2 Level −120..20, 3 select) as a copy of Level (`patch_teemah.e3_add_param`), default at the bottom (Off).
- HX Edit's `Helix.sym` lists the model with `[ "pan", "gain", "select" ]`, and `HelixModelDefs.bin` and `HX_ModelCatalog` have entries for it, so `tools/hxedit_patch.py`'s per-model path can add a fourth value. Whether HX Edit's Output inspector shows it is not checked.
- A preset with the knob loaded on stock firmware: the unit drops a whole preset when a block carries more values than it knows (`tools/hxedit_patch.py`'s docstring), so such presets are lost on stock, as other HXtra knobs are ("Back up your presets").

## Room [verified offline, `tools/block3.py`, 2026-12-03]

With 2 NAM slots the features' room is 2528 words; Click 213, FX Gate 291, GR 780, USB monitor 414, Gate Sidechain 324, Auto Gain 144 take 2166, leaving 362. The probe's DSP code (capture and add, `src/sharc/di_blend.asm`: 31 data words, 122 instructions) takes 216, last in `tools/block3.py` FEATURES so every earlier feature keeps its place; the control decode of M3 still has to fit in the remaining 146. With 3 NAM slots (512 words) it does not fit beside the others. Entry 3 grows by one record, Entry 4 and blob 0 not at all.

## Open, for the probe on the unit

- The stereo bus's word layout [verified offline, 2026-12-04]: the reader `0x8d88a` copies the bus's 32 words in order, and the writer `0x8db42` (`0x25e8`) adds 32 words read in order through one pointer I1 from its two input buffers [0, 1] (Output composite member [11]). So the two buffers lie back to back: buffer 0 (L: its `0x225` is the one Pan right turns down) in words 0..15, buffer 1 (R) in 16..31, as the probe assumes. Case 2 below still checks it on the unit.
- That the DI reaches USB 1/2, Main and the phones, and only once, with path B on Main, with a split, and with Output A on Send (USB monitoring): there the DI stays on the Main bus.
- Polarity and latency of common amp, cab and IR chains against the DI.

## Probe (M2) [built and checked in ssim, 2026-12-03; not yet on the unit]

`tools/patch_diblend.py --fixed-db -6` after the other DSP features: the DSP code in Block 3 where `tools/block3.py` places it, `0x2aac` and `0x2390` handing on to what the registry held (USB monitoring's and Gate Sidechain's wrappers), `0x261a` to stock. No knob and no M4 part: the DI plays at −6 dB whatever the Output block is set to. `tests/test_di_blend.py` (ssim with stand-ins) covers the arm on channel 5 only, the capture (L + R) / 2, the add on bus 2 only, once a capture, a stale arm dropped, Off adding nothing, every call handed on and the registers kept.

Cases on the unit, each at −40 and −24 dBFS noise:

1. Empty preset: (1 + g) of the input, flat; a ripple shows a delay between DI and path.
2. Path A muted (Gain −120 dB): the DI alone, −6.02 dB and flat, 1 kHz distortion below −80 dB. Heavy distortion or aliasing means the stereo bus is interleaved, not L 0..15 / R 16..31, and the add must change.
3. Split, A muted hard left, B Gain 0 dB hard right: channel 1 is the DI, channel 2 minus channel 1 the dry path, from one take: lag, level and polarity of the DI.
4. As 3 with a distortion block on B: path B works as usual, the DI unchanged.
5. Output Level −10 dB: the probe's DI does not follow it yet (the M4 part of M3 will).
6. The same image without DI Blend: nothing added (control).
