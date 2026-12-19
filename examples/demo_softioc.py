#!/usr/bin/env python3
"""The demo GUI running inside a python softioc.

The IOC serves the records of ioc_dump.csv over Channel Access, animated by a
background thread. The GUI runs in the asyncio loop of the softioc dispatcher,
next to the interactive IOC shell.

It doubles as a test IOC for CA clients, e.g. demo_ca.py or caget:

    python demo_softioc.py    # in one terminal (or on another machine)
    python demo_ca.py         # in another one
"""

import argparse
import asyncio
import csv
import logging
import threading

from common import BOARD_HELP, DUMP, P, add_board_args, build, open_board, simulate
from softioc import asyncio_dispatcher, builder, softioc

from py_ui_board import Gui, pv

# record type in the dump: softioc builder function
BUILDERS = {
    "ai": builder.aIn,
    "ao": builder.aOut,
    "bi": builder.boolIn,
    "bo": builder.boolOut,
    "mbbi": builder.mbbIn,
    "mbbo": builder.mbbOut,
    "longin": builder.longIn,
    "longout": builder.longOut,
    "stringin": builder.stringIn,
}
# fields copied from the dump (the others, e.g. DTYP / INP, are made by softioc)
FIELDS = {"DESC", "EGU", "PREC", "DRVL", "DRVH", "LOPR", "HOPR", "ZNAM", "ONAM", "ZRST", "ONST", "ONVL"}


def make_records():
    """A softioc record for every DEMO: record of the dump. Returns {name: record}."""
    dump = {}  # name: (record type, {field: value})
    with open(DUMP, newline="") as fh:
        for row in csv.DictReader(fh):
            dump.setdefault(row["name"], (row["type"], {}))[1][row["field"]] = row["value"]

    builder.SetDeviceName(P[:-1])
    recs = {}
    for name, (rtype, fields) in dump.items():
        if not name.startswith(P) or rtype not in BUILDERS:
            continue
        val = fields.get("VAL", "")
        value = val if rtype == "stringin" else float(val or 0) if rtype in ("ai", "ao") else int(val or 0)
        meta = {k: v for k, v in fields.items() if k in FIELDS}
        recs[name] = BUILDERS[rtype](name[len(P) :], initial_value=value, **meta)
    return recs


def main():
    ap = argparse.ArgumentParser(description=__doc__ + BOARD_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_board_args(ap)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)

    pv.use("softioc")  # PV names are looked up among the records of this IOC
    recs = make_records()
    home = build()  # before iocInit(): the python records give their metadata until then

    dispatcher = asyncio_dispatcher.AsyncioDispatcher()
    builder.LoadDatabase()
    softioc.iocInit(dispatcher)

    def get(name):
        return recs[name].get()

    def put(name, value):
        recs[name].set(value)

    threading.Thread(target=simulate, args=(get, put), daemon=True).start()

    async def run_gui():
        # the board is opened here, so all its calls come from the dispatcher thread
        await Gui(open_board(args), home, idle_timeout=60).async_run()

    asyncio.run_coroutine_threadsafe(run_gui(), dispatcher.loop)
    softioc.interactive_ioc(globals())


if __name__ == "__main__":
    main()
