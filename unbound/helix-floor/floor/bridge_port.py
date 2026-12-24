"""NAM_BRIDGE_PORT=1 (off by default): a second editor port, 0x03F1, for HX Edit Unbound's link bridge.

m4/bridge_port.s builds a second copy of the stock editor server, bound to port 0x03F1 with its own task, so a second
program on the PC (the editor's link bridge, hx-edit-unbound docs/LINK_SHARING.md) can open its own editor stream while
HX Edit holds 0x03ED. See helix-floor/docs/BRIDGE_PORT.md for the design, the costs and the risks.

The module goes into the unused copy of the DSP program at the start of segment 2 (FINDINGS.md, "Where the relocated
tables go"), at BASE: the code, then REGION bytes of data the build leaves as zeros. The boot's bl 0x280e9080 at SITE
becomes bl bp_init, and the reply lock (BRIDGE_PORT.md, "The reply lock") patches 12 stock sites of the editor's reply
code (REPLY_FUNCS, PREFIX_RESET, VT_FLUSH, UNLOCK_SITES), so two sessions' replies are built one at a time. No other
module touches those sites, so it combines with every other option.

usage: python bridge_port.py --assemble [--update-symbols] | --check
"""
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "m4", "bridge_port.s")
BIN = os.path.join(HERE, "m4", "bridge_port.bin")
SYMS = os.path.join(HERE, "m4", "bridge_port.json")
ENABLED = os.environ.get("NAM_BRIDGE_PORT") == "1"

BASE = 0x28078000                       # m4/bridge_port.s BASE: inside the Entry 2 copy (0x28000000..0x2807bdc0)
REGION = (BASE, BASE + 0x2800)          # code 0x400 at most, data to BASE + 0x2410 (the stack's end), rounded up
STATE = BASE + 0x498                    # m4/bridge_port.s BP_STATE (a word a read-only RAM peek can check)
PORT = 0x03F1
SITE = 0x28115982                       # the boot's bl 0x280e9080 (the editor server's init)
TASKS, TASK_SLOTS, MIN_FREE = 0x10086280, 40, 2
STATES = {0: "not run", 1: "port 0x03F1 up", 2: "stock's editor init failed (nothing added)",
          3: "fewer than 2 free task slots (nothing added)", 0x81: "port constructor failed", 0x82: "bind failed",
          0x83: "listen failed", 0x84: "task creation failed"}
REGION_MD5 = "9b268e13e6ee8c382b7c361c94b15726"   # the stock bytes of REGION (part of the DSP program copy), 3.80.0

# The stock bytes the module rests on (checked before anything is written)
STOCK = (
    (SITE - 2, "3068d3f77dfb", "the boot's ldr r0, [r6]; bl 0x280e9080"),
    (0x280e9080, "30b5334d334a344b", "the editor server's init (push {r4, r5, lr}; ldr r5, =0x281bb7d0; ...)"),
    (0x280e9154, "1590", "(its literal 0x280e9015, the select callback: low half)"),
    (0x280e90d4, "ed21", "its bind of 0xed (movs r1, #0xed)"),
    (0x280e90ee, "4ff4c0531a4a1a48", "its task: stack size 0x1800, stack and entry literals"),
    (0x280e90f8, "1921", "its task's priority (movs r1, #0x19)"),
    (0x2810b7f4, "2de9f843", "MsgStreamPort's constructor"),
    (0x280e9e10, "70b50446", "the generic server task"),
    (0x280e9014, "2de9f843", "the select-service callback"),
    (0x280e8ff4, "7047", "the after-close callback (bx lr)"),
    (0x28156770, "5ff800f0b58c0810", "the task creator's veneer (ldr.w pc, [pc]; .word 0x10088cb5)"),
    (0x10088cd2, "174b", "the task creator's table literal (ldr r3, =0x10086280)"),
    (0x10088ce2, "bcf1280f", "its slot count (cmp.w ip, #0x28)"),
    (0x10088ce8, "def81440e207", "its used-slot test (ldr.w r4, [lr, #0x14]; lsls r2, r4, #31)"),
    (0x10088d30, "80620810", "(the literal 0x10086280)"),
    (0x280e9bac, "d7f8e8111e690e40", "the session's mask test (ldr.w r1, [r7, #0x1e8]; ldr r6, [r3, #0x10]; ands)"),
)
# The editor init's calls, which bp_init repeats for its port: (va of the bl, target)
INIT_CALLS = ((0x280e9094, 0x280f7a5c), (0x280e90b0, 0x2810b7f4), (0x280e90c4, 0x2810bd10), (0x280e90ce, 0x2810bca0),
              (0x280e90da, 0x2810b8fc), (0x280e90e6, 0x2810b944), (0x280e90fa, 0x28156770), (0x280e9102, 0x28156ac8))
SERVICE_TABLE = 0x280f7a64
# Stock's service table: (handler, open, buffer, size, mask). The module's copy changes the buffers of 0 and 6.
SERVICES = ((0x280b1b09, 0, 0x281d4e5c, 8, 0xed), (0x280eac15, 0, 0x281d4ea4, 0x400, 0xef),
            (0x280ee2a9, 0, 0x281d52a4, 0x400, 0xef), (0x280e9385, 0x280e9375, 0x281d4e1c, 0x40, 0xef),
            (0x280eb595, 0, 0x281d56a4, 0x40, 0xf0), (0x280e916d, 0x280e9175, 0x281d4e64, 0x40, 0xef),
            (0x280ee2a9, 0, 0x281d4c1c, 0x200, 0xed))
MASK = 0x12

# The reply lock (helix-floor/docs/BRIDGE_PORT.md, "The reply lock"): stock builds every service-6 reply's head in one
# static buffer (0x281c919c, counted at 0x281c9120), which two sessions replying at once mix. The sites it patches:
REPLY_FUNCS = (  # (va, stock first instruction, the module's entry, what): becomes b.w entry
    (0x280ed704, "2de9f047", "bp_r704", "the streamed reply (push.w {r4-r10, lr})"),
    (0x280ed960, "2de9f04f", "bp_r960", "the reply (push.w {r4-r11, lr})"),
    (0x280edbc4, "2de9f047", "bp_rbc4", "the plain ack (push.w {r4-r10, lr})"),
    (0x280ede04, "2de9f04f", "bp_re04", "the multi-part reply (push.w {r4-r11, lr})"))
PREFIX_RESET = 0x280ed5dc               # cmp r0, #2; ldr r3, [pc, #0x30] (=0x281c9114): becomes b.w bp_reset
VT_FLUSH = 0x2810be44                   # MsgStreamPort's vtable (0x2810be38) +0xc, 0x2810b059: becomes bp_flush
UNLOCK_SITES = (0x280f3bd0, 0x280f4432, 0x280f4480, 0x280f44ba, 0x280f44d2, 0x280f44fe)   # bl 0x281569f8 -> bp_unlock_end
PREFIX_USERS = (0x280f3b52, 0x280f439a)  # the two stock bl PREFIX_RESET, in 0x280f3a98 and 0x280f42f0
HOOKS = ("bp_r704", "bp_r960", "bp_rbc4", "bp_re04", "bp_reset", "bp_flush", "bp_unlock_end")
# Code the reply lock's reasoning rests on, hashed whole: every stock user of the head buffers (0x280ed460..0x280ee19c:
# the encoder, the accessors, the reply functions) and the two stock functions that use PREFIX_RESET
STOCK_CODE = ((0x280ed460, 0x280ee19c, "32ab78917ce21a91", "the editor's reply code (every user of the head buffers)"),
              (0x280f3a98, 0x280f3cbc, "144a732dcab30d60", "a stock reply through PREFIX_RESET (0x280f3a98)"),
              (0x280f42f0, 0x280f451c, "0f6602a571b33a4a", "a stock reply through PREFIX_RESET (0x280f42f0)"))
STOCK_LOCK = (
    (0x281567e0, "5ff800f049910810", "the RTOS lock's veneer (ldr.w pc, [pc]; .word 0x10089149)"),
    (0x281569f8, "5ff800f069910810", "the RTOS unlock's veneer (.word 0x10089169)"),
    (0x281569a8, "5ff800f0b5960810", "the running task's veneer (.word 0x100896b5)"),
    (0x2810b8e8, "38be1028", "MsgStreamPort's constructor's vtable literal (0x2810be38)"),
    (0x2810be38, "55aa102829a910288dab102859b01028", "MsgStreamPort's vtable: read, write, ?, flush 0x2810b059"),
    (0x280ed610, "14911c28", "PREFIX_RESET's literal 0x281c9114 (the heads' counters)"),
)


def bl(at, target):
    """Thumb-2 BL at `at` to `target` (both even)."""
    off = target - (at + 4)
    assert -(1 << 24) <= off < (1 << 24) and off % 2 == 0, f"bl {at:#x} -> {target:#x} out of range"
    s = (off >> 24) & 1
    i1, i2 = (off >> 23) & 1, (off >> 22) & 1
    j1, j2 = (1 - i1) ^ s, (1 - i2) ^ s
    hi = 0xF000 | (s << 10) | ((off >> 12) & 0x3FF)
    lo = 0xD000 | (j1 << 13) | (j2 << 11) | ((off >> 1) & 0x7FF)
    return struct.pack("<HH", hi, lo)


def bw(at, target):
    """Thumb-2 B.W at `at` to `target`."""
    hi, lo = struct.unpack("<HH", bl(at, target))
    return struct.pack("<HH", hi, lo & ~0x4000)


def bl_target(at, raw):
    hi, lo = struct.unpack("<HH", raw)
    assert hi & 0xF800 == 0xF000 and lo & 0xD000 == 0xD000, f"not a bl at {at:#x}: {raw.hex()}"
    s = (hi >> 10) & 1
    j1, j2 = (lo >> 13) & 1, (lo >> 11) & 1
    i1, i2 = 1 - (j1 ^ s), 1 - (j2 ^ s)
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((hi & 0x3FF) << 12) | ((lo & 0x7FF) << 1)
    off -= (1 << 25) if s else 0
    return at + 4 + off


def assemble(*, check=False, update_symbols=False):
    """Assemble in temporary files (as unbound_info.assemble); --check compares with the committed binary and map."""
    with tempfile.TemporaryDirectory() as d:
        source, obj, binary = (os.path.join(d, n) for n in ("m.s", "m.o", "m.bin"))
        with open(SRC, "rb") as f, open(source, "wb") as g:
            g.write(f.read())
        zig = [sys.executable, "-m", "ziglang"]
        env = dict(os.environ, ZIG_LOCAL_CACHE_DIR=os.path.join(d, "local-cache"),
                   ZIG_GLOBAL_CACHE_DIR=os.path.join(d, "global-cache"))
        subprocess.run(zig + ["cc", "-target", "thumb-freestanding-eabi", "-mcpu=cortex_m4", "-c", source, "-o", obj],
                       check=True, timeout=60, env=env)
        subprocess.run(zig + ["objcopy", "-O", "binary", "-j", ".text", obj, binary], check=True, timeout=60, env=env)
        with open(obj, "rb") as f:
            b = f.read()
        with open(binary, "rb") as f:
            code = f.read()
    shoff, = struct.unpack_from("<I", b, 0x20)
    ent, num, _ = struct.unpack_from("<HHH", b, 0x2e)
    secs = [struct.unpack_from("<10I", b, shoff + i * ent) for i in range(num)]
    syms = {}
    for s in secs:
        if s[1] == 2:                                   # SHT_SYMTAB
            st = secs[s[6]]
            for i in range(s[5] // 16):
                nm, val, *_ = struct.unpack_from("<IIIBBH", b, s[4] + 16 * i)
                name = b[st[4] + nm:].split(b"\0")[0].decode()
                if name in ("bp_init", "bp_end") + tuple(HOOKS):
                    syms[name] = val
    syms = dict(sorted(syms.items()))
    assert syms.get("bp_init") == 0 and syms["bp_end"] == len(code) and len(code) <= 0x400, (syms, len(code))
    expected = json.load(open(SYMS)) if os.path.isfile(SYMS) else None
    if syms != expected and (check or (expected is not None and not update_symbols)):
        raise ValueError("Assembled bridge-port symbols differ from the committed map; review before --update-symbols.")
    if check:
        with open(BIN, "rb") as f:
            if f.read() != code:
                raise ValueError("Assembled bridge-port bytes differ from the committed binary.")
    else:
        with open(BIN, "wb") as f:
            f.write(code)
        if syms != expected:
            with open(SYMS, "w") as f:
                json.dump(syms, f, indent=1)
    return code, syms


def load():
    return open(BIN, "rb").read(), json.load(open(SYMS))


def check_stock(im):
    """The stock bytes the module rests on: sites, the editor init's calls, the service table."""
    for va, want, what in STOCK:
        if want:
            got = im.rd(va, len(want) // 2).hex()
            assert got == want, f"{va:#x} ({what}) is not stock: {got}"
    for at, target in INIT_CALLS:
        assert bl_target(at, im.rd(at, 4)) == target, f"the editor init's call at {at:#x} is not bl {target:#x}"
    assert bl_target(SITE, im.rd(SITE, 4)) == 0x280e9080, "the boot's call of the editor init"
    got = [struct.unpack("<5I", im.rd(SERVICE_TABLE + 20 * i, 20)) for i in range(7)]
    assert got == [tuple(e) for e in SERVICES], "the service table is not stock 3.80"
    assert all(not (e[4] & MASK) == (e[4] == 0xed) for e in SERVICES), "MASK must let exactly the 0xed services through"
    for va, end, want, what in STOCK_CODE:
        assert hashlib.sha256(im.rd(va, end - va)).hexdigest()[:16] == want, f"{va:#x} ({what}) is not stock 3.80"
    for va, want, what in STOCK_LOCK:
        assert im.rd(va, len(want) // 2).hex() == want, f"{va:#x} ({what}) is not stock: {im.rd(va, len(want) // 2).hex()}"
    for va, want, _, what in REPLY_FUNCS:
        assert im.rd(va, 4).hex() == want, f"{va:#x} ({what}) is not stock"
    assert im.rd(PREFIX_RESET, 4).hex() == "02280c4b", "PREFIX_RESET's first instructions are not stock"
    for va in PREFIX_USERS:
        assert bl_target(va, im.rd(va, 4)) == PREFIX_RESET, f"{va:#x} is not bl PREFIX_RESET"
    for va in UNLOCK_SITES:
        assert bl_target(va, im.rd(va, 4)) == 0x281569f8, f"{va:#x} is not bl 0x281569f8 (the RTOS unlock's veneer)"


def region_md5(im):
    return hashlib.md5(im.rd(REGION[0], REGION[1] - REGION[0])).hexdigest()


def apply(im):
    """Check the stock bytes and that REGION still holds the stock DSP-program copy, then write the module (code, then
    zeros to the region's end) and the bl at SITE. Returns a log line."""
    check_stock(im)
    assert region_md5(im) == REGION_MD5, "the bridge port's region is not the stock DSP-program copy (another module?)"
    code, syms = load()
    im.wr(REGION[0], code + bytes(REGION[1] - REGION[0] - len(code)))
    im.wr(SITE, bl(SITE, BASE + syms["bp_init"]))
    for va, at, want in patches(syms):
        im.wr(va, want)
    return (f"bridge port: {len(code)} B at {BASE:#x}, data to {REGION[1]:#x} (zeros); {SITE:#x} -> bl {BASE:#x} "
            f"(stock's editor init, then a second editor server on port {PORT:#06x}); the reply lock: "
            f"{len(patches(syms))} sites")


def patches(syms):
    """The reply lock's patches: [(va, the module's entry, the bytes written)]."""
    out = [(va, BASE + syms[e], bw(va, BASE + syms[e])) for va, _, e, _ in REPLY_FUNCS]
    out.append((PREFIX_RESET, BASE + syms["bp_reset"], bw(PREFIX_RESET, BASE + syms["bp_reset"])))
    out.append((VT_FLUSH, BASE + syms["bp_flush"], struct.pack("<I", (BASE + syms["bp_flush"]) | 1)))
    out += [(va, BASE + syms["bp_unlock_end"], bl(va, BASE + syms["bp_unlock_end"])) for va in UNLOCK_SITES]
    return out


def site_stock():
    """{va: the stock bytes} of every site the module writes (the boot's call, the reply lock's 12)."""
    out = {SITE: bl(SITE, 0x280e9080), PREFIX_RESET: bytes.fromhex("02280c4b"), VT_FLUSH: struct.pack("<I", 0x2810b059)}
    out.update({va: bytes.fromhex(want) for va, want, _, _ in REPLY_FUNCS})
    out.update({va: bl(va, 0x281569f8) for va in UNLOCK_SITES})
    return out


def as_stock(im, va, n):
    """im's n bytes at va, with the module's sites read as their stock bytes when the image has the module as built
    (verify): another module's stock check that runs on an image built with the bridge port (the captures store's
    and the info module's, after stage_main) checks the stock code around the sites. The patched functions still run
    their stock code, under the reply lock. Without the module (or with anything else at a site) the bytes as they are."""
    got = bytearray(im.rd(va, n))
    sites = {s: b for s, b in site_stock().items() if s < va + n and va < s + len(b)}
    if not sites:
        return bytes(got)
    try:
        verify(im)
    except AssertionError:
        return bytes(got)
    for s, b in sites.items():
        for i, x in enumerate(b):
            if va <= s + i < va + n:
                got[s + i - va] = x
    return bytes(got)


def verify(im):
    code, syms = load()
    assert im.rd(REGION[0], len(code)) == code, "bridge port code"
    assert not any(im.rd(REGION[0] + len(code), REGION[1] - REGION[0] - len(code))), "bridge port data is not zeros"
    assert im.rd(SITE, 4) == bl(SITE, BASE + syms["bp_init"]), "bridge port call site"
    for va, _, want in patches(syms):
        assert im.rd(va, len(want)) == want, f"bridge port reply lock site {va:#x}"
    return "bridge port: code, zeroed data, the boot's call and the reply lock's sites as built"


if __name__ == "__main__":
    if "--assemble" in sys.argv or "--check" in sys.argv:
        code, syms = assemble(check="--check" in sys.argv, update_symbols="--update-symbols" in sys.argv)
        print(f"{len(code)} bytes; {syms}")
    else:
        print(__doc__)
