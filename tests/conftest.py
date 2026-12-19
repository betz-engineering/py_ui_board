import os

import pytest

# run the simulator headless
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")


@pytest.fixture(autouse=True)
def _clean_pv():
    """every test starts without a PV backend, named FakeRecords or CA PVs"""
    from py_ui_board import pv

    def reset():
        pv._reset()
        pv.MockSource.registry.clear()
        pv.CaSource.registry.clear()

    reset()
    yield
    reset()
