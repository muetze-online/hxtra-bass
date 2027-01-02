#!/usr/bin/env python3
"""patch_stereo_links.py - five stock stereo blocks whose knobs miss a side, fixed (in every build: build.py, web/firmware-worker.js,
tools/floor_overlay.py; HX Stomp, HX Stomp XL and Helix Floor).

    patch_stereo_links.py <in .hxf|.l6ia> <out .hxf|.l6ia> [--donor <stock .hxf>]

A model's blob holds a knob map: nodes (inputs, tables, multipliers, writers) and the links between them (docs/research/sharc/
model-blobs.md). In firmware 3.80.0 the maps of five stereo models lack a link one side needs, or name the wrong member; their
mono models are right:
  Transient Shaper   Attack and Sustain reach the left gains only; the right ones are multiplied by nothing, so by 0
  Horizon Drive      Gate Range reaches the right gate only
  3-Band Comp        Lo X Freq sets the right low band's first filter twice, the left one's never (it stays at 1000 Hz)
  ZeroAmp Bass DI    Drive leaves out the Q of one filter
  Prize Drive        Voltage leaves out one control of member 40, and sets member 83 twice, member 42 never
The fix adds the links and corrects the member's path; knobs, preset values and DSP cost stay. A preset with one of these blocks in
stereo can sound slightly different on one side. Each blob must be stock's word for word or fixed already (HX Unbound Floor since
January 2027 fixes two), which stays as it is; the step refuses any other, so it runs before every step that changes a model (patch_comp.py's knobs on the 3-Band Comp).

Found by einkahumor (muetze-online/loxtra issue 8) and this project. The Horizon Drive's and the 3-Band Comp's fixes are those of
HX Unbound Floor (stage_hdrive_fix.py, stage_3band_fix.py, GPL-3.0), the blobs the same word for word.
"""
import argparse
import hashlib
import struct

import kit_patch_amp as kp
import l6ia
import patch_comp

MAGIC_DB = 0x4023245e                       # the model table's first word: Entry 3, on the Helix Floor Entry 4 (the blobs follow it)

# model -> (new links (source node, target node, source port, target port), {writer node: (path it names, path it should name)},
#           {sha256 of the stock blob: sha256 of the fixed one}: the HX Stomp's and XL's, the Helix Floor's (other composite numbers))
FIXES = {
    'HD2_CompressorTransientShaperStereo': (((0, 28, 0, 0), (1, 25, 0, 0)), {},
        {'ca233ef6393cf1312a179ad48abf083d3573cdf900c9c6fddec1a0e871e6d90f':
         'd6d37ee26ea2f55f93ef14443c5abc214ec04ff82429d78e2f14009cf4b93d6d',
         'a6926d0fdd50cf364a3c03982686923bca7000bdf78b53850471cc9de0d93ab9':
         '19283712cd4ae5edcfb257628d055452433c543e0415a9dd5f1f5b12e66a497b'}),
    'HD2_DistHorizonDriveStereo': (((73, 74, 0, 0),), {},
        {'0e273060c439f8afd44ea5810c4cf72f9298e3c71e0cece1633f3f1d26f6bfc2':
         '286bbd75bff5b8f015aca54db3804c953adbddb5a457a53a19932c11ac6c3712',
         'c349607f18fc9f1222840fb60d808492b34a1bdc0ba9e102eb5f2d7edd706c1d':
         '618c5ea475052100e6f05949dad1aec3ab5fd765dd155a9f0a4ba46643058933'}),
    'HD2_Compressor3BandCompStereo': ((), {34: ((31,), (28,))},
        {'7984fd3027acf55a04136df466befe4698fa6736ef3ce6f17612e9f6b951f3f2':
         '7fe3c444bb352dcee8841daa9a47b0f2111b6b453df420c2991d41accbc30f9d',
         '70541fcb5e9e1f4a444cc26f36c0efabe4f907d82c828a02ba1b9d79578441bd':
         '68fb7fa3569dec358a780d79f34675dac3d13c1a858f96ba4107d9b2a01e0ab4'}),
    'HD2_DistZeroAmpBassDIStereo': (((29, 113, 0, 0),), {},
        {'d2262d29ae3f01c245218681e2ad21c6ddc70d53c34f6e07e020db44543334a9':
         '7698ba4b7992cefa9d779d2ee2e3f8b3bc8d6cd81e1669ad401a99e8b0c6b8cf',
         '66e75b31d1cd7d2891b53a402ca36333cfbcc0c37640e83246720c157946e1ff':
         'c779537587b9a3382c002fe86704b3ed2b3c75fd7647e6554878d2b08a7591a8'}),
    'HD2_DistPrizeDriveStereo': (((105, 145, 0, 0),), {n: ((83,), (42,)) for n in range(147, 151)},
        {'3c84c75050aa896243ac347ca1d5964506c3748c49fed3ce30b04bc4236844ff':
         '0586a3892d663290fa0565db216d4ed97c5df5cae1aca12ef8a7d1f722ca1fa4',
         '87356f78519f8a1645c40238fe38847db8786fe20f50a7fcc798faa1faf12b8f':
         'f1e57b0d2b22d389e24c9f15ca0daa71aad8e230cad6a0693d0d041421d89da5'}),
}


def digest(blob):
    return hashlib.sha256(struct.pack(f'<{len(blob)}I', *blob)).hexdigest()


def path_at(b, off):
    return tuple(b[off + 1: off + 1 + b[off]])


def set_paths(blob, paths):
    """The blob with the writers' paths changed: each names another path the blob has already."""
    b, pm = list(blob), blob[6]
    at = {path_at(b, b[b[10] + 4 * k]): b[b[10] + 4 * k] for k in range(b[11])}          # the paths its init records name
    for node, (old, new) in paths.items():
        row = pm + b[pm] + 10 * node
        assert b[row + 2] == node and b[row + 3] == 1, f'node {node} is no writer'
        word = pm + b[row]
        assert path_at(b, b[word]) == old, f'node {node} writes to {path_at(b, b[word])}, not {old}'
        b[word] = at[new]
    return b


def add_links(blob, links):
    """The blob with more links in its knob map, each behind the last one of its source (stock sorts them by source). All behind
    moves: the map's tables, the init records and the relocation and binding lists, by offset."""
    b = list(blob)
    for link in links:
        pm, n = b[6], b[b[6] + 20]
        assert b[0] == 3 and pm < b[10] < b[4] < b[8], 'unexpected blob layout'
        size = pm + b[7]
        assert patch_comp.pmap_sizes(b[pm:size]) == b[pm + 12: pm + 18], "the map's sizes do not follow its tables"
        first = pm + b[pm + 4]
        rows = [tuple(b[first + 4 * k: first + 4 * k + 4]) for k in range(n)]
        assert [r[0] for r in rows] == sorted(r[0] for r in rows), 'the links are not sorted by source'
        assert all((r[1], r[3]) != (link[1], link[3]) for r in rows), f'{link}: the input has a source already'
        at = first + 4 * sum(r[0] <= link[0] for r in rows)
        for k in range(b[9]):
            assert max(b[b[8] + 2 * k: b[8] + 2 * k + 2]) < at, 'a binding points behind the links'

        def moved(off, base=0):
            return off + 4 if off + base >= at else off
        for k in range(b[11]):                                                          # init records: {path, pid, value, kind}
            for w in (0, 2):
                b[b[10] + 4 * k + w] = moved(b[b[10] + 4 * k + w])
        for k in range(b[5]):                                                           # relocations: {type, offset}
            b[b[4] + 2 * k + 1] = moved(b[b[4] + 2 * k + 1])
        for h in (0, 2, 6, 8, 10):                                                      # the map's other tables, relative to it
            b[pm + h] = moved(b[pm + h], pm)
        for h in (2, 4, 8, 10):
            b[h] = moved(b[h])
        b[7] += 4
        b[pm + 15] += 1
        b[pm + 20] += 1
        b[at:at] = link
        assert patch_comp.pmap_sizes(b[pm:pm + b[7]]) == b[pm + 12: pm + 18]
    return b


def fix(name, blob):
    links, paths, sums = FIXES[name]
    was = digest(blob)
    if was in sums.values():
        return blob
    if was not in sums:
        raise SystemExit(f'patch_stereo_links: {name} is not stock 3.80.0')
    new = add_links(set_paths(blob, paths), links)
    assert digest(new) == sums[was], f'{name}: {digest(new)}'
    return new


def entries(l6ia_bytes):
    """(the blobs' entry number, the model table, the blobs' entry)"""
    for i in (3, 4):
        db = kp.get_entry_swapped(l6ia_bytes, i)
        if struct.unpack_from('<I', db)[0] == MAGIC_DB:
            return i + 1, kp.parse_entry3_full(db), kp.get_entry_swapped(l6ia_bytes, i + 1)
    raise SystemExit('patch_stereo_links: no model table in Entry 3 or 4')


def replace(words, k, blob):
    """The blobs' entry (words, changed here) with blob k in its place; what lies behind it moves along. Not at the end: a later
    add-model (kit_patch_amp.add_model_entry4) writes everything behind the directory anew, and of it knows only Blob 0 and the
    added blobs, so a stock blob there would be lost."""
    d, count = words[3], words[2]
    n, at = words[d + 2 * k: d + 2 * k + 2]
    grow = len(blob) - n
    for row in range(d, d + 2 * count, 2):
        if words[row + 1] > at:
            assert words[row + 1] >= at + n, 'blobs overlap'
            words[row + 1] += grow
    words[d + 2 * k] = len(blob)
    words[4] = words[d + 1]
    words[at: at + n] = blob
    if d > at:
        words[3] += grow
    words[5] = len(words)


def patch(l6ia_bytes, log=print):
    i, db, raw = entries(l6ia_bytes)
    words = list(struct.unpack(f'<{len(raw) // 4}I', raw))
    assert words[0] == 0x28267e5e and words[5] == len(words), 'bad header of the blobs\' entry'
    for name, (links, paths, _) in FIXES.items():
        k = kp.find_model(db, name)['blob_index']
        users = [m['name'] for m in db['models'] if m['blob_index'] == k]
        assert users == [name], f'{name}: its blob is used by {users}'
        n, at = words[words[3] + 2 * k: words[3] + 2 * k + 2]
        old = words[at: at + n]
        new = fix(name, old)
        if new == old:
            log(f'[+] {name}: fixed already')
            continue
        replace(words, k, new)
        log(f'[+] {name}: {len(links)} link(s) added, {len(paths)} corrected (blob {k})')
    new = struct.pack(f'<{len(words)}I', *words)
    if i == 4 and len(new) > kp.E4_MAX:                       # the Helix Floor's partitions: partition_guard.py
        raise SystemExit(f'Entry 4 would be {len(new):#x} bytes; its partition holds {kp.E4_MAX:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {i: new})[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', help='.hxf or L6IA')
    ap.add_argument('output')
    ap.add_argument('--donor', help='Stock .hxf of the unit, when input is a raw L6IA and output a .hxf')
    a = ap.parse_args()
    data, is_hxf = kp.load_l6ia_from_any(a.input)
    kp.save_l6ia_to_any(patch(data), a.output, donor_hxf=a.input if is_hxf else a.donor)
    print(f'[+] Wrote {a.output}')


if __name__ == '__main__':
    main()
