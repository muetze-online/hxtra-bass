"""floor_sharc.py - where a feature's DSP code goes on the Helix Floor beside the Unbound base's NAM A2 Lite.

On the stock base the features' code and data go in the SHARC's free Block 3 (each patch_floor_*.place()). The Unbound base's NAM
takes all of that but 36 words, so there (nam(): the image has its heaps cut for NAM) a feature goes to its slot here:
  code   DDR2, run from there as VISA. The stock program does the same with its C functions (0x600000..0x61b580, 168 of the
         primitives' control functions among them). VISA keeps every 48-bit instruction as it is, in three 16-bit parcels at
         short-word addresses, so the code is the same source assembled at a DDR2 address (sasm.DDR_VISA): branches and loop ends
         count parcels. CODE lies between Heap 6's end (0x325df4, as patch_dist.floor_expand_blob0 and Unbound move it) and DI
         Delay's ring (0x327800): no LDR block of either base loads there, no code or data word names an address in it.
         0x325df4.. to CODE is left alone: Unbound's builds without tables in Blob 0 put them at 0x325e00
  data   on-chip words Unbound cut from the ends of the two block heaps for its kernel and left over (nam_floor5.Layout, 2 NAM a
         DSP, its spare R2 72 words and R3 179): the kernel's last references are 0xe66f2 + 16 words and 0x9b9ab
  table  data read a few words a block only (the FX Loop gate's knobs by reader), in DDR2 beside the code
  dead   code over stock code no graph runs (DEAD), on chip and in DDR2, for a feature that costs Entry 2 no byte: the words change in place
  guards on-chip code over GUARDS, stock primitives 0x0105 and 0x0104 that no graph runs (kit_patch_amp.UNUSED_SHARC_PRIMS):
         every wrapped process function enters one first, which goes straight on to what the wrapper hands on to while the
         feature is off on this DSP, else to the wrapper; DI Blend's look at the bus too (patch_floor_diblend.GUARD). The words are changed in place, so Entry 2 doesn't grow by them
The SHARC fetches from DDR2 through its 32-entry instruction cache (ADSP-214xx hardware reference, 4-49..4-51): a loop that fits
runs at full speed after its first turn, straight code waits for the memory, about 3 core cycles an instruction and 22 a jump.
The wrappers run some 50 times a block whether their feature is in use or not: with all four features some 10 % of a DSP
without the guards (worked out from ssim's instructions and that cache), some 0.5 % with them. tests/test_floor_sharc.py. On a unit beside NAM
2026-12-25: click, di_blend, fx_gate and gate_sidechain measured as meant."""
import hashlib
import re
import struct
from typing import NamedTuple

import block3
import e2_compact
import kit_patch_amp as kp
import patch_amp as pa

DDR_VISA = kp.sasm.DDR_VISA
WORD0 = 0x300000                                     # DDR2 word of short-word address DDR_VISA (Entry 2's tag-10 blocks)
CODE = 0x326800, 0x327800                            # DDR2 words
SPARE_DM = (0x9b9ac, 0x9ba5f), (0xe6702, 0xe674a)    # Block 0, Block 3
# Entry 2 words with the ends and sizes of heaps a (Block 0) and b (Block 3): stock, Unbound's (Boot Failure when they don't fit)
HEAPS = {43456: (0xba5f1114, 0xb6b11114), 43461: (0x0f8c4ebb, 0x0f8c4b0d),
         43468: (0x000e674a, 0x000e6624), 43472: (0x0f8c22e4, 0x0f8c21be)}
GUARDS = 0x8ea2e, 0x8ea66                             # on-chip 48-bit code
BLOCK3 = 0xe0000, 0xe8000                             # the SHARC's Block 3, normal words


def block3_free(e2, lo, hi, tool):
    """Fails the build, in tool's name, when an LDR block of Entry 2 e2 in Block 3 holds a word of lo..hi (normal words) already:
    the stock base's features put their code and data there, each at its place()."""
    for tag, cnt, addr, _ in e2_compact.blocks(e2)[1]:
        a, b = (block3.nw(addr & ~1), block3.nw((addr + cnt + 1) & ~1)) if tag in (2, 5) else (addr, addr + cnt)
        if BLOCK3[0] <= addr < BLOCK3[1] and a < hi and b > lo:
            raise SystemExit(f'{tool}: Block 3 {a:#x}..{b:#x} (LDR tag {tag}) overlaps {lo:#x}..{hi:#x}')


class Slot(NamedTuple):
    dm: int = 0             # its data's first word, words (0, 0: none)
    n_dm: int = 0
    code: int = 0           # its code's first DDR2 word, words
    n_code: int = 0
    guard: int = 0          # its guards' first instruction, instructions
    n_guard: int = 0
    dead: str = ''          # the start of the SHA-256 of the stock code there
    table: int = 0          # its data in DDR2, words
    n_table: int = 0


SLOTS = {
    'di_blend': Slot(0xe6702, 65, 0x326800, 0x200, 0x8ea2e, 32, '1d5ddc93a4a0b76d'),
    'click': Slot(code=0x326a00, n_code=0x100),
    'fx_gate': Slot(0x9b9ac, 67, 0x326f00, 0x200, 0x8ea4e, 6, '6d947446ebfec937', 0x326b00, 0x40),
    'gate_sidechain': Slot(0x9b9ef, 103, 0x326c00, 0x200, 0x8ea54, 18, 'eb5ed7f8cbc34f3b'),
    'overload_guard': Slot(0xe6743, 5),
}                                                    # its code and io_meter's: DEAD. io_meter's data (patch_floor_iometer.NAM_DATA, no
                                                     # LDR block): 0x9ba56.. 9 words, 0xe6748.. 2, 0x326e00.. 3. Free: 0x326b40..0x326c00,
                                                     # 0x326e03..0x326f00, 0x327100.., no guards
# Stock code of primitives no graph of either base or of any feature runs, and nothing else enters (workshop repository,
# Werkzeuge/Firmware/floor_tote_primitive.py on both bases and on both with every feature, 2026-12-24; inferred, as code reached through
# a computed address does not show). Only of the registry's first table (rows 0..201): the code of 0x50..0x52 from 0x61a57e, in its
# second (rows 202..), passed the same count, and a Helix Floor with it overwritten hung at the end of its splash screen (2026-12-24).
# Pieces: (first address, on chip or short-word in DDR2; instructions or parcels; the start of their SHA-256), the same on both bases
DEAD = {
    'overload_guard': ((0x616498, 241, '4402de45409c2ee3'), (0x60dac6, 25, '1aade7c451910d34'), # 0x105, 0x2392
                       (0x60cf92, 25, '1e7e9bbef4177958')),                                     # 0x100; the last two behind io_meter's
    'io_meter': ((0x8d3c1, 21, '061dc4bba339bce5'), (0x60da78, 78, 'bef494f5fea7bd46'),         # 0x209, 0x2392
                 (0x60de64, 123, '2e0d967a893009c9'), (0x60d0cf, 39, '0b6ab68efa071055'),       # 0x209, 0x100
                 (0x8d0a5, 38, 'ae998841140bd1c3'), (0x60cf7d, 21, '0a9ff352ae943c0a'),         # 0x100, 0x100
                 (0x6163cc, 46, 'f8263f88510468ec')),                                           # 0x105
}                                                    # free: 0x610a72 102 parcels (0x207), 0x60ed64 66 (0x45e)
# A guard: R0 is saved and loaded in pairs, so in SIMD mode both halves come back and see the same flag
GUARD = '''
{g}:
    DM(GUARD_R0) = R0;
    R0 = DM(GUARD_ON);
    R0 = PASS R0;
    R0 = DM(GUARD_R0);
    IF NE JUMP {entry};
    JUMP {idle};
'''


def entry2(l6ia_bytes):
    e = pa.l6ia.parse(l6ia_bytes)[2]
    return l6ia_bytes[e['payload_off']: e['payload_off'] + e['payload_len']]


def nam(e2):
    """Whether Entry 2 (raw) has the heaps cut for Unbound's NAM. Neither those nor the stock ones: not a known Floor base."""
    have = tuple(struct.unpack_from('<I', e2, 4 * i)[0] for i in HEAPS)
    stock, cut = zip(*HEAPS.values())
    if have not in (stock, cut):
        raise SystemExit(f'floor_sharc.py: the heap words are {[hex(x) for x in have]}: not a known Floor base')
    return have == cut


def sw(word):
    """The short-word address of a DDR2 word."""
    return DDR_VISA + 2 * (word - WORD0)


def place(name):
    """(DM base, code address) of the feature's slot."""
    s = SLOTS[name]
    return s.dm, sw(s.code)


def guarded(name, src, hooks, ret, any_on):
    """A feature's assembly source with its guards. hooks: (our entry, what it hands on to) of each process function; ret: the
    line in its control function that every change of a knob passes; any_on: code put after it that leaves R0 not 0 when the
    feature is on in any instance. The guards are labelled G_<entry>."""
    assert src.count(ret) == 1, ret
    src = src.replace(ret, ret + any_on + '    DM(GUARD_ON) = R0;\n    DM(GUARD_ON + 1) = R0;\n')
    head = re.search(r'^\.section pm', src, re.M).start()
    src = src[:head] + 'GUARD_R0: .space 2\nGUARD_ON: .space 2                     // on, twice\n\n' + src[head:]
    return src + f'\n.section pm {SLOTS[name].guard:#x}' + ''.join(GUARD.format(g='G_' + e, entry=e, idle=i) for e, i in hooks)


def is_code(addr):
    """Whether a registry row's code address is another feature's guard or wrapper."""
    return GUARDS[0] <= addr < GUARDS[1] or sw(CODE[0]) <= addr < sw(CODE[1])


def install(e2, name, secs):
    """(Entry 2 with the feature's guards, the LDR words of its other sections). Fails unless they fit its slot, no LDR block
    loads there past the stock's own zero fill of the heaps, and the guards go over the stock code they are meant to."""
    s = SLOTS[name]
    size = {k: sum(len(x.words) for x in secs if x.kind == kind and lo <= x.addr < hi)
            for k, kind, lo, hi in (('dm', 'dm', 0, WORD0), ('table', 'dm', WORD0, DDR_VISA), ('pm', 'pm', DDR_VISA, 1 << 32))}
    guards = [x for x in secs if x.kind == 'pm' and x.addr < DDR_VISA]
    n_guard = sum(len(x.words) for x in guards)
    if size['dm'] > s.n_dm or size['table'] > s.n_table or 3 * size['pm'] > 2 * s.n_code or n_guard > s.n_guard:
        raise SystemExit(f'floor_sharc.py: {name} has {size["dm"]} data words, {size["table"]} in DDR2, {size["pm"]} instructions and '
                         f'{n_guard} of guards, its slot {s.n_dm}, {s.n_table}, {2 * s.n_code // 3} and {s.n_guard}')
    w, found, _ = e2_compact.blocks(e2)
    for lo, hi in ((s.dm, s.dm + s.n_dm), (s.code, s.code + s.n_code), (s.table, s.table + s.n_table)):
        for tag, cnt, addr, _ in found:
            if tag in (4, 6, 10) and addr < hi and addr + cnt * (2 if tag == 6 else 1) > lo:
                raise SystemExit(f'floor_sharc.py: {name}: LDR tag {tag} at {addr:#x} overlaps {lo:#x}..{hi:#x}')
    if guards:
        sec, = guards
        at = [(4 * d + 6 * (sec.addr - a)) for tag, cnt, a, d in found if tag == 5 and a <= s.guard and s.guard + s.n_guard <= a + cnt]
        if sec.addr != s.guard or len(at) != 1 or \
                hashlib.sha256(e2[at[0]:at[0] + 6 * s.n_guard]).hexdigest()[:16] != s.dead:
            raise SystemExit(f'floor_sharc.py: {name}: {s.guard:#x} is not the stock code its guards go over')
        code = b''.join(x.to_bytes(6, 'little') for x in sec.words)
        e2 = e2[:at[0]] + code + e2[at[0] + len(code):]
    return e2, [x for sec in secs if sec not in guards for x in pack(sec)]


def set_row(e2, at, row):
    """Entry 2 with the registry row at address `at` changed where the boot loads it last, so it takes no byte more."""
    d = [d + at - a for tag, cnt, a, d in e2_compact.blocks(e2)[1] if tag == 4 and a <= at and at + len(row) <= a + cnt][-1]
    return e2[:4 * d] + struct.pack(f'<{len(row)}I', *row) + e2[4 * (d + len(row)):]


def dead_at(e2, at, n):
    """The byte offsets in Entry 2 of a DEAD piece's units, each of which one LDR block has to load, and a unit's bytes."""
    found, out = e2_compact.blocks(e2)[1], []
    ddr = at >= DDR_VISA
    for a in range(at, at + n):
        word, half = (WORD0 + (a - DDR_VISA) // 2, (a - DDR_VISA) % 2) if ddr else (a, 0)     # a DDR2 word's low half is the first parcel
        hit = [(d, word - first) for tag, cnt, first, d in found if tag == (10 if ddr else 5) and first <= word < first + cnt]
        if len(hit) != 1:
            raise SystemExit(f'floor_sharc.py: {len(hit)} LDR blocks load {a:#x}')
        (d, k), = hit
        out.append(4 * d + (4 * k + 2 * half if ddr else 6 * k))
    return out, 2 if ddr else 6


def over_dead(e2, name, secs):
    """Entry 2 with code sections over the feature's DEAD pieces, one section a piece. Fails unless each fits and the stock code is there."""
    e2 = bytearray(e2)
    assert len(secs) == len(DEAD[name])
    for sec, (at, n, sha) in zip(secs, DEAD[name]):
        new = parcels(sec) if at >= DDR_VISA else sec.words
        if sec.addr != at or len(new) > n:
            raise SystemExit(f'floor_sharc.py: {name} has {len(new)} units of code at {sec.addr:#x}, its room {n} at {at:#x}')
        where, size = dead_at(e2, at, n)
        if hashlib.sha256(b''.join(e2[o:o + size] for o in where)).hexdigest()[:16] != sha:
            raise SystemExit(f'floor_sharc.py: {name}: {at:#x} is not the stock code it goes over')
        for o, v in zip(where, new):
            e2[o:o + size] = v.to_bytes(size, 'little')
    return bytes(e2)


def parcels(sec):
    """A code section's 16-bit parcels: a 48-bit instruction is three, the high one first."""
    return [w >> s & 0xffff for w in sec.words for s in (32, 16, 0)]


def pack(sec):
    """The LDR words of an assembled section: data, 48-bit code, or VISA code in DDR2 as the stock loads its own (tag 10: a
    word's low half is the first parcel)."""
    if sec.kind == 'dm':
        return pa.pack_init_l32(sec.addr, sec.words)
    if sec.addr < DDR_VISA:
        return pa.pack_init_l48(sec.addr, sec.words)
    assert sec.addr % 2 == 0
    p = parcels(sec)
    p += [0x0001] * (len(p) & 1)                     # the 16-bit NOP
    return [10, len(p) // 2, WORD0 + (sec.addr - DDR_VISA) // 2] + [p[k] | p[k + 1] << 16 for k in range(0, len(p), 2)]


def code_words(image):
    """{address: 48-bit instruction} of the slots' code in a visa_dis.Image, as ssim runs it."""
    out = {}
    for s in SLOTS.values():
        a = sw(s.code)
        while a + 2 < sw(s.code + s.n_code) and a in image.sw and image.sw[a] != 0x0001:
            out[a] = image.sw[a] << 32 | image.sw[a + 1] << 16 | image.sw[a + 2]
            a += 3
    return out
