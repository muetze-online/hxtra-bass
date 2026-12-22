"""floor_dsp_room.py - where the Helix Floor's gate features (fx_gate, gate_sidechain) put their DSP code and data.

  Block3    the SHARC's free Block 3, under the Metronome's place: the stock base
  DeadRun   797 normal words of Block 2 under stock code no graph reaches: the Unbound base, whose NAM fills Block 3

of(l6ia) picks by the image: DeadRun when primitive 0x128 carries another kernel than the Metronome's (Unbound's NAM).

The dead run is the VISA code at short words 0x18314e..0x183788, the largest internal stretch only the registry's unused
primitives (USERS) reach. Checked 2026-12-22 on the stock image and Unbound 9a20bfccab9d and d2aa6b1: control flow from every
used primitive never gets there, and no instruction or DM word of Entry 2 outside the run names an address in it but USERS'
registry rows. Not proven: a computed address; not yet run on a unit. Our LDR blocks follow the stock code's, so the loader
writes them over it, and USERS can't be used afterwards. DeadRun.check refuses an image where any of this doesn't hold:
other code in the run, a primitive of USERS in a graph, another block over the words asked for.

48-bit and normal words share a block's base, three normal words to two instructions (as block3.nw, for Block 3)."""
import hashlib
import struct

import block3
import e2_compact
import kit_patch_amp as kp
import l6ia
import patch_floor_click
from patch_autogain import registry_row

NAM_PRIM = patch_floor_click.PRIM_ROW[0]         # 0x128: the Metronome's primitive on stock, NAM's on Unbound


def spans(e2, nw):
    """(tag, first, end) of each LDR block, in normal words where the block is code; nw(48-bit address)."""
    for tag, cnt, addr, _ in e2_compact.blocks(e2)[1]:
        if tag in (2, 5):
            yield tag, addr, nw(addr & ~1), nw((addr + cnt + 1) & ~1)
        elif 0x100000 <= addr < 0x200000:        # short words: two to a normal word
            yield tag, addr, addr // 2, (addr + cnt + 1) // 2
        else:
            yield tag, addr, addr, addr + cnt


class Block3:
    name, lo, hi = 'Block 3', 0xe729a, 0xe8000   # as patch_floor_diblend.BLOCK3
    nw, pm_at = staticmethod(block3.nw), staticmethod(block3.pm_at)

    @staticmethod
    def top():
        """The even 48-bit address the first feature's code ends at: the Metronome's kernel, there or not."""
        return patch_floor_click.place()[0]

    @classmethod
    def check(cls, l6ia_bytes, e2, lo, hi, who):
        """Refuse words lo..hi with an LDR block on them."""
        for tag, addr, a, b in spans(e2, cls.nw):
            if cls.lo & ~0x1ffff <= addr < cls.hi and a < hi and b > lo:
                raise SystemExit(f'{who}: {cls.name} {a:#x}..{b:#x} (LDR tag {tag}) overlaps {lo:#x}..{hi:#x}')


class DeadRun:
    name, lo, hi = 'the dead run in Block 2', 0xc18a7, 0xc1bc4
    BASE = 0xc0000                               # Block 2's first normal word and 48-bit address
    SHORT = 0x18314e, 0x183788                   # the run's short words
    MD5 = 'd39ad9264eb95ccc5e31909b1dd19cf7'  # of its stock parcels, little endian
    STOCK_BLOCK = 3, 0x182508                    # the LDR block that holds them (tag, address)
    USERS = (0x14, 0x15, 0x18, 0x19, 0x1b, 0x1c, 0x1d, 0x1e, 0x2c, 0x2d, 0x3d, 0x3e, 0x3f, 0x40, 0x41, 0x42, 0x43, 0x44,
             0x45, 0x46, 0x47, 0x48, 0x5d, 0x5e)

    @classmethod
    def nw(cls, pm):
        return cls.BASE + (pm - cls.BASE) * 3 // 2

    @classmethod
    def pm_at(cls, n):
        pm = cls.BASE + (n - cls.BASE) * 2 // 3
        return pm - (pm & 1)

    @classmethod
    def top(cls):
        return cls.pm_at(cls.hi)

    @classmethod
    def check(cls, l6ia_bytes, e2, lo, hi, who):
        """Refuse an image whose run is not the dead stock code, or words lo..hi outside it or under another block."""
        assert cls.lo <= lo < hi <= cls.hi, (hex(lo), hex(hi))
        import visa_dis
        sw = visa_dis.parse_entry2(e2).sw
        parcels = [sw.get(k, 0) for k in range(*cls.SHORT)]
        if hashlib.md5(struct.pack(f'<{len(parcels)}H', *parcels)).hexdigest() != cls.MD5:
            raise SystemExit(f'{who}: {cls.name} does not hold the stock code')
        used = sorted(kp.stock_prims_in_use(l6ia_bytes, kp.FLOOR_DB) & set(cls.USERS))
        if used:
            raise SystemExit(f'{who}: {cls.name} is not dead, a graph has primitive ' + ', '.join(map(hex, used)))
        for tag, addr, a, b in spans(e2, cls.nw):
            if a < hi and b > lo and (tag, addr) != cls.STOCK_BLOCK:
                raise SystemExit(f'{who}: {cls.name} {a:#x}..{b:#x} (LDR tag {tag}) overlaps {lo:#x}..{hi:#x}')


def of(l6ia_bytes):
    """The room of the gate features' DSP code in this image."""
    e = l6ia.parse(l6ia_bytes)[2]
    row = registry_row(l6ia_bytes[e['payload_off']: e['payload_off'] + e['payload_len']], NAM_PRIM)[1]
    t = patch_floor_click.TEMPLATE_ROW
    metronome = row[1:5] + row[6:] == t[1:5] + t[6:]
    return Block3 if row == patch_floor_click.PRIM_ROW or metronome else DeadRun
