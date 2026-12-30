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
          from bus 10 to 6; the Output blocks' writers of bus 6 become a copy into a buffer nothing reads, which needs no memory;
          a new composite: Send 1/2's gains, whose sends go into bus 6 instead of the two jacks'
  Entry 5 the model on that composite. A block on path 1 (DSP 0) comes over the link in the same frame's bus as the Outputs' do
Dry and Input are DSP 0's, where the jack and path 1 are (DSP 1's root graph is full: 2,679 members of the 2,679 there is room for,
DSP 0's has 12 left):
  Blob 0  Input: the ramp behind path 1's Input (composite RAMP, member RAMP_AT of the root) is replaced by a copy that feeds bus 6 as
          well. Dry: the guitar the root reads for DSP 1 anyway (JACK_AT) stays in a buffer nothing else touches to the root's end,
          where two new members copy it beside itself and add the two to bus 6, for the next block's link: one block (16 samples) late.
          Each feed is behind a switch of its own; no member of the root moves, and no path into it
          (The DSP takes the first buffer of a member's list and counts on from there: a list has to be buffers in a row. Until 2026-12-25
          the guitar went into the ramp as a third input, [4, 5, 14], which is 4, 5, 6 to the DSP: Dry was silent on the unit)
  Entry 5 DSP 0's app gets one more integer parameter, slot SLOT, that sets the two switches (floor_block.add_int)
  M4      the setter of the I/O settings sends Phones Monitor to DSP 1 alone: behind it, floor_phones.s sends it to DSP 0 as well;
          the signal flow takes the picture of a Send/Return block from a table by the model's kind, Send, Return or FX Loop, and read
          the Phones block's out of the text in front of it (no picture): any kind before Send now is a Send (ICONS, in place)
Differences from the Stomp's: the block is stereo; it is heard with every Phones Monitor value, over what that one carries (on the
Stomp only in HP Block); Dry and Input have the PHONES knob for a level. Preset ID 605 (the Stomp's 381 is the Metronome here).
It was 517 in development builds until 2026-12-30, which HX Unbound's NAM A2 Full uses on the Floor; 605 no stock model has, on either unit.
src/sharc/floor_di_blend.asm leaves bus 6 out of its Outputs' targets for the same reason, with or without this feature.
Memory: the stock's root graphs take their heaps to the word (DSP 0's 20,155 words of DM), and a DSP whose root wants more does not
start: the unit stops at its splash screen with an error code of the DSP's, ":-33" (2026-12-24, an image with 20,160: a jack reader of
its own in the ramp). So the feeds' two words come out of the Output blocks' writers; room() checks every heap.
M4: the list of Phones Monitor's texts has another list right behind it, so it moves behind segment 0 with the new rows.
Checked 2026-12-24: tests/test_floor_phones.py (the image, the bus users in every composite, every list of buffers in a
row, both apps' parameter maps, value text, limits, the pictures, what the setter sends in the emulator); On a unit 2026-12-25 (beside NAM): HP Block, Dry and Input as
meant; 2026-12-27 (stock base): all six values of Phones Monitor, and the block's values saved in a preset."""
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
PRESET_ID = 605                                 # fixed for ever: presets store it
DSP_COST = 130                                  # the stock's Send 1/2, the same gains and bus
P = fx_block.param
PARAMS = [P(1, 'Level', 1, 3, -120.0, 6.0, 0.0, [('displayType', 'db')]),
          P(2, 'Dry Thru', 1, 3, -120.0, 6.0, 0.0, [('displayType', 'db')])]
SETTING, HP_BLOCK, DRY, INPUT = 0x9e, 4, 5, 6
# Device block: Helix Floor 3.80.0
APP, SETTING_NAME = 'HD2_AppDSP1', 'phonesSelect'
BUS_ADD, BUS_READ, GAIN = 0x25e8, 0x261a, 0x80  # (bus = control 1): add two channels, read and clear, a gain in dB (control 1)
PHONES_BUS, FREE_BUS = 10, 6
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
JACK_AT = 140                                   # DSP 0's root: the guitar jack, with no cable in it 141 a copy of silence, 142 to DSP 1
KEPT, BESIDE = 14, 13                           # buffers of DSP 0's root that only its members 28..139 use, in a row
INPUT_BLOCK = 0x600002                          # HD2_AppDSPFlow1Input's composite: member 3 a switched copy
MAX = 20155, 8932, 12251136, 157, 2678, 137     # what the heaps hold, as a root's sums (record words 13..18): the larger of the stock's two
ROOT_SWITCHES = 39                              # DSP 0's root has switches 0..38: Dry's is the next
FEEDS = (((RAMP_AT + 1,), 0, INPUT), ((0,), ROOT_SWITCHES, DRY))    # (path of the composite, its switch, Phones Monitor's value)
SEND_AT, SEND_STOCK = 0x2814f8a4, bytes.fromhex('2046c6f789ff041e')     # in the setter 0x2814f448: mov r0, r4; bl 0x281167bc; subs r4, r0, #0
# The signal flow (0x280d38a0) reads a Send/Return block's kind in three places: {address: (stock, new)}. In front, the call for the
# kind's texts, which nothing reads, makes room for r0 = the kind - 0x14 (a Send's), at least 0; behind, that is the table's row
# (r3 or r2) instead of the kind - 0x14
KIND = (bytes.fromhex('09a9 9df81b00'), bytes.fromhex('9df81b00 1438 80f30200'))   # add r1, sp, #0x24; ldrb r0, [sp, #0x1b]; bl -> ldrb; subs r0, #0x14; usat r0, #2, r0
ICONS = {0x280d3d3e: (KIND[0] + bytes.fromhex('24f084fa'), KIND[1]), 0x280d3d52: (bytes.fromhex('9df81b30 796e 143b'), bytes.fromhex('0346 796e aff30080')),
         0x280d3f12: (KIND[0] + bytes.fromhex('24f09af9'), KIND[1]), 0x280d3f28: (bytes.fromhex('9df81b30 143b'), bytes.fromhex('0346 aff30080')),
         0x280d4008: (KIND[0] + bytes.fromhex('24f01ff9'), KIND[1]),
         0x280d4014: (bytes.fromhex('9df81b20 002b a2f11402'), bytes.fromhex('0246 00bf 002b aff30080'))}      # the same with r2
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src', 'm4', 'floor', 'floor_phones.s')


def bus_word(b0, comp, member, prim, bus):
    """Where Blob 0 has the bus number, bus, of a member that has nothing else set at its start."""
    head = b0[0x10] + 7 * (comp - 0x600000)
    r = b0[head + 3] + 20 * member
    at = b0[r + 12]
    if b0[r + 6] != prim or b0[r + 11] != 1 or b0[at] != 1:
        raise SystemExit(f'patch_floor_phones.py: member {member} of {comp:#x} is not the stock {prim:#x} with a bus')
    if b0[at + 1] != bus:
        raise SystemExit(f'patch_floor_phones.py: member {member} of {comp:#x} is on bus {b0[at + 1]}, not {bus}')
    return at + 1


def patch_blob0(b0):
    """(Blob 0 with the headphones on FREE_BUS and the block's composite, that composite's id)"""
    b0 = list(b0)
    for member, prim in MOVED:
        b0[bus_word(b0, DSP1, member, prim, PHONES_BUS)] = FREE_BUS
    adder = patch_dist._composite(b0, OUTPUTS[0][0])[1][OUTPUTS[0][1]][0]
    for comp, member in OUTPUTS:
        b0 = drop_writer(b0, comp, member)
    head, send = patch_dist._composite(b0, SEND)
    port_in, gain, port_out = send[0], send[1], send[7]
    assert port_in[2] == [0, 1] and gain[0][6] == GAIN and port_out[1] == [2, 3], 'Send 1/2 is not the stock one'
    zero = [(1, 0), (2, 0)]
    members = [port_in,
               (gain[0], [0], [2], zero, None), (gain[0], [1], [3], zero, None),    # 1, 2: Level, left and right
               (adder, [2, 3], [], [(1, FREE_BUS)], None),                          # 3: to the headphones (two buffers in a row)
               (gain[0], [0], [0], zero, None), (gain[0], [1], [1], zero, None),    # 4, 5: Dry Thru
               (port_out[0], [0, 1], [], [], None)]
    b0, (comp, ramp) = patch_dist.append_composites(b0, [(members, head[1], head[0], (0, 0)), fed_ramp(b0, adder)], kit.FLOOR_DB.BLOB0_MAX)
    b0 = feed_dry(hang_ramp(b0, ramp), adder)
    if room(b0):
        raise SystemExit(f'patch_floor_phones.py: a root graph wants more memory than its DSP has: {room(b0)}')
    return b0, comp


def record(b0, comp, member):
    """Where Blob 0 has a composite's member record."""
    return b0[b0[0x10] + 7 * (comp - 0x600000) + 3] + 20 * member


def words(b0, r, count):
    """The list a member record's words count, count + 1 name."""
    return b0[b0[r + count + 1]:][:b0[r + count]]


def drop_writer(b0, comp, member):
    """Blob 0 with an Output block's writer of FREE_BUS a copy, behind the same switch, into a buffer of its own that nothing reads, and its
    word of memory out of the block's record in both roots and out of their sums."""
    bus_word(b0, comp, member, BUS_ADD, FREE_BUS)
    head, r = b0[0x10] + 7 * (comp - DSP0), record(b0, comp, member)
    if b0[r + 13:r + 19] != [1, 0, 0, 0, 0, 0] or words(b0, r, 7) != [0, 1] or b0[r + 9]:
        raise SystemExit(f'patch_floor_phones.py: member {member} of {comp:#x} is not the stock one')
    b0[r + 4], b0[r + 6], b0[r + 7], b0[r + 9:r + 14] = 1, 0, 1, [1, len(b0), 0, b0[r + 2], 0]
    b0 = b0 + [b0[head + 1]]
    b0[head + 1] += 1
    for c in range(b0[0xf]):
        for k in range(b0[b0[0x10] + 7 * c + 2]):
            at = record(b0, DSP0 + c, k)
            if b0[at + 6] == comp and b0[at + 4] == 0:
                assert c < 2, f'{comp:#x} is in {DSP0 + c:#x}'
                b0[at + 13] -= 1
                b0[b0[0xb] + 20 * c + 13] -= 1
    return b0


def fed_ramp(b0, adder):
    """RAMP with Input's feed ahead of its last member, for patch_dist.append_composites. Ids of a connection: 2 x the switch."""
    (_, n_buf, n, _, n_list, _, _), ramp = patch_dist._composite(b0, RAMP)
    if (n_buf, n, n_list, ramp[0][2], ramp[-1][1]) != (2, 4, 0, [0, 1], [0, 1]) or b0[b0[0x10] + 7 * (RAMP - DSP0)]:
        raise SystemExit(f'patch_floor_phones.py: {RAMP:#x} is not the stock one')
    return ramp[:-1] + [(adder, [0, 1], [], [(1, FREE_BUS)], [2 * FEEDS[0][1], 0])] + ramp[-1:], n_buf, 1, (0, 0)


def feed_dry(b0, adder):
    """Blob 0 with Dry's feed the last two members of DSP 0's root, whose records are written once more with them behind."""
    b0, head = list(b0), b0[0x10]
    copy = b0[record(b0, INPUT_BLOCK, 3):][:20]
    if b0[head] != ROOT_SWITCHES or (copy[4], copy[6]) != (1, 0):
        raise SystemExit(f'patch_floor_phones.py: the root of DSP 0 has {b0[head]} switches, or {INPUT_BLOCK:#x} is not the stock one')
    n, connection = b0[head + 2], [2 * ROOT_SWITCHES, 0]
    records = b0[b0[head + 3]:][:20 * n]
    for k, (rec, ins, outs, init) in enumerate(((copy, [KEPT], [BESIDE], []), (adder, [BESIDE, KEPT], [], [1, FREE_BUS])), n):
        at = len(b0)
        b0 += ins + outs + init + [2, at + len(ins + outs + init) + 3, 0] + connection
        out = at + len(ins)
        records += [k, 3, out + len(outs + init), *rec[3:5], k, rec[6], len(ins), at, len(outs), out, len(init) // 2, out + len(outs), *rec[13:]]
    b0[head], b0[head + 2], b0[head + 3] = ROOT_SWITCHES + 1, n + 2, len(b0)
    b0 += records
    b0[b0[0xb] + 13] += adder[13]
    b0[b0[0xb] + 17] += 2
    return b0


def keep_guitar(b0):
    """DSP 0's root with the guitar jack (or silence) in buffer KEPT instead of 0, from where it goes to DSP 1 as before."""
    jack, silence, link = (record(b0, DSP0, JACK_AT + k) for k in range(3))
    if [b0[r + 6] for r in (jack, silence, link)] != [JACK, 0, 0x232a] or words(b0, jack, 11) != [1] or b0[b0[jack + 12] + 1] != GUITAR \
            or (words(b0, jack, 9), words(b0, silence, 9), words(b0, link, 7)) != ([0], [0], [0]):
        raise SystemExit(f'patch_floor_phones.py: members {JACK_AT}.. of DSP 0 do not hand the guitar to DSP 1 as in stock')
    for k in range(b0[b0[0x10] + 2]):
        r = record(b0, DSP0, k)
        if {KEPT, BESIDE} & {*words(b0, r, 7), *words(b0, r, 9)} and not RAMP_AT < k < JACK_AT:
            raise SystemExit(f'patch_floor_phones.py: member {k} of DSP 0 uses buffer {KEPT} or {BESIDE}')
    for at in (b0[jack + 10], b0[silence + 10], b0[link + 8]):
        b0[at] = KEPT
    return b0


def hang_ramp(b0, ramp):
    """Blob 0 with composite ramp in RAMP's place behind path 1's Input, the guitar kept to the root's end, and the root's sums in its table entry
    changed by what it has more (the Unbound base leaves them higher than its root adds up to)."""
    r, was, now = record(b0, DSP0, RAMP_AT), patch_dist.sub_record(b0, RAMP), patch_dist.sub_record(b0, ramp)
    root = b0[0xb]
    if b0[r + 6] != RAMP or b0[r + 13:r + 19] != was or b0[root + 6] != DSP0:
        raise SystemExit('patch_floor_phones.py: the root of DSP 0 is not the stock one')
    b0 = keep_guitar(b0)
    b0[r + 6], b0[r + 13:r + 19] = ramp, now
    b0[root + 13:root + 19] = [n + b - a for n, a, b in zip(b0[root + 13:root + 19], was, now)]
    return b0


def room(b0):
    """What the two roots want more than the heaps hold: [(DSP, record word, wanted, there is)]. The Unbound base's heaps are smaller by what
    it takes off its roots' blocks and not off their sums, so the sums say the same there."""
    return [(k, 13 + i, n, m) for k in (0, 1) for i, (n, m) in enumerate(zip(b0[b0[0xb] + 20 * k + 13:][:6], MAX)) if n > m]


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
    e0 = icon(send_to_both(e0))
    return l6ia.rebuild_archive(out, {0: e0, db.META: setting(e4)})[0]


def app0(l6ia_bytes):
    """{index: DSP 0's app blob, with Phones Monitor}, for Entry 5."""
    db = kit.FLOOR_DB
    k = kit.find_model(kit.parse_entry3_full(kit.get_entry_swapped(l6ia_bytes, db.META)), APP0)['blob_index']
    e5 = kit.get_entry_swapped(l6ia_bytes, db.DB)
    b = list(kit.entry4_blob.blob(struct.unpack('<%dI' % (len(e5) // 4), e5), k))
    return {k: floor_block.add_int(b, SLOT, 1, FEEDS)}


def send_to_both(e0):
    """Entry 0 whose setter sends Phones Monitor to DSP 0 too."""
    at = offset(e0, SEND_AT, 8)
    if e0[at:at + 8] != SEND_STOCK:
        raise SystemExit(f'patch_floor_phones.py: the setter at {SEND_AT:#x} is not stock')
    code, _ = assemble(SRC, f'.equ PHONES_MONITOR, {SETTING:#x}\n.equ PHONES_SLOT, {SLOT}\n.equ SEND_BACK, {SEND_AT + 8 | 1:#x}\n')
    e0, va = add_code(e0, code)
    at = offset(e0, SEND_AT, 8)
    return e0[:at] + jump(va) + e0[at + 8:]


def icon(e0):
    """Entry 0 whose signal flow draws the Phones block, with a Send's picture."""
    for a, (stock, new) in ICONS.items():
        at = offset(e0, a, len(stock))
        if e0[at:at + len(stock)] != stock:
            raise SystemExit(f'patch_floor_phones.py: the signal flow at {a:#x} is not stock')
        e0 = e0[:at] + new + e0[at + len(new):]
    return e0


def setting(e4):
    return floor_block.setting_max(e4, APP, SETTING_NAME, HP_BLOCK - 1, INPUT)
