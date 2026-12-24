"""patch_floor_phones.py - the Phones block and Phones Monitor's HP Block on the Helix Floor (floor_overlay feature phones; the HX
Stomp's HX_PHONES_BLOCK, tools/patch_phones.py): Send/Return > Phones > Phones sends what it gets, at Level, to the headphones, and
passes it on at Dry Thru (each -120..+6 dB, as the stock's Sends). Global Settings > Ins/Outs > Phones Monitor has three more values:
HP Block, the headphones carry the Phones blocks and nothing else; Dry, and with them the guitar jack as it comes in, on both ears;
Input, and with them what path 1's Input block hands to the path (after its gate and its choice of input).

Stock primitives and data only, no DSP code (the Stomp's block has a kernel in Block 3). The outputs mix on buses (0x25e8 adds
two channels to a stereo bus, 0x261a reads and clears one), and the headphones, on DSP 1, read bus 10. The Output blocks of
paths 1 and 2 also write bus 6 with Multi and Digital, and DSP 1 gets DSP 0's bus 6 over the link, but nothing there reads it.
So bus 6 becomes the headphones' bus:
  Blob 0  DSP 1's reader for the headphones and the four writers that Phones Monitor switches (Multi, 1/4", XLR and the Outputs') go
          from bus 10 to 6; the Output blocks' writers of bus 6 name a bus that does not exist, which the primitive skips; a new
          composite: Send 1/2's gains, whose sends go into bus 6 instead of the two jacks'
  Entry 5 the model on that composite. A block on path 1 (DSP 0) comes over the link in the same frame's bus as the Outputs' do
Dry and Input are DSP 0's, where the jack and path 1 are (DSP 1's root graph is full: 2,679 members of the 2,679 there is room for,
DSP 0's has 12 left):
  Blob 0  the ramp behind path 1's Input (composite RAMP, member RAMP_AT of the root) is replaced by a copy that has the two feeds of
          bus 6 as well, each behind a switch of its own; no member of the root moves, and no path into it
  Entry 5 DSP 0's app gets one more integer parameter, slot SLOT, that sets the two switches (floor_block.add_switches)
  M4      the setter of the I/O settings sends Phones Monitor to DSP 1 alone: behind it, floor_phones.s sends it to DSP 0 as well
Differences from the Stomp's: the block is stereo; it is heard with every Phones Monitor value, over what that one carries (on the
Stomp only in HP Block); Dry and Input have the PHONES knob for a level. Preset ID 517 (the Stomp's 381 is the Metronome here).
src/sharc/floor_di_blend.asm leaves bus 6 out of its Outputs' targets for the same reason, with or without this feature.
M4: the list of Phones Monitor's texts has another list right behind it, so it moves behind segment 0 with the new rows.
Checked 2026-12-24: tests/test_floor_phones.py (the image, the bus users in every composite, both apps' parameter maps, value text, limits and
what the setter sends in the emulator); not yet on a unit."""
import os
import struct

import floor_block
import fx_block
import kit_patch_amp as kit
import l6ia
import patch_dist
from patch_floor_mirror import add_code, assemble, jump, offset

NAME, DISPLAY = 'HD2_Phone', 'Phones'           # the Stomp's
FOLDER = (17, 'Phones')                         # Send/Return > Phones
PRESET_ID = 517                                 # fixed for ever: presets store it
DSP_COST = 130                                  # the stock's Send 1/2, the same gains and bus
P = fx_block.param
PARAMS = [P(1, 'Level', 1, 3, -120.0, 6.0, 0.0, [('displayType', 'db')]),
          P(2, 'Dry Thru', 1, 3, -120.0, 6.0, 0.0, [('displayType', 'db')])]
SETTING, HP_BLOCK, DRY, INPUT = 0x9e, 4, 5, 6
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
TEXTS_NEW = (b'HP Block', b'Dry', b'Input')
APP0, DSP0, SLOT = 'HD2_AppDSP0', 0x600000, 64  # DSP 0's app, its root composite, and a slot none of its parameters has
RAMP, RAMP_AT = 0x60000a, 27                    # the mute ramp and its place behind path 1's Input
JACK, GUITAR = 0x2a94, 2                        # the jack reader (channel = control 1)
INPUT_BLOCK = 0x600002                          # HD2_AppDSPFlow1Input's composite: member 0 the jack reader, 3 a switched copy
MEMBERS = 0xa77 - 1                             # the DSP's room for member instances, but for the root's own
FEEDS = ((0, INPUT), (1, DRY))                  # (switch of the new RAMP, Phones Monitor's value)
SEND_AT, SEND_STOCK = 0x2814f8a4, bytes.fromhex('2046c6f789ff041e')     # in the setter 0x2814f448: mov r0, r4; bl 0x281167bc; subs r4, r0, #0
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src', 'm4', 'floor', 'floor_phones.s')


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
    b0, (comp, ramp) = patch_dist.append_composites(b0, [(members, head[1], head[0], (0, 0)), fed_ramp(b0, adder)], kit.FLOOR_DB.BLOB0_MAX)
    return hang_ramp(b0, ramp), comp


def record(b0, comp, member):
    """Where Blob 0 has a composite's member record."""
    return b0[b0[0x10] + 7 * (comp - 0x600000) + 3] + 20 * member


def fed_ramp(b0, adder):
    """RAMP with FEEDS ahead of its last member, for patch_dist.append_composites. Ids of a connection: 2 x the switch."""
    (_, n_buf, n, _, n_list, _, _), ramp = patch_dist._composite(b0, RAMP)
    jack, copy = (b0[r:r + 20] for r in (record(b0, INPUT_BLOCK, 0), record(b0, INPUT_BLOCK, 3)))
    if (n_buf, n, n_list, ramp[-1][1]) != (2, 4, 0, [0, 1]) or b0[b0[0x10] + 7 * (RAMP - 0x600000)] or (jack[6], copy[4], copy[6]) != (JACK, 1, 0):
        raise SystemExit(f'patch_floor_phones.py: {RAMP:#x} or {INPUT_BLOCK:#x} is not the stock one')
    (on_input, _), (on_dry, _) = FEEDS
    feeds = [(adder, [0, 1], [], [(1, FREE_BUS)], [2 * on_input, 0]),
             (jack, [], [2], [(1, GUITAR)], [2 * on_dry, 0]),
             (copy, [2], [3], [], [2 * on_dry, 0]),
             (adder, [2, 3], [], [(1, FREE_BUS)], [2 * on_dry, 0])]
    return ramp[:-1] + feeds + ramp[-1:], 4, len(FEEDS), (0, 0)


def hang_ramp(b0, ramp):
    """Blob 0 with composite ramp in RAMP's place behind path 1's Input, and the root's sums in its table entry raised by what it has
    more (the Unbound base leaves them higher than its root adds up to)."""
    r, was, now = record(b0, DSP0, RAMP_AT), patch_dist.sub_record(b0, RAMP), patch_dist.sub_record(b0, ramp)
    root = b0[0xb]
    if b0[r + 6] != RAMP or b0[r + 13:r + 19] != was or b0[root + 6] != DSP0:
        raise SystemExit('patch_floor_phones.py: the root of DSP 0 is not the stock one')
    b0[r + 6], b0[r + 13:r + 19] = ramp, now
    b0[root + 13:root + 19] = [n + b - a for n, a, b in zip(b0[root + 13:root + 19], was, now)]
    if b0[root + 17] > MEMBERS:
        raise SystemExit(f'patch_floor_phones.py: DSP 0 has no room for {b0[root + 17]} members')
    return b0


WRITERS = [(0, 1, 1), (0, 2, 1), (1, 4, 1), (1, 5, 1)]      # (parameter, member, control)


def patch(l6ia_bytes, log=print):
    db = kit.FLOOR_DB
    b0, comp = patch_blob0(floor_block.blob0(kit.get_entry_swapped(l6ia_bytes, db.DB)))
    out, _ = floor_block.add_block(l6ia_bytes, NAME, DISPLAY, FOLDER, PRESET_ID, DSP_COST, PARAMS, WRITERS, comp, b0, log, app0(l6ia_bytes))
    e0, e4 = kit.get_entry_swapped(out, 0), kit.get_entry_swapped(out, db.META)
    at, ptr = offset(e0, TEXTS, ROW * HP_BLOCK), offset(e0, TEXTS_PTR, 4)
    texts = e0[at:at + ROW * HP_BLOCK]
    if texts != b''.join(t.ljust(ROW, b'\0') for t in TEXTS_STOCK) or struct.unpack_from('<I', e0, ptr)[0] != TEXTS:
        raise SystemExit(f'patch_floor_phones.py: the list at {TEXTS:#x} is not stock')
    e0, va = add_code(e0, texts + b''.join(t.ljust(ROW, b'\0') for t in TEXTS_NEW))
    ptr = offset(e0, TEXTS_PTR, 4)
    e0 = e0[:ptr] + struct.pack('<I', va) + e0[ptr + 4:]
    log(f'[+] Helix Floor: Phones Monitor (Global Setting {SETTING:#x}) has HP Block, Dry and Input, values {HP_BLOCK}..{INPUT}; its texts at {va:#x}')
    e0 = send_to_both(e0)
    return l6ia.rebuild_archive(out, {0: e0, db.META: setting(e4)})[0]


def app0(l6ia_bytes):
    """{index: DSP 0's app blob, with Phones Monitor}, for Entry 5."""
    db = kit.FLOOR_DB
    k = kit.find_model(kit.parse_entry3_full(kit.get_entry_swapped(l6ia_bytes, db.META)), APP0)['blob_index']
    e5 = kit.get_entry_swapped(l6ia_bytes, db.DB)
    b = list(kit.entry4_blob.blob(struct.unpack('<%dI' % (len(e5) // 4), e5), k))
    return {k: floor_block.add_switches(b, SLOT, 1, [((RAMP_AT + 1,), c, v) for c, v in FEEDS])}


def send_to_both(e0):
    """Entry 0 whose setter sends Phones Monitor to DSP 0 too."""
    at = offset(e0, SEND_AT, 8)
    if e0[at:at + 8] != SEND_STOCK:
        raise SystemExit(f'patch_floor_phones.py: the setter at {SEND_AT:#x} is not stock')
    code, _ = assemble(SRC, f'.equ PHONES_MONITOR, {SETTING:#x}\n.equ PHONES_SLOT, {SLOT}\n.equ SEND_BACK, {SEND_AT + 8 | 1:#x}\n')
    e0, va = add_code(e0, code)
    at = offset(e0, SEND_AT, 8)
    return e0[:at] + jump(va) + e0[at + 8:]


def setting(e4):
    return floor_block.setting_max(e4, APP, SETTING_NAME, HP_BLOCK - 1, INPUT)
