"""The examples in README.md run, and each one has its screenshot (run: pytest)"""

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_readme_examples():
    spec = importlib.util.spec_from_file_location("make_screenshots", ROOT / "docs" / "make_screenshots.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    names = mod.main(check=True)  # runs every example, writes nothing

    readme = (ROOT / "README.md").read_text()
    images = set(re.findall(r"\(docs/img/(\w+)\.png\)", readme))
    assert set(names) <= images  # each screenshot is shown in the README (besides others, made by hand)
    missing = [n for n in names if not (ROOT / "docs" / "img" / f"{n}.png").exists()]
    assert not missing, f"run docs/make_screenshots.py, missing: {missing}"
