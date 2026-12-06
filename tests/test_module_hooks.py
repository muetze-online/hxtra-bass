"""Every hook of the full build, run in unicorn: each changed stock instruction that branches (bl, b.w) into the
module area appended to the app is executed from its site in the built image, with zeroed RAM and every call
the module makes back into the firmware answered at once with 0 (a stub). The module must come back into the
stock code without a memory fault or an endless loop: a bl hook to the instruction after the site, a b.w hook
into the code around its site. Catches a module that faults, runs off its end or into an endless loop, and one
that comes back to the wrong place, before a RAM start (Stomp) or a flash (Floor). Does NOT catch a wrong hook
target: checked by hand (2026-12-06), a bl moved by 2 or 0x20 bytes into the module still came back to its site,
as most module code ends in a return; that needs the build's module symbols.

Not covered: the module's behaviour with real firmware state (only the zero-state path runs; hooks whose path\nneeds it, an indirect call through zeroed RAM or a wait loop, are counted as not testable, at most half), the 45 changed
stock words that are not branches, and hooks the build places outside the app segment.
Needs HX_STOMP_HXF (and the build, or HXTRA_BUILT_HXF) as tests/test_firmware_tables.py."""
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
    stock, built, _ = images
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
