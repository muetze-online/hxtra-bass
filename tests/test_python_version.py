"""Every Python file compiles with the oldest Python the guides name (docs/building.md, QA.md): by the grammar of that version, and,
where the running one is newer, by the f-string rules that Python 3.12 dropped: in a replacement field no quote of the enclosing
string, no backslash, no comment and, in single quotes, no new line. (Four Floor patchers broke them, so no Floor build started on
3.10 or 3.11 from 2026-12-23 to 2026-12-30.) Not covered: modules and functions newer than that version."""
import ast
import io
import re
import subprocess
import sys
import tokenize
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NEW = sys.version_info >= (3, 12)
QUOTE = re.compile(r'[a-zA-Z]*(\'\'\'|"""|\'|")')


def oldest():
    found = {tuple(map(int, m)) for name in ('docs/building.md', 'QA.md')
             for m in re.findall(r'Python (\d+)\.(\d+) or newer', (ROOT / name).read_text())}
    assert len(found) == 1, found
    return found.pop()


def newer_fstrings(text):
    """[(line, what)] of the f-strings in text that need Python 3.12."""
    out, around = [], []                        # around: the quotes of the f-strings the token is in
    for t in tokenize.generate_tokens(io.StringIO(text).readline):
        kind = tokenize.tok_name[t.type]
        if kind in ('FSTRING_END', 'TSTRING_END'):
            around.pop()
            continue
        if kind in ('FSTRING_MIDDLE', 'TSTRING_MIDDLE'):
            continue
        if around:
            if kind in ('FSTRING_START', 'TSTRING_START', 'STRING') and any(q in t.string for q in around):
                out.append((t.start[0], 'the quote of the string around it'))
            elif '\\' in t.string:
                out.append((t.start[0], 'a backslash'))
            elif kind == 'COMMENT':
                out.append((t.start[0], 'a comment'))
            elif kind == 'NL' and len(around[-1]) == 1:
                out.append((t.start[0], 'a new line'))
        if kind in ('FSTRING_START', 'TSTRING_START'):
            around.append(QUOTE.match(t.string)[1])
    return out


CASES = {
    """f'{'a'}'""": 1, """f'{f'{x}'}'""": 1, """f'{f"{'a'}"}'""": 1, r'''f"{'\n'}"''': 1, """f'{\nx}'""": 1, '''f"""{x  # y\n}"""''': 1,
    '''f"{'a'}"''': 0, """f'{f"{x}"}' 'b'""": 0, """f'''{'a'}'''""": 0, r"""f'\n{x}'""": 0, """f'''{\nx}'''""": 0, """f'{x:>9}' + 'a'""": 0,
}


@pytest.mark.skipif(not NEW, reason='this Python refuses them itself')
@pytest.mark.parametrize('text', CASES)
def test_the_rules(text):
    ast.parse(text)
    assert len(newer_fstrings(text)) == CASES[text]


def test_every_file_compiles_with_the_oldest_python():
    names = subprocess.run(['git', 'ls-files', '*.py'], cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    if not names:
        pytest.skip('no git checkout')
    version, bad = oldest(), []
    for name in names:
        if not (ROOT / name).exists():
            continue
        text = (ROOT / name).read_text()
        try:
            ast.parse(text, name, feature_version=version)
        except SyntaxError as e:
            bad.append(f'{name}:{e.lineno}: {e.msg}')
            continue
        if NEW:
            bad += [f'{name}:{line}: {what} in an f-string' for line, what in newer_fstrings(text)]
    assert not bad, '\n'.join(bad)
