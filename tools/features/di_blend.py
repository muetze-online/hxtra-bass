"""DI Blend: a knob on path A's Output block that plays the unprocessed input under the processed sound, as a second DI, its level
in dB (Off by default), saved with the preset. It follows Output Level and goes to the Main bus (Main L/R, the phones, USB
1/2). tools/patch_diblend.py adds the knob (Entry 3 and Entry 0: slot 4 of the Output model) and the DSP code
(src/sharc/di_blend.asm: the input taken at USB out's dry channel, added to the Main bus). src/m4/di_blend.s owns the function
that sends one parameter of a node to the DSP: for path A's Output node it notes Level and the knob and sends the DI level
inside USB Input Trim (130000 + 100 * dB), which the DSP's control wrapper of the Level gains takes out again. The knob's send
still goes to the stock function, which fails it (-3, cause open: the node counts 4 values); the UI keeps a turned value only
after that failure. A preset's load applies only 2 values of path A's Output (0x28e0cc80), so db_load, at the end of its value
loops, takes the knob from the entry into the node and sends it (src/m4/di_blend.s). HX_DI_BLEND for build.py; its DSP code
takes Block 3 room (tools/block3.py). Not on the web page yet (WEB False): it becomes a checkbox in the DSP features (WEB
'dsp') with its texts in every language at its release."""
import patch_menu as pm

FLAG = 'HX_DI_BLEND'
WEB = False                         # 'dsp' at its release, with the page's checkbox and texts

SET_PARAM = 0x28dfbc48              # (ctx, node, r2, index, [sp] flag, [sp + 4] &{u8 type, u32 value}): one value of a node to the DSP
SET_PARAM_STOCK = bytes.fromhex('2de9 f047')        # push.w {r4-r10, lr}
LOAD_END = 0x28e0d0bc               # in 0x28e0cc80 (a block's preset entry applied): where its value loops end
LOAD_END_STOCK = bytes.fromhex('ddf8 0cb0')         # ldr.w r11, [sp, #0xc]; then mov r3, r0; b 0x28e0cec0


def apply(p):
    hook = p.own_entry(SET_PARAM, SET_PARAM_STOCK, 'the send of one parameter of a node to the DSP')
    load = p.own_entry(LOAD_END, LOAD_END_STOCK, 'the end of the value loops of a preset entry applied to a block')
    m = p.module('src/m4/di_blend.s')
    a = pm.Asm(p.next())
    a.movw_movt(12, hook.stock | 1)
    a.bw(m['db_set'])
    hook.to(p.add(a.bytes()))
    a = pm.Asm(p.next())
    a.bl(m['db_load'])                  # lr is free there: the function saved its own
    a.bw(load.stock)
    load.to(p.add(a.bytes()))
