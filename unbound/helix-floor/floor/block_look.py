"""Per-block looks on Focus View, built in with the Focus View reader (NAM_EMMC_ART=1) when env NAM_BLOCK_LOOK=1 (off by
default: the browser builder's "Live look (preview)" toggle turns it on, with the bridge port, bridge_port.py).

The block table (docs/PICTURE_STORE.md "The block table"): "in stored preset P, the block with model M (a NAM block: its
capture slot) shows background B and picture X". 6 sectors on the card at BL_SEC, between the Art packs manifest and the
scene table, read once a boot into BLT (free SDRAM after the scene table's copy). The order on Focus View, last wins:
the model's slot, the preset's scene (the scene table), the block's entry.

m4/block_look.s is its own small module: the Focus module (m4/focus_emmc.s) keeps its bytes and layout but for two of its
instructions, which the build points here (`patches`):
  fe_bg's `bl fe_stored` (at FE_STORED_CALL) -> `bl fe_choose`, and
  fe_img's `movw r1, #0xffff` at fe_nonam (at FE_PICK_SITE) -> `bl fe_pick`.
Without this module the Focus module is byte for byte as before. stage_main.py puts the module in the seg0 cave when it
fits (the pedal + meter mixes: 952 bytes free there), else after segment 1 behind the other modules (the meter mixes
without the pedal: 16 bytes of cave, 1,600 after segment 1). The editor tells this firmware by the identify query's
`ver` (unbound_info.VERSION 2) with "art" in `feat`.

Assembled with zig's clang: `python block_look.py --assemble` writes m4/block_look.bin and m4/block_look.json (symbol
offsets); `--check` verifies both. Emulator test: test_block_look.py.
"""
import json
import os
import struct
import subprocess
import sys
import tempfile

import focus_emmc

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "m4", "block_look.s")
BIN = os.path.join(HERE, "m4", "block_look.bin")
SYMS = os.path.join(HERE, "m4", "block_look.json")
ENABLED = focus_emmc.ENABLED and os.environ.get("NAM_BLOCK_LOOK") == "1"
BLT = 0x29902400                    # the table's copy in SDRAM (m4/block_look.s)
BL_SEC, BL_SECS = 0x45FFF8, 6       # on the card
MAGIC = b"HXBL"
FORMAT = 1
MAX = 383                           # (6 * 512 - 8) // 8
EMPTY_KEY = 0xFFFFFFFF
NO_SCENE, MODEL_SCENE, NO_PICTURE = 0xFF, 0xFE, 0xFFFF
NAM_WHO = 0x8000                    # who = NAM_WHO | capture slot (1..128)
# The two instructions of the Focus module (m4/focus_emmc.bin, offsets) the build points here, with their bytes
FE_STORED = 0x782                   # fe_stored
FE_NAM_SLOT = (0x4C4, bytes.fromhex("70b588b0"))       # nam_slot: push {r4-r6, lr}; sub sp, #0x20 (this module calls it)
FE_STORED_CALL = (0x6EA, bytes.fromhex("00f04af8"))    # fe_bg: bl fe_stored (after `ldrb r6, [r1, r0]`)
FE_PICK_SITE = (0x62C, bytes.fromhex("4ff6ff71"))      # fe_img, fe_nonam: movw r1, #0xffff (after `it ne; movne r9, r1`)


def assemble(*, check=False):
    """Assemble m4/block_look.s; check=True only compares with the committed .bin and .json."""
    with tempfile.TemporaryDirectory() as d:
        obj, binary = os.path.join(d, "m.o"), os.path.join(d, "m.bin")
        zig = [sys.executable, "-m", "ziglang"]
        env = dict(os.environ, ZIG_LOCAL_CACHE_DIR=os.path.join(d, "lc"), ZIG_GLOBAL_CACHE_DIR=os.path.join(d, "gc"))
        subprocess.run(zig + ["cc", "-target", "thumb-freestanding-eabi", "-mcpu=cortex_m4", "-c", SRC, "-o", obj],
                       check=True, timeout=60, env=env)
        subprocess.run(zig + ["objcopy", "-O", "binary", "-j", ".text", obj, binary], check=True, timeout=60, env=env)
        b = open(obj, "rb").read()
        code = open(binary, "rb").read()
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
                if name in ("fe_choose", "fe_pick", "bl_stored", "bl_namslot", "bl_state"):
                    syms[name] = val & ~1
    syms = dict(sorted(syms.items()))
    if check:
        if open(BIN, "rb").read() != code or json.load(open(SYMS)) != syms:
            raise ValueError("Assembled block_look bytes or symbols differ from the committed ones.")
    else:
        open(BIN, "wb").write(code)
        with open(SYMS, "w") as f:
            json.dump(syms, f, indent=1)
    return code, syms


def load():
    """(code, symbols) as committed."""
    return open(BIN, "rb").read(), json.load(open(SYMS))


def build(base, focus_va=focus_emmc.VA):
    """The module for `base`, with fe_stored's and nam_slot's addresses (the Focus module at focus_va) in its first words."""
    code, syms = load()
    out = bytearray(code)
    struct.pack_into("<I", out, syms["bl_stored"], (focus_va + FE_STORED) | 1)
    struct.pack_into("<I", out, syms["bl_namslot"], (focus_va + FE_NAM_SLOT[0]) | 1)
    return bytes(out)


def patches(base, focus_va=focus_emmc.VA, focus_code=None):
    """{offset in the Focus module: bytes}: its two instructions pointed at this module (at base). focus_code: checked to
    hold the stock instructions there."""
    _, syms = load()
    if focus_code is not None:
        for off, want in (FE_STORED_CALL, FE_PICK_SITE, FE_NAM_SLOT):
            assert focus_code[off:off + 4] == want, f"focus_emmc {off:#x} is not {want.hex()}: {focus_code[off:off + 4].hex()}"
        assert focus_emmc.decode_bl(focus_va + FE_STORED_CALL[0], FE_STORED_CALL[1]) == focus_va + FE_STORED
    return {FE_STORED_CALL[0]: focus_emmc.encode_bl(focus_va + FE_STORED_CALL[0], base + syms["fe_choose"]),
            FE_PICK_SITE[0]: focus_emmc.encode_bl(focus_va + FE_PICK_SITE[0], base + syms["fe_pick"])}


def patched_focus(focus_code, base, focus_va=focus_emmc.VA):
    out = bytearray(focus_code)
    for off, b in patches(base, focus_va, focus_code).items():
        out[off:off + len(b)] = b
    return bytes(out)


# ---- the table (the tools build it: auto/floor_look.py) ----------------------------------------------------------------

def key(stored, who):
    assert 0 <= stored < 1016 and 0 <= who < 0x10000
    return stored << 16 | who


def value(scene=NO_SCENE, picture=NO_PICTURE):
    assert 0 <= scene <= 0xFF and 0 <= picture <= 0xFFFF
    return scene | picture << 16


def table(entries):
    """The table's 3072 bytes from {key: value}; more than MAX entries -> ValueError (nothing is written then)."""
    entries = sorted(entries.items())
    if len(entries) > MAX:
        raise ValueError(f"block-table-full: {len(entries)} block looks, the Floor holds {MAX}")
    t = MAGIC + struct.pack("<HH", len(entries), FORMAT) + b"".join(struct.pack("<II", k, v) for k, v in entries)
    return t + b"\xff" * (BL_SECS * 512 - len(t))


def parse(raw):
    """{key: value} from a table's bytes, or None when it is not a format-1 table (no table)."""
    raw = bytes(raw or b"")
    if len(raw) < 8 or raw[:4] != MAGIC:
        return None
    count, fmt = struct.unpack_from("<HH", raw, 4)
    if fmt != FORMAT or count > MAX or len(raw) < 8 + 8 * count:
        return None
    out = {}
    for i in range(count):
        k, v = struct.unpack_from("<II", raw, 8 + 8 * i)
        if k != EMPTY_KEY:
            out[k] = v
    return out


if __name__ == "__main__":
    if "--assemble" in sys.argv or "--check" in sys.argv:
        code, syms = assemble(check="--check" in sys.argv)
        print(len(code), "bytes", syms)
