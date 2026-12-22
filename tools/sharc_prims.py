"""sharc_prims.py - which of the SHARC's primitives a stock graph runs, in both tables of the registry.

The registry (Entry 2, DM 0x200000, 8 words a row) is two tables. The SHARC keeps a lookup tree for each, and no id is in both:
  first   HX Stomp rows 0..193, Helix Floor 0..201: named by Blob 0's graphs and the model blobs' node trees
  second  the 88 rows after them: named only by the graph embedded in each model blob
kit_patch_amp.stock_prims_in_use reads what names the first, so to it every row of the second looks free. That is enough for
UNUSED_SHARC_PRIMS, all of the first table; whoever takes a row or its code from anywhere asks in_use() here.
Taking the second table's code for free is how the run 0x18314e..0x183788 in the Floor's Block 2 passed for dead: with it zeroed
or overwritten the unit does not start (Boot Failure, on a unit 2026-12-22). tests/test_sharc_prims_tables.py."""
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sharc'))
import entry4_blob  # noqa: E402
import kit_patch_amp as kp  # noqa: E402

REC = 10                                         # words of a record of the embedded graph


def embedded(blob):
    """The primitive ids of a model blob's embedded graph. blob[6], blob[7]: its offset and length; in it word 0 the offset of
    the records, word 18 their number; in a record word 2 its running number, word 3 the primitive."""
    g = blob[blob[6]: blob[6] + blob[7]]
    ids = set()
    for k in range(g[18]):
        rec = g[g[0] + REC * k: g[0] + REC * k + REC]
        if len(rec) != REC or rec[2] != k:
            raise SystemExit(f"sharc_prims.py: record {k} of a model blob's embedded graph is not one")
        ids.add(rec[3])
    return ids


def in_use(l6ia_bytes, db=None):
    """The ids of both tables that a graph of the image names (db: kit_patch_amp.STOMP_DB, the default, or FLOOR_DB)."""
    db = db or kp.STOMP_DB
    used = set(kp.stock_prims_in_use(l6ia_bytes, db))
    for n in (db.DB, db.DB + 2):
        e = kp.get_entry_swapped(l6ia_bytes, n)
        w = struct.unpack('<%dI' % (len(e) // 4), e)
        for i in range(len(entry4_blob.directory(w))):
            b = entry4_blob.blob(w, i)
            if b and b[0] == 3:
                used |= embedded(b)
    return used
