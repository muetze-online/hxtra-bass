"""HX Edit snapshots 4-6: an HX Edit copy patched for six snapshots (tools/hxedit_snaps.py) reads, selects, renames, colours and
writes back all six of More Snapshots' snapshots (src/m4/hxedit_snapshots.s). The copy reads the edit buffer with a command of its
own, which lists the six without the flip to snapshots 1-3 a stock read makes, and writes it with another; from such a read until
the next stock read, HX Edit's recall, rename and colour commands take snapshots 0..5 and the notifies name them so. A snapshot
list longer than three, from any source, has its entries 4-6 read into bank B and is cut to the three the stock parser has room
for. Nothing changes for a stock HX Edit. HX Stomp only, and only with More Snapshots."""
import patch_menu as pm
import usb_commands
from features import more_snapshots as ms

FLAG = 'HX_EDIT_SNAPSHOTS'
ORDER = 110                         # after More Snapshots: its module's addresses, and its handlers first on the hooks they share
MENU = False
WEB = False
MODULE = 'src/m4/hxedit_snapshots.s'
CMD_GET, CMD_SET = usb_commands.of('hxedit_snapshots')
# Get edit buffer (0x16, 0x28e1c55c) calls the serializer 0x28deacf4 under D, and that calls the snapshot writer with r2 0, the
# list written in full, which the module's count of the writer's last bytes relies on
SERIALIZE_CALL, SERIALIZE = 0x28e1c5b2, 0x28deacf4
WRITER_CALL, WRITER = 0x28deaf36, 0x28de3c9c
WRITER_FULL = (0x28deaf32, bytes.fromhex('0022 2146'))           # movs r2, #0; mov r1, r4
# The editor's commands with a snapshot index: recall (0x58), rename (0x59) and colour (0x62), at their calls into the manager
RECALL_CALL, RENAME_CALL, RENAME, COLOUR_CALL, COLOUR_SET = 0x28e1bfd2, 0x28e1c040, 0x28de3888, 0x28e1c080, 0x28de2f54
# The notify writers (0x28e15484 gives one by event): the default's read of the current snapshot for its key 0x5c, and the three
# whose data starts with a snapshot index, by their pointers there: a rename (0x44114), a cleared name (0x4411b), a colour (0x44119)
NOTIFY_CUR_CALL = 0x28e142ce
NOTIFY_INDEXED = ((0x28e1566c, 0x28e1436d), (0x28e15684, 0x28e143f9), (0x28e15690, 0x28e145d5))
CALLED = (                          # the firmware functions the module calls that no hook above checks, by their first bytes
    (0x28e165f0, '7b28 0dd8', 'the editor command table setter'),                   # cmp r0, #0x7b; bhi
    (0x28e19204, '0020 7047', 'the no-parameter check'),                            # movs r0, #0; bx lr
    (0x28e1c55c, '2de9 f04f 97b0', 'get edit buffer'),                              # push.w {r4-r11,lr}; sub sp, #0x5c
    (0x28e19208, '30b5 89b0', "set edit buffer's parameter check"),                 # push {r4,r5,lr}; sub sp, #0x24
    (0x28e1c188, 'f0b5 2b4d', "set edit buffer's deferred step"),                   # push {r4-r7,lr}; ldr r5, [pc, #0xac]
)
SYMBOLS = ('snaps_data', 'snaps_shadow', 'snaps_names', 'snaps_value', 'snaps_usb_rename', 'snaps_dsp_lock', 'snaps_dsp_unlock',
           'snaps_match_bank')
DATA = ('snaps_data', 'snaps_shadow', 'snaps_names')


def six_inc(address):
    """six.inc: More Snapshots' data and routines by address (address(symbol)), and the two commands."""
    lines = [f'.equ {s.upper()}, {address(s) | (s not in DATA):#x}' for s in SYMBOLS]
    return '\n'.join(lines + [f'.equ CMD_GET, {CMD_GET:#x}', f'.equ CMD_SET, {CMD_SET:#x}', ''])


def apply(p):
    if getattr(p, 'layout', pm.STOMP_MENU).base == pm.XL_MENU.base:
        raise SystemExit('patch-menu: HX_EDIT_SNAPSHOTS is for the HX Stomp only')
    snaps = p.modules.get(ms.MODULE)
    if snaps is None:
        raise SystemExit('patch-menu: HX_EDIT_SNAPSHOTS needs HX_MORE_SNAPSHOTS')
    for va, stock, what in CALLED:
        p.expect(va, bytes.fromhex(stock), what)
    p.expect(*WRITER_FULL, "the serializer's arguments for the snapshot writer")
    m = p.module(MODULE, inc={'six.inc': six_inc(snaps.__getitem__)})
    p.chain_bl(ms.REGISTER_ALL_CALL, ms.REGISTER_ALL, after=m['six_register'])
    p.own_call(SERIALIZE_CALL, SERIALIZE, "get edit buffer's call of the serializer", m['six_serialize'])
    p.own_call(WRITER_CALL, WRITER, "the serializer's call of the snapshot writer", m['six_write'])
    p.chain_entry(ms.PARSE, ms.PARSE_STOCK, before=m['six_parse'])
    p.own_call(RECALL_CALL, ms.SELECT, "recall snapshot's call of select", m['six_recall'])
    p.own_call(RENAME_CALL, RENAME, "rename snapshot's call of the rename", m['six_rename'])
    p.own_call(COLOUR_CALL, COLOUR_SET, "set snapshot colour's call of the setter", m['six_colour'])
    p.own_call(NOTIFY_CUR_CALL, ms.CUR_GET, "the notify writer's read of the current snapshot", m['six_notify_cur'])
    for literal, writer in NOTIFY_INDEXED:
        p.chain_ptr(literal, writer, before=m['six_notify_index'], after=m['six_notify_indexed'])
