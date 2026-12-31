"""The names of the unit's IR slots on a knob that holds a slot's number: NAM's Model in HX Edit (hxedit_patch.py calls this).

HX Edit writes "3: my cab" on the Index knob of its IR blocks: a knob whose display type is ir_select gets a list of names,
read from the unit's IR slots (HXSliderParamView::setIRNames). A NAM capture sits in such a slot, so its Model knob takes the
same type. HX Edit goes by the type alone, not by the model, so for a whole-number knob from 1 (the Floor's NAM) the
catalog is enough. The Stomp's NAM sits on Xenomorph Fuzz's preset id with its value types, so its Model is a float, and
for that the program changes in three places, in each code (arm64, x86_64, HX Edit.exe):

  type    the knob factory (HXSliderFactory::createSliderParamView) makes no knob for a float with a list type (isDiscrete);
          now it does. HX Edit's own catalog has no such knob, so none of its knobs changes
  range   such a knob is a list from its minimum on, as a whole-number knob with a list is, and ends at 128, the last slot.
          Only the knob does: the definition keeps the model's range, so HX Edit cuts no value it writes back, neither a Model over
          128 nor Xenomorph Fuzz Stereo's Min Freq. The slider's numbers are exact then (over 0..6000 some came out a hair
          below, 6.9999995 for 7, and the unit takes the whole part)
  first   setIRNames counts the slots from 1 whatever the knob's minimum is; now from the minimum (0: "<EMPTY>"). The IR
          blocks' Index starts at 1 and reads as before

The places are found by their instructions (on the Mac inside the function, by its symbol), each exactly once, or nothing
is changed: then the knob keeps its number (hxedit_patch.INDEX_TYPE), as a list type without the change would leave no knob
at all. The value on the unit and in .hlx files is the same number either way.
"""
import os
import re
import struct

import hxedit_rows
from hxedit_rows import ARCH, ARM64, WIN, Code, RowsError

IR_SELECT = 'ir_select'
SLOTS = 128
FACTORY = '__ZN15HXSliderFactory21createSliderParamViewERKNS_10ControlDefE'
NAMES = '__ZN17HXSliderParamView10setIRNamesEP18IL6EditorLibrarianj'


def _w(*words):
    return struct.pack(f'<{len(words)}I', *words)


# [(function, instructions as they are, as they become)], arm64
_ARM = [
    # eor w8, w21, w0; tbz w8, #0, go on (then: no knob) -> bic w27, w27, w0; b go on: the value type is 0 for a list
    (FACTORY, _w(0x4a0002a8, 0x36000068, 0xd2800014), _w(0x0a20037b, 0x14000003, 0xd2800014)),
    # cmp w27, #1; b.eq float; ldrb isDiscrete; cbz integer; ldp the list's two ends; cmp; b.ne list ->
    # tbnz w27, #0, float; ldp; cmp; b.eq integer; movi v0.2s, #0x43, lsl #24 (128.0); fminnm s9, s9, s0; b list
    # (s9: the maximum. HX Edit's list knobs end at 128 or before, so it is the same for them)
    (FACTORY, _w(0x7100077f, 0x54000180, 0x3941e3e8, 0x34000088, 0x295da7e8, 0x6b08013f, 0x54000681),
     _w(0x370001bb, 0x295da7e8, 0x6b08013f, 0x54000080, 0x0f026460, 0x1e207929, 0x14000034)),
    # w26 = max - min + 1; b.eq none; w27 = 0 -> w27 = min - 1; w26 = max; cmp; b.eq none
    (NAMES, _w(0x4b0002c8, 0x3100051a, 0x54001080, 0x5280001b), _w(0x5100041b, 0x2a1603fa, 0x6b1b035f, 0x54001060)),
]
# x86_64 and Windows: bytes, (.*) what stays between two parts. CALL: a call to _CAVE, which sets the maximum of a float
_CALL = b'\xe8....\x90'
_X86 = [
    # xor al, bl; je go on -> cmp al, bl; jae go on: only a whole number without a list gets no knob
    (FACTORY, (b'\x30\xd8\x74\x07', b'\x31\xdb\xe9'), (b'\x38\xd8\x73\x07', None)),
    # cmp r13d, 1; je float; cmp isDiscrete, 0; je integer -> cmp isDiscrete, 0; je float; CALL
    (FACTORY, (b'\x41\x83\xfd\x01\x74\x37\x80\xbd\xb0\xfe\xff\xff\x00\x74\x12', b'\x8b\x85\x28\xff\xff\xff'),
     (b'\x80\xbd\xb0\xfe\xff\xff\x00\x74\x34' + _CALL, None)),
    # sub r12d, eax; inc r12d -> dec eax; cmp r12d, eax; nop
    (NAMES, (b'\x41\x29\xc4\x41\xff\xc4', b'\x0f\x84'), (b'\xff\xc8\x41\x39\xc4\x90', None)),
    # xor r13d, r13d -> mov r13d, eax (after two lea)
    (NAMES, (b'\x4c\x8d\x75\xa8', b'\x45\x31\xed'), (None, b'\x41\x89\xc5')),
]
_X86_CAVE = b'\x41\x83\xfd\x01\x75\x07\xc7\x45\x90\x00\x00\x00\x43\xc3'       # cmp r13d, 1; jne; mov [rbp-70h], 128.0; ret
_WINDOWS = [
    # cmp isDiscrete, 0 and the float test, as on x86_64 (first: it tells the factory from another function like it)
    ('factory', (b'\x83\x7d\x98\x01\xd9\x5d\x9c\x74\x6b\x80\xbd\x34\xff\xff\xff\x00\x74\x23', b'\x8b\x85\x78\xff\xff\xff'),
     (b'\xd9\x5d\x9c\x80\xbd\x34\xff\xff\xff\x00\x74\x68' + _CALL, None)),
    # cmp [ebp-0dh], al; je go on -> jbe go on
    ('type', (b'\x38\x45\xf3\x74\x15', b'\x33\xc0\x8b\x4d\xf4'), (b'\x38\x45\xf3\x76\x15', None)),
    # mov esi, 1; mov ecx, edi; sub esi, eax -> lea ebx, [eax-1]; mov ecx, edi; nop
    ('names', (b'\xbe\x01\x00\x00\x00\x8b\xcf\x2b\xf0', b'\xe8....', b'\x8b\xf8\xbb\x00\x00\x00\x00\x03\xfe', b'\x89\x7d\xec\x0f\x84'),
     (b'\x8d\x58\xff\x8b\xcf\x0f\x1f\x40\x00', None, b'\x8b\xf8\x3b\xfb\x0f\x1f\x44\x00\x00', None)),
]
_WIN_CAVE = b'\x83\x7d\x98\x01\x75\x07\xc7\x45\xa8\x00\x00\x00\x43\xc3'       # cmp [ebp-68h], 1; jne; mov [ebp-58h], 128.0; ret
_NOPS = [b'\x90', b'\x66\x90', b'\x0f\x1f\x00', b'\x0f\x1f\x40\x00', b'\x0f\x1f\x44\x00\x00', b'\x66\x0f\x1f\x44\x00\x00',
         b'\x0f\x1f\x80' + bytes(4), b'\x0f\x1f\x84' + bytes(5), b'\x66\x0f\x1f\x84' + bytes(5),
         b'\x66\x2e\x0f\x1f\x84' + bytes(5)]
_PADDING = re.compile(b'(?<=\xc3)(?:' + b'|'.join(re.escape(n) for n in reversed(_NOPS)) + b')+$', re.S)


def _regex(part):
    """A pattern's bytes as a regular expression; '....' is any four (a call's distance)."""
    return b'....'.join(re.escape(p) for p in part.split(b'....'))


def _find(data, a, b, parts, others, what):
    """[(offset, length)] of PARTS, which follow each other once in DATA[a:b]; OTHERS fills a part that is None."""
    shape = b''.join(b'(' + _regex(p if p is not None else o) + b')' for p, o in zip(parts, others))
    found = [m for m in re.compile(shape, re.S).finditer(data, a, b)]
    if len(found) != 1:
        raise RowsError(f'{what}: {len(found)} places, not one')
    return [(found[0].start(i + 1), len(found[0][i + 1])) for i in range(len(parts))]


def _x86_gap(code, a):
    """Offset of the first padding of at least the cave's length between two functions after A: behind a ret, no-ops up to
    the next function."""
    for s in code.starts:
        if s > a:
            m = _PADDING.search(code.text, max(a, s - 16), s)
            if m and len(m[0]) >= len(_X86_CAVE):
                return m.start()
    raise RowsError('no room between the functions')


def _win_gap(data, a, text):
    """As _x86_gap, in HX Edit.exe, whose code starts at TEXT: behind a ret, int3 up to a multiple of 16."""
    for m in re.compile(b'(?:\xc3|\xc2.\x00)(\xcc{%d,15})(?!\xcc)' % len(_WIN_CAVE), re.S).finditer(data, a):
        if (m.end() - text) % 16 == 0:
            return m.start(1)
    raise RowsError('no room between the functions')


def _bytes_places(data, table, area, cave, gap, stock_gap, done, undo):
    """[(offset, new bytes)] for x86_64 and Windows. AREA(what, offsets so far): where to look; GAP(offset): the cave's
    place; DONE: DATA has the change; UNDO: bytes as HX Edit has them."""
    out, calls, seen = [], [], {}
    for what, old, new in table:
        now, then = (new, old) if done else (old, new)
        at = _find(data, *area(what, seen), now, then if done else old, what)
        seen.setdefault(what, at[0][0])
        for (o, n), old_part, new_part in zip(at, old, new):
            if new_part is None:
                continue
            k = new_part.find(_CALL)
            if k >= 0:
                calls.append((o, k))
            want = old_part if undo else new_part
            if k >= 0 and not undo:
                out.append((o, want[:k], k))
            elif b'....' not in want:
                out.append((o, want, None))
    (o, k), = calls
    if done:
        g = o + k + 5 + struct.unpack_from('<i', data, o + k + 1)[0]
        if not 0 <= g <= len(data) - len(cave) or data[g:g + len(cave)] != cave:
            raise RowsError('the call leads elsewhere')
    else:
        g = gap(o)
    if undo:
        return [(a, b) for a, b, _ in out] + [(g, stock_gap)]
    call = b'\xe8' + struct.pack('<i', g - (o + k + 5)) + b'\x90'
    return [(a, b if c is None else b + call) for a, b, c in out] + [(g, cave)]


def _places(data, name, done=False, undo=False):
    """[(file offset, new bytes)] of the change in the code NAME of the program DATA; DONE: in one that has it (UNDO: the
    bytes HX Edit has there, HX Edit.exe only). RowsError if any place is not there once."""
    if name == WIN:
        _, secs, _ = hxedit_rows._pe(data)
        _, size, off = secs[0]                                                # .text; one section, so offsets go as addresses

        def area(what, seen):                                                 # the factory's type test is just before the float test
            return (max(off, seen['factory'] - 0x100), seen['factory']) if what == 'type' else (off, off + size)
        return _bytes_places(data, _WINDOWS, area, _WIN_CAVE, lambda a: _win_gap(data, a, off), b'\xcc' * len(_WIN_CAVE), done, undo)
    code = Code(data, next(c for c, n in ARCH.items() if n == name))
    if code.cpu != ARM64:
        got = _bytes_places(code.text, _X86, lambda what, seen: code.function(what), _X86_CAVE, lambda a: _x86_gap(code, a), b'',
                            done, False)
        return [(code.off + at, new) for at, new in got]
    out = []
    for what, old, new in _ARM:
        a, b = (code.off + 4 * i for i in code.function(what))
        (at, _), = _find(data, a, b, (new if done else old,), (None,), what)
        if (at - code.off) % 4:
            raise RowsError(f'{what}: not at an instruction')
        out.append((at, new))
    return out


def _codes(data):
    if hxedit_rows._pe(data):
        return [WIN]
    names = [ARCH[c] for c in hxedit_rows.arches(data) if c in ARCH]
    if not names:
        raise RowsError('the program does not read as a Mach-O or PE32 file')
    return names


def state(data):
    """{arch: True (a float knob can show the slots' names), False (HX Edit as it is) or why neither} of the program DATA.
    RowsError for no program."""
    out = {}
    for name in _codes(data):
        try:
            _places(data, name)
            out[name] = False
        except RowsError as e:
            try:
                _places(data, name, done=True)
                out[name] = True
            except RowsError:
                out[name] = str(e)
    return out


def patch(data):
    """The program DATA with the change in every code it has. RowsError if one of them isn't known: nothing is changed then,
    as the catalog is the same for all. HX Edit.exe also loses Line 6's signature, which the change breaks."""
    st = state(data)
    left = [f'{a} ({hxedit_rows.WHERE[a]}): {w}' for a, w in st.items() if isinstance(w, str)]
    if left:
        raise RowsError('; '.join(left))
    out = bytearray(data)
    for name, has in st.items():
        for at, new in () if has else _places(data, name):
            out[at:at + len(new)] = new
    return bytes(hxedit_rows.unsigned(out)) if WIN in st and not st[WIN] else bytes(out)


def undo_win(data):
    """HX Edit.exe's DATA without the change (hxedit_rows knows it by its SHA-256); DATA itself if it hasn't got it."""
    if state(data) != {WIN: True}:
        return data
    out = bytearray(data)
    for at, old in _places(data, WIN, done=True, undo=True):
        out[at:at + len(old)] = old
    return bytes(hxedit_rows.unsigned(out))


# ---------------------------------------------------------------- in hxedit_patch's plan

def _read(path):
    if not os.path.isfile(path):
        raise RowsError('the program is not here')
    with open(path, 'rb') as f:
        return f.read()


def plan_names(plan, models, path, index_type):
    """Give the knobs of PLAN that hold a slot's number the type ir_select: a relabeled float knob that make_plan shows as a
    number (INDEX_TYPE) if the program at PATH can take it, and an added model's whole-number knob the firmware fills a
    list for (MODELS: the image's), from 1 to 128 at most. Sets plan['slot_names']: None (no such knob), 'catalog' (the catalog
    is enough), 'program' (write() has to follow) or why the knob keeps its number."""
    plan['slot_names'] = None
    by_name = {m['name']: m for m in models}
    for name, a in plan.get('add', {}).items():
        lists = {p['name'] for p in by_name[name]['params'] if p['type'] == 2 and p['meta'].get('displayType') == 'dynamicList'}
        for e in a['def']['params']:
            if e['symbolicID'] in lists and e['min'] == 1 and e['max'] <= SLOTS:
                e['displayType'] = IR_SELECT
                plan['slot_names'] = 'catalog'
    floats = [(r['types'], k) for r in plan.get('relabel', {}).values() for k, v in r.get('types', {}).items() if v[1] == index_type]
    own = [e for a in plan.get('add', {}).values() for e in a['def']['params'] if e.get('displayType') == index_type]
    if not floats and not own:
        return
    try:
        patch(_read(path))
    except RowsError as e:
        plan['slot_names'] = str(e)
        return
    for types, k in floats:
        types[k] = [types[k][0], IR_SELECT]
    for e in own:
        e['displayType'] = IR_SELECT
    if not any(e.get('displayType') == index_type for d in plan.get('defs', {}).values() for e in d['knobs']):
        plan['types'].pop(index_type, None)
    plan['slot_names'] = 'program'


def write(plan, path):
    """The change in the program at PATH, if plan_names found that PLAN needs it."""
    if plan['slot_names'] == 'program':
        new = patch(_read(path))
        with open(path, 'wb') as f:
            f.write(new)


def said(plan):
    """report's line, or None."""
    how = plan.get('slot_names')
    if how in ('catalog', 'program'):
        return '+ Model shows the name of the capture in its slot, as the IR blocks do'
    return how and f'! Model shows its number, not the capture\'s name: {how}'


def as_planned(want, have, index_type):
    """{knob: display type} WANT, with ir_select where a copy (HAVE) shows names and the plan alone would show the number."""
    return {k: IR_SELECT if v == index_type and have.get(k) == IR_SELECT else v for k, v in want.items()}


def problems(floats, path):
    """check's part: with FLOATS (the float knobs a copy's catalog shows as ir_select) every code of its program at PATH must
    have the change, else the knob is missing there."""
    if not floats or not os.path.isfile(path):
        return []
    try:
        st = state(_read(path))
    except RowsError as e:
        st = {'the program': str(e)}
    return [f'{", ".join(floats)}: no knob on {a} ({hxedit_rows.WHERE.get(a, "unknown")}), its program is not changed for the '
            f'slots\' names' for a, v in st.items() if v is not True]
