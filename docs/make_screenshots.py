#!/usr/bin/env python3
"""Screenshots for README.md, made from the examples in README.md itself.

A marker comment in README.md asks for a screenshot of the next python code
block:

    <!-- screenshot: edit inputs="push cw cw" -->

The code block is run like a script, with the example PVs below (FakeRecords).
Its top-level expressions which give an Item become the rows of a Menu, and
the screenshot shows only these rows, ROW_W px wide (or `width=`). An
expression which gives a Screen (e.g. a Menu) is shown on the whole display
instead, and so is a screen which the inputs open (e.g. a Confirm dialog).
`inputs` are encoder events played before the screenshot: cw / ccw (turn one
step), push (short push), long (long push). The result is saved as
docs/img/NAME.png. So the code in the README is exactly what made its picture.

    python docs/make_screenshots.py           # write docs/img/*.png
    python docs/make_screenshots.py --check   # only run the examples (tests)
"""

import argparse
import ast
import logging
import os
import re
import shlex
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

import py_ui_board  # noqa: E402
from py_ui_board import EV, Edit, FakeRecord, Gui, IpEdit, Item, Menu, Screen, pv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
IMG_DIR = ROOT / "docs" / "img"
SCALE = 3
ROW_W = 160  # px, width of the rows in screenshots of items (the display: 256)
PALETTE = [(int(g * 17), int(g * 17), int(g * 15.5)) for g in range(16)]  # the simulator's OLED colours
INPUTS = {"cw": 1, "ccw": -1, "push": EV.ENC_S, "long": EV.ENC_L}
MARKER = re.compile(r"<!--\s*screenshot:\s*(.*?)\s*-->")


def mock_pvs():
    """The PVs of the README examples"""
    P = "LLRF:"
    MockPV = FakeRecord
    MockPV(1.5, name=P + "amp", DESC="Amplitude", EGU="MV", PREC=3, DRVL=0, DRVH=5, writable=True)
    MockPV(1.498, name=P + "amp:RBV", DESC="Amplitude", EGU="MV", PREC=3, LOPR=0, HOPR=5)
    MockPV(12.5, name=P + "phs", DESC="Phase", EGU="°", PREC=1, DRVL=-180, DRVH=180, writable=True)
    MockPV(12.43, name=P + "phs:RBV", DESC="Phase", EGU="°", PREC=1)
    MockPV(1, name=P + "trg:src", DESC="Trigger source", ZRST="Manual", ONST="MRF event", writable=True)
    MockPV(1, name=P + "loop", DESC="Feedback loop", ZNAM="Open", ONAM="Closed", writable=True)
    MockPV(1, name=P + "loop:RBV", DESC="Feedback loop", ZNAM="Open", ONAM="Closed")
    MockPV(0, name=P + "ext_trg", DESC="External trigger", ZNAM="Off", ONAM="On", writable=True)
    MockPV(1, name=P + "ref_ok", DESC="Reference clock", ZNAM="FAIL", ONAM="OK")
    MockPV(0, name=P + "pll_lock", DESC="PLL lock", ZNAM="Unlocked", ONAM="Locked")
    MockPV(2, name=P + "psu", DESC="Power supply", ZRST="FAULT", ONST="OK", TWST="DEGRADED")
    MockPV(499.654, name=P + "clk:freq", DESC="Frequency", EGU="MHz", PREC=3)
    MockPV(3, name=P + "clk:glitches", DESC="Clock glitches")
    MockPV(1, name=P + "ilk:slow", DESC="Slow interlock", ZNAM="Trip", ONAM="OK")
    MockPV(1, name=P + "ilk:fast", DESC="Fast interlock", ZNAM="Trip", ONAM="OK")
    MockPV(0, name=P + "ilk:fast_latch", DESC="Fast ilk. latched", ZNAM="Trip", ONAM="OK")
    MockPV(0, name=P + "ilk:fast_reset", DESC="Reset fast ilk.", writable=True)
    MockPV(4210, name=P + "fan1", DESC="Fan 1", EGU="rpm")
    MockPV(65.2 * 2**20, name=P + "ioc:MEM_USED", DESC="Allocated Memory", EGU="byte")
    MockPV(4.1 * 2**30, name=P + "ioc:MEM_FREE", DESC="Free Memory", EGU="byte")
    MockPV(7.6 * 2**30, name=P + "ioc:MEM_MAX", DESC="Maximum Memory", EGU="byte")
    MockPV(0, name=P + "ioc:SYSRESET", DESC="IOC Restart")


class MockNet:
    """`net` in the README examples: the network functions of an application"""

    def __init__(self):
        self.dhcp, self.ip, self.gw = 0, "192.168.1.3/24", "192.168.1.1"

    def link_state(self):
        return 3  # down / no cable / no IP / up

    def get_dhcp(self):
        return self.dhcp

    def set_dhcp(self, v):
        self.dhcp = v

    def get_ip(self):
        return self.ip

    def set_ip(self, v):
        self.ip = v

    def get_gw(self):
        return self.gw

    def set_gw(self, v):
        self.gw = v

    def current_ip(self):
        return "10.0.4.17/22" if self.dhcp else self.ip

    def apply(self):
        pass


class Board:
    """plays the encoder inputs, one per frame"""

    def __init__(self, inputs):
        self.queue, self.enc = [EV(0), *inputs], 0  # first frame: Gui takes the encoder count as the start

    def read_inputs(self):
        ev = self.queue.pop(0) if self.queue else EV(0)
        if isinstance(ev, int) and not isinstance(ev, EV):
            self.enc += ev
            return self.enc, EV(0)
        return self.enc, ev

    def send_fb_image(self, fb):
        pass

    def set_led(self, *a):
        pass


def examples(text):
    """(marker options, code) for each screenshot marker in the README text"""
    pending, code = [], None
    for line in text.splitlines():
        if code is not None:  # inside a python block
            if line.startswith("```"):
                yield from ((opts, "\n".join(code)) for opts in pending)
                pending, code = [], None
            else:
                code.append(line)
        elif m := MARKER.search(line):
            pending.append(m.group(1))
        elif line.startswith("```python") and pending:
            code = []
    if pending:
        raise SystemExit(f"screenshot markers without a python block: {pending}")


def run(code):
    """Run an example. Returns (the Screen it gives or None, [the Items it gives])"""
    ns = {name: getattr(py_ui_board, name) for name in py_ui_board.__all__}  # from py_ui_board import *
    ns["log"] = logging.getLogger("example")
    ns["net"] = MockNet()
    rows, screen = [], None
    for node in ast.parse(code).body:
        if isinstance(node, ast.Expr):
            value = eval(compile(ast.Expression(node.value), "<README>", "eval"), ns)
            if isinstance(value, Screen):
                screen = value
            elif isinstance(value, Item):
                rows.append(value)
        else:
            exec(compile(ast.Module([node], []), "<README>", "exec"), ns)
    return screen, rows


def rows_only(gui, menu, width):
    """Draw only the rows of `menu` (state: cursor, edit mode), `width` px
    wide, without the title bar. Returns the part of the canvas."""
    cv, h = gui.cv, Menu.ROW_H
    rows = max(s.row + s.span for s in menu.layout)
    if rows * h > cv.surf.get_height():
        raise SystemExit(f"{rows} rows don't fit into one screenshot")
    cv.clear()
    for i, s in enumerate(menu.layout):
        menu._draw_item(cv, i, 0, s.row * h, width, s.span * h)
    return cv.surf.subsurface((0, 0, width, rows * h))


def screenshot(opts, code):
    """Run one example. Returns (name, image surface).
    Items only: their rows, ROW_W px wide. A Screen (or a screen opened by
    the inputs, e.g. a Confirm dialog): the whole display."""
    name, *rest = shlex.split(opts)
    kw = dict(s.split("=", 1) for s in rest)
    pv._reset()
    pv.MockSource.registry.clear()
    pv.use("mock")
    mock_pvs()
    screen, rows = run(code)
    items_menu = None if screen else Menu("", rows, back=False)
    inputs = [INPUTS[s] for s in kw.get("inputs", "").split()]
    gui = Gui(Board(inputs), screen or items_menu)
    for _ in range(len(inputs) + 2):  # the start frame, the inputs, one more frame to show the result
        gui.tick()
    if gui.screen is items_menu:
        surf = rows_only(gui, items_menu, int(kw.get("width", ROW_W)))
    else:
        surf = gui.cv.surf
    img = pygame.Surface(surf.get_size(), depth=8)  # grey level = palette index
    img.set_palette(PALETTE)
    pygame.surfarray.blit_array(img, pygame.surfarray.array_red(surf) // 17)
    return name, pygame.transform.scale_by(img, SCALE)


def main(check=False):
    """Run all README examples, save their screenshots (unless check).
    Returns the screenshot names."""
    saved = Menu.CLOCK_FMT, Edit.ACCEL, IpEdit.ACCEL
    Menu.CLOCK_FMT = "2026-12-20 09:41"  # fixed: the screenshots don't change with the time
    Edit.ACCEL = IpEdit.ACCEL = ()  # the inputs come one per frame: that would be fast turning
    try:
        names = []
        for opts, code in examples(README.read_text()):
            name, img = screenshot(opts, code)
            if name in names:
                raise SystemExit(f"duplicate screenshot name {name!r}")
            names.append(name)
            if not check:
                IMG_DIR.mkdir(parents=True, exist_ok=True)
                pygame.image.save(img, IMG_DIR / f"{name}.png")
        return names
    finally:
        Menu.CLOCK_FMT, Edit.ACCEL, IpEdit.ACCEL = saved
        pv._reset()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="only run the examples, don't write images")
    names = main(ap.parse_args().check)
    print(f"{len(names)} screenshots: {', '.join(names)}", file=sys.stderr)
