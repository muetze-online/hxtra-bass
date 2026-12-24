"""floor_block.py - a new effect block on the Helix Floor made of stock primitives only, for tools/patch_floor_phones.py and
tools/patch_floor_midi.py: no DSP code of ours, so nothing in Block 3, and it fits beside NAM on the Unbound base. The HX Stomp's
fx_block.py gives each block a kernel in Block 3 instead.

The model is a stereo effect: a copy of a stock stereo modulation's Entry 0 and Entry 4 records with our name and knobs, in a
browser folder of its own, and a model blob (Entry 5) on a composite the caller names. A stereo block passes a stereo path
unchanged and a mono one too (both channels alike), which a mono block does not.
Checked 2026-12-23: tests/test_floor_phones.py, tests/test_floor_midi.py (built images, the firmware's own tables in the
emulator); not yet on a unit."""
import struct

import entry4_blob
import kit_patch_amp as kit
import l6ia
import patch_comp
import patch_dist

CLONE = 'HD2_Tremolo60sBiasTremStereo'  # a stock stereo modulation: a plain effect, no trails, one browser item
SRC_CATEGORY = 5                        # Modulation, the source's
DB = kit.FLOOR_DB


def host_blob(comp, params, writers):
    """A model blob on composite comp: one input node per parameter and, for each (k, member, pid) of writers, a node writing
    params[k] as the control pid of the composite's member. A parameter may have several writers or none (the M4 reads it).
    kit_patch_amp.nam_host_blob has the layout; with one writer of member 1 per parameter this is the same blob."""
    n, w = len(params), len(writers)
    a_off = 0x18
    data_off = a_off + 10 * (n + w)
    c_off = data_off + 3 * w
    d_off = c_off + 4 * w
    e_off = d_off + 4 * n
    end = e_off + 4 * n
    paths = [0] + sorted({m + 1 for _, m, _ in writers})        # the root, then member m as path m + 1
    at = {p: 12 + 2 * k for k, p in enumerate(paths)}
    pm = [a_off, 0, c_off, 0, c_off, 0, d_off, 0, e_off, 0, end, 0]
    pm += [2 * n + 3 * w, n + w, 3 * n, w + 2 * n, n, n]
    pm += [n + w, 0, w, n, n, 0]
    for k, p in enumerate(params):
        pm += [data_off, 0, k, p['op'], 1, 2, 0, 0, 1, 0]
    for j in range(w):
        pm += [data_off + 3 * j, 0, n + j, 1, 0, 3, 3, 3, 0, 0]
    for _, m, pid in writers:
        pm += [at[m + 1], pid, 1]
    for k, j in sorted((k, j) for j, (k, _, _) in enumerate(writers)):
        pm += [k, n + j, 0, 0]
    for k, p in sorted(enumerate(params), key=lambda kp: kp[1]['slot']):
        pm += [k, k, p['slot'], 0]
    for k in range(n):
        pm += [k, k, k, 0]
    assert len(pm) == end

    v0 = 12 + 2 * len(paths)
    tree = v0 + 2 * (n + w)
    pmo = tree + 4
    pin = pmo + len(pm)
    ini = pin + 4 * (n + w)
    sub = ini + 2 * (w + n + w)
    b = [3, 2, tree, 1, ini, w + n + w, pmo, len(pm), sub, 0, pin, n + w]
    for p in paths:
        b += [1, p]
    for p in params + [params[k] for k, _, _ in writers]:
        b += [1, p['default_word']]
    b += [0, comp, 0, 0]
    b += pm
    for k, p in enumerate(params):
        b += [at[0], p['slot'], v0 + 2 * k, 1]
    for j, (_, m, pid) in enumerate(writers):
        b += [at[m + 1], pid, v0 + 2 * (n + j), 2]
    for j in range(w):
        b += [1, pmo + data_off + 3 * j]
    for k in range(n + w):
        b += [1, pin + 4 * k]
    assert len(b) == sub
    return b


def blob0(e5):
    """Blob 0 of an Entry 5, as a list of words."""
    return list(entry4_blob.blob(struct.unpack('<%dI' % (len(e5) // 4), e5), 0))


def add_blob(e5, words, b0=None):
    """(Entry 5 with one more model blob, its index), written without gaps as patch_dist.e4_write does; b0: a new Blob 0."""
    w = struct.unpack('<%dI' % (len(e5) // 4), e5)
    assert w[0] == 0x28267e5e and w[1] == 4 and w[5] == len(w)
    blobs = [list(w[o:o + ln]) for ln, o in (w[w[3] + 2 * k:w[3] + 2 * k + 2] for k in range(w[2]))]
    if b0 is not None:
        blobs[0] = list(b0)
    blobs.append(list(words))
    out = [0x28267e5e, 4, len(blobs), 6, 0, 0] + [0] * (2 * len(blobs))
    for k, b in enumerate(blobs):
        out[6 + 2 * k:8 + 2 * k] = [len(b), len(out)]
        out.extend(b)
    out[4], out[5] = out[7], len(out)
    return struct.pack('<%dI' % len(out), *out), len(blobs) - 1


def add_model(e4, src, name, display, blob, params):
    """(Entry 4 with the model, its ID), its string section at home, as the Metronome's step leaves it. Behind another added model
    kit.add_model_entry3 writes the model table once more at the end: the old one (48 KB) is cut out."""
    _, _, _, str_off, _, _, table, n = struct.unpack_from('<8I', e4, 0)
    e4, model_id, _ = kit.add_model_entry3(e4, src, name, display, blob, params, drop_meta=kit.FX_MODEL_META_DROP, db=DB)
    e4 = patch_comp.e3_add_strings(e4, (), home=True)[0]
    if str_off == patch_comp.STR_HOME and table >= patch_comp.STOCK_E3_END:
        end = table + 56 * n
        h = list(struct.unpack_from('<10I', e4, 0))
        assert h[6] >= end, 'the model table did not move'
        out = bytearray(e4[:table] + e4[end:])
        h[6] -= end - table
        patch_comp.move_offsets(out, h, lambda v: v - (end - table) if v >= end else v)
        h[2] = len(out)
        struct.pack_into('<10I', out, 0, *h)
        e4 = bytes(out)
    return e4, model_id


def add_block(l6ia_bytes, name, display, folder, preset_id, cost, params, writers, comp, b0=None, log=print):
    """The image with the model: Entries 0, 4, 5, and with a new Blob 0 (b0) Entry 2, its buffer enlarged. folder: (browser category,
    folder name). Returns (image, info)."""
    e0, e4, e5 = (kit.get_entry_swapped(l6ia_bytes, k) for k in (0, DB.META, DB.DB))
    info = kit.parse_entry3_full(e4)
    if any(m['name'] == name for m in info['models']):
        raise SystemExit(f'{name} is already in this image')
    src = kit.find_model(info, CLONE)
    kit.fx_source_check(e0, src, SRC_CATEGORY, 2)
    new = {}
    if b0 is not None:
        e = l6ia.parse(l6ia_bytes)[2]
        e2, _ = patch_dist.floor_expand_blob0(l6ia_bytes[e['payload_off']:e['payload_off'] + e['payload_len']])
        new[2] = l6ia.swap32(e2)
    new[DB.DB], blob = add_blob(e5, host_blob(comp, params, writers), b0)
    new[DB.META], model_id = add_model(e4, src, name, display, blob, params)
    m = kit.parse_entry3_full(new[DB.META])['models'][model_id]
    assert [(p['name'], p['slot'], p['type']) for p in m['params']] == [(p['name'], p['slot'], p['type']) for p in params]
    assert not kit.pmap_slots_without_param(new[DB.DB], blob, m['params'])
    e0, pid, dsp_cost, _ = kit.add_model_entry0(e0, src['words'][2], m['words'][2], display, preset_id=preset_id, dsp_cost=cost,
                                                n_params=len(params), folder=folder, fx=True, src_category=SRC_CATEGORY)
    assert pid == preset_id, (pid, preset_id)
    new[0] = bytes(e0)
    log(f'[+] Helix Floor: {name} ({display}) = model {model_id}, blob {blob} on composite {comp:#x}, preset ID {pid}, DSP cost {dsp_cost}')
    return l6ia.rebuild_archive(l6ia_bytes, new)[0], {'model_id': model_id, 'blob': blob, 'composite': comp}


def setting_max(e4, app, name, was, top):
    """Entry 4 with the maximum of a stock app's integer parameter (a Global Setting's value) raised from was to top."""
    p = next(p for p in kit.find_model(kit.parse_entry3_full(e4), app)['params'] if p['name'] == name)
    ty, _, lo, hi = struct.unpack_from('<4I', e4, p['off'] + 12)
    if (ty, lo, hi) != (2, 1, was):
        raise SystemExit(f'floor_block.py: {app} {name} is not the stock one: type {ty}, {lo}..{hi}')
    e4 = bytearray(e4)
    struct.pack_into('<I', e4, p['off'] + 24, top)
    return bytes(e4)
