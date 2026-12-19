#!/usr/bin/env python3
"""Demo the py_ui_board GUI demo in the SDL simulator or on real hardware.
Fake PVs for this demo are defined in ioc_dump.csv.

Supported hardware drivers:
  * sim: Simulator running on the host
  * litex: ui_board_hard IP through LiteX server memory map
  * usb: libusb for ui_to_usb rev 1 (based on CH32V203)
  * ftdi: pyftdi for ui_to_usb rev - (based on FT232H)

By default runs on the ui_board_1u.
Use the --legacy argument to run on the original ui_board.
"""

import argparse
import logging
import math
import random
import socket
import threading
import time
from pathlib import Path

from py_ui_board import (
    BOARD_TYPE,
    Action,
    Check,
    Edit,
    Gui,
    LogView,
    Menu,
    Permit,
    Separator,
    Status,
    Text,
    Value,
    load_fake_records,
    pv,
)

log = logging.getLogger("demo")

# ------------------------------------------------------- fake process values
P = "DEMO:"
pv.use("mock")  # PV names are looked up among the FakeRecords
recs = load_fake_records(Path(__file__).with_name("ioc_dump.csv"))

# the records which simulate() animates
amp_sp, amp_rb = recs[P + "llrf:amp"], recs[P + "llrf:amp:RBV"]
ref_ok, pll_lock, mts_ok, mrf_ok = (recs[P + "clk:" + n] for n in ("ref_ok", "pll_lock", "mts_ok", "mrf_ok"))
ilk_slow, ilk_fast, ilk_fast_latch = (recs[P + "ilk:" + n] for n in ("slow", "fast", "fast_latch"))
VOLTS = [P + "hw:" + n for n in ("VCCINT", "VCCAUX", "VCCBRAM", "MGTAVCC", "MGTAVTT", "VCC1V8", "VCC3V3")]
FANS = [P + f"hw:fan{i + 1}" for i in range(3)]
volts = [recs[n] for n in VOLTS]
fans = [recs[n] for n in FANS]
heartbeat = recs[P + "ioc:heartbeat"]
t_start = time.time()


def simulate():
    while True:
        time.sleep(0.2)
        amp_rb.value = amp_sp.value + random.gauss(0, 0.002)
        for v in volts:
            v.value += random.gauss(0, 0.001)
        for f in fans:
            f.value = int(4200 + 100 * math.sin(time.time() / 7) + random.randint(-20, 20))
        heartbeat.value += 1
        if random.random() < 0.01:
            pll_lock.value = 0
            log.error("CLK104 PLL lost lock")
        elif not pll_lock.value and random.random() < 0.2:
            pll_lock.value = 1
            log.warning("CLK104 PLL relocked")
        if random.random() < 0.02:
            log.info("pulse counter at %d", heartbeat.value)
        # short interlock trips: the instantaneous permit recovers, the latch stays
        if ilk_fast.value and random.random() < 0.01:
            ilk_fast.value = ilk_fast_latch.value = 0
            log.error("fast interlock tripped")
        elif not ilk_fast.value and random.random() < 0.3:
            ilk_fast.value = 1
        if ilk_slow.value and random.random() < 0.005:
            ilk_slow.value = 0
            log.error("slow interlock tripped")
        elif not ilk_slow.value and random.random() < 0.1:
            ilk_slow.value = 1


def ilk_reset():
    log.warning("interlock reset by user")
    ilk_slow.value = ilk_fast.value = 1


def ilk_fast_reset():
    log.warning("fast interlock latch reset by user")
    ilk_fast_latch.value = ilk_fast.value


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


# --------------------------------------------------------------- the screens
def build():
    llrf = Menu(
        "LLRF",
        [
            Edit(P + "llrf:amp"),
            Value(P + "llrf:amp:RBV"),
            Edit(P + "llrf:phs"),
            Value(P + "llrf:phs:RBV"),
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
            Permit(P + "ilk:fast", "Fast permit", latched=P + "ilk:fast_latch", reset=ilk_fast_reset),
            Permit(lambda: True, "MPS permit"),  # display only, no latch
            Check(P + "ilk:test_toggle", toggle=True),
            Action("Reset all", ilk_reset, confirm="Reset all latched interlock?"),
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
                    Menu("Fans", [Value(f) for f in FANS]),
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
                lambda: ref_ok.value and pll_lock.value and mts_ok.value,
                "Clocks",
                desc="Clock and Sync. subsystem",
                goto=clocks,
            ),
            Status(
                lambda: ilk_slow.value and ilk_fast.value, "Interlock", desc="Machine safety subsystem", goto=interlock
            ),
            Status(P + "clk:mrf_ok", "MRF link", desc="Timing link subsystem", goto=clocks),
            Value(P + "llrf:amp:RBV", label="Amp", desc="RF amplitude readback", goto=llrf),
            Value(P + "llrf:phs", label="Phase", desc="RF phase readback", goto=llrf),
            menu,
        ],
        columns=2,
        back=False,
        cursor_timeout=5,
    )
    return home


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--legacy", action="store_true", help="If given, use the legacy ui_board")
    ap.add_argument(
        "--driver",
        choices=["sim", "litex", "usb", "ftdi"],
        default="sim",
        help="Which hardware-driver to use. Default: sim",
    )
    ap.add_argument("--ftdi-url", default="ftdi://ftdi:232h/1", help="pyftdi URL of the FT232H (--driver ftdi)")
    args = ap.parse_args()

    board_type = BOARD_TYPE.UI_BOARD if args.legacy else BOARD_TYPE.UI_BOARD_1U

    logging.basicConfig(level=logging.INFO)
    home = build()
    threading.Thread(target=simulate, daemon=True).start()
    log.info("demo started")

    if args.driver == "litex":
        from litex import RemoteClient

        from py_ui_board.drivers.ui_board_hard_litex_server import UiBoard

        with RemoteClient(csr_csv="csr.csv") as rc:
            ui = UiBoard(rc, board_type=board_type)
            Gui(ui, home, idle_timeout=60).run()
    elif args.driver == "usb":
        from py_ui_board.drivers.ui_to_usb import UiBoard, find_ui_board_devices

        devs = find_ui_board_devices()
        if len(devs) <= 0:
            print("Couldn't find a ui_to_usb rev 1 on the USB :(")
            exit(-1)
        print(devs)
        ui = UiBoard(devs[0], board_type=board_type)
        Gui(ui, home, idle_timeout=60).run()

    elif args.driver == "ftdi":
        from py_ui_board.drivers.ui_board_ftdi import UiBoard

        ui = UiBoard(args.ftdi_url, board_type=board_type)
        Gui(ui, home, idle_timeout=60).run()

    elif args.driver == "sim":
        from py_ui_board.drivers.sim import UiBoard

        ui = UiBoard(board_type=board_type)
        Gui(ui, home, idle_timeout=60).run()


if __name__ == "__main__":
    main()
