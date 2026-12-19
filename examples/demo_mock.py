#!/usr/bin/env python3
"""The demo GUI with mockups of all PVs: no EPICS needed.

The PVs are FakeRecords, created from the IOC dump ioc_dump.csv and animated
by a background thread.
"""

import argparse
import logging
import threading

from common import BOARD_HELP, DUMP, add_board_args, build, open_board, simulate

from py_ui_board import Gui, load_fake_records, pv


def main():
    ap = argparse.ArgumentParser(description=__doc__ + BOARD_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_board_args(ap)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)

    pv.use("mock")  # PV names are looked up among the FakeRecords
    recs = load_fake_records(DUMP)  # {name: FakeRecord}

    def get(name):
        return recs[name].value

    def put(name, value):
        recs[name].value = value

    threading.Thread(target=simulate, args=(get, put), daemon=True).start()

    Gui(open_board(args), build(), idle_timeout=60).run()


if __name__ == "__main__":
    main()
