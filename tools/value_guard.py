#!/usr/bin/env python3
"""value_guard.py - refuse an image in which a block has another number of values than we meant it to have.

After einkahumor's helix-floor/floor/value_guard.py (Suddl3/hx-unbound-floor#141, GPL-3.0; own code here). A preset stores
the values of each block without the block's layout. When a preset holds more values for a block than the firmware knows, it
loads with no blocks at all, so a build that changes a count by accident breaks every preset that uses the block, and
nothing else in the build notices. The guard reads the counts from Entry 0 of the finished image:

  Table 1   12 bytes a model: {u32 name index, u16 preset ID, ...}
  Table 2   44 bytes a name index: +0x20 is the number of values, the knobs of a mono block or of both sides included

and compares them, preset ID by preset ID, with the image the build started from. Allowed is the same number, or that
number plus one of the numbers of knobs we add on purpose (ADDED), and for our own blocks the number in OWN. A model that
is gone, or has any other number, is refused. An ID that neither the base nor OWN has (a model someone adds with the kit)
is only listed.
Whoever adds a knob to a block on purpose changes ADDED or OWN here in the same commit, and says in the CHANGELOG that
presets saved with it do not load on an older firmware.

usage: value_guard.py <image> --stock <the image the build started from>   exit 1 and a VALUE GUARD line on a problem
Gap: only the number is compared, not the order of the values or what they mean."""
import argparse
import struct
import sys

import kit_patch_amp as kp
import partition_guard as pg

COMPRESSORS = (119, 120, 121, 124, 125, 126, 367, 368, 476, 477, 557, 558, 651, 652)
GATES = (123, 128)
LOOPS = tuple(range(141, 147)) + tuple(range(232, 238))       # FX Loops and Returns
DISTORTIONS = tuple(range(95, 107)) + (288, 290, 302, 320, 340, 369, 386) + tuple(range(418, 430)) + (
    431, 432, 434, 506, 508, 510, 521, 523, 525, 547, 549, 553, 555, 564, 566, 582, 584, 593, 595, 621, 625, 626, 675, 679,
    748, 782)
OBSIDIAN = (351,)


def _added(*groups):
    return {pid: n for ids, *n in groups for pid in ids}


# {unit: {preset ID: [the numbers of knobs we add, by the build's features]}}. HX Stomp: the Output block (517) gets DI
# Blend and DI Delay, and a third value with More Blocks. Floor: a distortion gets a hidden value with Auto-Gain, and the
# Output block is 181
ADDED = {
    'HX Stomp': _added((COMPRESSORS, 3), (GATES, 1), (LOOPS, 3), (DISTORTIONS, 3), (OBSIDIAN, 2), ((517,), 2, 3)),
    'HX Stomp XL': _added((COMPRESSORS, 3)),
    'Helix Floor': _added((COMPRESSORS, 3), (GATES, 1), (LOOPS, 3), (DISTORTIONS, 3, 4), (OBSIDIAN, 2), ((181,), 2)),
}
# {unit: {preset ID: (our block, its values)}}; NAM A2 Lite takes a stock ID on the HX Stomp
OWN = {
    'HX Stomp': {181: ('Metronome', 6), 380: ('MIDI', 5), 381: ('Phones', 2), 382: ('Hold Sustain', 5), 555: ('NAM A2 Lite', 10)},
    'HX Stomp XL': {555: ('NAM A2 Lite', 10)},
    'Helix Floor': {380: ('NAM A2 Lite', 8), 381: ('Metronome', 6), 518: ('MIDI', 5), 605: ('Phones', 2)},
}


def counts(e0):
    """(unit name, {preset ID: number of values}) of an Entry 0 in swapped form."""
    e0 = bytes(e0)
    dev = kp.e0_device(kp._parse_e0_segments(e0))
    segs = pg._segments(e0)

    def rd(addr, n):
        b = pg._rd(e0, segs, addr, n)
        if b is None:
            raise SystemExit(f'VALUE GUARD: {addr:#x}+{n:#x} is in no segment of Entry 0')
        return b

    def table(ptr, insn, size):
        n = kp._decode_thumb_movw(rd(insn, 4))[1]
        raw = rd(struct.unpack('<I', rd(ptr, 4))[0], n * size)
        return [raw[i * size:(i + 1) * size] for i in range(n)]
    values = {struct.unpack_from('<I', r)[0]: struct.unpack_from('<I', r, 0x20)[0]
              for r in table(dev.TAB2_BASE_PTR, dev.TAB2_CNT_INSN, 44)}
    out = {}
    for r in table(dev.TAB1_BASE_PTRS[0], dev.TAB1_CNT_INSN, 12):
        name, pid = struct.unpack_from('<IH', r)
        if name not in values:
            raise SystemExit(f'VALUE GUARD: preset ID {pid} names model {name}, which Table 2 does not have')
        out[pid] = values[name]
    return dev.NAME, out


def problems(unit, now, base):
    """(problems, notes): the counts `now` against those of the image the build started from."""
    bad, notes = [], []
    for pid in sorted(set(now) | set(base)):
        n, was = now.get(pid), base.get(pid)
        name, own = OWN[unit].get(pid, (None, None))
        allowed = [x for x in (was, own) if x is not None]
        if was is not None:
            allowed += [was + k for k in ADDED[unit].get(pid, ())]
        if n is None:
            bad.append(f'preset ID {pid} is gone (it had {was} values)')
        elif n in allowed:
            continue
        elif not allowed:
            notes.append(f'  preset ID {pid}: {n} values, a model this guard does not know  [!]')
        else:
            want = ' or '.join(str(x) for x in dict.fromkeys(allowed))
            bad.append(f'preset ID {pid}{f" ({name})" if name else ""} has {n} values, expected {want}')
    return bad, notes


def check(l6ia, base):
    """(problems, lines) for an L6IA image against the L6IA it was built from."""
    unit, now = counts(kp.get_entry_swapped(l6ia, 0))
    base_unit, was = counts(kp.get_entry_swapped(base, 0))
    if unit != base_unit:
        return [f'the image is for the {unit}, its base for the {base_unit}'], []
    bad, lines = problems(unit, now, was)
    lines.append(f'  {len(now)} models, {sum(now[p] != was.get(p) for p in now)} with our own number of values')
    return bad, lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('image', help='.hxf or L6IA')
    ap.add_argument('--stock', required=True, help='the .hxf or L6IA the build started from')
    a = ap.parse_args()
    bad, lines = check(kp.load_l6ia_from_any(a.image)[0], kp.load_l6ia_from_any(a.stock)[0])
    print('\n'.join(lines))
    if bad:
        sys.exit('VALUE GUARD: ' + '; '.join(bad) + '. Presets that use these blocks could load empty.')
    print('[=] value guard: every block has the number of values it should have')


if __name__ == '__main__':
    main()
