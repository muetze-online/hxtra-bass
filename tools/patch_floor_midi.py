"""patch_floor_midi.py - the MIDI block on the Helix Floor (floor_overlay feature midi_block; the HX Stomp's HX_MIDI_BLOCK,
tools/patch_midi.py and tools/features/midi_block.py): Modulation > MIDI > MIDI passes the sound unchanged and sends a MIDI message
when it turns on or off and when a preset loads with it, out of the ports the Command Center uses. Knobs as on the Stomp: Chan
(All or 1..16), Type (CC, PC), Num, On and Off.

No DSP code (the Stomp's block has a pass-through kernel in Block 3): the model sits on the composite of a stock stereo block, Volume
Pan Gain, two gains in place, whose parameters are not set, so they stay at 0 dB. The knobs' controls 5..9 are ones the gain
primitive (0x80) returns from at once; only the M4 reads them. So the block is stereo, on the Stomp mono. Preset ID 518 (the
Stomp's 380 is Unbound's NAM block here).
M4: src/m4/floor/floor_midi.s behind segment 0, entered by jumps over the starts of three firmware functions (JUMPS).
Checked 2026-12-23: tests/test_floor_midi.py (the image; the module in the emulator with stubs for the firmware). On a unit 2026-12-30:
placed from the model browser it sends nothing, then one message each time it turns."""
import os
import struct

import floor_block
import fx_block
import kit_patch_amp as kit
import l6ia
from patch_floor_mirror import add_code, assemble, jump, offset

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_midi.s')
NAME, DISPLAY = 'HD2_Midi', 'MIDI'              # the Stomp's
FOLDER = (5, 'MIDI')                            # Modulation > MIDI
PRESET_ID = 518                                 # fixed for ever: presets store it
DSP_COST = 51                                   # the stock's Volume Pan Gain, the same composite
P = fx_block.param
# as tools/patch_midi.py's PARAMS
PARAMS = [P(1, 'Chan', 5, 2, 0, 16, 1, [('displayType', 'list'), ('0', 'All')] + [(str(c), str(c)) for c in range(1, 17)]),
          P(2, 'Type', 6, 2, 0, 1, 0, [('displayType', 'list'), ('0', 'CC'), ('1', 'PC')]),
          P(3, 'Num', 7, 2, 0, 127, 0),
          P(4, 'On', 8, 2, 0, 127, 127),
          P(5, 'Off', 9, 2, 0, 127, 0)]
WRITERS = [(k, 1, 5 + k) for k in range(len(PARAMS))]       # (parameter, member, control)
# Device block: Helix Floor 3.80.0
COMPOSITE, GAIN = 0x600034, 0x80                # HD2_VolPanGainStereo's: in, a gain per channel, out
JUMPS = (                                       # a firmware function's start, its first bytes, our entry
    (0x2808b6c0, '2de9f043284b85b0', 'fm_tick', "the switches' scan, first in the key task's 10 ms loop"),
    (0x28105aa0, '70b504461c4850f0', 'fm_group', "the presets' event post"),
    (0x281059a0, '38b50e4d04462846', 'fm_booted', "the event callbacks' setter"),
)
STOCK = (                                       # what the module calls or reads, by its first bytes
    (0x28105aa8, '9bfe', "the event post's lock call"),
    (0x2808b768, 'd85a1728', "the scan's state"),
    (0x281059dc, '3c701f28', "the callbacks' lock"),
    (0x28105b18, '3c701f28', "the event post's lock"),
    (0x28114a1c, '32f050bd', "the DSP model's context"),
    (0x28148ccc, 'f0b5064697b00846', "a position's block"),
    (0x2813a7ec, 'f0b583b004460f46', "a block's bypass"),
    (0x2814a834, '2de9f04385b00546', "a block's parameter"),
    (0x28111190, '03680bb1fff7a4bd', 'a message to a MIDI port'),
    (0x280928bc, '0048704798031828', 'the Command Center'),
)


def check_composite(e5):
    b0 = floor_block.blob0(e5)
    head = b0[0x10] + 7 * (COMPOSITE - 0x600000)
    n, r = b0[head + 2], b0[head + 3]
    prims = [b0[r + 20 * k + 6] for k in range(n)]
    if n != 4 or prims[1:3] != [GAIN, GAIN]:
        raise SystemExit(f'patch_floor_midi.py: composite {COMPOSITE:#x} is not the stock Volume Pan Gain: {[hex(p) for p in prims]}')


def patch(l6ia_bytes, log=print):
    db = kit.FLOOR_DB
    check_composite(kit.get_entry_swapped(l6ia_bytes, db.DB))
    out, _ = floor_block.add_block(l6ia_bytes, NAME, DISPLAY, FOLDER, PRESET_ID, DSP_COST, PARAMS, WRITERS, COMPOSITE, log=log)
    e0 = kit.get_entry_swapped(out, 0)
    for va, want, *_, what in JUMPS + STOCK:
        at = offset(e0, va, len(want) // 2)
        if e0[at:at + len(want) // 2].hex() != want:
            raise SystemExit(f'patch_floor_midi.py: {va:#x} ({what}) is not stock: {e0[at:at + len(want) // 2].hex()}')
    code, sym = assemble(SRC, f'.equ MIDI_PID, {PRESET_ID}\n')
    e0, va = add_code(e0, code)
    e0 = bytearray(e0)
    for site, _, name, _ in JUMPS:
        at = offset(e0, site, 8)
        e0[at:at + 8] = jump(va + sym[name])
    log(f'[+] Helix Floor: MIDI block, {len(code)} B of M4 code at {va:#x}')
    return l6ia.rebuild_archive(out, {0: bytes(e0)})[0]
