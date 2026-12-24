"""On-unit settings for features (Global Settings entries), declared in Python and wired in by the build.

A feature that wants an option on the unit declares it in its module, by key and without an ID:

    SETTINGS = (settings.Setting("dsp_meter.paths", ("DSP Meter", "Paths"), ("Off", "Meters", "Numbers"), default=1),)
    SETTINGS_TITLE = "DSP Meter"

and gives the key its line in REGISTRY below: where its value is stored (a field of a pack word), its virtual ID (vid)
and its place on the unit. The registry is the same for every build, so a setting has the same storage, vid, page
order and slot in every build that has it, and a build without a feature leaves that feature's bits alone: switching
between builds keeps every shared setting's value. The build finds every imported feature module's SETTINGS
(`loaded_features`, `collect`), puts each feature's Unbound settings on its page in Global Settings > Unbound (a 7th
category; pages in GROUPS order, each setting on its registry slot), and adds m4/settings.s, which gives the vids
their labels, value strings, limits, knob steps and resets (the stock code's by-ID functions, through trampolines),
repaints them when their pack word changes, and carries the pack words across a firmware install. The stock firmware
saves the pack words with the other Global Settings, and "Restore Global Settings" resets them.

Feature M4 code reads a value with the stock GET_VALUE (0x28150828: (ID, out) -> out + 4) on the setting's vid
(`vid(key)`). docs/SETTINGS.md is the how-to and the table's format (HX Edit Unbound reads it too). A build that
declares no settings is unchanged (no module, no patch).
"""
import collections
import contextlib
import dataclasses
import importlib
import json
import os
import struct
import subprocess
import sys
import tempfile

# The main-store IDs the framework stores in, in the order they are taken (fixed: never reorder, append only): the pack
# words, all carried by m4/settings.s in every build with the module (with or without a setting in them yet, so a build
# keeps what a later one stores there), then the IDs settings were shipped on before the packs, where the build stops
# (the owner decides then; m4/settings.s does not carry them). A freed shipped ID is never used again as a plain setting.
PACK_WORDS = (58, 59, 62, 63, 120, 121, 123, 124, 125, 129, 130, 131, 132)
SHIPPED_IDS = (61, 74, 122, 118, 119)
# Pack words no setting may use: HX Edit's restore writes its own value over them (129, its TapFunction: 1 afterwards on a
# Floor, with the right word in the backup). The module carries them all the same.
NO_SETTINGS_IN = (129,)
STORAGE_ORDER = PACK_WORDS + SHIPPED_IDS
MARKER_ID = 57                      # marker 57: MAGIC << 20 (older builds: one bit per plain ID they declared, POOL)
MARKER2_ID = 60                     # marker 2: MAGIC2 << 19 | one bit per group (GROUPS) a build has set up (a record;
#                                     the copy at an install goes by the pack word's magic alone)
WORD_IDS = (MARKER_ID, *PACK_WORDS[:2], MARKER2_ID, *PACK_WORDS[2:])       # m4/settings.s: fs_ids, the IDs it carries
MAGIC, MAGIC2 = 0x5E7, 0x5E8
# The main-store IDs the framework itself holds (docs/settings_list.json lists them as ours)
IDS = {MARKER_ID: "settings.marker", MARKER2_ID: "settings.marker2", **{w: f"settings.pack_{w}" for w in PACK_WORDS}}
PACK, PACK_LSB, DATA_BITS = 0xA, 27, 27     # a pack word: bit 31 0, bits 30..27 PACK, 27 data bits
PACK_WORD = PACK << PACK_LSB        # every field at its default
GROUP_BITS = 19
# Older builds' marker 57: bit i is POOL[i] (they stored settings as plain values on these IDs). Read only.
POOL = (57, 58, 59, 60, 61, 62, 63, 74, 118, 119, 120, 121, 122, 123, 124, 125, 129, 130, 131, 132)
# The virtual IDs, taken in this order: IDs no stock record, label or loop uses (emulator-proven: paint, label, knob
# turn and press, repaint, Restore, HX Edit's get and set refuse them). 8-bit first: an M4 `movs` / `cmp` takes them.
VID_RANGES = ((0xCC, 0xF9), (0x89, 0x95), (0xA5, 0xBD), (0x17F, 0x7FFF))

CATEGORIES = ("Ins/Outs", "Preferences", "MIDI/Tempo", "Footswitches", "EXP Pedals", "Displays")
UNBOUND = "Unbound"                 # our own Global Settings category (the 7th icon): a page per feature
# Preferences page 2's last two slots: Look A's switches (its boot code puts their vids there and stays off when the
# slots hold anything else)
RESERVED_SLOTS = (0x280C3EA0, 0x280C3EA2)


@dataclasses.dataclass(frozen=True)
class Place:
    """A setting's line in the registry: where it is stored and where it is shown, fixed for every build."""
    key: str                        # "<feature>.<name>": its Setting's key
    group: str                      # its feature (GROUPS): marker 2's bit, the Unbound page
    word: int                       # the pack word's ID (PACK_WORDS)
    lsb: int                        # the field: bits lsb .. lsb + width - 1 (within the 27 data bits)
    width: int
    vid: int
    slot: object                    # int: its slot on its group's Unbound pages (6 a page); (category, slot address);
    #                                 or None: hidden, on no page
    legacy: int = 0                 # the main-store ID it was stored at before the packs (0: none)
    legacy_any: bool = False        # copy that ID's value whatever the old marker 57 says (its build placed it itself)
    boot_placed: bool = False       # its feature's own boot code puts it on its slot (Look A); the build only labels it


# The groups, in marker 2's bit order and the Unbound pages' order; the module that declares each one's SETTINGS.
GROUPS = ("dsp_meter", "ir_filter", "look_a", "version_knob", "metronome", "browse")
GROUP_MODULES = {"dsp_meter": "dsp_meter", "ir_filter": "ir_filter", "look_a": "look_settings",
                 "metronome": "metro_settings", "browse": "browse_settings", "version_knob": "version_knob_settings"}
# Groups whose settings every build with the module has (their feature switches itself on at boot: Look A)
ALWAYS = ("look_a",)

# The registry: append only. A line never changes once a build has used it (a unit may hold its value); a removed
# setting's line stays, so its bits and vid are never reused. Add a setting with next_place(width).
REGISTRY = (
    Place("dsp_meter.blocks", "dsp_meter", 58, 0, 1, 0xCC, 0, legacy=74),
    Place("dsp_meter.paths", "dsp_meter", 58, 1, 2, 0xCD, 1, legacy=122),
    Place("ir_filter.enabled", "ir_filter", 58, 3, 1, 0xCE, 0, legacy=61),
    Place("look_a.model_list_view", "look_a", 58, 4, 1, 0xCF, ("Preferences", RESERVED_SLOTS[0]), legacy=118,
          legacy_any=True, boot_placed=True),
    Place("look_a.name_entry", "look_a", 58, 5, 1, 0xD0, ("Preferences", RESERVED_SLOTS[1]), legacy=119,
          legacy_any=True, boot_placed=True),
    Place("metronome.on", "metronome", 58, 6, 2, 0xD1, 0),
    Place("metronome.switch", "metronome", 58, 8, 4, 0xD2, 1),
    Place("metronome.hold_time", "metronome", 58, 12, 3, 0xD3, 2),
    Place("metronome.sound", "metronome", 58, 15, 4, 0xD4, 3),         # (a bit more than its 8 sounds need)
    Place("metronome.level", "metronome", 58, 19, 3, 0xD5, 4),
    Place("metronome.beats", "metronome", 58, 22, 4, 0xD6, 5),
    Place("metronome.accent", "metronome", 58, 26, 1, 0xD7, 6),
    Place("metronome.tap_light", "metronome", 59, 0, 4, 0xD8, 7),
    Place("metronome.tuner", "metronome", 59, 4, 1, 0xD9, 8),
    Place("metronome.click_to", "metronome", 59, 5, 2, 0xDA, 9),
    Place("metronome.dest_saved", "metronome", 59, 7, 4, 0xDB, None),
    # word 59 bit 11 / vid 0xDC: the version knob's (agreed on PR 86 and PR 90)
    Place("version_knob.lock", "version_knob", 59, 11, 1, 0xDC, 0),
    Place("browse.presets", "browse", 59, 12, 4, 0xDD, 0),
    Place("browse.blocks", "browse", 59, 16, 4, 0xDE, 1),
    Place("browse.chain", "browse", 59, 20, 4, 0xDF, 2),
    Place("browse.back", "browse", 59, 24, 3, 0xE0, 3),
)
KEPT_VIDS = (0xDC,)                 # promised to a line that is not here yet: next_place passes over them

RECORDS, RECORD, VALUE = 0x284E80AC, 0x28, 0xC      # the main store: 137 records of 0x28 bytes, the value at +0xc
TITLE_MAX = 63                      # the knob panel's title takes 64 bytes with its NUL
TABLES = {"Ins/Outs": 0x280C3E2C, "Preferences": 0x280C3E8C, "MIDI/Tempo": 0x280C3E5C, "Footswitches": 0x280C3E20,
          "EXP Pedals": 0x280C3E14, "Displays": 0x280C3E08}    # u16 setting IDs, 6 per page
COUNTS = 0x280C3E74                 # u32 pages per category, in CATEGORIES order
EMPTY = 0x17E                       # an empty slot
PER_PAGE = 6
LABEL_PART, CHOICE_LEN, MAX_CHOICES, MAX_NUMBER = 12, 15, 16, 9999

Placement = collections.namedtuple("Placement", "slots")
# A setting in the build's table: its declaration, its registry line, whether the hooks look it up (shown, or always
# there) and whether it has strings; a legacy-only entry (its feature is not in the build) only carries its old value.
Entry = collections.namedtuple("Entry", "setting place full")


@dataclasses.dataclass(frozen=True)
class Setting:
    """One on-unit option. Its value is a choice index (choices) or a whole number lo..hi (no choices)."""
    key: str                        # "<feature>.<name>", as on its REGISTRY line
    label: tuple                    # (section, name): the two lines Global Settings shows
    choices: tuple = ()
    lo: int = 0
    hi: int = 0
    default: int = 0
    category: str = UNBOUND
    hidden: bool = False            # stored and carried like any setting, but on no page (the feature's own record)

    @property
    def min(self):
        return 0 if self.choices else self.lo

    @property
    def max(self):
        return len(self.choices) - 1 if self.choices else self.hi


def bits(span):
    """The field width that holds 0..span."""
    return max(1, span.bit_length())


def registry(key):
    for p in REGISTRY:
        if p.key == key:
            return p
    raise ValueError(f"setting {key!r}: no REGISTRY line (settings.py; add one with next_place)")


def vid(key):
    """The vid feature code reads a setting by (GET_VALUE)."""
    return registry(key).vid


def vids():
    """Every vid, in the order the registry takes them."""
    out = []
    for lo, hi in VID_RANGES:
        out += range(lo, hi + 1)
    return out


def next_place(width, places=REGISTRY):
    """(word, lsb, vid) for a new registry line of `width` bits: the first free bits in the storage order and the next
    vid. Raises past the pack words: the shipped IDs are the owner's to give."""
    used = {w: 0 for w in PACK_WORDS}
    for p in places:
        used[p.word] = max(used[p.word], p.lsb + p.width)
    taken = {p.vid for p in places} | set(KEPT_VIDS)
    v = next(x for x in vids() if x not in taken)
    for w in PACK_WORDS:
        if w not in NO_SETTINGS_IN and used[w] + width <= DATA_BITS:
            return w, used[w], v
    raise ValueError(f"no room for {width} bits in the pack words {PACK_WORDS}: next in the storage order are the shipped "
                     f"IDs {SHIPPED_IDS}. STOP: taking a shipped ID is the owner's decision.")


def check_registry(places=REGISTRY):
    """Raise ValueError when the registry breaks a rule (each field inside its word, no two overlapping, one vid each,
    only pack words, the groups known, each Unbound slot once)."""
    vs, keys, slots, fields = set(), set(), set(), {}
    allowed = set(vids())
    for p in places:
        def bad(why):
            raise ValueError(f"REGISTRY {p.key!r}: {why}")
        if p.word not in PACK_WORDS:
            if p.word in SHIPPED_IDS:
                bad(f"ID {p.word} was shipped as a plain setting. STOP: taking a shipped ID is the owner's decision")
            bad(f"ID {p.word} is not a pack word {PACK_WORDS}")
        if p.word in NO_SETTINGS_IN:
            bad(f"HX Edit's restore overwrites pack word {p.word}: no setting goes there (NO_SETTINGS_IN)")
        if not (1 <= p.width and 0 <= p.lsb and p.lsb + p.width <= DATA_BITS):
            bad("the field is not inside the word's 27 data bits")
        mine = set(range(p.lsb, p.lsb + p.width))
        if fields.get(p.word, set()) & mine:
            bad("its bits overlap another setting's")
        fields.setdefault(p.word, set()).update(mine)
        if p.vid in vs or p.vid not in allowed:
            bad(f"vid {p.vid:#x} is taken or not in VID_RANGES")
        vs.add(p.vid)
        if p.key in keys:
            bad("listed twice")
        keys.add(p.key)
        if p.group not in GROUPS or GROUPS.index(p.group) >= GROUP_BITS:
            bad(f"group {p.group!r} is not in GROUPS (at most {GROUP_BITS})")
        if not p.key.startswith(p.group + "."):
            bad(f"its key is not in its group {p.group!r}")
        where = (p.group, p.slot) if isinstance(p.slot, int) else p.slot or p.key        # (hidden: no slot)
        if where in slots:
            bad(f"slot {p.slot!r} is taken")
        slots.add(where)
        if p.legacy and p.legacy not in POOL:
            bad(f"its old ID {p.legacy} is not one older builds stored settings at")


def printable(text):
    return all(0x20 <= ord(c) < 0x7F for c in text)


def check(s, p=None):
    """Raise ValueError when a declaration breaks a rule (with its registry line p: the field holds its range)."""
    def bad(why):
        raise ValueError(f"setting {s.key!r}: {why}")
    p = p or registry(s.key)
    if len(s.label) != 2 or not all(0 < len(x) <= LABEL_PART and printable(x) for x in s.label):
        bad(f"label must be two parts of 1..{LABEL_PART} printable ASCII characters")
    if s.choices:
        if not 2 <= len(s.choices) <= MAX_CHOICES:
            bad(f"2..{MAX_CHOICES} choices")
        if not all(0 < len(c) <= CHOICE_LEN and printable(c) for c in s.choices):
            bad(f"choices are 1..{CHOICE_LEN} printable ASCII characters")
    elif not 0 <= s.lo < s.hi <= MAX_NUMBER:
        bad(f"a number needs 0 <= lo < hi <= {MAX_NUMBER}")
    if not s.min <= s.default <= s.max:
        bad("default out of range")
    if s.category not in CATEGORIES + (UNBOUND,):
        bad(f"category is {UNBOUND!r} or one of {CATEGORIES}")
    if bits(s.max - s.min) > p.width:
        bad(f"its range needs {bits(s.max - s.min)} bits; its registry field has {p.width}")
    if s.hidden != (p.slot is None):
        bad("a hidden setting, and only one, has no slot in the registry")
    if s.hidden:
        return
    if (s.category == UNBOUND) != isinstance(p.slot, int):
        bad("an Unbound setting has a slot number in the registry, any other a (category, address)")
    if not isinstance(p.slot, int) and p.slot[0] != s.category:
        bad(f"the registry places it in {p.slot[0]}")


def loaded_features():
    """Every loaded module beside this file that declares SETTINGS: the build imports every feature module, so a new
    feature is found by its declaration alone. Ordered by SETTINGS_ORDER (default 100), then the module name. A SETTINGS
    that is not a tuple of Setting fails."""
    here = os.path.normcase(os.path.dirname(os.path.abspath(__file__)))
    out = []
    for m in list(sys.modules.values()):
        f = getattr(m, "__file__", None)
        if not f or not hasattr(m, "SETTINGS") or os.path.normcase(os.path.dirname(os.path.abspath(f))) != here:
            continue
        declared = m.SETTINGS
        if not (isinstance(declared, tuple) and all(isinstance(s, Setting) for s in declared)):
            raise ValueError(f"{m.__name__}.SETTINGS must be a tuple of settings.Setting, not {declared!r}")
        out.append(m)
    return sorted(out, key=lambda m: (getattr(m, "SETTINGS_ORDER", 100), m.__name__))


def declared():
    """{key: Setting} of every group's module (imported here when the build has not), checked against the registry."""
    out = {}
    for g in GROUPS:
        m = importlib.import_module(GROUP_MODULES[g])
        for s in getattr(m, "SETTINGS", ()):
            out[s.key] = s
    for p in REGISTRY:
        if p.key not in out:
            raise ValueError(f"REGISTRY {p.key!r}: {GROUP_MODULES[p.group]}.SETTINGS does not declare it")
    return out


def feature_title(m):
    return getattr(m, "SETTINGS_TITLE", m.__name__)


_PRESENT = None                     # has_module's answer while a reader of an image says it (image_has_module)


def has_module():
    """Whether this build gets the settings module: an enabled feature (by its switch, not an ALWAYS group) declares
    settings. stage_main checks collect() agrees; the editor info module and the filter's room depend on it. A reader
    of a built image answers for the image (`with assume(image_has_module(im))`), never by this process's switches."""
    if _PRESENT is not None:
        return _PRESENT
    return any(getattr(importlib.import_module(GROUP_MODULES[g]), "ENABLED", False) for g in GROUPS if g not in ALWAYS)


def image_has_module(im):
    """Whether a built Entry 0 (an Image: im.rd(va, n)) has the settings module: fs_limits' trampoline at LIMITS."""
    return im.rd(LIMITS, 4) == tramp(0)[:4]


@contextlib.contextmanager
def assume(present):
    """has_module() answers `present` inside (a reader of an image); nested uses restore the outer answer."""
    global _PRESENT
    old, _PRESENT = _PRESENT, bool(present)
    try:
        yield
    finally:
        _PRESENT = old


def collect(modules):
    """The build's table entries, in registry order: the settings of every module whose ENABLED is true and of the
    ALWAYS groups (full: looked up by the hooks, with strings), then, for each registry line with an old ID whose
    feature is not in the build, a legacy-only entry (its old value is still copied into its field at an install).
    () when no enabled module declares settings: no module."""
    check_registry()
    on = set()
    for m in modules:
        if m.ENABLED:
            for s in getattr(m, "SETTINGS", ()):
                on.add(s.key)
    if not on:
        return ()
    decl = declared()
    for m in modules:
        for s in getattr(m, "SETTINGS", ()):
            if decl.get(s.key) != s:
                raise ValueError(f"{m.__name__}: setting {s.key!r} is not its group module's declaration")
    full = [Entry(decl[p.key], p, True) for p in REGISTRY if p.key in on or p.group in ALWAYS]
    rest = [Entry(decl[p.key], p, False) for p in REGISTRY if p.legacy and not (p.key in on or p.group in ALWAYS)]
    for e in full + rest:
        check(e.setting, e.place)
    return tuple(full + rest)


def on_unbound(s):
    return s.category == UNBOUND and not s.hidden


def unbound_pages(modules, entries):
    """[(title, [6 vids])]: each enabled feature's Unbound settings on pages of their own, titled "Unbound: <title>",
    in GROUPS order, each on its registry slot (EMPTY where the build has no setting)."""
    shown = {e.place.key: e for e in entries if e.full and on_unbound(e.setting)}
    titles = {}
    for m in modules:
        for s in getattr(m, "SETTINGS", ()):
            if s.key in shown:
                titles[shown[s.key].place.group] = f"{UNBOUND}: {feature_title(m)}"
    pages = []
    for g in GROUPS:
        mine = [e for e in shown.values() if e.place.group == g]
        if not mine:
            continue
        title = titles[g]
        if len(title) > TITLE_MAX or not printable(title):
            raise ValueError(f"group {g}: page title {title!r} is not 1..{TITLE_MAX} printable ASCII characters")
        n = max(e.place.slot for e in mine) // PER_PAGE + 1
        ids = [EMPTY] * (PER_PAGE * n)
        for e in mine:
            ids[e.place.slot] = e.place.vid
        for k in range(n):
            pages.append((title, ids[PER_PAGE * k:PER_PAGE * (k + 1)]))
    return pages


def table(im, category):
    """The category's page table as a list of IDs (read from the image, so earlier patches show)."""
    pages, = struct.unpack("<I", im.rd(COUNTS + 4 * CATEGORIES.index(category), 4))
    n = PER_PAGE * pages
    return list(struct.unpack("<%dH" % n, im.rd(TABLES[category], 2 * n)))


def place(im, entries):
    """The stock-category slots the build writes: each full entry's registry slot outside Unbound, but those its
    feature's boot code fills itself (boot_placed); each must be empty (EMPTY) in the image."""
    slots = []
    for e in entries:
        if e.full and e.setting.category != UNBOUND and not (e.setting.hidden or e.place.boot_placed):
            cat, at = e.place.slot
            k = (at - TABLES[cat]) // 2
            ids = table(im, cat)
            if not (0 <= k < len(ids) and TABLES[cat] + 2 * k == at) or at in RESERVED_SLOTS:
                raise ValueError(f"setting {e.place.key!r}: {at:#x} is not a free {cat} slot")
            slots.append((e, at))
    return Placement(slots)


# ---- the Unbound category's icon --------------------------------------------------------------------------------------
# An open padlock, drawn here (no image file): grey line art on black like the stock Global Settings icons, written over
# the stock "Info" pictures, which no stock screen shows, at their sizes, so the picture store keeps its size and items.
ICON_GRID = (690, 691, 35, 38)      # grid picture dim, lit, width, height (Setup_Info, Setup_InfoSel)
ICON_PANEL = (435, 28, 29)          # the knob panel's picture (Icon_Info)
ICON_RECORD = 48                    # a picture index record: +8 its pixel item, +20 width, +24 height
DIM_LEVEL = 12                      # the stock dim pictures' brightest level (of 31)
SUB = 4                             # 4 x 4 samples a pixel
_STROKE, _FINE = 1.1, 0.9           # half stroke widths in the 44-unit design square


def _padlock_distance(x, y):
    """How far (design units, 44 x 44) the point is outside the padlock's strokes (<= 0: on a stroke)."""
    import math
    cx, cy, bx, by, r = 22.0, 31.0, 14.0, 11.0, 4.0              # the body: a rounded rectangle 8..36 x 20..42
    qx, qy = abs(x - cx) - (bx - r), abs(y - cy) - (by - r)
    body = math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r
    d = abs(body) - _STROKE
    if y <= 12.0:                                                 # the shackle: a half circle over the body ...
        d = min(d, abs(math.hypot(x - 21.0, y - 12.0) - 9.0) - _STROKE)
    for (ax, ay, ex, ey, half) in ((12.0, 12.0, 12.0, 20.0, _STROKE),      # ... down into it on the left,
                                   (30.0, 12.0, 30.0, 15.0, _STROKE),      # open on the right
                                   (22.0, 33.0, 22.0, 37.0, _FINE)):       # the keyhole's slot
        t = max(0.0, min(1.0, ((x - ax) * (ex - ax) + (y - ay) * (ey - ay)) / ((ex - ax) ** 2 + (ey - ay) ** 2)))
        d = min(d, math.hypot(x - ax - t * (ex - ax), y - ay - t * (ey - ay)) - half)
    return min(d, abs(math.hypot(x - 22.0, y - 30.0) - 3.0) - _FINE)       # the keyhole


def padlock(w, h, lit=True):
    """The icon as RGB555 pixels (w x h, rows top-down, little-endian), lit (level 31) or dim (level 12). Plain Python
    arithmetic only, so every platform (the web builder's too) makes the same bytes."""
    scale = min(w, h) / 44.0
    ox, oy = (w / scale - 44.0) / 2.0, (h / scale - 44.0) / 2.0
    out = bytearray()
    for py in range(h):
        for px in range(w):
            n = sum(1 for i in range(SUB) for j in range(SUB)
                    if _padlock_distance((px + (i + 0.5) / SUB) / scale - ox, (py + (j + 0.5) / SUB) / scale - oy) <= 0)
            v = (n * 31 + SUB * SUB // 2) // (SUB * SUB)
            if not lit:
                v = (v * DIM_LEVEL + 15) // 31
            out += struct.pack("<H", v << 10 | v << 5 | v)
    return bytes(out)


def icon_patch(e8, e9):
    """Entry 9 (the pixel store) with the padlock written over the stock Info pictures, in place: the same length and
    items. Each picture's size is checked against the index (Entry 8) first."""
    rtable, = struct.unpack_from("<I", e8, 0x14)
    table, = struct.unpack_from("<I", e9, 12)
    out = bytearray(e9)
    for img, w, h, lit in ((ICON_GRID[0], ICON_GRID[2], ICON_GRID[3], False), (ICON_GRID[1], ICON_GRID[2], ICON_GRID[3], True),
                           (ICON_PANEL[0], ICON_PANEL[1], ICON_PANEL[2], True)):
        item, = struct.unpack_from("<I", e8, rtable + ICON_RECORD * img + 8)
        size = struct.unpack_from("<2I", e8, rtable + ICON_RECORD * img + 20)
        assert size == (w, h), f"picture {img} is {size}, not the stock Info picture's {(w, h)}"
        ln, off = struct.unpack_from("<2I", e9, table + 8 * item)
        assert ln == w * h * 2, f"picture {img}'s pixels are {ln} bytes, not {w * h * 2}"
        out[off:off + ln] = padlock(w, h, lit)
    return bytes(out)


# ---- the M4 module (m4/settings.s) and the patches ------------------------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "m4", "settings.s")
BIN = os.path.join(HERE, "m4", "settings.bin")
SYMS = os.path.join(HERE, "m4", "settings.json")

LIMITS, RESET, TEXT = 0x2814EA2C, 0x280FA758, 0x280941C0     # trampoline sites (8 bytes each)
SAVED = 0x281514A4                  # the settings' boot init, where it clears the main store's state
# The stock by-ID functions a vid goes through (8-byte windows, word aligned, no branch target inside) -> the hook
VID_HOOKS = {0x28150828: "fs_gv", 0x28150BE8: "fs_lg", 0x28150BAC: "fs_cls", 0x28094020: "fs_lab",
             0x28150CB0: "fs_step", 0x28150930: "fs_reset"}
FORMAT = 1                          # the table's format (docs/SETTINGS.md; HX Edit Unbound reads it)
HEAD, E_SIZE = 16, 16
F_NUMBER, F_ANY, F_SHOWN = 1, 0x40, 0x80
NONE = 0xFFFFFFFF
NO_STRINGS = 0xFFFF
# The stock bytes the trampolines replace, and the ones the module relies on (firmware 3.80.0)
STOCK = {
    LIMITS: bytes.fromhex("4368b3f5bf7f80f2"),      # ldr r3, [r0, #4] ; cmp.w r3, #0x17e ; (bge.w 0x2814f0f0)
    0x2814EA34: bytes.fromhex("5d83"),              # the bge.w's second half (left in place, never reached)
    RESET: bytes.fromhex("70b5a2b01420a022"),       # push {r4-r6, lr} ; sub sp, #0x88 ; movs r0, #0x14 ; movs r2, #0xa0
    TEXT: bytes.fromhex("2de9f0432ded028b"),        # push.w {r4-r9, lr} ; vpush {d8}
    SAVED: bytes.fromhex("1a605a609a600324"),       # str r2, [r3] ; str r2, [r3, #4] ; str r2, [r3, #8] ; movs r4, #3
    0x280FA8E8: bytes.fromhex("30b5"),              # the Globals file reader: push {r4, r5, lr}
    0x28150828: bytes.fromhex("b0f5bf7f06d33249"),  # GET_VALUE: cmp.w r0, #0x17e ; blo ; ldr r1, [pc, #0xc8]
    0x281508F8: bytes.fromhex("e4e91428"),          # (that ldr's literal, which fs_gv loads from here)
    0x28150BE8: bytes.fromhex("cb2810b50c4622d9"),  # limits_get: cmp r0, #0xcb ; push {r4, lr} ; mov r4, r1 ; bls
    0x28150BAC: bytes.fromhex("cb280dd9fa388328"),  # setting_class: cmp r0, #0xcb ; bls ; subs r0, #0xfa ; cmp r0, #0x83
    0x28094020: bytes.fromhex("70b5a0f1be030d46"),  # long label: push {r4-r6, lr} ; sub.w r3, r0, #0xbe ; mov r5, r1
    0x28150CB0: bytes.fromhex("2de9f04196b00e46"),  # step: push.w {r4-r8, lr} ; sub sp, #0x58 ; mov r6, r1
    0x28150930: bytes.fromhex("10b5882982b01346"),  # reset: push {r4, lr} ; cmp r1, #0x88 ; sub sp, #8 ; mov r3, r2
}


SYMBOLS = ("fs_limits", "fs_keep", "fs_text", "fs_saved", "fs_flag", "fs_next", "fs_tab", "fs_hilite", "fs_init7",
           "fs_paint7", "fs_show7", "fs_slot", "fs_turn", "fs_press", "fs_repaint", "fs_title", "fs_dim7", "fs_lit7",
           "fs_icons7", "fs_titles7", "fs_counts7", "fs_ub_n", "fs_ub_ids", "fs_ub_titles", "fs_ub_name", "fs_w7",
           "fs_make7", "fs_ids", "fs_words", "fs_desc", "fs_set") + tuple(VID_HOOKS.values())
W7_LABEL, W7_SIZE = 0x50, 0xC0      # fs_w7: the Unbound cell's image widget at +0, its label at +0x50
STOCK_TITLE_PTRS = (0x280C3DBC, 0x280C3DC8, 0x280C3DD4, 0x280C3DE0, 0x280C3DF0, 0x280C3DFC)   # u32[6] at 0x280c3ebc
STOCK_COUNTS = (4, 2, 2, 1, 1, 1)   # u32[6] at COUNTS

# The Unbound category: the grid becomes 4 x 2 (the stock code patched in place) and these hooks handle category 6.
# Sites, stock bytes and join points: see m4/settings.s (each window is free of branch targets).
TAB_HOOKS = {0x280C3F2C: "fs_hilite", 0x280C4128: "fs_paint7", 0x280C41F0: "fs_show7", 0x280C4420: "fs_init7",
             0x280C2D54: "fs_slot", 0x280C3B1C: "fs_turn", 0x280C3740: "fs_press", 0x280C3200: "fs_repaint",
             0x280C2F54: "fs_title"}
GRID_MAP = 0x280C4450               # u8 per cell (row * 4 + column): the category, 0xff no cell (stock: 3 x 2, 6 = none)
GRID_X, GRID_ICON_Y, GRID_LABEL_Y = 0x28083618, 0x28083630, 0x28083648       # u32[6] each, by category
GRID = ((130, 124, 158), (310, 124, 158), (490, 124, 158), (670, 124, 158), (130, 249, 283), (310, 249, 283))


def _lsl2(rd, rm):
    """lsl.w rd, rm, #2 (T2), little-endian halfwords: x 4 where the stock code has x 3 (add.w rd, rm, rm, lsl #1)."""
    return struct.pack("<2H", 0xEA4F, rd << 8 | 2 << 6 | rm)


TAB_CODE = {                        # in place, same size: {address: (stock bytes, ours)}
    0x280C3EE0: (bytes.fromhex("09eb4903"), _lsl2(3, 9)),       # row x 3 -> x 4 (the grid's rows: 4 cells)
    0x280C3F1A: (bytes.fromhex("03eb4303"), _lsl2(3, 3)),
    0x280C3FB4: (bytes.fromhex("09eb4909"), _lsl2(9, 9)),
    0x280C3FD2: (bytes.fromhex("09eb4909"), _lsl2(9, 9)),
    0x280C3FEA: (bytes.fromhex("03eb4303"), _lsl2(3, 3)),
    0x280C401E: (bytes.fromhex("03eb4303"), _lsl2(3, 3)),
    0x280C3EFA: (bytes.fromhex("4fea490a"), _lsl2(10, 9)),      # sl = row x 2 ... (then + row: dropped below)
    0x280C3F94: (bytes.fromhex("ca44"), bytes.fromhex("00bf")),  # add sl, sb -> nop
    0x280C4002: (bytes.fromhex("ca44"), bytes.fromhex("00bf")),
    0x280C3F14: (bytes.fromhex("012a"), bytes.fromhex("022a")),  # right: from columns 0..2 (cmp r2, #2)
    0x280C3F9E: (bytes.fromhex("062b"), bytes.fromhex("ff2b")),  # "no cell": 0xff, not 6 (6 is Unbound now)
    0x280C3FBE: (bytes.fromhex("062a"), bytes.fromhex("ff2a")),
    0x280C3FDC: (bytes.fromhex("062a"), bytes.fromhex("ff2a")),
    0x280C400C: (bytes.fromhex("062b"), bytes.fromhex("ff2b")),
    GRID_MAP: (bytes.fromhex("0001020304050000"), bytes.fromhex("00010203040506ff")),   # (+ the stock map's 2 pad bytes)
}
TAB_LITERALS = {0x280C301C: ("fs_counts7", COUNTS), 0x280C3B00: ("fs_counts7", COUNTS),
                0x280C31EC: ("fs_titles7", 0x280C3EBC),
                0x280C302C: ("fs_icons7", 0x280C3EA4), 0x280C31F4: ("fs_icons7", 0x280C3EA4)}
TAB_STOCK = {                       # the trampolines' windows
    0x280C3F2C: bytes.fromhex("caf784ff424b06eb"), 0x280C4128: bytes.fromhex("bde8f047caf78abe"),
    0x280C41F0: bytes.fromhex("084602b0bde87040"), 0x280C4420: bytes.fromhex("bde8f04fc9f78cbd"),
    0x280C2D54: bytes.fromhex("4ff4bf70704700bf"), 0x280C3B1C: bytes.fromhex("052a09d8dfe802f0"),
    0x280C3740: bytes.fromhex("052b25d8dfe803f0"), 0x280C3200: bytes.fromhex("052b00f2ad81dfe8"),
    0x280C2F54: bytes.fromhex("334b53f822000af0"),
    0x28083618: struct.pack("<6I", 199, 400, 601, 199, 400, 601),
    0x28083630: struct.pack("<6I", 124, 124, 124, 249, 249, 249),
    0x28083648: struct.pack("<6I", 158, 158, 158, 283, 283, 283),
    0x280C3EBC: struct.pack("<6I", *STOCK_TITLE_PTRS),
}


def assemble(*, check=False, update_symbols=False):
    """Assemble in temporary files; validate the symbol layout before publishing (as unbound_info.assemble)."""
    with tempfile.TemporaryDirectory() as d:
        source, obj, binary = (os.path.join(d, n) for n in ("m.s", "m.o", "m.bin"))
        with open(SRC, "rb") as f, open(source, "wb") as g:
            g.write(f.read())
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
                if name in SYMBOLS:
                    syms[name] = val & ~1
    syms = dict(sorted(syms.items()))
    expected = json.load(open(SYMS)) if os.path.isfile(SYMS) else None
    if syms != expected and (check or (expected is not None and not update_symbols)):
        raise ValueError("Assembled settings symbols differ from the committed map; review before --update-symbols.")
    if check:
        with open(BIN, "rb") as f:
            if f.read() != code:
                raise ValueError("Assembled settings bytes differ from the committed binary.")
    else:
        with open(BIN, "wb") as f:
            f.write(code)
        if syms != expected:
            with open(SYMS, "w") as f:
                json.dump(syms, f, indent=1)
    return code, syms


def load():
    return open(BIN, "rb").read(), json.load(open(SYMS))


def strings(s):
    """A setting's strings: "Section\\nName", then each choice, each NUL ended."""
    return b"".join(t.encode() + b"\0" for t in (f"{s.label[0]}\n{s.label[1]}",) + tuple(s.choices))


def groups_mask(entries):
    """Marker 2's bits for the groups this build sets up: those of its full entries."""
    return sum(1 << GROUPS.index(g) for g in {e.place.group for e in entries if e.full})


def words(entries):
    """fs_words: the IDs of WORD_IDS, each {default, carried (NONE)}."""
    m2 = MAGIC2 << 19 | groups_mask(entries)
    return b"".join(struct.pack("<2I", {MARKER_ID: MAGIC << 20, MARKER2_ID: m2}.get(i, PACK_WORD), NONE) for i in WORD_IDS)


def table_bytes(entries, placement=None, base=0, ub=()):
    """fs_tab's bytes (docs/SETTINGS.md): the head, the entries (full ones first), the strings, the Unbound pages (6
    vids a page, then a title pointer a page, then the titles). base: fs_tab's address on the unit."""
    full = [e for e in entries if e.full]
    assert full == list(entries[:len(full)]), "full entries first"
    placed = {e.place.key for e, _ in (placement.slots if placement else ())}
    out, text = [], b""
    for e in entries:
        s, p = e.setting, e.place
        flags = (F_NUMBER if not s.choices else 0) | (POOL.index(p.legacy) << 1 if p.legacy else 0)
        flags |= F_ANY if p.legacy_any else 0
        if e.full and (on_unbound(s) or p.key in placed):
            flags |= F_SHOWN
        off = len(text) if e.full else NO_STRINGS
        if e.full:
            text += strings(s)
        out.append(struct.pack("<HBBBBHHHHBB", p.vid, p.word, p.lsb, p.width, flags, off, s.min, s.max, s.default,
                               p.legacy, GROUPS.index(p.group)))
    body = b"".join(out)
    strs = HEAD + len(body)
    pages = strs + len(text)
    pages += -pages % 4
    tail = b""
    if ub:
        ids = [i for _, page in ub for i in page]
        tail = struct.pack("<%dH" % len(ids), *ids)
        at = pages + len(tail) + 4 * len(ub)
        texts = {}
        for title, _ in ub:
            if title not in texts:
                texts[title] = at + sum(len(t) + 1 for t in texts)
        tail += b"".join(struct.pack("<I", base + texts[t]) for t, _ in ub)
        tail += b"".join(t.encode() + b"\0" for t in texts)
    head = struct.pack("<BBBBIIHH", FORMAT, len(entries), len(full), len(ub), groups_mask(entries), base, strs, pages)
    assert len(text) < NO_STRINGS and len(head) == HEAD
    return head + body + text + bytes(pages - strs - len(text)) + tail


def build(entries, text_next=0, ub=None, base=0, counts=STOCK_COUNTS, placement=None):
    """The module's bytes for `entries` (collect) and its symbols, plus "ub_pages", "ub_ids" and "ub_titles" (offsets)
    and "set" / "set_len", the editor's blob (fs_desc). ub: unbound_pages(...); the module goes at `base` (its titles
    and the table's head hold addresses), counts the stock categories' page counts."""
    code, syms = load()
    syms = dict(syms)
    assert syms["fs_tab"] == len(code) and syms["fs_desc"] == 0 and syms["fs_limits"] == 12, \
        "the descriptor first, right before fs_limits (unbound_info.s finds it there), the table at the end"
    ub = ub or []
    c = bytearray(code)
    struct.pack_into("<I", c, syms["fs_next"], (text_next | 1) if text_next else 0)
    assert bytes(c[syms["fs_ids"]:syms["fs_ids"] + len(WORD_IDS)]) == bytes(WORD_IDS) and syms["fs_words"] == syms["fs_ids"] + 16, "m4/settings.s: fs_ids"
    c[syms["fs_words"]:syms["fs_words"] + 8 * len(WORD_IDS)] = words(entries)
    tab = syms["fs_tab"]
    c += table_bytes(entries, placement, base + tab, ub)
    c += bytes(-len(c) % 4)
    blob = len(c) - tab
    syms["set"], syms["set_len"] = tab - 7, blob + 7
    c[tab - 7:tab] = b"\xa3set\xc5" + struct.pack(">H", blob)          # msgpack "set": bin 16
    struct.pack_into("<2I", c, syms["fs_desc"] + 4, syms["set"], syms["set_len"])
    syms["ub_pages"] = len(ub)
    if ub:
        _, _, _, _, _, _, _, pages = struct.unpack_from("<BBBBIIHH", c, tab)
        syms["ub_ids"], syms["ub_titles"] = tab + pages, tab + pages + 12 * len(ub)
        struct.pack_into("<3I", c, syms["fs_ub_n"], len(ub), base + syms["ub_ids"], base + syms["ub_titles"])
        struct.pack_into("<7I", c, syms["fs_titles7"], *STOCK_TITLE_PTRS, base + syms["fs_ub_name"])
        struct.pack_into("<7I", c, syms["fs_counts7"], *counts, len(ub))
    return bytes(c), syms


def read_blob(rd):
    """The editor's view of a unit (or an image): rd(va, n) its bytes. Follows fs_limits' trampoline at LIMITS to the
    module's descriptor and reads the "set" blob as HX Edit Unbound gets it in the identify reply (unbound_info.py)
    -> {"format", "groups", "entries": [...], "pages": [(title, [vid, ...]), ...]}, or None without the module."""
    tr = rd(LIMITS, 8)
    if tr[:4] != tramp(0)[:4]:
        return None
    desc = (struct.unpack("<I", tr[4:])[0] & ~1) - 12
    magic, off, n = struct.unpack("<3I", rd(desc, 12))
    if magic != 0x53544553:
        return None
    blob = rd(desc + off, n)
    assert blob[:5] == b"\xa3set\xc5" and struct.unpack(">H", blob[5:7])[0] == n - 7
    t = blob[7:]
    fmt, count, _, npages, groups, at, strs, pages = struct.unpack_from("<BBBBIIHH", t)
    entries = []
    for k in range(count):
        v, word, lsb, width, flags, off, lo, hi, df, legacy, group = struct.unpack_from("<HBBBBHHHHBB", t, HEAD + E_SIZE * k)
        texts = t[strs + off:].split(b"\0") if off != NO_STRINGS else []
        nch = 0 if flags & F_NUMBER else hi - lo + 1
        entries.append({"vid": v, "word": word, "lsb": lsb, "width": width, "number": bool(flags & F_NUMBER),
                        "shown": bool(flags & F_SHOWN), "min": lo, "max": hi, "default": df, "legacy": legacy,
                        "group": GROUPS[group] if group < len(GROUPS) else group,
                        "label": texts[0].decode() if texts else None,
                        "choices": [x.decode() for x in texts[1:1 + nch]] if texts else []})
    out_pages = []
    for p in range(npages):
        ids = list(struct.unpack_from("<6H", t, pages + 12 * p))
        title_at, = struct.unpack_from("<I", t, pages + 12 * npages + 4 * p)
        out_pages.append((t[title_at - at:].split(b"\0")[0].decode(), [i for i in ids if i != EMPTY]))
    return {"format": fmt, "groups": [g for i, g in enumerate(GROUPS) if groups >> i & 1], "entries": entries,
            "pages": out_pages}


def mark_shown(table_at, entries_keys, rd):
    """{address: byte} that set the shown flag (bit 7 of +5) of the table entries with these keys (a feature that
    places its settings itself: Look A). rd(va, n): the image's bytes; table_at: fs_tab's address (live.json)."""
    n = rd(table_at + 1, 1)[0]
    out = {}
    for k in range(n):
        e = table_at + HEAD + E_SIZE * k
        vid_, = struct.unpack("<H", rd(e, 2))
        if vid_ in {vid(key) for key in entries_keys}:
            out[e + 5] = bytes([rd(e + 5, 1)[0] | F_SHOWN])
    return out


def tramp(target):
    """ldr.w pc, [pc, #-0] ; .word target | 1 (at a word-aligned site): the form Look A's boot check expects at the
    value-text function, whose target word it then takes over (m4/look_boot.c)"""
    return bytes.fromhex("5ff800f0") + struct.pack("<I", target | 1)


def patches(base, syms, entries, placement):
    """{address: bytes} of every change outside the module; {} without settings."""
    if not entries:
        return {}
    assert syms.get("ub_pages"), "a build with settings has an Unbound page (the pack-word repaint is its hook)"
    out = {LIMITS: tramp(base + syms["fs_limits"]), RESET: tramp(base + syms["fs_keep"]),
           TEXT: tramp(base + syms["fs_text"]), SAVED: tramp(base + syms["fs_saved"])}
    for va, sym in VID_HOOKS.items():
        assert va % 4 == 0
        out[va] = tramp(base + syms[sym])
    for e, slot in placement.slots:
        out[slot] = struct.pack("<H", e.place.vid)
    for va, sym in TAB_HOOKS.items():
        assert va % 4 == 0, f"{va:#x}: an 8-byte trampoline needs a word-aligned site"
        out[va] = tramp(base + syms[sym])
    for va, (_, ours) in TAB_CODE.items():
        out[va] = ours
    for va, (sym, _) in TAB_LITERALS.items():
        out[va] = struct.pack("<I", base + syms[sym])
    out[GRID_X] = struct.pack("<6I", *(g[0] for g in GRID))
    out[GRID_ICON_Y] = struct.pack("<6I", *(g[1] for g in GRID))
    out[GRID_LABEL_Y] = struct.pack("<6I", *(g[2] for g in GRID))
    return out


def apply(im, base, syms, entries, placement):
    """Check the stock bytes and write every patch into an Image (stage_main.Image); returns a log line."""
    for va, want in STOCK.items():
        assert im.rd(va, len(want)) == want, f"settings: {va:#x} is not stock: {im.rd(va, len(want)).hex()}"
    for e, slot in placement.slots:
        assert struct.unpack("<H", im.rd(slot, 2))[0] == EMPTY, f"settings: slot {slot:#x} is not empty"
    for va, want in TAB_STOCK.items():
        assert im.rd(va, len(want)) == want, f"settings (Unbound): {va:#x} is not stock: {im.rd(va, len(want)).hex()}"
    for va, (want, _) in TAB_CODE.items():
        assert im.rd(va, len(want)) == want, f"settings (Unbound): {va:#x} is not stock"
    for va, (_, want) in TAB_LITERALS.items():
        assert im.u32(va) == want, f"settings (Unbound): literal {va:#x} is not {want:#x}"
    for va, b in patches(base, syms, entries, placement).items():
        im.wr(va, b)
    full = [e for e in entries if e.full]
    parts = [f"Global Settings > Unbound: {syms['ub_pages']} page(s), "
             + ", ".join(f"{e.place.vid:#x} {e.place.key}" for e in full if on_unbound(e.setting))]
    parts += [f"{e.place.vid:#x} {e.place.key} at {slot:#x}" for e, slot in placement.slots]
    parts += [f"{e.place.vid:#x} {e.place.key} (its feature places it)" for e in full if e.place.boot_placed]
    parts += [f"{e.place.vid:#x} {e.place.key} (on no page)" for e in full if e.setting.hidden]
    rest = [e.place.key for e in entries if not e.full]
    if rest:
        parts.append("old values copied for " + ", ".join(rest))
    return (f"settings: module {base:#x}; limits {LIMITS:#x} -> fs_limits, Globals reset {RESET:#x} -> fs_keep, value "
            f"text {TEXT:#x} -> fs_text, boot store clear {SAVED:#x} -> fs_saved, vids "
            + ", ".join(f"{va:#x} -> {s}" for va, s in VID_HOOKS.items()) + "; " + "; ".join(parts)
            + f"; marker 2 groups {groups_mask(entries):#x}")


if __name__ == "__main__":
    if "--assemble" in sys.argv or "--check" in sys.argv:
        code, syms = assemble(check="--check" in sys.argv, update_symbols="--update-symbols" in sys.argv)
        print(f"{len(code)} bytes; {syms}")
    else:
        sys.exit(__doc__)
