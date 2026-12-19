import os

import pytest

# run the simulator headless
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")


@pytest.fixture(autouse=True)
def _clean_fake_records():
    """every test starts with an empty registry of named FakeRecords"""
    from py_ui_board.pv import _fake_records

    _fake_records.clear()
    yield
    _fake_records.clear()
