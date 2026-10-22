"""Headless tests of the py_ui_board navigation (run: pytest)"""

import time

from py_ui_board import (
    EV,
    Action,
    Edit,
    FakeRecord,
    Gui,
    Home,
    Menu,
    Status,
    Value,
)


class FakeBoard:
    def __init__(self):
        self.ev, self.fb, self.leds = [], None, None

    def get_event_flags(self):
        return self.ev.pop(0) if self.ev else 0

    def send_fb_image(self, fb):
        self.fb = fb

    def set_led(self, a=None, b=None):
        self.leds = (a, b)


Edit.ACCEL_DT = 0  # no encoder acceleration in tests


def make():
    sp = FakeRecord(1.0, "SP", "V", prec=1, lo=0, hi=2, writable=True)
    fired = []
    sub = Menu("Sub", [Edit(sp), Action("Go", lambda: fired.append(1), confirm=True)])
    main = Menu("Main", [Value(FakeRecord(3, "RO")), sub])
    ok = FakeRecord(1)
    home = Home("Home", [Status("ok", ok, goto=sub)], main, cursor_timeout=0.2)
    b = FakeBoard()
    return Gui(b, home), b, sp, fired, ok


def wake(g, b):
    """first input on Home only shows the cursor"""
    run(g, b, EV.ROT_CW, EV.ROT_CCW)
    assert g.home.cursor_visible()


def run(g, b, *evs):
    for e in evs:
        b.ev.append(e)
        g.tick()


def test_navigation_and_edit():
    g, b, sp, fired, ok = make()
    wake(g, b)
    run(g, b, EV.ROT_CW, EV.ENC_S)  # "Menu" row on home
    assert g.screen.title == "Main" and g.screen.sel == 0  # read-only rows get focus too
    run(g, b, EV.ENC_S)  # push on read-only row does nothing
    assert g.screen.title == "Main"
    run(g, b, EV.ROT_CW, EV.ENC_S, EV.ENC_S, EV.ROT_CW, EV.ROT_CW, EV.ROT_CW)
    assert sp.value == 1.0  # not written yet
    run(g, b, EV.ENC_S)
    assert abs(sp.value - 1.3) < 1e-9
    run(g, b, EV.ENC_S, EV.ROT_CW, EV.ENC_L)  # cancel edit with long push
    assert abs(sp.value - 1.3) < 1e-9 and g.screen.title == "Sub"
    run(g, b, EV.ROT_CW, EV.ENC_S)  # Action with confirm
    run(g, b, EV.ENC_S)  # default "No"
    assert fired == []
    run(g, b, EV.ENC_S, EV.ROT_CW, EV.ENC_S)
    assert fired == [1] and g.screen.title == "Sub"
    run(g, b, EV.ROT_CW, EV.ROT_CW, EV.ENC_S)  # "Back" row (last, cursor stops there)
    assert g.screen.title == "Main"
    run(g, b, EV.ENC_S, EV.BACK_S)  # back button -> home
    assert g.screen is g.home and not g.home.cursor_visible()


def test_home_goto():
    g, b, sp, fired, ok = make()
    assert not g.home.cursor_visible()
    run(g, b, EV.ENC_S)  # hidden cursor: push only wakes it up
    assert g.screen is g.home and g.home.cursor_visible()
    run(g, b, EV.ENC_S)  # first home row jumps to Sub
    assert [s.title for s in g.stack] == ["Home", "Sub"]
    run(g, b, EV.ENC_L)  # back returns to home
    assert g.screen is g.home
    time.sleep(0.25)
    assert not g.home.cursor_visible()


def test_clamp_and_leds():
    g, b, sp, fired, ok = make()
    wake(g, b)
    run(g, b, EV.ROT_CW, EV.ENC_S, EV.ROT_CW, EV.ENC_S, EV.ENC_S)
    for _ in range(40):
        run(g, b, EV.ROT_CW)
    run(g, b, EV.ENC_S)
    assert sp.value == 2
    assert b.leds == (2, 2)
    ok.value = 0
    run(g, b, 0)
    assert b.leds == (1, 1)


def test_softioc_record():
    from softioc import builder

    from py_ui_board import source

    builder.SetDeviceName("T")
    r = builder.aOut("AMP", EGU="MV", PREC=2, DRVL=0, DRVH=5, DESC="Amplitude")
    builder.mbbOut("SRC", "Manual", "MRF")
    s = source(r)
    assert (s.label, s.egu, s.prec, s.lo, s.hi, s.writable) == ("Amplitude", "MV", 2, 0, 5, True)
    assert source("T:SRC").enums == ["Manual", "MRF"]
    assert source(builder.aIn("RB")).writable is False


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print(name, "OK")
