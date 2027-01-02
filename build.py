#!/usr/bin/env python3
"""Build HXtra, HX Stomp or HX Stomp XL firmware 3.80.0, from your own copy of the stock firmware.

usage: python3 build.py HX_Stomp_v3.80.0_0x103966115.hxf [-o out.hxf] [--no-check] [--work dir]
                        [--splash picture [--splash-fit fill|fit]] [--splash-text "text" [--splash-glyph EMOJI=picture ...]]

The input is Line 6's own HX Stomp or HX Stomp XL firmware file, version 3.80.0
(Line 6 Updater keeps a copy; see README.md). Nothing of it is in this
repository: the build reads it, adds HXtra features and writes a new .hxf
(default build/<unit>_v3.80.0_HXtra.hxf) for Line 6 Updater, with NAM A2 Lite on either unit. Its steps write their files in build/,
or in --work's directory: builds that run at once each need their own (tools/m4cache.py), and a second one in the same directory
stops with an error (on macOS and Linux). The HX_ variables switch the features (tools/features): one that nothing reads stops the
build, and HX_...=0 is off.

NAM A2 Lite runs as up to three blocks at once, each playing its own capture from a User IR slot.
HX_NAM_SLOTS=3, 2, 1 or 0 sets how many (0: no NAM A2 Lite); unset, the most that
leave room in Block 3 for the DSP features that are on (tools/block3.py). The block's title shows the selected IR's name.
Amp > NAM > NAM A2 Lite, ten knobs: Input, Treble, Output, Polarity, Bass,
Mid, Model, Mid Freq, Q, High Cut. See STEPS.

Steps:
  1. tools/sharc/nam_multi.py: the SHARC kernel (none with HX_NAM_SLOTS=0, which skips steps 2 and 3's kernel too), checked in the simulator
     against src/sharc/nam_a2.asm bit for bit, each block on its own capture
     (--no-check skips it, ~2 min)
  2. tools/patch_amp.py, STEPS: the model (each block with its own
     SDRAM block), its menu entry and the IR name in the block title
  3. tools/patch_amp.py patch: the kernel into the SHARC boot stream
     (first: tools/patch_menu.py, the HXtra features of tools/features; --splash, --splash-fit,
     --splash-text and --splash-glyph are the splash feature's HX_SPLASH, HX_SPLASH_FIT, HX_SPLASH_TEXT and HX_SPLASH_GLYPHS;
     then always tools/patch_stereo_links.py: links the stock firmware lacks in seven stereo blocks;
     with HX_CLICK=1, then tools/patch_click.py: the Metronome block; with HX_HOLD_SUSTAIN=1, tools/patch_hold_sustain.py: the Hold
     Sustain block; with HX_MIDI_BLOCK=1, tools/patch_midi.py: the MIDI block;
     with HX_PHONES_BLOCK=1, tools/patch_phones.py: the Phones block and HP Block;
     with HX_TRANSIENT_SHAPER=1, tools/patch_transient_shaper.py: the Transient Shaper in the browser;
     with HX_FX_GATE=1, tools/patch_gate.py: the gate in
     the FX Loop and Return blocks; with HX_GATE_SC=1, tools/patch_sidechain.py: the Noise Gate's Input Sidechain;
     with HX_DIST_XOVER=1, tools/patch_dist.py: Freq, Mode and Mix on the mono distortions, and tools/patch_autogain.py:
       Global Setting Auto-Gain's DSP code;
     with HX_DI_BLEND=1, tools/patch_diblend.py: the DI Blend and DI Delay knobs on the Output block and their DSP code;
     with HX_IO_METER=1 (HX Stomp only), tools/patch_iometer.py: the I/O meters' DSP code;
     with HX_OVERLOAD_GUARD=1 (HX Stomp only), tools/patch_overload.py: Overload Guard's DSP code;
     then tools/e2_compact.py: Entry 2 in fewer words, loading the same memory (room in its partition);
     and always tools/patch_comp.py: the GR meter's compressor knobs;
     last, tools/e4_compact.py: Entry 4 without the dead copies those steps leave, and the space each limited part uses)
  4. tools/l6ia_verify.py: every checksum of the result
  5. tools/hxf.py pack: the .hxf
"""
import argparse
import hashlib
import os
import subprocess
import sys

STOCK_MD5 = {
    "a2cd8f4ae56f49415380270ebc484bf1": "HX_Stomp",       # HX_Stomp_v3.80.0_0x103966115.hxf
    "329e3a26d60d3de1988b6785fa833ee1": "HX_Stomp_XL",   # HX_Stomp_XL_v3.80.0_0x103966115.hxf
}
# The kernel and the patch_amp.py steps (tests/test_web_build.py keeps web/firmware-worker.js's copies
# equal). Each step reads the previous one's output: patch_amp.py CMD IN OUT ARGS...
#
# NAM A2 Lite with ten knobs and a tone stack in Amp > NAM, on Xenomorph Fuzz Mono's preset ID 555 (that
# stock model is removed), the knobs type for type on its own so HX Edit keeps NAM blocks and their
# values, in live order: Input, Treble, Output | Polarity, Bass, Mid | Model, Mid Freq, Q | High Cut.
# Tone stack (the kernel's --mid-sweep): Bass a 150 Hz shelf, Mid a peak at Mid Freq (150..3000 Hz)
# with Q 0.7/1.4/2.8, Treble a 2.5 kHz peak, High Cut a low-pass (10.0 off); +-12 dB, flat at 5.0.
# Presets saved with an earlier NAM build (IDs 147/148, or 461) don't open as NAM in this one.
KERNEL = {"HX_Stomp": ["tools/sharc/nam_multi.py", "--mid-sweep"],
          "HX_Stomp_XL": ["tools/sharc/nam_multi.py", "--mid-sweep"]}
NAM_EQ = [
    ["remove-model", "--preset-id", "555"],
    ["add-fx-model", "--knobs", "eq", "--name", "HD2_DistNAMLite", "--display-name", "NAM A2 Lite",
     "--category", "distortion", "--folder", "NAM", "--preset-id", "555", "--dsp-cost", "2275",
     "--sdram-words", "0x5000", "--dm-words", "0x333", "--pm-words", "0x147"],
    ["move-folder", "--name", "NAM", "--from", "2", "--to", "12"],
    ["ir-title", "--fx-preset-id", "555", "--knob", "6"],
]
# model-int: NAM's Model as a whole number.
STEPS = {"HX_Stomp": NAM_EQ + [["model-int"]], "HX_Stomp_XL": NAM_EQ + [["model-int"]]}
# The largest Entry 3 an HX Stomp is known to load amps from; at 0xf3888 it drops every amp and preamp [verified on unit]
E3_MAX = 0xf10f0
# The HX_ variables read besides the features' own (tools/features): the build's, then the device and HX Edit tools', which may be
# set in the same shell
OTHER_VARS = ("HX_NAM_SLOTS", "HX_CLANG", "HX_M4_CACHE", "HX_MIX_SONE", "HX_MIX_P_SHIFT",
              "HX_STOMP_HXF", "HX_STOMP_XL_HXF", "HX_EDIT_APP", "HX_EDIT_EXE", "HX_MAC_HELPERS", "HX_NO_NOTIFY", "HX_SHOW_NOTIFY",
              "HX_MAX_WRITES", "HX_WRITE_COUNTS", "HX_RAMRUN", "HX_MODULE_MAP", "HX_FLOOR_FEATURES", "HX_FLOOR_SPLASH_TEXT")
OLD_VARS = {"HX_GR": "the GR meter is in every build"}      # no longer read
HERE = os.path.dirname(os.path.abspath(__file__))
LOCK = None                         # the open lock file of the work directory (lock()), while a build runs


def kernel(unit, slots=3):
    """KERNEL[unit] for `slots` NAM slots (1..3)."""
    return KERNEL[unit] + ([] if slots == 3 else ["--slots", str(slots)])


def run(*args):
    print("$ " + " ".join(args[1:] if args[0] == sys.executable else args), flush=True)
    r = subprocess.run(list(args), cwd=HERE, capture_output=True, text=True,
                       pass_fds=(LOCK.fileno(),) if LOCK else ())
    sys.stdout.write(r.stdout)
    sys.stdout.flush()
    sys.stderr.write(r.stderr)          # a step that succeeds may warn, e.g. of a feature it left out
    if r.returncode:
        sys.exit(f"build.py: step failed ({args[1]})")
    return r.stdout


def lock(build):
    """The work directory's lock file, held until it is closed and no step runs any more (each step inherits it): a second build in
    the same directory would mix its files into this one. The system drops the lock with its processes, so a killed build leaves
    none. None without fcntl (Windows): no lock there."""
    try:
        import fcntl
    except ImportError:
        return None
    f = open(os.path.join(build, ".lock"), "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.seek(0)
        pid = f.read().strip()
        f.close()
        sys.exit(f"build.py: another build{f' (process {pid})' if pid else ''} is writing in {build}: "
                 "wait for it, or give this one its own directory with --work")
    f.truncate(0)
    f.write(str(os.getpid()))
    f.flush()
    return f


def check_switches():
    """Check the HX_ variables: a name nothing reads stops the build, "0" turns an on/off feature off (any other text turns it on),
    and what is on is printed."""
    import features
    switches, known = set(), set(OTHER_VARS)
    for feature in features.load():
        inputs = features.inputs(feature)
        known.update(inputs)
        switches.update(f for f in features.flags(feature) if inputs[f] == features.Input(f))
    unknown = sorted(k for k in os.environ if k.startswith("HX_") and k not in known | set(OLD_VARS))
    if unknown:
        sys.exit(f"build.py: no feature or tool reads {', '.join(unknown)}")
    for var, why in OLD_VARS.items():
        if var in os.environ:
            print(f"{var}: {why}, ignored")
    for var in sorted(switches):
        if os.environ.get(var) == "0":
            del os.environ[var]
            print(f"{var}=0: off")
        elif " " in os.environ.get(var, ""):        # zsh: $FLAGS unquoted is one word, so one switch takes the others as its value
            sys.exit(f"build.py: {var}={os.environ[var]!r} is several switches in one")
    print("switches:", " ".join(f"{v}={os.environ[v]}" for v in sorted(switches) if os.environ.get(v)) or "none")


def arguments(argv):
    if not argv:
        sys.exit(__doc__)
    ap = argparse.ArgumentParser(prog="build.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 allow_abbrev=False)
    ap.add_argument("stock", help="the stock HX Stomp or HX Stomp XL 3.80.0 .hxf")
    ap.add_argument("-o", dest="out", help="the .hxf to write (default: build/<unit>_v3.80.0_HXtra.hxf)")
    ap.add_argument("--no-check", action="store_true", help="skip the kernel's check in the simulator")
    ap.add_argument("--work", help="the directory of the steps' files (default: build/)")
    ap.add_argument("--splash", help="the boot picture")
    ap.add_argument("--splash-fit", choices=("fill", "fit"), default="fill")
    ap.add_argument("--splash-text", help="the boot text")
    ap.add_argument("--splash-glyph", action="append", default=[], metavar="EMOJI=picture")
    return ap.parse_args(argv)


def main():
    global LOCK
    args = arguments(sys.argv[1:])
    stock = os.path.abspath(args.stock)
    md5 = hashlib.md5(open(stock, "rb").read()).hexdigest()
    if md5 not in STOCK_MD5:
        sys.exit(f"{stock}: MD5 {md5}, not stock HX Stomp or HX Stomp XL 3.80.0 firmware.")
    unit = STOCK_MD5[md5]
    print(f"stock firmware: {unit.replace('_', ' ')} 3.80.0")
    sys.path.insert(0, os.path.join(HERE, "tools"))
    check_switches()
    if unit != "HX_Stomp" and os.environ.pop("HX_IO_METER", None):
        print("HX_IO_METER: the I/O meters are HX Stomp only, left out")
    if args.splash:
        os.environ.update(HX_SPLASH=os.path.abspath(args.splash), HX_SPLASH_FIT=args.splash_fit)
    if args.splash_text:
        os.environ["HX_SPLASH_TEXT"] = args.splash_text
    glyphs = [g.split("=", 1) for g in args.splash_glyph]
    if any(len(g) != 2 for g in glyphs):
        sys.exit("build.py: --splash-glyph takes EMOJI=picture")
    if glyphs:
        os.environ["HX_SPLASH_GLYPHS"] = ",".join(f"{e}={os.path.abspath(path)}" for e, path in glyphs)
    out = os.path.abspath(args.out) if args.out else os.path.join(HERE, "build", f"{unit}_v3.80.0_HXtra.hxf")
    if os.path.exists(out) and os.path.samefile(out, stock):
        sys.exit("build.py: -o names the stock file")
    build = os.path.abspath(args.work) if args.work else os.path.join(HERE, "build")
    os.makedirs(build, exist_ok=True)
    LOCK = lock(build)
    try:
        if os.path.exists(out):
            os.remove(out)          # a build that fails leaves no earlier one under its name
        steps(unit, stock, out, build, check=not args.no_check)
    finally:
        if LOCK:
            LOCK.close()
            LOCK = None


def steps(unit, stock, out, build, check):
    """The build itself: each step's files in the directory build, the .hxf to out."""
    asm = os.path.join(build, "nam_lite.asm")
    image = os.path.join(build, "nam_lite.l6ia")
    titled = os.path.join(build, "nam_lite_title.l6ia")
    py = sys.executable

    import block3
    slots = block3.slots()
    print(f"NAM slots: {slots}")
    if slots:
        run(py, *kernel(unit, slots), "-o", asm, *(["--check"] if check else []))
    src = stock
    for k, step in enumerate(STEPS[unit] if slots else []):
        dst = os.path.join(build, f"nam_lite_{k}.l6ia")
        run(py, "tools/patch_amp.py", step[0], src, dst, *step[1:])
        if src != stock:
            os.remove(src)
        src = dst
    base = src
    run(py, "tools/patch_menu.py", base, titled, "--cwd", os.getcwd(), "--device", unit)
    if base == stock:
        base = os.path.join(build, "nam_lite_menu.l6ia")
    os.replace(titled, base)
    if slots:
        run(py, "tools/patch_amp.py", "patch", base, image, "--asm", asm)
    else:
        os.replace(base, image)
    run(py, "tools/patch_stereo_links.py", image, titled)                                   # before every step that changes a model
    os.replace(titled, image)
    run(py, "tools/patch_usb_fix.py", image, titled)
    os.replace(titled, image)
    if os.environ.get("HX_CLICK"):
        run(py, "tools/patch_click.py", image, titled, "--device", unit)
        os.replace(titled, image)
    if os.environ.get("HX_HOLD_SUSTAIN"):
        # before the MIDI block's step: it takes the primitive after Hold Sustain's (tools/fx_block.py free_prim)
        run(py, "tools/patch_hold_sustain.py", image, titled)
        os.replace(titled, image)
    if os.environ.get("HX_MIDI_BLOCK"):
        # beside the Metronome, before patch_gate and patch_sidechain move Entry 3's strings and model table back home: an add-model
        # after them copies both to the tail again
        run(py, "tools/patch_midi.py", image, titled)
        os.replace(titled, image)
    if os.environ.get("HX_PHONES_BLOCK"):
        # as the MIDI block's; before patch_usbmon.py, which leaves the phones' writer and the Level gain's control to its wrappers
        run(py, "tools/patch_phones.py", image, titled)
        os.replace(titled, image)
    if os.environ.get("HX_TRANSIENT_SHAPER"):
        # after the steps that add a model to the browser lists: it moves the two Dynamics lists it adds an item to
        run(py, "tools/patch_transient_shaper.py", image, titled)
        os.replace(titled, image)
    if os.environ.get("HX_FX_GATE"):
        run(py, "tools/patch_gate.py", image, titled)
        os.replace(titled, image)
    if os.environ.get("HX_GATE_SC"):
        run(py, "tools/patch_sidechain.py", image, titled)
        os.replace(titled, image)
    if os.environ.get("HX_USB_MONITOR"):
        run(py, "tools/patch_usbmon.py", image, titled)
        os.replace(titled, image)
    if os.environ.get("HX_DIST_XOVER"):
        if unit != "HX_Stomp":
            sys.exit("build.py: HX_DIST_XOVER is not ported to the HX Stomp XL")
        # after every step that adds a model, before patch_comp: its knobs live in the tails those steps rebuild
        run(py, "tools/patch_dist.py", image, titled)
        os.replace(titled, image)
        # after patch_usbmon and patch_phones, before patch_diblend: DI Blend's wrapper of the Level gain's control function is outermost
        run(py, "tools/patch_autogain.py", image, titled)
        os.replace(titled, image)
    if os.environ.get("HX_DI_BLEND"):
        # after patch_phones, patch_sidechain, patch_usbmon and patch_autogain: it wraps what they leave in the registry, 0x80's control
        # function outermost
        run(py, "tools/patch_diblend.py", image, titled)
        os.replace(titled, image)
    if os.environ.get("HX_IO_METER"):
        # after patch_diblend: its wrappers hand on to what DI Blend's leave in the registry
        run(py, "tools/patch_iometer.py", image, titled)
        os.replace(titled, image)
    if os.environ.get("HX_OVERLOAD_GUARD"):
        if unit != "HX_Stomp":
            sys.exit("build.py: HX_OVERLOAD_GUARD is not ported to the HX Stomp XL")
        run(py, "tools/patch_overload.py", image, titled)
        os.replace(titled, image)
    # after every step that writes Entry 2: the steps' blocks in fewer words
    run(py, "tools/e2_compact.py", image, titled)
    os.replace(titled, image)
    # always, after every step that adds a model: each rebuilds the Entry 3 and 4 tails the GR meter's knobs live in
    run(py, "tools/patch_comp.py", image, titled)
    os.replace(titled, image)
    if unit == "HX_Stomp":
        # last of all that touch Entry 4: drops the dead copies the steps before leave (room in its partition), and reports
        # the space Blob 0, Entry 3 and Entry 4 use (tools/space_report.py)
        run(py, "tools/e4_compact.py", image, titled, "--report", hex(E3_MAX))
        os.replace(titled, image)
    verify = [py, "tools/l6ia_verify.py", image]
    if unit == "HX_Stomp":
        verify += ["--e3-max", hex(E3_MAX)]
    report = run(*verify)
    if "ALL OK" not in report:
        sys.exit("build.py: the image failed its check")
    # every entry against its flash partition: an install writes a too large one over the next data (tools/partition_guard.py)
    run(py, "tools/partition_guard.py", image, "--stock", stock)
    # every block's number of values: a preset with more values than the firmware knows loads empty (tools/value_guard.py)
    run(py, "tools/value_guard.py", image, "--stock", stock)
    run(py, "tools/hxf.py", "pack", image, out, "--donor", stock)
    if slots:
        os.remove(base)
    print(f"\nDone: {out}\nInstall it with Line 6 Updater (Choose File); see README.md first.")


if __name__ == "__main__":
    main()
