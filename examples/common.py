"""Shared by the demos (demo_mock.py, demo_softioc.py, demo_ca.py):
the PV names, the menus, the simulated process and the hardware drivers.

The menus only use PV names, so they work with every PV backend.
"""

import logging
import math
import random
import socket
import time
from pathlib import Path

from py_ui_board import (
    BOARD_TYPE,
    Action,
    Bar,
    Check,
    Edit,
    LogView,
    Menu,
    Permit,
    Separator,
    Status,
    Text,
    Value,
    source,
)

log = logging.getLogger("demo")

P = "DEMO:"
DUMP = Path(__file__).with_name("ioc_dump.csv")  # the records of the demo, made with epics_db.dump_csv()
VOLTS = [P + "hw:" + n for n in ("VCCINT", "VCCAUX", "VCCBRAM", "MGTAVCC", "MGTAVTT", "VCC1V8", "VCC3V3")]
FANS = [P + f"hw:fan{i + 1}" for i in range(3)]
t_start = time.time()


# ------------------------------------------------------------------ the menus
def get_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "---"


def uptime():
    s = int(time.time() - t_start)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def build():
    """The menus. Returns the home screen. Select the PV backend before.

    PVs used in functions need to be looked up and created first, as shown below.
    This is to establish a connection, before the function is executed.
    """
    ref_ok, pll_lock, mts_ok = (source(P + "clk:" + n) for n in ("ref_ok", "pll_lock", "mts_ok"))
    ilk_slow, ilk_fast, ilk_reset = (source(P + "ilk:" + n) for n in ("slow", "fast", "reset"))
    llrf = Menu(
        "LLRF",
        [
            Edit(P + "llrf:amp"),
            Edit(P + "llrf:phs"),
            Bar(P + "llrf:amp:RBV", hi=2),
            Bar(P + "llrf:phs:RBV"),
            Menu("Pulse", [Edit(P + "llrf:pulse_w"), Edit(P + "llrf:rep_rate")]),
            Menu(
                "Trigger",
                [
                    Edit(P + "trg:src"),
                    Edit(P + "trg:evt"),
                    Edit(P + "trg:dly"),
                    Action("Fire manual trigger", lambda: log.info("manual trigger")),
                ],
            ),
        ],
        columns=2,
    )
    clocks = Menu(
        "Clocks & Timing",
        [
            Status(P + "clk:ref_ok"),
            Value(P + "clk:glitches"),
            Status(P + "clk:pll_lock", sticky=True),
            Status(P + "clk:adc_ok"),
            Status(P + "clk:mts_ok"),
            Status(P + "clk:mrf_ok"),
        ],
        columns=2,
    )
    interlock = Menu(
        "Interlock",
        [
            Permit(P + "ilk:slow", "Slow permit", software_latch=True),  # push resets it
            # push writes 1 to ilk:fast_reset, simulate() then resets the latch
            Permit(P + "ilk:fast", "Fast permit", latched=P + "ilk:fast_latch", output_pv=P + "ilk:fast_reset"),
            Permit(lambda: True, "MPS permit"),  # display only, no latch
            Check(P + "ilk:test_toggle", toggle=True),
            Action("Reset all", lambda: ilk_reset.set(1), confirm="Reset all latched interlock?"),
        ],
        columns=2,
    )
    system = Menu(
        "System",
        [
            Separator("Network"),
            Text("IP", get_ip),
            Text("Host", socket.gethostname),
            Value(P + "ioc:heartbeat"),
            Separator("Version"),
            Text("Git hash", lambda: "a1b2c3d"),
            Text("Uptime", uptime),
        ],
        columns=2,
    )
    menu = Menu(
        "Main menu",
        [
            llrf,
            clocks,
            interlock,
            LogView("Log"),
            Menu(
                "Hardware",
                [
                    Menu("FPGA voltages", [Value(v) for v in VOLTS], columns=2),
                    Menu("Fans", [Bar(f, hi=6000) for f in FANS]),
                    Status(P + "hw:psu", ok=lambda v: v == 1),
                ],
            ),
            system,
        ],
        columns=2,
    )
    home = Menu(
        "RF Station",
        [
            Status(lambda: True, "IOC", desc="EPICS IOC subsystem", goto=system),
            Status(
                lambda: ref_ok.get() and pll_lock.get() and mts_ok.get(),
                "Clocks",
                desc="Clock and Sync. subsystem",
                goto=clocks,
            ),
            Status(
                lambda: ilk_slow.get() and ilk_fast.get(),
                "Interlock",
                desc="Machine safety subsystem",
                goto=interlock,
            ),
            Status(P + "clk:mrf_ok", "MRF link", desc="Timing link subsystem", goto=clocks),
            Bar(P + "llrf:amp:RBV", hi=2, goto=llrf),
            Bar(P + "llrf:phs:RBV", goto=llrf),
            menu,
        ],
        columns=2,
        back=False,
        cursor_timeout=5,
    )
    return home


# --------------------------------------------------------- simulated process
def simulate(get, put):
    """Animate the demo PVs, forever (run it in a thread). get(name) and
    put(name, value) access the records: FakeRecords or softioc records."""
    while True:
        time.sleep(0.2)
        put(P + "llrf:amp:RBV", get(P + "llrf:amp") + random.gauss(0, 0.005))
        put(P + "llrf:phs:RBV", get(P + "llrf:phs") + random.gauss(0, 0.005))
        for v in VOLTS:
            put(v, get(v) + random.gauss(0, 0.001))
        for f in FANS:
            put(f, int(4200 + 100 * math.sin(time.time() / 7) + random.randint(-20, 20)))
        put(P + "ioc:heartbeat", get(P + "ioc:heartbeat") + 1)
        if random.random() < 0.01:
            put(P + "clk:pll_lock", 0)
            log.error("CLK104 PLL lost lock")
        elif not get(P + "clk:pll_lock") and random.random() < 0.2:
            put(P + "clk:pll_lock", 1)
            log.warning("CLK104 PLL relocked")
        if random.random() < 0.02:
            log.info("pulse counter at %d", get(P + "ioc:heartbeat"))
        # short interlock trips: the instantaneous permit recovers, the latch stays
        if get(P + "ilk:fast") and random.random() < 0.01:
            put(P + "ilk:fast", 0)
            put(P + "ilk:fast_latch", 0)
            log.error("fast interlock tripped")
        elif not get(P + "ilk:fast") and random.random() < 0.3:
            put(P + "ilk:fast", 1)
        if get(P + "ilk:slow") and random.random() < 0.005:
            put(P + "ilk:slow", 0)
            log.error("slow interlock tripped")
        elif not get(P + "ilk:slow") and random.random() < 0.1:
            put(P + "ilk:slow", 1)
        # reset requests from the GUI
        if get(P + "ilk:reset"):
            put(P + "ilk:reset", 0)
            put(P + "ilk:slow", 1)
            put(P + "ilk:fast", 1)
            log.warning("interlock reset by user")
        if get(P + "ilk:fast_reset"):
            put(P + "ilk:fast_reset", 0)
            put(P + "ilk:fast_latch", get(P + "ilk:fast"))
            log.warning("fast interlock latch reset by user")


# ------------------------------------------------------------ the hardware
BOARD_HELP = """
Supported hardware drivers (--driver):
  * sim: Simulator running on the host (default)
  * litex: ui_board_hard IP through LiteX server memory map
  * usb: libusb for ui_to_usb rev 1 (based on CH32V203)
  * ftdi: pyftdi for ui_to_usb rev - (based on FT232H)

By default runs on the ui_board_1u.
Use the --legacy argument to run on the original ui_board.
"""


def add_board_args(ap):
    """the command line arguments to select the hardware (argparse)"""
    ap.add_argument("--driver", choices=["sim", "litex", "usb", "ftdi"], default="sim", help="Hardware driver")
    ap.add_argument("--legacy", action="store_true", help="If given, use the legacy ui_board")
    ap.add_argument("--ftdi-url", default="ftdi://ftdi:232h/1", help="pyftdi URL of the FT232H (--driver ftdi)")


def open_board(args):
    """the UiBoard selected by the command line arguments"""
    board_type = BOARD_TYPE.UI_BOARD if args.legacy else BOARD_TYPE.UI_BOARD_1U
    if args.driver == "litex":
        from litex import RemoteClient

        from py_ui_board.drivers.ui_board_hard_litex_server import UiBoard

        rc = RemoteClient(csr_csv="csr.csv")
        rc.open()
        return UiBoard(rc, board_type=board_type)
    if args.driver == "usb":
        from py_ui_board.drivers.ui_to_usb import UiBoard, find_ui_board_devices

        devs = find_ui_board_devices()
        if not devs:
            raise SystemExit("Couldn't find a ui_to_usb rev 1 on the USB :(")
        return UiBoard(devs[0], board_type=board_type)
    if args.driver == "ftdi":
        from py_ui_board.drivers.ui_board_ftdi import UiBoard

        return UiBoard(args.ftdi_url, board_type=board_type)
    from py_ui_board.drivers.sim import UiBoard

    return UiBoard(board_type=board_type)
