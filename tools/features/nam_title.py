"""NAM Title: the NAM A2 Lite block's title keeps the block's own symbol and color when its Model knob turns. In every build with
NAM A2 Lite, no setting.

tools/patch_amp.py ir-title --knob makes the title show the capture's name, and draws it again when the Model knob turns by jumping
to the stock code that does this for an IR block (B_REDRAW). That code loads title style 19, the IR's, so from the first turn of the
knob the title had the IR symbol until the page was drawn again. This sends the jump to a stub that asks the stock lookup
(STYLE_OF) for the style of the block's own preset ID, as the page's own drawing does, and goes on after the constant."""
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
CAVE_B_LEN = 0x26                                   # ir-title's code at SITE_B's target, for one preset ID; its last branch is the redraw


def apply(p):
    u = UNITS[p.layout.base]
    site = p.read(u['SITE_B'], 4)
    if site == SITE_B_STOCK:
        return                                      # no NAM A2 Lite in this image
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
