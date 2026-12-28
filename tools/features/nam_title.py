"""NAM Title: the NAM A2 Lite block has the Amp blocks' symbol and color, in its title and on its footswitch, and keeps them when its
Model knob turns. In every build with NAM A2 Lite, no setting.

The firmware takes a block's symbol and color from the category in its model's Entry 3 record. add-fx-model leaves the one of the
effect it copies there, distortion; this writes amp, the category the browser lists the block under.

tools/patch_amp.py ir-title --knob makes the title show the capture's name, and draws it again when the Model knob turns by jumping
to the stock code that does this for an IR block (B_REDRAW). That code loads title style 19, the IR's, so from the first turn of the
knob the title had the IR symbol until the page was drawn again. This sends the jump to a stub that asks the stock lookup
(STYLE_OF) for the style of the block's own preset ID, as the page's own drawing does, and goes on after the constant."""
import struct

import patch_amp as pa
import patch_menu as pm
from features.save_fix import branch_target

XL_PORTED = True

# By the code segment's address. SITE_B: the branch ir-title writes at the end of the knob drawing (stock: ldrb r3,[r5,#12]; cmp r3,#15).
# B_REDRAW: add r1,sp,#60; movs r0,#19; bl <style r0 to r1>; ... <title(r5 = block, r1 = style)>; return. CTX: () -> the engine.
# STYLE_OF(engine, preset ID, &style byte): 25 when it finds none.
UNITS = {
    pm.STOMP_MENU.base: dict(SITE_B=0x28dbf72e, B_REDRAW=0x28dbf7e6, CTX=0x28d92a98, STYLE_OF=0x28e0f174),
    pm.XL_MENU.base: dict(SITE_B=0x28dc281e, B_REDRAW=0x28dc28d6, CTX=0x28d95248, STYLE_OF=0x28e1559c),    # static, not run on an XL
}
SITE_B_STOCK = bytes.fromhex('2b7b0f2b')
REDRAW_STOCK = bytes.fromhex('0fa91320')            # add r1,sp,#60; movs r0,#19
STYLE_OF_STOCK = bytes.fromhex('f0b5144683b006460d46')
MODEL = 'HD2_DistNAMLite'                           # build.py's name for it (NAM_EQ)
CAVE_B_LEN = 0x26                                   # ir-title's code at SITE_B's target, for one preset ID; its last branch is the redraw


def amp_category(e3):
    """The NAM model's category in Entry 3: distortion to amp, one string index."""
    info = pa.parse_entry3_full(bytes(e3.data))
    names = info['strings']
    at = [off for m in info['models'] if m['name'] == MODEL for off, key, *_ in m['meta_recs'] if key == 'category']
    if len(at) != 1:
        raise SystemExit(f'nam_title: {len(at)} categories of {MODEL} in Entry 3, not one')
    string = 7                                      # the record: key, type, value
    e3.expect(at[0], struct.pack('<3I', names.index('category'), string, names.index('distortion')), "the NAM model's category")
    e3.put(at[0] + 8, struct.pack('<I', names.index('amp')), "the NAM model's category")


def apply(p):
    u = UNITS[p.layout.base]
    site = p.read(u['SITE_B'], 4)
    if site == SITE_B_STOCK:
        return                                      # no NAM A2 Lite in this image
    amp_category(p.entry(3))
    p.expect(u['B_REDRAW'], REDRAW_STOCK, 'the title redraw')
    p.expect(u['STYLE_OF'], STYLE_OF_STOCK, 'the style lookup')
    jump = branch_target(u['SITE_B'], site) + CAVE_B_LEN - 4
    p.expect(jump, pm.thumb_bw(jump, u['B_REDRAW']), "ir-title's jump to the redraw")
    a = pm.Asm(p.next())
    a.bl(u['CTX'])
    a.raw(bytes.fromhex('d5f80110'))                # ldr.w r1,[r5,#1]: the block's preset ID
    a.h(0xaa0f)                                     # add r2,sp,#60: the style's place, filled below
    a.bl(u['STYLE_OF'])
    a.raw(bytes.fromhex('9df83c00'))                # ldrb.w r0,[sp,#60]
    a.h(0xa90f)                                     # add r1,sp,#60
    a.bw(u['B_REDRAW'] + 4)
    p.put(jump, pm.thumb_bw(jump, p.add(a.bytes())), 'the redraw jump')
