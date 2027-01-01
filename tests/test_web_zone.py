"""The setup page builds no firmware on a computer in a Russian time zone; Crimea's zone is Ukraine's. Neither page is in Russian."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parent.parent / "web"
PAGE = (WEB / "index.html").read_text(encoding="utf-8")
CODE = PAGE[PAGE.index("  var RUSSIA = ("):PAGE.index("\n  }\n", PAGE.index("  function inRussia()")) + 5]


def in_russia(zone):
    script = f"const Intl = {{DateTimeFormat: () => ({{resolvedOptions: () => ({{timeZone: {json.dumps(zone)}}})}})}};\n{CODE}\nconsole.log(inRussia())"
    return subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout.strip() == "true"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_only_russias_zones_are_refused():
    assert all(map(in_russia, ("Europe/Moscow", "Europe/Kaliningrad", "Asia/Vladivostok", "Asia/Anadyr")))
    assert not any(map(in_russia, ("Europe/Simferopol", "Europe/Kyiv", "Europe/Kiev", "Europe/Berlin", "UTC", None)))


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_neighbours_build():
    """The zone's name counts, not its clock: Istanbul and Minsk have Moscow's time."""
    assert not any(map(in_russia, ("Europe/Istanbul", "Europe/Minsk", "Europe/Helsinki", "Europe/Chisinau", "Asia/Tbilisi", "Asia/Yerevan", "Asia/Baku",
                                   "Asia/Almaty", "Asia/Tashkent", "Asia/Bishkek", "Asia/Ulaanbaatar", "Asia/Shanghai", "Asia/Tokyo")))


def test_the_list_is_zone_tabs():
    tab = Path("/usr/share/zoneinfo/zone.tab")
    if not tab.exists():
        pytest.skip("no zone.tab")
    rows = [ln.split("\t") for ln in tab.read_text().splitlines() if ln and ln[0] != "#"]
    russia = {r[2] for r in rows if r[0] == "RU"} - {"Europe/Simferopol"}
    assert russia <= set(re.findall(r"\w+/[\w-]+", CODE))


def test_the_build_asks_before_it_starts():
    build = PAGE[PAGE.index("  function buildFirmware(files) {"):]
    assert build.index("inRussia()") < build.index("new Worker(")


@pytest.mark.parametrize("name", ["index.html", "features.html"])
def test_no_page_is_in_russian(name):
    page = (WEB / name).read_text(encoding="utf-8")
    assert '"uk": {' in page and 'uk: "Українська"' in page
    assert '"ru": {' not in page and not re.search(r"\bru: \"", page)
    assert not re.findall(r"\w*[ыэёъЫЭЁЪ]\w*", page)            # letters Ukrainian doesn't have
