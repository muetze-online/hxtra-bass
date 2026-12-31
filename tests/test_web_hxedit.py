"""web/hxedit-web.js, the setup page's LoXtra Edit step: the zip it offers (readable by unzip and macOS, the
installer executable), the installer script (zsh syntax, the patcher's name and icon, file names it can't break
out of), and its copy of tools/hxedit_icon.js. The patch itself is tools/hxedit_patch.py's (tests/test_hxedit_patch.py),
run by web/firmware-worker.js (tests/test_web_build.py checks the files it loads)."""
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

import hxedit_patch as hp

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

# An image name that would end the script's double quotes if it went in as it is.
EVIL = 'HXtra_v1.hxf"; touch /tmp/hxe-$USER; "'

NODE = r"""
const H = require(process.argv[1]);
const files = [{ path: "Contents/Info.plist", bytes: new TextEncoder().encode("plist").buffer },
               { path: "Contents/MacOS/HX Edit", bytes: new TextEncoder().encode("program").buffer },
               { path: "Contents/Resources/hxtra-knobs.json", bytes: new TextEncoder().encode("{}").buffer }];
const md5 = Object.fromEntries(H.NEED.map((n, i) => [n, i.toString(16).padStart(32, "0")]));
const done = { files, md5, version: "3.82", name: "LoXtra Edit Stomp" };
const bad = ["LoXtra Edit", "LoXtra Edit 'x", "LoXtra Edit ../x", undefined].filter((name) => {
  try { H.makeZip({ ...done, name }, "i"); return true; } catch (e) { return false; }
});
const blob = H.makeZip(done, process.argv[3]);
blob.arrayBuffer().then((b) => {
  require("fs").writeFileSync(process.argv[2], Buffer.from(b));
  console.log(JSON.stringify({ NAME: H.NAME, bad, DIR: H.dirName(done), NEED: H.NEED, ICON_JS: H.ICON_JS }));
});
"""


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    z = tmp_path_factory.mktemp("hxe") / "install.zip"
    r = subprocess.run(["node", "-e", NODE, str(ROOT / "web/hxedit-web.js"), str(z), EVIL], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return z, json.loads(r.stdout)


def test_names_match_the_patcher(made):
    _, h = made
    assert h["NAME"] == hp.APP_NAME
    assert h["DIR"] == "Install " + hp.APP_NAME + " Stomp"
    assert h["bad"] == []                                     # no unit, or what could break out of the script's quotes


def test_zip(made):
    z, h = made
    with zipfile.ZipFile(z) as f:
        assert f.testzip() is None
        infos = {i.filename: i for i in f.infolist()}
        cmd = f'{h["DIR"]}/{h["DIR"]}.command'
        assert (infos[cmd].external_attr >> 16) & 0o777 == 0o755
        assert infos[cmd].date_time[0] >= 2025
        assert f.read(f'{h["DIR"]}/files/Contents/Resources/hxtra-knobs.json') == b"{}"
        program = f'{h["DIR"]}/files/{hp.PROGRAM}'
        assert (infos[program].external_attr >> 16) & 0o777 == 0o755             # else macOS can't start the copy
        assert (infos[f'{h["DIR"]}/files/Contents/Info.plist'].external_attr >> 16) & 0o777 == 0o644
        assert all(n.startswith(h["DIR"] + "/") for n in infos)
        script = f.read(cmd).decode()
    assert f"{hp.ICON_FILE}.icns" in script and "LoXtra >/dev/null" in script     # the patcher's icon file and label
    assert '"; touch' not in script and "$USER" not in script                    # the image's name can't break out
    assert "HXtra_v1.hxf__ touch _tmp_hxe-_USER_ _" in script
    assert hp.PROGRAM in h["NEED"]                                                # both rows, instrument names
    assert script.index(f'chmod 755 "$dst/{hp.PROGRAM}"') < script.index("codesign --force")
    for rel in h["NEED"]:
        assert f"'{rel}'" in script
    assert "name='LoXtra Edit Stomp'" in script and 'dst=$dir/$name.app' in script   # another unit's copy stays


@pytest.mark.skipif(shutil.which("zsh") is None, reason="zsh is not installed")
def test_installer_syntax(made, tmp_path):
    z, h = made
    with zipfile.ZipFile(z) as f:
        f.extractall(tmp_path)
    r = subprocess.run(["zsh", "-n", str(tmp_path / h["DIR"] / (h["DIR"] + ".command"))], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_icon_js_is_the_patchers(made):
    _, h = made
    # the code from ObjC.import on, without end-of-line comments (the copy leaves those out)
    body = lambda s: [re.sub(r"\s+// .*$", "", l) for l in s[s.index("ObjC.import"):].strip().splitlines()]
    assert body(h["ICON_JS"]) == body((ROOT / "tools/hxedit_icon.js").read_text())


# Windows: HX Edit is a folder (HX Edit.exe next to res/), the zip holds a .cmd that runs install.ps1, and icon.ps1.
NODE_WIN = r"""
const H = require(process.argv[1]);
const files = [{ path: "res/Helix.sym", bytes: new TextEncoder().encode("sym").buffer },
               { path: "res/hxtra-knobs.json", bytes: new TextEncoder().encode("{}").buffer }];
const md5 = Object.fromEntries(H.NEED_WIN.map((n, i) => [n, i.toString(16).padStart(32, "0")]));
// a folder pick as the browser lists it: the HX Edit folder inside Line6, the uninstaller and other files too
const pick = ["Line6/HX Edit/HX Edit.exe", "Line6/HX Edit/HX Edit Uninstaller.exe", "Line6/HX Edit/res/amp.models"]
  .concat(H.NEED_WIN.slice(1).map((n) => "Line6/HX Edit/" + n))
  .map((p) => ({ webkitRelativePath: p, arrayBuffer: async () => new TextEncoder().encode(p).buffer }));
Promise.all([H.makeZip({ files, md5, version: "3.82.0", layout: "win", name: "LoXtra Edit Floor" }, process.argv[3]).arrayBuffer(),
             H.readPick(pick), H.readPick(pick.slice(1)).then(() => "read", (e) => e.message)]).then(([b, got, noExe]) => {
  require("fs").writeFileSync(process.argv[2], Buffer.from(b));
  console.log(JSON.stringify({ DIR: H.dirName({ name: "LoXtra Edit Floor" }), NEED_WIN: H.NEED_WIN, ICON_PS1: H.ICON_PS1, picked: Object.keys(got).sort(), noExe }));
});
"""


@pytest.fixture(scope="module")
def made_win(tmp_path_factory):
    z = tmp_path_factory.mktemp("hxe-win") / "install.zip"
    r = subprocess.run(["node", "-e", NODE_WIN, str(ROOT / "web/hxedit-web.js"), str(z), EVIL], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return z, json.loads(r.stdout)


def test_win_pick(made_win):
    _, h = made_win
    assert h["picked"] == sorted(h["NEED_WIN"])            # relative to the HX Edit folder, the uninstaller left out
    assert h["noExe"] == "notApp"                           # res/ without HX Edit.exe is no HX Edit


def test_win_zip(made_win):
    z, h = made_win
    d = h["DIR"]
    with zipfile.ZipFile(z) as f:
        assert f.testzip() is None
        names = set(f.namelist())
        assert {f"{d}/{d}.cmd", f"{d}/install.ps1", f"{d}/icon.ps1", f"{d}/files/res/Helix.sym",
                f"{d}/files/res/hxtra-knobs.json"} <= names
        assert not any(n.endswith((".command", "icon.js")) or "/Contents/" in n for n in names)
        cmd, ps1, icon = (f.read(f"{d}/{n}") for n in (f"{d}.cmd", "install.ps1", "icon.ps1"))
    for b in (cmd, ps1, icon):
        b.decode("ascii")                                        # Windows PowerShell 5.1 reads a file without BOM as ANSI
        assert b.count(b"\n") == b.count(b"\r\n")                # CRLF throughout
    assert b'"%~dp0install.ps1"' in cmd and b"-ExecutionPolicy Bypass" in cmd
    script = ps1.decode()
    for i, rel in enumerate(h["NEED_WIN"]):
        assert f"'{rel}' = '{i:032x}'" in script
    assert "HX Edit 3.82.0 and HXtra_v1.hxf__ touch _tmp_hxe-_USER_ _" in script   # the image's name can't break out
    assert '"; touch' not in script and "$USER" not in script and "@@" not in script
    assert f"{hp.ICON_FILE}.ico" in script and "'LoXtra'" in script and hp.WIN_UNINSTALLER in script
    assert f"$name = '{hp.APP_NAME} Floor'" in script and r"Programs\$name" in script    # where hxedit_patch's docs put the copy
    assert "res\\hxtra-knobs.json" in script                                  # hxedit_patch.MARKER: only its own copies are replaced


def test_icon_ps1_is_the_patchers(made_win):
    _, h = made_win
    assert h["ICON_PS1"].replace("\r\n", "\n") == (ROOT / "tools/hxedit_icon.ps1").read_text()


def test_page_has_the_windows_texts_in_every_language():
    page = (ROOT / "web/index.html").read_text()
    keys = ("hxe.dropSubWin", "hxe.notAppTextWin", "hxe.w1", "hxe.w2", "hxe.w3", "hxe.w4", "hxe.winNote", "hxe.note3", "hxe.note4", "hxe.two1", "hxe.two2", "hxe.two3", "hxe.two4")
    for k in keys:
        assert page.count(f'"{k}": ') == 10, k                   # EN and the nine other languages
    assert page.count("(Mac)") == 0 and page.count("（Mac）") == 0  # step 5's title names Windows too


def test_page_names_the_copy_as_the_patcher(monkeypatch):
    page = (ROOT / "web/index.html").read_text()
    for unit in ("HX Stomp", "HX Stomp XL", "Helix Floor"):
        monkeypatch.setattr(hp, "device_name", lambda image: unit)
        assert f'"{hp.copy_name("image.hxf")}"' in page
