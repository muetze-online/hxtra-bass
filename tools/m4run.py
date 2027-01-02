"""m4run - runs functions of a unit's firmware: the part of a Cortex-M4 that the Global Settings menu needs, in plain Python.

hxedit_settings.py reads the catalog of settings with it. Plain Python, so that the setup page can do it too: Pyodide has no unicorn. The tests
check it against unicorn (tests/test_m4run.py). It knows the instructions that menu uses and their near relatives; any other raises Unknown
instead of doing something else, so a catalog is never made from a guess.

    core = Core([(0x10000000, 0x100000), ...])      the memory, as (first address, size)
    core.load(at, code); core.write(at, data)       code goes in with load, which forgets what was decoded before
    core.r[0] = 1; core.run(at, stop)               runs from AT until the program counter is STOP
"""
import struct

MASK = 0xffffffff
SP, LR, PC = 13, 14, 15


class Fault(Exception):
    """The code did what a unit would stop at: an address without memory, a jump to ARM code."""


class Unknown(Exception):
    """An instruction this does not know."""


def signed(value, bits):
    return value - (1 << bits) if value >> (bits - 1) & 1 else value


def rotated(value, by):
    by &= 31
    return (value >> by | value << (32 - by)) & MASK


def to_float(word):
    return struct.unpack('<f', struct.pack('<I', word))[0]


def to_word(value):
    try:
        return struct.unpack('<I', struct.pack('<f', value))[0]
    except OverflowError:
        return 0x7f800000 if value > 0 else 0xff800000


def shifted(kind, value, by, carry):
    """(VALUE shifted BY bits, the carry) for the shift KIND 0 left, 1 right, 2 right with the sign, 3 rotated; BY is 0..255."""
    if not by:
        return value, carry
    if kind == 0:
        return value << by & MASK, value << by >> 32 & 1
    if kind == 1:
        return value >> by, value >> (by - 1) & 1
    if kind == 2:
        value = signed(value, 32)
        return value >> by & MASK, value >> (by - 1) & 1
    value = rotated(value, by)
    return value, value >> 31


def register_list(bits):
    return [k for k in range(16) if bits >> k & 1]


class Core:
    def __init__(self, memory):
        self.memory = [(base, base + size, bytearray(size)) for base, size in memory]
        self.r = [0] * 16
        self.s = [0] * 32                                   # the floating point registers, as words
        self.n = self.z = self.c = self.v = 0
        self.compared = (0, 0, 0, 0)                        # the floating point unit's own flags
        self.ge = 0                                         # uadd8's, for sel
        self.decoded = {}                                   # {address: (function, size)}

    # ---------------------------------------------------------------- memory
    def _at(self, at, size):
        for first, end, data in self.memory:
            if first <= at and at + size <= end:
                return data, at - first
        raise Fault(f'no memory at {at:#x}')

    def read(self, at, size):
        data, off = self._at(at, size)
        return bytes(data[off:off + size])

    def write(self, at, new):
        data, off = self._at(at, len(new))
        data[off:off + len(new)] = new

    def load(self, at, code):
        self.write(at, code)
        self.decoded.clear()

    def get(self, at, size):
        data, off = self._at(at & MASK, size)
        return int.from_bytes(data[off:off + size], 'little')

    def put(self, at, size, value):
        data, off = self._at(at & MASK, size)
        data[off:off + size] = (value & (1 << 8 * size) - 1).to_bytes(size, 'little')

    # ---------------------------------------------------------------- running
    def run(self, at, stop, most=100000):
        """Run from AT until the program counter is STOP, at most MOST instructions. Whether it got there."""
        r, decoded = self.r, self.decoded
        r[PC], stop = at & ~1, stop & ~1
        while r[PC] != stop:
            if not most:
                return False
            most -= 1
            pc = r[PC]
            step = decoded.get(pc)
            if step is None:
                self._decode(pc)
                step = decoded[pc]
            r[PC] = pc + step[1]
            step[0]()
        return True

    def _jump(self, to):
        if not to & 1:
            raise Fault(f'a jump to ARM code at {to:#x}')
        self.r[PC] = to & ~1

    def _set(self, reg, value):
        if reg == PC:
            self._jump(value)
        else:
            self.r[reg] = value

    def _nz(self, value):
        self.n, self.z = value >> 31, int(not value)

    def _add(self, a, b, carry, flags):
        """a + b + carry; a subtraction is a + ~b + 1."""
        total = a + b + carry
        value = total & MASK
        if flags:
            self._nz(value)
            self.c, self.v = total >> 32, ((a ^ value) & (b ^ value)) >> 31
        return value

    def _holds(self, cond):
        """A function that says whether the condition COND holds."""
        test = (lambda: self.z, lambda: self.c, lambda: self.n, lambda: self.v, lambda: self.c and not self.z, lambda: self.n == self.v,
                lambda: self.n == self.v and not self.z, lambda: True)[cond >> 1]
        return (lambda: not test()) if cond & 1 and cond < 14 else test

    # ---------------------------------------------------------------- decoding: each instruction once, to a function
    def _decode(self, pc):
        h = self.get(pc, 2)
        if h >> 8 != 0xbf or not h & 15:
            self.decoded[pc] = self._one(pc, False)
            return
        first, mask = h >> 4 & 15, h & 15                       # IT: one to four instructions with a condition
        conds = [first]
        while mask & 7:
            conds.append(first & 14 | mask >> 3)
            mask = mask << 1 & 15
        if first >= 14:
            raise Unknown(f'{h:04x} at {pc:#x}')
        at, steps = pc + 2, {pc: (lambda: None, 2)}
        for cond in conds:
            do, size = self._one(at, True)
            steps[at] = self._if(self._holds(cond), do), size
            at += size
        self.decoded.update(steps)

    @staticmethod
    def _if(holds, do):
        def step():
            if holds():
                do()
        return step

    def _one(self, pc, in_it):
        """(what the instruction at PC does, its size)."""
        h = self.get(pc, 2)
        if h >> 11 >= 0x1d:
            j = self.get(pc + 2, 2)
            do, size = self._wide(pc + 4, h, j), 4
            text = f'{h:04x} {j:04x}'
        else:
            do, size, text = self._narrow(pc + 4, h, not in_it), 2, f'{h:04x}'
        if do is None:
            raise Unknown(f'{text} at {pc:#x}')
        return do, size

    def _narrow(self, here, h, flags):
        """A 16-bit instruction; HERE is the program counter as it reads it, FLAGS whether arithmetic sets them (not in an IT block)."""
        r, get, put, add = self.r, self.get, self.put, self._add
        top, d, n, m = h >> 11, h & 7, h >> 3 & 7, h >> 6 & 7
        if top < 3:                                             # lsls, lsrs, asrs by a number; movs
            by = h >> 6 & 31 or (32 if top else 0)

            def do():
                value, carry = shifted(top, r[n], by, self.c)
                r[d] = value
                if flags:
                    self._nz(value)
                    self.c = carry
        elif top == 3:                                          # adds, subs
            number, minus = h >> 10 & 1, h >> 9 & 1

            def do():
                b = m if number else r[m]
                r[d] = add(r[n], b ^ MASK, 1, flags) if minus else add(r[n], b, 0, flags)
        elif top < 8:                                           # movs, cmp, adds, subs with a number
            d, number, op = h >> 8 & 7, h & 255, top & 3

            def do():
                if op == 0:
                    r[d] = number
                    if flags:
                        self._nz(number)
                elif op == 1:
                    add(r[d], number ^ MASK, 1, True)
                elif op == 2:
                    r[d] = add(r[d], number, 0, flags)
                else:
                    r[d] = add(r[d], number ^ MASK, 1, flags)
        elif h >> 10 == 16:
            do = self._two_registers(h >> 6 & 15, d, n, flags)
        elif h >> 10 == 17:                                     # add, cmp, mov of any register; bx, blx
            op, d, m = h >> 8 & 3, h & 7 | h >> 4 & 8, h >> 3 & 15
            if op == 3 and (h & 7 or m == PC):
                return None

            def value(k):
                return here if k == PC else r[k]

            def do():
                if op == 1:
                    add(value(d), value(m) ^ MASK, 1, True)
                elif op == 3:
                    to = r[m]
                    if h & 128:
                        r[LR] = here - 1
                    self._jump(to)
                else:
                    new = value(m) if op else value(d) + value(m) & MASK
                    r[d] = new & ~1 if d == PC else new
        elif top == 9:
            at, d = (here & ~3) + (h & 255) * 4, h >> 8 & 7

            def do():
                r[d] = get(at, 4)
        elif h >> 12 == 5:                                      # [rn, rm]
            op = h >> 9 & 7
            size, sign = ((4, 0), (2, 0), (1, 0), (1, 1), (4, 0), (2, 0), (1, 0), (2, 1))[op]
            do = self._move(size, sign, op > 2, d, lambda: r[n] + r[m])
        elif 12 <= top < 18:                                    # [rn, #number]
            size = (4, 1, 2)[top - 12 >> 1]
            off = (h >> 6 & 31) * size
            do = self._move(size, 0, top & 1, d, lambda: r[n] + off)
        elif top in (18, 19):                                   # [sp, #number]
            off = (h & 255) * 4
            do = self._move(4, 0, top & 1, h >> 8 & 7, lambda: r[SP] + off)
        elif top in (20, 21):                                   # adr; add rd, sp, #number
            d, off = h >> 8 & 7, (h & 255) * 4

            def do():
                r[d] = (r[SP] if top & 1 else here & ~3) + off
        elif h >> 8 == 0xb0:
            off = (h & 127) * (-4 if h & 128 else 4)

            def do():
                r[SP] = r[SP] + off & MASK
        elif h >> 12 == 11:
            return self._miscellaneous(here, h, d, n)
        elif h >> 12 == 12:                                     # ldmia, stmia
            regs, n, load = register_list(h & 255), h >> 8 & 7, h >> 11 & 1
            return self._several(n, regs, load, False, not (load and n in regs)) if regs else None
        elif h >> 12 == 13 and h >> 8 & 15 < 14:
            do = self._if(self._holds(h >> 8 & 15), self._branch(here + 2 * signed(h & 255, 8)))
        elif top == 28:
            do = self._branch(here + 2 * signed(h & 2047, 11))
        else:
            return None
        return do

    def _branch(self, to):
        def do():
            self.r[PC] = to
        return do

    def _two_registers(self, op, d, n, flags):
        r, add = self.r, self._add
        if op in (2, 3, 4, 7):                                  # shifts by a register
            return self._shift((0, 1, 2, None, None, 3)[op - 2], d, d, n, flags)
        if op in (5, 6, 9, 10, 11):                             # adcs, sbcs, rsbs, cmp, cmn
            def do():
                a, b = r[d], r[n]
                if op == 5:
                    r[d] = add(a, b, self.c, flags)
                elif op == 6:
                    r[d] = add(a, b ^ MASK, self.c, flags)
                elif op == 9:
                    r[d] = add(b ^ MASK, 0, 1, flags)
                else:
                    add(a, b ^ MASK if op == 10 else b, op == 10, True)
            return do
        work = {0: lambda a, b: a & b, 1: lambda a, b: a ^ b, 8: lambda a, b: a & b, 12: lambda a, b: a | b, 13: lambda a, b: a * b & MASK,
                14: lambda a, b: a & ~b, 15: lambda a, b: b ^ MASK}[op]

        def do():
            value = work(r[d], r[n])
            if op != 8:                                         # tst only compares
                r[d] = value
            if flags or op == 8:
                self._nz(value)
        return do

    def _shift(self, kind, d, n, m, flags):
        r = self.r

        def do():
            value, carry = shifted(kind, r[n], r[m] & 255, self.c)
            r[d] = value
            if flags:
                self._nz(value)
                self.c = carry
        return do

    def _move(self, size, sign, load, t, where):
        """A load or a store of register T at the address WHERE() gives."""
        def do():
            if not load:
                self.put(where(), size, self.r[t])
                return
            value = self.get(where(), size)
            self._set(t, signed(value, 8 * size) & MASK if sign else value)
        return do

    def _several(self, n, regs, load, before, back):
        """ldm, stm, push and pop: REGS at [rn], BEFORE: below it; BACK: rn goes along."""
        r, size = self.r, 4 * len(regs)

        def do():
            at = r[n] - size if before else r[n]
            if load:
                values = [self.get(at + 4 * k, 4) for k in range(len(regs))]
            else:
                values = [r[k] for k in regs]
                for k, value in enumerate(values):
                    self.put(at + 4 * k, 4, value)
            if back:
                r[n] = (at if before else at + size) & MASK
            if load:
                for k, value in zip(regs, values):
                    self._set(k, value)
        return do

    def _extend(self, kind, d, m, by=0):
        """sxth, sxtb, uxth, uxtb (KIND 0..3) of register M turned right BY bits."""
        r, bits = self.r, 8 if kind & 1 else 16

        def do():
            value = rotated(r[m], by) & (1 << bits) - 1
            r[d] = value if kind & 2 else signed(value, bits) & MASK
        return do

    def _miscellaneous(self, here, h, d, n):
        r, op = self.r, h >> 8 & 15
        if op in (1, 3, 9, 11):                                 # cbz, cbnz
            to, other = here + ((h >> 9 & 1) << 6 | (h >> 3 & 31) << 1), h >> 11 & 1
            return self._if(lambda: (r[d] != 0) == other, self._branch(to))
        if op == 2:
            return self._extend(h >> 6 & 3, d, n)
        if op in (4, 5, 12, 13):                                # push, pop
            load = op > 5
            regs = register_list(h & 255) + ([PC if load else LR] if h & 256 else [])
            return self._several(SP, regs, load, not load, True) if regs else None
        if op == 10 and h >> 6 & 3 != 2:                        # rev, rev16, revsh
            kind = h >> 6 & 3

            def do():
                b = r[n].to_bytes(4, 'little')
                r[d] = (int.from_bytes(b, 'big') if kind == 0 else b[1] | b[0] << 8 | b[3] << 16 | b[2] << 24 if kind == 1 else
                        signed(b[0] << 8 | b[1], 16) & MASK)
            return do
        return (lambda: None) if h == 0xbf00 else None

    def _wide(self, here, h, j):
        """A 32-bit instruction, or None."""
        r, group = self.r, h >> 9
        n, t, d, m = h & 15, j >> 12, j >> 8 & 15, j & 15
        if h >> 11 == 0x1e:
            return self._branch_wide(here, h, j) if j >> 15 else self._with_number(here, h, j, n, d)
        if group == 0x75:                                       # a shifted register
            kind, by = j >> 4 & 3, (j >> 12 & 7) << 2 | j >> 6 & 3
            if j >> 15 or kind == 3 and not by:                 # rrx
                return None
            by = by or (32 if kind else 0)
            return self._arithmetic(h >> 5 & 15, h >> 4 & 1, n, d, lambda: shifted(kind, r[m], by, self.c))
        if group == 0x74:
            return self._two_or_more(here, h, j, n, t, d, m)
        if group == 0x7c:
            return self._one_register(here, h, j, n, t, m)
        if h >> 8 == 0xfa and t == 15:
            op, sub = h >> 4 & 15, j >> 4 & 15
            if op < 8 and not sub:
                return self._shift(op >> 1, d, n, m, op & 1)
            if op in (0, 1, 4, 5) and n == 15 and sub & 12 == 8:
                return self._extend(op >> 2 | (op & 1) << 1, d, m, 8 * (sub & 3))
            if op == 11 and sub == 8 and n == m:
                def do():
                    r[d] = 32 - r[m].bit_length()               # clz
                return do
            if op == 8 and sub == 4:
                return self._uadd8(d, n, m)
            if op == 10 and sub == 8:
                def do():
                    mask = sum(255 << 8 * k for k in range(4) if self.ge >> k & 1)
                    r[d] = r[n] & mask | r[m] & ~mask           # sel
                return do
            return None
        if h >> 8 == 0xfb:
            return self._multiply(h >> 4 & 15, j >> 4 & 15, n, t, d, m)
        if h >> 8 in (0xec, 0xed, 0xee):
            return self._floating(here, h, j)
        return None

    def _branch_wide(self, here, h, j):
        sign, j1, j2 = h >> 10 & 1, j >> 13 & 1, j >> 11 & 1
        if j >> 12 & 1:                                         # b.w, bl
            to = self._branch(here + signed(sign << 24 | (j1 ^ sign ^ 1) << 23 | (j2 ^ sign ^ 1) << 22 | (h & 1023) << 12 | (j & 2047) << 1, 25))
            if not j >> 14 & 1:
                return to

            def do():
                self.r[LR] = here | 1
                to()
            return do
        if j >> 14 == 2 and h >> 6 & 15 < 14:
            return self._if(self._holds(h >> 6 & 15),
                            self._branch(here + signed(sign << 20 | j2 << 19 | j1 << 18 | (h & 63) << 12 | (j & 2047) << 1, 21)))
        if h == 0xf3bf and j >> 8 == 0x8f and j >> 4 & 15 in (4, 5, 6):     # dsb, dmb, isb
            return lambda: None
        return None

    def _with_number(self, here, h, j, n, d):
        r = self.r
        number = (h >> 10 & 1) << 11 | (j >> 12 & 7) << 8 | j & 255
        if not h >> 9 & 1:                                      # a number of eight bits, repeated or turned
            low = number & 255
            if number >> 10:
                value = rotated(low | 128, number >> 7)
                return self._arithmetic(h >> 5 & 15, h >> 4 & 1, n, d, lambda: (value, value >> 31))
            value = (low, low << 16 | low, low << 24 | low << 8, low * 0x1010101)[number >> 8 & 3]
            return self._arithmetic(h >> 5 & 15, h >> 4 & 1, n, d, lambda: (value, self.c))
        op = h >> 4 & 31
        if op in (0, 10):                                       # addw, subw, adr.w
            off = -number if op else number

            def do():
                r[d] = (here & ~3 if n == PC else r[n]) + off & MASK
        elif op in (4, 12):                                     # movw, movt
            number |= n << 12

            def do():
                r[d] = r[d] & 0xffff | number << 16 if op == 12 else number
        elif op in (20, 22, 28):                                # sbfx, bfi and bfc, ubfx
            first, last = (j >> 12 & 7) << 2 | j >> 6 & 3, j & 31
            if h >> 10 & 1 or j >> 5 & 1 or (last < first if op == 22 else first + last > 31):
                return None
            mask = (1 << last - first + 1) - 1 << first if op == 22 else (1 << last + 1) - 1

            def do():
                if op == 22:
                    r[d] = r[d] & ~mask | (0 if n == 15 else r[n] << first & mask)
                else:
                    value = r[n] >> first & mask
                    r[d] = signed(value, last + 1) & MASK if op == 20 else value
        else:
            return None
        return do

    def _arithmetic(self, op, flags, n, d, second):
        """The operations that take a register and SECOND(), a (value, carry)."""
        r, add = self.r, self._add
        drop = d == PC
        if drop and not (flags and op in (0, 4, 8, 13)):        # tst, teq, cmn, cmp have no result
            return None
        if op in (8, 10, 11, 13, 14):
            if n == PC:
                return None

            def do():
                a, b = r[n], second()[0]
                value = (add(a, b, 0, flags) if op == 8 else add(a, b, self.c, flags) if op == 10 else add(a, b ^ MASK, self.c, flags) if op == 11 else
                         add(a, b ^ MASK, 1, flags) if op == 13 else add(a ^ MASK, b, 1, flags))
                if not drop:
                    r[d] = value
            return do
        if op > 4 or n == PC and op not in (2, 3):
            return None
        work = (lambda a, b: a & b, lambda a, b: a & ~b, (lambda a, b: b) if n == PC else (lambda a, b: a | b),
                (lambda a, b: b ^ MASK) if n == PC else (lambda a, b: a | b ^ MASK), lambda a, b: a ^ b)[op]

        def do():
            b, carry = second()
            value = work(r[n], b)
            if not drop:
                r[d] = value
            if flags:
                self._nz(value)
                self.c = carry
        return do

    def _two_or_more(self, here, h, j, n, t, d, m):
        r = self.r
        before, up, pair, back, load = h >> 8 & 1, h >> 7 & 1, h >> 6 & 1, h >> 5 & 1, h >> 4 & 1
        if not pair:                                            # ldm, stm
            regs = register_list(j)
            return self._several(n, regs, load, before, back) if before != up and len(regs) > 1 and n != PC else None
        if h >> 4 == 0xe8d and j >> 5 == 0x780:                 # tbb, tbh
            size = 2 if j & 16 else 1

            def do():
                r[PC] = here + 2 * self.get((here if n == PC else r[n]) + r[m] * size, size)
            return do
        if not before and not back or PC in (t, d) or n == PC and (back or not load):
            return None
        off = (j & 255) * (4 if up else -4)                     # ldrd, strd

        def do():
            base = here & ~3 if n == PC else r[n]
            at = base + off if before else base
            if load:
                first, second = self.get(at, 4), self.get(at + 4, 4)
            else:
                self.put(at, 4, r[t])
                self.put(at + 4, 4, r[d])
            if back:
                r[n] = base + off & MASK
            if load:
                r[t], r[d] = first, second
        return do

    def _one_register(self, here, h, j, n, t, m):
        r, size, load, sign = self.r, 1 << (h >> 5 & 3), h >> 4 & 1, h >> 8 & 1
        if size > 4 or sign and (size == 4 or not load) or not load and PC in (n, t):
            return None
        back = before = 0
        if n == PC:
            at = (here & ~3) + (j & 4095) * (1 if h >> 7 & 1 else -1)
            where = lambda: at                                                          # noqa: E731
        elif h >> 7 & 1:
            off = j & 4095
            where = lambda: r[n] + off                                                  # noqa: E731
        elif j >> 11 & 1:
            before, back, off = j >> 10 & 1, j >> 8 & 1, (j & 255) * (1 if j >> 9 & 1 else -1)
            if not before and not back or j >> 8 & 7 == 6:                              # none, or ldrt and its like
                return None
            where = (lambda: r[n] + off) if before else (lambda: r[n])
        elif not j >> 6 & 63:
            by = j >> 4 & 3
            where = lambda: r[n] + (r[m] << by)                                         # noqa: E731
        else:
            return None
        if load and t == PC and size < 4:
            return None if back else lambda: None               # pld
        if not back:
            return self._move(size, sign, load, t, where)

        def do():
            at = where()
            if load:
                value = self.get(at, size)
            else:
                self.put(at, size, r[t])
            r[n] = r[n] + off & MASK
            if load:
                self._set(t, signed(value, 8 * size) & MASK if sign else value)
        return do

    def _uadd8(self, d, n, m):
        r = self.r

        def do():
            a, b, value, self.ge = r[n], r[m], 0, 0
            for k in range(0, 32, 8):
                total = (a >> k & 255) + (b >> k & 255)
                value |= (total & 255) << k
                self.ge |= total >> 8 << k // 8
            r[d] = value
        return do

    def _multiply(self, op, sub, n, t, d, m):
        r = self.r
        if op == 0 and sub < 2 and not (sub and t == 15):       # mul, mla, mls
            def do():
                value = r[n] * r[m]
                r[d] = (value if t == 15 else r[t] - value if sub else r[t] + value) & MASK
        elif op in (8, 10) and not sub and t != d and not {t, d} & {SP, PC}:              # smull, umull
            def do():
                value = r[n] * r[m] if op == 10 else signed(r[n], 32) * signed(r[m], 32)
                r[t], r[d] = value & MASK, value >> 32 & MASK
        elif op in (9, 11) and sub == 15 and t == 15:           # sdiv, udiv
            def do():
                a, b = (r[n], r[m]) if op == 11 else (signed(r[n], 32), signed(r[m], 32))
                value = abs(a) // abs(b) if b else 0
                r[d] = (-value if (a < 0) != (b < 0) else value) & MASK
        else:
            return None
        return do

    # ---------------------------------------------------------------- floating point, single precision
    def _floating(self, here, h, j):
        r, s = self.r, self.s
        n, double = h & 15, j >> 8 & 15 == 11
        high = h >> 6 & 1
        if j >> 8 & 15 not in (10, 11) or h >> 8 == 0xee and double:
            return None
        sd, sn, sm = (j >> 12) * 2 + high, n * 2 + (j >> 7 & 1), (j & 15) * 2 + (j >> 5 & 1)
        if h >> 8 != 0xee:
            first = (j >> 12) * 2 if double else sd
            load, up, down, back = h >> 4 & 1, h >> 7 & 1, h >> 8 & 1, h >> 5 & 1
            one = down and not back                             # vldr, vstr; else vldm, vstm, vpush, vpop
            count = (2 if double else 1) if one else j & 255
            if double and (high or count & 1) or not one and up == down or not count or first + count > 32 or n == PC and not (one and load):
                return None
            size = (j & 255) * 4

            def do():
                base = here & ~3 if n == PC else r[n]
                at = base + (size if up else -size) if down else base
                for k in range(count):
                    if load:
                        s[first + k] = self.get(at + 4 * k, 4)
                    else:
                        self.put(at + 4 * k, 4, s[first + k])
                if back and not one:
                    r[n] = (at if down else at + size) & MASK
            return do
        if j >> 4 & 1:
            t = j >> 12
            if h == 0xeef1 and j == 0xfa10:                     # vmrs APSR_nzcv, fpscr
                def do():
                    self.n, self.z, self.c, self.v = self.compared
            elif h >> 5 == 0x770 and j & 0x7f == 0x10 and t != PC:
                def do():
                    if h >> 4 & 1:
                        r[t] = s[sn]
                    else:
                        s[sn] = r[t]
            else:
                return None
            return do
        op, other = h >> 4 & 11, j >> 6 & 1
        if op in (2, 3) or op == 8 and not other:               # vmul and vnmul, vadd and vsub, vdiv
            def do():
                a, b = to_float(s[sn]), to_float(s[sm])
                if op == 2:
                    value = -(a * b) if other else a * b
                elif op == 3:
                    value = a - b if other else a + b
                elif b:
                    value = a / b
                else:
                    value = float('nan') if a == 0 or a != a else float('-inf' if (s[sn] ^ s[sm]) >> 31 else 'inf')
                s[sd] = to_word(value)
            return do
        return self._floating_one(n, j >> 7 & 1, sd, sm, other, n << 4 | j & 15, j & 0xa0) if op == 11 else None

    def _floating_one(self, op, e, sd, sm, other, number, more):
        s = self.s
        if not other:                                           # vmov of a number
            if more:
                return None
            word = (number >> 7) << 31 | (0x3e000000 if number >> 6 & 1 else 0x40000000) | (number & 63) << 19

            def do():
                s[sd] = word
        elif op == 0 or op == 1 and not e:                      # vmov, vabs, vneg
            def do():
                s[sd] = s[sm] ^ 0x80000000 if op else s[sm] & 0x7fffffff if e else s[sm]
        elif op == 4 or op == 5 and not number & 15 and not sm & 1:     # vcmp, vcmpe; with 0
            def do():
                a, b = to_float(s[sd]), 0.0 if op == 5 else to_float(s[sm])
                self.compared = (0, 0, 1, 1) if a != a or b != b else (0, 1, 1, 0) if a == b else (1, 0, 0, 0) if a < b else (0, 0, 1, 0)
        elif op == 8:                                           # vcvt from an int
            def do():
                s[sd] = to_word(float(signed(s[sm], 32) if e else s[sm]))
        elif op in (12, 13) and e:                              # vcvt to an int, towards 0
            low, high = (-1 << 31, (1 << 31) - 1) if op == 13 else (0, MASK)

            def do():
                a = to_float(s[sm])
                s[sd] = (0 if a != a else high if a >= high else low if a <= low else int(a)) & MASK
        else:
            return None
        return do
