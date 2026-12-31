"""IR / NAM slot filter on the Floor (env NAM_IR_FILTER=1): knob 1 of an IR block steps only through User IR slots that
hold IRs, and knob 1 of a NAM block only through slots that hold NAM captures (the NAM Pedal block: pedal models).
Empty slots are skipped by both, and a block chosen on the unit starts on the first slot of its kind. HX Edit, presets
and snapshots set slots as before (not filtered). Global Settings > Unbound "IR/NAM / Slot Filter" (Off / On, default
On; settings.py) switches it on the unit: Off leaves knob 1 and new blocks stock (the class table keeps updating).

m4/ir_filter.s (position independent, 728 bytes with its tables) goes in the seg0 cave, else after segment 1. With
NAM Full (NAM_FN6A) it holds the NAM A2 Lite's id only (Full and the engine are never filtered by the slot classes: they
take their model from the store, not from knob 1's slots) and goes in the tables' hole's last bytes (stage_full.put_filter,
fullnam_route.filter_place), never after segment 1. With the store title too (NAM_STORE_TITLE: the store's name cache),
the FN6c ARM step writes the Full's id and the store's state block into the module (if_full / if_sb,
stage_full.filter_full_words): the Full's Model knob then steps only through store numbers that hold a capture, read
lock-free from the name cache's per-number words (no card access, no store call), and a new Full block settles on the
first of them; with none that way it stays; until the store's boot init ran and the cache holds every number of the
mount, it steps as stock. Presets, snapshots and HX Edit set the Model as before (not filtered). The on-unit switch
(Off) leaves the Full's knob stock too.
Six patches:
- the DSP send veneer 0x281567b0 (`ldr.w pc,[pc]; .word 0x1000dfa1`): its word names if_send, which keeps a class per
  slot from the messages every User IR load (0xf0, at boot and on import) and clear (0xf1) sends, then goes on to the
  kernel's send unchanged;
- the 8-byte window 0x2814ae30 (`add r1,sp,#0x4c; mov r0,sb; bl 0x28122a48`, the parameter step in 0x2814ad70) becomes
  `ldr.w pc,[pc]; .word if_step`: the step runs as before, then the slot knob's new value moves on to the next slot of
  the block's class in the direction of the turn (or stays when there is none);
- the model assignment stubs 0x28148a84 / 0x28148a8c (the browser; the joystick on a selected block and the editor's
  set-model command) become `ldr.w pc,[pc]; .word if_assign / if_assign1`: after
  the stock assignment, knob 1 is adjusted by a step of 0 through the knob's own path, which if_step turns into "the
  first slot of the block's class" when the block is not on one (so a new block does not start on slot 1);
- the core's assignments 0x28147dc8 / 0x28147e94 (favourites, and the editor's parameter commands, call them directly):
  their first 8 bytes become a jump to if_core / if_core7, which replay them and settle the same way after.
A capture is recognised by the header tools/nam2ir.py writes (0.5, -0.5, 3.0; word 4 = 627/1024 for a NAM Pedal model),
the same words the NAM kernel checks, so a slot the filter offers is one the block plays.

Assembled with zig's clang like the other M4 modules: `python ir_filter.py --assemble` writes m4/ir_filter.bin and
m4/ir_filter.json (and the NAM_STORE_LITE variant's m4/ir_filter_lite.bin / .json); `--check` verifies them.
NAM_STORE_LITE (the store holds Lite / Pedal captures too): the lite variant (build(ktab=...)) filters every NAM block the
store serves (Full, A2 Lite, Lite 16 / 14, Pedal) by the kind and layer class in the name cache's state byte, so the Full's
knob no longer steps onto Lite numbers; the Full store module is untouched with the switch off.
"""
import json
import os
import struct
import subprocess
import sys
import tempfile

import settings

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "m4", "ir_filter.s")
BIN = os.path.join(HERE, "m4", "ir_filter.bin")
SYMS = os.path.join(HERE, "m4", "ir_filter.json")
BIN_LITE, SYMS_LITE = BIN[:-4] + "_lite.bin", SYMS[:-5] + "_lite.json"       # the NAM_STORE_LITE variant (LITE 1; build(ktab=...))
ENABLED = os.environ.get("NAM_IR_FILTER") == "1"
# Global Settings > Unbound: the filter can be switched Off on the unit (settings.py wires it in)
SETTINGS = (settings.Setting("ir_filter.enabled", ("IR/NAM", "Slot Filter"), ("Off", "On"), default=1),)
SETTINGS_TITLE = "IR/NAM Filter"     # its page in Global Settings > Unbound

VENEER, VENEER_WORD = 0x281567B0, 0x281567B4
WINDOW, WINDOW_RET = 0x2814AE30, 0x2814AE38
ASSIGN, ASSIGN1 = 0x28148A84, 0x28148A8C       # the model assignment stubs (8 bytes each; r3 = 0 / 1)
CORE, CORE7 = 0x28147DC8, 0x28147E94           # the core's assignments (their first 8 bytes)
MAX_PIDS = 7                                  # if_pids holds 8 halfwords, the last one ends the list
MAX_KTAB = 7                                  # the lite variant's if_ktab: 8 entries {pid, kind, class mask}, a pid of 0 ends it
# The lite variant's blocks (stage_main's preset ids): pid -> (kind, class mask: bit c = layer class c, nam_store.TITLE_CLASS:
# 0 original, 1 = Lite 16, 2 = Lite 14). The NAM A2 Lite plays every Lite capture bit for bit, the Lite 16 block also the
# Lite 14 captures (its kernel plays them: drop bit 2 of its mask to restrict it to its own class), the Lite 14 its own.
KTAB = {383: (1, 0b001), 380: (2, 0b111), 516: (2, 0b110), 572: (2, 0b100), 768: (3, 0b001)}

# The stock bytes the patches replace, and the ones the module relies on (firmware 3.80.0)
STOCK = {
    VENEER: bytes.fromhex("5ff800f0a1df0010"),            # ldr.w pc, [pc, #-0] ; .word 0x1000dfa1
    WINDOW: bytes.fromhex("13a94846d7f708fe"),            # add r1, sp, #0x4c ; mov r0, sb ; bl 0x28122a48
    0x2814AE38: bytes.fromhex("b0f1000b"),                # subs.w fp, r0, #0: where if_step comes back
    0x2814AE80: bytes.fromhex("9df88820"),                # ldrb.w r2, [sp, #0x88]: the category the stock code reads
    0x2814B032: bytes.fromhex("9df88920"),                # ldrb.w r2, [sp, #0x89]: the subcategory (Dual IR)
    0x2814AD78: bytes.fromhex("0793"),                    # str r3, [sp, #0x1c]: the step, read by if_step
    ASSIGN: bytes.fromhex("0023fff73fbf00bf"),            # movs r3, #0 ; b.w 0x28148908 ; nop
    ASSIGN1: bytes.fromhex("0123fff73bbf00bf"),           # movs r3, #1 ; b.w 0x28148908 ; nop
    CORE: bytes.fromhex("f0b585b000230446"),              # push {r4-r7, lr} ; sub sp, #0x14 ; movs r3, #0 ; mov r4, r0
    CORE7: bytes.fromhex("2de9f04188b00027"),             # push.w {r4-r8, lr} ; sub sp, #0x20 ; movs r7, #0
    0x28148908: bytes.fromhex("2de9f043"),                # push.w {r4-r9, lr}: the assignment's body
    0x2814B134: bytes.fromhex("2de9f047"),                # push.w {r4-sl, lr}: the knob's parameter adjust
}


def assemble(*, check=False, update_symbols=False, source=None, lite=False):
    """Assemble in temporary files; validate the symbol layout before publishing (as unbound_info.assemble). source:
    the .s text to assemble instead of the file (test_ir_filter's mutants): (code, syms), nothing written or compared.
    lite: the NAM_STORE_LITE variant (LITE 1: m4/ir_filter_lite.bin / .json)."""
    text = source
    pbin, psyms = (BIN_LITE, SYMS_LITE) if lite else (BIN, SYMS)
    with tempfile.TemporaryDirectory() as d:
        source, obj, binary = (os.path.join(d, n) for n in ("m.s", "m.o", "m.bin"))
        with open(SRC, "rb") as f, open(source, "wb") as g:
            g.write((b".equ LITE, 1\n" if lite else b"") + (f.read() if text is None else text.encode("ascii")))
        zig = [sys.executable, "-m", "ziglang"]
        import zig_env
        env = zig_env.zig_env(os.path.join(d, "local-cache"))
        subprocess.run(zig + ["cc", "-target", "thumb-freestanding-eabi", "-mcpu=cortex_m4", "-c", source, "-o", obj],
                       check=True, timeout=300, env=env)
        subprocess.run(zig + ["objcopy", "-O", "binary", "-j", ".text", obj, binary], check=True, timeout=300, env=env)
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
                if name in ("if_send", "if_step", "if_assign", "if_assign1", "if_core", "if_core7", "if_pids", "if_pedal",
                            "if_cls", "if_on", "if_fld", "if_full", "if_sb", "if_ktab"):
                    syms[name] = val
    syms = dict(sorted(syms.items()))
    if text is not None:
        return code, syms
    expected = json.load(open(psyms)) if os.path.isfile(psyms) else None
    if syms != expected and (check or (expected is not None and not update_symbols)):
        raise ValueError("Assembled ir_filter symbols differ from the committed map; review before --update-symbols.")
    if check:
        with open(pbin, "rb") as f:
            if f.read() != code:
                raise ValueError("Assembled ir_filter bytes differ from the committed binary.")
    else:
        with open(pbin, "wb") as f:
            f.write(code)
        if syms != expected:
            with open(psyms, "w") as f:
                json.dump(syms, f, indent=1)
    return code, syms


def load(lite=False):
    return open(BIN_LITE if lite else BIN, "rb").read(), json.load(open(SYMS_LITE if lite else SYMS))


# The store's values the Full's branch uses (m4/ir_filter.s's .equ lines: the module has no generated preamble, so
# build() checks them against nam_store whenever it writes if_sb)
STORE_EQU = ("SB_MAGIC_V", "SB_TREADY", "T_OFF", "T_SHIFT", "T_TAG", "NCAP", "T_KSHIFT", "T_CSHIFT")


def store_constants():
    """{name: value} of STORE_EQU as m4/ir_filter.s defines them."""
    out = {}
    for line in open(SRC, encoding="ascii"):
        p = line.split("@")[0].split()
        if len(p) == 3 and p[0] == ".equ" and p[1].rstrip(",") in STORE_EQU:
            out[p[1].rstrip(",")] = int(p[2], 0)
    return out


def check_store_constants():
    """STORE_EQU in m4/ir_filter.s == nam_store's values (asserted); returns them."""
    import nam_store as NS
    want = {"SB_MAGIC_V": NS.FN6C_MAGIC, "SB_TREADY": NS.SB_OFF["TREADY"], "T_OFF": NS.TITLE_OFF,
            "T_SHIFT": NS.TITLE_ENTRY.bit_length() - 1, "T_TAG": NS.TITLE_TAG, "NCAP": NS.NCAP,
            "T_KSHIFT": NS.TITLE_KIND_SHIFT, "T_CSHIFT": NS.TITLE_CLASS_SHIFT}
    assert 1 << want["T_SHIFT"] == NS.TITLE_ENTRY and NS.SB_OFF["MAGIC"] == 0 and NS.LO == 1
    assert all(NS.TITLE_STATE[k] & 1 for k in ("NAMED", "NONAME")) and not NS.TITLE_STATE["EMPTY"] & 1, \
        "the Full's filled test is state bit 0"
    got = store_constants()
    assert got == want, f"m4/ir_filter.s's store values {got} are not nam_store's {want}"
    return got



# The room NAM Full and the capture store keep for the filter at the tables' hole's end, whether or not the build has
# it: the filter's size (base, lite). A build without the settings module has no filter and keeps these rooms, the
# filter's size before its switch moved into a pack word, so such builds are byte for byte what they were.
ROOM_WITHOUT_SETTINGS = (728, 752)


def room(lite):
    """The filter's room, word aligned: its size in a build with the settings module, else ROOM_WITHOUT_SETTINGS."""
    import settings
    if not settings.has_module():
        return ROOM_WITHOUT_SETTINGS[bool(lite)]
    return (len(load(lite)[0]) + 3) & ~3


def switch_words(c, syms):
    """The switch's words in the module: its pack word's value address and its field (settings.py), read lock-free."""
    s, p = SETTINGS[0], settings.registry(SETTINGS[0].key)
    struct.pack_into("<I", c, syms["if_on"], settings.RECORDS + settings.RECORD * p.word + settings.VALUE)
    struct.pack_into("<6B", c, syms["if_fld"], p.lsb, (1 << p.width) - 1, s.default - s.min, s.min, s.max, s.default)

def build(nam_pids, pedal_pid=0, full_pid=0, sb=0, *, ktab=None):
    """The module's bytes with its preset ids written: nam_pids the NAM capture blocks (NAM A2 Lite and the NAM Lite n
    blocks), pedal_pid the NAM Pedal block (0 when the build has none); full_pid and sb (both or neither) the NAM Full
    block's id and the captures store's state block (nam_store.SB), whose name cache steps the Full's Model knob.
    ktab (NAM_STORE_LITE: {pid: (kind, class mask)} or a list of pids from KTAB; needs sb): the lite variant's bytes
    instead, every listed NAM block stepping only through the store numbers of its kind and classes (nam_pids,
    pedal_pid and full_pid are not used: pass [] / 0). Returns (code, syms)."""
    if ktab is not None:
        assert not nam_pids and not pedal_pid and not full_pid, \
            f"ir_filter.build: with ktab (the lite variant) nam_pids, pedal_pid and full_pid are not used: pass [] / 0 ({nam_pids}, {pedal_pid}, {full_pid})"
        return _build_lite(ktab, sb)
    code, syms = load()
    assert 1 <= len(nam_pids) <= MAX_PIDS and all(0 < p < 0x10000 for p in nam_pids), nam_pids
    assert 0 <= pedal_pid < 0x10000 and pedal_pid not in nam_pids
    assert (full_pid == 0) == (sb == 0), "the Full's id and the store's state block go together"
    assert 0 <= full_pid < 0x10000 and (full_pid == 0 or (full_pid not in nam_pids and full_pid != pedal_pid))
    assert syms["if_cls"] + 128 == len(code), "the class table is the module's last 128 bytes"
    assert syms["if_full"] == syms["if_pedal"] + 2 and syms["if_sb"] % 4 == 0
    c = bytearray(code)
    struct.pack_into("<H", c, syms["if_pedal"], pedal_pid)
    switch_words(c, syms)
    struct.pack_into("<%dH" % (MAX_PIDS + 1), c, syms["if_pids"], *(list(nam_pids) + [0] * (MAX_PIDS + 1 - len(nam_pids))))
    if sb:
        check_store_constants()
        assert sb % 4 == 0
        struct.pack_into("<H", c, syms["if_full"], full_pid)
        struct.pack_into("<I", c, syms["if_sb"], sb)
    return bytes(c), syms


def _build_lite(ktab, sb):
    if not isinstance(ktab, dict):
        unknown = [p for p in ktab if p not in KTAB]
        assert not unknown, f"ir_filter: pids {unknown} are not in KTAB {sorted(KTAB)} (pass a {{pid: (kind, mask)}} dict for others)"
    kt = {p: KTAB[p] for p in ktab} if not isinstance(ktab, dict) else dict(ktab)
    assert 1 <= len(kt) <= MAX_KTAB and sb and sb % 4 == 0, (kt, sb)
    for p, (kind, mask) in kt.items():
        assert 0 < p < 0x10000 and kind in (1, 2, 3) and 0 < mask < 8, (p, kind, mask)
    code, syms = load(lite=True)
    assert syms["if_cls"] + 128 == len(code) and syms["if_ktab"] % 4 == 0 and syms["if_sb"] % 4 == 0
    assert "if_pedal" not in syms and "if_full" not in syms and "if_pids" not in syms
    check_store_constants()
    c = bytearray(code)
    switch_words(c, syms)
    for i, (p, (kind, mask)) in enumerate(kt.items()):
        struct.pack_into("<HBB", c, syms["if_ktab"] + 4 * i, p, kind, mask)
    struct.pack_into("<I", c, syms["if_sb"], sb)
    return bytes(c), syms


def site_patches(base, syms):
    """{address: bytes} for the two patches, with the module at `base` (word aligned)."""
    assert base % 4 == 0
    return {
        VENEER: STOCK[VENEER][:4] + struct.pack("<I", (base + syms["if_send"]) | 1),
        WINDOW: bytes.fromhex("dff800f0") + struct.pack("<I", (base + syms["if_step"]) | 1),
        ASSIGN: bytes.fromhex("dff800f0") + struct.pack("<I", (base + syms["if_assign"]) | 1),
        ASSIGN1: bytes.fromhex("dff800f0") + struct.pack("<I", (base + syms["if_assign1"]) | 1),
        CORE: bytes.fromhex("dff800f0") + struct.pack("<I", (base + syms["if_core"]) | 1),
        CORE7: bytes.fromhex("dff800f0") + struct.pack("<I", (base + syms["if_core7"]) | 1),
    }


def apply(im, base, syms):
    """Check the stock bytes and write the two patches into an Image (stage_main.Image); returns a log line."""
    for va, want in STOCK.items():
        assert im.rd(va, len(want)) == want, f"IR filter: {va:#x} is not stock: {im.rd(va, len(want)).hex()}"
    for va, b in site_patches(base, syms).items():
        im.wr(va, b)
    return (f"IR/NAM slot filter: module {base:#x} (class table {base + syms['if_cls']:#x}); veneer {VENEER:#x} -> "
            f"if_send, window {WINDOW:#x} -> if_step, model assignment {ASSIGN:#x} / {ASSIGN1:#x} -> if_assign / if_assign1, "
            f"core assignment {CORE:#x} / {CORE7:#x} -> if_core / if_core7")


if __name__ == "__main__":
    if "--assemble" in sys.argv or "--check" in sys.argv:
        for lite in (False, True):          # the Full store module and the NAM_STORE_LITE variant
            code, syms = assemble(check="--check" in sys.argv, update_symbols="--update-symbols" in sys.argv, lite=lite)
            print(f"{'lite ' if lite else ''}{len(code)} bytes; {syms}")
    else:
        sys.exit(__doc__)
