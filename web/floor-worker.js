// floor-worker.js - the Helix Floor's build in the browser: tools/floor_choice.py, the command a desktop runs, in Pyodide
// (tools/floor_web.py), on the user's stock .hxf. What it loads, offers and checks against is the release's
// m4cache-floor.json (tools/floor_cache.py): a new feature needs no change here.
//
// Message in:   { stock: ArrayBuffer, features: ["dist_mix", ...] (its choices' ids, with those they need) }
// Messages out: firmware-worker.js's (progress, log, done, error). A Floor has no RAM run: ram is { error }.
"use strict";

importScripts("firmware-worker.js");      // boot (Pyodide and numpy), post, progress; its own sources and caches stay out
SOURCES = [];
CACHE = {};

var FLOOR_STEP = { "floor_unbound.py": 3, "floor_overlay.py": 4, "l6ia_verify.py": 5, "hxf.py": 6 };   // the page's step each script of the build starts

async function floorFile(path) {
  var r = await fetch(new URL("../" + path, self.location.href).href, { cache: "no-cache" });
  if (!r.ok) throw new Error("Could not load " + path + " (" + r.status + ").");
  return new Uint8Array(await r.arrayBuffer());
}

async function floorBuild(stock, ids) {
  var of = 6;
  progress(1, of, "Loading the build tools…");
  var raw = await floorFile("m4cache-floor.json");
  var cache = JSON.parse(new TextDecoder().decode(raw));
  var p = await boot();
  var files = await Promise.all(cache.sources.map(floorFile));
  cache.sources.forEach(function (path, i) {
    p.FS.mkdirTree("/repo/" + path.split("/").slice(0, -1).join("/"));
    p.FS.writeFile("/repo/" + path, files[i]);
  });
  p.FS.writeFile("/repo/m4cache-floor.json", raw);

  progress(2, of, "Checking your firmware file…");
  p.FS.writeFile("/repo/build/stock.hxf", new Uint8Array(stock));
  p.runPython("import hashlib\ndef md5(path): return hashlib.md5(open(path, 'rb').read()).hexdigest()");
  var md5 = p.globals.get("md5");
  var got = md5("/repo/build/stock.hxf");
  if (got !== cache.stock.md5) throw new Error("This is not the stock 3.80.0 firmware for the Helix Floor (MD5 " + got + ").");
  ids.forEach(function (id) {
    if (!cache.choices.some(function (c) { return c.id === id; })) throw new Error("This release has no feature " + id + ".");
  });
  ids = cache.choices.map(function (c) { return c.id; }).filter(function (id) { return ids.indexOf(id) >= 0; });
  post({ type: "log", text: "stock firmware: Helix Floor 3.80.0 (MD5 " + got + ")\nfeatures: " + (ids.join(" ") || "none") + "\n" });

  p.runPython("sys.path.insert(0, '/repo/tools')\nimport floor_web");
  var build = p.runPython("lambda ids, *rest: floor_web.build(list(ids), 'build/stock.hxf', 'build/floor.hxf', 'm4cache-floor.json', *rest)");
  build(p.toPy(ids), function (line) {      // not which base it was: the page says nothing of one
    post({ type: "log", text: line.replace(/^Base \w+; b/, "B").replace(/\(base \w+, /, "(") + "\n" });
  }, function (script) {
    if (FLOOR_STEP[script]) progress(FLOOR_STEP[script], of, script);
  });
  var bytes = p.FS.readFile("/repo/build/floor.hxf");
  var made = md5("/repo/build/floor.hxf"), want = cache.md5[ids.join("+")];
  var buf = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
  post({ type: "done", unit: cache.unit, file: "LoXtra_Floor" + (cache.release ? "_" + cache.release : "") + ".hxf", bytes: buf,
         md5: made, pinned: want ? made === want : null, ram: { error: "not on the Helix Floor" } }, [buf]);
}

self.onmessage = function (e) {
  floorBuild(e.data.stock, e.data.features || []).catch(function (err) {
    post({ type: "error", text: err && err.message ? err.message : String(err) });
  });
};
