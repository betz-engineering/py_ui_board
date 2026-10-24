#!/usr/bin/env python3
"""GUI demo on the simulator with fake records (placeholder screens).

Run with: python -m py_ui_board.demo [--legacy]  or  py-ui-board-demo
"""

import argparse
import logging
import math
import random
import socket
import threading
import time

from py_ui_board import (
    Action,
    Check,
    Edit,
    FakeRecord,
    Gui,
    LogView,
    Menu,
    Permit,
    Separator,
    Status,
    Text,
    Value,
)

log = logging.getLogger("demo")

# ------------------------------------------------------- fake process values
amp_sp = FakeRecord(1.5, "Amplitude SP", "MV", prec=3, lo=0, hi=5, writable=True)
phs_sp = FakeRecord(0.0, "Phase SP", "deg", prec=1, lo=-180, hi=180, writable=True)
amp_rb = FakeRecord(1.5, "Amplitude", "MV", prec=3)
phs_rb = FakeRecord(0.0, "Phase", "deg", prec=1, lo=-180, hi=180)
pulse_w = FakeRecord(100, "Pulse width", "us", lo=1, hi=1000, writable=True)
rep_rate = FakeRecord(10.0, "Rep. rate", "Hz", prec=1, lo=0.1, hi=100, writable=True)
trg_src = FakeRecord(1, "Trigger source", enums=["Manual", "MRF event"], writable=True)
trg_evt = FakeRecord(40, "Event code", lo=0, hi=255, writable=True)
trg_dly = FakeRecord(0.0, "Trigger delay", "us", prec=3, lo=0, hi=1000, writable=True)

ref_ok = FakeRecord(1, "Ref. clock present")
glitches = FakeRecord(0, "Ref. glitches")
pll_lock = FakeRecord(1, "CLK104 PLLs locked")
adc_ok = FakeRecord(1, "ADC/DAC init")
mts_ok = FakeRecord(1, "MTS sync")
mrf_ok = FakeRecord(1, "MRF link")

ilk_slow = FakeRecord(1, "Slow permit")
ilk_fast = FakeRecord(1, "Fast permit")
ilk_fast_latch = FakeRecord(1, "Fast permit latched")  # e.g. a sticky bit in the FPGA

volts = [
    FakeRecord(v, n, "V", prec=3)
    for n, v in [
        ("VCCINT", 0.85),
        ("VCCAUX", 1.8),
        ("VCCBRAM", 0.85),
        ("MGTAVCC", 0.9),
        ("MGTAVTT", 1.2),
        ("VCC1V8", 1.8),
        ("VCC3V3", 3.3),
    ]
]
fans = [FakeRecord(4200, f"Fan {i + 1}", "rpm") for i in range(3)]
psu = FakeRecord(1, "MCRPS status", enums=["FAULT", "OK"])
heartbeat = FakeRecord(0, "IOC heartbeat")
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
            Edit(amp_sp),
            Value(amp_rb),
            Edit(phs_sp),
            Value(phs_rb),
            Menu("Pulse", [Edit(pulse_w), Edit(rep_rate)]),
            Menu(
                "Trigger",
                [
                    Edit(trg_src),
                    Edit(trg_evt),
                    Edit(trg_dly),
                    Action("Fire manual trigger", lambda: log.info("manual trigger")),
                ],
            ),
        ],
        columns=2,
    )
    clocks = Menu(
        "Clocks & Timing",
        [
            Status(ref_ok),
            Value(glitches),
            Status(pll_lock, sticky=True),
            Status(adc_ok),
            Status(mts_ok),
            Status(mrf_ok),
        ],
        columns=2,
    )
    interlock = Menu(
        "Interlock",
        [
            Permit(ilk_slow, "Slow permit", software_latch=True),  # push resets it
            Permit(ilk_fast, "Fast permit", latched=ilk_fast_latch, reset=ilk_fast_reset),
            Permit(lambda: True, "MPS permit"),  # display only, no latch
            Check(FakeRecord(0, "Test toggle", writable=True), toggle=True),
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
            Value(heartbeat),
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
                    Menu("FPGA voltages", [Value(v) for v in volts], columns=2),
                    Menu("Fans", [Value(f) for f in fans]),
                    Status(psu, ok=lambda v: v == 1),
                ],
            ),
            system,
        ],
        columns=2,
    )
    home = Menu(
        "RF Station",
        [
            Status(lambda: True, "IOC", goto=system),
            Status(lambda: ref_ok.value and pll_lock.value and mts_ok.value, "Clocks", goto=clocks),
            Status(lambda: ilk_slow.value and ilk_fast.value, "Interlock", goto=interlock),
            Status(mrf_ok, "MRF link", goto=clocks),
            Value(amp_rb, label="Amp", goto=llrf),
            Value(phs_sp, label="Phase", goto=llrf),
            menu,
        ],
        columns=2,
        back=False,
        cursor_timeout=5,
    )
    return home


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--legacy", action="store_true", help="If given, simulate the legacy ui_board")
    ap.add_argument("--litex", action="store_true", help="If given, don't sim. but connect to litex_server")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO)
    home = build()
    threading.Thread(target=simulate, daemon=True).start()
    log.info("demo started")

    if args.litex:
        from litex import RemoteClient

        from py_ui_board.litex import UiBoard

        with RemoteClient(csr_csv="csr.csv") as rc:
            ui = UiBoard(rc, is_legacy=args.legacy)
            Gui(ui, home, idle_timeout=60).run()
    else:
        from py_ui_board.sim import UiBoard

        ui = UiBoard(is_legacy=args.legacy)
        Gui(ui, home, idle_timeout=60).run()


if __name__ == "__main__":
    main()
