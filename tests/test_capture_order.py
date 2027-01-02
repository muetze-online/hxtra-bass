"""tools/features/capture_order.py: the order of D, the DSP model's lock, and the footswitch manager's lock around the save's capture
of the snapshot, in every build of the HX Stomp and HX Stomp XL.

Stock's capture 0x28de3924 takes the manager's lock and then D; select takes D and then the manager's lock. A save and a change of
snapshot in two tasks can wait on each other. Here the stock code and the built images run in unicorn from the real call sites of
the capture, with the ROM's mutex as two tasks share it."""
import functools
import struct

import pytest

pytest.importorskip('unicorn', reason='no unicorn (pip install unicorn)')
from unicorn import UC_HOOK_CODE, arm_const as A, Uc  # noqa: E402

import m4emu  # noqa: E402
import patch_amp as pa  # noqa: E402
import patch_menu as pm  # noqa: E402
from features import capture_order  # noqa: E402
from firmware import built_e0, reader, stock_e0, stock_xl_entry  # noqa: E402

pytestmark = pytest.mark.firmware

BLOCK = 3
STACKS = {'key': m4emu.STACK_TOP, 'save': m4emu.STACK_TOP - 0x8000}
IDS = {'key': 0x9d5e1088, 'save': 0x9d5e2088}
BUILDS = {'stock snapshots': {}, 'more snapshots': {'HX_MORE_SNAPSHOTS': '1'}}
LOCKS = ('D', 'the manager', 'the settings', 'the assignments')     # in the order they are taken

# What the tests name, per unit; the fixture unit makes them this module's names. CTRLS: the controllers' object. MODEL: a free
# stretch for the DSP model, MODEL_AT its pointer, READY the word that says it runs. LOCK, UNLOCK, SELF: the ROM's, as the image
# reaches them; stock's DSP lock and unlock run, and take the mutex their argument names. MGR: the footswitch manager. SV, FS: the
# locks of the settings and of the footswitch assignments. SITES: a call of the capture as its caller makes it, from the manager's
# getter to the instruction after the capture. READS: tools/features/save_fix.py's two, inside the capture. TAP_WRITE: (context, ID,
# record, how), a setting's value, Global BPM here, with the settings lock held while it is applied; RECORDS, CLOCK_RUNS: what it reads;
# SENDS: what the apply sends and shows, whose objects are not there: the DSP's state and messages, and the tempo light
UNITS = {
    'HX Stomp': dict(
        CTRLS=0x28125d30, MODEL=0x28460000, MODEL_AT=0x28449e78, READY=0x2843ebb8, LOCK=0x28e24c00, UNLOCK=0x28e24bb0, SELF=0x28e24b60,
        MGR=0x2812c630, SV=0x2845ee88, FS=0x28128b50, SELECT=0x28de2f90, CAPTURE=0x28de3924, READS=(0x28de39f6, 0x28de3b3c),
        SITES={"the editor's save": (0x28e1bde6, 0x28e1bdee), "the editor's other save": (0x28e1be08, 0x28e1be10),
               "the unit's own save": (0x28dcbc8c, 0x28dcbc94)},
        RECORDS=0x2845ee9c, CLOCK_RUNS=0x2812bd90, TAP_WRITE=0x28e1f8f4,
        SENDS={0x28e05c50: 1, 0x28e05dc0: 0, 0x28e05574: 0, 0x28e0bbe0: 0, 0x28d9ad30: 0}),
    'HX Stomp XL': dict(
        CTRLS=0x28125ff8, MODEL=0x28490000, MODEL_AT=0x2844c5e8, READY=0x28441328, LOCK=0x28e2ae80, UNLOCK=0x28e2aef8, SELF=0x28e2add0,
        MGR=0x2812d46c, SV=0x28461640, FS=0x28128f6c, SELECT=0x28de8dcc, CAPTURE=0x28de9790, READS=(0x28de9862, 0x28de99a8),
        SITES={"the editor's save": (0x28e2224e, 0x28e22256), "the editor's other save": (0x28e22270, 0x28e22278),
               "the unit's own save": (0x28dd1740, 0x28dd1748), "the unit's other save": (0x28dd76da, 0x28dd76e2)},
        RECORDS=0x28461654, CLOCK_RUNS=0x2812cbcc, TAP_WRITE=0x28e25d20,
        SENDS={0x28e0bf94: 1, 0x28e0c104: 0, 0x28e0b8b8: 0, 0x28e11f20: 0, 0x28d9db84: 0}),
}
VALUE = 0x28471000
AT_SITES = pytest.mark.parametrize('unit, site', [(u, site) for u, a in UNITS.items() for site in a['SITES']], indirect=['unit'])


@functools.lru_cache(maxsize=None)
def image_of(unit, flags):
    """Entry 0 of the unit: stock's with flags None, else built with the flags of BUILDS[flags]."""
    if unit == 'HX Stomp':
        return stock_e0() if flags is None else built_e0(BUILDS[flags])
    stock = stock_xl_entry(0)
    return stock if flags is None else pm.menu_entries(stock_xl_entry, None, BUILDS[flags], None, layout=pm.XL_MENU)[0][0]


@pytest.fixture(autouse=True, params=UNITS)
def unit(request, monkeypatch):
    a = UNITS[request.param]
    names = {**a, 'D': a['MODEL'] + 8, 'MG': a['MGR'] + 4, 'UNIT': request.param}
    names['TAKEN'] = dict(zip(LOCKS, (names['D'], names['MG'], a['SV'], a['FS'])))
    for name, value in names.items():
        monkeypatch.setitem(globals(), name, value)
    return request.param


class Unit:
    """The image in unicorn with a task per name: the mutexes are recursive with an owner, and a task that would wait stops."""

    def __init__(self, e0):
        uc = Uc(m4emu.unicorn.UC_ARCH_ARM, m4emu.unicorn.UC_MODE_THUMB | m4emu.unicorn.UC_MODE_MCLASS)
        uc.ctl_set_cpu_model(A.UC_CPU_ARM_CORTEX_M4)
        for base, size in (m4emu.RAM, m4emu.ROM):
            uc.mem_map(base, size)
        uc.mem_map(0, 0x10000)
        for _, poff, slen, dst, _ in pa._parse_e0_segments(e0):
            if m4emu.RAM[0] <= dst < sum(m4emu.RAM):
                uc.mem_write(dst, e0[poff:poff + slen])
        uc.reg_write(A.UC_ARM_REG_C1_C0_2, 0xf << 20)
        uc.reg_write(A.UC_ARM_REG_FPEXC, 0x40000000)
        self.uc, self.owner, self.log, self.task, self.waits, self.parked = uc, {}, [], None, {}, {}
        self.stop_before = None
        # only the ROM's mutex is stood in for
        for fn, f in ((LOCK, lambda: self._lock(self.reg('r0'))), (UNLOCK, lambda: self._unlock(self.reg('r0')))):
            uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, f: f(), f, begin=fn, end=fn)
        uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, d: self._return(0), begin=0x10000000, end=0x1000ffff)
        self.u32(MODEL_AT, MODEL)
        self.u32(READY, 2)
        self.u32(MODEL + 0x10, 2)

    def reg(self, n, value=None):
        r = getattr(A, f'UC_ARM_REG_{n.upper()}')
        if value is None:
            return self.uc.reg_read(r)
        self.uc.reg_write(r, value & 0xffffffff)

    def u32(self, va, value=None):
        if value is None:
            return struct.unpack('<I', self.uc.mem_read(va, 4))[0]
        self.uc.mem_write(va, struct.pack('<I', value))

    def _return(self, r0):
        self.reg('r0', r0)
        self.reg('pc', self.reg('lr'))

    def _lock(self, mutex):
        if mutex == self.stop_before:                       # not taken: the task is put aside just before
            self.stop_before = None
            self.uc.emu_stop()
            return
        owner, n = self.owner.get(mutex, (None, 0))
        if owner not in (None, self.task):
            self.waits[self.task] = mutex
            self.uc.emu_stop()
            return
        self.owner[mutex] = (self.task, n + 1)
        self.log.append((self.task, 'lock', mutex))
        self._return(1)

    def _unlock(self, mutex):
        owner, n = self.owner.get(mutex, (None, 0))
        assert owner in (None, self.task), f'{self.task} lets go a lock of {owner}'
        if owner:
            self.owner[mutex] = (owner, n - 1) if n > 1 else (None, 0)
        self._return(1)

    def run(self, task, fn=None, args=(), until=None):
        """Starts fn in task, or resumes it; True when it returned, False when it waits or is about to take the mutex until."""
        self.task = task
        if fn is None:
            self.uc.context_restore(self.parked.pop(task))
            fn = self.reg('pc')
            self.waits.pop(task, None)
        else:
            for i, a in enumerate(args):
                self.reg(f'r{i}', a)
            self.reg('sp', STACKS[task])
            self.reg('lr', m4emu.RETURN | 1)
        self.stop_before = until
        self.uc.emu_start(fn | 1, m4emu.RETURN, count=m4emu.STEPS)
        if self.reg('pc') == m4emu.RETURN:
            return True
        self.parked[task] = self.uc.context_save()
        return False

    def assignment(self):
        """The controllers' lists, empty, and an on/off of block 3 on EXP 1."""
        for c in range(24):
            head = CTRLS + 0xc + 8 * c
            self.u32(head, head)
            self.u32(head + 4, head)
        for i in range(64):
            self.uc.mem_write(CTRLS + 0xac + 0x48 * i + 0x44, b'\x40')
        node, head = CTRLS + 0xac, CTRLS + 0xc + 8
        for off, v in ((0, head), (4, head), (0x10, 1), (0x2c, BLOCK)):
            self.u32(node + off, v)
        self.uc.mem_write(node + 0x28, b'\x02')
        self.uc.mem_write(node + 0x44, b'\x00')
        self.u32(head, node)
        self.u32(head + 4, node)


class Two(Unit):
    """Unit, with each mutex's owner in the word the ROM's mutex keeps it in, which the built code reads."""

    def hold(self, task, mutex, n=1):
        self.owner[mutex] = (task, n) if n else (None, 0)
        self.u32(mutex, IDS[task] if n else 0)

    def _lock(self, mutex):
        super()._lock(mutex)
        self.u32(mutex, IDS.get(self.owner.get(mutex, (None, 0))[0], 0))

    def _unlock(self, mutex):
        super()._unlock(mutex)
        self.u32(mutex, IDS.get(self.owner.get(mutex, (None, 0))[0], 0))

    def save(self, site=None, until=None):
        """The save's task from a call site's start, or on from where it was put aside; True when it is past the capture."""
        start, end = SITES[site] if site else (None, self.end)
        self.end = end
        self.task = 'save'
        if start is None:
            self.uc.context_restore(self.parked.pop('save'))
            start = self.reg('pc')
            self.waits.pop('save', None)
        else:
            self.reg('sp', STACKS['save'])
        self.stop_before = until
        self.uc.emu_start(start | 1, end, count=m4emu.STEPS)
        if self.reg('pc') == end:
            return True
        self.parked['save'] = self.uc.context_save()
        return False

    def held(self, task):
        return {m for m, (o, _) in self.owner.items() if o == task}


def two(e0):
    u = Two(e0)
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, x, d: u._return(IDS[u.task]), begin=SELF, end=SELF)
    u.assignment()
    return u


@pytest.fixture(params=['stock', *BUILDS])
def image(request, unit):
    return ('stock', image_of(unit, None)) if request.param == 'stock' else ('built', image_of(unit, request.param))


@AT_SITES
@pytest.mark.parametrize('until', LOCKS[:2])
def test_a_save_and_a_change_of_snapshot(image, site, until):
    kind, e0 = image
    until = TAKEN[until]                  # the save is put aside just before it takes this one
    u = two(e0)
    assert not u.save(site, until=until)
    held = u.held('save')
    selected = u.run('key', SELECT, (MGR, 1))
    saved = u.save()
    if not selected:
        selected = u.owner.get(u.waits['key'], (None,))[0] in (None, 'key') and u.run('key')
    waiting = {t: u.waits[t] for t, ok in (('save', saved), ('key', selected)) if not ok}
    if kind == 'stock' and until == D:
        assert held == {MG} and waiting == {'save': D, 'key': MG}, 'each holds what the other waits for'
    else:
        assert waiting == {}
        assert all(owner is None for owner, _ in u.owner.values())
    if kind == 'built':
        assert MG not in held or D in held, "the manager's lock is never held without D"


@AT_SITES
def test_the_order_of_a_save_alone(image, site):
    kind, e0 = image
    u = two(e0)
    assert u.save(site)
    first = next(m for _, _, m in u.log if m in (D, MG))
    assert first == (MG if kind == 'stock' else D)
    assert all(owner is None for owner, _ in u.owner.values())


@pytest.mark.parametrize('flags', BUILDS)
def test_the_wrapper_keeps_the_callers_registers_and_stack(flags):
    u = two(image_of(UNIT, flags))
    for i in range(4, 12):
        u.reg(f'r{i}', 0x11110000 + i)
    assert u.save("the editor's save")
    assert [u.reg(f'r{i}') for i in range(6, 12)] == [0x11110000 + i for i in range(6, 12)]
    assert u.reg('sp') == STACKS['save']


@pytest.mark.parametrize('flags', BUILDS)
def test_with_no_model_the_capture_is_called_as_stock_calls_it(flags):
    u = two(image_of(UNIT, flags))
    u.u32(MODEL_AT, 0)
    u.u32(READY, 0)
    assert u.save("the editor's save")
    assert D not in [m for _, _, m in u.log]


@pytest.mark.parametrize('flags', BUILDS)
def test_every_call_is_moved_and_save_fix_is_there_too(flags):
    built, stock = reader(image_of(UNIT, flags)), reader(image_of(UNIT, None))
    calls = {start + 4 for start, _ in SITES.values()}
    u = {'HX Stomp': capture_order.STOMP, 'HX Stomp XL': capture_order.XL}[UNIT]
    assert calls == set(u.calls) == set(calls_of(image_of(UNIT, None), CAPTURE)), 'every bl of the stock image to the capture'
    assert not calls_of(image_of(UNIT, flags), CAPTURE)
    assert all(built(read, 4) != stock(read, 4) for read in READS)


def calls_of(e0, fn):
    out = []
    for _, poff, slen, dst, _ in pa._parse_e0_segments(e0):
        if dst < 0x28000000:
            continue
        for i in range(0, slen - 3, 2):
            h1, h2 = struct.unpack_from('<2H', e0, poff + i)
            if h1 & 0xf800 == 0xf000 and h2 & 0xc000 == 0xc000 and e0[poff + i:poff + i + 4] == pm.bl(dst + i, fn):
                out.append(dst + i)
    return out


@pytest.mark.parametrize('flags', BUILDS)
@pytest.mark.parametrize('lock', LOCKS)
def test_a_save_waits_for_a_lock_holding_none_and_starting_nothing(flags, lock):
    u = two(image_of(UNIT, flags))
    started, lock = [], TAKEN[lock]
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, d: started.append(a), begin=CAPTURE, end=CAPTURE)
    u.hold('key', lock)
    assert not u.save("the editor's save")
    assert u.waits['save'] == lock and u.held('save') == set() and not started
    u.hold('key', lock, 0)
    assert u.save()
    assert len(started) == 1 and u.held('save') == set() and u.reg('primask') == 0


@pytest.mark.parametrize('flags', BUILDS)
def test_a_save_against_holders_that_come_back_again_and_again(flags):
    """Each time the save is let through the lock it waits for, another of the four has been taken: as many rounds as the others
    keep coming, each with nothing held while it waits and nothing of the capture done, and the capture once when they stop."""
    u = two(image_of(UNIT, flags))
    started, rounds = [], 500
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, d: started.append(a), begin=CAPTURE, end=CAPTURE)
    locks = list(TAKEN.values())
    busy = locks[1]
    u.hold('key', busy)
    assert not u.save("the editor's save")
    for n in range(rounds):
        assert u.waits['save'] == busy and u.held('save') == set() and not started, f'round {n}'
        u.hold('key', busy, 0)
        busy = locks[(n + 2) % 4] if locks[(n + 2) % 4] != busy else locks[(n + 3) % 4]
        u.hold('key', busy)
        assert not u.save()
    u.hold('key', busy, 0)
    assert u.save()
    assert len(started) == 1 and u.held('save') == set()


@pytest.mark.parametrize('flags', BUILDS)
@pytest.mark.parametrize('lock', LOCKS)
def test_a_lock_the_save_s_task_holds_already_counts_as_free(flags, lock):
    u = two(image_of(UNIT, flags))
    lock = TAKEN[lock]
    u.hold('save', lock)
    assert u.save("the editor's save")
    assert u.held('save') == {lock}


# -- holders that keep coming back, with stock's own code ------------------------------------------------------------------------------

def tapping(e0):
    u = two(e0)
    for fn, result in SENDS.items():
        u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, r: u._return(r), result, begin=fn, end=fn)
    bpm = bytes([3, 0, 0, 0]) + struct.pack('<f', 120.0)
    u.uc.mem_write(VALUE, bpm)
    u.uc.mem_write(RECORDS + 40 * 16 + 0x20, bpm)
    u.uc.mem_write(CLOCK_RUNS, b'\0')
    return u


HOLDERS = ('a tempo write, again and again', 'a change of snapshot, again and again')


@pytest.mark.parametrize('flags', BUILDS)
@pytest.mark.parametrize('holder', HOLDERS)
def test_a_save_against_a_holder_that_starts_again_as_soon_as_it_can(flags, holder):
    """The holder is stopped while it holds its first lock, and started again as soon as it is done. The save waits once,
    holding nothing, keeps the lock it waited for, and so the next run of the holder waits for the save: one round each time."""
    fn, args, until = (TAP_WRITE, (0, 16, VALUE, 0), D) if holder == HOLDERS[0] else (SELECT, (MGR, 1), MG)
    u = (tapping if fn == TAP_WRITE else two)(image_of(UNIT, flags))
    for n in range(50 if fn == TAP_WRITE else 1):       # select's objects here stand for one run of it
        assert not u.run('key', fn, args, until=until), f'run {n}: the holder is inside'
        assert not u.save("the editor's save"), 'the save waits'
        assert u.held('save') == set()
        lock = u.waits['save']
        assert u.run('key'), 'the holder finishes'
        assert not u.save(until=next(m for m in TAKEN.values() if m != lock)), 'the save has the lock it waited for'
        assert u.held('save') == {lock}
        assert not u.run('key', fn, args) and u.waits['key'] == lock, 'the next run of the holder waits for the save'
        assert u.save(), f'run {n}: one round'
        if fn == TAP_WRITE:
            assert u.run('key')
        assert u.held('key') == set() and all(owner is None for owner, _ in u.owner.values())
