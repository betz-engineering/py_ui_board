"""Headless tests of the py_ui_board navigation (run: pytest)"""

import time

from py_ui_board import (
    EV,
    Action,
    Edit,
    FakeRecord,
    Gui,
    Menu,
    Status,
    Value,
)

# encoder input for the FakeBoard queue: one tick clockwise / counter-clockwise
CW, CCW = 1, -1


class FakeBoard:
    """One queue entry per frame: an EV is a button event,
    a plain int moves the absolute encoder counter by that many ticks."""

    def __init__(self):
        self.ev, self.fb, self.leds = [], None, None
        self.enc = 0

    def read_inputs(self):
        ev = self.ev.pop(0) if self.ev else 0
        if not isinstance(ev, EV):  # plain int: number of ticks this frame
            self.enc += ev
            return self.enc, EV(0)
        return self.enc, ev

    def send_fb_image(self, fb):
        self.fb = fb

    def set_led(self, a=None, b=None):
        self.leds = (a, b)


Edit.ACCEL = ()  # no encoder acceleration in tests (except test_acceleration)


def make():
    sp = FakeRecord(1.0, "SP", "V", prec=1, lo=0, hi=2, writable=True)
    fired = []
    sub = Menu("Sub", [Edit(sp), Action("Go", lambda: fired.append(1), confirm=True)])
    main = Menu("Main", [Value(FakeRecord(3, "RO")), sub])
    ok = FakeRecord(1)
    home = Menu("Home", [Status(ok, "ok", goto=sub), main], columns=2, back=False, cursor_timeout=0.2)
    b = FakeBoard()
    return Gui(b, home), b, sp, fired, ok


def wake(g, b):
    """first input on Home only shows the cursor"""
    run(g, b, CW, CCW)
    assert g.home.cursor_visible()


def run(g, b, *evs):
    for e in evs:
        b.ev.append(e)
        g.tick()


def test_failing_input(caplog):
    """a failing Action or write is logged, the GUI keeps running"""
    import logging

    class Disconnected(FakeRecord):
        connected = False

    def boom():
        raise ValueError("boom")

    pv_off = Disconnected(1.0, "Off", writable=True)
    home = Menu(
        "Home",
        [Action("Boom", boom, confirm=True), Action("Reset", lambda: pv_off.set(1)), Edit(pv_off)],
        back=False,
    )
    b = FakeBoard()
    g = Gui(b, home)
    with caplog.at_level(logging.ERROR, logger="py_ui_board.gui"):
        run(g, b, EV.ENC_S, CW, EV.ENC_S)  # Boom, confirm: yes
        assert g.screen is home and "boom" in caplog.text
        run(g, b, CW, EV.ENC_S)  # Reset
        assert "Off is not connected" in caplog.text
        run(g, b, CW, EV.ENC_S, CW, EV.ENC_S)  # edit and write: fails
        assert not home.editing and pv_off.value == 1.0
    run(g, b, CCW, CCW)  # still alive
    assert home.sel == 0


def test_navigation_and_edit():
    g, b, sp, fired, ok = make()
    wake(g, b)
    run(g, b, CW, EV.ENC_S)  # "Main" row on home
    assert g.screen.title == "Main" and g.screen.sel == 0  # read-only rows get focus too
    run(g, b, EV.ENC_S)  # push on read-only row does nothing
    assert g.screen.title == "Main"
    run(g, b, CW, EV.ENC_S, EV.ENC_S, CW, CW, CW)
    assert sp.value == 1.0  # not written yet
    run(g, b, EV.ENC_S)
    assert abs(sp.value - 1.3) < 1e-9
    run(g, b, EV.ENC_S, CW, EV.ENC_L)  # cancel edit with long push
    assert abs(sp.value - 1.3) < 1e-9 and g.screen.title == "Sub"
    run(g, b, CW, EV.ENC_S)  # Action with confirm
    run(g, b, EV.ENC_S)  # default "No"
    assert fired == []
    run(g, b, EV.ENC_S, CW, EV.ENC_S)
    assert fired == [1] and g.screen.title == "Sub"
    run(g, b, CW, CW, EV.ENC_S)  # "Back" row (last, cursor stops there)
    assert g.screen.title == "Main"
    run(g, b, EV.ENC_S, EV.BACK_L)  # long push on back button -> home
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


def test_clamp():
    g, b, sp, fired, ok = make()
    wake(g, b)
    run(g, b, CW, EV.ENC_S, CW, EV.ENC_S, EV.ENC_S)
    for _ in range(40):
        run(g, b, CW)
    run(g, b, EV.ENC_S)
    assert sp.value == 2


def test_leds():
    """LEDs only from leds=, sent when they change"""
    g, b, sp, fired, ok = make()
    run(g, b, 0)
    assert b.leds is None  # no leds=: not touched
    sent = []
    b.set_led = lambda *leds: sent.append(leds)
    g.leds = lambda gui: (2, 2) if ok.value else (1, 1)
    run(g, b, 0, 0)
    ok.value = 0
    run(g, b, 0)
    assert sent == [(2, 2), (1, 1)]


def test_send_only_changes():
    g, b, *_ = make()
    sent = []
    b.send_fb_image = sent.append
    run(g, b, 0, 0, 0)
    assert len(sent) == 1  # unchanged frames are not sent again
    run(g, b, CW)  # cursor appears
    assert len(sent) == 2


def test_multi_tick():
    g, b, sp, fired, ok = make()
    wake(g, b)
    run(g, b, CW, EV.ENC_S)
    assert g.screen.title == "Main" and g.screen.sel == 0
    run(g, b, 2)  # two ticks in one frame
    assert g.screen.sel == 2
    run(g, b, -2)
    assert g.screen.sel == 0


def test_acceleration(monkeypatch):
    g, b, sp, fired, ok = make()
    monkeypatch.setattr(Edit, "ACCEL", ((15, 10),))
    edit = g.home.items[0].goto.items[0]
    t = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: t[0])
    edit.src.lo, edit.src.hi = -1e9, 1e9
    edit.activate(g)
    edit.adjust(1)  # first tick: never accelerated
    assert abs(edit.edit_value - 1.1) < 1e-9
    t[0] += 0.04
    edit.adjust(1)  # 25 ticks/s raw, smoothed 12.5: below the threshold
    assert abs(edit.edit_value - 1.2) < 1e-9
    t[0] += 0.04
    edit.adjust(2)  # 50 ticks/s -> smoothed 31: 10x
    assert abs(edit.edit_value - 3.2) < 1e-9
    t[0] += 1.0
    edit.adjust(1)  # after a pause: 1x again
    assert abs(edit.edit_value - 3.3) < 1e-9


def test_short_two_column_menu():
    """fewer items than screen rows: each item is drawn only once"""
    items = [Value(FakeRecord(i, f"item{i}")) for i in range(4)]
    m = Menu("Short", items, columns=2)  # 4 items + Back: first column full (4 rows), Back right
    drawn = []
    for it in m.items:
        it.draw = lambda cv, x, y, w, h, sel, ed, it=it: drawn.append((it.label, x, y))
    g, b, *_ = make()
    m.draw(g.cv, g)
    labels = [d[0] for d in drawn]
    assert sorted(labels) == sorted(it.label for it in m.items)  # no duplicates
    xs = {label: x for label, x, y in drawn}
    assert len({xs[f"item{i}"] for i in range(4)}) == 1  # first column filled completely
    assert xs["Back"] > xs["item0"]


def test_two_column_pages():
    """> 1 column: page based, the cursor flips pages, columns never scroll separately"""
    items = [Value(FakeRecord(i, f"item{i}")) for i in range(10)]
    m = Menu("Paged", items, columns=2)  # 10 items + Back, 8 per page -> 2 pages
    assert (m.pages, m.page) == (2, 0)
    drawn = []
    for it in m.items:
        it.draw = lambda cv, x, y, w, h, sel, ed, it=it: drawn.append(it.label)
    g, b, *_ = make()
    m.draw(g.cv, g)
    assert drawn == [f"item{i}" for i in range(8)]  # first page: items 0..7 only
    m.handle(g, EV(0), 8)  # past the last item of page 1
    assert m.page == 1
    drawn.clear()
    m.draw(g.cv, g)
    assert drawn == ["item8", "item9", "Back"]
    m.handle(g, EV(0), -1)
    assert m.page == 0


def test_row_span():
    """an item with row_span=2 takes 2 rows: in pages, in the scrolled list, for the cursor"""
    import pytest

    def menu(n_before, columns=1):
        tall = Value(FakeRecord(0, "tall"))
        tall.row_span = 2
        return Menu("Span", [*(Value(FakeRecord(i, f"r{i}")) for i in range(n_before)), tall], columns=columns), tall

    m, tall = menu(3, columns=2)  # rows 0..2, tall doesn't fit into row 3: next column
    assert m.layout[3] == (0, 1, 0, 2) and m.layout[4][:3] == (0, 1, 2)  # Back below it
    m, tall = menu(2, columns=2)
    assert m.layout[2] == (0, 0, 2, 2) and m.layout[3][:3] == (0, 1, 0)  # fits: rows 2..3

    m, tall = menu(4)  # one column: r0..r3, tall in rows 4..5, Back in 6
    drawn = {}
    for it in m.items:
        it.draw = lambda cv, x, y, w, h, sel, ed, it=it: drawn.__setitem__(it.label, (y, h))
    g, b, *_ = make()
    m.sel = 4  # the tall one: scrolled until it's completely on the screen
    m.draw(g.cv, g)
    assert m.top_row == 2 and drawn["tall"] == (Menu.TITLE_H + 2 * Menu.ROW_H, 2 * Menu.ROW_H)
    assert set(drawn) == {"r2", "r3", "tall"}
    m.sel = 0
    drawn.clear()
    m.draw(g.cv, g)  # back up
    assert m.top_row == 0 and set(drawn) == {"r0", "r1", "r2", "r3"}  # tall doesn't fit completely: not drawn

    big = Value(FakeRecord(0))
    big.row_span = 5
    with pytest.raises(ValueError, match="row_span"):
        _ = Menu("Big", [big]).layout


def test_side_column():
    """Menu(side=[...]): a fixed column on the right, the list scrolls on the left"""
    import pytest

    from py_ui_board import Help
    from py_ui_board.gfx import W

    rows = [Value(FakeRecord(i, f"r{i}"), desc=f"help {i}") for i in range(6)]
    plot = Value(FakeRecord(0, "plot"))
    m = Menu("Side", rows, side=[plot, Help(row_span=3)], side_width=100)
    drawn = {}
    for it in [*m.items, plot]:
        it.draw = lambda cv, x, y, w, h, sel, ed, it=it: drawn.__setitem__(it.label, (x, w, h))
    g, b, *_ = make()
    m.draw(g.cv, g)
    assert drawn["plot"] == (W - 100, 100, Menu.ROW_H)  # fixed, on the right
    assert drawn["r0"][0] + drawn["r0"][1] < W - 100  # the list left of it
    m.handle(g, EV(0), 5)  # scroll down: the side column stays
    drawn.clear()
    m.draw(g.cv, g)
    assert "r0" not in drawn and drawn["plot"] == (W - 100, 100, Menu.ROW_H)
    assert m.side[1].context is m.items[5] and m.title_info() == ""  # Help: desc of the selection, not in the title

    def help_text(help_item, selected):
        cv = g.cv
        cv.clear()
        help_item.context = selected
        help_item.draw(cv, 0, 0, 100, 39, False, False)
        return any(cv.surf.get_at((x, y))[0] for x in range(100) for y in range(39))

    assert help_text(Help(), rows[0]) and not help_text(Help(), Value(FakeRecord(0)))  # no desc: nothing
    assert Menu("No help", rows, side=[Value(FakeRecord(0))]).title_info() == "help 0"  # desc stays in the title

    with pytest.raises(ValueError, match="columns=1"):
        Menu("Cols", rows, columns=2, side=[Help()])
    with pytest.raises(ValueError, match="more than"):
        Menu("Full", rows, side=[Help(), Value(FakeRecord(0))])


def test_column_break():
    from py_ui_board import ColumnBreak

    a = [Value(FakeRecord(i, f"a{i}")) for i in range(2)]
    b = [Value(FakeRecord(i, f"b{i}")) for i in range(5)]
    m = Menu("Breaks", [*a, ColumnBreak(), *b], columns=2)
    s = {it.label: m.layout[i][:3] for i, it in enumerate(m.items) if m.layout[i]}
    assert s["a0"] == (0, 0, 0) and s["a1"] == (0, 0, 1)  # page, column, row
    assert s["b0"] == (0, 1, 0) and s["b3"] == (0, 1, 3)  # break: next column
    assert s["b4"] == (1, 0, 0) and s["Back"] == (1, 0, 1)  # column full: next page
    assert m.pages == 2
    m.sel = m.items.index(b[4])
    assert m.page == 1
    # the cursor skips the break
    m.sel = 1
    g, *_ = make()
    m.handle(g, EV(0), 1)
    assert m.items[m.sel] is b[0]
    # single column: breaks are dropped
    assert not any(isinstance(i, ColumnBreak) for i in Menu("x", [*a, ColumnBreak(), *b]).items)


def test_permit():
    from py_ui_board import Permit

    ok = FakeRecord(1)
    p = Permit(ok, "Fast")  # circle only
    assert not p.selectable and not p.has_latch and p.latched() is None

    latch = FakeRecord(0)
    p = Permit(ok, "Fast", latched=latch, software_latch=True)  # latched ignored
    assert p.selectable and p.permit() and p.latched()
    ok.value = 0
    assert not p.permit() and not p.latched()
    ok.value = 1
    assert p.permit() and not p.latched()  # latch stays tripped
    p.activate(None)
    assert p.latched()

    resets = []
    p = Permit(ok, "Fast", latched=latch, reset=lambda: resets.append(1))
    assert p.selectable and not p.latched()
    p.activate(None)
    assert resets == [1]
    assert not Permit(ok, "RO", latched=latch).selectable  # display only

    g, *_ = make()
    p.draw(g.cv, 0, 12, 120, 13, True, False)  # smoke test
    Permit(ok, "RO").draw(g.cv, 0, 12, 120, 13, False, False)


def test_logview_scroll_and_level():
    import logging

    from py_ui_board import LogDetail, LogHandler, LogView

    h = LogHandler()
    lg = logging.getLogger("test_logview")
    lg.propagate = False
    lg.setLevel(logging.DEBUG)
    lg.addHandler(h)
    v = LogView("Log", handler=h)
    for i in range(10):
        lg.info("msg %d", i)
    g, *_ = make()

    def shown():
        start, end, cur = v._view(v.lines())
        return [r.getMessage() for r in v.lines()[start:end]]

    def sel():
        r = v.selected()
        return r.getMessage() if r else None

    assert v.live and shown() == [f"msg {i}" for i in range(5, 10)] and sel() == "msg 9"
    v.handle(g, EV(0), -3)  # cursor up, view unchanged
    assert not v.live and sel() == "msg 6" and shown()[-1] == "msg 9"
    lg.info("msg 10")
    assert shown()[-1] == "msg 9" and sel() == "msg 6"  # no auto-scroll
    v.handle(g, EV(0), -2)  # past the top line: filter
    assert v.cur == LogView.FILTER and sel() is None and shown()[0] == "msg 5"
    v.handle(g, EV(0), -3)  # further back: scrolls, cursor stays on the filter
    assert v.cur == LogView.FILTER and shown()[0] == "msg 2"
    v.handle(g, EV(0), -10)
    assert shown()[0] == "msg 0"  # top is clamped
    v.handle(g, EV(0), 1)
    assert sel() == "msg 0"
    v.handle(g, EV(0), 100)  # down to the newest entry: live again
    assert v.live and sel() == "msg 10"
    lg.info("msg 11")
    assert sel() == "msg 11" and shown()[-1] == "msg 11"

    # push on a line: detail page, push returns
    g.push(v)
    v.handle(g, EV.ENC_S, 0)
    assert isinstance(g.screen, LogDetail) and g.screen.record.getMessage() == "msg 11"
    d = g.screen
    d.draw(g.cv, g)
    d.handle(g, EV(0), -1)  # short message: scrolling back continues with the previous entry
    assert d.record.getMessage() == "msg 10" and sel() == "msg 10"
    d.handle(g, EV(0), -3)
    assert d.record.getMessage() == "msg 7" and sel() == "msg 7"
    d.handle(g, EV(0), 4)
    assert d.record.getMessage() == "msg 11" and v.live  # newest entry: list is live again
    d.handle(g, EV(0), 1)  # nothing newer: stays
    assert d.record.getMessage() == "msg 11"
    d.handle(g, EV.ENC_S, 0)
    assert g.screen is v

    # level filter: push = edit, turn = change, long push = cancel, push = apply
    v.handle(g, EV(0), -5)
    assert v.cur == LogView.FILTER
    v.handle(g, EV.ENC_S, 0)
    assert v.edit_level == logging.INFO
    v.handle(g, EV(0), 1)
    assert v.edit_level == logging.WARNING and v.level == logging.INFO
    assert v.handle(g, EV.ENC_L, 0) is True and v.edit_level is None and v.level == logging.INFO
    v.handle(g, EV.ENC_S, 0)
    v.handle(g, EV(0), 1)
    v.handle(g, EV.ENC_S, 0)
    assert v.level == logging.WARNING and v.edit_level is None and v.live
    v.draw(g.cv, g)  # smoke test

    # live mode: the cursor hides after cursor_timeout, the first input only shows it
    v._t_input -= 10
    assert not v.cursor_visible()
    v.handle(g, EV.ENC_S, 0)
    assert v.cursor_visible() and g.screen is v  # no detail page opened
    v.handle(g, EV(0), -1)
    v._t_input -= 10
    assert v.cursor_visible()  # not live: cursor stays


def test_wrap_text():
    from py_ui_board import Canvas

    cv = Canvas()
    msg = "LMX2594_DAC: Changing Reg 0x2c from 0x01 to 0x03. Fix the .tcs! " + "x" * 80
    lines = cv.wrap_text(msg, 120, cv.small)
    assert len(lines) > 2 and all(cv.text_width(s, cv.small) <= 120 for s in lines)
    assert "".join(lines).replace(" ", "") == msg.replace(" ", "")


def test_antialiased_shape_cache():
    from py_ui_board import Canvas

    cv = Canvas()
    cv.rect(0, 0, 50, 13, 15, fill=False, radius=2)
    cv.rect(10, 20, 50, 13, 8, fill=False, radius=2)  # same shape, other place / colour
    assert len(cv._shape_cache) == 1
    assert cv.surf.get_at((25, 0))[0] == 255  # straight edge stays sharp
    assert 0 < cv.surf.get_at((0, 0))[0] < 255  # corner is antialiased


def test_antialiased_edge_coverage():
    """an edge pixel gets its coverage once (was squared: too dark)"""
    from py_ui_board import Canvas

    cv = Canvas()
    cv.rect(10, 10, 40, 13, 15, fill=False, radius=3)
    assert 110 < cv.surf.get_at((11, 10))[0] < 145  # ~half covered: ~128, was 63


def test_invert_rect():
    """rect(invert=True): c -> 15 - c below the shape, antialiased edges"""
    from py_ui_board import Canvas

    def px(cv, x, y):
        return cv.surf.get_at((x, y))[0] // 17

    cv = Canvas()
    cv.clear(2)
    cv.rect(128, 0, 128, 64, 13)  # left half dark, right half bright
    cv.rect(100, 10, 56, 20, radius=4, invert=True)
    assert (px(cv, 110, 20), px(cv, 140, 20)) == (13, 2)  # inside: inverted
    assert (px(cv, 99, 20), px(cv, 156, 20), px(cv, 110, 30)) == (2, 13, 2)  # outside: unchanged
    assert px(cv, 100, 10) == 2  # corner cut off by the rounding: unchanged
    assert 2 < px(cv, 101, 11) < 13  # partly covered: partly inverted

    cv.clear(5)
    cv.rect(10, 10, 20, 8, invert=True)
    cv.rect(10, 10, 20, 8, invert=True)  # sharp rect twice: back to the original
    assert {px(cv, x, y) for x in range(8, 32) for y in range(8, 20)} == {5}

    cv.clear(0)
    cv.rect(10, 10, 30, 10, fill=False, invert=True)  # outline only
    assert (px(cv, 20, 10), px(cv, 20, 15)) == (15, 0)

    cv.clear(0)
    cv.clip((0, 0, 20, 64))
    cv.rect(10, 10, 20, 8, invert=True)  # respects the clip
    cv.clip(None)
    assert (px(cv, 15, 12), px(cv, 25, 12)) == (15, 0)
    cv.rect(250, 60, 20, 10, invert=True)  # partly outside the screen
    assert px(cv, 255, 63) == 15


def test_fmt_bytes():
    from py_ui_board import fmt_bytes

    K, M, G = 2**10, 2**20, 2**30
    cases = {0: "0 B", 512: "512 B", 980 * K: "980 KiB", 65.2 * M: "65 MiB", 3.4 * G: "3.4 GiB", 20.8e9: "19 GiB"}
    cases.update({9.96 * M: "10 MiB", 999.6 * M: "1.0 GiB", 1010 * M: "1.0 GiB", None: "---"})  # unit boundaries
    assert {v: fmt_bytes(v) for v in cases} == cases


def test_enabled():
    """enabled=False: dimmed, no push, no goto, no dotted underline"""
    from py_ui_board import Action, Canvas, Check

    on = FakeRecord(1)
    sp = FakeRecord(1.0, "SP", prec=1, writable=True)
    sub = Menu("Sub", [])
    e = Edit(sp, enabled=on)
    rows = [e, Check(FakeRecord(0, writable=True), "c", toggle=True, enabled=False), Value(sp, goto=sub, enabled=on)]
    rows.append(Action("Go", lambda: None, enabled=lambda: on.value))
    assert all(r.clickable for r in rows[::2]) and not rows[1].clickable
    on.value = 0  # dynamic
    assert not any(r.clickable for r in rows) and e.fg(True) == e.DIM

    home = Menu("Home", rows, back=False)
    b = FakeBoard()
    g = Gui(b, home)
    run(g, b, EV.ENC_S)  # push on the disabled Edit: nothing
    assert not home.editing
    run(g, b, CW, CW, EV.ENC_S)  # disabled goto
    assert g.screen is home

    def underline(item):
        cv = Canvas()
        item.draw(cv, 0, 0, 200, 13, False, False)
        return any(cv.surf.get_at((x, 11))[0] for x in range(150, 200))

    assert not underline(e)
    on.value = 1
    assert underline(e)


def test_ip_edit(monkeypatch):
    from py_ui_board import Canvas, FuncSource, IpEdit

    monkeypatch.setattr(IpEdit, "ACCEL", ())  # one step per frame would be fast turning
    cfg = {"ip": "192.168.1.3/24"}
    ip = IpEdit(FuncSource(lambda: cfg["ip"], lambda v: cfg.update(ip=v)), "IP")
    gw = IpEdit(FakeRecord("10.0.0.1", writable=True), "Gateway", prefix=False)
    home = Menu("Net", [ip, gw], back=False)
    b = FakeBoard()
    g = Gui(b, home)
    run(g, b, EV.ENC_S)  # edit, field 0
    assert home.editing and (ip.field, ip.edit_value) == (0, [192, 168, 1, 3, 24])
    run(g, b, CCW, EV.ENC_S, EV.ENC_S, CW, CW, EV.ENC_S)  # 191, next, next, 1 -> 3, next
    assert home.editing and (ip.field, ip.edit_value) == (3, [191, 168, 3, 3, 24])
    run(g, b, EV.ENC_S, -10)  # prefix, clamped to 0 .. 32 (the field to the end, the prefix)
    assert ip.edit_value[4] == 14 and cfg["ip"] == "192.168.1.3/24"  # not written yet
    run(g, b, EV.ENC_S)  # last field: written
    assert not home.editing and cfg["ip"] == "191.168.3.3/14" and ip.field == 0

    run(g, b, EV.ENC_S, CW, EV.ENC_L)  # cancelled
    assert not home.editing and cfg["ip"] == "191.168.3.3/14"
    ip.activate(None)
    ip.field = 0
    ip.adjust(100)
    assert ip.edit_value[0] == 255  # clamped
    ip.cancel()

    gw.activate(None)  # no prefix: 4 fields
    for _ in range(3):
        assert gw.commit() is True
    assert gw.commit() is None and gw.out.get() == "10.0.0.1"

    assert (ip.parse("1.2.3.4"), ip.parse("1.2.3/24"), ip.parse("1.2.3.256/24"), ip.parse("")) == (
        [1, 2, 3, 4, 32],
        None,
        None,
        None,
    )
    bad = IpEdit(FakeRecord("dhcp", writable=True))
    assert bad.activate(None) and bad.edit_value == [0, 0, 0, 0, 24]  # no address: start from zeros

    def lit(editing):
        """x of the lit pixels right of the label, underline row separately"""
        cv = Canvas()
        ip.edit_value, ip.field = [192, 168, 1, 3, 24], 1
        cfg["ip"] = "192.168.1.3/24"
        ip.draw(cv, 0, 0, 252, 13, False, editing)
        text = [x for x in range(40, 252) for y in range(10) if cv.surf.get_at((x, y))[0]]
        return min(text), any(cv.surf.get_at((x, 11))[0] for x in range(40, 252))

    assert lit(False) == (252 - 72, False)  # "192.168.1.3/24", no dotted underline
    assert lit(True)[0] >= 252 - 72 - 16  # arrows around one field only (2 x 8 px)


def test_status():
    from py_ui_board import Status

    ok = FakeRecord(1)
    s = Status(ok, "Ref")
    assert s.state() == "\uf00c OK" and not s.clickable  # default; a push only does goto
    ok.value = 0
    assert s.state() == "\uf00d FAIL"
    ok.value = None
    assert s.state() == "---"
    assert Status(ok, goto=Menu("Details", [])).clickable

    psu = FakeRecord(2)
    p = Status(psu, states=["\uf00d FAULT", "\uf00c OK", "\uf071 DEGRADED"])  # list: index = value
    assert p.state() == "\uf071 DEGRADED"
    psu.value = 7
    assert p.state() == "7"  # not covered: the value itself
    link = FakeRecord("no-ip")
    assert Status(link, states={"up": "\uf00c UP", "no-ip": "\uf071 NO IP"}).state() == "\uf071 NO IP"
    link.value = "down"
    assert Status(link, states={"up": "\uf00c UP"}).state() == "down"
    assert Status(FakeRecord(0.95), states=lambda v: "high" if v > 0.9 else "low").state() == "high"
    assert Status(FakeRecord(1), states=lambda v: 1 / 0).state() == "1"  # failing function: the value


def test_text_icon():
    """a Font Awesome code point as first character is drawn with the icon font"""
    from py_ui_board import Canvas

    cv = Canvas()
    iw = cv.icon_width("\uf00c")
    assert cv.text_width("\uf00c OK") == iw + cv.text_width(" OK")
    assert cv.text_width("OK \uf00c") == cv.font.size("OK \uf00c")[0]  # only the first character
    w = cv.text(0, 0, "\uf00c OK", align="right", width=100, height=13)
    lit = [x for x in range(100) for y in range(13) if cv.surf.get_at((x, y))[0]]
    assert w == iw + cv.text_width(" OK") and min(lit) == 100 - w and max(lit) < 100
    icon = Canvas()
    icon.icon(100 - w, 0, "\uf00c", height=13)
    box = [(x, y) for x in range(100 - w, 100 - w + iw) for y in range(13)]
    assert all(cv.surf.get_at(p) == icon.surf.get_at(p) for p in box)  # the same as cv.icon()


def test_icon_column():
    """Menu(icon_column=True): labels with and without icon start at the same x"""
    from py_ui_board import Action, Canvas, Text

    slot = Menu.ICON_SLOT
    for item, text in (
        (Text("\uf0e7 Power"), "Power"),
        (Text("Firmware"), "Firmware"),
        (Action("Reboot", None), "Reboot"),
    ):
        item.icon_slot = slot
        drawn, plain = Canvas(), Canvas()
        item.draw(drawn, 0, 0, 200, 13, False, False)
        plain.text(slot, 0, text, height=13)
        text_px = [(x, y) for x in range(slot, 200) for y in range(13)]
        assert all(drawn.surf.get_at(p) == plain.surf.get_at(p) for p in text_px), text  # text right of the column

    rows = [Text("a"), Action("b", None)]
    for icon_column, expected in ((True, slot), (False, 0)):  # Menu sets the column on its rows
        Gui(FakeBoard(), Menu("M", rows, icon_column=icon_column)).tick()
        assert [r.icon_slot for r in rows] == [expected] * 2


def test_unit_spacing():
    """a space between value and unit, except for angles"""
    texts = [Value(FakeRecord(12.43, egu=u, prec=1)).value_text() for u in ("°", "°C", "MV", "")]
    assert texts == ["12.4°", "12.4 °C", "12.4 MV", "12.4"]


def test_bar():
    from py_ui_board import Bar, Canvas, fmt_bytes

    used, mem_max = FakeRecord(3.4 * 2**30), FakeRecord(20 * 2**30)
    b = Bar(used, label="RAM", hi=mem_max, fmt=fmt_bytes)  # dynamic limit
    assert (b.label, b.limits(), b.value_text()) == ("RAM", (0, 20 * 2**30), "3.4 GiB")
    assert abs(b.fraction() - 0.17) < 1e-9
    mem_max.value = 6.8 * 2**30
    assert b.fraction() == 0.5
    assert Bar(FakeRecord(7.0), lo=5, hi=10).fraction() == 0.4  # static limits
    assert Bar(FakeRecord(12), hi=10).fraction() == 1.0  # clamped
    assert Bar(FakeRecord(-1), hi=10).fraction() == 0.0
    pv_lim = FakeRecord(2.5, LOPR=0, HOPR=5)  # limits of the PV
    assert (Bar(pv_lim).limits(), Bar(pv_lim).fraction()) == ((0, 5), 0.5)
    for no_range in (Bar(FakeRecord(1)), Bar(FakeRecord(1), lo=2, hi=2), Bar(FakeRecord(None), hi=10)):
        assert no_range.fraction() is None  # no hi / hi <= lo / no value: empty bar
    mem_max.value = None
    assert b.fraction() is None  # dynamic limit not available

    # drawn: text dark on the filled part, bright on the empty part
    mem_max.value = 6.8 * 2**30
    cv = Canvas()
    b.draw(cv, 0, 0, 256, 13, False, False)
    bx = 128  # bar on the right half
    assert cv.surf.get_at((bx + 2, 6))[0] == 255  # left end of the fill: inverted background
    assert cv.surf.get_at((250, 6))[0] == 0  # right end: empty
    filled = [cv.surf.get_at((x, y))[0] for x in range(bx + 2, bx + 64) for y in range(3, 10)]
    empty = [cv.surf.get_at((x, y))[0] for x in range(bx + 64, 254) for y in range(3, 10)]
    assert min(filled) == 0 and max(empty) == 255  # the text, split at the fill edge


def test_title_info():
    """title bar: clock while the cursor is hidden, else the selected row's desc"""
    import re

    from py_ui_board import Check, Permit, Text, pv
    from py_ui_board.pv import DESC_CHARS

    pv.use("mock")
    long_desc = "Some very long EPICS description of this record"  # > DESC_CHARS
    FakeRecord(1.0, name="TITLE:AMP", DESC=long_desc, EGU="MV")
    FakeRecord(1.0, name="TITLE:SP", DESC="Set-point", writable=True)
    v = Value("TITLE:AMP")
    assert v.label == long_desc and v.desc == long_desc[:DESC_CHARS]  # DESC: full label, clipped desc
    assert Value("TITLE:AMP", desc="help").desc == "help"
    assert Value("TITLE:AMP", desc="").desc == ""  # suppress the DESC
    assert Value(FakeRecord(1, "plain")).desc == ""
    assert Edit("TITLE:SP", rbv_pv=FakeRecord(1, "RBV")).desc == "Set-point"  # from the set-point
    assert Text("IP", lambda: "x", desc="IP address").desc == "IP address"
    assert Check(FakeRecord(1), "c", desc="d").desc == "d"
    assert Permit(FakeRecord(1), "p", desc="d").desc == "d"
    assert Action("Go", print, desc="d").desc == "d"

    clock = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")
    items = [v] + [Value(FakeRecord(i, f"v{i}"), desc=f"help {i}") for i in range(8)]
    items.insert(2, Value(FakeRecord(0, "no help")))
    home = Menu("Home", items, columns=2, back=False, cursor_timeout=0.2)
    b = FakeBoard()
    g = Gui(b, home)
    run(g, b, 0)
    assert clock.fullmatch(home.title_info())  # cursor hidden: clock
    assert home.pages == 2
    wake(g, b)
    assert home.title_info() == long_desc[:DESC_CHARS]
    run(g, b, CW)
    assert home.title_info() == "help 0"
    run(g, b, CW)
    assert clock.fullmatch(home.title_info())  # row without help text: clock
    time.sleep(0.25)
    assert clock.fullmatch(home.title_info())  # back to the clock
    sub = Menu("Sub", [Value(FakeRecord(0, "no help"))])
    assert sub.title_info() == ""  # no cursor_timeout: no clock


def test_rbv_pv():
    """src is written, the read-back rbv_pv is shown"""
    from py_ui_board import Check, Permit

    rbv = FakeRecord(1.23, "Amp RBV", "MV", prec=2)
    sp = FakeRecord(1.0, "Amp SP", "MV", prec=1, lo=0, hi=2, writable=True)
    e = Edit(sp, rbv_pv=rbv)
    assert e.label == "Amp RBV" and e.step == 0.1  # label of the read-back, step from the set-point's PREC
    assert e.activate(None) and e.edit_value == 1.0  # starts from the set-point
    for _ in range(15):
        e.adjust(1)  # clamped to the set-point's limits
    e.commit()
    assert (sp.value, rbv.value) == (2, 1.23)
    assert not Edit(FakeRecord(None, writable=True), rbv_pv=rbv).activate(None)  # no value yet: no edit

    mode_rbv = FakeRecord(0, "Mode")
    mode = FakeRecord(0, enums=["A", "B", "C"], writable=True)
    e3 = Edit(mode, rbv_pv=mode_rbv)
    e3.activate(None)
    e3.adjust(-1)  # enums of the set-point, wraps around
    e3.commit()
    assert mode.value == 2

    loop_rbv, loop = FakeRecord(1, "Loop"), FakeRecord(1, writable=True)
    c = Check(loop, rbv_pv=loop_rbv)  # implies toggle
    assert c.selectable
    c.activate(None)
    assert (loop.value, loop_rbv.value) == (0, 1)  # inverted read-back -> set-point
    assert not Check(FakeRecord(0), rbv_pv=loop_rbv).selectable  # read-only set-point

    reset = FakeRecord(0, writable=True)
    p = Permit(FakeRecord(1), "Fast", latched=FakeRecord(0), output_pv=reset)
    assert p.selectable
    p.activate(None)
    assert reset.value == 1


def test_use_rbv():
    """use_rbv=True: src is the set-point PV, the row shows src + ":RBV" """
    import pytest

    from py_ui_board import Check, pv

    pv.use("mock")
    sp = FakeRecord(1.0, name="R:amp", DESC="Amp SP", EGU="MV", PREC=1, DRVL=0, DRVH=2, writable=True)
    rbv = FakeRecord(1.23, name="R:amp:RBV", DESC="Amp", EGU="MV", PREC=2)
    e = Edit("R:amp", use_rbv=True)
    assert (e.label, e.value_text(), e.step) == ("Amp", "1.23 MV", 0.1)  # read-back shown, step of the set-point
    assert e.activate(None) and e.edit_value == 1.0  # starts from the set-point
    e.adjust(3)
    e.commit()
    assert (sp.value, rbv.value) == (1.3, 1.23)

    loop = FakeRecord(1, name="R:loop", writable=True)
    FakeRecord(1, name="R:loop:RBV", DESC="Loop")
    c = Check("R:loop", use_rbv=True)
    assert c.label == "Loop" and c.selectable  # implies toggle
    c.activate(None)
    assert loop.value == 0
    plain = Edit("R:amp")  # use_rbv=False: shows and writes src
    assert plain.src is plain.out is sp
    FakeRecord(1.31, name="R:amp_mon", DESC="Amp monitor")
    assert Edit("R:amp", use_rbv=True, rbv_pv="R:amp_mon").label == "Amp monitor"  # rbv_pv wins

    with pytest.raises(TypeError, match="PV name"):
        Check(lambda: 1, use_rbv=True)
    with pytest.raises(KeyError):
        Edit("R:phs", use_rbv=True)  # no R:phs:RBV


def test_named_fake_record():
    """named FakeRecords are found by name, like real records (mockups)"""
    import pytest

    from py_ui_board import MockSource, pv, source

    pv.use("mock")
    amp = FakeRecord(1.5, name="MOCK:AMP", DESC="Amplitude", EGU="MV", PREC=3, DRVL=0, DRVH=5, writable=True)
    FakeRecord(0, name="MOCK:LOOP", ZNAM="Open", ONAM="Closed")
    FakeRecord(2, name="MOCK:SRC", ZRST="A", TWST="C", egu="x")  # lower case overrides
    assert FakeRecord is MockSource and MockSource.registry["MOCK:AMP"] is amp
    with pytest.raises(KeyError):
        source("MOCK:NOPE")
    s = source("MOCK:AMP")
    assert (s.label, s.egu, s.prec, s.lo, s.hi, s.writable) == ("Amplitude", "MV", 3, 0, 5, True)
    assert source("MOCK:LOOP").text() == "Open"
    assert source("MOCK:LOOP").writable is False
    src = source("MOCK:SRC")
    assert (src.enums, src.egu, src.text()) == (["A", "1", "C"], "x", "C")
    assert FakeRecord(0, name="MOCK:NODESC").label == "MOCK:NODESC"
    # value is shared, metadata overrides stay local
    v = source("MOCK:AMP", label="Amp")
    v.set(2.5)
    assert amp.get() == source("MOCK:AMP").get() == 2.5
    assert (v.label, source("MOCK:AMP").label, amp.label) == ("Amp", "Amplitude", "Amplitude")
    with pytest.raises(ValueError):
        FakeRecord(0, name="MOCK:AMP")
    with pytest.raises(TypeError):
        FakeRecord(0, lable="typo")


def test_override_metadata():
    """user overrides survive metadata updates of the backend (e.g. CA connect)"""
    import pytest

    from py_ui_board import pv, source

    pv.use("mock")
    rec = FakeRecord(1.0, name="OV:A", DESC="Amplitude", EGU="MV", PREC=3)
    s = source("OV:A", label="Amp", prec=1, desc="")
    assert source("OV:A") is rec  # no overrides: the Source itself
    rec.label, rec.desc, rec.egu, rec.prec = "Amplitude new", "new desc", "kV", 4  # backend update
    assert (s.label, s.desc, s.egu, s.prec) == ("Amp", "", "kV", 1)
    assert (rec.label, s.get()) == ("Amplitude new", 1.0)  # Source not changed, value shared
    assert s.text() == "1.0"  # formatted with the overridden prec
    with pytest.raises(TypeError, match="read only"):
        s.set(2)
    w = source(rec, writable=True)  # writable override (e.g. a sub record)
    w.set(2.0)
    assert rec.get() == 2.0
    with pytest.raises(TypeError, match="lable"):
        source("OV:A", lable="typo")


def test_late_metadata():
    """items read label / desc / step / selectable from the Source when needed:
    a CA channel delivers its metadata only after the menus are built"""
    from py_ui_board import Check, Status

    late, out = FakeRecord(1.0, "late"), FakeRecord(1.0)
    v, e = Value(late), Edit(out, rbv_pv=late)
    s, c = Status(late, label="mine"), Check(out, rbv_pv=late)
    assert (v.label, v.desc, e.desc, e.step, c.selectable) == ("late", "", "", 1, False)
    late.label, late.desc = "Amplitude", "RF amplitude"  # like a CA channel connecting
    out.desc, out.prec, out.writable = "Set-point", 2, True
    assert (v.label, v.desc, e.label, e.step, c.selectable) == ("Amplitude", "RF amplitude", "Amplitude", 0.01, True)
    assert s.label == "mine"  # override kept
    late.desc = ""
    assert e.desc == "Set-point"  # from the set-point, if the read-back has none
    assert Edit(out, rbv_pv=late, step=5).step == 5


def test_load_fake_records():
    """FakeRecords from a real IOC dump (epics_db.dump_csv()): the one of the examples"""
    from pathlib import Path

    from py_ui_board import load_fake_records, pv, source

    pv.use("mock")
    P = "DEMO:"
    mine = FakeRecord(99, name=P + "ioc:heartbeat")  # hand-made one wins
    path = Path(__file__).parent.parent / "examples" / "ioc_dump.csv"
    recs = load_fake_records(path)
    assert len(recs) == 35  # 36 records in the dump, heartbeat skipped
    assert source(P + "ioc:heartbeat").get() == 99 and P + "ioc:heartbeat" not in recs
    amp = source(P + "llrf:amp")
    assert (amp.get(), amp.label, amp.egu, amp.prec, amp.writable) == (1.5, "Amplitude SP", "MV", 3, True)
    assert (amp.lo, amp.hi) == (0, 5)  # DRVL=0 is a default, so not in the dump
    rbv = source(P + "llrf:amp:RBV")
    assert (rbv.text(), rbv.writable) == ("1.500", False)
    assert source(P + "llrf:pulse_w").get() == 100  # longout -> int
    src = source(P + "trg:src")
    assert (src.text(), src.enums, src.writable) == ("MRF event", ["Manual", "MRF event"], True)
    ok = source(P + "clk:ref_ok")
    assert (ok.text(), ok.enums, ok.writable) == ("OK", ["FAIL", "OK"], False)
    assert source(P + "ilk:test_toggle").writable is True  # bo
    assert source("X:TOD").get() == "10/29/2026 03:50:28"  # stringin
    assert source("X:RESET").get() == 0.0  # sub: no VAL in a dump
    assert source("X:WF").text() == "---"  # waveform: no value
    assert load_fake_records(path) == {}  # all exist already
    assert mine.get() == 99


def test_softioc_record():
    from softioc import builder

    from py_ui_board import pv, source

    pv.use("softioc")
    builder.SetDeviceName("T")
    r = builder.aOut("AMP", EGU="MV", PREC=2, DRVL=0, DRVH=5, DESC="Amplitude")
    builder.mbbOut("SRC", "Manual", "MRF")
    s = source(r)
    assert (s.label, s.egu, s.prec, s.lo, s.hi, s.writable) == ("Amplitude", "MV", 2, 0, 5, True)
    assert source("T:SRC").enums == ["Manual", "MRF"]
    assert source(builder.aIn("RB")).writable is False


def test_softioc_db_record():
    """records without RecordWrapper (devIocStats) fall back to DbSource"""
    import pytest
    from softioc import builder, softioc

    from py_ui_board import DbSource, RecordSource, pv, source

    pv.use("softioc")
    softioc.devIocStats("T:IOC")
    s = source("T:IOC:MEM_FREE")
    assert isinstance(s, DbSource)
    assert (s.label, s.egu, s.writable) == ("Free Memory", "byte", False)
    assert s.get() is None  # no iocInit
    assert s.text() == "---"
    assert source("T:IOC:UPTIME").rtype == "stringin"
    assert source("T:IOC:SYSRESET").writable is False
    reset = source("T:IOC:SYSRESET", writable=True)
    assert reset.writable is True
    with pytest.raises(RuntimeError):
        reset.set(1)  # IOC not running: refused before reaching C
    with pytest.raises(KeyError):
        source("T:IOC:NOPE")
    builder.SetDeviceName("T")
    builder.aOut("DBTEST")
    assert isinstance(source("T:DBTEST"), RecordSource)


def test_pv_backend_selection():
    """strict: names need a selected backend, which can't change once in use"""
    import pytest
    from softioc import builder

    from py_ui_board import pv, source

    FakeRecord(1, name="SEL:A")
    assert source(lambda: 3).get() == 3  # functions and Sources need no backend
    assert source(FakeRecord(4)).get() == 4
    with pytest.raises(RuntimeError, match="no PV backend"):
        source("SEL:A")
    builder.SetDeviceName("SEL")
    rec = builder.aOut("REC")
    with pytest.raises(RuntimeError, match="SoftIocSource"):
        source(rec)  # a softioc record is not a function
    with pytest.raises(ValueError):
        pv.use("nope")
    with pytest.raises(TypeError):
        pv.use(int)

    pv.use("softioc")
    pv.use("mock")  # can still change: nothing resolved yet
    assert pv.backend() is pv.MockSource
    assert source("SEL:A").get() == 1
    with pytest.raises(RuntimeError, match="SoftIocSource"):
        source(rec)  # not with the mock backend either
    pv.use("mock")  # same one: fine
    with pytest.raises(RuntimeError, match="can't be changed"):
        pv.use("softioc")

    pv._reset()
    pv.use("softioc")
    with pytest.raises(KeyError):
        source("SEL:A")  # named FakeRecords are ignored by the other backends
    assert source(rec).writable  # RecordSource


_IOC_SCRIPT = """
import time
from softioc import asyncio_dispatcher, builder, softioc
from py_ui_board import pv, source
pv.use("softioc")
softioc.devIocStats("T:IOC")
builder.LoadDatabase()
softioc.iocInit(asyncio_dispatcher.AsyncioDispatcher())
time.sleep(1.5)
assert isinstance(source("T:IOC:UPTIME").get(), str)
assert source("T:IOC:HEARTBEAT").get() >= 1
s = source("T:IOC:CA_UPD_TIME")
assert s.writable
s.set(42.5)
assert s.get() == 42.5

import csv, tempfile
from py_ui_board.epics_db import dump_csv, records
recs = {name: (rtype, fields) for name, rtype, fields in records()}
assert recs["T:IOC:HEARTBEAT"][0] == "calcout"
assert float(recs["T:IOC:HEARTBEAT"][1]["VAL"]) >= 1  # live value
assert "T:IOC:SysReset" not in recs  # no aliases
with tempfile.NamedTemporaryFile(suffix=".csv") as f:
    assert dump_csv(f.name) == len(recs)
    rows = list(csv.reader(open(f.name)))
assert rows[0] == ["name", "type", "field", "value"]
assert ["T:IOC:CA_UPD_TIME", "ao", "VAL", "42.5"] in rows
print("OK")
"""


def test_softioc_db_record_running():
    """read and write database records on a running IOC (iocInit only works once per process)"""
    import subprocess
    import sys

    r = subprocess.run([sys.executable, "-c", _IOC_SCRIPT], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK" in r.stdout


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print(name, "OK")
