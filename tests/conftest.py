import os

import pytest

# run the simulator headless
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")


@pytest.fixture(autouse=True)
def _clean_pv():
    """every test starts without a PV backend and without named FakeRecords"""
    from py_ui_board import pv

    pv._reset()
    pv.MockSource.registry.clear()
    yield
    pv._reset()
    pv.MockSource.registry.clear()
