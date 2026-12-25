# NAM Title

In every build with NAM A2 Lite, no setting. `tools/features/nam_title.py`, `tests/test_nam_title.py`.

`tools/patch_amp.py ir-title --knob` shows the capture's name in the block's title and draws the title again when the Model knob turns. For that it jumps to the stock redraw of an IR block (0x28dbf7e6), which loads title style 19, the IR's, as a constant. A title style holds the symbol and its colors (44 bytes each, loaded by 0x28d9e01c). The page's own drawing takes the style from the block's preset ID (0x28e0f0ec, 0x28e0f174), so the two disagree for a NAM block.

The feature sends that one jump to a stub that asks 0x28e0f174 for the style of the preset ID at block + 1 and goes on after the constant (0x28dbf7ea). The IR block's own redraw is not touched. An image without NAM A2 Lite is left alone.

HX Stomp XL: the same code at other addresses, read from its Entry 0 and compared with the HX Stomp's; not run on a unit.

On an HX Stomp (RAM start, 2026-12-25): without the feature the symbol changes to the IR's on the page with the Model knob; with it the symbol stays the same on every page, through a turn to an empty slot and back. The IR block keeps its symbol while IR Select turns.
