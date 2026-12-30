"""tools/loxtra_art.py and the logo files it writes."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import loxtra_art  # noqa: E402


def test_the_logo_files_are_the_scripts():
    """A file changed by hand, or the script without a new run: the next run would write the other one over it."""
    files = loxtra_art.files()
    assert len(files) == 5
    for name, body in files.items():
        assert (ROOT / 'docs/assets' / name).read_text() == body, name
