# NAM Title

In every build with NAM A2 Lite, no setting. `tools/features/nam_title.py`, `tests/test_nam_title.py`.

**The Amp blocks' symbol and color.** The style of a block comes from its model's `category` in Entry 3 (key 0x35), which 0x28dff824 turns into a number: `distortion` 4, `amp` 16. `add-fx-model` copies the record of a stock distortion, so the NAM block had the orange distortion symbol although the browser lists it under Amp and the signal flow shows it red. The feature writes `amp` there, one string index. The footswitch LED's color (0x28db7e1c) goes by the same number and turns from orange to red. The block itself stays an effect: its kind is in Entry 0's lists. `hxedit_patch.py probe` took the kind of a block from this category and now goes by the stock category of the preset ID.

**The Model knob.** `tools/patch_amp.py ir-title --knob` shows the capture's name in the block's title and draws the title again when the Model knob turns. For that it jumps to the stock redraw of an IR block (0x28dbf7e6), which loads title style 19, the IR's, as a constant. A title style holds the symbol and its colors (44 bytes each, loaded by 0x28d9e01c). The page's own drawing takes the style from the block's preset ID (0x28e0f0ec, 0x28e0f174), so the two disagree for a NAM block.

The feature sends that one jump to a stub that asks 0x28e0f174 for the style of the preset ID at block + 1 and goes on after the constant (0x28dbf7ea). The IR block's own redraw is not touched. An image without NAM A2 Lite is left alone.

HX Stomp XL: the same Entry 3 change; the same code at other addresses, read from its Entry 0 and compared with the HX Stomp's; not run on a unit.

On an HX Stomp (RAM start, 2026-12-25): without the feature the symbol changes to the IR's on the page with the Model knob. With it the title has the red amp symbol, and the knobs' bars are red, on all three pages looked at, through a turn to an empty slot and back. The IR block keeps its symbol while IR Select turns (seen before the category changed, which touches the NAM model alone). The footswitch LED's color was not looked at.
