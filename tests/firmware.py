"""firmware - the stock HX Stomp file for the features' firmware tests: Entry 0 with features built in, and reading its code.

Each helper skips the test when HX_STOMP_HXF is not set; mark the test `firmware` too, so the default run reports it as skipped."""
import contextlib
import dataclasses
import functools
import os
import struct

import pytest

import features
import menu_order
import patch_amp as pa
import patch_menu as pm


@functools.lru_cache(maxsize=None)
def _load(path):
    return pa.load_l6ia_from_any(path)[0]


def stock():
    """The stock L6IA."""
    path = os.environ.get('HX_STOMP_HXF')
    if not path:
        pytest.skip('HX_STOMP_HXF is not set')
    return _load(path)


@functools.lru_cache(maxsize=None)
def stock_entry(n):
    """Stock entry n, swapped."""
    return pa.get_entry_swapped(stock(), n)


def stock_e0():
    return stock_entry(0)


def menu_entry0(e0, *args, **kw):
    """patch_menu.menu_entry0 with the stock file's other entries, which a feature category's strip icons need."""
    return pm.menu_entry0(e0, *args, others=stock_entry, **kw)


def own_sections():
    """The HX Stomp's menu layout without tools/menu_order.py: each feature in the section its module names."""
    return dataclasses.replace(pm.STOMP_MENU, order=None)


def without_gr(mods=None):
    """The features but the GR meter, which is in every build: for a test of a build without it."""
    return [m for m in (features.load() if mods is None else mods) if features.name(m) != 'gr']


def reader(e0):
    """read(va, n): the n bytes of Entry 0 e0 at address va."""
    segs = pa._parse_e0_segments(e0)

    def read(va, n):
        o = pa._e0_vaddr_to_foff(segs, va, n)
        return bytes(e0[o:o + n])
    return read


def built(env, mods=None, ids=None, layout=None):
    """(read, the names of the features built in) of the stock Entry 0 with the features env turns on."""
    new, on = menu_entry0(stock_e0(), mods, env, ids, layout=layout)
    return reader(new), [features.name(m) for m in on]


def branch_target(at, hw):
    """The target of the bl or b.w hw (4 bytes) at at."""
    h1, h2 = struct.unpack('<2H', hw)
    s, j1, j2 = (h1 >> 10) & 1, (h2 >> 13) & 1, (h2 >> 11) & 1
    off = (s << 24) | ((~(j1 ^ s) & 1) << 23) | ((~(j2 ^ s) & 1) << 22) | ((h1 & 0x3ff) << 12) | ((h2 & 0x7ff) << 1)
    return at + 4 + off - ((1 << 25) if s else 0)


def built_e0(env, mods=None, ids=None):
    """The stock Entry 0 with the features env turns on."""
    return menu_entry0(stock_e0(), mods, env, ids)[0]


def assert_virtual(e0, feature, setting):
    """That Entry 0 e0 serves feature's setting as a virtual setting: GET_VALUE is the engine's, whose table holds the setting's ID,
    field, max and default as tools/setting_ids.py VIRTUAL gives them, and whose labels hold its label (its module's or tools/menu_order.py's); a setting with removed choices
    also has its mask in the removed-choices table."""
    import setting_ids
    name = f'{features.name(feature)}.{setting.key}'
    (vid, cid, bit, bits), = [(v, c, b, n) for v, c, b, n, who, _ in setting_ids.VIRTUAL if who == name]
    fn, stock = pm.VIRTUAL_HOOKS['get']
    assert reader(e0)(fn, len(stock)) != stock, 'GET_VALUE goes to the engine'
    width = bits | (pm.FROM_DEFAULT if setting.from_default else 0) | (pm.REMOVED if setting.removed else 0)
    assert struct.pack('<HBBBBB', vid, cid, bit, width, setting.max, setting.default) in e0, f'{name}: no table entry'
    if setting.removed:
        mask = sum(1 << n for n in setting.removed)
        assert struct.pack('<HH', vid, mask) in e0, f'{name}: no removed-choices entry'
    labels = {setting.label, menu_order.LABELS.get(name, setting.label)}      # without the order, and with it
    assert any(label.ljust(pm.VIRTUAL_LABEL_LEN, b'\0') in e0 for label in labels), f'{name}: no label'


@contextlib.contextmanager
def seen_modules():
    """{path: patch_menu.Module} of every module a build inside the with block assembles, for a test that checks which of a
    module's functions a hook reaches: modules[path]['symbol'] is that function's address in the build."""
    modules, real = {}, pm.Patch.module

    def module(self, path, inc=None):
        modules[path] = real(self, path, inc)
        return modules[path]
    pm.Patch.module = module
    try:
        yield modules
    finally:
        pm.Patch.module = real


def built_modules(env, mods=None, ids=None):
    """built(), and its modules (seen_modules)."""
    with seen_modules() as modules:
        read, on = built(env, mods, ids)
    return read, on, modules


@functools.lru_cache(maxsize=None)
def stock_xl_entry(n):
    """Stock entry n of the HX Stomp XL, swapped; skips the test when HX_STOMP_XL_HXF is not set."""
    path = os.environ.get('HX_STOMP_XL_HXF')
    if not path:
        pytest.skip('HX_STOMP_XL_HXF is not set')
    return pa.get_entry_swapped(_load(path), n)


def built_xl(env, mods=None, ids=None):
    """(read, the names of the features built in, the modules) of the stock HX Stomp XL Entry 0 with the features env turns on."""
    stock_xl_entry(0)
    with seen_modules() as modules:
        out, on = pm.menu_entries(stock_xl_entry, mods, env, ids, layout=pm.XL_MENU)
    return reader(out[0]), [features.name(m) for m in on], modules


def r12_constant(read, at):
    """The value the movw r12, movt r12 pair at at loads."""
    hw = struct.unpack('<4H', read(at, 8))
    assert (hw[0] & 0xfbf0, hw[2] & 0xfbf0, hw[1] & 0x8f00, hw[3] & 0x8f00) == (0xf240, 0xf2c0, 0xc00, 0xc00), f'no movw, movt r12 at {at:#x}'
    low, high = (((a & 0xf) << 12) | ((a >> 10 & 1) << 11) | ((b >> 12 & 7) << 8) | (b & 0xff) for a, b in (hw[:2], hw[2:]))
    return high << 16 | low


def chain_at(read, site, kind, stock):
    """(handlers before, handlers after) of the chain a build put at site, in the order they run, read from the built code: the
    hook at site (kind as in patch_menu.Patch.chain_ptr, chain_bl and chain_entry: 'ptr', 'bl' or 'entry'), the stub it reaches
    (chain_cave) and the original the stub calls, which must be stock: the function, or for 'entry' the first instructions of the
    one at site, run from a copy that goes on after them."""
    word = read(site, 4)
    if kind == 'ptr':
        stub = struct.unpack('<I', word)[0]
        assert stub & 1, f'the pointer at {site:#x} has no Thumb bit'
        stub -= 1
    else:
        stub = branch_target(site, word)
        assert word == (pm.thumb_bw if kind == 'entry' else pm.bl)(site, stub), f'no {"b.w" if kind == "entry" else "bl"} at {site:#x}'
    assert read(stub, 2) == bytes.fromhex('7fb5'), f'the hook at {site:#x} reaches no chain'    # push {r0-r6,lr}
    at, sides, original = stub + 2, ([], []), None
    while read(at, 4) != bytes.fromhex('20462946'):          # mov r0,r4; mov r1,r5: the end
        assert read(at, 4) == bytes.fromhex('9de80f00'), f'{at:#x}: a call without the hook\'s r0-r3'     # ldm sp,{r0-r3}
        at += 4
        call = branch_target(at, read(at, 4))
        if read(at, 4) == pm.bl(at, call):
            sides[original is not None].append(call)
            at += 4
        else:
            assert original is None, f'{at:#x}: a second original'
            original = r12_constant(read, at)
            assert read(at + 8, 6) == bytes.fromhex('e04704460d46'), f'{at + 8:#x}: not blx r12; mov r4,r0; mov r5,r1'
            at += 14
    assert read(at + 4, 4) == bytes.fromhex('04b070bd'), f'{at + 4:#x}: not add sp,#16; pop {{r4-r6,pc}}'
    assert original is not None and original & 1, f'the chain at {site:#x} calls no original'
    if kind == 'entry':
        goes_on(read, original & ~1, site, stock)
    else:
        assert original == stock | 1, f'the chain at {site:#x} calls {original:#x}, not {stock:#x}'
    return tuple(sides)


def goes_on(read, tramp, site, stock):
    """That tramp holds stock, the first instructions of the function at site, and then goes on after them."""
    n = len(stock)
    assert read(tramp, n) == stock, f'the copy of {site:#x} at {tramp:#x} is not the stock start'
    assert read(tramp + n, 4) == pm.thumb_bw(tramp + n, site + n), f'the copy of {site:#x} does not go on at {site + n:#x}'


def calls(read, site):
    """The target of the bl at site."""
    to = branch_target(site, read(site, 4))
    assert read(site, 4) == pm.bl(site, to), f'no bl at {site:#x}'
    return to


def jumps(read, site):
    """The target of the b.w at site."""
    to = branch_target(site, read(site, 4))
    assert read(site, 4) == pm.thumb_bw(site, to), f'no b.w at {site:#x}'
    return to
