"""Drift guard: Floor code that is meant to be the Stomp's code, compared against the Stomp's current source (S1 of
Firmware/Floor/Konzept Floor als drittes Gerät.md). The Stomp files change only on `bass`; `emu` merges them. When a
merge changes a shared block or a line the Floor patches by pattern, a test here goes red and says which one.

Covered (offline, no image):
- Breathing Line: the arithmetic, colour and tempo blocks and their tables in floor_breathing_line.s equal the Stomp's breathing_line.s line by line.
- fx_gate: the Floor's DSP source (patch_floor_gate.dsp_asm) differs from the Stomp's (patch_gate.dsp_asm) in exactly the
  three lines it rewrites (ORIG, ORIG_CTRL_2618, the reader's RTS), and each pattern matches once in the Stomp's source.
- click: the Floor assembles the Stomp's metronome.asm itself (same file), by its one placeholder.
- tap_color / bpm: the Floor's colour tables are the Stomp module's objects, not copies.
Not covered: M4 optics (Floor-specific by design), dist_mix (pinned by the Stomp MD5s in test_dist/test_firmware, one
patch_dist for both devices), the MIDI block (its M4 code is run on both units with the same cases: midi_cases.py), image-level behaviour (the test_floor_* image tests)."""
import difflib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
import patch_click  # noqa: E402
import patch_floor_breathing_line as bl  # noqa: E402
import patch_floor_bpm as fb  # noqa: E402
import patch_floor_click as fc  # noqa: E402
import patch_floor_gate as fg  # noqa: E402
import patch_floor_tap_color as ftc  # noqa: E402
import patch_gate  # noqa: E402
from features import tap_color as stomp  # noqa: E402


def test_breathing_line_blocks_are_the_stomps():
    floor, stock = bl.blocks(bl.SRC), bl.blocks(bl.STOMP_SRC)
    for label in bl.SHARED:
        assert floor[label] == stock[label], f'{label}: Floor block differs from the Stomp\'s ({bl.STOMP_SRC})'


def test_breathing_line_block_boundary_ends_at_alignment():
    """The block end is the next blank line or .balign/.align: a block that runs on means the Stomp's file lost its
    boundary (bl_sine is followed by buffers with no blank line)."""
    for label, lines in bl.blocks(bl.STOMP_SRC).items():
        assert 2 <= len(lines) < 80, label
        assert not any(ln.startswith(('.balign', '.align')) for ln in lines), label


def test_fx_gate_patterns_match_once_in_the_stomp_source():
    src = patch_gate.dsp_asm(0x1000, 0x2000)
    for pat in (fg.ORIG_LINE, fg.CTRL_LINE):
        assert len(re.findall(pat, src)) == 1, pat
    assert src.count(fg.RET) == 1


def test_fx_gate_floor_source_differs_only_in_its_three_lines():
    stock = patch_gate.dsp_asm(0x1000, 0x2000).split('\n')
    floor = fg.dsp_asm(0x1000, 0x2000).split('\n')
    changed = [ln for ln in difflib.unified_diff(stock, floor, lineterm='', n=0)
               if ln[:1] in '+-' and not ln.startswith(('+++', '---'))]
    removed = [ln for ln in changed if ln[0] == '-']
    assert len(removed) == 3, changed
    assert any('ORIG,' in ln for ln in removed) and any('ORIG_CTRL_2618' in ln for ln in removed)
    assert any('RTS;' in ln for ln in removed), changed
    assert len(changed) == 6, changed


def test_click_uses_the_stomps_dsp_source():
    assert fc.patch_click is patch_click
    text = open(patch_click.ASM).read()
    assert text.count('KIT_PM_BASE') == 1, 'the placeholder the Floor replaces (patch_floor_click.py)'


def test_colour_tables_are_the_stomps_objects():
    assert ftc.stomp is stomp and fb.stomp is stomp
    assert len(stomp.LEDS) == 10 and len(stomp.TEXTS) == 10 and stomp.LEDS[0] == ftc.RED_VALUE
