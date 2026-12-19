#!/usr/bin/env python3
"""The demo GUI as a Channel Access client (pyepics): it shows the PVs of an
IOC running elsewhere, e.g. the GUI can run on an independent Raspberry Pi.

The PVs come from demo_softioc.py, start it first:

    python demo_softioc.py    # in one terminal (or on another machine)
    python demo_ca.py         # in another one

The usual EPICS environment variables apply (EPICS_CA_ADDR_LIST, ...).
"""

import argparse
import logging

from common import BOARD_HELP, add_board_args, build, log, open_board

from py_ui_board import Gui, pv


def main():
    ap = argparse.ArgumentParser(description=__doc__ + BOARD_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_board_args(ap)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)

    pv.use("ca")  # PV names are Channel Access PVs
    home = build()
    missing = pv.CaSource.wait_connected(timeout=2)  # optional: saves a few frames showing PV names
    if missing:
        log.warning("%d PVs not connected (is demo_softioc.py running?), e.g. %s", len(missing), missing[0])

    Gui(open_board(args), home, idle_timeout=60).run()


if __name__ == "__main__":
    main()
