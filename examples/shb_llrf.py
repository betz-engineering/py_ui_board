#!/usr/bin/env python3
"""GUI demo on the simulator with fake records (placeholder screens).

Run with: python -m py_ui_board.demo [--legacy]  or  py-ui-board-demo
"""

import argparse
import datetime
import logging
import math
import random
import socket
import threading
import time

from py_ui_board import Action, Edit, FakeRecord, Gui, Menu, Status
from py_ui_board.gui import LogView
from py_ui_board.items import ColumnBreak, Permit, Separator, Text, Value

log = logging.getLogger("demo")

# ------------------------------------------------------- fake process values
# RF controls
amp_loop_setpoint = FakeRecord(1.5, "Amplitude Setpoint", "MV", prec=3, lo=0, hi=5, writable=True)
amp_measured = FakeRecord(1.5, "Amplitude Monitor", "MV", prec=3, lo=0, hi=5)
amp_loop_error = FakeRecord(1.5, "Amplitude Error", "MV", prec=3, lo=0, hi=5)
amp_loop_reset = FakeRecord(0, "Amplitude Reset", writable=True)
amp_loop_kp = FakeRecord(1.5, "Amplitude K_P", "MV", prec=3, lo=0, hi=5, writable=True)
amp_loop_ki = FakeRecord(1.5, "Amplitude K_I", "MV", prec=3, lo=0, hi=5, writable=True)
amp_loop_enable = FakeRecord(0, "Amplitude Loop", enums=["Open", "Closed"], writable=True)

phs_loop_setpoint = FakeRecord(1.5, "Phase Setpoint", "deg", prec=0, lo=-180, hi=180, writable=True)
phs_measured = FakeRecord(1.5, "Phase Monitor", "deg", prec=0, lo=-180, hi=180)
phs_loop_error = FakeRecord(1.5, "Phase Error", "deg", prec=0, lo=-180, hi=180)
phs_loop_reset = FakeRecord(0, "Phase Reset", writable=True)
phs_loop_kp = FakeRecord(1.5, "Phase K_P", "deg", prec=0, lo=-180, hi=180, writable=True)
phs_loop_ki = FakeRecord(1.5, "Phase K_I", "deg", prec=0, lo=-180, hi=180, writable=True)
phs_loop_enable = FakeRecord(0, "Phase Loop", enums=["Open", "Closed"], writable=True)

dac_enable = FakeRecord(2, "DAC enable")

# Trigger & Pulse
phs_rb = FakeRecord(0.0, "Phase", "deg", prec=1, lo=-180, hi=180)
pulse_w = FakeRecord(100, "Pulse width", "us", lo=1, hi=1000, writable=True)
trg_src = FakeRecord(1, "Trigger source", enums=["Internal", "EVR", "External"], writable=True)
trg_dly = FakeRecord(0.0, "Trigger delay", "us", prec=3, lo=0, hi=1000, writable=True)
trg_period = FakeRecord(1.0, "Trigger period", "Hz", prec=2, lo=0, hi=3, writable=True)
trg_divide = FakeRecord(1.0, "Trigger divide", "", prec=1, lo=0.1, hi=3, writable=True)

ref_ok = FakeRecord(1, "Ref. clock present")
glitches = FakeRecord(0, "Ref. glitches")
pll_lock = FakeRecord(1, "CLK104 PLLs locked")
adc_ok = FakeRecord(1, "ADC/DAC init")
mts_ok = FakeRecord(1, "MTS sync")
mrf_ok = FakeRecord(1, "MRF link")

# EVR
evr_reset_all = FakeRecord(0, writable=True)
evr_gt_status = FakeRecord(0b111)
evr_gt_reset_count = FakeRecord(42)
evr_gt_f_ref = FakeRecord(120.976e6, egu="Hz")
evr_gt_f_rx = FakeRecord(119.345e6, egu="Hz")
evr_ts_valid = FakeRecord(1)
evr_evcode = FakeRecord(40, "Event code", lo=0, hi=255, writable=True)
evr_event_count = FakeRecord(123456)
evr_timestamp = FakeRecord(1718912400)

# Interlocks
permit_slow = FakeRecord(1, "Slow permit")
permit_fast = FakeRecord(1, "Fast permit")
permit_network = FakeRecord(1, "Network permit")
permit_evr = FakeRecord(1, "EVR permit")
permit_rf_control = FakeRecord(1, "RF control permit")
permit_housekeeping = FakeRecord(1, "Housekeeping permit")
permit_sum = FakeRecord(1, "Sum permit")

# Housekeeping / Telemetry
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
        amp_measured.value = amp_loop_setpoint.value + random.gauss(0, 0.002)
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
            log.info(
                "pulse counter at %d. This is a very long log message. Because sometimes "
                "they are exceptionnaly long xD",
                heartbeat.value,
            )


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


def ts_to_str(x):
    return datetime.datetime.fromtimestamp(x, datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def build():
    trigger_and_pulse = Menu(
        "Trigger & Pulse",
        [
            Edit(trg_src),
            Separator("EVR trigger"),
            Edit(evr_evcode),
            ColumnBreak(),
            Separator("Pulse settings"),
            Edit(trg_dly),
            Edit(pulse_w),
            Edit(trg_divide),
            Separator("Internal trigger"),
            Edit(trg_period),
            Action("Force manual trigger", lambda: log.info("manual trigger")),
        ],
        columns=2,
    )

    interlocks = Menu(
        "Interlock chain",
        [
            Separator("External"),
            Permit(permit_slow, "Slow"),
            Permit(permit_fast, "Fast"),
            ColumnBreak(),
            Separator("Internal"),
            Permit(permit_evr, "EVR", software_latch=True),
            Permit(permit_network, "Ethernet", software_latch=True),
            Permit(permit_rf_control, "RF ctrl.", software_latch=True),
            Permit(permit_housekeeping, "Temps.", software_latch=True),
            Permit(permit_sum, "RF Sum"),
            Action("Reset All", lambda: None),
        ],
        columns=3,
    )

    evr = Menu(
        "Event Receiver",
        [
            Status(evr_ts_valid, "Timestamp"),
            Value(evr_timestamp, "", fmt=ts_to_str),
            Value(evr_gt_reset_count, "RST cnt"),
            Action("Reset EVR", lambda: None),
            Separator("Gb Transceiver"),
            Value(evr_gt_f_ref, "Ref", prec=0),
            Value(evr_gt_f_rx, "RX", prec=0),
            Value(evr_gt_status, "RX, CPLL, Align", fmt=lambda x: f"{x:03b}"),
            Separator("Events"),
            Edit(evr_evcode, "EV code"),
            Value(evr_event_count, "EV cnt"),
        ],
        columns=2,
    )

    rf_advanced = Menu(
        "Advanced RF settings",
        [
            Separator("Amplitude"),
            Edit(amp_loop_kp),
            Edit(amp_loop_ki),
            Action("Reset", lambda: amp_loop_reset.set(1)),
            Separator("Phase"),
            Edit(phs_loop_kp),
            Edit(phs_loop_ki),
            Action("Reset", lambda: phs_loop_reset.set(1)),
            Value(dac_enable, "Pulse, DAC en.", fmt=lambda x: f"{x:02b}"),
            Menu("CLK104", [Text("TODO")]),
        ],
        columns=2,
    )

    rf_controls = Menu(
        "RF controls",
        [
            Separator("Amplitude loop"),
            Edit(amp_loop_setpoint, "SP"),
            Value(amp_measured, "RBV"),
            Edit(amp_loop_enable, "Loop"),
            ColumnBreak(),
            Separator("Phase loop"),
            Edit(phs_loop_setpoint, "SP"),
            Value(phs_measured, "RBV"),
            Edit(phs_loop_enable, "Loop"),
            Text("Advanced", lambda: ">", goto=rf_advanced),
        ],
        columns=3,
    )

    system = Menu(
        "System",
        [
            LogView("Log Viewer"),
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

    telemetry = Menu(
        "Telemetry",
        [
            Menu("FPGA voltages", [Value(v) for v in volts], columns=2),
            Menu("Fans", [Edit(f) for f in fans], columns=2),
            Menu("RF Frontend", [], columns=2),
            Status(psu, ok=lambda v: v == 1),
        ],
        columns=2,
    )

    home = Menu(
        "ALS SHB LLRF",
        [
            Status(lambda: True, "Interlocks", goto=interlocks),
            Status(lambda: True, "EVR", goto=evr),
            Status(lambda: True, "Triggering", goto=trigger_and_pulse),
            Status(lambda: True, "RF control", goto=rf_controls),
            Status(lambda: True, "Telemetry", goto=telemetry),
            Status(lambda: True, "System", goto=system),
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
