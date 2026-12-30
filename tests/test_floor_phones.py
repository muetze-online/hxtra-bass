"""floor_overlay feature phones (tools/patch_floor_phones.py, tools/floor_block.py) on both pinned Floor bases
(HELIX_FLOOR_HXF stock, HXTRA_FLOOR_BASE Unbound): what the image changes, the model, its place in the browser and Entry 0's tables read
by the firmware's own code (unicorn), the knobs' way through the parameter map to the gains, every bus user in every composite,
Phones Monitor's values and texts, its two switches on DSP 0, what the firmware's setter sends, and the budget. test_floor_midi.py and test_floor_volume_off.py use its helpers.
Gegenproben: the stock image's bus users, its Phones Monitor without the fourth value, a Blob 0 that is not stock is refused.
Not covered: the DSPs themselves (that both primitives skip a bus above 15 is read from their code), the sound, the unit."""
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc', 'tests'):
    sys.path.insert(0, str(ROOT / d))
import floor_block  # noqa: E402
import floor_budget as bud  # noqa: E402
import floor_overlay as fo  # noqa: E402
import floor_sharc  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import patch_dist  # noqa: E402
import patch_floor_midi  # noqa: E402
import patch_floor_phones as ph  # noqa: E402
import test_click as tc  # noqa: E402
import test_firmware_tables as ft  # noqa: E402
from floor_images import poked  # noqa: E402
from patch_floor_menu import TEXT_FN  # noqa: E402
from test_floor_menu import OUT, VALUE  # noqa: E402
from patch_floor_mirror import offset  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
DB = kp.FLOOR_DB
VARS = {'stock': 'HELIX_FLOOR_HXF', 'unbound': 'HXTRA_FLOOR_BASE'}


def base(name):
    path = os.environ.get(VARS[name])
    if not path or not os.path.exists(path):
        pytest.skip(f'{VARS[name]} is not set')
    return kp.load_l6ia_from_any(path)[0]


class Image:
    """An image and what the tests read of it."""

    def __init__(self, data):
        self.data = data
        self.entries = [data[e['payload_off']:e['payload_off'] + e['payload_len']] for e in l6ia.parse(data)]
        self.e0, self.e4, self.e5 = (kp.get_entry_swapped(data, k) for k in (0, DB.META, DB.DB))
        self.info = kp.parse_entry3_full(self.e4)
        self.b0 = floor_block.blob0(self.e5)

    def model(self, name):
        return kp.find_model(self.info, name)

    def blob(self, name):
        w = struct.unpack('<%dI' % (len(self.e5) // 4), self.e5)
        return list(kp.entry4_blob.blob(w, self.model(name)['blob_index']))


def changed(a, b):
    return [k for k, (x, y) in enumerate(zip(a.entries, b.entries)) if x != y]


def pair(name, features):
    data = base(name)
    return name, Image(data), Image(fo.overlay(data, features))


@pytest.fixture(scope='module', params=VARS)
def images(request):
    """(base name, base, with the Phones block)"""
    return pair(request.param, ['phones'])


# ------------------------------------------------------------------ the model (test_floor_midi.py has its block checked by these too)
def check_model(images, mod, but=()):
    """The model and its knobs, every other model as it was (but those named), and its folder, the last of its category."""
    _, a, b = images
    m = b.model(mod.NAME)
    assert m['model_id'] == len(a.info['models']) and m['displayName'] == mod.DISPLAY and m['meta']['subcategory'] == 'stereo'
    assert [(p['name'], p['slot'], p['type']) for p in m['params']] == [(p['name'], p['slot'], p['type']) for p in mod.PARAMS]
    words = lambda p: struct.unpack_from('<3I', b.e4, p['off'] + 20)  # noqa: E731 (min, max, default)
    assert [words(p) for p in m['params']] == [tuple(p['raw'][5:8]) for p in mod.PARAMS]

    def view(i):
        return {x['name']: (x['words'][2], repr([{k: v for k, v in p.items() if k != 'off'} for p in x['params']]), x['meta'])
                for x in i.info['models']}
    va, vb = view(a), view(b)
    assert list(vb) == list(va) + [mod.NAME] and [n for n in va if va[n] != vb[n]] == list(but)
    category, folder = mod.FOLDER
    before, after = tc.browser(a.data), tc.browser(b.data)
    assert after[category][:-1] == before[category]
    name, items = after[category][-1]
    assert name == folder and [i[1:] for i in items] == [(m['words'][2], mod.DISPLAY)]
    assert {c: f for c, f in after.items() if c != category} == {c: f for c, f in before.items() if c != category}


def check_tables(images, mod):
    """The firmware's own init, cost lookup and Table 2 reader: every row of the base as before, the block's ID and cost."""
    pytest.importorskip('unicorn')
    _, a, b = images
    cs, ts = ft.emulate(a.e0, ft.FLOOR)
    cb, tb = ft.emulate(b.e0, ft.FLOOR)
    rows = ft.table1(b.e0, ft.FLOOR)
    ni = b.model(mod.NAME)['words'][2]
    assert {r[0] for r in rows} == set(cs) | {ni} and all(cb[k] == cs[k] and tb[k] == ts[k] for k in cs)
    assert [r[1:] for r in rows if r[0] == ni] == [(mod.PRESET_ID, 0, mod.DSP_COST)] and cb[ni] == (0, mod.DSP_COST)
    assert [r[1] for r in rows].count(mod.PRESET_ID) == 1


def knob_ways(b):
    """{slot: {(member, control)}} of the parameter map's writers; its header counts add up. (A path is [1, member + 1].)"""
    pm, nodes, edges, slots = tc.pmap(b)
    tc.check_counts(pm, nodes, edges)
    out = {}
    for slot, n in slots.items():
        out[slot] = {(b[nodes[e[1]][3][0] + 1] - 1, nodes[e[1]][3][1]) for e in edges if e[0] == n}
    return out


def check_needs(images, feature):
    """floor_budget's numbers cover the built image's, on either base."""
    name, a, b = images
    room, need = bud.free(a.data, fo.BASES[name]), bud.NEEDS[feature]
    grown = [len(y) - len(x) for x, y in zip(a.entries, b.entries)]
    counted = need['meta'] - bud.shared('meta', [feature], room['strings_back'])
    assert grown[2] == 0 and counted - 1_024 < grown[DB.META] <= counted and grown[DB.DB] <= need['db'], (grown, counted)
    assert len(b.b0) - len(a.b0) <= need.get('blob0', 0)
    assert 'block3' not in need and not bud.check(room, [feature])


def test_only_its_entries_change(images):
    name, a, b = images
    assert changed(a, b) == ([0, 2, 4, 5] if name == 'stock' else [0, 4, 5])
    if name == 'stock':         # Blob 0's buffer enlarged as dist_mix does, no code
        x, y = (struct.unpack('<%dI' % (len(i.entries[2]) // 4), i.entries[2]) for i in (a, b))
        assert {i: v for i, (u, v) in enumerate(zip(x, y)) if u != v} == {i: v[1] for i, v in patch_dist.FLOOR_E2.items()}


def test_the_model(images):
    check_model(images, ph, but=[ph.APP])      # Phones Monitor's maximum: test_phones_monitor


def test_firmware_reads_the_tables(images):
    check_tables(images, ph)


def test_needs(images):
    check_needs(images, 'phones')


# ------------------------------------------------------------------ the sound's way
def bus_users(b0):
    """{(composite, member): (primitive, bus)} of every bus user there is."""
    out = {}
    for c in range(0x600000, 0x600000 + b0[0xf]):
        h = b0[b0[0x10] + 7 * (c - 0x600000):][:7]
        for k in range(h[2]):
            r = b0[h[3] + 20 * k:][:20]
            if r[6] in (ph.BUS_ADD, ph.BUS_READ):
                sets = dict(zip(*[iter(b0[r[12]:r[12] + 2 * r[11]])] * 2))
                out[c, k] = (r[6], sets.get(1))
    return out


def test_only_the_headphones_buses_move(images):
    """Every bus user but the five moved ones, the two writers taken out, the block's and the ramp's is as before. The headphones' reader and all that feeds it are on
    one bus, which on DSP 1 gets nothing else but DSP 0's over the link; DSP 0 has no writer of it but the block's and the ramp's."""
    _, a, b = images
    x, y = bus_users(a.b0), bus_users(b.b0)
    comp = kp.entry4_blob.top_type(b.blob(ph.NAME))
    feeds = {(comp, 3), (comp + 1, 3), (ph.DSP0, 195)}
    assert set(x) - set(y) == set(ph.OUTPUTS) and {k: v for k, v in y.items() if x.get(k) != v} == {
        **{(ph.DSP1, m): (prim, ph.FREE_BUS) for m, prim in ph.MOVED},
        **{k: (ph.BUS_ADD, ph.FREE_BUS) for k in feeds}}

    def on(users, bus):
        return {k for k, v in users.items() if v[1] == bus}
    link = {(0x600000, 100), (ph.DSP1, 35)}         # DSP 0 reads its bus 6 for the link, DSP 1 adds it to its own
    moved = {(ph.DSP1, m) for m, _ in ph.MOVED}
    assert on(x, ph.PHONES_BUS) == moved and on(x, ph.FREE_BUS) == link | set(ph.OUTPUTS), 'the stock'
    assert on(y, ph.PHONES_BUS) == set() and on(y, ph.FREE_BUS) == link | moved | feeds
    assert {k for k in on(y, ph.FREE_BUS) if y[k][0] == ph.BUS_READ} == {(0x600000, 100), (ph.DSP1, 197)}
    assert kp.sharc_blob0_check(list(b.b0), DB.BLOB0_MAX) is None


def test_a_blob_0_that_is_not_stock_is_refused(images):
    with pytest.raises(SystemExit, match='is on bus 6, not 10'):
        ph.patch_blob0(images[2].b0)


def other_user_of_kept(b0):
    """Blob 0's word of the first buffer a member of DSP 0's root outside the ramp's range writes, not one of the jack's three."""
    r = next(r for k, r in ((k, ph.record(b0, ph.DSP0, k)) for k in range(ph.RAMP_AT)) if b0[r + 9])
    return b0[r + 10], ph.KEPT


def field(comp, member, word):
    return lambda b0: (ph.record(b0, comp, member) + word, None)


@pytest.mark.parametrize('where, message', [
    (field(ph.DSP1, ph.MOVED[0][0], 6), 'member 138 of 0x600001 is not the stock 0x25e8 with a bus'),
    (field(*ph.OUTPUTS[0], 14), 'member 7 of 0x60000b is not the stock one'),
    (field(*ph.OUTPUTS[1], 14), 'member 7 of 0x600013 is not the stock one'),
    (lambda b0: (b0[0x10] + 7 * (ph.RAMP - ph.DSP0), None), '0x60000a is not the stock one'),
    (lambda b0: (b0[0x10], None), 'the root of DSP 0 has 40 switches'),
    (field(ph.INPUT_BLOCK, 3, 6), '0x600002 is not the stock one'),
    (field(ph.DSP0, ph.JACK_AT, 6), 'do not hand the guitar to DSP 1 as in stock'),
    (other_user_of_kept, 'of DSP 0 uses buffer 14 or 13'),
    (field(ph.DSP0, ph.RAMP_AT, 14), 'the root of DSP 0 is not the stock one'),
])
def test_another_word_of_blob_0_is_refused(images, where, message):
    b0 = list(images[1].b0)
    at, value = where(b0)
    b0[at] = b0[at] + 1 if value is None else value
    with pytest.raises(SystemExit, match=message):
        ph.patch_blob0(b0)


SITES = {**{ph.TEXTS + ph.ROW * k: 'the list at 0x280999f4' for k in range(ph.HP_BLOCK)}, ph.TEXTS_PTR: 'the list at 0x280999f4',
         ph.SEND_AT + 7: 'the setter at 0x2814f8a4',
         **{va + len(stock) - 1: f'the signal flow at {va:#x}' for va, (stock, _) in ph.ICONS.items()}}


@pytest.fixture
def no_model(monkeypatch):
    """The patcher without its first steps, Blob 0 and the model: what it checks in Entry 0 comes after."""
    monkeypatch.setattr(ph, 'patch_blob0', lambda b0: (b0, 0))
    monkeypatch.setattr(ph, 'app0', lambda data: {})
    monkeypatch.setattr(floor_block, 'add_block', lambda data, *a, **k: (data, None))


@pytest.mark.parametrize('va', SITES)
def test_other_bytes_at_a_site_are_refused(images, no_model, va):
    with pytest.raises(SystemExit, match=f'{SITES[va]} is not stock'):
        ph.patch(poked(images[1].data, va), lambda *_: None)


def test_the_stocks_bytes_are_taken(images, no_model):
    ph.patch(images[1].data, lambda *_: None)


def test_the_composite(images):
    """Level's gains go into the headphones' bus from two neighbouring buffers, Dry Thru's stay in the path; no buffer but its own."""
    _, _, b = images
    head, members = patch_dist._composite(b.b0, kp.entry4_blob.top_type(b.blob(ph.NAME)))
    assert [m[0][6] for m in members][1:6] == [ph.GAIN, ph.GAIN, ph.BUS_ADD, ph.GAIN, ph.GAIN]
    assert [(list(m[1]), list(m[2])) for m in members] == [
        ([], [0, 1]), ([0], [2]), ([1], [3]), ([2, 3], []), ([0], [0]), ([1], [1]), ([0, 1], [])]
    assert head[1] == 4, 'its buffers'


def test_the_knobs_reach_their_gains(images):
    assert knob_ways(images[2].blob(ph.NAME)) == {1: {(1, 1), (2, 1)}, 2: {(4, 1), (5, 1)}}


def test_host_blob_is_the_kits():
    """One writer of member 1 per parameter: word for word kit_patch_amp.nam_host_blob's, the layout every added effect has."""
    writers = [(k, 1, p['pid']) for k, p in enumerate(ph.PARAMS)]
    assert floor_block.host_blob(0x600123, ph.PARAMS, writers) == list(kp.nam_host_blob(0x600123, ph.PARAMS))


# ------------------------------------------------------------------ Phones Monitor (test_floor_volume_off.py: Volume Knob Controls)
def text_of(m, sid, value):
    """The value text of an integer value (test_floor_menu.value_text for a stock setting, whose limits need the DSP's model)."""
    m.write(VALUE, struct.pack('<2I', 2, value))
    m.write(OUT, b'\xee' * 64)
    assert m.call(TEXT_FN, sid, VALUE, OUT, 0x20) == 0
    return m.read(OUT, 64).split(b'\0')[0]


def check_setting(m4emu, images, sid, texts, new=1):
    """Setting sid has the values 1.. with these texts, the stock ones before the last `new` as they were."""
    ma, mb = (machine(m4emu, i.e0) for i in images[1:])
    n = len(texts)
    assert [text_of(mb, sid, v) for v in range(1, n + 1)] == texts
    assert [text_of(ma, sid, v) for v in range(1, n - new + 1)] == texts[:-new]


def params_changed(a, b):
    """[(model, parameter, maximum before, after)] of every parameter with another record; nothing but the maximum differs."""
    out = []
    for x, y in zip(a.info['models'], b.info['models']):
        for p, q in zip(x['params'], y['params'], strict=True):
            u, v = (struct.unpack_from('<6I', i.e4, r['off'] + 8) for i, r in ((a, p), (b, q)))   # name, type, slot, min, max, default
            assert u[:4] + u[5:] == v[:4] + v[5:] and repr(p['meta']) == repr(q['meta'])
            if u != v:
                out.append((x['name'], p['name'], u[4], v[4]))
    return out


def test_phones_monitor(m4emu, images):
    check_setting(m4emu, images, ph.SETTING, [b'Multi', b'1/4"', b'XLR', b'HP Block', b'Dry', b'Input'], new=3)
    assert params_changed(*images[1:]) == [(ph.APP, ph.SETTING_NAME, 3, 6)]


def writers_of(image, app, name):
    """{(path word, control): f(value)}: the switches the DSP's parameter map drives from an integer parameter alone (its name or its
    slot), through its compares with a constant (0x43) and ors (0x58)."""
    _, nodes, edges, slots = tc.pmap(image.blob(app))
    root = slots[name if isinstance(name, int) else next(p['slot'] for p in image.model(app)['params'] if p['name'] == name)]

    def into(n):
        return [e[0] for e in edges if e[1] == n]

    def value(n, v):
        op, data = nodes[n][0], nodes[n][3]
        if op == 0x43 and into(n) == [root]:
            return v == data[0]
        if op == 0x58:
            return any([value(k, v) for k in into(n)])
        raise KeyError(n)
    out = {}
    for op, _, _, data, src in ((*nodes[n][:4], into(n)) for n in nodes):
        if op != 1:
            continue
        try:
            value(src[0], 0)
        except (KeyError, IndexError):
            continue
        out[data[:2]] = lambda v, n=src[0]: value(n, v)
    return out


def test_hp_block_switches_every_other_feed_off(images):
    """The switches Phones Monitor drives on DSP 1, one per writer of the headphones' bus: each on for some stock value, none for
    HP Block, Dry and Input."""
    w = writers_of(images[2], ph.APP, ph.SETTING_NAME)
    on = {v: {c for c, f in w.items() if f(v)} for v in range(1, 7)}
    assert len(w) == 4 == len(ph.MOVED) - 1 and on[1] == set(w) and on[2] and on[3]
    assert on[ph.HP_BLOCK] == on[ph.DRY] == on[ph.INPUT] == set()


# ------------------------------------------------------------------ Dry and Input, on DSP 0
def members(b0, comp):
    """[(primitive, flags, inputs, outputs, init, connection ids)] of a composite."""
    h = b0[b0[0x10] + 7 * (comp - 0x600000):][:7]
    out = []
    for k in range(h[2]):
        r = b0[h[3] + 20 * k:][:20]
        w = b0[r[2]:][:5]
        assert r[1] != 3 or w[:3] == [2, r[2] + 3, 0]
        ids = {0: None, 3: w[3:]}.get(r[1], w[:r[1]])
        out.append((r[6], r[4], b0[r[8]:][:r[7]], b0[r[10]:][:r[9]], b0[r[12]:][:2 * r[11]], ids))
    return out


def test_every_list_of_buffers_is_in_a_row(images):
    """The DSP reads a member's first input and first output buffer and counts on from there (0x1796f2). A list with a gap is another buffer's
    sound: Dry was silent with the guitar as the ramp's third input, [4, 5, 14] (2026-12-25)."""
    for i in images[1:]:
        lists = [(hex(c), k, w) for c in range(0x600000, 0x600000 + i.b0[0xf]) for k, m in enumerate(members(i.b0, c)) for w in m[2:4]]
        assert sum(len(w) > 1 for *_, w in lists) > 3_000 and not [x for x in lists if x[2] != list(range(x[2][0], x[2][0] + len(x[2])) if x[2] else [])]


def test_input_hangs_behind_path_1s_input(images):
    """The ramp behind path 1's Input: the stock's members, and ahead of its way out the feed behind its switch. In the roots nothing else
    changes but the guitar's buffer, Dry's two members behind the others and the Output blocks' memory."""
    _, a, b = images
    comp = kp.entry4_blob.top_type(b.blob(ph.NAME)) + 1
    was, now = members(a.b0, ph.RAMP), members(b.b0, comp)
    assert now == was[:-1] + [(ph.BUS_ADD, 0, [0, 1], [], [1, 6], [0, 0])] + was[-1:]
    assert b.b0[b.b0[0x10] + 7 * (comp - 0x600000):][:3] == [1, 2, 5] and members(b.b0, ph.RAMP) == was
    outputs = {c for c, _ in ph.OUTPUTS}
    for root in (ph.DSP0, ph.DSP1):
        x, y = ([i.b0[ph.record(i.b0, root, k):][:20] for k in range(i.b0[i.b0[0x10] + 7 * (root - 0x600000) + 2])] for i in (a, b))
        assert len(y) - len(x) == (2 if root == ph.DSP0 else 0)
        for k, (p, q) in enumerate(zip(x, y)):
            if (root, k) == (ph.DSP0, ph.RAMP_AT):
                assert q[6] == comp and q[13:19] == patch_dist.sub_record(b.b0, comp) and q[:6] + q[7:13] == p[:6] + p[7:13]
            elif p[6] in outputs:
                assert q[13:19] == patch_dist.sub_record(b.b0, p[6]) and q[:13] + [q[13] + 1] + q[14:] == p
            else:
                assert p == q, (hex(root), k)


def test_dry_adds_the_guitar_that_goes_to_dsp_1(images):
    """DSP 0's root reads the jack, or a copy of silence, into a buffer nothing else touches to its end, and hands that one to DSP 1. Its two
    new members, behind all others and one switch of the root's own, copy it beside itself and add the two to bus 6. The other members'
    buffers are the stock's."""
    _, a, b = images
    x, y = (members(i.b0, ph.DSP0) for i in (a, b))
    assert y[194:] == [(0, 1, [14], [13], [], [78, 0]), (ph.BUS_ADD, 0, [13, 14], [], [1, 6], [78, 0])] and len(x) == 194
    changed = {k: (q[2], q[3]) for k, (p, q) in enumerate(zip(x, y)) if p[2:4] != q[2:4]}
    assert changed == {140: ([], [14]), 141: ([1], [14]), 142: ([14], [])}
    assert (y[140][0], y[140][4], y[142][0], y[142][4]) == (ph.JACK, [1, ph.GUITAR], 0x232a, [1, 0x1d])
    for buf, own in ((14, {140, 141, 142, 194, 195}), (13, {194, 195})):
        users = {k for k, m in enumerate(y) if buf in m[2] + m[3]}
        assert own < users and not (users - own) & {*range(28), *range(140, len(y))}
    assert [p[4:] for p in x] == [q[4:] for q in y[:194]]
    heads = [i.b0[i.b0[0x10]:][:7] for i in (a, b)]
    used = {m[5][0] // 2 for m in x if m[5]}
    assert (heads[0][:3], heads[1][:3], max(used)) == ([39, 15, 194], [40, 15, 196], 38) and heads[0][4] == heads[1][4]


def test_the_output_blocks_writers_are_gone(images):
    """The writers of bus 6 are copies behind the same switch, into a buffer the block has nothing else in; the other members stay."""
    _, a, b = images
    for comp, k in ph.OUTPUTS:
        x, y = members(a.b0, comp), members(b.b0, comp)
        assert x[k][:5] == (ph.BUS_ADD, 0, [0, 1], [], [1, 6]) and y[k] == (0, 1, [0], [2], [], x[k][5])
        assert x[:k] + x[k + 1:] == y[:k] + y[k + 1:] and not any(2 in m[2] + m[3] for m in x)
        heads = [i.b0[i.b0[0x10] + 7 * (comp - 0x600000):][:7] for i in (a, b)]
        assert heads[1] == [heads[0][0], 3, *heads[0][2:]] and heads[0][1] == 2


def wanted(b0, root):
    """(DM, PM) the members of a root want, a list entry's words with them."""
    h = b0[b0[0x10] + 7 * (root - 0x600000):][:7]
    rows = [b0[h[3] + 20 * k:][:20] for k in range(h[2])]
    return sum(r[13] for r in rows) + sum(b0[h[5] + 4 * k + 1] for k in range(h[4])), sum(r[14] for r in rows)


def test_the_roots_fit_their_heaps(images):
    """The DSP does not start with a root that wants more than its heaps hold: ':-33' on a Helix Floor, 2026-12-24, with 5 words of DM
    too many. The heaps' sizes are Entry 2's; the stock's roots take them to the word."""
    _, a, b = images
    for i in (a, b):
        e2 = floor_sharc.entry2(i.data)
        dm, pm = (struct.unpack_from('<I', e2, 4 * w)[0] & 0xffff for w in (43461, 43472))
        want = [wanted(i.b0, r) for r in (ph.DSP0, ph.DSP1)]
        assert all(d <= dm and p <= pm for d, p in want), (want, dm, pm)
        assert i is b or (max(d for d, _ in want), max(p for _, p in want)) == (dm, pm), 'no word to spare in the base'
        assert not ph.room(i.b0)
    before, after = ([wanted(i.b0, r) for r in (ph.DSP0, ph.DSP1)] for i in (a, b))
    grown = [[v - u for u, v in zip(i.b0[i.b0[0xb]:][:40], b.b0[b.b0[0xb]:][:40])] for i in (a,)][0]
    assert grown == [0] * 13 + [-1, 0, 0, 0, 3, 0] + [0] * 14 + [-2] + [0] * 6
    assert [v[0] - u[0] for u, v in zip(before, after)] == [-1, -2] and [v[1] - u[1] for u, v in zip(before, after)] == [0, 0]


def node_rows(b):
    """The node rows of a blob's parameter map."""
    pm = b[b[6]:b[6] + b[7]]
    return [pm[pm[0] + 10 * k:pm[0] + 10 * k + 10] for k in range(pm[18])]


def test_dsp_0s_app_sets_the_two_switches(images):
    """The app's parameter map with slot 64: the stock's nodes, edges and slots, and Input's switch on for 6, Dry's for 5; every word that
    names a path is in the list the loader relocates, and the paths are the ramp's and the root's own."""
    _, a, b = images
    was, now = a.blob(ph.APP0), b.blob(ph.APP0)
    pa_, pb = tc.pmap(was), tc.pmap(now)
    tc.check_counts(*pb[:3])
    assert pb[1].items() >= pa_[1].items() and set(pb[2]) > set(pa_[2]) and pb[3] == {**pa_[3], ph.SLOT: len(pa_[1])}
    w = writers_of(b, ph.APP0, ph.SLOT)
    assert {(tuple(now[p:p + 2]), c): [v for v in range(8) if f(v)] for (p, c), f in w.items()} == {((1, 28), 0): [6], ((1, 0), 39): [5]}

    pointers = [[b[b[4] + 2 * k + 1] for k in range(b[5])] for b in (was, now)]
    moved = now[10] - was[10]
    assert set(pointers[1]) > {at + moved * (at >= was[10]) for at in pointers[0]} and len(pointers[1]) == len(pointers[0]) + 5
    written = {now[6] + n[0] for n in node_rows(now) if n[3] == 1}
    assert {at for at in pointers[1] if at < now[10]} >= written and {at for at in pointers[1] if at >= now[10]} == {
        now[10] + 4 * k for k in range(now[11])}, 'every writer and every init record names a path'
    rows = [now[now[10] + 4 * k:][:4] for k in range(now[11])]
    assert [(tuple(now[r[0]:][:2]), r[1], now[r[2]:][:2], r[3]) for r in rows[was[11]:]] == [
        ((1, 0), 64, [1, 1], 1), ((1, 28), 0, [1, 0], 2), ((1, 0), 39, [1, 0], 2)]
    assert [(r[:2], r[3]) for r in rows[:was[11]]] == [(was[was[10] + 4 * k:][:2], was[was[10] + 4 * k + 3]) for k in range(was[11])]
    assert now[now[8]:][:2 * now[9]] == was[was[8]:][:2 * was[9]] and len(now) < 0xd4fb and now[:4] == was[:4]


SETTER, OLD, LOCK, UNLOCK, SEND, APP_OF = 0x2814f448, 0x2814f2a8, 0x281567e0, 0x281569f8, 0x281167bc, 0x28116710
BUSY, STATE, NOTICE = 0x28137e48, 0x2809300c, 0x2813b360


@pytest.mark.parametrize('sid', (0x9d, 0x9e, 0x9f))
def test_the_setter_sends_it_to_both_dsps(m4emu, images, sid):
    """The firmware's setter of the I/O settings, whole: it sends every one once, as the stock, and Phones Monitor to DSP 0's slot too; when
    the first send fails, the second is left out. It returns what the stock does."""
    returned = {}
    for image, new in ((images[1], False), (images[2], True)):
        for fail in (0, -5):
            m, sent = machine(m4emu, image.e0), []

            def send(m):
                sent.append((m.reg('r1') - 0xa000, m.reg('r2'), m.read(m.reg('r3'), 8)))
                m.reg('r0', fail & 0xffffffff)
            for fn in (OLD, LOCK, UNLOCK, BUSY, STATE, NOTICE, 0x28109ce8):
                m.stub(fn, lambda m: m.reg('r0', 0))
            m.stub(APP_OF, lambda m: m.reg('r0', 0xa000 + m.reg('r1')))
            m.stub(SEND, send)
            m.write(VALUE, struct.pack('<2I', 2, 5))
            m.u32(OUT + 12, OUT + 0x100)
            got = m.call(SETTER, OUT, sid, VALUE, 1)
            assert len(sent) == (2 if new and sid == ph.SETTING and not fail else 1), (sent, fail)
            assert returned.setdefault(fail, got) == got
            assert all(v == struct.pack('<2I', 2, 5) for _, _, v in sent) and [s[:2] for s in sent[1:]] in ([], [(0, ph.SLOT)])


@pytest.mark.parametrize('at, picture', [(0x280d3d32, 0), (0x280d3f06, 2), (0x280d3ffc, 1)])
def test_the_signal_flow_has_a_picture_for_it(m4emu, images, at, picture):
    """From each of the three places where the signal flow asks for the kind of a Send/Return block to the picture it sets: Send, Return and
    FX Loop get what the stock gives them; every kind before them, the Phones block's among them, the Send's, and in the stock a number of no picture."""
    kind_of, texts_of, set_picture, end = 0x28147a14, 0x281564a4, 0x2808e604, 0x280d3b94
    table = struct.unpack('<24I', images[1].e0[offset(images[1].e0, 0x280d811c, 96):][:96])
    for image in images[1:]:
        for kind in range(1, 0x17):
            m, got, regs = machine(m4emu, image.e0), [], {'r5': 3, 'r6': 0, 'r7': 0, 'r10': 0}

            def back(m):
                for r, v in regs.items():
                    m.reg(r, v)
            m.stub(kind_of, lambda m: m.write(m.reg('r3'), bytes([kind])))
            m.stub(texts_of)
            m.stub(set_picture, lambda m: got.append(m.reg('r1')))
            m.stub(end, back, ph.jump(0x28ff0000))      # the emulator's RETURN: the fragment ends with a branch
            m.write(0x28f00000, struct.pack('<4I', 0, OUT, 0, 0))   # its frame: the picture's object, not in the bypassed state
            m.write(OUT, bytes(0x100))
            m.call(at, regs=regs)
            if 0x14 <= kind <= 0x16:
                assert got == [table[8 * (kind - 0x14) + picture]], hex(kind)
            elif image is images[2]:
                assert got == [table[picture]], hex(kind)
            else:
                assert not got or got[0] > 0x200, hex(kind)


def test_a_root_without_room_is_refused(images, monkeypatch):
    monkeypatch.setattr(ph, 'MAX', (20153, *ph.MAX[1:]))
    with pytest.raises(SystemExit, match='wants more memory than its DSP has: .*20154, 20153'):
        ph.patch_blob0(images[1].b0)


def test_together(images):
    """With click, midi_block, volume_off and dist_mix: every ID once, both blocks as alone, the whole as the budget counts it."""
    name, a, alone = images
    names = ['click', 'phones', 'midi_block', 'volume_off', 'dist_mix']
    b = Image(fo.overlay(a.data, names))
    ids = [r[1] for r in ft.table1(b.e0, ft.FLOOR)]
    assert [ids.count(i) for i in (605, 518, 517)] == [1, 1, 0], 'preset IDs (517 is HX Unbound\'s NAM A2 Full)'
    room = bud.free(a.data, fo.BASES[name])
    for r, k in (('meta', DB.META), ('db', DB.DB), ('entry2', 2)):
        counted = sum(bud.NEEDS[n].get(r, 0) for n in names) - bud.shared(r, names, room['strings_back'])
        assert len(b.entries[k]) - len(a.entries[k]) <= counted, r
    assert len(b.b0) - len(a.b0) <= sum(bud.NEEDS[n].get('blob0', 0) for n in names)
    assert not bud.check(room, names)

    def view(i, block):
        m = i.model(block)
        return repr([{k: v for k, v in p.items() if k != 'off'} for p in m['params']]), m['meta'], knob_ways(i.blob(block))
    assert view(b, ph.NAME) == view(alone, ph.NAME)
    assert view(b, patch_floor_midi.NAME) == view(Image(fo.overlay(a.data, ['midi_block'])), patch_floor_midi.NAME)
