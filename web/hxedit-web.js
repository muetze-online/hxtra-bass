// hxedit-web.js - LoXtra Edit from the setup page, with no Terminal typing: the page reads the few catalog files
// of the user's own HX Edit (dropped on the page), firmware-worker.js patches them for the .hxf just built
// (tools/hxedit_patch.py, the same bytes as the command line's patch), and this file packs a zip:
//
//   Install LoXtra Edit Stomp/          the copy's name says its unit (hxedit_patch.copy_name), so each unit's copy is its own
//     Install LoXtra Edit Stomp.command double-clicked once (macOS asks first: Privacy & Security > Open Anyway)
//     files/Contents/…                  the patched files, with HX Edit's program (Contents/MacOS/HX Edit) for a build whose
//                                       More Blocks takes both block rows or whose instruments have names, and for
//                                       the window Global Settings, with its library beside it (tools/hxedit_settings.py)
//     icon.js                           draws the copy's icon on the Mac (tools/hxedit_icon.js)
//
// The script asks for a folder (suggested /Applications), copies HX Edit to LoXtra Edit Stomp.app there, lays the files into the copy, gives it its icon,
// removes the quarantine flag and signs it ad hoc, as `hxedit_patch.py patch` does; then it opens the copy. It first
// checks that HX Edit is the very one the page read (MD5 of each file), so a copy never mixes two HX Edit versions.
//
// On Windows HX Edit is a folder (HX Edit.exe next to res\, which holds the same catalog files), and the zip holds
//     Install LoXtra Edit Stomp.cmd     double-clicked once after extracting the zip; runs install.ps1
//     install.ps1                       the installer: copy to %LOCALAPPDATA%\Programs\LoXtra Edit Stomp, files, icon, shortcuts
//     icon.ps1                          draws the icon with Windows' own System.Drawing (tools/hxedit_icon.ps1)
//     files\res\…                       the patched files
// The copy is told apart by its icon and Start-menu entry; its HX Edit.exe changes only for a build whose More Blocks
// takes both block rows (hxedit_rows.py, then among the patched files).
// No Line 6 file is in here or on the site: everything comes from the user's HX Edit, in the browser.
"use strict";

var HXEditWeb = (function () {
  var NAME = "LoXtra Edit";              // before the unit
  // The name of the copy from the worker's message (hxedit_patch.copy_name); it goes into the scripts' quotes and paths.
  function copyName(done) {
    if (!/^LoXtra Edit( [A-Za-z0-9]+)+$/.test(done.name)) throw new Error("no name for the copy");
    return done.name;
  }
  function dirName(done) { return "Install " + copyName(done); }
  // What hxedit_patch.py reads and may write, relative to the app (Catalog, brand_app); on Windows relative to the
  // HX Edit folder, with HX Edit.exe for its version and so the installer finds the very same HX Edit.
  var PROGRAM = "Contents/MacOS/HX Edit";
  var NEED = ["Contents/Info.plist", PROGRAM, "Contents/Resources/Helix.sym", "Contents/Resources/HelixModelDefs.bin",
              "Contents/Resources/HX_ModelCatalog.bin", "Contents/Resources/HX_ModelCatalog.json",
              "Contents/Resources/HelixControls.json", "Contents/Resources/Base.lproj/MainMenu.nib"];
  var EXE = "HX Edit.exe";
  var NEED_WIN = [EXE, "res/Helix.sym", "res/HelixModelDefs.bin", "res/HX_ModelCatalog.bin", "res/HX_ModelCatalog.json",
                  "res/HelixControls.json"];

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
  // one .app inside that holds HX Edit's catalog; on Windows the HX Edit folder itself or the one folder inside that
  // holds res/HelixModelDefs.bin and HX Edit.exe (Line6 dropped). Rejects with "notApp" otherwise.
  function findApp(entry) {
    if (!entry || !entry.isDirectory) return Promise.reject(new Error("notApp"));
    var test = function (d, pre) { return entryFile(d, pre + "Resources/HelixModelDefs.bin").then(function () { return { dir: d, pre: pre, need: NEED }; }); };
    var win = function (d) {
      return entryFile(d, "res/HelixModelDefs.bin").then(function () { return entryFile(d, EXE); })
        .then(function () { return { dir: d, pre: "", need: NEED_WIN }; });
    };
    return test(entry, "Contents/").catch(function () { return test(entry, ""); }).catch(function () { return win(entry); }).catch(function () {
      return children(entry).then(function (es) {
        var dirs = es.filter(function (e) { return e.isDirectory; });
        return dirs.reduce(function (p, a) {
          return p.catch(function () { return /\.app$/i.test(a.name) ? test(a, "Contents/") : win(a); });
        }, Promise.reject(new Error("notApp")));
      });
    }).catch(function () { throw new Error("notApp"); });
  }
  // { "Contents/…": ArrayBuffer } of NEED (Windows: { "res/…", "HX Edit.exe" } of NEED_WIN) from a dropped
  // DataTransferItem's entry.
  function readDrop(entry) {
    return findApp(entry).then(function (app) {
      return Promise.all(app.need.map(function (rel) {
        var path = app.need === NEED ? app.pre + rel.replace(/^Contents\//, "") : rel;
        return entryFile(app.dir, path).then(function (f) { return f.arrayBuffer(); })
          .then(function (b) { return [rel, b]; });
      }));
    }).then(function (pairs) {
      var o = {};
      pairs.forEach(function (p) { o[p[0]] = p[1]; });
      return o;
    });
  }
  // The same from an <input webkitdirectory> pick (a FileList with webkitRelativePath): HX Edit.app or its Contents
  // folder, on Windows the HX Edit folder (or Line6 holding it).
  function readPick(files) {
    var by = {}, win = {};
    Array.prototype.forEach.call(files, function (f) {
      var path = f.webkitRelativePath || "";
      var m = /(?:^|\/)(Contents\/.*)$/.exec(path);
      if (m && NEED.indexOf(m[1]) >= 0) by[m[1]] = f;
      m = /(?:^|\/)((?:res\/)?[^\/]+)$/.exec(path);
      if (m && NEED_WIN.indexOf(m[1]) >= 0) win[m[1]] = f;
    });
    var need = NEED.every(function (n) { return by[n]; }) ? NEED : NEED_WIN.every(function (n) { return win[n]; }) ? NEED_WIN : null;
    if (!need) return Promise.reject(new Error("notApp"));
    if (need === NEED_WIN) by = win;
    return Promise.all(need.map(function (n) { return by[n].arrayBuffer(); })).then(function (bs) {
      var o = {};
      need.forEach(function (n, i) { o[n] = bs[i]; });
      return o;
    });
  }

  // ---- the installer
  var ICON_JS = [
    "// Draws LoXtra Edit's icon: HX Edit's own (from its asset catalog) with a band reading LABEL (tools/hxedit_icon.js).",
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
    "      $.NSColor.colorWithSRGBRedGreenBlueAlpha(0.0, 0.592, 0.894, 1.0).setFill;",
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
  function installer(md5, version, image, name) {
    var safe = function (v) { return String(v).replace(/[^\w.+() -]/g, "_"); };   // into the script's double quotes
    version = safe(version);
    image = safe(image);
    if (NEED.some(function (rel) { return !/^[0-9a-f]{32}$/.test(md5[rel]); })) throw new Error("no MD5 for HX Edit's files");
    var checks = NEED.map(function (rel) { return "  " + md5[rel] + " '" + rel + "'"; }).join(" \\\n");
    return [
      "#!/bin/zsh",
      "# Install " + name + " - made by the LoXtra setup page for " + image + " and HX Edit " + version + ".",
      "# Copies HX Edit to " + name + ".app in a folder you choose (suggested: /Applications), lays in the patched files, draws the icon, removes the",
      "# quarantine flag and signs the copy ad hoc (as tools/hxedit_patch.py patch does), then opens it.",
      "# HX Edit itself stays as it is. Keep the copy to yourself: it is Line 6's program.",
      "setopt pipefail",
      "here=${0:A:h}",
      "name='" + name + "'",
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
      "chmod 755 \"$dst/" + PROGRAM + "\" || fail \"Could not make the copy's program executable.\"",   // an unzipper may drop the mode
      "tmp=$(mktemp -d) || fail \"No temporary folder.\"",
      "if osascript -l JavaScript \"$here/icon.js\" \"$src\" \"$tmp/icon.iconset\" LoXtra >/dev/null 2>&1 &&",
      "   iconutil -c icns \"$tmp/icon.iconset\" -o \"$dst/Contents/Resources/LoXtraEdit.icns\" 2>/dev/null; then",
      "  pb=(/usr/libexec/PlistBuddy -c)  # the Info.plist points at it (a patcher older than icon='later' left HX Edit's)",
      "  $pb 'Delete :CFBundleIconName' \"$dst/Contents/Info.plist\" >/dev/null 2>&1",
      "  $pb 'Set :CFBundleIconFile LoXtraEdit' \"$dst/Contents/Info.plist\" >/dev/null 2>&1 ||",
      "    $pb 'Add :CFBundleIconFile string LoXtraEdit' \"$dst/Contents/Info.plist\" >/dev/null 2>&1",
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

  // ---- the Windows installer (PowerShell: ASCII only, CRLF, as Windows PowerShell 5.1 reads a file without BOM)
  // tools/hxedit_icon.ps1, word for word (tests/test_web_hxedit.py)
  var ICON_PS1 = [
    "# hxedit_icon.ps1 - draw the patched copy's icon on Windows: HX Edit's own icon (from HX Edit.exe) with a band reading",
    "# LABEL, written as a .ico. Run by tools/hxedit_patch.py (brand_win) and by the setup page's Windows installer:",
    "#   powershell -NoProfile -ExecutionPolicy Bypass -File hxedit_icon.ps1 <HX Edit.exe> <out.ico> <label>",
    "# Uses only Windows' own System.Drawing; the picture comes from the user's own HX Edit. The Mac's counterpart is",
    "# tools/hxedit_icon.js (same band: 80 % wide, 25 % high, 9 % above the bottom edge, blue, white bold label).",
    "param(",
    "    [Parameter(Mandatory = $true)][string]$Exe,",
    "    [Parameter(Mandatory = $true)][string]$Out,",
    "    [string]$Label = 'LoXtra'",
    ")",
    "$ErrorActionPreference = 'Stop'",
    "Add-Type -AssemblyName System.Drawing",
    "Add-Type -Namespace HXtra -Name IconNative -MemberDefinition @'",
    "[DllImport(\"user32.dll\", CharSet = CharSet.Unicode)]",
    "public static extern uint PrivateExtractIcons(string file, int index, int cx, int cy, IntPtr[] icons, uint[] ids,",
    "                                              uint count, uint flags);",
    "[DllImport(\"user32.dll\")]",
    "public static extern bool DestroyIcon(IntPtr icon);",
    "'@",
    "",
    "# HX Edit's first icon, as large as it has it (up to 256 px)",
    "$handles = New-Object IntPtr[] 1",
    "$ids = New-Object uint32[] 1",
    "$got = [HXtra.IconNative]::PrivateExtractIcons($Exe, 0, 256, 256, $handles, $ids, 1, 0)",
    "if ($got -eq 0 -or $got -eq [uint32]::MaxValue -or $handles[0] -eq [IntPtr]::Zero) { throw \"no icon in $Exe\" }",
    "$base = [System.Drawing.Icon]::FromHandle($handles[0]).ToBitmap()",
    "[void][HXtra.IconNative]::DestroyIcon($handles[0])",
    "",
    "$images = New-Object System.Collections.Generic.List[object]",
    "foreach ($w in 256, 64, 48, 32, 24, 16) {",
    "    $bmp = New-Object System.Drawing.Bitmap $w, $w, ([System.Drawing.Imaging.PixelFormat]::Format32bppArgb)",
    "    $g = [System.Drawing.Graphics]::FromImage($bmp)",
    "    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias",
    "    $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic",
    "    $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit",
    "    $g.DrawImage($base, 0, 0, $w, $w)",
    "    $bw = $w * 0.80; $bh = $w * 0.25; $bx = ($w - $bw) / 2; $by = $w - $w * 0.09 - $bh",
    "    $d = 2 * $bh * 0.22",
    "    $path = New-Object System.Drawing.Drawing2D.GraphicsPath",
    "    $path.AddArc($bx, $by, $d, $d, 180, 90)",
    "    $path.AddArc($bx + $bw - $d, $by, $d, $d, 270, 90)",
    "    $path.AddArc($bx + $bw - $d, $by + $bh - $d, $d, $d, 0, 90)",
    "    $path.AddArc($bx, $by + $bh - $d, $d, $d, 90, 90)",
    "    $path.CloseFigure()",
    "    $brush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 0, 151, 228))",
    "    $g.FillPath($brush, $path)",
    "    $font = New-Object System.Drawing.Font 'Segoe UI', ([single]($bh * 0.72)), ([System.Drawing.FontStyle]::Bold),",
    "                                           ([System.Drawing.GraphicsUnit]::Pixel)",
    "    $fmt = New-Object System.Drawing.StringFormat",
    "    $fmt.Alignment = [System.Drawing.StringAlignment]::Center",
    "    $fmt.LineAlignment = [System.Drawing.StringAlignment]::Center",
    "    $rect = New-Object System.Drawing.RectangleF ([single]$bx), ([single]$by), ([single]$bw), ([single]$bh)",
    "    $g.DrawString($Label, $font, [System.Drawing.Brushes]::White, $rect, $fmt)",
    "    $g.Dispose(); $brush.Dispose(); $font.Dispose(); $path.Dispose()",
    "    $ms = New-Object System.IO.MemoryStream",
    "    $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)",
    "    $bmp.Dispose()",
    "    $images.Add(@($w, $ms.ToArray()))",
    "}",
    "$base.Dispose()",
    "",
    "# .ico with PNG images (Windows Vista and later read those at every size)",
    "$fs = [System.IO.File]::Create($Out)",
    "$wr = New-Object System.IO.BinaryWriter $fs",
    "$wr.Write([uint16]0); $wr.Write([uint16]1); $wr.Write([uint16]$images.Count)",
    "$offset = 6 + 16 * $images.Count",
    "foreach ($img in $images) {",
    "    $size = if ($img[0] -ge 256) { 0 } else { $img[0] }",
    "    $data = [byte[]]$img[1]",
    "    $wr.Write([byte]$size); $wr.Write([byte]$size); $wr.Write([byte]0); $wr.Write([byte]0)",
    "    $wr.Write([uint16]1); $wr.Write([uint16]32); $wr.Write([uint32]$data.Length); $wr.Write([uint32]$offset)",
    "    $offset += $data.Length",
    "}",
    "foreach ($img in $images) { $wr.Write([byte[]]$img[1]) }",
    "$wr.Close()",
    ""].join("\r\n");
  var INSTALL_CMD = [
    "@echo off",
    "rem Installs LoXtra Edit: runs install.ps1 next to this file (made by the LoXtra setup page).",
    "if not exist \"%~dp0install.ps1\" (",
    "  echo The installer is still inside the zip. Right-click the zip, choose Extract All, then double-click the installer in the extracted folder.",
    "  pause",
    "  exit /b 1",
    ")",
    "powershell -NoProfile -ExecutionPolicy Bypass -File \"%~dp0install.ps1\"",
    ""].join("\r\n");
  var INSTALL_PS1 = [
    "# Install @@NAME@@ - made by the LoXtra setup page for @@IMAGE@@ and HX Edit @@VERSION@@.",
    "# Copies HX Edit to %LOCALAPPDATA%\\Programs\\@@NAME@@ (or $env:HXE_DST), lays in the patched files, draws the icon",
    "# and makes a Start-menu shortcut (as tools/hxedit_patch.py patch does on Windows), then starts the copy.",
    "# HX Edit itself stays as it is. Keep the copy to yourself: it is Line 6's program.",
    "$ErrorActionPreference = 'Stop'",
    "$here = Split-Path -Parent $MyInvocation.MyCommand.Path",
    "$name = '@@NAME@@'",
    "function Fail($text) {",
    "    Write-Host ''",
    "    Write-Host \"X $text\" -ForegroundColor Red",
    "    Write-Host ''",
    "    if (-not $env:HXE_NOWAIT) { [void](Read-Host 'Press Enter to close this window') }",
    "    exit 1",
    "}",
    "Write-Host \"Installing $name for HX Edit @@VERSION@@ and @@IMAGE@@\"",
    "$sums = [ordered]@{",
    "@@SUMS@@",
    "}",
    "function Same($dir) {",
    "    if (-not $dir) { return $false }",
    "    foreach ($rel in $sums.Keys) {",
    "        $f = Join-Path $dir $rel",
    "        if (-not (Test-Path -LiteralPath $f -PathType Leaf)) { return $false }",
    "        if ((Get-FileHash -Algorithm MD5 -LiteralPath $f).Hash.ToLower() -ne $sums[$rel]) { return $false }",
    "    }",
    "    return $true",
    "}",
    "if (-not (Test-Path -LiteralPath (Join-Path $here 'files\\res'))) {",
    "    Fail 'The installer is still inside the zip. Right-click the zip, choose Extract All, then double-click the installer in the extracted folder.'",
    "}",
    "$places = @($env:HXE_SRC) + @(@(${env:ProgramFiles(x86)}, $env:ProgramFiles) | Where-Object { $_ } | ForEach-Object { Join-Path $_ 'Line6\\HX Edit' })",
    "$src = $places | Where-Object { $_ -and (Same $_) } | Select-Object -First 1",
    "if (-not $src) {",
    "    Fail \"No HX Edit @@VERSION@@ found that matches the one you dropped on the page (looked in Program Files\\Line6\\HX Edit). If HX Edit was updated since, make the zip again on the page.\"",
    "}",
    "Write-Host \"  HX Edit: $src\"",
    "$dst = if ($env:HXE_DST) { $env:HXE_DST } else { Join-Path $env:LOCALAPPDATA \"Programs\\$name\" }",
    "$exe = Join-Path $dst 'HX Edit.exe'",
    "if (Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }) {",
    "    Fail \"$name is open. Close it, then double-click the installer again.\"",
    "}",
    "if (Test-Path -LiteralPath $dst) {",
    "    if (-not (Test-Path -LiteralPath (Join-Path $dst 'res\\hxtra-knobs.json'))) {",
    "        Fail \"$dst exists and is not a copy made by this installer. Move it away first.\"",
    "    }",
    "    try {",
    "        Add-Type -AssemblyName Microsoft.VisualBasic",
    "        [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($dst, 'OnlyErrorDialogs', 'SendToRecycleBin')",
    "    } catch { Fail \"Could not move the old copy to the Recycle Bin: $($_.Exception.Message)\" }",
    "    Write-Host '  old copy moved to the Recycle Bin'",
    "}",
    "try {",
    "    New-Item -ItemType Directory -Force -Path $dst | Out-Null",
    "    Get-ChildItem -LiteralPath $src -Force | Where-Object { $_.Name -ne 'HX Edit Uninstaller.exe' } |",
    "        ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $dst -Recurse -Force }",
    "} catch { Fail \"Could not copy HX Edit: $($_.Exception.Message)\" }",
    "try {",
    "    Copy-Item -Path (Join-Path $here 'files\\*') -Destination $dst -Recurse -Force",
    "} catch { Fail \"Could not lay the patched files into the copy: $($_.Exception.Message)\" }",
    "Get-ChildItem -LiteralPath $dst -Recurse -File | Unblock-File -ErrorAction SilentlyContinue",
    "$ico = Join-Path $dst 'LoXtraEdit.ico'",
    "try {",
    "    & (Join-Path $here 'icon.ps1') $exe $ico 'LoXtra'",
    "    Write-Host '  icon drawn'",
    "} catch {",
    "    $ico = $exe",
    "    Write-Host \"  no own icon: the shortcut takes HX Edit's ($($_.Exception.Message))\"",
    "}",
    "try {",
    "    $shell = New-Object -ComObject WScript.Shell",
    "    foreach ($lnk in @((Join-Path $dst \"$name.lnk\"), (Join-Path ([Environment]::GetFolderPath('Programs')) \"$name.lnk\"))) {",
    "        $s = $shell.CreateShortcut($lnk)",
    "        $s.TargetPath = $exe",
    "        $s.WorkingDirectory = $dst",
    "        $s.IconLocation = \"$ico,0\"",
    "        $s.Description = $name",
    "        $s.Save()",
    "    }",
    "    Write-Host \"  Start menu: $name\"",
    "} catch { Fail \"Could not make the shortcut: $($_.Exception.Message)\" }",
    "Write-Host ''",
    "Write-Host \"OK $name is ready: $dst\" -ForegroundColor Green",
    "Write-Host \"   Start it from the Start menu ($name). Its window is still titled HX Edit.\"",
    "Write-Host '   Never run HX Edit and the copy at the same time.'",
    "if (-not $env:HXE_NOOPEN) { Start-Process -FilePath $exe -WorkingDirectory $dst }",
    "if (-not $env:HXE_NOWAIT) { [void](Read-Host 'Press Enter to close this window') }",
    ""].join("\r\n");
  function installerWin(md5, version, image, name) {
    var safe = function (v) { return String(v).replace(/[^\w.+() -]/g, "_"); };   // into the script's quotes, ASCII
    if (NEED_WIN.some(function (rel) { return !/^[0-9a-f]{32}$/.test(md5[rel]); })) throw new Error("no MD5 for HX Edit's files");
    var sums = NEED_WIN.map(function (rel) { return "    '" + rel + "' = '" + md5[rel] + "'"; }).join("\r\n");
    return INSTALL_PS1.split("@@NAME@@").join(name).split("@@SUMS@@").join(sums).split("@@VERSION@@").join(safe(version)).split("@@IMAGE@@").join(safe(image));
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

  // The zip for firmware-worker.js's hxedit-done message (layout "win": the Windows installer) and the .hxf's name.
  function makeZip(done, image) {
    var enc = new TextEncoder(), dirs = {}, entries = [], NAMED = copyName(done), DIR = dirName(done);
    function dir(path) {
      var parts = path.split("/");
      for (var i = 1; i <= parts.length; i++) {
        var d = parts.slice(0, i).join("/") + "/";
        if (!dirs[d]) { dirs[d] = 1; entries.push({ name: d, data: null, mode: 0o755 }); }
      }
    }
    dir(DIR);
    if (done.layout === "win") {
      entries.push({ name: DIR + "/" + DIR + ".cmd", data: enc.encode(INSTALL_CMD), mode: 0o644 });
      entries.push({ name: DIR + "/install.ps1", data: enc.encode(installerWin(done.md5, done.version, image, NAMED)), mode: 0o644 });
      entries.push({ name: DIR + "/icon.ps1", data: enc.encode(ICON_PS1), mode: 0o644 });
    } else {
      entries.push({ name: DIR + "/" + DIR + ".command", data: enc.encode(installer(done.md5, done.version, image, NAMED)), mode: 0o755 });
      entries.push({ name: DIR + "/icon.js", data: enc.encode(ICON_JS), mode: 0o644 });
    }
    done.files.forEach(function (f) {
      var name = DIR + "/files/" + f.path;
      dir(name.slice(0, name.lastIndexOf("/")));
      entries.push({ name: name, data: new Uint8Array(f.bytes), mode: f.path === PROGRAM ? 0o755 : 0o644 });
    });
    return zip(entries);
  }

  return { NAME: NAME, dirName: dirName, NEED: NEED, NEED_WIN: NEED_WIN, readDrop: readDrop, readPick: readPick,
           installer: installer, installerWin: installerWin, makeZip: makeZip, zip: zip, crc32: crc32, ICON_JS: ICON_JS,
           ICON_PS1: ICON_PS1, INSTALL_CMD: INSTALL_CMD };
})();
if (typeof module !== "undefined") module.exports = HXEditWeb;
