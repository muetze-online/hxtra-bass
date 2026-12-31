// floor.js - the Helix Floor on the setup page. What it offers comes from the release's m4cache-floor.json
// (tools/floor_cache.py): the features with their texts, what needs what, which groups cannot be built together. A new
// feature needs no change here. Without that file the page is the HX Stomp's alone: nothing here shows.
//
// index.html calls: offer (the file is loaded: a third device), pick (the device changed), draw (the language changed),
// words (a text for the Floor), picked and choices (the build). floor-worker.js builds.
var Floor = (function () {
  "use strict";
  var UNIT = "Helix_Floor", STOMP_FILE = "HX_Stomp_v3.80.0_0x103966115.hxf";
  var cache = null, on = {};      // the file; the ids ticked

  // ---- The rules (tools/floor_choice.py's closure and blocked, over the file's needs and clashes) ----
  function find(id) { return cache.choices.filter(function (c) { return c.id === id; })[0]; }
  function closure(ids) {
    var out = {}, todo = ids.slice();
    while (todo.length) {
      var id = todo.pop();
      if (!out[id]) { out[id] = true; todo = todo.concat(find(id).needs); }
    }
    return cache.choices.map(function (c) { return c.id; }).filter(function (id) { return out[id]; });
  }
  // the group that keeps id from going with ids, or null
  function clash(id, ids) {
    var all = closure(ids.concat([id]));
    return cache.clashes.filter(function (g) { return g.every(function (c) { return all.indexOf(c) >= 0; }); })[0] || null;
  }
  function picked() { return cache.choices.map(function (c) { return c.id; }).filter(function (id) { return on[id]; }); }
  function tick(id, yes) {
    if (yes) {
      if (!clash(id, picked())) closure([id]).forEach(function (c) { on[c] = true; });
    } else {
      picked().forEach(function (c) { if (closure([c]).indexOf(id) >= 0) on[c] = false; });
    }
  }
  function reset() {
    on = {};
    cache.choices.forEach(function (c) { if (c.ticked) tick(c.id, true); });
  }
  function titles(ids, lang) {
    var t = ids.map(function (id) { return find(id).title; });
    var last = (cache.text[lang] || cache.text.en).last;
    return t.length > 1 ? t.slice(0, -1).join(", ") + last + t[t.length - 1] : t.join("");
  }
  // why id cannot be ticked, or ""
  function why(id, lang) {
    var group = clash(id, picked()), t = cache.text[lang] || cache.text.en;
    if (!group) return "";
    var brings = closure([id]), others = group.filter(function (c) { return brings.indexOf(c) < 0; });
    return (others.length ? t.clash : t.alone).replace("{a}", find(id).title).replace("{b}", titles(others, lang));
  }

  // ---- The words: the page's own with the Floor's name and file, and these where the two units differ. Other languages
  // show the English of these until they are translated. ----
  var LINE6 = "https://line6.com/software/";
  var WORDS = {
    en: {
      "floor.sub": "Tick what you want in your firmware. Whatever can't be built together with your choice is greyed out and says why.",
      "floor.needs": "Needs {b}: ticked along with it.",
      "device.stompReady": "The Helix Floor is new on this page. Helix LT and Helix Rack are not supported.",
      "s1.c2s": "Both are free <a href=\"" + LINE6 + "\" target=\"_blank\" rel=\"noopener\">from Line 6</a> with a free account. Line 6 Updater installs the firmware; HX Edit exports your presets.",
      "s1.c3s": "Select your presets in HX Edit's preset list and export them. Do the same with the presets you change on LoXtra before you go back to the stock firmware: presets that use its blocks and knobs are not made for it. HX Edit doesn't show the knobs LoXtra adds, and its exports drop them; LoXtra Edit (<a href=\"#hx-edit\">step 4</a>) shows and keeps them.",
      "s1.c4": "I have <a href=\"" + LINE6 + "\" target=\"_blank\" rel=\"noopener\">Line 6's own firmware file</a>: <code>{file}</code>",
      "s2.off1": "You opened the page as a file on your computer, and browsers don't let a file page run the build. Open the online page instead.",
      "s2.note": "The first build downloads the build tools (about 15 MB) and takes about a minute. Keep this tab open until it finishes.",
      "s3.li2": "Connect the Helix Floor to the computer with USB and <b>turn it on as usual</b>: Line 6 Updater switches it to update mode itself. If it doesn't, turn it off and <b>hold footswitches 6 and 12 while you turn it on</b>.",
      "s3.li5": "Let it finish. <b>Don't unplug or switch off the Helix Floor</b> while it updates. It restarts on its own when done. This takes about 15 to 20 minutes.",
      "s3.li6": "Check it worked. If the boot screen says <b>LoXtra</b> with <b>{boot}</b> underneath, then congratulations, the setup is complete!",
      "rec.li2": "<b>Or by hand</b>, which also works when it stops at the boot screen: turn it off and <b>hold footswitches 6 and 12 while you turn it on</b>. It starts in update mode.",
      "rec.li4": "Import the presets you exported in step 1 with <b>HX Edit</b>, if any are missing.",
      "faq.a1": "The firmware is Line 6's, so this project can't hand it out. This page takes your copy, changes a few of its parts and fixes every checksum. The bootloader is never changed. Please don't share the file you build.",
      "faq.a3": "The build checks every checksum inside the firmware, then compares the result's fingerprint with the one the project made from the same features. When they match, the page says <b>Verified</b>: your file is byte for byte the same. There are too many combinations to have a fingerprint of each; for the others the page says so, and the checksums are the only check.",
      "faq.a8": "Yes, but the installed HX Edit doesn't show the knobs LoXtra adds, and its exports drop them. On a Mac or a Windows PC, <a href=\"#hx-edit\">step 4</a> of this page makes a copy, LoXtra Edit Floor, that shows and keeps them. It is for the Helix Floor only; any other unit needs its own.",
      "s4.sub": "Only if you ticked <b>NAM A2 Lite</b>. The Helix Floor loads NAM captures from its User IR slots. This turns each <b>.nam</b> into a <b>.wav</b> that HX Edit can import there.",
      "s5.sub": "Only if you ticked <b>NAM A2 Lite</b>. Import the .wav files with HX Edit, then point the NAM A2 Lite block at them.",
      "s5.li2": "Drag a <b>.wav</b> from step 5 onto a free slot. <b>Write down its number</b>, for example 5.",
      "s5.li3": "<b>On the Helix Floor</b>, add a block and pick <span class=\"path\">Amp › NAM › NAM A2 Lite</span>.",
      "s5.li4": "Turn <span class=\"knob\" translate=\"no\">Model</span>, the first knob, to that slot number. You hear the capture.",
      "s5.kTone": "Tone controls after the capture, ±12 dB each. 5.0 is flat. Bass is a low shelf at 100 Hz, Mid a band at 650 Hz, Treble a high shelf at 2.5 kHz and Presence one at 5.5 kHz.",
      "s5.n3": "<b>Up to two NAM A2 Lite blocks on path 1 and two on path 2, each with its own capture.</b> They count toward the limit of two amps on each path, parallel paths included.",
      "s5.n4": "Each block uses about a third of its path's DSP, so a path with two has room for little else. Put the effects on the other path.",
      "s5.n5": "<b>Build and edit presets with NAM on the Helix Floor itself.</b> The installed HX Edit doesn't know the block and can drop it when it writes the preset or exports it. LoXtra Edit (<a href=\"#hx-edit\">step 4</a>) knows it.",
      "fw.p3": "Adding NAM A2 Lite…",
      "fw.p4": "Adding the features…",
      "fw.p5": "Checking every checksum…",
      "fw.p6": "Packing the file…",
      "fw.namText": "Captures go in step 5, below. Here, drop Line 6's firmware file (it ends in .hxf).",
      "fw.builtText": "Drop the stock Line 6 file ({file}), not one made here. To install the built file, go to step 4.",
      "fw.okText": "It is byte for byte the file the project built from the same features. Download it, then go to step 4."
    },
    de: {
      "floor.sub": "Kreuze an, was in deine Firmware soll. Was sich mit deiner Auswahl nicht bauen lässt, ist ausgegraut, mit Begründung.",
      "floor.needs": "Braucht {b}: wird mit angekreuzt.",
      "device.stompReady": "Der Helix Floor ist auf dieser Seite neu. Helix LT und Helix Rack werden nicht unterstützt.",
      "s1.c2s": "Beide gibt es kostenlos <a href=\"" + LINE6 + "\" target=\"_blank\" rel=\"noopener\">bei Line 6</a> mit einem kostenlosen Konto. Line 6 Updater installiert die Firmware, HX Edit exportiert deine Presets.",
      "s1.c3s": "Wähle deine Presets in der Preset-Liste von HX Edit aus und exportiere sie. Mach dasselbe mit den Presets, die du unter LoXtra änderst, bevor du zur Original-Firmware zurückgehst: Presets mit den neuen Blöcken und Reglern sind nicht für sie gemacht. HX Edit zeigt die Regler von LoXtra nicht an, und seine Exporte lassen sie weg; LoXtra Edit (<a href=\"#hx-edit\">Schritt 4</a>) zeigt und behält sie.",
      "s1.c4": "Ich habe die <a href=\"" + LINE6 + "\" target=\"_blank\" rel=\"noopener\">Original-Firmware-Datei von Line 6</a>: <code>{file}</code>",
      "s2.off1": "Du hast die Seite als Datei auf deinem Computer geöffnet, und so lassen Browser den Build nicht laufen. Öffne stattdessen die Online-Seite.",
      "s2.note": "Der erste Build lädt die Werkzeuge herunter (etwa 15 MB) und dauert etwa eine Minute. Lass diesen Tab offen, bis er fertig ist.",
      "s3.li2": "Verbinde den Helix Floor per USB mit dem Computer und <b>schalte ihn wie gewohnt ein</b>: Line 6 Updater schaltet ihn selbst in den Update-Modus. Klappt das nicht, schalte ihn aus und <b>halte die Fußschalter 6 und 12 gedrückt, während du ihn einschaltest</b>.",
      "s3.li5": "Lass es durchlaufen. <b>Zieh den Helix Floor nicht ab und schalte ihn nicht aus</b>, während er aktualisiert. Danach startet er von selbst neu. Das dauert etwa 15 bis 20 Minuten.",
      "s3.li6": "Prüfen, ob es geklappt hat. Wenn der Startbildschirm <b>LoXtra</b> zeigt und darunter <b>{boot}</b> steht, herzlichen Glückwunsch, die Einrichtung ist abgeschlossen!",
      "rec.li2": "<b>Oder von Hand</b>, das geht auch, wenn er am Startbildschirm hängen bleibt: Schalte ihn aus und <b>halte die Fußschalter 6 und 12 gedrückt, während du ihn einschaltest</b>. Er startet im Update-Modus.",
      "rec.li4": "Importiere mit <b>HX Edit</b> die Presets, die du in Schritt 1 exportiert hast, falls welche fehlen.",
      "faq.a1": "Die Firmware gehört Line 6, deshalb darf dieses Projekt sie nicht weitergeben. Diese Seite nimmt deine Kopie, ändert einige ihrer Teile und korrigiert alle Prüfsummen. Der Bootloader wird nie verändert. Bitte gib die gebaute Datei nicht weiter.",
      "faq.a3": "Der Build prüft alle Prüfsummen in der Firmware und vergleicht dann den Fingerabdruck des Ergebnisses mit dem, den das Projekt aus denselben Funktionen gebaut hat. Stimmen sie überein, zeigt die Seite <b>Verified</b>: Deine Datei ist Byte für Byte dieselbe. Es gibt zu viele Kombinationen, um für jede einen Fingerabdruck anzulegen; bei den übrigen sagt die Seite das, und nur die Prüfsummen sind geprüft.",
      "faq.a8": "Ja, aber das installierte HX Edit zeigt die Regler von LoXtra nicht an, und seine Exporte lassen sie weg. Auf einem Mac oder Windows-PC macht <a href=\"#hx-edit\">Schritt 4</a> dieser Seite eine Kopie, LoXtra Edit Floor, die sie zeigt und behält. Sie ist nur für den Helix Floor; jedes andere Gerät braucht seine eigene.",
      "s4.sub": "Nur, wenn du <b>NAM A2 Lite</b> angekreuzt hast. Der Helix Floor lädt NAM-Captures aus seinen User-IR-Slots. Hier wird jede <b>.nam</b> zu einer <b>.wav</b>, die HX Edit dort importieren kann.",
      "s5.sub": "Nur, wenn du <b>NAM A2 Lite</b> angekreuzt hast. Importiere die .wav-Dateien mit HX Edit und lass den NAM-A2-Lite-Block darauf zeigen.",
      "s5.li2": "Zieh eine <b>.wav</b> aus Schritt 5 auf einen freien Slot. <b>Notier dir die Nummer</b>, zum Beispiel 5.",
      "s5.li3": "Füg <b>am Helix Floor</b> einen Block hinzu und wähle <span class=\"path\">Amp › NAM › NAM A2 Lite</span>.",
      "s5.li4": "Dreh <span class=\"knob\" translate=\"no\">Model</span>, den ersten Regler, auf diese Slot-Nummer. Jetzt hörst du den Capture.",
      "s5.kTone": "Klangregelung nach dem Capture, je ±12 dB. 5.0 ist neutral. Bass ist ein Low-Shelf bei 100 Hz, Mid ein Band bei 650 Hz, Treble ein High-Shelf bei 2.5 kHz und Presence einer bei 5.5 kHz.",
      "s5.n3": "<b>Bis zu zwei NAM-A2-Lite-Blöcke in Pfad 1 und zwei in Pfad 2, jeder mit seinem eigenen Capture.</b> Sie zählen zum Limit von zwei Amps je Pfad, parallele Pfade eingeschlossen.",
      "s5.n4": "Jeder Block braucht etwa ein Drittel der DSP-Leistung seines Pfads, neben zweien bleibt also kaum Platz. Leg die Effekte in den anderen Pfad.",
      "s5.n5": "<b>Baue und bearbeite Presets mit NAM am Helix Floor selbst.</b> Das installierte HX Edit kennt den Block nicht und kann ihn verlieren, wenn es das Preset schreibt oder exportiert. LoXtra Edit (<a href=\"#hx-edit\">Schritt 4</a>) kennt ihn.",
      "fw.p3": "NAM A2 Lite wird hinzugefügt…",
      "fw.p4": "Die Funktionen werden hinzugefügt…",
      "fw.p5": "Alle Prüfsummen werden geprüft…",
      "fw.p6": "Die Datei wird gepackt…",
      "fw.namText": "Captures gehören in Schritt 5 weiter unten. Hier kommt die Firmware-Datei von Line 6 hin (sie endet auf .hxf).",
      "fw.builtText": "Nimm die Original-Datei von Line 6 ({file}), keine hier gebaute. Zum Installieren der gebauten Datei geh zu Schritt 4.",
      "fw.okText": "Sie ist Byte für Byte die Datei, die das Projekt aus denselben Funktionen gebaut hat. Lade sie herunter und geh dann zu Schritt 4."
    }
  };
  // the page's text s of key, for the Floor
  function words(lang, key, s) {
    var own = (WORDS[lang] || {})[key] || WORDS.en[key];
    if (!own && (key.indexOf("device.") === 0 || key.indexOf("hxe.two") === 0)) return s;    // these name both units
    return String(own || String(s).replace(/HX Stomp(?! XL)/g, "Helix Floor")).split(STOMP_FILE).join("{file}")
      .replace(/\{file\}/g, cache ? cache.stock.file : "").replace(/\{boot\}/g, cache ? cache.boot : "");
  }

  // ---- The page ----
  // hidden: what only the HX Stomp has (the RAM run, build.py, NAM's newer knobs), and NAM's two steps
  // where the release has no NAM for the Floor
  function hide(where, what) {
    return what.map(function (s) { return where + " " + s; }).join(", ") + " { display: none !important; }";
  }
  function columns(where, n) { return where + " nav.steps-nav ol { grid-template-columns: repeat(" + n + ", minmax(0, 1fr)); }"; }
  var CSS = ".wiring { display: block; width: 100%; max-width: 760px; height: auto; margin: 8px 0; border-radius: 8px; }" +
    ".unit-choices.three { grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); }" +
    "#floor { display: grid; gap: 8px; } #floor .sub { color: var(--muted); font-size: 14.5px; } #floor .cost:empty { display: none; }" +
    hide("body.floor", ["#try-without-installing", "li:has(> #nav4)", "[data-i18n='s3.li7']", "[data-i18n='opt.origin']", "[data-i18n='hxe.note4']",
                        "details:has([data-i18n='faq.q7'])", "tr:has(> [data-i18n='s5.kMid'])", "tr:has(> [data-i18n='s5.kCut'])"]) +
    hide("body.floor:not(.nam)", ["#convert-captures", "#play-nam", "li:has(> #nav6)", "li:has(> #nav7)", "details:has([data-i18n='faq.q4'])"]) +
    columns("body.floor", 4) + columns("body.floor.nam", 6);
  var STEPS = [["#nav5", "#install", 5], ["#nav6", "#convert-captures", 6], ["#nav7", "#play-nam", 7]];      // one less without the RAM run
  // the NAM block's knobs that have another name on the Floor: [the text of their row, the HX Stomp's names, the Floor's]
  var KNOBS = [["s5.kTone", ["Bass", "Mid", "Treble"], ["Bass", "Mid", "Treble", "Presence"]], ["s5.kVol", ["Output"], ["Ch Vol"]]];
  function knobs(yes) {
    KNOBS.forEach(function (k) {
      var cell = document.querySelector("[data-i18n='" + k[0] + "']").previousElementSibling;
      cell.textContent = "";
      k[yes ? 2 : 1].forEach(function (name, i) {
        if (i) cell.appendChild(i % 2 ? document.createTextNode(" ") : node("br"));
        cell.appendChild(node("span", "knob", name)).setAttribute("translate", "no");
      });
    });
  }

  function node(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function draw(lang) {
    var box = document.getElementById("floor");
    if (!cache || box.hidden) return;
    var focus = document.activeElement && document.activeElement.value;
    box.textContent = "";
    box.appendChild(node("p", "sub", words(lang, "floor.sub")));
    var list = box.appendChild(node("div", "checks"));
    cache.choices.forEach(function (c) {
      var full = on[c.id] ? "" : why(c.id, lang), about = c.about[lang] || c.about.en;
      var feat = list.appendChild(node("div", "feat" + (full ? " full" : "")));
      var label = feat.appendChild(node("label")), input = label.appendChild(node("input"));
      input.type = "checkbox";
      input.value = c.id;
      input.checked = !!on[c.id];
      input.disabled = !!full;
      label.appendChild(node("span")).appendChild(node("b", "", c.title));
      if (about || c.needs.length) {
        var ul = feat.appendChild(node("ul"));
        if (about) ul.appendChild(node("li", "", about));
        if (c.needs.length) ul.appendChild(node("li", "", words(lang, "floor.needs").replace("{b}", titles(c.needs, lang))));
      }
      if (c.picture) {
        var img = feat.appendChild(node("img", "wiring"));
        img.src = "../docs/assets/" + c.picture + (lang === "de" ? "-de" : "-en") + ".svg";
        img.alt = c.title;
      }
      var reason = feat.appendChild(node("p", "cost", full));
      reason.id = "floor-" + c.id;
      input.setAttribute("aria-describedby", reason.id);
      input.addEventListener("change", function () { tick(c.id, input.checked); draw(lang); });
      if (focus === c.id) input.focus();
    });
  }
  // the release has a Floor file: the third device
  function offer(file) {
    if (!file || cache) return;
    cache = file;
    reset();
    document.head.appendChild(node("style", "", CSS));
    var units = document.querySelector("#device .unit-choices");
    units.classList.add("three");
    document.getElementById("hxeTwo").hidden = false;
    var label = units.appendChild(node("label")), input = label.appendChild(node("input"));
    input.type = "radio";
    input.name = "device";
    input.value = UNIT;
    label.appendChild(node("span", "", "Helix Floor"));
  }
  // the device changed: yes for the Floor
  function pick(yes, lang) {
    if (!cache) return;
    document.body.classList.toggle("floor", yes);
    document.getElementById("floor").hidden = !yes;
    document.body.classList.toggle("nam", yes && !!find("nam"));
    STEPS.forEach(function (s) {
      s.slice(0, 2).forEach(function (at) { document.querySelector(at + " .n").textContent = s[2] - (yes ? 1 : 0); });
    });
    knobs(yes);
    if (yes) reset();
    draw(lang);
  }
  function choices() {
    return cache.choices.map(function (c) { return { name: "floor-" + c.id.replace(/_/g, "-"), on: !!on[c.id] }; });
  }
  return { UNIT: UNIT, words: words, draw: draw, offer: offer, pick: pick, picked: picked, choices: choices,
           rules: { load: function (file) { cache = file; reset(); }, tick: tick, why: why, clash: clash } };
})();
if (typeof module !== "undefined") module.exports = Floor;
