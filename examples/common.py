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
    FuncSource,
    Help,
    IpEdit,
    LogView,
    Menu,
    Permit,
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


class Network:
    """Simulated network settings, as an application would provide them"""

    def __init__(self):
        self.dhcp, self.ip, self.gw = 0, "192.168.1.3/24", "192.168.1.1"

    def link_state(self):
        return 3  # down / no cable / no IP / up

    def current_ip(self):
        return "10.0.4.17/22" if self.dhcp else self.ip

    def apply(self):
        log.info("network: %s", "DHCP" if self.dhcp else f"{self.ip} via {self.gw}")


def build():
    """The menus. Returns the home screen. Select the PV backend before.

    PVs used in functions are looked up here, once: with CA, a PV looked up in
    the function would only connect when it is called.
    """
    ref_ok, pll_lock, mts_ok = (source(P + "clk:" + n) for n in ("ref_ok", "pll_lock", "mts_ok"))
    ilk_slow, ilk_fast, ilk_reset = (source(P + "ilk:" + n) for n in ("slow", "fast", "reset"))
    net = Network()
    dhcp = FuncSource(lambda: net.dhcp, lambda v: setattr(net, "dhcp", v))
    static = lambda: not net.dhcp  # noqa: E731

    # one menu per item type. A Font Awesome code point as first character is drawn as icon
    values = Menu(
        "Value", [Value(v) for v in VOLTS] + [Value(P + "clk:glitches"), Value(P + "ioc:heartbeat")], columns=2
    )
    texts = Menu(
        "\uf031 Text",
        [Text("\uf6ff IP", get_ip), Text("\uf233 Host", socket.gethostname), Text("\uf017 Uptime", uptime)],
        icon_column=True,
    )
    bars = Menu("\uf080 Bar", [Bar(P + "llrf:amp:RBV", hi=5)] + [Bar(f, hi=6000) for f in FANS])
    edits = Menu(
        "\uf304 Edit",
        [
            Edit(P + "llrf:amp", use_rbv=True),
            Edit(P + "llrf:phs", use_rbv=True),
            Edit(P + "llrf:pulse_w"),
            Edit(P + "llrf:rep_rate"),
            Edit(P + "trg:src"),
            Edit(P + "trg:evt"),
            Edit(P + "trg:dly"),
        ],
    )
    network = Menu(
        "IpEdit",
        [
            Status(net.link_state, "eth0", states=["\uf00d DOWN", "\uf00d NO CABLE", "\uf071 NO IP", "\uf00c UP"]),
            Check(dhcp, "DHCP", toggle=True),
            IpEdit(
                FuncSource(lambda: net.ip, lambda v: setattr(net, "ip", v)),
                "IP",
                desc="IP Address",
                rbv_pv=net.current_ip,
                enabled=static,
            ),
            IpEdit(
                FuncSource(lambda: net.gw, lambda v: setattr(net, "gw", v)),
                "GW",
                desc="Gateway Address",
                prefix=False,
                enabled=static,
            ),
            Action("Apply", net.apply, confirm="Apply network settings?"),
        ],
        columns=2,
    )
    status = Menu(
        "\uf058 Status",
        [
            Status(P + "clk:pll_lock", "CLK104", states=["\uf3c1 UNLOCKED", "\uf023 LOCKED"]),
            Status(P + "clk:mrf_ok", states=["\uf127 DOWN", "\uf0c1 UP"]),
            Status(P + "clk:mts_ok"),
            Status(P + "hw:psu", states=["\uf00d FAULT", "\uf00c OK", "\uf071 DEGRADED", "\uf254 STARTUP"]),
            Status(P + "hw:fan1", states=lambda rpm: "\uf00c OK" if rpm > 4150 else "\uf071 SLOW"),
            Status(P + "ioc:heartbeat", states=lambda n: "\uf004" if n % 4 < 2 else ""),  # blinks
        ],
        columns=2,
    )
    permits = Menu(
        "\uf3ed Permit",
        [
            Permit(P + "ilk:slow", "Slow permit", software_latch=True),
            Permit(P + "ilk:fast", "Fast permit", latched=P + "ilk:fast_latch", output_pv=P + "ilk:fast_reset"),
            Permit(lambda: True, "MPS permit"),
        ],
    )
    checks = Menu("Check", [Check(P + "ilk:test_toggle", toggle=True), Check(P + "clk:pll_lock")])
    actions = Menu(
        "\uf04b Action",
        [
            Action("Fire trigger", lambda: log.info("manual trigger"), desc="Fires one trigger, see the Log."),
            Action(
                "Reset interlocks",
                lambda: ilk_reset.set(1),
                confirm="Reset all latched interlocks?",
                desc="Resets all latched interlocks, after a yes / no question.",
            ),
        ],
        side=[Help()],
        side_width=110,
    )

    return Menu(
        "py_ui_board Demo",
        [
            values,
            texts,
            bars,
            edits,
            network,
            status,
            permits,
            checks,
            actions,
            LogView("\uf03a Log"),
        ],
        columns=3,
        back=False,
        cursor_timeout=5,
        icon_column=True,
    )


# --------------------------------------------------------- simulated process
def flaky(get, put, name, p_lost, p_back, what):
    """a signal (0 / 1) which drops out now and then, and comes back"""
    if get(name) and random.random() < p_lost:
        put(name, 0)
        log.error("%s lost", what)
    elif not get(name) and random.random() < p_back:
        put(name, 1)
        log.warning("%s back", what)


def psu(get, put):
    """power supply: OK -> DEGRADED -> OK or FAULT -> STARTUP -> OK"""
    FAULT, OK, DEGRADED, STARTUP = range(4)
    state, r = get(P + "hw:psu"), random.random()
    new = {
        OK: DEGRADED if r < 0.01 else OK,
        DEGRADED: OK if r < 0.05 else FAULT if r < 0.07 else DEGRADED,
        FAULT: STARTUP if r < 0.1 else FAULT,
        STARTUP: OK if r < 0.2 else STARTUP,
    }.get(state, OK)
    if new != state:
        put(P + "hw:psu", new)
        log.log(logging.ERROR if new == FAULT else logging.INFO, "PSU %s", ["fault", "ok", "degraded", "starting"][new])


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
        flaky(get, put, P + "clk:pll_lock", 0.01, 0.2, "CLK104 PLL lock")
        flaky(get, put, P + "clk:mrf_ok", 0.005, 0.05, "MRF link")
        flaky(get, put, P + "clk:mts_ok", 0.003, 0.3, "MTS sync")
        psu(get, put)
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
