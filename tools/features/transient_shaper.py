"""Transient Shaper: the stock firmware's hidden Dynamics block (preset IDs 586 mono and 587 stereo) in the browser, Dynamics >
Mono and Dynamics > Stereo, and in HX Edit (tools/hxedit_patch.py drops the catalog's "hidden" for a model the image lists).
Its knobs are the stock ones: Attack and Sustain -30..+30 dB, Gain +-12 dB, Sensitivity, Mix, Level. Stock firmware drops a
preset with the block, since its preset load takes a block's kind only from the browser lists: so does stock after this build.
Entry 0 data only (tools/patch_transient_shaper.py, a build.py step after the steps that add models); for build.py
HX_TRANSIENT_SHAPER, on every web page build."""
FLAG = 'HX_TRANSIENT_SHAPER'
XL_PORTED = True
