"""CaSource (Channel Access backend): with a stub of epics.PV, and once with
a real softioc + pyepics, both on localhost (run: pytest)"""

import subprocess
import sys
import types

import pytest

from py_ui_board import Check, Edit, Status, Value, pv, source


class StubPV:
    """stand-in for epics.PV: the test plays the CA server with connect() etc."""

    def __init__(self, pvname, form="time", auto_monitor=None, callback=None, connection_callback=None):
        self.pvname, self.callback, self.connection_callback = pvname, callback, connection_callback
        self.connected = self.write_access = False
        self.puts = []
        PVS.setdefault(pvname, []).append(self)

    def connect(self, value, write_access=True, **ctrl):
        """the channel connects and sends its first monitor update"""
        self.connected, self.write_access = True, write_access
        if self.connection_callback:
            self.connection_callback(pvname=self.pvname, conn=True, pv=self)
        self.update(value, **ctrl)

    def update(self, value, **ctrl):
        self.callback(pvname=self.pvname, value=value, **ctrl)

    def lose(self):
        """the IOC goes away"""
        self.connected = False
        if self.connection_callback:
            self.connection_callback(pvname=self.pvname, conn=False, pv=self)

    def put(self, value, wait=False):
        self.puts.append(value)

    def disconnect(self):
        self.connected = False


PVS: dict = {}  # name: [StubPV, ...]


def chan(name):
    """the one StubPV of channel `name`"""
    (p,) = PVS[name]
    return p


def connect_record(name, value, desc, rtype, **ctrl):
    chan(name).connect(value, **ctrl)
    chan(name + ".DESC").connect(desc)
    chan(name + ".RTYP").connect(rtype)


@pytest.fixture
def ca(monkeypatch):
    PVS.clear()
    monkeypatch.setitem(sys.modules, "epics", types.SimpleNamespace(PV=StubPV))
    pv.use("ca")


AO = dict(units="MV", precision=3, lower_ctrl_limit=0.0, upper_ctrl_limit=5.0, lower_disp_limit=0, upper_disp_limit=5)


def test_ca_before_connect(ca):
    """not connected yet: the PV name as label, no value, no edits"""
    v, e = Value("CA:AMP"), Edit("CA:AMP")
    assert (v.label, v.desc, v.src.get(), v.src.connected, v.src.writable) == ("CA:AMP", "", None, False, False)
    assert v.value_text() == "---"
    assert not e.activate(None)
    assert pv.CaSource.wait_connected(timeout=0.05) == ["CA:AMP"]


def test_ca_metadata(ca):
    v, e = Value("CA:AMP"), Edit("CA:AMP")
    mine = Value("CA:AMP", label="Amp")
    assert source("CA:AMP") is v.src is e.src  # one CaSource per PV ...
    assert len(PVS["CA:AMP"]) == 1  # ... with one set of channels
    connect_record("CA:AMP", 1.5, "Amplitude", "ao", **AO)
    s = v.src
    assert (s.label, s.egu, s.prec, s.lo, s.hi, s.enums, s.writable) == ("Amplitude", "MV", 3, 0, 5, None, True)
    assert (v.label, v.desc, v.value_text(), e.step) == ("Amplitude", "Amplitude", "1.500 MV", 0.001)
    assert mine.label == "Amp"  # override survives the DESC update
    assert pv.CaSource.wait_connected(timeout=0) == []
    chan("CA:AMP.DESC").update("A very long description of the amplitude")
    assert (v.label, v.desc) == ("A very long description of the amplitude", "A very long description of t")


def test_ca_enum_and_limits(ca):
    st, chk = Status("CA:OK"), Check("CA:LOOP:RBV", output_pv="CA:LOOP")
    connect_record("CA:OK", 1, "", "bi", enum_strs=("FAIL", "OK"))
    assert (st.label, st.src.text(), st.state(), st.src.writable) == ("CA:OK", "OK", True, False)  # no DESC: name
    connect_record("CA:LOOP:RBV", 0, "Loop", "bi", enum_strs=("Open", "Closed"))
    assert not chk.selectable  # output not connected yet
    connect_record("CA:LOOP", 0, "Loop SP", "bo", write_access=False)
    assert not chk.selectable  # CA access security: read only
    chan("CA:LOOP").connect(0, write_access=True)
    assert chk.selectable
    chk.activate(None)
    assert chan("CA:LOOP").puts == [1]

    rbv = source("CA:RBV")  # ai: ctrl limits are LOPR / HOPR
    connect_record("CA:RBV", 1.25, "RBV", "ai", lower_ctrl_limit=-1.0, upper_ctrl_limit=2.0)
    assert (rbv.lo, rbv.hi) == (-1, 2)
    ao = source("CA:AO")  # DRVL = DRVH = 0: display limits
    lims = dict(lower_ctrl_limit=0.0, upper_ctrl_limit=0.0, lower_disp_limit=0.0, upper_disp_limit=3.0)
    connect_record("CA:AO", 0.0, "AO", "ao", **lims)
    assert (ao.lo, ao.hi) == (0, 3)
    n = source("CA:N.VAL")  # with a field: DESC / RTYP of the record
    chan("CA:N.VAL").connect(7)
    chan("CA:N.DESC").connect("Count")
    chan("CA:N.RTYP").connect("longout")
    assert (n.label, n.get(), n.lo, n.hi, n.writable) == ("Count", 7, None, None, True)


def test_ca_edit_and_disconnect(ca):
    e = Edit("CA:AMP")
    connect_record("CA:AMP", 1.5, "Amplitude", "ao", **AO)
    assert e.activate(None)
    e.adjust(2)
    e.commit()
    assert chan("CA:AMP").puts == [1.502]

    chan("CA:AMP").lose()  # IOC gone: no stale value, no writes
    assert (e.src.get(), e.src.connected, e.src.text()) == (None, False, "---")
    assert not e.activate(None)
    with pytest.raises(RuntimeError, match="not connected"):
        e.src.set(1.0)
    assert e.label == "Amplitude"  # metadata kept for the reconnect
    chan("CA:AMP").connect(1.0, **AO)
    assert e.value_text() == "1.000 MV"


def test_ca_close_all(ca):
    s = source("CA:AMP")
    pv.CaSource.close_all()
    assert pv.CaSource.registry == {}
    assert source("CA:AMP") is not s


# ---------------------------------------- real softioc and pyepics, localhost
_IOC = """
import time
from softioc import asyncio_dispatcher, builder, softioc
builder.SetDeviceName("CAT")
builder.aOut("AMP", initial_value=1.5, EGU="MV", PREC=3, DRVL=0, DRVH=5, DESC="Amplitude")
builder.mbbIn("SRC", "Manual", "MRF", initial_value=1, DESC="Trigger source")
builder.LoadDatabase()
softioc.iocInit(asyncio_dispatcher.AsyncioDispatcher())
print("READY", flush=True)
time.sleep(30)
"""

_CLIENT = """
import subprocess, sys, time
ioc = subprocess.Popen([sys.executable, "-c", sys.argv[1]], stdout=subprocess.PIPE, text=True)
assert ioc.stdout.readline().strip() == "READY"

from py_ui_board import Edit, Value, pv
pv.use("ca")
amp, src = Edit("CAT:AMP"), Value("CAT:SRC")
assert pv.CaSource.wait_connected(timeout=5) == []
s = amp.src
assert (s.label, s.egu, s.prec, s.lo, s.hi, s.writable) == ("Amplitude", "MV", 3, 0, 5, True), vars(s)
assert (src.label, src.value_text(), src.src.writable) == ("Trigger source", "MRF", False)
assert amp.activate(None)
amp.adjust(10)
amp.commit()  # 1.51, written and read back through the monitor
t_end = time.monotonic() + 5
while amp.value_text() != "1.510 MV" and time.monotonic() < t_end:
    time.sleep(0.02)
assert amp.value_text() == "1.510 MV", amp.value_text()

ioc.kill()
ioc.wait()
t_end = time.monotonic() + 10
while s.connected and time.monotonic() < t_end:
    time.sleep(0.05)
assert (s.connected, s.get(), s.text()) == (False, None, "---")
pv.CaSource.close_all()
print("OK")
"""


def _free_port():
    import socket

    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        return sk.getsockname()[1]


def test_ca_softioc():
    """the GUI as a CA client of a softioc in another process"""
    import os

    pytest.importorskip("epics")
    pytest.importorskip("softioc")
    port = str(_free_port())
    env = dict(
        # none of the user's CA setup (e.g. EPICS_CA_NAME_SERVERS: an unreachable
        # name server makes libca hang for 30 s at exit)
        {k: v for k, v in os.environ.items() if not k.startswith("EPICS_")},
        # stay on localhost: no broadcasts, no beacons, no other IOCs
        EPICS_CA_SERVER_PORT=port,
        EPICS_CAS_SERVER_PORT=port,
        EPICS_CA_ADDR_LIST="127.0.0.1",
        EPICS_CA_AUTO_ADDR_LIST="NO",
        EPICS_CAS_INTF_ADDR_LIST="127.0.0.1",
        EPICS_CAS_BEACON_ADDR_LIST="127.0.0.1",
        EPICS_CAS_AUTO_BEACON_ADDR_LIST="NO",
    )
    r = subprocess.run([sys.executable, "-c", _CLIENT, _IOC], capture_output=True, text=True, timeout=60, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK" in r.stdout
