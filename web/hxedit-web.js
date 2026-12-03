// hxedit-web.js - HXtra bass Edit from the setup page, with no Terminal typing: the page reads the few catalog files
// of the user's own HX Edit (dropped on the page), firmware-worker.js patches them for the .hxf just built
// (tools/hxedit_patch.py, the same bytes as the command line's patch), and this file packs a zip:
//
//   Install HXtra bass Edit/
//     Install HXtra bass Edit.command   double-clicked once (macOS asks first: Privacy & Security > Open Anyway)
//     files/Contents/…                  the patched files
//     icon.js                           draws the copy's icon on the Mac (tools/hxedit_icon.js)
//
// The script asks for a folder (suggested /Applications), copies HX Edit to HXtra bass Edit.app there, lays the files into the copy, gives it its icon,
// removes the quarantine flag and signs it ad hoc, as `hxedit_patch.py patch` does; then it opens the copy. It first
// checks that HX Edit is the very one the page read (MD5 of each file), so a copy never mixes two HX Edit versions.
// No Line 6 file is in here or on the site: everything comes from the user's HX Edit, in the browser.
"use strict";

var HXEditWeb = (function () {
  var NAME = "HXtra bass Edit";
  var DIR = "Install " + NAME;
  // What hxedit_patch.py reads and may write, relative to the app (Catalog, brand_app).
  var NEED = ["Contents/Info.plist", "Contents/Resources/Helix.sym", "Contents/Resources/HelixModelDefs.bin",
              "Contents/Resources/HX_ModelCatalog.bin", "Contents/Resources/HX_ModelCatalog.json",
              "Contents/Resources/HelixControls.json", "Contents/Resources/Base.lproj/MainMenu.nib"];

  // ---- reading HX Edit from a drop: the app itself, its Contents folder, or a folder holding the app
  function entryFile(dir, path) {
    return new Promise(function (ok, no) { dir.getFile(path, {}, function (e) { e.file(ok, no); }, no); });
  }
  function entryDir(dir, path) {
    return new Promise(function (ok, no) { dir.getDirectory(path, {}, ok, no); });
  }
  function children(dir) {
    return new Promise(function (ok, no) {
      var r = dir.createReader(), all = [];
      (function more() { r.readEntries(function (es) { if (!es.length) ok(all); else { all = all.concat(es); more(); } }, no); })();
    });
  }
  // The app's root as a directory entry: the entry itself (HX Edit.app), its parent (Contents dropped), or the
  // one .app inside that holds HX Edit's catalog. Rejects with "notApp" otherwise.
  function findApp(entry) {
    if (!entry || !entry.isDirectory) return Promise.reject(new Error("notApp"));
    var test = function (d, pre) { return entryFile(d, pre + "Resources/HelixModelDefs.bin").then(function () { return { dir: d, pre: pre }; }); };
    return test(entry, "Contents/").catch(function () { return test(entry, ""); }).catch(function () {
      return children(entry).then(function (es) {
        var apps = es.filter(function (e) { return e.isDirectory && /\.app$/i.test(e.name); });
        return apps.reduce(function (p, a) { return p.catch(function () { return test(a, "Contents/"); }); },
                           Promise.reject(new Error("notApp")));
      });
    }).catch(function () { throw new Error("notApp"); });
  }
  // { "Contents/…": ArrayBuffer } of NEED from a dropped DataTransferItem's entry.
  function readDrop(entry) {
    return findApp(entry).then(function (app) {
      return Promise.all(NEED.map(function (rel) {
        return entryFile(app.dir, app.pre + rel.replace(/^Contents\//, "")).then(function (f) { return f.arrayBuffer(); })
          .then(function (b) { return [rel, b]; });
      }));
    }).then(function (pairs) {
      var o = {};
      pairs.forEach(function (p) { o[p[0]] = p[1]; });
      return o;
    });
  }
  // The same from an <input webkitdirectory> pick (a FileList with webkitRelativePath).
  function readPick(files) {
    var by = {};
    Array.prototype.forEach.call(files, function (f) {
      var m = /(?:^|\/)(Contents\/.*)$/.exec(f.webkitRelativePath || "");
      if (m && NEED.indexOf(m[1]) >= 0) by[m[1]] = f;
    });
    if (NEED.some(function (n) { return !by[n]; })) return Promise.reject(new Error("notApp"));
    return Promise.all(NEED.map(function (n) { return by[n].arrayBuffer(); })).then(function (bs) {
      var o = {};
      NEED.forEach(function (n, i) { o[n] = bs[i]; });
      return o;
    });
  }

  // ---- the installer
  var ICON_JS = [
    "// Draws HXtra bass Edit's icon: HX Edit's own (from its asset catalog) with a band reading LABEL (tools/hxedit_icon.js).",
    "ObjC.import('AppKit');",
    "function run(argv) {",
    "  const app = argv[0], dir = argv[1], label = argv[2];",
    "  const icon = $.NSBundle.bundleWithPath($(app)).imageForResource($('AppIcon'));",
    "  if (icon.isNil()) throw new Error('no AppIcon in ' + app);",
    "  $.NSFileManager.defaultManager.createDirectoryAtPathWithIntermediateDirectoriesAttributesError($(dir), true, $(), null);",
    "  for (const pt of [16, 32, 128, 256, 512]) {",
    "    for (const scale of [1, 2]) {",
    "      const w = pt * scale, h = w;",
    "      const rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(",
    "        null, w, h, 8, 4, true, false, $.NSDeviceRGBColorSpace, 0, 0);",
    "      const ctx = $.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep);",
    "      $.NSGraphicsContext.saveGraphicsState;",
    "      $.NSGraphicsContext.setCurrentContext(ctx);",
    "      icon.drawInRectFromRectOperationFraction($.NSMakeRect(0, 0, w, h), $.NSZeroRect, $.NSCompositingOperationSourceOver, 1.0);",
    "      const bw = w * 0.80, bh = h * 0.25, bx = (w - bw) / 2, by = h * 0.09;",
    "      $.NSColor.colorWithSRGBRedGreenBlueAlpha(0.91, 0.33, 0.10, 1.0).setFill;",
    "      $.NSBezierPath.bezierPathWithRoundedRectXRadiusYRadius($.NSMakeRect(bx, by, bw, bh), bh * 0.22, bh * 0.22).fill;",
    "      const attrs = $.NSMutableDictionary.dictionary;",
    "      attrs.setObjectForKey($.NSFont.boldSystemFontOfSize(bh * 0.72), $('NSFont'));",
    "      attrs.setObjectForKey($.NSColor.whiteColor, $('NSColor'));",
    "      const s = $(label), sz = s.sizeWithAttributes(attrs);",
    "      s.drawAtPointWithAttributes($.NSMakePoint((w - sz.width) / 2, by + (bh - sz.height) / 2), attrs);",
    "      ctx.flushGraphics;",
    "      $.NSGraphicsContext.restoreGraphicsState;",
    "      const png = rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $.NSDictionary.dictionary);",
    "      const name = dir + '/icon_' + pt + 'x' + pt + (scale == 2 ? '@2x' : '') + '.png';",
    "      if (!png.writeToFileAtomically($(name), true)) throw new Error('cannot write ' + name);",
    "    }",
    "  }",
    "}",
    ""].join("\n");

  // HX Edit's MD5 per file read ({ rel: md5 }), its version and the .hxf's name go into the script.
  function installer(md5, version, image) {
    var safe = function (v) { return String(v).replace(/[^\w.+() -]/g, "_"); };   // into the script's double quotes
    version = safe(version);
    image = safe(image);
    if (NEED.some(function (rel) { return !/^[0-9a-f]{32}$/.test(md5[rel]); })) throw new Error("no MD5 for HX Edit's files");
    var checks = NEED.map(function (rel) { return "  " + md5[rel] + " '" + rel + "'"; }).join(" \\\n");
    return [
      "#!/bin/zsh",
      "# Install HXtra bass Edit - made by the HXtra bass setup page for " + image + " and HX Edit " + version + ".",
      "# Copies HX Edit to HXtra bass Edit.app in a folder you choose (suggested: /Applications), lays in the patched files, draws the icon, removes the",
      "# quarantine flag and signs the copy ad hoc (as tools/hxedit_patch.py patch does), then opens it.",
      "# HX Edit itself stays as it is. Keep the copy to yourself: it is Line 6's program.",
      "setopt pipefail",
      "here=${0:A:h}",
      "name='" + NAME + "'",
      "src=${HXE_SRC:-/Applications/HX Edit.app}",
      "dst=${HXE_DST:-/Applications/$name.app}",
      "fail() { print; print -- \"✗ $1\"; print; [[ -n ${HXE_NOWAIT:-} ]] || read -sk1 '?Press any key to close this window.'; exit 1 }",
      "print \"Installing $name for HX Edit " + version + " and " + image + "\"",
      "same() {",
      "  local app=$1 m f",
      "  set -- \\",
      checks,
      "  while (( $# )); do m=$1 f=$2; shift 2; [[ $(md5 -q \"$app/$f\" 2>/dev/null) == $m ]] || return 1; done",
      "}",
      "if [[ -z ${HXE_SRC:-} ]] && ! same \"$src\"; then",
      "  for a in ${(f)\"$(mdfind \"kMDItemCFBundleIdentifier == 'com.line6.hxedit'\" 2>/dev/null)\"}; do",
      "    [[ $a == *.app && $a != */$name.app && $a != $dst ]] && same \"$a\" && { src=$a; break; }",
      "  done",
      "fi",
      "same \"$src\" || fail \"No HX Edit " + version + " found that matches the one you dropped on the page (looked in /Applications and with Spotlight). If HX Edit was updated since, make the zip again on the page.\"",
      "print \"  HX Edit: $src\"",
      "if [[ -z ${HXE_DST:-} ]]; then                   # ask where the copy goes; suggested: /Applications",
      "  print \"  Where should $name go? Choose a folder in the window that opens.\"",
      "  dir=$(osascript - /Applications \"$name\" 2>/dev/null <<'AS'",
      "on run argv",
      "  activate",
      "  set p to \"Where should \" & item 2 of argv & \" go? Suggested: Applications.\"",
      "  POSIX path of (choose folder with prompt p default location ((POSIX file (item 1 of argv)) as alias))",
      "end run",
      "AS",
      "  ) || fail \"No folder chosen, so nothing was installed. Double-click this file again to choose one.\"",
      "  dir=${dir%/}",
      "  [[ $dir == *.app || $dir == *.app/* ]] && fail \"$dir is inside an app. Choose a normal folder.\"",
      "  [[ -w $dir ]] || fail \"You may not write to $dir. Double-click this file again and choose another folder, e.g. Applications in your home folder.\"",
      "  dst=$dir/$name.app",
      "fi",
      "pgrep -qf \"$dst/Contents/MacOS/\" && fail \"$name is open. Quit it, then double-click this file again.\"",
      "if [[ -e $dst ]]; then",
      "  [[ -f $dst/Contents/Resources/hxtra-knobs.json ]] || fail \"$dst exists and is not a copy made by this installer. Move it away first.\"",
      "  old=$HOME/.Trash/\"$name $(date +%Y-%m-%d\\ %H.%M.%S).app\"",
      "  mv \"$dst\" \"$old\" || fail \"Could not move the old copy to the Trash.\"",
      "  print \"  old copy moved to the Trash\"",
      "fi",
      "mkdir -p \"${dst:h}\" || fail \"Could not make ${dst:h}.\"",
      "ditto \"$src\" \"$dst\" || fail \"Could not copy HX Edit.\"",
      "ditto \"$here/files\" \"$dst\" || fail \"Could not lay the patched files into the copy.\"",
      "tmp=$(mktemp -d) || fail \"No temporary folder.\"",
      "if osascript -l JavaScript \"$here/icon.js\" \"$src\" \"$tmp/icon.iconset\" bass >/dev/null 2>&1 &&",
      "   iconutil -c icns \"$tmp/icon.iconset\" -o \"$dst/Contents/Resources/HXtraBassEdit.icns\" 2>/dev/null; then",
      "  pb=(/usr/libexec/PlistBuddy -c)  # the Info.plist points at it (a patcher older than icon='later' left HX Edit's)",
      "  $pb 'Delete :CFBundleIconName' \"$dst/Contents/Info.plist\" >/dev/null 2>&1",
      "  $pb 'Set :CFBundleIconFile HXtraBassEdit' \"$dst/Contents/Info.plist\" >/dev/null 2>&1 ||",
      "    $pb 'Add :CFBundleIconFile string HXtraBassEdit' \"$dst/Contents/Info.plist\" >/dev/null 2>&1",
      "  print \"  icon drawn\"",
      "else",
      "  /usr/libexec/PlistBuddy -c 'Delete :CFBundleIconFile' \"$dst/Contents/Info.plist\" >/dev/null 2>&1",
      "  icon=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIconName' \"$src/Contents/Info.plist\" 2>/dev/null)",
      "  [[ -n $icon ]] && /usr/libexec/PlistBuddy -c \"Add :CFBundleIconName string $icon\" \"$dst/Contents/Info.plist\" >/dev/null 2>&1",
      "  print \"  no own icon: the copy keeps HX Edit's\"",
      "fi",
      "rm -rf \"$tmp\"",
      "xattr -dr com.apple.quarantine \"$dst\" 2>/dev/null",
      "codesign --force --deep -s - \"$dst\" >/dev/null 2>&1 || fail \"Could not sign the copy (codesign).\"",
      "codesign --verify --deep \"$dst\" >/dev/null 2>&1 || fail \"The signed copy does not verify (codesign --verify).\"",
      "touch \"$dst\"",
      "print \"✓ $name is ready: $dst\"",
      "[[ -n ${HXE_NOOPEN:-} ]] || open \"$dst\"",
      ""].join("\n");
  }

  // ---- a zip (stored, no compression) whose entries carry Unix modes, so the .command stays executable
  var CRC = (function () {
    var t = new Uint32Array(256);
    for (var n = 0; n < 256; n++) {
      var c = n;
      for (var k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      t[n] = c >>> 0;
    }
    return t;
  })();
  function crc32(b) {
    var c = 0xffffffff;
    for (var i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 0xff] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  }
  // entries: [{ name, data: Uint8Array | null (a folder), mode }]
  function zip(entries) {
    var enc = new TextEncoder(), parts = [], central = [], off = 0, now = new Date();
    var time = (now.getHours() << 11) | (now.getMinutes() << 5) | (now.getSeconds() >> 1);   // DOS time and date
    var date = ((now.getFullYear() - 1980) << 9) | ((now.getMonth() + 1) << 5) | now.getDate();
    entries.forEach(function (e) {
      var name = enc.encode(e.name), data = e.data || new Uint8Array(0), crc = crc32(data);
      var h = new DataView(new ArrayBuffer(30));
      h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x0800, true); h.setUint16(8, 0, true);
      h.setUint16(10, time, true); h.setUint16(12, date, true); h.setUint32(14, crc, true);
      h.setUint32(18, data.length, true); h.setUint32(22, data.length, true); h.setUint16(26, name.length, true);
      parts.push(new Uint8Array(h.buffer), name, data);
      var c = new DataView(new ArrayBuffer(46));
      c.setUint32(0, 0x02014b50, true); c.setUint16(4, 0x031e, true); c.setUint16(6, 20, true); c.setUint16(8, 0x0800, true);
      c.setUint16(10, 0, true); c.setUint16(12, time, true); c.setUint16(14, date, true); c.setUint32(16, crc, true);
      c.setUint32(20, data.length, true); c.setUint32(24, data.length, true); c.setUint16(28, name.length, true);
      var mode = (e.data ? 0x8000 : 0x4000) | e.mode;
      c.setUint32(38, ((mode << 16) | (e.data ? 0 : 0x10)) >>> 0, true); c.setUint32(42, off, true);
      central.push(new Uint8Array(c.buffer), name);
      off += 30 + name.length + data.length;
    });
    var size = central.reduce(function (s, p) { return s + p.length; }, 0);
    var end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true); end.setUint16(8, entries.length, true); end.setUint16(10, entries.length, true);
    end.setUint32(12, size, true); end.setUint32(16, off, true);
    return new Blob(parts.concat(central, [new Uint8Array(end.buffer)]), { type: "application/zip" });
  }

  // The zip for firmware-worker.js's hxedit-done message and the .hxf's name.
  function makeZip(done, image) {
    var enc = new TextEncoder(), dirs = {}, entries = [];
    function dir(path) {
      var parts = path.split("/");
      for (var i = 1; i <= parts.length; i++) {
        var d = parts.slice(0, i).join("/") + "/";
        if (!dirs[d]) { dirs[d] = 1; entries.push({ name: d, data: null, mode: 0o755 }); }
      }
    }
    dir(DIR);
    entries.push({ name: DIR + "/" + DIR + ".command", data: enc.encode(installer(done.md5, done.version, image)), mode: 0o755 });
    entries.push({ name: DIR + "/icon.js", data: enc.encode(ICON_JS), mode: 0o644 });
    done.files.forEach(function (f) {
      var name = DIR + "/files/" + f.path;
      dir(name.slice(0, name.lastIndexOf("/")));
      entries.push({ name: name, data: new Uint8Array(f.bytes), mode: 0o644 });
    });
    return zip(entries);
  }

  return { NAME: NAME, DIR: DIR, NEED: NEED, readDrop: readDrop, readPick: readPick, installer: installer,
           makeZip: makeZip, zip: zip, crc32: crc32, ICON_JS: ICON_JS };
})();
if (typeof module !== "undefined") module.exports = HXEditWeb;
