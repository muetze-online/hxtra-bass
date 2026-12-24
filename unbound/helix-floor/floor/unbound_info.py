"""Editor command 0x4f for HX Edit Unbound, the identify query: which firmware this is and, with the Floor's pictures, what
art is on it (on in every build; env NAM_UNBOUND_INFO=0 leaves it out).

HX Edit sums each block's DSP load from its own catalog, so the editor has to know the NAM blocks this image has and
their costs (3600 standard, 3250 with the PAIR kernel, and later the NAM Pedal block). The reply's result is a fixed
MessagePack map the build writes after the code:

    {"fmt": 1, "blocks": [[preset id, DSP cost], ...], "feat": ["mirror", "meter", ...], "ver": 1, "mf": <4096 bytes>,
     "set": <the settings table> or nil}

"set" is the on-unit settings' table (settings.py, docs/SETTINGS.md: every setting's vid, storage, range, label and
choices, its page), which the code finds when the reply begins: the module that settings.py adds starts with a
descriptor ("SETS", the blob's offset and length) right before the code fs_limits' trampoline at 0x2814ea2c jumps to.
A build without settings sends nil. HX Edit Unbound's settings panel reads it.

It is also the identify query of HX Edit Unbound's Art packs: "mf" holds the 8 sectors of the Floor's manifest
(auto/floor_manifest.py, at 0x45fff0), read from the eMMC when the command comes. The build ends the table with the key
"mf" and a bin 16 head of 4096 bytes (and counts it in the map's head); the code reads the sectors into MFBUF before the
reply begins and sends them after the table, as they are. The PC checks them (magic, length, CRC): blank sectors are "no
manifest". So HX Edit Unbound learns what art is on the Floor in one request over its own link, with no developer file. A
reply without "mf" (older builds) or no reply (stock) cannot say. Whether the Floor shows pictures at all is "art" in
`feat`. `ver` is VERSION, the HX Unbound firmware's release number for HX Edit: 1 is the first with the identify query;
it goes up only when something every build relies on changes. An optional feature never changes it: it says itself in
`feat`, so builds of different branches never disagree on what a number means. "blk" in `feat`: the build has the block
table (block_look.py, NAM_BLOCK_LOOK=1, only with the eMMC pictures, so always with "art"). "real" in `feat`: the build has a names list (NAM_NAMES, the
builder's "Show real-gear names"). (Room is short after segment 1 in the pedal + meter + Look A mixes: the module and its
table may grow by at most what tests/test_floor_emulator.py's budget check allows.)

`fmt` changes only when a key changes meaning; the editor ignores keys it does not know. Stock firmware and older
builds answer 0x4f with an error status, and the editor then falls back to its own setting. auto/floor_info.py asks
from the PC (HX Edit closed).

m4/unbound_info.s goes after segment 1's bytes (local SRAM bank 2, behind the Focus View reader and the clock-stop
wrappers when they are built in); with NAM Full in its room in the tables' hole instead (fullnam_route.info_place, local
SRAM bank 0; the code is position independent). It owns the trampoline at the editor's command registrations
(0x280ee594): it runs the screen mirror's fm_regall when the mirror is built in, else its own copy of the stock
registrations, then registers 0x4f. Assembled with zig's clang like the mirror: `python unbound_info.py --assemble`
writes m4/unbound_info.bin and checks m4/unbound_info.json (symbol offsets); `--check` verifies both without changing
them. Both also do the FN6c variant below (m4/unbound_info_fn6c.bin / .json).

FN6c variant (UI_MORE = 1 in m4/unbound_info.s; build_fn6c, stage_full.fn6c_apply_e0): ui_regall calls the word
ui_more after CMD's registration (the store's nc_register: command 0x13; 0 = none), and ui_cmd reads the table through
the word ui_tabp. The build puts the bigger table (FN6C_FEATURES, the `store` map) in the tables' hole with the rest of
the FN6c ARM tail, and pads the module to its room (NAM Full: fullnam_route.info_room), in place. table() and
build() are the base module's and do not read the FN6c switches.
"""
import json
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "m4", "unbound_info.s")
BIN = os.path.join(HERE, "m4", "unbound_info.bin")
SYMS = os.path.join(HERE, "m4", "unbound_info.json")
BIN_FN6C = os.path.join(HERE, "m4", "unbound_info_fn6c.bin")      # UI_MORE = 1
SYMS_FN6C = os.path.join(HERE, "m4", "unbound_info_fn6c.json")
VARIANTS = {(False, False): (BIN, SYMS, ""), (True, False): (BIN_FN6C, SYMS_FN6C, ".equ UI_MORE, 1\n"),
            # with_set(): a build with the settings module; its reply ends with the settings' table, "set" (UI_SET)
            (False, True): (os.path.join(HERE, "m4", "unbound_info_set.bin"), os.path.join(HERE, "m4", "unbound_info_set.json"),
                            ".equ UI_SET, 1\n"),
            (True, True): (os.path.join(HERE, "m4", "unbound_info_fn6c_set.bin"),
                           os.path.join(HERE, "m4", "unbound_info_fn6c_set.json"), ".equ UI_MORE, 1\n.equ UI_SET, 1\n")}
ENABLED = os.environ.get("NAM_UNBOUND_INFO") != "0"      # on by default; NAM_UNBOUND_INFO=0 leaves it out
CMD = 0x4f                              # stock uses 0x53; 0x50..0x52 are the mirror's
FORMAT = 1
REGALL = 0x280ee594


def with_set():
    """Whether this build has the settings module (settings.has_module): then the module (its _set variants) ends the
    reply with the settings' table, "set"; a build without it keeps the module as it is without settings."""
    import settings
    return settings.has_module()


def tail_keys():
    """The keys the module sends after the table, which the map's head counts: "mf" (its head ends the table) and, with
    the settings module, "set" (its blob for the editor, settings.py fs_desc)."""
    return 2 if with_set() else 1


MAX_TABLE = 208                         # the reply stays far below an editor message's size (the manifest adds 4 KB);
                                        # the store map's "versions" key (10 B) puts the debug twin's tables at 201..207 B
MAX_TABLE_LITE = 256                    # a table whose `store` map has the kinds marker (NAM_STORE_LITE, nam_store.STORE_KINDS:
                                        # 10 B more): its own limit, so the Full store's slot stays 208. Six NAM models on one build
                                        # (ids 380, 383, 517, 768, 516, 572; 7 B a block) with the kinds marker: 223 B in the
                                        # debug twin, 228 B with the "pair" feature too; the editor reads the table whole,
                                        # with no size limit of its own
VERSION = 1                             # the HX Unbound firmware's release number for HX Edit (1: the identify query)
MANIFEST = (0x45FFF0, 8)                # auto/floor_manifest.py SECTOR, SECTORS (m4/unbound_info.s MFSEC, MFSIZE / 512)
MFBUF = 0x29904000                      # m4/unbound_info.s: free SDRAM between Focus View's scene table and its picture cache

# Build flags reported as features (the editor shows them; only "blocks" changes what it offers). "real": built with a
# names list (NAM_NAMES is a path, not "1")
FEATURES = (("pair", "NAM_PAIR"), ("mirror", "NAM_SCREEN_MIRROR"), ("meter", "NAM_DSP_METER"),
            ("focus", "NAM_FOCUS_VIEW"), ("art", "NAM_EMMC_ART"), ("clk", "NAM_CLK_STOP"), ("irfilter", "NAM_IR_FILTER"),
            ("real", "NAM_NAMES"))
# FN6c's ARM switches, reported only by the FN6c variant's table (table_fn6c): the base table never names them.
# "store_debug" is the profile's (fn_profile): build_floor2.py --full sets NAM_STORE_DEBUG in the debug twin only, so
# the release's table has "afb", "store" and "store_emmc" (and the base table's "mirror") and no "store_debug"
FN6C_FEATURES = (("afb", "NAM_AFB"), ("store", "NAM_STORE_CMD"), ("store_emmc", "NAM_STORE_EMMC"),
                 ("store_debug", "NAM_STORE_DEBUG"))

# The addresses unbound_info.s uses, with their stock first bytes (the same ones the screen mirror checks)
STOCK = (
    (0x280ee594, "08b501f0c7ff01f003fe", "the editor's command registrations (push {r3, lr}; both replayed bl calls)"),
    (0x280ee19c, "7b280dd8", "the editor's command table setter (cmp r0, #0x7b; bhi)"),
    (0x280f77fc, "00207047", "the no-parameter check"),
    (0x280ed570, "022807d0054ba3f1", "the reply writer getter"),
    (0x280ed594, "022807d0054ba3f1", "the reply prefix length getter"),
    (0x280ed5b8, "022807d0054ba3f1", "the reply prefix getter"),
    (0x280ed5dc, "02280c4b4ff0", "the reply prefix reset"),
    (0x280ed620, "70b582b08323", "the reply map's head"),
    (0x10089148, "08b500f04df800b9", "the stream lock"),
    (0x10089168, "08b500f097f80020", "the stream unlock"),
    (0x280f0528, "034b044a", "the registrations' first call"),
    (0x280f01a4, "10b584b0", "the registrations' second call"),
    (0x280ee59e, "01f013fe", "where the registrations go on after the trampoline (bl 0x280f01c8)"),
)


def pack(value):
    """The MessagePack subset the table needs: small maps, arrays, short strings, non-negative ints, None, bools."""
    if value is None:
        return b"\xc0"
    if value is True or value is False:
        return b"\xc3" if value else b"\xc2"
    if isinstance(value, int):
        assert 0 <= value < 1 << 32, value
        return (bytes([value]) if value < 0x80 else b"\xcd" + struct.pack(">H", value) if value < 1 << 16
                else b"\xce" + struct.pack(">I", value))
    if isinstance(value, str):
        raw = value.encode("ascii")
        assert len(raw) < 32
        return bytes([0xa0 | len(raw)]) + raw
    if isinstance(value, (list, tuple)):
        assert len(value) < 16
        return bytes([0x90 | len(value)]) + b"".join(pack(v) for v in value)
    if isinstance(value, dict):
        assert len(value) < 16
        return bytes([0x80 | len(value)]) + b"".join(pack(k) + pack(v) for k, v in value.items())
    raise TypeError(type(value))


def table(blocks, env=None):
    """The reply's map. blocks: [(preset id, DSP cost), ...] of the NAM blocks this image has. It ends with the key "mf"
    and the head of its value (bin 16, 4096 bytes), which the module sends after it; the map's head counts it."""
    env = os.environ if env is None else env
    data = {"fmt": FORMAT, "blocks": [[int(pid), int(cost)] for pid, cost in blocks],
            "feat": [name for name, flag in FEATURES if env.get(flag) == "1"
                     or (name == "focus" and env.get("NAM_EMMC_ART") == "1")     # the eMMC pictures imply Focus View
                     or (name == "real" and env.get(flag))]
                    + (["blk"] if env.get("NAM_EMMC_ART") == "1" and env.get("NAM_BLOCK_LOOK") == "1" else []),
            "ver": VERSION}
    raw = pack(data)
    raw = bytes([raw[0] + tail_keys()]) + raw[1:] + mf_head()
    assert raw[0] <= 0x8F and len(raw) <= MAX_TABLE, f"the info table is {len(raw)} bytes"
    return raw


def assemble(*, check=False, update_symbols=False, fn6c=False, set_=False):
    """Assemble in temporary files; validate symbol layout before publishing (as screen_mirror.assemble).
    fn6c: the FN6c variant (UI_MORE = 1) into m4/unbound_info_fn6c.bin / .json; set_: the "set" variants (UI_SET)."""
    bin_path, syms_path, pre = VARIANTS[fn6c, set_]
    with tempfile.TemporaryDirectory() as d:
        source, obj, binary = (os.path.join(d, n) for n in ("m.s", "m.o", "m.bin"))
        with open(SRC, "rb") as f, open(source, "wb") as g:
            g.write(pre.encode("ascii") + f.read())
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
                if name.startswith("ui_"):
                    syms[name] = val
    syms = dict(sorted(syms.items()))
    expected = json.load(open(syms_path)) if os.path.isfile(syms_path) else None
    if syms != expected and (check or (expected is not None and not update_symbols)):
        raise ValueError("Assembled unbound-info symbols differ from the committed map; review before --update-symbols.")
    if check:
        with open(bin_path, "rb") as f:
            if f.read() != code:
                raise ValueError("Assembled unbound-info bytes differ from the committed binary.")
    else:
        with open(bin_path, "wb") as f:
            f.write(code)
        if syms != expected:
            with open(syms_path, "w") as f:
                json.dump(syms, f, indent=1)
    return code, syms


def load(fn6c=False, set_=None):
    bin_path, syms_path, _ = VARIANTS[fn6c, with_set() if set_ is None else set_]
    return open(bin_path, "rb").read(), json.load(open(syms_path))


def build(code_va, blocks, mirror_regall=None, env=None):
    """The module's bytes at code_va: the code, ui_impl (the mirror's fm_regall, or ui_stock), ui_len and the table."""
    code, syms = load()
    assert len(code) == syms["ui_table"], "the table must follow the code"
    assert code_va % 4 == 0
    raw = table(blocks, env)
    impl = (mirror_regall if mirror_regall is not None else code_va + syms["ui_stock"]) | 1
    out = bytearray(code)
    struct.pack_into("<II", out, syms["ui_impl"], impl, len(raw))
    assert syms["ui_len"] == syms["ui_impl"] + 4
    return bytes(out) + raw + bytes(-len(raw) % 4)


def unpack(raw):
    """pack's subset back to Python (the inverse of pack, for the build's own tables) -> (value, bytes used)."""
    raw = bytes(raw)
    t = raw[0]
    if t == 0xc0:
        return None, 1
    if t in (0xc2, 0xc3):
        return t == 0xc3, 1
    if t < 0x80:
        return t, 1
    if t == 0xcd:
        return struct.unpack(">H", raw[1:3])[0], 3
    if 0xa0 <= t < 0xc0:
        n = t & 0x1f
        return raw[1:1 + n].decode("ascii"), 1 + n
    if 0x90 <= t < 0xa0 or 0x80 <= t < 0x90:
        n, at, out = t & 0x0f, 1, []
        for _ in range(n * (2 if t < 0x90 else 1)):
            v, k = unpack(raw[at:])
            out.append(v)
            at += k
        return (dict(zip(out[::2], out[1::2])) if t < 0x90 else out), at
    raise ValueError(f"not in pack's subset: {t:#x}")


def mf_head():
    """The table's last entry: the key "mf" and the head of its value (bin 16), whose bytes the module sends after it."""
    return pack("mf") + b"\xc5" + struct.pack(">H", MANIFEST[1] * 512)


def unpack_table(raw):
    """The base table's bytes (table()) -> (blocks, feat names), checked to be exactly what table() builds from them:
    the map with "ver", then the "mf" head, which the map's head counts (pack's subset only)."""
    raw, tail = bytes(raw), mf_head()
    assert raw.endswith(tail) and 0x80 + tail_keys() <= raw[0] <= 0x8F, "the table does not end with the manifest's head"
    data, used = unpack(bytes([raw[0] - tail_keys()]) + raw[1:-len(tail)])
    assert used == len(raw) - len(tail) and isinstance(data, dict), "not one map"
    assert set(data) == {"fmt", "blocks", "feat", "ver"} and data["fmt"] == FORMAT and data["ver"] == VERSION, data
    blocks, feat = [tuple(b) for b in data["blocks"]], list(data["feat"])
    again = pack({"fmt": FORMAT, "blocks": [list(b) for b in blocks], "feat": feat, "ver": VERSION})
    assert bytes([again[0] + tail_keys()]) + again[1:] + tail == raw, "the table does not round-trip"
    return blocks, feat


def table_fn6c(blocks, feat, store=None, env=None):
    """The FN6c variant's table: the base table's blocks and feat, FN6C_FEATURES by the switches, "ver" (VERSION:
    the store says itself in the `store` map and "store" in `feat`, as any optional feature), (NAM_STORE_CMD) the `store` map (nam_store.store_table(): ints, and the two ids as hex text, which the client reads
    either way), then the "mf" head as table()'s (the module sends the manifest after the table in both variants). At
    most MAX_TABLE bytes."""
    env = os.environ if env is None else env
    data = {"fmt": FORMAT, "blocks": [[int(pid), int(cost)] for pid, cost in blocks],
            "feat": list(feat) + [name for name, flag in FN6C_FEATURES if env.get(flag) == "1"], "ver": VERSION}
    assert not ("store_debug" in data["feat"] and env.get("NAM_RELEASE") == "1"), "store_debug in a release's table"
    assert (store is not None) == (env.get("NAM_STORE_CMD") == "1"), "the store map goes with NAM_STORE_CMD"
    if store is not None:
        data["store"] = dict(store)
    raw = pack(data)
    raw = bytes([raw[0] + tail_keys()]) + raw[1:] + mf_head()
    assert raw[0] <= 0x8F
    limit = max_table(store)
    assert len(raw) <= limit, f"the FN6c info table is {len(raw)} bytes (its limit {limit})"
    return raw


def max_table(store=None):
    """The FN6c table's limit: MAX_TABLE, or MAX_TABLE_LITE when the `store` map carries the kinds marker."""
    import nam_store
    return MAX_TABLE_LITE if store and nam_store.STORE_KINDS in store else MAX_TABLE


def build_fn6c(code_va, size, impl, more, table_va, raw):
    """The FN6c variant at code_va, `size` bytes (its room, at least the module it replaces; zero padding after the
    words): ui_impl = impl (as the replaced module's), ui_more = more (| 1, or 0), ui_tabp = table_va, ui_len =
    len(raw). The table itself (raw) is the caller's to place at table_va."""
    code, syms = load(fn6c=True)
    assert len(code) == syms["ui_table"] and code_va % 4 == 0 and table_va % 4 == 0
    assert syms["ui_len"] == syms["ui_impl"] + 4 and syms["ui_more"] == syms["ui_len"] + 4 \
        and syms["ui_tabp"] == syms["ui_more"] + 4 and syms["ui_table"] == syms["ui_tabp"] + 4
    assert impl & 1 and (more == 0 or more & 1), (hex(impl), hex(more))
    out = bytearray(code)
    struct.pack_into("<4I", out, syms["ui_impl"], impl, len(raw), more, table_va)
    assert len(out) <= size, f"the FN6c info module is {len(out)} bytes, the one it replaces {size}"
    return bytes(out) + bytes(size - len(out))


def tramp(target):
    """ldr.w pc, [pc, #-0] ; .word target | 1"""
    return bytes.fromhex("5ff800f0") + struct.pack("<I", target | 1)


def check_stock(im):
    for va, want, what in STOCK:
        got = im.rd(va, len(want) // 2).hex()
        assert got == want, f"{va:#x} ({what}) is not stock: {got}"


def apply(im, code_va, blocks, mirror):
    """Write the trampoline over the registrations (after the mirror's, which it replaces: the module calls fm_regall).
    The stock bytes are checked first, on the stock image or on the mirror's trampoline."""
    syms = load()[1]
    if mirror:
        import screen_mirror
        assert im.rd(REGALL, 8) == screen_mirror.tramp(mirror[0] + mirror[2]["fm_regall"]), "the mirror's trampoline is not in place"
        check_stock_after_mirror(im)
    else:
        check_stock(im)
    im.wr(REGALL, tramp(code_va + syms["ui_regall"]))
    return (f"unbound info: {code_va:#x}; {REGALL:#x} -> ldr.w pc, [pc] ; .word {(code_va + syms['ui_regall']) | 1:#x}; "
            f"editor command 0x4f, table " + table(blocks).hex())


def check_stock_after_mirror(im):
    import bridge_port                                  # (NAM_BRIDGE_PORT: PREFIX_RESET's entry is the reply lock's b.w)
    for va, want, what in STOCK[1:]:                    # the registrations' first 8 bytes hold the mirror's trampoline
        got = bridge_port.as_stock(im, va, len(want) // 2).hex()
        assert got == want, f"{va:#x} ({what}) is not stock: {got}"


if __name__ == "__main__":
    if "--assemble" in sys.argv or "--check" in sys.argv:
        for v in (False, True):
            for w in (False, True):
                code, syms = assemble(check="--check" in sys.argv, update_symbols="--update-symbols" in sys.argv,
                                      fn6c=v, set_=w)
                print(f"{'fn6c' if v else 'base'}{' set' if w else ''}: {len(code)} bytes")
    else:
        print(__doc__)
