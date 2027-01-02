"""tools/patch_usb_fix.py on the stock files: the audio core's own code of the HX Stomp, HX Stomp XL and Helix Floor runs in unicorn
(an emulator), stock and fixed.

  Control: an editor message comes after every instruction in turn while the computer reads the device status. Stock must stall for
  some of these moments, the fix for none; the same with a second request right after the first.
  Stream: the computer plays and records without a break, editor messages come at chance moments. The stock hardware must send
  words of its own (clicks) with editor messages and none without; the fix none at all, and every word played and recorded must
  come through once and in order.

An estimate, not a measurement: cycles are counted by the Cortex-M0 table plus a few for each peripheral access, at 204 MHz. The
RTOS is a stub (a counter), the other tasks and their interrupt locks are missing. The Floor's results agree with einkahumor's unit
(118 stalls in 9000 reads and clicks on stock, none with the fixes, 2026-12-24); the HX Stomp and XL have been emulated only.

By einkahumor (HX Unbound Floor, branch hx-unbound-for-all, tests/test_usb_fix_models.py, GPL-3.0), fitted to this repo's files.
"""
import functools
import os
import random
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import patch_usb_fix as fix  # noqa: E402

pytestmark = pytest.mark.firmware

M0, MHZ = fix.M0, 204
WORD = MHZ * 1e6 / 384000                                # cycles: eight channels at 48 kHz
CORE, BACK, TOP = 0x2000A000, 0x2000FF00, 0x2000F000     # (free places for the test)
TASK_SP, ISR_SP, QUEUES = 0x20009F00, 0x2000BF00, 0x2000B000
QH, TD, CB = 0x20007000, 0x20007300, 0x20007480         # (as in stock, for the streams)
USB, I2S = 0x40006000, 0x400A2000
CMD, STS, INTR, NAK, NAKEN, SETUP, PRIME, FLUSH, STAT, DONE = (
    0x140, 0x144, 0x148, 0x178, 0x17C, 0x1AC, 0x1B0, 0x1B4, 0x1B8, 0x1BC)
UI, NAKI, IN0, OUT0 = 1, 1 << 16, 1 << 16, 1
W1C = (STS, NAK, SETUP, DONE)
GET_STATUS = bytes([0x80, 0, 0, 0, 0, 0, 2, 0])
AUDIO, EDITOR, OUT, IN = 3, 1, 0, 1                      # endpoints

# where the audio core's functions are; spin: the wait for the second answer to be fetched; stubs: RTOS and controller calls that
# only wait or start something -> what they return
BIG = dict(usb_irq=0x200014F8, i2s_irq=0x200046D4, task=0x20001950, wait=0x200007E4, signal=0x200007EC, setup_cb=0x200018E0,
           callbacks=0x20007480, spin=0x20000E9A, audio_init=0x2000096C, audio_start=0x200009C8, lists_init=0x20002B40,
           editor_init=0x2000388C, editor_left=0x200078EC,
           stubs={0x200007A8: 0, 0x200007C8: 0, 0x2000079C: 0, 0x200012B4: 0, 0x20005148: 0, 0x20002F04: 0, 0x200045F4: 0,
                  0x200005D8: 1, 0x20005124: 0})
HX = dict(usb_irq=0x20002B20, i2s_irq=0x20000BB0, task=0x20001364, wait=0x20004F94, signal=0x20004F9C, setup_cb=0x2000127C,
          callbacks=0x20007480, spin=0x200024D0, audio_init=0x200003CC, audio_start=0x20000428, lists_init=0x20001224,
          editor_init=0x200044F8, editor_left=0x20006920,
          stubs={0x20004F64: 0, 0x20004F78: 0, 0x20004F58: 0, 0x200028E0: 0, 0x200059E4: 0, 0x20003480: 0, 0x20000AD0: 0,
                 0x20002F14: 1, 0x200059C0: 0})
AT = {"Helix_Floor": BIG, "HX_Stomp": HX, "HX_Stomp_XL": {**HX, "editor_left": 0x20006930}}
VARS = {"Helix_Floor": "HELIX_FLOOR_HXF", "HX_Stomp": "HX_STOMP_HXF", "HX_Stomp_XL": "HX_STOMP_XL_HXF"}
READ_CALL = {"Helix_Floor": 0x20001A82, "HX_Stomp": 0x200014D4, "HX_Stomp_XL": 0x200014D4}


@functools.lru_cache(maxsize=None)
def load(path):
    return kp.load_l6ia_from_any(path)[0]


def stock(model):
    path = os.environ.get(VARS[model])
    if not path or not os.path.exists(path):
        pytest.skip(f"{VARS[model]} not set")
    return load(path)


def stock_e0(model):
    return bytes(kp.get_entry_swapped(stock(model), 0))


def core_bytes(e0):
    at, n = fix.core(e0)
    return e0[at:at + n]


def units(model, **kw):
    """-> [(addresses, the stock audio core), (addresses, the fixed one)]"""
    pytest.importorskip("unicorn")
    e0 = stock_e0(model)
    return [(AT[model], core_bytes(x)) for x in (e0, fix.patch_entry0(e0, **kw)[0])]


# -- the stall
class Control:
    """The stall: the USB interrupt and the control task; the computer reads the device status (GET_STATUS, 2 bytes). Time is
    counted in instructions (one run of the interrupt takes about 200)."""

    def __init__(self, unit, in_after=300, out_after=1000, wake=0):
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
        from unicorn import arm_const as c
        self.at, code = unit
        self.c, self.uc = c, Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        self.regs = [getattr(c, f"UC_ARM_REG_R{i}") for i in range(13)] + [
            c.UC_ARM_REG_SP, c.UC_ARM_REG_LR, c.UC_ARM_REG_PC, c.UC_ARM_REG_XPSR]
        self.in_after, self.out_after, self.wake, self.up = in_after, out_after, wake, None
        self.usb = dict.fromkeys((CMD, STS, INTR, NAK, NAKEN, SETUP, PRIME, FLUSH, STAT, DONE), 0)
        self.usb[INTR] = UI | NAKI
        self.sem, self.n, self.todo, self.stage, self.asked = 0, 0, [], None, 0
        u = self.uc
        u.mem_map(M0, 0x10000)
        u.mem_map(USB & ~0xFFF, 0x1000)
        u.mem_write(M0, code)
        w = self.word
        w(CORE + 0x148, QUEUES + 0x400)
        w(CORE + 0x14C, QUEUES)
        w(CORE + 0x150, self.at["callbacks"])
        w(self.at["callbacks"] + 0xB0, CORE)
        w(self.at["callbacks"] + 0x40, self.at["setup_cb"] | 1)                    # endpoint 0 out, endpoint 0 in: as the start-up sets them
        w(self.at["callbacks"] + 0x44, self.at["setup_cb"] | 1)
        u.hook_add(UC_HOOK_MEM_READ, self.read, begin=USB, end=USB + 0xFFF)
        u.hook_add(UC_HOOK_MEM_WRITE, self.write, begin=USB, end=USB + 0xFFF)
        u.reg_write(c.UC_ARM_REG_SP, TASK_SP)
        u.reg_write(c.UC_ARM_REG_R0, CORE)
        self.pc = self.at["task"]

    def word(self, at, v):
        self.uc.mem_write(at, struct.pack("<I", v))

    # -- the controller
    def read(self, uc, access, at, size, value, user):
        self.word(at, self.usb.get(at - USB, 0))

    def write(self, uc, access, at, size, value, user):
        r, value = at - USB, value & 0xFFFFFFFF
        if r in W1C:
            self.usb[r] &= ~value
        elif r == PRIME:
            self.usb[STAT] |= value
            if value & IN0 and self.stage == "data":       # (it reads one answer, no more)
                self.later(self.in_after, self.host_of(self.asked))
        else:
            self.usb[r] = value
        self.nak()

    def nak(self):
        """The NAK interrupt bit follows ENDPTNAK & ENDPTNAKEN (the controller sets and clears it)."""
        self.usb[STS] = self.usb[STS] & ~NAKI | (NAKI if self.usb[NAK] & self.usb[NAKEN] else 0)

    # -- the computer: one request, one read of the answer, then the empty packet that ends it (tried until it is taken)
    def later(self, after, what):
        self.todo.append((self.n + after, what))

    def ask(self):
        self.uc.mem_write(QUEUES + 0x28, GET_STATUS)
        self.usb[STAT] &= ~(IN0 | OUT0)                    # (a new request empties the endpoint)
        self.usb[SETUP] |= 1
        self.usb[STS] |= UI
        self.stage = "data"
        self.asked += 1                                    # (what was due for the request before is off)

    def host_of(self, number):
        return lambda: self.asked == number and self.host()

    def host(self):
        if self.stage == "data" and self.usb[STAT] & IN0:
            self.usb[STAT] &= ~IN0
            self.usb[DONE] |= IN0
            self.usb[STS] |= UI
            self.stage = "status"
            self.later(self.out_after, self.host_of(self.asked))
        elif self.stage == "status":
            if self.usb[STAT] & OUT0:
                self.usb[STAT] &= ~OUT0
                self.usb[DONE] |= OUT0
                self.usb[STS] |= UI
                self.stage = "done"
            else:
                self.usb[NAK] |= OUT0
                self.nak()
                self.later(self.out_after, self.host_of(self.asked))

    def message(self):
        """An editor message is through."""
        self.usb[DONE] |= 1 << EDITOR + 16
        self.usb[STS] |= UI

    # -- the core
    def step(self, count=1):
        self.uc.emu_start(self.pc | 1, 0, count=count)
        self.pc = self.uc.reg_read(self.c.UC_ARM_REG_PC)
        self.n += count

    def ret(self):
        self.pc = self.uc.reg_read(self.c.UC_ARM_REG_LR) & ~1

    def interrupt(self):
        keep = [self.uc.reg_read(r) for r in self.regs]
        at = self.pc
        self.uc.reg_write(self.c.UC_ARM_REG_SP, ISR_SP)
        self.uc.reg_write(self.c.UC_ARM_REG_LR, BACK | 1)
        self.pc = self.at["usb_irq"]
        for _ in range(5000):
            if self.pc == BACK:
                break
            if self.pc == self.at["signal"]:
                self.sem += 1
                self.ret()
                continue
            self.step()
        assert self.pc == BACK, "the interrupt never ends"
        for r, v in zip(self.regs, keep):
            self.uc.reg_write(r, v)
        self.pc = at

    def run(self, limit):
        """Until the task waits for its next event and nothing is due, or `limit` instructions -> the request's stage."""
        end = self.n + limit
        while self.n < end:
            due = [t for t in self.todo if t[0] <= self.n]
            self.todo = [t for t in self.todo if t[0] > self.n]
            for _, what in due:
                what()
            if self.usb[STS] & self.usb[INTR] and not self.uc.reg_read(self.c.UC_ARM_REG_PRIMASK):
                self.interrupt()
                continue
            if self.pc == self.at["wait"]:
                if self.sem and self.wake and self.up is None:
                    self.up = self.n + self.wake           # (the RTOS takes its time, other tasks may run first)
                elif self.sem and self.up and self.n < self.up:
                    self.n = min([self.up] + [t[0] for t in self.todo if t[0] > self.n])
                elif self.sem:
                    self.sem, self.up = self.sem - 1, None
                    self.ret()
                elif self.todo:
                    self.n = min(t[0] for t in self.todo)
                else:
                    break
                continue
            self.step()
        return self.stage


def request(unit, message_at=None, second_after=None, limit=6000, **kw):
    """One request; `message_at` instructions after it an editor message. With `second_after`: a second request that long
    after the first is through, and the message counts from there -> (the last request's stage, instructions, the unit)"""
    f = Control(unit, **kw)
    f.run(5000)                                           # the task starts and waits
    t0 = f.n
    f.ask()
    if second_after is not None:
        while f.stage != "done" and f.n - t0 < limit:
            f.run(1)
        assert f.stage == "done"
        f.later(second_after, f.ask)
        message_at = None if message_at is None else second_after + message_at
    if message_at is not None:
        f.later(message_at, f.message)
    stage = f.run(limit)
    assert f.asked == (1 if second_after is None else 2)
    return stage, f.n - t0, f


def stalls(unit, cases, **kw):
    """-> {case: where the task is stuck}; a case is (message_at, second_after)"""
    out = {}
    for message_at, second_after in cases:
        stage, _, f = request(unit, message_at, second_after, **kw)
        if stage != "done":
            out[message_at, second_after] = f.pc
    return out


def spinning(unit, places):
    return {p - unit[0]["spin"] for p in places} <= {0, 2, 4}


@pytest.mark.parametrize("model", AT)
def test_a_request_alone(model):
    for unit in units(model):
        stage, n, f = request(unit)
        assert stage == "done" and f.pc == unit[0]["wait"] and not f.usb[SETUP]


@pytest.mark.parametrize("in_after, wake, step", ((300, 0, 1), (50, 0, 7), (1500, 0, 7), (300, 4000, 13)))
@pytest.mark.parametrize("model", AT)
def test_an_editor_message_at_every_instruction(model, in_after, wake, step):
    """wake: how long the task takes to start after its event."""
    stock, fixed = units(model)
    kw = dict(in_after=in_after, wake=wake, out_after=1000 + 2 * wake, limit=6000 + 9 * wake)
    span = request(stock, **kw)[1] + 40
    cases = [(k, None) for k in range(0, span, step)]
    a, b = (stalls(unit, cases, **kw) for unit in (stock, fixed))
    print(f"{model}: the computer reads {in_after} instructions after the answer, the task starts after {wake}: stock stalls at "
          f"{len(a)} of {len(cases)} moments ({min(a, default=[None])[0]}..{max(a, default=[None])[0]}), the fix at {len(b)}")
    assert a and spinning(stock, a.values())
    assert not b


@pytest.mark.parametrize("model", AT)
def test_a_second_request_after_the_first(model):
    stock, fixed = units(model)
    cases = [(None, d) for d in range(0, 600, 5)] + [(m, d) for d in range(0, 600, 40) for m in range(0, 300, 10)]
    a, b = (stalls(unit, cases) for unit in (stock, fixed))
    print(f"{model}: a second request: stock stalls at {len(a)} of {len(cases)} moments, the fix at {len(b)}")
    assert a and spinning(stock, a.values()) and all(m is not None for m, _ in a)
    assert not b


# -- the click
def cycles(op):
    if op >> 11 in (0x1D, 0x1E, 0x1F):                   # bl, mrs/msr, isb
        return 4
    top, count = op >> 12, bin(op & 0xFF).count("1")
    if top == 4:
        return 2 if op >> 11 == 9 else 3 if op >> 8 == 0x47 else 1
    if top == 0xB and op >> 9 & 3 == 2:                  # push, pop
        return 1 + count + (op >> 8 & 1) * (4 if op >> 11 & 1 else 1)
    return {5: 2, 6: 2, 7: 2, 8: 2, 9: 2, 0xC: 1 + count}.get(top, 3 if op >> 11 == 0x1C else 1)


class Stream:
    """The click: the I2S interrupt, the USB interrupt and the start-up of the streams, with a clock, the I2S hardware (two queues
    of 8 words) and the USB controller. The computer plays and records without a break; editor messages come at chance moments
    (a refused packet, the request, 0.4 ms later the reply)."""

    def __init__(self, unit, seed=0, slow=4):
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
        from unicorn import arm_const as c
        self.adr, code = unit
        self.uc, self.rnd, self.slow = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS), random.Random(seed), slow
        self.R = [getattr(c, f"UC_ARM_REG_R{i}") for i in range(13)]
        self.SP, self.LR, self.PC, self.MASK = c.UC_ARM_REG_SP, c.UC_ARM_REG_LR, c.UC_ARM_REG_PC, c.UC_ARM_REG_PRIMASK
        self.kept = self.R + [self.SP, self.LR, c.UC_ARM_REG_XPSR]
        self.t, self.level, self.last, self.cost = 0.0, 9, None, {}
        self.events, self.usb = [], dict.fromkeys((STS, INTR, NAK, NAKEN, SETUP, PRIME, FLUSH, STAT, DONE), 0)
        self.usb[INTR], self.usb[NAKEN] = UI | NAKI, 1 << EDITOR                  # (as after the computer has set it up)
        self.tx, self.rx, self.on, self.irq_on, self.next = [], [], [False, False], False, None
        self.slot, self.count, self.sent, self.dry, self.lost, self.full = self.rnd.randrange(8), 0, [], [], 0, 0
        self.wants, self.waits, self.at_td = None, [], {}
        self.played, self.recorded, self.missed, self.messages = 0, [], 0, 0
        u = self.uc
        u.mem_map(M0, 0x10000)
        for page in (USB, I2S, 0xE000E000):
            u.mem_map(page, 0x1000)
        u.mem_write(M0, code)
        u.hook_add(UC_HOOK_CODE, self.step)
        u.hook_add(UC_HOOK_MEM_READ, self.read, begin=USB, end=0xE000EFFF)
        u.hook_add(UC_HOOK_MEM_WRITE, self.write, begin=USB, end=0xE000EFFF)
        u.reg_write(self.SP, TOP)
        for at, v in ((CORE + 0x148, TD), (CORE + 0x14C, QH), (CORE + 0x150, CB), (CB + 0xB0, CORE), (CB + 0xB4, USB),
                      (CORE, 0x101), (CORE + 2 + 2 * AUDIO, 0x101)):                  # (open; endpoint 3 isochronous)
            self.put(at, v)
        self.call(self.adr["audio_init"], CORE)
        self.call(self.adr["lists_init"])
        self.call(self.adr["editor_init"], CORE)
        self.put(CB + 0x40, self.adr["setup_cb"] | 1)
        self.put(CB + 0x44, self.adr["setup_cb"] | 1)
        self.call(self.adr["audio_start"])

    def put(self, at, v):
        self.uc.mem_write(at, struct.pack("<I", v & 0xFFFFFFFF))

    def get(self, at):
        return struct.unpack("<I", self.uc.mem_read(at, 4))[0]

    # -- the peripherals
    def read(self, uc, access, at, size, value, user):
        self.t += self.slow
        self.clock()
        if at == I2S + 0x10:
            self.put(at, len(self.rx) << 8 | len(self.tx) << 16)
        elif at == I2S + 0xC:
            self.put(at, self.rx.pop(0))
        elif at - USB in self.usb:
            self.put(at, self.usb[at - USB])

    def write(self, uc, access, at, size, value, user):
        self.t += self.slow
        self.clock()
        v, r = value & 0xFFFFFFFF, at - USB
        if at == I2S + 8:
            if len(self.tx) < 8:
                self.tx.append(v)
            else:
                self.full += 1
        elif at in (I2S, I2S + 4):
            self.on[at - I2S >> 2] = not v & 0x18
            if all(self.on) and self.next is None:
                self.next = self.t + WORD * self.rnd.random()
        elif at in (0xE000E100, 0xE000E180) and v >> 28 & 1:
            self.irq_on = at == 0xE000E100
        elif r in (STS, NAK, SETUP, DONE):
            self.usb[r] &= ~v
            self.nak()
        elif r == PRIME:
            self.usb[STAT] |= v
        elif r in self.usb:
            self.usb[r] = v
            self.nak()

    def nak(self):
        self.usb[STS] = self.usb[STS] & ~NAKI | (NAKI if self.usb[NAK] & self.usb[NAKEN] else 0)

    def clock(self):
        while self.next is not None and self.next <= self.t:
            if self.tx:
                self.sent.append(self.tx.pop(0))
            else:
                self.dry.append(self.next / MHZ)          # nothing there: the hardware sends a word of its own
            if len(self.rx) < 8:
                self.rx.append(self.count << 1 | (self.slot == 0))
            else:
                self.lost += 1
            self.slot, self.count, self.next = self.slot + 1 & 7, self.count + 1, self.next + WORD
        while self.events and self.events[0][0] <= self.t:
            self.events.pop(0)[2]()
        if self.wants is None and self.level > 0 and self.i2s():
            self.wants = self.t

    # -- the computer
    def packet(self, end, way):
        """The controller works off the next transfer of the endpoint's list, as the hardware does."""
        bit, key = 1 << end + 16 * way, (end, way)
        at = self.at_td.get(key) or self.get(QH + 64 * (2 * end + way) + 8) & ~31
        token = self.get(at + 4) if self.usb[STAT] & bit else 0
        if not token & 0x80:
            self.missed += end == AUDIO
            self.at_td[key] = None
            return
        size, room, where = 192, token >> 16 & 0x7FFF, self.get(at + 8)
        if key == (AUDIO, OUT):
            self.uc.mem_write(where, struct.pack("<48I", *(self.played + i + 1 << 1 for i in range(48))))
            self.played += 48
        elif key == (AUDIO, IN):
            size = room
            self.recorded += struct.unpack(f"<{size // 4}I", self.uc.mem_read(where, size))
        elif end == EDITOR:
            size = 16
            self.messages += 1
            self.at(self.t / MHZ + 150, lambda: self.uc.mem_write(self.adr["editor_left"], b"\0\0"))        # the task has read it all
        self.put(at + 4, token & 0xFF7F | max(room - size, 0) << 16)
        link = self.get(at)
        self.at_td[key] = None if link & 1 else link & ~31
        if link & 1:
            self.usb[STAT] &= ~bit
        self.usb[DONE] |= bit
        self.usb[STS] |= UI

    def refuse(self):
        """The computer has a message, but the endpoint isn't open for one: the interrupt opens it."""
        if not self.usb[STAT] & 1 << EDITOR:
            self.usb[NAK] |= 1 << EDITOR
            self.nak()

    def reply(self):
        self.usb[DONE] |= 1 << EDITOR + 16
        self.usb[STS] |= UI

    def at(self, us, what):
        self.events.append((us * MHZ, len(self.events), what))
        self.events.sort(key=lambda e: e[:2])

    def stream(self, ms, every=None):
        """`every`: about that many us between two editor messages."""
        start, apart = self.t / MHZ, self.rnd.uniform(10, 100)
        for i in range(ms * 8):
            self.at(start + i * 125 + 5, lambda: self.packet(AUDIO, IN))
            self.at(start + i * 125 + 5 + apart, lambda: self.packet(AUDIO, OUT))
        us = 3000
        while every and us < ms * 1000 - 1000:
            us += every * self.rnd.uniform(.5, 1.5)
            for after, what in ((0, self.refuse), (self.rnd.uniform(0, 125), lambda: self.packet(EDITOR, OUT)),
                                (400 + self.rnd.uniform(0, 125), self.reply)):
                self.at(start + us + after, what)
        self.idle(ms * 1000 * MHZ)
        return self

    # -- the core
    def i2s(self):
        return self.irq_on and len(self.rx) >= 4

    def due(self):
        if self.level > 0 and self.i2s():
            return self.adr["i2s_irq"], 0
        if self.level > 1 and self.usb[STS] & self.usb[INTR]:
            return self.adr["usb_irq"], 1

    def step(self, uc, at, size, user):
        if self.last and at != self.last:
            self.t += 2                                    # a branch taken
        if at not in self.cost:
            self.cost[at] = cycles(struct.unpack("<H", uc.mem_read(at, 2))[0])
        self.t += self.cost[at]
        self.last = at + size
        self.clock()
        if at in self.adr["stubs"] or at == BACK or not uc.reg_read(self.MASK) and self.due():
            uc.emu_stop()                                  # (before this instruction)

    def go(self, pc):
        while pc != BACK:
            self.last = None
            due = None if self.uc.reg_read(self.MASK) else self.due()
            if due:
                self.interrupt(*due)
            elif pc in self.adr["stubs"]:
                self.uc.reg_write(self.R[0], self.adr["stubs"][pc])
                pc = self.uc.reg_read(self.LR) & ~1
            else:
                self.uc.emu_start(pc | 1, 0xFFFFFFFE)
                pc = self.uc.reg_read(self.PC) & ~1

    def interrupt(self, vector, level):
        keep, was = [self.uc.reg_read(r) for r in self.kept], self.level
        self.t += 16
        self.level = level
        if level == 0:
            self.waits.append((self.t - self.wants) / MHZ if self.wants else 0)
        self.uc.reg_write(self.SP, keep[13] - 32 & ~7)
        self.uc.reg_write(self.LR, BACK | 1)
        self.go(vector)
        self.t += 16
        self.level = was
        if level == 0:
            self.wants = None
            self.clock()
        for r, v in zip(self.kept, keep):
            self.uc.reg_write(r, v)

    def call(self, at, *args):
        for r, v in zip(self.R, args):
            self.uc.reg_write(r, v)
        self.uc.reg_write(self.LR, BACK | 1)
        self.go(at)

    def idle(self, long):
        end = self.t + long
        while self.t < end:
            due = self.due()
            if due:
                self.interrupt(*due)
                continue
            self.t = min([end, self.next or end] + [e[0] for e in self.events[:1]])
            self.clock()

    # -- the results
    def clicks(self):
        """Words the hardware had to send itself, after the start (ms)."""
        return [round(us / 1000, 2) for us in self.dry if us > 2000]

    def queue(self):
        return len(self.tx) + len(self.rx)


def in_order(words):
    """The numbers from the first real word on: one up each time? (bit 0 is the frame mark)"""
    n = [w >> 1 for w in words if w >> 1]
    return len(n) > 1000 and all(b == a + 1 for a, b in zip(n, n[1:]))


@pytest.mark.parametrize("model", AT)
def test_stock_clicks_with_an_editor_only(model):
    stock, _ = units(model)
    quiet = [Stream(stock, n).stream(40) for n in range(3)]
    assert not any(f.clicks() for f in quiet) and all(in_order(f.sent) and in_order(f.recorded) for f in quiet)
    runs = [Stream(stock, n).stream(60, every=700) for n in range(6)]
    clicks = [f.clicks() for f in runs]
    print(f"{model}: stock, clicks at (ms):", clicks, "queue", [f.queue() for f in runs],
          "longest wait %.1f us" % max(max(f.waits) for f in runs), "messages", [f.messages for f in runs])
    assert sum(map(bool, clicks)) >= 3
    assert all(len(c) <= 3 for c in clicks)                # each leaves a word more in the queue: it ends by itself


@pytest.mark.parametrize("stall, slow", ((False, 4), (True, 4), (False, 12)))
@pytest.mark.parametrize("model", AT)
def test_the_fix_never_clicks(model, stall, slow):
    _, fixed = units(model, stall=stall)
    runs = [Stream(fixed, n, slow).stream(60, every=700) for n in range(6)]
    wait = max(max(f.waits) for f in runs)
    print(f"{model}: click fix{' and stall fix' if stall else ''}, slow {slow}: longest wait {wait:.1f} us")
    for f in runs:
        assert not f.clicks() and not f.lost and not f.full and not f.missed
        assert f.queue() == 6                              # stock starts with 4: three words' time to spare, not one
        assert in_order(f.sent) and in_order(f.recorded)
    assert wait < 7.8 - 2.6                                # of the three words' time one is still left


@pytest.mark.parametrize("model", AT)
def test_the_start_moves_by_an_even_number_of_words(model):
    for n in range(6):
        a, b = (Stream(unit, n).stream(4) for unit in units(model))
        assert b.queue() - 4 == 2, (a.queue(), b.queue())


# -- the file
@pytest.mark.parametrize("model", AT)
def test_only_these_places_change(model):
    """Of the whole archive only the places in the audio core and Entry 0's checksum change; twice is as once."""
    data = stock(model)
    new = fix.patch(data, log=lambda *a: None)
    assert fix.patch(new, log=lambda *a: None) == new and len(new) == len(data)
    for i in range(1, len(l6ia.parse(data))):
        assert kp.get_entry_swapped(data, i) == kp.get_entry_swapped(new, i)
    a, b = stock_e0(model), bytes(kp.get_entry_swapped(new, 0))
    c, start = fix.places_of(a), fix.core(a)[0]
    places = fix.stall_places(c) + fix.click_places(c)
    ok = {8, 9, 10, 11} | {start + at - M0 + i for at, x, _ in places for i in range(len(x))}          # (8..11: the checksum)
    assert len(a) == len(b) and {i for i in range(len(a)) if a[i] != b[i]} <= ok and a[8:12] != b[8:12]
    assert all(b[start + at - M0:][:len(x)] == x for at, x, _ in places)
    assert len(places[0][1]) == c["size"]


@pytest.mark.parametrize("model", AT)
def test_another_byte_is_refused(model):
    e0, c = stock_e0(model), fix.places_of(stock_e0(model))
    for at, _, _ in fix.stall_places(c) + fix.click_places(c):
        odd = bytearray(e0)
        odd[fix.core(e0)[0] + at - M0] ^= 1
        with pytest.raises(SystemExit, match="neither stock nor fixed"):
            fix.patch_entry0(bytes(odd))


@pytest.mark.parametrize("model", AT)
def test_nothing_jumps_into_the_places(model):
    """No branch lands inside a rewritten place, and the reader has one caller."""
    c = fix.places_of(stock_e0(model))
    core = core_bytes(stock_e0(model))
    code = struct.unpack("<%dH" % (0x5800 // 2), core[:0x5800])
    small = c["checks"] + (*c["done"], c["again"], c["mark"])
    callers = []
    for i, x in enumerate(code[:-1]):
        at, to, y = M0 + 2 * i, None, code[i + 1]
        if x >> 12 == 0xD and x >> 8 & 15 < 14:
            to = at + 4 + 2 * ((x & 0xFF) - (x & 0x80) * 2)
        elif x >> 11 == 0x1C:
            to = at + 4 + 2 * ((x & 0x7FF) - (x & 0x400) * 2)
        elif x >> 11 == 0x1E and y >> 14 == 3 and y & 0x1000:
            s = x >> 10 & 1
            to = at + 4 - (s << 24) + ((1 ^ (y >> 13 & 1) ^ s) << 23) + ((1 ^ (y >> 11 & 1) ^ s) << 22) + ((x & 0x3FF) << 12) + ((y & 0x7FF) << 1)
        if to is None:
            continue
        callers += [at] * (to == c["read"])
        assert not any(p < to < p + 4 for p in small), hex(at)
        assert not c["read"] < to < c["read"] + c["size"] or c["read"] <= at < c["read"] + c["size"], hex(at)
    assert callers == [READ_CALL[model]]


def test_every_build_has_it():
    """All three ways to an image run the step, without a setting."""
    for name, step in (("build.py", '    run(py, "tools/patch_usb_fix.py", image, titled)\n'),
                       ("web/firmware-worker.js", '\n         ["tools/patch_usb_fix.py", "build/nam_lite.l6ia"'),
                       ("tools/floor_overlay.py", "\n    data = patch_usb_fix.patch(data) ")):
        assert step in (ROOT / name).read_text(), name
