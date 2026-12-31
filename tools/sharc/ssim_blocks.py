#!/usr/bin/env python3
"""ssim_blocks - runs of straight SHARC code as Python functions, for ssim.Sim.call().

ssim._step decodes an instruction each time it runs. Here a run of instructions without a branch becomes one Python function, made
once from the words, the MODE1 bits that matter and the hardware loop it ends; a loop whose whole body is one run repeats inside its
function. ssim._step stays the reference: whatever is not translated here (branches, conditions, MODE1 and flag registers, 64-bit
floats, the MR registers, byte mode, anything ssim refuses) still runs in it, one instruction at a time, and tests/test_ssim_blocks.py
compares the two on random code. SSIM_BLOCKS=0 turns the functions off.

In a function register n is a local, r<n> (its bits) or f<n> (its value as a float, subnormals flushed as ssim.ftz does) or both:
`have` names the ones that hold. A flag nobody reads before the next write is not computed.
"""
import ssim
from ssim import (BDCST1, BDCST9, CBUFEN, JUNK, M32, PEYEN, SRRFH, SRRFL, TIMEN, TRUNC, U_ASTATY, U_LCNTR, U_MODE1, U_MODE2,
                  exp2f, s32, sx)

MODE = PEYEN | BDCST1 | BDCST9 | TRUNC | CBUFEN
SRRF = SRRFL | SRRFH
LONGEST = 120                       # instructions in a function
FLAG_BIT = {'az': 1, 'an': 4, 'ac': 8, 'sv': 1 << 11, 'sz': 1 << 12}
_word = memoryview(bytearray(4))
GLOBALS = {'mf': _word.cast('f'), 'mi': _word.cast('I'), 'exp2f': exp2f}
MADE = {}                           # what a function depends on -> the function: simulators of the same code share them


class Code(dict):
    """Sim.pm: the instructions by address, and the functions made from them, dropped at any change."""

    def __init__(self, *a):
        super().__init__(*a)
        self.blocks, self.hle = {}, set()

    def _changing(name):
        method = getattr(dict, name)

        def change(self, *a, **kw):
            self.blocks.clear()
            return method(self, *a, **kw)
        return change

    for _n in ('__setitem__', '__delitem__', '__ior__', 'update', 'pop', 'popitem', 'clear', 'setdefault'):
        locals()[_n] = _changing(_n)
    del _n, _changing


class Unsupported(Exception):
    pass


def signed(e):
    """The expression of the 32-bit local e as a signed number."""
    return f'({e} - 4294967296 if {e} >> 31 else {e})'


class Body:
    """The Python lines of one pass over the instructions."""

    def __init__(self, start, words, mode, strict, dma, header=None):
        self.start, self.mode, self.strict, self.dma = start, mode, strict, dma
        self.simd = bool(mode & PEYEN)
        self.header = header or {}  # register -> the forms it has when a pass starts; not named: its bits
        self.have, self.dirty, self.livein = {}, set(), {}
        self.bits_in = set()        # registers whose bits, as they were when the pass started, are read
        self.lines, self.flags, self.flags_in, self.tmp = [], [], set(), 0
        for k, w in enumerate(words):
            self.k = k
            self.instruction(w)
        self.drop_dead_flags()

    # ---- registers
    def out(self, line):
        self.lines.append(line)

    def temp(self, e):
        self.tmp += 1
        self.out(f't{self.tmp} = {e}')
        return f't{self.tmp}'

    def _enter(self, n, form):
        if n not in self.have:
            self.livein[n] = form
            self.have[n] = set(self.header.get(n, 'b'))

    def bits(self, n):
        self._enter(n, 'b')
        if n not in self.dirty:
            self.bits_in.add(n)
        if 'b' not in self.have[n]:
            self.out(f'mf[0] = f{n}; r{n} = mi[0]')
            self.have[n].add('b')
        return f'r{n}'

    def value(self, n):
        self._enter(n, 'f')
        if 'f' not in self.have[n]:
            self.out(f'mi[0] = r{n} if r{n} & 0x7f800000 else r{n} & 0x80000000; f{n} = mf[0]')
            self.have[n].add('f')
        return f'f{n}'

    def set_bits(self, n, e):
        self.out(f'r{n} = {e}')
        self.have[n] = {'b'}
        self.dirty.add(n)
        if 0x40 <= n < 0x50:                # loading Bn loads In
            self.set_bits(n - 0x30, f'r{n}')

    def set_value(self, n, e):
        """Register n takes the float expression e, rounded to 32 bits, a subnormal to a zero of its sign."""
        self.out(f'mf[0] = {e}; f{n} = mf[0]')
        self.out(f'if -1.1754943508222875e-38 < f{n} < 1.1754943508222875e-38: f{n} *= 0.0')
        self.have[n] = {'f'}
        self.dirty.add(n)

    # ---- flags
    def flag(self, side, name, e):
        self.flags.append((len(self.lines), side + name))
        self.out(f'{side}{name} = {e}')

    def read_flag(self, side, name):
        self.flags.append((len(self.lines), None, side + name))
        if not any(len(f) == 2 and f[1] == side + name for f in self.flags):
            self.flags_in.add(side + name)
        return side + name

    def drop_dead_flags(self):
        written = set()
        for f in reversed(self.flags):
            if len(f) == 3:
                written.discard(f[2])
            elif f[1] in written:
                self.lines[f[0]] = 'pass'
            else:
                written.add(f[1])
        self.flags_out = {f[1] for f in self.flags if len(f) == 2}

    # ---- memory
    def rd(self, a):
        if not self.dma:
            return self.temp(f'dm.get({a}, 0)')
        t = self.temp('0')
        self.out('if dma.active:')
        self.out(f' s.cycles = cy + {self.k + 1}; s.pc = {self.start + self.k}; {t} = s.rd({a})')
        self.out(f'else: {t} = dm.get({a}, 0)')
        return t

    def wr(self, a, v):
        if not self.dma:
            return self.out(f'dm[{a}] = {v}')
        self.out(f'if dma.active or {a} in dma.REGISTERS:')
        self.out(f' s.cycles = cy + {self.k + 1}; s.pc = {self.start + self.k}; s.wr({a}, {v})')
        self.out(f'else: dm[{a}] = {v}')

    def wrap(self, i, v):
        """The address in the local v, put back into index register i's circular buffer as ssim's Sim._wrap does."""
        ln = self.bits(0x30 + i)
        b = self.bits(0x40 + i)
        if not self.strict:
            self.out(f'if {ln}:')
            self.out(f' if {v} >= {b} + {ln}: {v} = {b} + ({v} - {b}) % {ln}')
            self.out(f' elif {v} < {b}: {v} = {b} + -(({b} - {v}) % {ln}) % {ln}')
        elif self.mode & CBUFEN:
            self.out(f'if {ln}:')
            self.out(f' if {v} >= {b} + {ln}: {v} -= {ln}')
            self.out(f' elif {v} < {b}: {v} += {ln}')
        self.out(f'{v} &= 4294967295')

    def stepped(self, i, step, wrap=True):
        """Index register i plus step (an expression), in a local."""
        v = self.temp(f'{self.bits(0x10 + i)} + {step}')
        if wrap:
            self.wrap(i, v)
        else:
            self.out(f'{v} &= 4294967295')
        return v

    def m(self, m):
        return signed(self.bits(0x20 + m))

    def address(self, i, step, post):
        if not post:
            return self.stepped(i, step, not self.strict)
        a = self.temp(self.bits(0x10 + i))
        self.set_bits(0x10 + i, self.stepped(i, step))
        return a

    def next_word(self, a):
        return self.temp(f'{a} + 1 & 4294967295')

    def dload(self, a, i):
        v = [self.rd(a)]
        if self.simd:
            v.append(v[0] if i == 1 and self.mode & BDCST1 or i == 9 and self.mode & BDCST9 else self.rd(self.next_word(a)))
        return v

    def dget(self, r):
        return [self.temp(self.bits(n)) for n in ((r, r ^ 0x50) if self.simd else (r,))]

    def dset(self, r, v):
        for n, e in zip((r, r ^ 0x50), v):
            self.set_bits(n, e)

    def dstore(self, a, v):
        self.wr(a, v[0])
        if len(v) > 1:
            self.wr(self.next_word(a), v[1])

    def ustore(self, a, v):
        self.wr(a, v)
        if self.simd:
            self.wr(self.next_word(a), f'({JUNK} if {v} else 0)')

    def ureg(self, n):
        if n >= 0x60:
            raise Unsupported
        return n

    # ---- compute
    def compute(self, c):
        if c:
            self.compute1(c, 0, '')
            if self.simd:
                self.compute1(c, 0x50, 'y')

    def result(self, side, n, e, an=None):
        self.set_value(n, e)
        self.flag(side, 'az', f'f{n} == 0.0')
        self.flag(side, 'an', an or f'f{n} < 0.0')

    def integer(self, side, n, e, an=None):
        self.set_bits(n, f'{e} & 4294967295')
        self.flag(side, 'az', f'r{n} == 0')
        self.flag(side, 'an', an or f'r{n} > 2147483647')

    def scale(self, e):
        return f'exp2f(max(-127, min(127, {e})))'

    def fix(self, e):
        return f'max(-2147483648, min(2147483647, int({e if self.mode & TRUNC else f"round({e})"})))'

    def compute1(self, c, pe, side):
        n, x, y = (c >> 8 & 15) + pe, (c >> 4 & 15) + pe, (c & 15) + pe
        F, R = self.value, self.bits
        if c >> 22:
            code, m = c >> 16 & 0x3F, (c >> 12 & 15) + pe
            xm, ym, xa, ya = pe + (c >> 6 & 3), pe + 4 + (c >> 4 & 3), pe + 8 + (c >> 2 & 3), pe + 12 + (c & 3)
            if 0x18 <= code <= 0x1F:
                k = code - 0x18
                p = self.temp(f'{F(xm)} * {F(ym)}')
                if k == 2:
                    v = f'float({signed(R(xa))}) * {self.scale(signed(R(ya)))}'
                elif k == 3:
                    v = self.fix(f'{F(xa)} * {self.scale(signed(R(ya)))}')
                else:
                    a, b = F(xa), F(ya)
                    v = {0: f'{a} + {b}', 1: f'{a} - {b}', 4: f'({a} + {b}) * 0.5', 5: f'abs({a})', 6: f'max({a}, {b})',
                         7: f'min({a}, {b})'}[k]
                v = self.temp(v)
                self.set_value(m, p)
                if k == 3:
                    self.integer(side, n, v)
                else:
                    self.result(side, n, v, 'False' if k == 5 else None)
                return
            if code >> 4 == 3:
                d = pe + (code & 15)
                p, a, b = self.temp(f'{F(xm)} * {F(ym)}'), F(xa), F(ya)
                total, diff = self.temp(f'{a} + {b}'), self.temp(f'{a} - {b}')
                self.set_value(m, p)
                self.dual(side, n, total, d, diff)
                return
            raise Unsupported
        cu, op = c >> 20 & 3, c >> 12 & 0xFF
        if cu == 0:
            self.alu(c, op, n, x, y, pe, side)
        elif cu == 1:
            if op == 0x30:
                self.set_value(n, f'{F(x)} * {F(y)}')
            elif op == 0x40:
                self.set_bits(n, f'{R(x)} * {R(y)} & 4294967295')
            elif op == 0x70:
                self.set_bits(n, f'{signed(R(x))} * {signed(R(y))} & 4294967295')
            elif op in (0x78, 0x79):
                self.set_bits(n, f'({signed(R(x))} * {signed(R(y))} * 2 + {(op & 1) << 31}) >> 32 & 4294967295')
            else:
                raise Unsupported
        else:
            rx, ry = R(x), R(y)
            if op in (0x00, 0x20, 0x04, 0x24):
                k = self.temp(f'({ry} & 255) - (({ry} & 128) << 1)')
                if op & 4:
                    e = f'(0 if {k} >= 32 else ({signed(rx)} << {k} if {k} >= 0 else {signed(rx)} >> min(-{k}, 32)) & 4294967295)'
                else:
                    e = f'(0 if {k} >= 32 or {k} <= -32 else {rx} << {k} & 4294967295 if {k} >= 0 else {rx} >> -{k})'
                self.set_bits(n, f'{R(n)} | {e}' if op & 0x20 else e)
                self.flag(side, 'sz', f'r{n} == 0')
            elif op in (0xC0, 0xC4, 0xC8):
                bit = f'(1 << ({ry} & 31))'
                self.set_bits(n, {0xC0: f'{rx} | {bit}', 0xC4: f'{rx} & ~{bit}', 0xC8: f'{rx} ^ {bit}'}[op])
                self.flag(side, 'sz', f'r{n} == 0')
            elif op == 0xCC:
                self.flag(side, 'sz', f'not {rx} >> ({ry} & 31) & 1')
            else:
                raise Unsupported

    def dual(self, side, n, total, d, diff):
        """Fn = total, Fd = diff: the flags of either."""
        self.set_value(d, diff)
        z, neg = self.temp(f'f{d} == 0.0'), self.temp(f'f{d} < 0.0')
        self.set_value(n, total)
        self.flag(side, 'az', f'f{n} == 0.0 or {z}')
        self.flag(side, 'an', f'f{n} < 0.0 or {neg}')

    def alu(self, c, op, n, x, y, pe, side):
        F, R = self.value, self.bits
        if c >> 16 & 15 in (0x7, 0xF) and op >> 4 in (0x7, 0xF):
            if op >> 4 == 0x7:
                raise Unsupported
            a, b = F(x), F(y)
            total, diff = self.temp(f'{a} + {b}'), self.temp(f'{a} - {b}')
            return self.dual(side, n, total, pe + (c >> 12 & 15), diff)
        carry = 'False'
        if op in (0x01, 0x02, 0x05, 0x06, 0x09, 0x25, 0x26, 0x29, 0x2A, 0x22, 0x21, 0x30, 0x40, 0x41, 0x42, 0x43, 0x61, 0x62, 0x63, 0x0A,
                  0x0B, 0xE0):
            rx, ry = R(x), R(y)
            an = None
            if op in (0x05, 0x06, 0x25, 0x26):
                ac = self.read_flag(side, 'ac')
                t = self.temp(f'{rx} + {({0x05: ry, 0x06: f"({ry} ^ 4294967295)", 0x25: "0", 0x26: "4294967295"})[op]} + {ac}')
                carry = f'{t} > 4294967295'
            elif op == 0x01:
                t = self.temp(f'{rx} + {ry}')
                carry = f'{t} > 4294967295'
            elif op == 0x02:
                t = self.temp(f'{rx} - {ry}')
                carry = f'{t} >= 0'
            elif op == 0x09:
                t = self.temp(f'{signed(rx)} + {signed(ry)} >> 1')
                carry = self.temp(f'{rx} + {ry} > 4294967295')
            elif op == 0x29:
                t = self.temp(f'{rx} + 1')
                carry = f'{t} > 4294967295'
            elif op == 0x2A:
                t = self.temp(f'{rx} - 1')
                carry = f'{t} >= 0'
            elif op == 0x22:
                t = self.temp(f'-{rx}')
                carry = f'{t} == 0'
            elif op == 0x21:
                t = rx
            elif op == 0x30:
                t, an = self.temp(f'abs({signed(rx)})'), 'False'
            elif op in (0x61, 0x62):
                t = self.temp(f'{"min" if op == 0x61 else "max"}({signed(rx)}, {signed(ry)})')
            elif op == 0x63:
                lim = self.temp(f'abs({signed(ry)})')
                t = self.temp(f'max(-{lim}, min({lim}, {signed(rx)}))')
            elif op in (0x40, 0x41, 0x42, 0x43):
                self.set_bits(n, {0x40: f'{rx} & {ry}', 0x41: f'{rx} | {ry}', 0x42: f'{rx} ^ {ry}', 0x43: f'{rx} ^ 4294967295'}[op])
                self.flag(side, 'az', f'r{n} == 0')
                return self.flag(side, 'ac', carry)
            elif op == 0xE0:
                self.set_bits(n, f'{rx} & 2147483647 | {ry} & 2147483648')
                self.flag(side, 'az', f'r{n} & 2147483647 == 0')
                self.flag(side, 'an', f'r{n} > 2147483647')
                return self.flag(side, 'ac', carry)
            else:                                               # COMP, COMPU
                a, b = (signed(rx), signed(ry)) if op == 0x0A else (rx, ry)
                self.flag(side, 'az', f'{rx} == {ry}')
                self.flag(side, 'an', f'{a} < {b}')
                return self.flag(side, 'ac', carry)
            self.integer(side, n, t, an)
            return self.flag(side, 'ac', carry)
        if op == 0xCA:
            self.result(side, n, f'float({signed(R(x))})')
        elif op == 0xDA:
            self.result(side, n, f'float({signed(R(x))}) * {self.scale(signed(R(y)))}')
        elif op == 0xBD:
            self.result(side, n, f'{F(x)} * {self.scale(signed(R(y)))}')
        elif op == 0xC9:
            self.integer(side, n, self.fix(F(x)))
        elif op == 0xD9:
            self.integer(side, n, self.fix(f'{F(x)} * {self.scale(signed(R(y)))}'))
        elif op == 0xC4 and not ssim.RECIPS_HW:
            self.result(side, n, f'0.0 if {F(x)} == 0.0 else 1.0 / {F(x)}')
        elif op in (0x81, 0x82, 0x8A, 0x91, 0x92, 0xA1, 0xA2, 0xA5, 0xB0, 0xE1, 0xE2, 0xE3):
            a = F(x)
            b = F(y) if op in (0x81, 0x82, 0x8A, 0x91, 0x92, 0xE1, 0xE2, 0xE3) else None
            if op == 0x8A:
                self.flag(side, 'az', f'{a} == {b}')
                self.flag(side, 'an', f'{a} < {b}')
            elif op == 0xA5:
                self.set_value(n, a)
            else:
                e = {0x81: f'{a} + {b}', 0x82: f'{a} - {b}', 0x91: f'abs({a} + {b})', 0x92: f'abs({a} - {b})', 0xA1: a, 0xA2: f'-{a}',
                     0xB0: f'abs({a})', 0xE1: f'min({a}, {b})', 0xE2: f'max({a}, {b})',
                     0xE3: f'max(-abs({b}), min(abs({b}), {a}))'}[op]
                self.result(side, n, e, 'False' if op in (0x91, 0x92, 0xB0) else None)
        else:
            raise Unsupported
        self.flag(side, 'ac', carry)

    def shift_immediate(self, w, pe, side):
        op, raw = w >> 16 & 0x3F, (w >> 27 & 15) << 8 | (w >> 8 & 0xFF)
        k, n, rx = sx(raw, 12), (w >> 4 & 15) + pe, self.bits((w & 15) + pe)
        if op in (0x00, 0x08, 0x01, 0x09):
            if op & 1:
                e = '0' if k >= 32 else f'({signed(rx)} {"<<" if k >= 0 else ">>"} {min(abs(k), 32)} & 4294967295)'
            else:
                e = '0' if abs(k) >= 32 else f'({rx} << {k} & 4294967295)' if k >= 0 else f'({rx} >> {-k})'
            self.set_bits(n, f'{self.bits(n)} | {e}' if op & 8 else e)
            self.flag(side, 'az', f'r{n} == 0')
            self.flag(side, 'an', f'r{n} > 2147483647')
        elif op in (0x10, 0x11, 0x18, 0x19):
            pos, ln = raw & 0x3F, raw >> 6 & 0x3F
            mask = M32 if ln >= 32 else (1 << ln) - 1
            if op == 0x10:
                self.set_bits(n, f'{rx} >> {pos & 31} & {mask}')
            else:
                e = f'(({rx} & {mask}) << {pos & 31} & 4294967295)'
                self.set_bits(n, f'{self.bits(n)} | {e}' if op & 8 else e)
        elif op in (0x30, 0x31, 0x32):
            bit = 1 << (k & 31)
            self.set_bits(n, {0x30: f'{rx} | {bit}', 0x31: f'{rx} & {~bit & M32}', 0x32: f'{rx} ^ {bit}'}[op])
        elif op == 0x33:
            return self.flag(side, 'sz', f'not {rx} >> {k & 31} & 1')
        else:
            raise Unsupported
        self.flag(side, 'sz', f'r{n} == 0')

    # ---- one instruction: Sim._step's cases, in its order of reads and writes
    def instruction(self, w):
        top, op8, cc, c = w >> 45, w >> 40, w >> 33 & 31, w & 0x7FFFFF
        if top == 1:
            di, dr, pi, pr = w >> 41 & 7, w >> 33 & 15, 8 + (w >> 30 & 7), w >> 23 & 15
            dst, pst = w >> 44 & 1, w >> 37 & 1
            dv, pv = self.dget(dr) if dst else None, self.dget(pr) if pst else None
            da, pa = self.address(di, self.m(w >> 38 & 7), True), self.address(pi, self.m(8 + (w >> 27 & 7)), True)
            dl = None if dst else self.dload(da, di)
            pl = None if pst else self.dload(pa, pi)
            self.compute(c)
            self.dstore(da, dv) if dst else self.dset(dr, dl)
            self.dstore(pa, pv) if pst else self.dset(pr, pl)
        elif top == 2 and cc == 31:
            g = w >> 32 & 1
            i, ur = (w >> 41 & 7) + 8 * g, self.ureg(w >> 23 & 0x7F)
            if w >> 30 & 1 or 0x10 <= ur < 0x50 and (ur & 15 >= 8) == bool(g) and (w >> 31 & 1 or w >> 44 & 1):
                raise Unsupported
            self.move(self.address(i, self.m((w >> 38 & 7) + 8 * g), w >> 44 & 1), i, ur, w >> 31 & 1, lambda: self.compute(c))
        elif top == 3 and not w >> 44 & 1 and cc == 31:
            i = (w >> 41 & 7) + 8 * (w >> 40 & 1)
            self.move(self.address(i, str(sx(w >> 27 & 0x3F, 6)), w >> 38 & 1), i, w >> 23 & 15, w >> 39 & 1, lambda: self.compute(c))
        elif top == 3 and w >> 44 & 1 and not w >> 43 & 1 and cc == 31:
            s, d = self.ureg((w >> 38 & 0x1F) << 2 | w >> 31 & 3), self.ureg(w >> 23 & 0x7F)
            v = self.temp(self.bits(s))
            vs = self.temp(self.bits(0x50 + s)) if self.simd and s < 16 else v
            self.compute(c)
            self.set_bits(d, v)
            if self.simd and d < 16 and s < 0x50:
                self.set_bits(0x50 + d, vs)
        elif top == 4 and w >> 44 & 1:
            g = w >> 37 & 1
            self.wr(self.address((w >> 41 & 7) + 8 * g, self.m((w >> 38 & 7) + 8 * g), True), str(w & M32))
        elif top == 4 and cc == 31:
            g = w >> 32 & 1
            i = (w >> 41 & 7) + 8 * g
            self.move(self.address(i, self.m((w >> 38 & 7) + 8 * g), True), i, w >> 23 & 15, w >> 31 & 1, lambda: self.shift(w))
        elif top == 5 and not w >> 39 & 1:
            i = (w >> 41 & 7) + 8 * (w >> 44 & 1)
            self.move(self.address(i, str(s32(w)), False), i, self.ureg(w >> 32 & 0x7F), w >> 40 & 1, lambda: None)
        elif top:
            raise Unsupported
        elif op8 == 0x00 and not w >> 39 & 1:
            pass
        elif op8 == 0x01 and cc == 31:
            self.compute(c)
        elif op8 == 0x02 and cc == 31:
            self.shift(w)
        elif op8 == 0x04 and cc == 31:
            g = 8 * (w >> 38 & 1)
            src = g + (w >> 30 & 7)
            self.compute(c)
            self.set_bits(0x10 + (src ^ (w >> 24 & 7)), self.stepped(src, self.m(g + (w >> 27 & 7))))
        elif op8 == 0x0F:
            ur = self.ureg(w >> 32 & 0x7F)
            self.set_bits(ur, str(w & M32))
            if self.simd and ur < 16:
                self.set_bits(0x50 + ur, str(w & M32))
        elif 0x10 <= op8 <= 0x13 and not w >> 39 & 1:
            ur, a = self.ureg(w >> 32 & 0x7F), self.temp(str(w & M32))
            if op8 & 1:
                self.ustore(a, self.temp(self.bits(ur)))
            else:
                self.set_bits(ur, self.rd(a))
        elif op8 == 0x16 and not w >> 39 & 1:
            src = 8 * (w >> 38 & 1) + (w >> 32 & 7)
            self.set_bits(0x10 + (src ^ (w >> 35 & 7)), self.stepped(src, str(s32(w))))
        else:
            raise Unsupported

    def move(self, a, i, ur, store, compute):
        """Register ur to or from memory at a through index register i, beside compute()."""
        pair = ur < 16 or 0x50 <= ur < 0x60
        if store:
            v = self.dget(ur) if pair else self.temp(self.bits(ur))
            compute()
            self.dstore(a, v) if pair else self.ustore(a, v)
        else:
            v = self.dload(a, i) if pair else self.rd(a)
            compute()
            self.dset(ur, v) if pair else self.set_bits(ur, v)

    def shift(self, w):
        self.shift_immediate(w, 0, '')
        if self.simd:
            self.shift_immediate(w, 0x50, 'y')


def loop_body(*args):
    """The Body of a run that repeats: a register that goes round as a float is not made bits and back on each pass."""
    b = Body(*args)
    header = {}
    for n, first in b.livein.items():
        end = b.have[n]
        if n not in b.dirty:
            header[n] = ('b', 'f') if 'f' in end else ('b',)
        elif first == 'f' and 'f' in end and ('b' in end or n not in b.bits_in):
            header[n] = tuple(sorted(end))
    if any('f' in h for h in header.values()):
        b = Body(*args, header)
        for n, h in b.header.items():       # what the next pass takes for granted
            for form in h:
                (b.bits if form == 'b' else b.value)(n)
    for n in b.livein:
        if n not in b.header:
            b.bits(n)
    return b


def make(start, words, mode, strict, dma, ends, repeats, do):
    """The function of the instructions words from start: ends, its last one is the end of the innermost loop; repeats, and that
    loop starts at start; do, the counted loop's instruction that follows them."""
    length = len(words)
    args = (start, words, mode, strict, dma)
    b = loop_body(*args) if repeats else Body(*args)
    n_do = None
    if do is not None:
        n_do = str(do >> 24 & 0xFFFF) if do >> 40 == 0x0C else b.temp(b.bits(b.ureg(do >> 32 & 0x7F)))
    sides = {'': [], 'y': []}
    for f in sorted(b.flags_out | b.flags_in):
        sides['y' if f[0] == 'y' else ''].append(f)
    src = ['def block(s, u, dm, dma, limit, mf=mf, mi=mi):', ' cy = s.cycles']
    if repeats:
        src += [' n = s.loops[-1][2]', f' if cy + n * {length} > limit: return False']
    for n in sorted(b.livein):
        src.append(f' r{n} = u[{n}] & 4294967295')
        if 'f' in b.header.get(n, ''):
            src.append(f' mi[0] = r{n} if r{n} & 0x7f800000 else r{n} & 0x80000000; f{n} = mf[0]')
    for f in sorted(b.flags_in):
        src.append(f' {f} = s.{f}' if f[0] != 'y' else f' {f} = bool(u[{U_ASTATY}] & {FLAG_BIT[f[1:]]})')
    if repeats:
        src.append(f' for cy in range(cy, cy + n * {length}, {length}):' if dma else ' for _ in range(n):')
    pad = '  ' if repeats else ' '
    src += [pad + line for line in b.lines if line != 'pass'] or [pad + 'pass']
    for n in sorted(b.dirty):
        src.append(f' u[{n}] = r{n}' if 'b' in b.have[n] else f' mf[0] = f{n}; u[{n}] = mi[0]')
    for f in sides['']:
        if f in b.flags_out:
            src.append(f' s.{f} = {f}')
    ys = [f for f in sides['y'] if f in b.flags_out]
    if ys:
        keep = M32 & ~sum(FLAG_BIT[f[1:]] for f in ys)
        src.append(f' u[{U_ASTATY}] = u[{U_ASTATY}] & {keep} | ' + ' | '.join(f'({FLAG_BIT[f[1:]]} if {f} else 0)' for f in ys))
    if repeats:
        src += [f' s.cycles = cy + {length}' if dma else f' s.cycles = cy + n * {length}', ' s.loops.pop()']
    else:
        src.append(f' s.cycles = cy + {length + (do is not None)}')
    at = start + length
    if do is not None:
        end = (at + sx(do & 0xFFFFFF, 24)) & 0xFFFFFF
        src += [f' if 0 < {n_do} < 2147483648:', f'  u[{U_LCNTR}] = {n_do}; s.loops.append([{at + 1}, {end}, {n_do}]); s.pc = {at + 1}',
                f' else: s.pc = {end + 1}']
    elif ends:
        src += [f' s.pc = {at}', ' loops = s.loops', f' while loops and loops[-1][1] == {at - 1}:', '  lp = loops[-1]',
                '  if lp[2] > 1:', '   lp[2] -= 1; s.pc = lp[0]; break', '  loops.pop()']
    else:
        src.append(f' s.pc = {at}')
    src.append(' return True')
    names = dict(GLOBALS)
    exec('\n'.join(src), names)
    return names['block']


def translate(s, pc, mode, dma):
    """The function for the code at pc as the simulator s stands, or None: Sim.step runs that instruction."""
    if pc >= ssim.DDR_VISA:             # VISA in DDR2: an instruction takes three addresses there
        return None
    end = s.loops[-1][1] if s.loops else -1
    words, do = [], None
    while len(words) < LONGEST:
        at = pc + len(words)
        w = s.pm.get(at)
        if w is None or at in s.hle:
            break
        if w >> 40 in (0x0C, 0x0D) and at != end and (at + sx(w & 0xFFFFFF, 24)) & 0xFFFFFF != at \
                and (w >> 40 == 0x0C or (w >> 32 & 0x7F) < 0x60):
            do = w
            break
        try:
            Body(at, [w], mode, s.strict_cbufen, dma)
        except Unsupported:
            break
        words.append(w)
        if at == end:
            break
    if not words and do is None:
        return None
    ends = bool(words) and pc + len(words) - 1 == end
    repeats = ends and s.loops[-1][0] == pc and s.loops[-1][2] > 0
    key = pc, tuple(words), mode, s.strict_cbufen, dma, ends, repeats, do, ssim.RECIPS_HW
    if key not in MADE:
        MADE[key] = make(pc, words, mode, s.strict_cbufen, dma, ends, repeats, do)
    return MADE[key]


OWN = {n for n in vars(ssim.Sim) if not n.startswith('__') and n != 'call'}


def memory(s):
    """None: s's memory is ssim's own; the ChainDma that stands in front of it (nam_multi.py); or False: s is not ssim's Sim
    everywhere else, so step() runs it all."""
    own = OWN & s.__dict__.keys()
    if any(OWN & vars(c).keys() for c in type(s).__mro__ if c not in (ssim.Sim, object)) \
            or s.byte_mode or type(s.pm) is not Code:
        return False
    if not own:
        return None
    dma = getattr(s.__dict__.get('rd'), '__self__', None)
    if own != {'rd', 'wr'} or getattr(s.__dict__['wr'], '__self__', None) is not dma or not hasattr(dma, 'REGISTERS') \
            or getattr(dma.rd0, '__func__', None) is not ssim.Sim.rd or getattr(dma.wr0, '__func__', None) is not ssim.Sim.wr:
        return False
    return dma


def run(s, start, limit):
    """Sim.call's loop: to the return, or SimError after limit instructions from start on."""
    last = start + limit
    dma = memory(s)
    while dma is not False:
        u, pm, hle = s.u, s.pm, s.hle
        if pm.hle != hle.keys():
            pm.blocks.clear()
            pm.hle = set(hle)
        blocks, has_dma, strict = pm.blocks, dma is not None, s.strict_cbufen
        while True:
            pc, m = s.pc, u[U_MODE1]
            if pc in hle:
                if not s.step():
                    return
                if s.cycles > last:
                    s.too_long(limit)
                dma = memory(s)             # a hook may change anything
                break
            if s.pending_branch is None and s._pey_next is None and m & SRRF == s.srrf and not u[U_MODE2] & TIMEN:
                top = s.loops[-1] if s.loops else (-1, -1)
                key = pc, top[0], top[1], m & MODE, has_dma, strict
                f = blocks.get(key, 0)
                if f == 0:
                    f = blocks[key] = translate(s, pc, m & MODE, has_dma)
                if f is not None:
                    s._pey_eff = None
                    if f(s, u, s.dm, dma, last):
                        if s.cycles > last:
                            s.too_long(limit)
                        continue
            if not s.step():
                return
            if s.cycles > last:
                s.too_long(limit)
    while s.step():
        if s.cycles > last:
            s.too_long(limit)
