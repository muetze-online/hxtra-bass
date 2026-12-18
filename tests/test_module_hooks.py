"""Every hook of the full build, run in unicorn: each changed stock instruction that branches (bl, b.w) into the
module area appended to the app is executed from its site in the built image, with zeroed RAM and every call
the module makes back into the firmware answered at once with 0 (a stub). The module must come back into the
stock code without a memory fault or an endless loop: a bl hook to the instruction after the site, a b.w hook
into the code around its site. Catches a module that faults, runs off its end or into an endless loop, and one
that comes back to the wrong place, before a RAM start (Stomp) or a flash (Floor). Does NOT catch a wrong hook
target: checked by hand (2026-12-06), a bl moved by 2 or 0x20 bytes into the module still came back to its site,
as most module code ends in a return. That is test_hook_targets_are_entry_points, from the code cave's map.

Not covered: the module's behaviour with real firmware state (only the zero-state path runs; hooks whose path\nneeds it, an indirect call through zeroed RAM or a wait loop, are counted as not testable, at most half), the 45 changed
stock words that are not branches, and hooks the build places outside the app segment.
Needs HX_STOMP_HXF (and the build, or HXTRA_BUILT_HXF) as tests/test_firmware_tables.py."""
import hashlib
import struct

import pytest

from test_firmware_tables import images, segments  # noqa: F401 (images is the fixture)

pytestmark = pytest.mark.firmware

APP = 0x28d8fa80               # the app segment; the build appends its modules behind the stock code
NEAR = 0x1000                  # a b.w hook returns into the code around its site
STEPS = 200_000


def branch(buf, at):
    """('bl' | 'b.w', target) of the 32-bit Thumb branch at buf[at:at + 4], or None."""
    h1, h2 = struct.unpack_from("<2H", buf, at)
    if h1 >> 11 != 0b11110 or not (h2 >> 15) & 1 or not (h2 >> 12) & 1:
        return None
    s, j1, j2 = (h1 >> 10) & 1, (h2 >> 13) & 1, (h2 >> 11) & 1
    off = s << 24 | (1 - (j1 ^ s)) << 23 | (1 - (j2 ^ s)) << 22 | (h1 & 0x3ff) << 12 | (h2 & 0x7ff) << 1
    return ("bl" if (h2 >> 14) & 1 else "b.w"), 4 + off - (s << 25)


def hooks(stock, built):
    """[(site, kind, target)] of the build's branches from changed stock code into the module area, and that area."""
    s = {d: (p, n) for p, n, d in segments(stock)}[APP]
    b = {d: (p, n) for p, n, d in segments(built)}[APP]
    end = APP + s[1]
    out, i = [], 0
    while i < s[1] - 4:
        if stock[s[0] + i:s[0] + i + 4] != built[b[0] + i:b[0] + i + 4]:
            r = branch(built, b[0] + i)
            if r and end <= APP + i + r[1] < APP + b[1]:
                out.append((APP + i, r[0], APP + i + r[1]))
                i += 4
                continue
        i += 2
    return out, (end, APP + b[1])


def run_hook(built, site, kind, area, sites=()):
    """Run from the site -> (where the module came back into stock code, None) or (None, error)."""
    from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_R0
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    for base, size in ((0, 0x100000), (0x10000000, 0x100000), (0x20000000, 0x100000), (0x28000000, 0x1000000),
                       (0x40000000, 0x100000), (0xe0000000, 0x100000)):
        mu.mem_map(base, size)
    for p, n, d in segments(built):
        mu.mem_write(d, bytes(built[p:p + n]))
    mu.reg_write(UC_ARM_REG_SP, 0x2000f000)
    lo, hi = area
    back = []

    def code(uc, addr, size, data):
        if addr == site or lo <= addr < hi:
            return
        lr = uc.reg_read(UC_ARM_REG_LR) & ~1
        if (lo <= lr < hi and addr != lr) or (kind == "bl" and lr == site + 4 and addr != lr):
            uc.reg_write(UC_ARM_REG_R0, 0)                  # a call (or a bl hook's tail call) into the firmware:
            uc.reg_write(UC_ARM_REG_PC, lr | 1)             # answer 0 at once
            return
        h = struct.unpack("<2H", bytes(uc.mem_read(addr, 4)))
        prolog = h[0] >> 8 == 0xb5 or (h[0] == 0xe92d and h[1] & 0x4000)
        back.append(("tail", addr) if kind == "b.w" and (prolog or addr in sites)
                    else ("back", addr))                    # b.w hook: a jump to a function's push {..., lr} (or to a
                                                            # hooked function's start) is a tail call
        uc.emu_stop()
    mu.hook_add(UC_HOOK_CODE, code)
    try:
        mu.emu_start(site | 1, 0xffffffff, count=STEPS)
    except UcError as e:
        pc = mu.reg_read(UC_ARM_REG_PC)
        return None, ("zero" if pc < 0x1000 else f"{e} at {pc:#x}")  # zero: an indirect call through zeroed RAM
    return (back[0], None) if back else (None, "zero")                 # no way out: a wait loop on zeroed state


def test_hooks_found(images):  # noqa: F811
    found, area = hooks(*images[:2])
    assert len(found) >= 50, len(found)
    assert area[1] > area[0]


def test_every_hook_comes_back(images):  # noqa: F811
    stock, built = images[:2]
    found, area = hooks(stock, built)
    bad, zero = [], []
    for site, kind, target in found:
        back, err = run_hook(built, site, kind, area, {f[0] for f in found})
        if err == "zero":
            zero.append(hex(site))
        elif err:
            bad.append((hex(site), kind, hex(target), err))
        elif kind == "bl" and back[1] != site + 4:
            bad.append((hex(site), kind, hex(target), f"back at {back[1]:#x}, not {site + 4:#x}"))
        elif kind == "b.w" and back[0] == "back" and not abs(back[1] - site) < NEAR:
            bad.append((hex(site), kind, hex(target), f"back at {back[1]:#x}, far from the site"))
    assert not bad, "\n".join(map(str, bad))
    assert len(zero) <= len(found) // 2, ("too few hooks testable on zeroed state", zero)
    print(f"{len(found)} hooks, {len(found) - len(zero)} came back, {len(zero)} not testable on zeroed state")


def pre_cave_data_end(built, cave):
    """The end of the data patch_amp relocates before patch_menu's cave (Table 1, Table 2, browser lists): patch_amp's own
    code caves (NAM's IR-name title, whole-number knobs) lie between it and the cave."""
    import patch_amp as pa
    segs = pa._parse_e0_segments(built)
    A = pa.e0_device(segs)
    u32 = lambda va: struct.unpack_from("<I", built, pa._e0_vaddr_to_foff(segs, va, 4))[0]  # noqa: E731
    insn = lambda va: pa._decode_thumb_movw(built[pa._e0_vaddr_to_foff(segs, va, 4):][:4])[1]  # noqa: E731
    found = [(u32(A.TAB1_BASE_PTRS[0]), 12 * insn(A.TAB1_CNT_INSN)), (u32(A.TAB2_BASE_PTR), 44 * insn(A.TAB2_CNT_INSN))]
    found += [(u32(A.BLIST_PTR_TAB + 4 * i), 48 * u32(A.BLIST_CNT_TAB + 4 * i)) for i in range(pa.E0_BLIST_SLOTS)]
    return max([APP] + [p + n for p, n in found if p < cave])     # tables a later step moved again (into the cave,
                                                                    # the metronome) leave stale copies: not counted


def test_cave_map_matches_image(images):  # noqa: F811
    """The map patch_menu wrote (HX_MODULE_MAP) belongs to this image: every block it placed in the code cave is there,
    byte for byte, after the steps build.py runs behind it. Counter-check (2026-12-06): one cave byte flipped fails here."""
    built, cave = images[1], images[3]
    if cave is None:
        pytest.skip("no code cave map beside the build (HX_MODULE_MAP, HXTRA_BUILT_MAP)")
    s = {d: p for p, n, d in segments(built)}[APP]

    def placed(va, n, owner):
        # patch_click.created_off writes the Metronome's name index over NO_NAME in metronome.s's two created-off tests
        # (each block starts movw r2, #NO_NAME) once the model is in Entry 3, after the map: put NO_NAME back
        import kit_patch_amp as kp
        from features.metronome import NO_NAME
        b = bytearray(built[s + va - APP:s + va - APP + n])
        if owner == 'metronome' and n >= 4:
            try:
                reg, _ = kp._decode_thumb_movw(bytes(b[:4]))
            except Exception:
                return b
            if reg == 2:
                b[:4] = kp._encode_thumb_movw(2, NO_NAME)
        return b

    bad = [(hex(va), owner) for va, n, owner, sha in cave["blocks"]
           if hashlib.sha1(built[s + va - APP:s + va - APP + n]).hexdigest() != sha
           and hashlib.sha1(placed(va, n, owner)).hexdigest() != sha]
    assert not bad, bad[:10]
    assert len(cave["blocks"]) >= 50 and len(cave["modules"]) >= 10


def test_hook_targets_are_entry_points(images):  # noqa: F811
    """Every hook goes to an entry point the build placed: the start of a block p.add() put in the code cave (a chain
    stub, a feature's hand-assembled cave, the menu's dispatch) or a module symbol a feature took as an address (m['x']),
    placed by the feature that wrote the hook (a shared hook's stub: HXtra). A hook into the code patch_amp placed before
    the cave (it writes no map: NAM's caves) must at least miss the tables it relocated there.
    Not caught: a hook to another entry point of the same feature (a wrong m['x'], or a shift onto the next one).
    Counter-check (2026-12-06): one bl hook moved by 2 bytes fails here ("no entry point") while
    test_every_hook_comes_back still passes it; one moved by 0x20 hit the next of metronome.s's eight entry points and
    passed both (the gap above); one more bl moved into another feature's entry point fails here (owner)."""
    stock, built, _, cave = images
    if cave is None:
        pytest.skip("no code cave map beside the build (HX_MODULE_MAP, HXTRA_BUILT_HXF)")
    found, area = hooks(stock, built)
    entry = {b[0]: b[2] for b in cave["blocks"]}                      # address -> the feature that placed it
    for m in cave["modules"].values():
        entry.update({m["va"] + m["symbols"][s]: m["owner"] for s in m["used"]})
    writer = lambda site: next((w[2] for w in cave["writes"] if w[0] <= site < w[1]), None)  # noqa: E731
    data_end = pre_cave_data_end(built, cave["cave"])
    bad, early = [], []
    for site, kind, target in found:
        if target >= cave["cave"]:
            if target not in entry:
                bad.append((hex(site), kind, hex(target), "no entry point"))
            elif entry[target] != writer(site):
                bad.append((hex(site), kind, hex(target), f"{writer(site)}'s hook into {entry[target]}'s code"))
        elif target < data_end:
            bad.append((hex(site), kind, hex(target), "into patch_amp's relocated tables"))
        else:
            early.append(hex(target))
    assert not bad, "\n".join(map(str, bad))
    assert len(early) <= 5, ("more hooks into patch_amp's code than NAM's", early)
    print(f"{len(found)} hooks: {len(found) - len(early)} on entry points, {len(early)} into patch_amp's code")
