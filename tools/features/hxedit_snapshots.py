"""HX Edit snapshots 4-6: an HX Edit copy patched for six snapshots (tools/hxedit_snaps.py) reads, selects, renames, colours and
writes back all six of More Snapshots' snapshots (src/m4/hxedit_snapshots.s). The copy reads the edit buffer with a command of its
own, which lists the six without the flip to snapshots 1-3 a stock read makes, and writes it with another; from such a read until
the next stock read, HX Edit's recall, rename and colour commands take snapshots 0..5 and the notifies name them so. A snapshot
list longer than three, from any source, has its entries 4-6 read into bank B and is cut to the three the stock parser has room
for. The copy's librarian reads and writes preset files with commands of its own too: a file read lists six, its entries 4-6
written from bank B as More Snapshots stores it in the file, and a file written with six is stored with a list of three and
entries 4-6 under a preset key of this feature's, which a load reads into bank B. So no file ever lists more than the three stock
firmware has room for. For a stock HX Edit one thing changes: a snapshot selected under More Snapshots' lock (a footswitch, MIDI
CC 69) is announced to the editor as stock announces every select ("the snapshot will change"), so neither HX Edit takes it for
an edit of the preset. HX Stomp only, and only with More Snapshots; the web page builds both in every HX Stomp build."""
import patch_menu as pm
import usb_commands
from features import more_snapshots as ms

FLAG = 'HX_EDIT_SNAPSHOTS'
ORDER = 110                         # after More Snapshots: its module's addresses, and its handlers first on the hooks they share
MENU = False
MODULE = 'src/m4/hxedit_snapshots.s'
CMD_GET, CMD_SET, CMD_FILE_GET, CMD_FILE_PUT, CMD_FILE_PUT_NAMED = usb_commands.of('hxedit_snapshots')
FILE_KEY = 0x66                     # entries 4-6 of a file the copy wrote: bin16 of "HX6E", 1, the bank it opens in and the entries
# The librarian's preset transfers (docs/research/m4/usb-editor.md): read preset (4, 0x28e1af24 through 0x28e1aeb0) asks the opened
# file's length and its sender 0x28e15910 reads the file 0x200 bytes at a time; write preset (5, 0x28e1a8d8) and its twin with a
# name (8, 0x28e19d78) write each request's bytes. Their state is one block, whose address each has in a literal
LENGTH_CALL, FILE_LENGTH = 0x28e1aef6, 0x28daa3ec
READ_CALL, FILE_READ = 0x28e159b2, 0x28daa268
WRITE_CALLS, FILE_WRITE = (0x28e1a9a2, 0x28e19e5c), 0x28daa368
# Write preset with a name names the preset in the preset list (0x28df0204: setlist, place, name) as soon as the place is open,
# before the first of the file's bytes: for the copy's command the name waits until the whole file is there and taken
NAME_CALL, NAME_SET = 0x28e19e3e, 0x28df0204
LIB_STATE = 0x28458018
LIB_STATE_LITERALS = (0x28e1af1c, 0x28e1aa10, 0x28e19ecc)
# Get edit buffer (0x16, 0x28e1c55c) calls the serializer 0x28deacf4 under D, and that calls the snapshot writer with r2 0, the
# list written in full, which the module's count of the writer's last bytes relies on
SERIALIZE_CALL, SERIALIZE = 0x28e1c5b2, 0x28deacf4
WRITER_CALL, WRITER = 0x28deaf36, 0x28de3c9c
WRITER_FULL = (0x28deaf32, bytes.fromhex('0022 2146'))           # movs r2, #0; mov r1, r4
# The editor's commands with a snapshot index: recall (0x58), rename (0x59) and colour (0x62), at their calls into the manager
RECALL_CALL, RENAME_CALL, RENAME, COLOUR_CALL, COLOUR_SET = 0x28e1bfd2, 0x28e1c040, 0x28de3888, 0x28e1c080, 0x28de2f54
# Select's posts without data, through 0x28d99820 (event, data), which drops them while stock's count is up, as it is around a
# select under More Snapshots' D: 0x44113 "the snapshot will change" (the current one again, another one) and 0x44118 on its error
# exit. The fourth post there (0x28de3508, 0x44115) has data and stays held back.
POST, POST_CALLS = 0x28d99820, (0x28de3006, 0x28de3436, 0x28de3284)
# The notify writers (0x28e15484 gives one by event): the default's read of the current snapshot for its key 0x5c, and the three
# whose data starts with a snapshot index, by their pointers there: a rename (0x44114), a cleared name (0x4411b), a colour (0x44119)
NOTIFY_CUR_CALL = 0x28e142ce
NOTIFY_INDEXED = ((0x28e1566c, 0x28e1436d), (0x28e15684, 0x28e143f9), (0x28e15690, 0x28e145d5))
# These three events' only posts, in the rename, the default name and the colour setter, and their writers' reads of the name and the
# colour by the index they wrote, which the getters take without a limit
TOLD_CALLS = (0x28de38b8, 0x28de3914, 0x28de2f70)
NOTIFY_READS = ((0x28e143cc, ms.NAME_GET, 'six_notify_name'), (0x28e14458, ms.NAME_GET, 'six_notify_name'),
                (0x28e14634, ms.COLOUR_GET, 'six_notify_colour'))
CALLED = (                          # the firmware functions the module calls that no hook above checks, by their first bytes
    (0x28e165f0, '7b28 0dd8', 'the editor command table setter'),                   # cmp r0, #0x7b; bhi
    (0x28e19204, '0020 7047', 'the no-parameter check'),                            # movs r0, #0; bx lr
    (0x28e1c55c, '2de9 f04f 97b0', 'get edit buffer'),                              # push.w {r4-r11,lr}; sub sp, #0x5c
    (0x28e19208, '30b5 89b0', "set edit buffer's parameter check"),                 # push {r4,r5,lr}; sub sp, #0x24
    (0x28e1c188, 'f0b5 2b4d', "set edit buffer's deferred step"),                   # push {r4-r7,lr}; ldr r5, [pc, #0xac]
    (0x28d99820, '164b 1b68 0bb1', 'the post of an editor event'),                  # ldr r3, [pc, #0x58]; ldr r3, [r3]; cbz r3
    (0x28e1af24, '38b5 0b7e 0c46', 'read preset'),                                  # push {r3-r5,lr}; ldrb r3, [r1, #0x18]; mov r4, r1
    (0x28e17398, '2de9 f041 88b0', "read preset's parameter check"),                # push.w {r4-r8,lr}; sub sp, #0x20
    (0x28e1a8d8, '2de9 f043 4c4c', "write preset's deferred step"),                 # push.w {r4-r9,lr}; ldr r4, [pc, #0x130]
    (0x28e17578, '0846 fff7 afb9', "write preset's parameter check"),               # mov r0, r1; b.w
    (0x28e19d78, '2de9 f047 534c', "write preset with a name's deferred step"),     # push.w {r4-r10,lr}; ldr r4, [pc, #0x14c]
    (0x28e177bc, '0846 fff7 8db8', "write preset with a name's parameter check"),   # mov r0, r1; b.w
)
SYMBOLS = ('snaps_data', 'snaps_shadow', 'snaps_names', 'snaps_value', 'snaps_usb_rename', 'snaps_dsp_lock', 'snaps_dsp_unlock',
           'snaps_match_bank')
DATA = ('snaps_data', 'snaps_shadow', 'snaps_names')


def six_inc(address):
    """six.inc: More Snapshots' data and routines by address (address(symbol)), the commands and the preset key."""
    lines = [f'.equ {s.upper()}, {address(s) | (s not in DATA):#x}' for s in SYMBOLS]
    ours = {'CMD_GET': CMD_GET, 'CMD_SET': CMD_SET, 'CMD_FILE_GET': CMD_FILE_GET, 'CMD_FILE_PUT': CMD_FILE_PUT,
            'CMD_FILE_PUT_NAMED': CMD_FILE_PUT_NAMED, 'FILE_KEY': FILE_KEY}
    return '\n'.join(lines + [f'.equ {name}, {value:#x}' for name, value in ours.items()] + [''])


def apply(p):
    if getattr(p, 'layout', pm.STOMP_MENU).base == pm.XL_MENU.base:
        raise SystemExit('patch-menu: HX_EDIT_SNAPSHOTS is for the HX Stomp only')
    snaps = p.modules.get(ms.MODULE)
    if snaps is None:
        raise SystemExit('patch-menu: HX_EDIT_SNAPSHOTS needs HX_MORE_SNAPSHOTS')
    for va, stock, what in CALLED:
        p.expect(va, bytes.fromhex(stock), what)
    p.expect(*WRITER_FULL, "the serializer's arguments for the snapshot writer")
    for literal in LIB_STATE_LITERALS:
        p.expect(literal, LIB_STATE.to_bytes(4, 'little'), "the librarian's transfer state")
    m = p.module(MODULE, inc={'six.inc': six_inc(snaps.__getitem__)})
    p.chain_bl(ms.REGISTER_ALL_CALL, ms.REGISTER_ALL, after=m['six_register'])
    p.own_call(SERIALIZE_CALL, SERIALIZE, "get edit buffer's call of the serializer", m['six_serialize'])
    p.own_call(WRITER_CALL, WRITER, "the serializer's call of the snapshot writer", m['six_write'])
    p.chain_entry(ms.PARSE, ms.PARSE_STOCK, before=m['six_parse'])
    p.own_call(RECALL_CALL, ms.SELECT, "recall snapshot's call of select", m['six_recall'])
    for site in POST_CALLS:
        p.own_call(site, POST, "select's post without data", m['six_post'])
    p.own_call(RENAME_CALL, RENAME, "rename snapshot's call of the rename", m['six_rename'])
    p.own_call(COLOUR_CALL, COLOUR_SET, "set snapshot colour's call of the setter", m['six_colour'])
    p.own_call(NOTIFY_CUR_CALL, ms.CUR_GET, "the notify writer's read of the current snapshot", m['six_notify_cur'])
    for literal, writer in NOTIFY_INDEXED:
        p.chain_ptr(literal, writer, before=m['six_notify_index'], after=m['six_notify_indexed'])
    for site in TOLD_CALLS:
        p.own_call(site, POST, f"the post of a snapshot's new name or colour at {site:#x}", m['six_told'])
    for site, stock, handler in NOTIFY_READS:
        p.own_call(site, stock, f"a notify writer's read of a snapshot's name or colour at {site:#x}", m[handler])
    p.own_call(LENGTH_CALL, FILE_LENGTH, "read preset's call for the file's length", m['sf_length'])
    p.own_call(READ_CALL, FILE_READ, "the file sender's read", m['sf_read'])
    for site in WRITE_CALLS:
        p.own_call(site, FILE_WRITE, "write preset's write", m['sf_write'])
    p.own_call(NAME_CALL, NAME_SET, "write preset with a name's call that names the preset", m['sf_name'])
    p.preset_key(FILE_KEY, m['sf_key_write'], m['sf_key_found'])
