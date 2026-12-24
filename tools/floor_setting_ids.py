#!/usr/bin/env python3
"""floor_setting_ids.py - the Helix Floor's virtual settings, one line per setting (the Stomp's: setting_ids.VIRTUAL).

The Floor's store has a record for each Global Setting, IDs 0..0x88, and saves all of them. The records no stock code reads (a "spare"
ID) are used up by the features' own settings (patch_floor_menu.SPARE), and the Stomp's containers, 105..116, are the Variax's here. So
a further setting takes a virtual ID, which no stock table holds, and a few bits of the record of a container
(patch_floor_virtual serves both).

To claim one: a line in VIRTUAL with the next free ID, free bits of a container and '<feature>.<key>'. Two branches that claim the same
ID or bits edit the same line of the file, so the merge conflicts; problems() finds the rest (tests/test_floor_virtual.py).

Rules, as units hold values here:
- a field never moves, and neither its container nor its default changes, once a build a user could have installed used it: the bits
  hold the value XOR the default, over the record XOR the stock's default. So a record never written, one reset to
  factory settings, one from a stock backup and a field an older build did not know all read as defaults. A setting that goes
  keeps its line, with None.
- a list of choices grows at its end only; leave a bit for that.
- a container holds an int in the stock's defaults, has no label, and no stock code reads or writes it. A spare ID joins CONTAINERS
  when its feature moves to virtual settings and no other feature of patch_floor_menu names it; units may hold that feature's
  old value in it, which then reads as some setting: say so in the release notes, or leave the ID's low bits free.
  Not 123, a float the firmware may round."""

VIRTUAL_IDS = range(0xcc, 0xfa)     # between two of the stock's ranges: every stock accessor refuses these
STORE, RECORD, VALUE = 0x284e80ac, 40, 12       # the main store, a record's size, its value's offset
CONTAINERS = {57: 0}                # container ID -> its stock default (57: no label, no code that names it; checked 2026-12-23)

VIRTUAL = (   # (virtual ID, container, first bit, bits, '<feature>.<key>' or None, notes)
    (0xe4, 57, 14, 2, 'io_meter.show', 'bit 15 for further choices'),
    (0xe5, 57, 16, 3, 'io_meter.number', 'bit 18 for further choices'),
    (0xf8, 57, 28, 1, 'virtual_test.switch', 'the test page; from the top down, so features start at 0xcc and bit 0'),
    (0xf9, 57, 29, 3, 'virtual_test.choice', ''),
)


def problems(entries=VIRTUAL, containers=None):
    """What is wrong with a table: an ID out of range or listed twice, a field outside a container or over another."""
    containers = CONTAINERS if containers is None else containers
    out, used, seen = [], {}, set()
    for vid, cid, bit, bits, _, _ in entries:
        if vid not in VIRTUAL_IDS:
            out.append(f'{vid:#x} is no virtual ID')
        if vid in seen:
            out.append(f'{vid:#x} is listed twice')
        seen.add(vid)
        if cid not in containers:
            out.append(f'{vid:#x}: {cid} is no container')
        if not (bits >= 1 and bit >= 0 and bit + bits <= 32):
            out.append(f'{vid:#x}: bits {bit}..{bit + bits - 1} are not in a 32-bit record')
        over = sorted({used[cid, b] for b in range(bit, bit + bits) if (cid, b) in used})
        out += [f'{vid:#x}: over the bits of {other:#x} in {cid}' for other in over]
        used.update({(cid, b): vid for b in range(bit, bit + bits)})
    names = [name for *_, name, _ in entries if name]
    return out + [f'{name} is listed twice' for name in sorted(set(names)) if names.count(name) > 1]


def field(name):
    """(virtual ID, container, first bit, bits) of '<feature>.<key>'."""
    return next(e[:4] for e in VIRTUAL if e[4] == name)


def free_bits():
    """{container: its free bits}"""
    used = {(cid, b) for _, cid, bit, bits, _, _ in VIRTUAL for b in range(bit, bit + bits)}
    return {cid: [b for b in range(32) if (cid, b) not in used] for cid in CONTAINERS}


if __name__ == '__main__':
    for problem in problems():
        print('PROBLEM', problem)
    for entry in sorted(VIRTUAL):
        print('%#x  container %d bit %d, %d bits  %s' % entry[:5])
    for cid, bits in free_bits().items():
        print(f'container {cid}: {len(bits)} bits free: {bits}')
