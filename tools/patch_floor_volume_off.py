"""patch_floor_volume_off.py - Off for the VOLUME knob on the Helix Floor (floor_overlay feature volume_off; the HX Stomp's
HX_VOLUME_OFF, tools/features/volume_off.py): Global Settings > Ins/Outs > Volume Knob Controls has one more value, Off, after
Digital. The knob then moves none of the outputs: 1/4", XLR and Digital stay at 0 dB.

No code on either processor. The setting is the stock's own (0x9c, masterVolSelect, 1 Multi, 2 1/4" + XLR, 3 1/4", 4 XLR,
5 Digital), sent to the output DSP as it is; the DSP's parameter map (HD2_AppDSP1's blob) turns the knob on for an output by comparing the
value with those five, so with any other value every output takes the branch the outputs the setting does not name have: 0 dB. The
value's range is its record's in Entry 4, its text the next row of the stock's list, which is empty and which nothing else reads.
The headphones have a level of their own (the PHONES knob); with Headphone Follows Master the VOLUME knob still moves them.
Checked 2026-12-23: tests/test_floor_volume_off.py (the parameter map evaluated for every value, the value text and the limits in the
emulator). On a unit 2026-12-27: Off and HP Block stay over a
cold start, and VOLUME does nothing with Off. What a stock firmware does with a saved 6 after going back is not known: set the knob to another value first."""
import kit_patch_amp as kit
import l6ia
from floor_block import setting_max
from patch_floor_mirror import offset

SETTING, OFF = 0x9c, 6
# Device block: Helix Floor 3.80.0
APP, NAME = 'HD2_AppDSP1', 'masterVolSelect'
TEXTS, ROW = 0x2809a020, 0x14                   # the value texts, indexed by the value (rows 0 and 1 Multi)
TEXTS_STOCK = (b'Multi', b'Multi', b'1/4" + XLR', b'1/4"', b'XLR', b'Digital', b'')


def patch(l6ia_bytes, log=print):
    e0, e4 = bytearray(kit.get_entry_swapped(l6ia_bytes, 0)), kit.get_entry_swapped(l6ia_bytes, kit.FLOOR_DB.META)
    at = offset(e0, TEXTS, ROW * len(TEXTS_STOCK))
    if bytes(e0[at:at + ROW * len(TEXTS_STOCK)]) != b''.join(t.ljust(ROW, b'\0') for t in TEXTS_STOCK):
        raise SystemExit(f'patch_floor_volume_off.py: the list at {TEXTS:#x} is not stock')
    e0[at + ROW * OFF:at + ROW * OFF + 3] = b'Off'
    log(f'[+] Helix Floor: Volume Knob Controls (Global Setting {SETTING:#x}) has Off, value {OFF}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0), kit.FLOOR_DB.META: setting_max(e4, APP, NAME, OFF - 1, OFF)})[0]
