"""tools/m4run.py, the small Cortex-M4 that reads the Global Settings menu, against unicorn: single instructions with made-up registers, and
every call hxedit_settings makes for the menus built here. An instruction m4run accepts has to do what unicorn does; one it does not know
has to be said and never taken for "the unit has no text"."""
import os
import random
import struct

import pytest

import hxedit_settings as hs
import m4run

CODE, DATA, SIZE = 0x10000000, 0x20000000, 0x100000
NOP = bytes.fromhex('00bf')


class Beside:
    """unicorn with the same memory as a Core."""

    def __init__(self, memory):
        unicorn = pytest.importorskip('unicorn')
        from unicorn import arm_const as arm
        self.error = unicorn.UcError
        self.uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB | unicorn.UC_MODE_MCLASS)
        for base, size in memory:
            self.uc.mem_map(base, size)
        self.r = [getattr(arm, f'UC_ARM_REG_R{n}') for n in range(13)] + [arm.UC_ARM_REG_SP, arm.UC_ARM_REG_LR, arm.UC_ARM_REG_PC]
        self.s = [getattr(arm, f'UC_ARM_REG_S{n}') for n in range(32)]
        self.flags = arm.UC_ARM_REG_CPSR
        self.uc.reg_write(arm.UC_ARM_REG_FPEXC, 0x40000000)

    def put(self, core):
        for reg, value in zip(self.r + self.s, core.r + core.s):
            self.uc.reg_write(reg, value)
        flags = core.n << 31 | core.z << 30 | core.c << 29 | core.v << 28
        self.uc.reg_write(self.flags, self.uc.reg_read(self.flags) & 0x0fffffff | flags)

    def state(self):
        return [self.uc.reg_read(reg) for reg in self.r + self.s], self.uc.reg_read(self.flags) >> 28


def state(core):
    return core.r + core.s, core.n << 3 | core.z << 2 | core.c << 1 | core.v


def same(one, other):
    """Two states, a NaN like any other."""
    def word(n, value):
        return 'nan' if n >= 16 and value & 0x7fffffff > 0x7f800000 else value
    return one[1] == other[1] and all(word(n, a) == word(n, b) for n, (a, b) in enumerate(zip(one[0], other[0])))


# ---------------------------------------------------------------- single instructions
def sixteen(rng):
    """Any 16-bit instruction but IT."""
    while True:
        h = rng.randrange(0xe800)
        if h >> 8 != 0xbf:
            return struct.pack('<H', h)


WIDE = {                                                        # family: (bits that are fixed, their values) of the two halfwords
    'number': (0xfa008000, 0xf0000000), 'bits of a number': (0xfa008000, 0xf2000000), 'shifted register': (0xfe008000, 0xea000000),
    'branch': (0xf800d000, 0xf0009000), 'call': (0xf800d000, 0xf000d000), 'branch with a condition': (0xf800d000, 0xf0008000),
    'ldm and stm': (0xfe400000, 0xe8000000), 'ldrd and strd': (0xff400000, 0xe9400000), 'table branch': (0xfff0ffe0, 0xe8d0f000),
    'load and store': (0xfe000000, 0xf8000000), 'load and store by a register': (0xfe800fc0, 0xf8000000), 'shift by a register': (0xff80f0f0, 0xfa00f000),
    'extend': (0xff8ff0c0, 0xfa0ff080), 'bytes': (0xffc0f0c0, 0xfa80f040), 'select': (0xfff0f0f0, 0xfaa0f080), 'clz': (0xfff0f0f0, 0xfab0f080),
    'multiply': (0xfff000e0, 0xfb000000), 'long multiply': (0xffd000f0, 0xfb800000), 'divide': (0xffd0f0f0, 0xfb90f0f0),
    'floating load and store': (0xfe000f00, 0xec000a00), 'floating pair': (0xfe000f01, 0xec000b00), 'floating': (0xff000f10, 0xee000a00),
    'floating register': (0xffe00f7f, 0xee000a10)}


def thirty_two(rng, family):
    mask, value = WIDE[family]
    word = rng.getrandbits(32) & ~mask | value
    h, j = word >> 16, word & 0xffff
    if family == 'clz':
        h = h & ~15 | j & 15
    return struct.pack('<2H', h, j)


def registers(rng, core):
    """Addresses in the data, small and any numbers; floats that are often equal or whole."""
    some = (lambda: DATA + SIZE // 2 + 4 * rng.randrange(-4000, 4000), lambda: rng.randrange(40), lambda: rng.getrandbits(32),
            lambda: rng.choice((0, 1, 0x7fffffff, 0x80000000, 0xffffffff)))
    core.r[:] = [rng.choice(some[:1] * 3 + some)() for _ in range(15)] + [0]
    core.r[m4run.SP] = DATA + SIZE // 2
    core.s[:] = [rng.choice((m4run.to_word(rng.choice((0.0, 1.0, -1.0, 0.5, 2.75, -1e10, 3e9, 1e-3))), m4run.to_word(rng.uniform(-100, 100)),
                             rng.randrange(1000), 0xffffffff - rng.randrange(1000))) for _ in range(32)]
    core.n, core.z, core.c, core.v = (rng.randrange(2) for _ in range(4))


def unpredictable(code):
    """Encodings whose effect Arm leaves open, so the two may differ."""
    h = struct.unpack_from('<H', code)[0]
    if len(code) == 2:
        return h >> 8 in (0x44, 0x45, 0x46) and (h & 7 | h >> 4 & 8) in (13, 15) or h >> 10 == 17 and h >> 3 & 15 in (13, 15) and h >> 8 & 3 == 1
    j = struct.unpack_from('<H', code, 2)[0]
    n, t, d, m = h & 15, j >> 12, j >> 8 & 15, j & 15
    if h >> 9 == 0x74:                                          # ldm, stm, ldrd, strd: sp, the base among the registers
        if h >> 6 & 1:
            return 13 in (t, d) or m in (13, 15) and h >> 4 == 0xe8d or n in (t, d) and h >> 5 & 1 or h >> 4 & 1 and t == d
        return j >> 13 & 1 or j >> 14 == 3 or j >> n & 1 or not h >> 4 & 1 and j >> 15
    if h >> 9 == 0x7c:
        return n == t or t == 13 or m in (13, 15) and not h >> 7 & 1 and not j >> 11 & 1
    if h >> 9 == 0x76:
        return n in (13, 15) or j >> 5 & 1 and n == 15
    if h >> 11 == 0x1e and not j >> 15 or h >> 9 in (0x75, 0x7d):
        return 13 in (n, d, t, m) or m == 15 and h >> 11 != 0x1e or n == 15 and h >> 9 == 0x7d and h >> 7 & 1 == 0 and h & 15 != 15 or d == 15 and (
            h >> 9 == 0x7d or h >> 9 == 0x79)
    return h >> 5 == 0x770 and t in (13, 15)


def one(core, beside, at, code, whole=False):
    """Run the first instruction of CODE at AT in both, or the WHOLE. What differs, None if nothing does, or False if m4run does not know it."""
    core.load(at, code + NOP)
    beside.uc.mem_write(at, code + NOP)
    beside.uc.ctl_remove_cache(at, at + 32)                       # else it runs what an earlier jump found here
    beside.put(core)
    before = state(core)
    try:
        core.run(at, at + len(code) if whole else 1, most=8 if whole else 1)
        mine = None
    except m4run.Unknown:
        return False
    except m4run.Fault as e:
        mine = e
    try:
        beside.uc.emu_start(at | 1, *((at + len(code),) if whole else (0xfffffffe, 0, 1)))
        its = None
    except beside.error as e:
        its = e
    if mine or its:
        # a jump to ARM code stops unicorn at the next instruction only, one out of the memory m4run
        away = not mine and not any(base <= core.r[m4run.PC] < end for base, end, _ in core.memory)
        return None if away or mine and (its or 'ARM' in str(mine)) else f'{code.hex()}: m4run {mine}, unicorn {its}'
    if not same(state(core), beside.state()):
        now, its = state(core), beside.state()
        other = [f'{n}: {a:#x}, m4run {b:#x}, unicorn {c:#x}' for n, (a, b, c) in enumerate(zip(before[0], now[0], its[0])) if b != c]
        return f'{code.hex()} at {at:#x}: {other}, flags {before[1]:04b}, m4run {now[1]:04b}, unicorn {its[1]:04b}'
    return None


@pytest.mark.parametrize('family', ['16 bits', *WIDE])
def test_an_instruction_does_what_it_does_in_unicorn(family):
    memory = [(CODE, SIZE), (DATA, SIZE)]
    core, beside, rng = m4run.Core(memory), Beside(memory), random.Random(family)
    data = rng.randbytes(SIZE)
    core.write(DATA, data)
    beside.uc.mem_write(DATA, data)
    known, wrong, count = 0, [], 6000 if family == '16 bits' else 1500
    for k in range(count):
        code = sixteen(rng) if family == '16 bits' else thirty_two(rng, family)
        if unpredictable(code):
            continue
        registers(rng, core)
        got = one(core, beside, CODE + 0x80000 + 16 * k, code)
        known += got is not False
        if got:
            wrong.append(got)
    assert not wrong, f'{len(wrong)} of {known}\n' + '\n'.join(wrong[:4])
    assert core.read(DATA, SIZE) == bytes(beside.uc.mem_read(DATA, SIZE))
    assert known > 20


def test_it_blocks():
    """One to four instructions with a condition, arithmetic among them, which sets no flags there, and compares, which do."""
    memory = [(CODE, SIZE), (DATA, SIZE)]
    core, beside, rng = m4run.Core(memory), Beside(memory), random.Random(7)
    wrong, known = [], 0
    for k in range(1500):
        cond, mask = rng.randrange(14), rng.randrange(1, 16)
        count = 4 - (mask & -mask).bit_length() + 1
        codes = []
        while len(codes) < count:
            code = struct.pack('<H', rng.randrange(0x4400)) if rng.randrange(3) else thirty_two(rng, 'number')
            if not unpredictable(code):
                codes.append(code)
        registers(rng, core)
        got = one(core, beside, CODE + 0x80000 + 32 * k, struct.pack('<H', 0xbf00 | cond << 4 | mask) + b''.join(codes), True)
        known += got is not False
        if got:
            wrong.append(got)
    assert not wrong, f'{len(wrong)} of {known}\n' + '\n'.join(wrong[:4])
    assert known > 400


# ---------------------------------------------------------------- the menus
UNKNOWN = bytes.fromhex('00be')                                     # bkpt


def both(monkeypatch):
    """Let hxedit_settings run each of its calls in unicorn too, from the same memory. Returns a list that gets the count of the calls of
    each menu; a call that ends with other registers or flags fails at once, other memory at the end of the menu."""
    counts, units = [], []

    class Both(hs.Unit):
        def __init__(self, entry0, layout):
            super().__init__(entry0, layout)
            self.beside = Beside([(first, end - first) for first, end, _ in self.core.memory])
            for first, _, data in self.core.memory:
                self.beside.uc.mem_write(first, bytes(data))
            counts.append(0)
            units.append(self)

            def write(at, new):
                self.core.write(at, new)
                self.beside.uc.mem_write(at, bytes(new))
            self.write = write

        def run(self, at, stop, *args):
            for n, value in enumerate(args):
                self.core.r[n] = value & 0xffffffff
            self.core.r[m4run.SP], self.core.r[m4run.LR] = self.STACK, self.RAM | 1
            self.beside.put(self.core)
            counts[-1] += 1
            try:
                back = super().run(at, stop, *args)
            except hs.UnknownCode:
                raise
            except hs.SettingsError:
                back = None
            try:
                self.beside.uc.emu_start(at | 1, stop, count=100000)
                there = self.beside.uc.reg_read(self.beside.r[m4run.PC]) == stop
            except self.beside.error:
                there = False
            assert (back is not None) == there, f'the code at {at:#x} comes back in one of the two only'
            if back is None:
                raise hs.SettingsError('does not run')
            assert same(state(self.core), self.beside.state()), f'the code at {at:#x} with {args}'
            return back

    def check():
        for unit in units:
            for first, end, data in unit.core.memory:
                assert bytes(data) == bytes(unit.beside.uc.mem_read(first, end - first)), f'the memory at {first:#x}'
        return counts
    monkeypatch.setattr(hs, 'Unit', Both)
    return check


FLOOR = ('', 'dsp_meter', 'tap_color', 'bpm', 'tuner', 'gr', 'breathing_line', 'preset_color', 'long_press', 'looper', 'inst_level', 'io_meter',
         'exp_display', 'dist_mix,auto_gain')                       # each feature with settings alone; auto_gain needs dist_mix


def menus(unit):
    """(name, Entry 0, the parameters) of menus of UNIT: the stock one, one for each feature that has settings, and one with all."""
    import features
    import firmware
    if unit == 'floor':
        import floor_images
        import kit_patch_amp
        floor_images.needed()
        params = bytes(kit_patch_amp.get_entry_swapped(floor_images.base('stock'), hs.FLOOR.params))
        for names in (*FLOOR, floor_images.every('stock')):
            yield names or 'stock', bytes(floor_images.entry0('stock', names)), params
        return
    import patch_menu as pm
    entry, kind = {'stomp': (firmware.stock_entry, 'SETTINGS'), 'xl': (firmware.stock_xl_entry, 'XL_SETTINGS')}[unit]
    mods = [m for m in features.load() if getattr(m, kind, ())]
    for picked in ([], *([m] for m in mods), mods):
        env = {flag: '1' for m in picked for flag in features.flags(m)}
        e0 = firmware.built_e0(env) if unit == 'stomp' else pm.menu_entries(entry, None, env, None, layout=pm.XL_MENU)[0][0]
        yield ','.join(map(features.name, picked)) or 'stock', bytes(e0), bytes(entry(3))


@pytest.mark.firmware
@pytest.mark.parametrize('unit', ['stomp', 'xl', 'floor'])
def test_the_menus_run_as_in_unicorn(unit, monkeypatch):
    """Each call for the catalog, with the unit's own menu, each feature's settings alone and all of them."""
    check, sizes = both(monkeypatch), []
    for name, entry0, params in menus(unit):
        cat = hs.catalog_of(entry0, params, hs.layouts()[unit])
        sizes.append(sum(len(page['items']) for page in cat['pages']))
    counts = check()
    assert len(counts) == len(sizes) > 8 and min(counts) > 200
    assert sizes[0] == min(sizes) and sizes[-1] == max(sizes) > sizes[0] + 20


@pytest.mark.firmware
def test_an_unknown_instruction_is_said_and_not_taken_for_no_text():
    import firmware
    unit = hs.Unit(bytes(firmware.stock_entry(0)), hs.layouts()['stomp'])
    unit.core.load(unit.layout.text & ~1, UNKNOWN)
    with pytest.raises(hs.UnknownCode, match='does not know: be00'):
        unit.text(1, hs.INT, 0)
    unit.core.load(unit.layout.text & ~1, bytes.fromhex('00200068'))    # movs r0, #0; ldr r0, [r0]: no memory there
    assert unit.text(1, hs.INT, 0) is None
