"""web/hxedit-web.js, the setup page's HXtra bass Edit step: the zip it offers (readable by unzip and macOS, the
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
               { path: "Contents/Resources/hxtra-knobs.json", bytes: new TextEncoder().encode("{}").buffer }];
const md5 = Object.fromEntries(H.NEED.map((n, i) => [n, i.toString(16).padStart(32, "0")]));
const blob = H.makeZip({ files, md5, version: "3.82" }, process.argv[3]);
blob.arrayBuffer().then((b) => {
  require("fs").writeFileSync(process.argv[2], Buffer.from(b));
  console.log(JSON.stringify({ NAME: H.NAME, DIR: H.DIR, NEED: H.NEED, ICON_JS: H.ICON_JS }));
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
    assert h["DIR"] == "Install " + hp.APP_NAME


def test_zip(made):
    z, h = made
    with zipfile.ZipFile(z) as f:
        assert f.testzip() is None
        infos = {i.filename: i for i in f.infolist()}
        cmd = f'{h["DIR"]}/{h["DIR"]}.command'
        assert (infos[cmd].external_attr >> 16) & 0o777 == 0o755
        assert infos[cmd].date_time[0] >= 2025
        assert f.read(f'{h["DIR"]}/files/Contents/Resources/hxtra-knobs.json') == b"{}"
        assert all(n.startswith(h["DIR"] + "/") for n in infos)
        script = f.read(cmd).decode()
    assert f"{hp.ICON_FILE}.icns" in script and f"bass >/dev/null" in script     # the patcher's icon file and label
    assert '"; touch' not in script and "$USER" not in script                    # the image's name can't break out
    assert "HXtra_v1.hxf__ touch _tmp_hxe-_USER_ _" in script
    for rel in h["NEED"]:
        assert f"'{rel}'" in script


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
