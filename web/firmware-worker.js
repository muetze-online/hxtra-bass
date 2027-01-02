// firmware-worker.js - build.py in the browser: the stock .hxf in, the LoXtra
// .hxf out, with NAM A2 Lite and the LoXtra features the selected device
// supports. Pyodide runs the repository's own Python tools, the same
// commands build.py runs (without --check, the simulator run, which takes
// minutes here). The features' M4 code comes from the release's m4cache.json
// (m4cache-xl.json for the XL; tools/m4cache.py), next to the page, since there
// is no clang here. The result's MD5 is then compared with the pinned build:
// tests/test_firmware.py's with no features, the release's with them; where the
// release pins only the image the .hxf holds (its "payload_md5"), the image's MD5
// is compared. A match means the bytes are the very ones that build makes on a desktop.
// Where the .hxf misses its pin, a pinned image decides: another zlib (zlib-ng) packs the same image differently.
//
// Messages in:  { stock: ArrayBuffer, device: "HX_Stomp" | "HX_Stomp_XL", features: ["HX_BPM", ...], slots: 3 | 2 | 1 | 0 (NAM A2 Lite's blocks; 0: none) }
// It also lays out the RAM run of the result (tools/hxf_ram.py plan), for
// ramrun.js: the regions to send and the eMMC checks.
//
// Messages out: { type: "progress", step, of, text } | { type: "log", text }
//               { type: "done", unit, file, bytes: ArrayBuffer, md5, pinned (true, false, or null: no pinned build),
//                 ram: { regions: [{ addr, label, bytes: ArrayBuffer }], checks } | { error } }
//               { type: "error", text }
//
// LoXtra Edit (web/hxedit-web.js): tools/hxedit_patch.py on HX Edit's catalog files, for the .hxf just built.
// Message in:  { hxedit: { files: { "Contents/…" (Windows: "res/…", "HX Edit.exe"): ArrayBuffer } }, stock: ArrayBuffer,
//               image: ArrayBuffer, name, keep: bool }
// Messages out: progress and log as above, then
//               { type: "hxedit-done", files: [{ path, bytes: ArrayBuffer }], md5: { path: MD5 of HX Edit's file },
//                 version, report, problems: [text] } | { type: "error", text }
"use strict";

var PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/";

// tests/test_web_build.py keeps these equal to build.py's STOCK_MD5 and
// tests/test_firmware.py's BUILT_MD5.
var STOCK_MD5 = {
  "a2cd8f4ae56f49415380270ebc484bf1": "HX_Stomp",
  "329e3a26d60d3de1988b6785fa833ee1": "HX_Stomp_XL",
};
var BUILT_MD5 = {
  "HX_Stomp": "535184555b5ca04ec4e7cb652a55e4c4",
};

// build.py's KERNEL, STEPS and E3_MAX (tests/test_web_build.py keeps them equal): the kernel
// command and the patch_amp.py steps, each "patch_amp.py CMD IN OUT ARGS..." on the previous output.
// build.py's kernel(unit, slots) adds "--slots" to the kernel's command for fewer than 3 NAM slots.
var E3_MAX = 0xf10f0;
var KERNEL = {"HX_Stomp": ["tools/sharc/nam_multi.py", "--mid-sweep"],
              "HX_Stomp_XL": ["tools/sharc/nam_multi.py", "--mid-sweep"]};
var STEPS = {
  "HX_Stomp": [
    ["remove-model", "--preset-id", "555"],
    ["add-fx-model", "--knobs", "eq", "--name", "HD2_DistNAMLite", "--display-name", "NAM A2 Lite", "--category", "distortion", "--folder", "NAM", "--preset-id", "555", "--dsp-cost", "2275", "--sdram-words", "0x5000", "--dm-words", "0x333", "--pm-words", "0x147"],
    ["move-folder", "--name", "NAM", "--from", "2", "--to", "12"],
    ["ir-title", "--fx-preset-id", "555", "--knob", "6"],
    ["model-int"],
  ],
  "HX_Stomp_XL": [
    ["remove-model", "--preset-id", "555"],
    ["add-fx-model", "--knobs", "eq", "--name", "HD2_DistNAMLite", "--display-name", "NAM A2 Lite", "--category", "distortion", "--folder", "NAM", "--preset-id", "555", "--dsp-cost", "2275", "--sdram-words", "0x5000", "--dm-words", "0x333", "--pm-words", "0x147"],
    ["move-folder", "--name", "NAM", "--from", "2", "--to", "12"],
    ["ir-title", "--fx-preset-id", "555", "--knob", "6"],
    ["model-int"],
  ],
};

// What build.py needs, relative to the repository root.
var SOURCES = [
  "build.py",
  "tools/fx_block.py",
  "tools/hxf.py",
  "tools/l6ia.py",
  "tools/hxf_ram.py",
  "tools/l6ia_verify.py",
  "tools/partition_guard.py",
  "tools/value_guard.py",
  "tools/patch_amp.py",
  "tools/block3.py",
  "tools/effects.py",
  "tools/patch_menu.py",
  "tools/menu_order.py",
  "tools/patch_click.py",
  "tools/patch_hold_sustain.py",
  "tools/patch_midi.py",
  "tools/patch_phones.py",
  "tools/patch_gate.py",
  "tools/patch_sidechain.py",
  "tools/patch_usbmon.py",
  "tools/patch_autogain.py",
  "tools/patch_diblend.py",
  "tools/patch_iometer.py",
  "tools/patch_overload.py",
  "tools/patch_comp.py",
  "tools/patch_dist.py",
  "tools/patch_transient_shaper.py",
  "tools/patch_stereo_links.py",
  "tools/patch_usb_fix.py",
  "tools/patch_teemah.py",
  "tools/e2_compact.py",
  "tools/e4_compact.py",
  "tools/space_report.py",
  "tools/m4asm.py",
  "tools/image_store.py",
  "tools/patch_splash.py",
  "tools/splash_emoji.py",
  "tools/splash_loxtra.png",
  "tools/setting_ids.py",
  "tools/usb_commands.py",
  "tools/numbox.py",
  "tools/features/__init__.py",
  "tools/features/blocks_off.py",
  "tools/features/capture_order.py",
  "tools/features/di_blend.py",
  "tools/features/bpm.py",
  "tools/features/breathing_line.py",
  "tools/features/dist_xover.py",
  "tools/features/cc_snap_lit.py",
  "tools/features/draw_wait.py",
  "tools/features/dsp_meter.py",
  "tools/features/edit_keep.py",
  "tools/features/exp_display.py",
  "tools/features/footswitch_view.py",
  "tools/features/fs_xl_ids.py",
  "tools/features/fx_gate.py",
  "tools/features/gate_sidechain.py",
  "tools/features/gr.py",
  "tools/features/hang_guard.py",
  "tools/features/hold_sustain.py",
  "tools/features/hxedit_snapshots.py",
  "tools/features/io_meter.py",
  "tools/features/label_color.py",
  "tools/features/long_press.py",
  "tools/features/looper.py",
  "tools/features/metronome.py",
  "tools/features/midi_block.py",
  "tools/features/more_blocks.py",
  "tools/features/more_snapshots.py",
  "tools/features/nam_title.py",
  "tools/features/overload_guard.py",
  "tools/features/phones_block.py",
  "tools/features/preset_color.py",
  "tools/features/real_names.py",
  "tools/features/save_fix.py",
  "tools/features/screen_mirror.py",
  "tools/features/save_fix.py",
  "tools/features/splash.py",
  "tools/features/tap_color.py",
  "tools/features/tap_command.py",
  "tools/features/transient_shaper.py",
  "tools/features/tuner.py",
  "tools/features/usb_input.py",
  "tools/features/usb_monitor.py",
  "tools/features/inst_level.py",
  "tools/features/volume_off.py",
  "tools/hxedit_patch.py",
  "tools/hxedit_rows.py",
  "tools/hxedit_globals.py",
  "tools/hxedit_irnames.py",
  "tools/hxedit_snaps.py",
  "tools/hxedit_settings.py",
  "tools/m4run.py",
  "tools/kit_patch_amp.py",
  "tools/sharc/entry4_blob.py",
  "tools/sharc/pmap.py",
  "tools/sharc/nam_lite.py",
  "tools/sharc/nam_multi.py",
  "tools/sharc/nam_multi_kernel.asm",
  "tools/sharc/nam_pack.py",
  "tools/sharc/recips_table.json",
  "tools/sharc/sasm.py",
  "tools/sharc/ssim.py", "tools/sharc/ssim_blocks.py",
  "tools/sharc/visa_dis.py",
  "tools/ramboot/ramboot-hook.bin",
  "src/m4/blocks_off.s",
  "src/m4/di_blend.s",
  "src/m4/bpm.s",
  "src/m4/breathing_line.s",
  "src/m4/capture_order.s",
  "src/m4/cc_snap_lit.s",
  "src/m4/di_blend.s",
  "src/m4/dist_xover.s",
  "src/m4/draw_wait.s",
  "src/m4/dsp_meter.s",
  "src/m4/edit_keep.s",
  "src/m4/exp_display.s",
  "src/m4/footswitch_view.s",
  "src/m4/gr.s",
  "src/m4/hang_guard.s",
  "src/m4/hold_blink.inc",
  "src/m4/hold_time.inc",
  "src/m4/hxedit_snapshots.s",
  "src/m4/io_meter.s",
  "src/m4/label_color.s",
  "src/m4/long_press.s",
  "src/m4/looper.s",
  "src/m4/long_press_xl.s",
  "src/m4/metronome.s",
  "src/m4/midi_block.s",
  "src/m4/more_blocks.s",
  "src/m4/more_snapshots.s",
  "src/m4/more_snapshots_xl.s",
  "src/m4/numbox.s",
  "src/m4/overload_guard.s",
  "src/m4/page_mode_xl.s",
  "src/m4/phones_block.s",
  "src/m4/preset_color.s",
  "src/m4/preset_color_hxedit.s",
  "src/m4/preset_color_xl.s",
  "src/m4/preset_keys.s",
  "src/m4/save_fix.s",
  "src/m4/screen_mirror.s",
  "src/m4/strip.s",
  "src/m4/tap_color.s",
  "src/m4/tap_command.s",
  "src/m4/tuner.s",
  "src/m4/usb_input.s",
  "src/m4/trim_guard.inc",
  "src/m4/usb_monitor.s",
  "src/m4/virtual_settings.s",
  "src/m4/inst_level.s",
  "src/m4/inst_names.s",
  "src/m4/inst_names_usb.inc",
  "src/m4/volume_off.s",
  "src/sharc/di_blend.asm",
  "src/sharc/metronome.asm",
  "src/sharc/hold_sustain.asm",
  "src/sharc/midi_block.asm",
  "src/sharc/phones_block.asm",
  "src/sharc/phones_send.asm",
  "src/sharc/fx_gate.asm",
  "src/sharc/gate_sidechain.asm",
  "src/sharc/usb_monitor.asm",
  "src/sharc/main_send.asm",
  "src/sharc/dist_xover.asm",
  "src/sharc/di_blend.asm",
  "src/sharc/io_meter.asm",
  "src/sharc/overload_guard.asm",
];
// The release's M4 code for the features (tools/m4cache.py); a page from a checkout has none, and offers no features.
var CACHE = { HX_Stomp: "m4cache.json", HX_Stomp_XL: "m4cache-xl.json" };

// The window Global Settings of a Mac copy of HX Edit (tools/hxedit_settings.py), compiled by .github/workflows/pages.yml; a page from a
// checkout has none, and its copies are made without the window.
var LIBRARY = "libhxtrasettings.dylib";

// One command of build.py: run a script as __main__ with argv, its folder on sys.path as `python script.py` has it.
var DRIVER = [
  "import contextlib, io, os, runpy, sys",
  "os.chdir('/repo')",
  "def run(argv):",
  "    out = io.StringIO()",
  "    sys.argv = list(argv)",
  "    here = os.path.dirname(os.path.abspath(argv[0]))",
  "    if here not in sys.path:",
  "        sys.path.insert(0, here)",
  "    try:",
  "        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):",
  "            runpy.run_path(argv[0], run_name='__main__')",
  "    except SystemExit as e:",
  "        if e.code not in (None, 0):",
  "            raise RuntimeError(out.getvalue() + str(e.code))",
  "    return out.getvalue()",
].join("\n");

var py = null,
  caches = {};

function post(msg, transfer) { self.postMessage(msg, transfer || []); }
function progress(step, of, text) { post({ type: "progress", step: step, of: of, text: text }); }

async function boot() {
  if (py) return py;
  importScripts(PYODIDE + "pyodide.js");
  var p = await loadPyodide({ indexURL: PYODIDE });
  await p.loadPackage("numpy");
  var root = new URL("../", self.location.href).href;
  var files = await Promise.all(SOURCES.map(async function (path) {
    var r = await fetch(root + path, { cache: "no-cache" });
    if (!r.ok) throw new Error("Could not load " + path + " (" + r.status + ").");
    return [path, new Uint8Array(await r.arrayBuffer())];
  }));
  await Promise.all(
    Object.keys(CACHE).map(async function (unit) {
      try {
        var r = await fetch(root + CACHE[unit], { cache: "no-cache" });
        if (r.ok) {
          var c = await r.json();
          if (c.unit === unit || (unit === "HX_Stomp" && !c.unit))
            caches[unit] = c;
        }
      } catch (e) {
        /* optional cache */
      }
    }),
  );
  [
    "/repo",
    "/repo/tools",
    "/repo/tools/features",
    "/repo/tools/sharc",
    "/repo/tools/ramboot",
    "/repo/src",
    "/repo/src/m4",
    "/repo/src/sharc",
    "/repo/build",
  ].forEach(function (d) {
    try { p.FS.mkdir(d); } catch (e) {
      /* exists */
    }
  });
  files.forEach(function (f) { p.FS.writeFile("/repo/" + f[0], f[1]); });
  Object.keys(caches).forEach(function (unit) {
    p.FS.writeFile("/repo/" + CACHE[unit], JSON.stringify(caches[unit]));
  });
  p.runPython(DRIVER);
  py = p;
  return p;
}

// The features' switches and the NAM slot count, as build.py's environment would have them; the M4 code from the cache.
function setFeatures(p, flags, slots, cacheFile) {
  p.globals.set("flags", p.toPy(flags));
  p.runPython(
    [
    "for k in [k for k in os.environ if k.startswith('HX_')]: del os.environ[k]",
    "os.environ.update({f: '1' for f in flags})",
    "os.environ['HX_NAM_SLOTS'] = '" + slots + "'",
      "if flags: os.environ['HX_M4_CACHE'] = '/repo/" + cacheFile + "'",
    ].join("\n"),
  );
}

async function build(stock, flags, slots, requestedUnit) {
  var of = 6;
  progress(1, of, "Loading the build tools (about 15 MB, once)…");
  var p = await boot();

  progress(2, of, "Checking your firmware file…");
  p.FS.writeFile("/repo/build/stock.hxf", new Uint8Array(stock));
  stock = null;
  var md5 = p.runPython("import hashlib; hashlib.md5(open('/repo/build/stock.hxf','rb').read()).hexdigest()");
  var unit = STOCK_MD5[md5];
  if (!unit) {
    throw new Error(
      "This is not the stock 3.80.0 firmware for HX Stomp or HX Stomp XL (MD5 " +
        md5 +
        ").",
    );
  }
  if (requestedUnit && requestedUnit !== unit)
    throw new Error("This is not the stock firmware for the selected device.");
  var cache = caches[unit] || null;
  if (unit === "HX_Stomp_XL" && !cache)
    throw new Error("This release has no XL feature cache yet.");
  post({ type: "log", text: "stock firmware: " + unit.replace(/_/g, " ") + " 3.80.0 (MD5 " + md5 + ")\n" });
  flags = flags || [];
  slots = cache ? (slots === undefined ? 3 : slots) : 3;
  if (flags.length && !cache)
    throw new Error(
      "This page has no feature code (" +
        CACHE[unit] +
        "): build without features.",
    );
  var dsp = (cache && cache.dsp) || { features: [], slots: [3], room: {}, cost: {} };
  flags.forEach(function (f) {
    if (cache.features.indexOf(f) < 0 && (cache.options || []).indexOf(f) < 0 && dsp.features.indexOf(f) < 0) {
      throw new Error("This release has no feature " + f + ".");
    }
  });
  if (unit === "HX_Stomp_XL" && cache.features.some(function (f) { return flags.indexOf(f) < 0; }))
    throw new Error("This release requires every default XL feature.");
  if (dsp.slots.indexOf(slots) < 0) throw new Error("This release has no build with " + slots + " NAM slots.");
  // what boxes ticked together take less than their costs add up to (tools/m4cache.py "less")
  function less(k) {
    return (dsp.less || []).filter(function (l) { return l.boxes.every(function (b) { return flags.indexOf(b) >= 0; }); })
      .reduce(function (n, l) { return n + l[k]; }, 0);
  }
  var need = flags.reduce(function (n, f) { return n + (dsp.cost[f] || 0); }, 0) - less("cost");
  if (cache && need > dsp.room[slots]) {
    throw new Error("The DSP features take " + need + " words; " + slots + " NAM slots leave " + dsp.room[slots] + ".");
  }
  var needE2 = flags.reduce(function (n, f) { return n + ((dsp.e2_cost || {})[f] || 0); }, 0) - less("e2_cost");
  if (cache && dsp.e2_room && needE2 > dsp.e2_room[slots]) {
    throw new Error("The DSP features take " + needE2 + " bytes of Entry 2; " + slots + " NAM slots leave " + dsp.e2_room[slots] + ".");
  }
  flags = flags.reduce(function (a, f) { return a.concat([f], (dsp.with || {})[f] || []); }, []);   // a box's riders (WEB_WITH)
  setFeatures(p, flags, slots, CACHE[unit]);
  post({ type: "log", text: "features: " + (flags.join(" ") || "none") + "\nNAM slots: " + slots + "\n" });

  var run = p.globals.get("run");
  function step(n, text, argv) {
    progress(n, of, text);
    post({ type: "log", text: "$ " + argv.join(" ") + "\n" });
    var out = run(p.toPy(argv));
    post({ type: "log", text: out });
    return out;
  }
  try {
    if (slots) {
      step(3, "Building the NAM kernel…", KERNEL[unit].concat(slots === 3 ? [] : ["--slots", String(slots)], ["-o", "build/nam_lite.asm"]));
    }
    var base = "build/stock.hxf";
    (slots ? STEPS[unit] : []).forEach(function (s, k) {
      var out = "build/nam_lite_" + k + ".l6ia";
      step(4, "Adding NAM A2 Lite…", ["tools/patch_amp.py", s[0], base, out].concat(s.slice(1)));
      if (base !== "build/stock.hxf") p.FS.unlink("/repo/" + base);
      base = out;
    });
    step(
      4,
      unit === "HX_Stomp_XL" ? "Patching XL features…" : "Adding NAM A2 Lite…",
      [
        "tools/patch_menu.py",
        base,
        "build/nam_lite_menu.l6ia",
        "--device",
        unit,
      ],
    );
    if (base !== "build/stock.hxf") p.FS.unlink("/repo/" + base);
    base = "build/nam_lite_menu.l6ia";
    if (slots) {
      step(5, "Adding the kernel to the DSP program…",
           ["tools/patch_amp.py", "patch", base, "build/nam_lite.l6ia", "--asm", "build/nam_lite.asm"]);
      p.FS.unlink("/repo/" + base);
    } else {
      p.FS.rename("/repo/" + base, "/repo/build/nam_lite.l6ia");
    }
    step(5, "Adding the kernel to the DSP program…",
         ["tools/patch_stereo_links.py", "build/nam_lite.l6ia", "build/nam_lite_links.l6ia"]);
    p.FS.rename("/repo/build/nam_lite_links.l6ia", "/repo/build/nam_lite.l6ia");
    step(5, "Adding the kernel to the DSP program…",
         ["tools/patch_usb_fix.py", "build/nam_lite.l6ia", "build/nam_lite_usb.l6ia"]);
    p.FS.rename("/repo/build/nam_lite_usb.l6ia", "/repo/build/nam_lite.l6ia");
    if (flags.indexOf("HX_CLICK") >= 0) {
      step(5, "Adding the kernel to the DSP program…",
           ["tools/patch_click.py", "build/nam_lite.l6ia", "build/nam_lite_click.l6ia", "--device", unit]);
      p.FS.rename("/repo/build/nam_lite_click.l6ia", "/repo/build/nam_lite.l6ia");
    }
    if (flags.indexOf("HX_HOLD_SUSTAIN") >= 0) {
      step(5, "Adding the kernel to the DSP program…",
           ["tools/patch_hold_sustain.py", "build/nam_lite.l6ia", "build/nam_lite_hold.l6ia"]);
      p.FS.rename("/repo/build/nam_lite_hold.l6ia", "/repo/build/nam_lite.l6ia");
    }
    if (flags.indexOf("HX_MIDI_BLOCK") >= 0) {   // beside the Metronome, before the gate's and sidechain's Entry 3 moves, as in build.py
      step(5, "Adding the kernel to the DSP program…",
           ["tools/patch_midi.py", "build/nam_lite.l6ia", "build/nam_lite_midi.l6ia"]);
      p.FS.rename("/repo/build/nam_lite_midi.l6ia", "/repo/build/nam_lite.l6ia");
    }
    if (flags.indexOf("HX_PHONES_BLOCK") >= 0) {     // as the MIDI block's; before USB monitoring's, which leaves it two wrappers
      step(5, "Adding the kernel to the DSP program…",
           ["tools/patch_phones.py", "build/nam_lite.l6ia", "build/nam_lite_phones.l6ia"]);
      p.FS.rename("/repo/build/nam_lite_phones.l6ia", "/repo/build/nam_lite.l6ia");
    }
    if (flags.indexOf("HX_TRANSIENT_SHAPER") >= 0) {  // as in build.py: after the steps that add a model to the browser lists
      step(5, "Adding the Transient Shaper to the browser…",
           ["tools/patch_transient_shaper.py", "build/nam_lite.l6ia", "build/nam_lite_tshaper.l6ia"]);
      p.FS.rename("/repo/build/nam_lite_tshaper.l6ia", "/repo/build/nam_lite.l6ia");
    }
    if (flags.indexOf("HX_FX_GATE") >= 0) {
      step(5, "Adding the kernel to the DSP program…",
           ["tools/patch_gate.py", "build/nam_lite.l6ia", "build/nam_lite_gate.l6ia"]);
      p.FS.rename("/repo/build/nam_lite_gate.l6ia", "/repo/build/nam_lite.l6ia");
    }
    if (flags.indexOf("HX_GATE_SC") >= 0) {
      step(5, "Adding the kernel to the DSP program…",
           ["tools/patch_sidechain.py", "build/nam_lite.l6ia", "build/nam_lite_sc.l6ia"]);
      p.FS.rename("/repo/build/nam_lite_sc.l6ia", "/repo/build/nam_lite.l6ia");
    }
    if (flags.indexOf("HX_USB_MONITOR") >= 0) {
      step(5, "Adding the kernel to the DSP program…",
           ["tools/patch_usbmon.py", "build/nam_lite.l6ia", "build/nam_lite_usbmon.l6ia"]);
      p.FS.rename("/repo/build/nam_lite_usbmon.l6ia", "/repo/build/nam_lite.l6ia");
    }
    if (flags.indexOf("HX_DIST_XOVER") >= 0) {      // as in build.py: after every step that adds a model, before patch_comp
      step(5, "Adding the Distortion Mix knobs…",
           ["tools/patch_dist.py", "build/nam_lite.l6ia", "build/nam_lite_dist.l6ia"]);
      p.FS.rename("/repo/build/nam_lite_dist.l6ia", "/repo/build/nam_lite.l6ia");
      step(5, "Adding the Auto-Gain setting's DSP code…",
           ["tools/patch_autogain.py", "build/nam_lite.l6ia", "build/nam_lite_ag.l6ia"]);
      p.FS.rename("/repo/build/nam_lite_ag.l6ia", "/repo/build/nam_lite.l6ia");
    }
    if (flags.indexOf("HX_DI_BLEND") >= 0) {        // as in build.py: after the steps whose wrappers it chains to
      step(5, "Adding the kernel to the DSP program…",
           ["tools/patch_diblend.py", "build/nam_lite.l6ia", "build/nam_lite_diblend.l6ia"]);
      p.FS.rename("/repo/build/nam_lite_diblend.l6ia", "/repo/build/nam_lite.l6ia");
    }
    if (flags.indexOf("HX_IO_METER") >= 0) {        // as in build.py: after DI Blend, whose wrappers it chains to
      step(5, "Adding the kernel to the DSP program…",
           ["tools/patch_iometer.py", "build/nam_lite.l6ia", "build/nam_lite_iometer.l6ia"]);
      p.FS.rename("/repo/build/nam_lite_iometer.l6ia", "/repo/build/nam_lite.l6ia");
    }
    if (flags.indexOf("HX_OVERLOAD_GUARD") >= 0) {
      step(5, "Adding the overload guard to the DSP program…",
           ["tools/patch_overload.py", "build/nam_lite.l6ia", "build/nam_lite_overload.l6ia"]);
      p.FS.rename("/repo/build/nam_lite_overload.l6ia", "/repo/build/nam_lite.l6ia");
    }
    // as in build.py: after every step that writes Entry 2
    step(5, "Packing the DSP program…", ["tools/e2_compact.py", "build/nam_lite.l6ia", "build/nam_lite_e2.l6ia"]);
    p.FS.rename("/repo/build/nam_lite_e2.l6ia", "/repo/build/nam_lite.l6ia");
    // always, as in build.py: after every step that adds a model (each rebuilds the tails the GR meter's knobs live in)
    step(5, "Adding the GR meter's knobs to the compressors…",
         ["tools/patch_comp.py", "build/nam_lite.l6ia", "build/nam_lite_comp.l6ia"]);
    p.FS.rename("/repo/build/nam_lite_comp.l6ia", "/repo/build/nam_lite.l6ia");
    if (unit === "HX_Stomp") {
      // as in build.py: last of all that touch Entry 4, whose dead copies take room in its partition; the log gets the
      // space Blob 0, Entry 3 and Entry 4 use. The HX Stomp only: the XL's pins come from builds without it
      step(5, "Packing the model library…", ["tools/e4_compact.py", "build/nam_lite.l6ia", "build/nam_lite_e4.l6ia",
                                             "--report", "0x" + E3_MAX.toString(16)]);
      p.FS.rename("/repo/build/nam_lite_e4.l6ia", "/repo/build/nam_lite.l6ia");
    }
    var verify = ["tools/l6ia_verify.py", "build/nam_lite.l6ia"];
    if (unit === "HX_Stomp")
      verify.push("--e3-max", "0x" + E3_MAX.toString(16));
    var report = step(
      6,
      "Checking every checksum and packing the file…",
      verify,
    );
    if (report.indexOf("ALL OK") < 0) throw new Error("The built image failed its check.");
    // as in build.py: every entry against its flash partition
    step(6, "Checking every entry against its partition…",
         ["tools/partition_guard.py", "build/nam_lite.l6ia", "--stock", "build/stock.hxf"]);
    step(6, "Checking every block's number of values…",
         ["tools/value_guard.py", "build/nam_lite.l6ia", "--stock", "build/stock.hxf"]);
    var file = unit === "HX_Stomp_XL" ? "loxtra-xl.hxf" : "loxtra.hxf";
    step(6, "Checking every checksum and packing the file…",
         ["tools/hxf.py", "pack", "build/nam_lite.l6ia", "build/" + file, "--donor", "build/stock.hxf"]);
    var ram = ramPlan(p, step, file);
  } finally {
    run.destroy();
  }
  var bytes = p.FS.readFile("/repo/build/" + file);
  var outMd5 = p.runPython("import hashlib; hashlib.md5(open('/repo/build/" + file + "','rb').read()).hexdigest()");
  var imageMd5 = p.runPython("import hashlib; hashlib.md5(open('/repo/build/nam_lite.l6ia','rb').read()).hexdigest()");
  ["stock.hxf", "nam_lite.l6ia", file].forEach(function (f) {
    try { p.FS.unlink("/repo/build/" + f); } catch (e) {
      /* gone */
    }
  });
  var buf = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
  var pin = pinFor(cache, unit, flags.concat(["HX_NAM_SLOTS=" + slots]).sort().join("+"), outMd5, imageMd5);
  if (pin.hxf)
    post({ type: "log", text: ".hxf MD5 " + outMd5 + ", not the pinned " + pin.hxf +
                              (pin.pinned ? " (the same image, packed by another zlib)\n" : "\n") });
  if (pin.by === "image")
    post({ type: "log",
           text: "image MD5 " + imageMd5 + (pin.pinned ? " (the release's pin)\n" : ", not the release's " + pin.want + "\n") });
  else if (pin.pinned === false)
    post({ type: "log", text: ".hxf MD5 " + outMd5 + ", not the pinned " + pin.want + "\n" });
  var name =
    "LoXtra" +
    (unit === "HX_Stomp_XL" ? "_XL" : "") +
    (cache && cache.release ? "_" + cache.release : "") +
    ".hxf";
  post({ type: "done", unit: unit, file: name, bytes: buf, md5: outMd5, pinned: pin.pinned, ram: ram },
       [buf].concat(ram.regions ? ram.regions.map(function (r) { return r.bytes; }) : []));
}

// A release pins every build's image (tools/m4cache.py --payload) but only a sample's whole .hxf.
// An .hxf pin that misses falls back to the image's pin, with the missed one as "hxf".
function pinFor(cache, unit, key, outMd5, imageMd5) {
  var want = cache ? (cache.md5[unit] || {})[key] : BUILT_MD5[unit];
  var image = (cache && cache.payload_md5 && cache.payload_md5[unit]) || {};
  if (want && (outMd5 === want || !image[key])) return { pinned: outMd5 === want, by: "hxf", want: want };
  if (image[key]) return { pinned: imageMd5 === image[key], by: "image", want: image[key], hxf: want };
  return { pinned: null };
}

// The RAM run of the built file: what tools/hxf_ram.py run would send. A failure here leaves the
// build as it is; the page then offers no RAM run.
function ramPlan(p, step, file) {
  var dir = "/repo/build/ram";
  try {
    step(6, "Checking every checksum and packing the file…",
         ["tools/hxf_ram.py", "plan", "build/" + file, "--stock", "build/stock.hxf", "--out", "build/ram"]);
    var meta = JSON.parse(new TextDecoder().decode(p.FS.readFile(dir + "/plan.json")));
    var regions = meta.regions.map(function (r) {
      var b = p.FS.readFile(dir + "/" + r.file);
      return { addr: r.addr, label: r.label, bytes: b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) };
    });
    return { regions: regions, checks: meta.checks };
  } catch (e) {
    post({ type: "log", text: "RAM run not available: " + (e && e.message ? e.message : e) + "\n" });
    return { error: String(e && e.message ? e.message : e) };
  } finally {
    try {
      p.FS.readdir(dir).forEach(function (f) { if (f !== "." && f !== "..") p.FS.unlink(dir + "/" + f); });
      p.FS.rmdir(dir);
    } catch (e) { /* not made */ }
  }
}

// The patch of HX Edit's catalog files and program for the image (hxedit_patch.patch_app on a copy that holds only those,
// unsigned, the icon left to the installer), then its offline check. Only the files that changed go back.
var HXEDIT = [
  "import hashlib, inspect, io, json, os, plistlib, sys",
  "sys.path[:0] = ['/repo/tools', '/repo/tools/sharc']",
  "import hxedit_patch as H",
  "def hxedit(app, image, stock, shared):",
  "    files = {}",
  "    for d, _, fs in os.walk(app):",
  "        for f in fs:",
  "            files[os.path.relpath(os.path.join(d, f), app)] = open(os.path.join(d, f), 'rb').read()",
  "    out = io.StringIO()",
  "    kw = {'icon': 'later'} if 'icon' in inspect.signature(H.patch_app).parameters else {}",
  "    plan = H.patch_app(app, image, stock, sign=False, log=lambda t: out.write(t + '\\n'), shared=shared, **kw)",
  "    H.report(plan, log=lambda t: out.write(t + '\\n'))",
  "    bad = H.check(app, image, stock)",
  "    changed = []",
  "    for d, _, fs in os.walk(app):",
  "        for f in fs:",
  "            r = os.path.relpath(os.path.join(d, f), app)",
  "            b = open(os.path.join(d, f), 'rb').read()",
  "            if files.get(r) != b:",
  "                changed.append(r)",
  "    if 'Contents/Info.plist' in files:",
  "        version, layout = plistlib.loads(files['Contents/Info.plist']).get('CFBundleShortVersionString', ''), 'mac'",
  "    else:",
  "        version, layout = pe_version(files.get('HX Edit.exe', b'')), 'win'",
  "    return json.dumps({'changed': sorted(changed), 'report': out.getvalue(), 'problems': bad,",
  "                       'version': version, 'layout': layout, 'name': H.copy_name(image),",
  "                       'md5': {r: hashlib.md5(b).hexdigest() for r, b in files.items()}})",
  "def pe_version(b):",
  "    # ProductVersion of HX Edit.exe's version resource: its UTF-16 key, padding, the value up to its NUL",
  "    k = 'ProductVersion'.encode('utf-16-le') + b'\\0\\0'",
  "    i = b.find(k)",
  "    if i < 0:",
  "        return ''",
  "    i += len(k)",
  "    while b[i:i + 2] == b'\\0\\0':",
  "        i += 2",
  "    j = i",
  "    while j + 1 < len(b) and b[j:j + 2] != b'\\0\\0':",
  "        j += 2",
  "    return b[i:j].decode('utf-16-le', 'replace').strip()",
].join("\n");

async function loadLibrary(p) {
  var r = await fetch(new URL("../" + LIBRARY, self.location.href).href, { cache: "no-cache" });
  if (r.ok) p.FS.writeFile("/repo/" + LIBRARY, new Uint8Array(await r.arrayBuffer()));
  else if (r.status !== 404) throw new Error("Could not load " + LIBRARY + " (" + r.status + ").");
}

async function hxedit(m) {
  var of = 3;
  progress(1, of, "Loading the build tools (about 15 MB, once)…");
  var p = await boot();
  await p.loadPackage("msgpack");
  if (!m.hxedit.files["HX Edit.exe"]) await loadLibrary(p);
  p.runPython(HXEDIT);
  progress(2, of, "Patching HX Edit's catalog…");
  var app = m.hxedit.files["HX Edit.exe"] ? "/hxe/HX Edit" : "/hxe/HX Edit.app";   // Windows: HX Edit's folder
  try { p.FS.mkdir("/hxe"); } catch (e) { /* exists */ }
  p.FS.writeFile("/repo/build/stock.hxf", new Uint8Array(m.stock));
  var image = "/repo/build/" + (m.name && m.name !== "stock.hxf" ? m.name.replace(/[\/\\]/g, "_") : "loxtra.hxf");
  p.FS.writeFile(image, new Uint8Array(m.image));
  Object.keys(m.hxedit.files).forEach(function (rel) {
    var parts = (app + "/" + rel).split("/"), d = "";
    for (var i = 1; i < parts.length - 1; i++) {
      d += "/" + parts[i];
      try { p.FS.mkdir(d); } catch (e) { /* exists */ }
    }
    p.FS.writeFile(app + "/" + rel, new Uint8Array(m.hxedit.files[rel]));
  });
  var res = JSON.parse(p.globals.get("hxedit")(app, image, "/repo/build/stock.hxf",
                                               m.keep ? "keep" : "model"));
  post({ type: "log", text: res.report });
  progress(3, of, "Checking the patched catalog against your firmware…");
  var files = res.changed.map(function (rel) {
    var b = p.FS.readFile(app + "/" + rel);
    return { path: rel, bytes: b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) };
  });
  post({ type: "hxedit-done", files: files, md5: res.md5, version: res.version, layout: res.layout, name: res.name, report: res.report,
         problems: res.problems }, files.map(function (f) { return f.bytes; }));
}

self.onmessage = function (e) {
  if (e.data.hxedit) {
    hxedit(e.data).catch(function (err) {
      post({ type: "error", text: err && err.message ? err.message : String(err) });
    });
    return;
  }
  build(e.data.stock, e.data.features, e.data.slots, e.data.device).catch(function (err) {
    post({ type: "error", text: err && err.message ? err.message : String(err) });
  });
};
