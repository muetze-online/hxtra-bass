"""The features page (web/features.html): the README's and docs' links reach its sections, and its demos and icons load."""
import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "web" / "features.html"
URL = "https://muetze-online.github.io/loxtra/web/features.html"


def page():
    return PAGE.read_text()


def ids():
    return set(re.findall(r'\bid="([^"]+)"', page()))


def test_links_to_the_page_reach_a_section():
    docs = [ROOT / "README.md", ROOT / "CONTRIBUTING.md", *(ROOT / "docs").glob("*.md")]
    broken = [f"{d.name}: #{a}" for d in docs for a in re.findall(re.escape(URL) + r"#([\w-]+)", d.read_text())
              if a not in ids()]
    assert not broken


def test_readme_watch_demo_badges_link_to_the_page():
    readme = (ROOT / "README.md").read_text()
    badges = re.findall(r'<a href="([^"]+)"><img src="docs/assets/icons/watch-demo.svg"', readme)
    assert len(badges) == readme.count("watch-demo.svg") > 0
    assert all(b.startswith(URL + "#") for b in badges)
    assert "<details>" not in readme


def test_page_files_exist():
    # Pages publishes docs/assets beside web/, so ../docs/assets resolves there as in a checkout.
    missing = [s for s in re.findall(r'src="([^":]+)"', page()) if not (PAGE.parent / s).resolve().exists()]
    assert not missing


def test_every_demo_has_sized_media():
    # Sized media keep the layout still while the demos load, so an anchor lands on its section.
    demos = re.findall(r'<div class="demos?(?: two)?">(.*?)</div>', page(), re.S)
    assert len(demos) == len(re.findall(r'class="demos?\b', page())) > 0
    for demo in demos:
        media = re.findall(r"<(?:img|video)\s+[^>]*>", demo)
        assert media and all(re.search(r'width="\d+"', m) and re.search(r'height="\d+"', m) for m in media)


def cards():
    """Each feature's id and its section."""
    return re.findall(r'<section class="feat" id="([\w-]+)">(.*?)</section>', page(), re.S)


def test_every_feature_card_ends_with_its_settings():
    assert cards()
    for name, card in cards():
        settings = card.rfind('<h3 class="key" data-i18n="settings">')
        assert settings >= 0 and "<table>" not in card[:settings], name


class _Strings(HTMLParser):
    """Each data-i18n element's inner HTML, and each data-i18n-alt image's alt text."""
    VOID = {"img", "br", "source", "input", "meta", "link"}

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.stack, self.strings = [], {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for e in self.stack:
            e[1].append(self.get_starttag_text())
        if "data-i18n-alt" in a:
            self.strings[a["data-i18n-alt"]] = a["alt"]
        if tag not in self.VOID:
            self.stack.append([a.get("data-i18n"), []])

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        key, inner = self.stack.pop()
        if key:
            self.strings[key] = "".join(inner)
        for e in self.stack:
            e[1].append(f"</{tag}>")

    def handle_data(self, d):
        for e in self.stack:
            e[1].append(d)

    def handle_entityref(self, name):
        self.handle_data(f"&{name};")

    def handle_charref(self, name):
        self.handle_data(f"&#{name};")


def english():
    """Each data-i18n key's English, as the page holds it."""
    body = page().split("<body>")[1].split("<script")[0]
    p = _Strings()
    p.feed(body)
    p.strings["doc.title"] = re.search(r"<title>(.*)</title>", page()).group(1)
    return p.strings


def langs():
    if shutil.which("node") is None:
        pytest.skip("node is needed to parse the page's JavaScript translations")
    source = page().split("// LANGS-BEGIN", 1)[1].split("// LANGS-END", 1)[0]
    result = subprocess.run(
        ["node", "-e", 'const vm = require("vm"), fs = require("fs"); '
         'const context = {}; vm.runInNewContext(fs.readFileSync(0, "utf8"), context); '
         'process.stdout.write(JSON.stringify(context.LANGS));'],
        input=source, text=True, capture_output=True, check=True)
    return json.loads(result.stdout)


def tags(text):
    class Tags(HTMLParser):
        def __init__(self):
            super().__init__()
            self.items = []

        def handle_starttag(self, tag, attrs):
            self.items.append((tag, tuple(sorted(attrs))))

        def handle_endtag(self, tag):
            if tag not in _Strings.VOID:
                self.items.append((f"/{tag}", ()))

    parser = Tags()
    parser.feed(text)
    return parser.items


def pending():
    """The languages whose translation of the page is still to come: they may miss strings, which then show in English."""
    return set(re.search(r"^// LANGS-PENDING:(.*)$", page(), re.M).group(1).split())


def test_every_language_has_every_string_with_the_same_tags():
    en, data = english(), langs()
    names = re.findall(r"(\w+): \"", page().split("var LANG_NAMES = {")[1].split("};")[0])
    assert sorted(data) == sorted(n for n in names if n != "en")
    assert pending() <= set(data)
    for code, strings in data.items():
        missing, extra = set(en) - set(strings), set(strings) - set(en)
        assert not extra and (not missing or code in pending()), f"{code}: keys differ from the page's: {missing | extra}"
        bad = [k for k in strings if tags(strings[k]) != tags(en[k])]
        assert not bad, f"{code}: tags differ in {bad}"


def test_every_card_is_in_the_overview_and_says_its_units():
    overview = page().split('<section id="overview">')[1].split("</section>")[0]
    listed = re.findall(r'<a class="name" href="#([\w-]+)"', overview)
    assert listed == [name for name, _ in cards()]
    for name, card in cards():
        facts = card.split('<div class="facts">')[1].split("<ul")[0]
        assert "<small>HX Stomp</small>" in facts or "<small>Helix Floor</small>" in facts, name


def test_the_index_lists_every_card():
    index = page().split('<nav class="index">')[1].split("</nav>")[0]
    links = re.findall(r'href="#([\w-]+)"', index)
    assert [a for a in links if a in dict(cards())] == [name for name, _ in cards()]


def test_every_link_inside_the_page_has_a_target():
    assert not set(re.findall(r'href=\\?"#([\w-]+)', page())) - ids()


def test_language_names_match_the_setup_page():
    names = lambda html: re.findall(r'(\w+): "([^"]+)"', html.split("var LANG_NAMES = {")[1].split("};")[0])
    assert names(page()) == names((ROOT / "web" / "index.html").read_text())
