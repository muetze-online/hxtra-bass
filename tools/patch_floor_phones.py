"""patch_floor_phones.py - the Phones block and Phones Monitor's HP Block on the Helix Floor (floor_overlay feature phones; the HX
Stomp's HX_PHONES_BLOCK, tools/patch_phones.py): Send/Return > Phones > Phones sends what it gets, at Level, to the headphones, and
passes it on at Dry Thru (each -120..+6 dB, as the stock's Sends). Global Settings > Ins/Outs > Phones Monitor has one more value,
HP Block: the headphones carry the Phones blocks and nothing else.

Stock primitives and data only, no DSP code (the Stomp's block has a kernel in Block 3). The outputs mix on buses (0x25e8 adds
two channels to a stereo bus, 0x261a reads and clears one), and the headphones, on DSP 1, read bus 10. The Output blocks of
paths 1 and 2 also write bus 6 with Multi and Digital, and DSP 1 gets DSP 0's bus 6 over the link, but nothing there reads it.
So bus 6 becomes the headphones' bus:
  Blob 0  DSP 1's reader for the headphones and the four writers that Phones Monitor switches (Multi, 1/4", XLR and the Outputs') go
          from bus 10 to 6; the Output blocks' writers of bus 6 name a bus that does not exist, which the primitive skips; a new
          composite: Send 1/2's gains, whose sends go into bus 6 instead of the two jacks'
  Entry 5 the model on that composite. A block on path 1 (DSP 0) comes over the link in the same frame's bus as the Outputs' do
Differences from the Stomp's: the block is stereo; it is heard with every Phones Monitor value, over what that one carries (on the
Stomp only in HP Block); Dry and Input are not in it yet (they need a level of their own). Preset ID 517 (the Stomp's 381 is
the Metronome here).
src/sharc/floor_di_blend.asm leaves bus 6 out of its Outputs' targets for the same reason, with or without this feature.
M4: the list of Phones Monitor's texts has another list right behind it, so it moves behind segment 0 with the new row.
Checked 2026-12-23: tests/test_floor_phones.py (the image, the bus users in every composite, the parameter map, value text and limits in the
emulator); not yet on a unit."""
import struct

import floor_block
import fx_block
import kit_patch_amp as kit
import l6ia
import patch_dist
from patch_floor_mirror import add_code, offset

NAME, DISPLAY = 'HD2_Phone', 'Phones'           # the Stomp's
FOLDER = (17, 'Phones')                         # Send/Return > Phones
PRESET_ID = 517                                 # fixed for ever: presets store it
DSP_COST = 130                                  # the stock's Send 1/2, the same gains and bus
P = fx_block.param
PARAMS = [P(1, 'Level', 1, 3, -120.0, 6.0, 0.0, [('displayType', 'db')]),
          P(2, 'Dry Thru', 1, 3, -120.0, 6.0, 0.0, [('displayType', 'db')])]
SETTING, HP_BLOCK = 0x9e, 4
# Device block: Helix Floor 3.80.0
APP, SETTING_NAME = 'HD2_AppDSP1', 'phonesSelect'
BUS_ADD, BUS_READ, GAIN = 0x25e8, 0x261a, 0x80  # (bus = control 1): add two channels, read and clear, a gain in dB (control 1)
PHONES_BUS, FREE_BUS, NO_BUS = 10, 6, 0xff      # there are 16 buses; both primitives return at once for a higher number
DSP1 = 0x600001                                 # its root composite
MOVED = ((138, BUS_ADD), (160, BUS_ADD), (177, BUS_ADD), (192, BUS_ADD), (197, BUS_READ))    # its members on PHONES_BUS
OUTPUTS = ((0x60000b, 7), (0x600013, 7))        # the Output blocks' writers of FREE_BUS
SEND = 0x600038                                 # HD2_SendStereo1_2's composite
TEXTS, TEXTS_PTR, ROW = 0x280999f4, 0x28095260, 0x14
TEXTS_STOCK = (b'Multi', b'Multi', b'1/4"', b'XLR')


def bus_word(b0, comp, member, prim):
    """Where Blob 0 has the bus number of a member that has nothing else set at its start."""
    head = b0[0x10] + 7 * (comp - 0x600000)
    r = b0[head + 3] + 20 * member
    at = b0[r + 12]
    if b0[r + 6] != prim or b0[r + 11] != 1 or b0[at] != 1:
        raise SystemExit(f'patch_floor_phones.py: member {member} of {comp:#x} is not the stock {prim:#x} with a bus')
    return at + 1


def patch_blob0(b0):
    """(Blob 0 with the headphones on FREE_BUS and the block's composite, that composite's id)"""
    b0 = list(b0)
    for comp, member, prim, was, to in [(DSP1, m, prim, PHONES_BUS, FREE_BUS) for m, prim in MOVED] + \
            [(c, m, BUS_ADD, FREE_BUS, NO_BUS) for c, m in OUTPUTS]:
        at = bus_word(b0, comp, member, prim)
        if b0[at] != was:
            raise SystemExit(f'patch_floor_phones.py: member {member} of {comp:#x} is on bus {b0[at]}, not {was}')
        b0[at] = to
    head, send = patch_dist._composite(b0, SEND)
    adder = patch_dist._composite(b0, OUTPUTS[0][0])[1][OUTPUTS[0][1]][0]
    port_in, gain, port_out = send[0], send[1], send[7]
    assert port_in[2] == [0, 1] and gain[0][6] == GAIN and port_out[1] == [2, 3], 'Send 1/2 is not the stock one'
    zero = [(1, 0), (2, 0)]
    members = [port_in,
               (gain[0], [0], [2], zero, None), (gain[0], [1], [3], zero, None),    # 1, 2: Level, left and right
               (adder, [2, 3], [], [(1, FREE_BUS)], None),                          # 3: to the headphones (two buffers in a row)
               (gain[0], [0], [0], zero, None), (gain[0], [1], [1], zero, None),    # 4, 5: Dry Thru
               (port_out[0], [0, 1], [], [], None)]
    b0, (comp,) = patch_dist.append_composites(b0, [(members, head[1], head[0], (0, 0))], kit.FLOOR_DB.BLOB0_MAX)
    return b0, comp


WRITERS = [(0, 1, 1), (0, 2, 1), (1, 4, 1), (1, 5, 1)]      # (parameter, member, control)


def patch(l6ia_bytes, log=print):
    db = kit.FLOOR_DB
    b0, comp = patch_blob0(floor_block.blob0(kit.get_entry_swapped(l6ia_bytes, db.DB)))
    out, _ = floor_block.add_block(l6ia_bytes, NAME, DISPLAY, FOLDER, PRESET_ID, DSP_COST, PARAMS, WRITERS, comp, b0, log)
    e0, e4 = kit.get_entry_swapped(out, 0), kit.get_entry_swapped(out, db.META)
    at, ptr = offset(e0, TEXTS, ROW * HP_BLOCK), offset(e0, TEXTS_PTR, 4)
    texts = e0[at:at + ROW * HP_BLOCK]
    if texts != b''.join(t.ljust(ROW, b'\0') for t in TEXTS_STOCK) or struct.unpack_from('<I', e0, ptr)[0] != TEXTS:
        raise SystemExit(f'patch_floor_phones.py: the list at {TEXTS:#x} is not stock')
    e0, va = add_code(e0, texts + b'HP Block'.ljust(ROW, b'\0'))
    ptr = offset(e0, TEXTS_PTR, 4)
    e0 = e0[:ptr] + struct.pack('<I', va) + e0[ptr + 4:]
    log(f'[+] Helix Floor: Phones Monitor (Global Setting {SETTING:#x}) has HP Block, value {HP_BLOCK}; its texts at {va:#x}')
    return l6ia.rebuild_archive(out, {0: e0, db.META: setting(e4)})[0]


def setting(e4):
    return floor_block.setting_max(e4, APP, SETTING_NAME, HP_BLOCK - 1, HP_BLOCK)
