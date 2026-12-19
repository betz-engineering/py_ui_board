"""Channel Access backend, pv.use("ca"): for a GUI running outside the IOC
(e.g. on a Raspberry Pi), as a CA client. Needs pyepics (pip install pyepics)."""

import time

from .base import _OUT_TYPES, DESC_CHARS, Source


class CaSource(Source):
    """A PV over Channel Access (pyepics).

    Never blocks the GUI: value and metadata (EGU, PREC, limits, enum strings)
    arrive with the CA monitor of the PV and are cached. DESC (label / help
    text) and RTYP (writable: output record types only) are monitored on the
    extra channels <record>.DESC and <record>.RTYP. Until connected, the label
    is the PV name and get() returns None.

    There is one CaSource per PV name, shared by all widgets which show it.
    """

    registry: dict = {}  # name: CaSource

    @classmethod
    def from_name(cls, name):
        s = cls.registry.get(name)
        if s is None:
            s = cls.registry[name] = cls(name)
        return s

    @classmethod
    def wait_connected(cls, timeout=2.0):
        """Wait until all PVs created so far are connected with all their
        metadata, at most `timeout` s. Optional, saves a few frames showing PV
        names instead of labels at startup. Returns the names still missing."""
        t_end = time.monotonic() + timeout
        while True:
            missing = [name for name, s in cls.registry.items() if not s._complete()]
            if not missing or time.monotonic() >= t_end:
                return missing
            time.sleep(0.02)

    @classmethod
    def close_all(cls):
        """Disconnect all PVs (forget them: from_name() makes new ones)"""
        for s in cls.registry.values():
            for p in (s._pv, s._desc_pv, s._rtyp_pv):
                p.disconnect()
        cls.registry.clear()

    def __init__(self, name: str):
        import epics

        self.name = name
        self.label = name
        self._value = None
        self._connected = False
        self._rtype = None
        record = name.split(".")[0]  # name may include a field: REC.VAL
        # callbacks run in a CA thread: they only assign attributes
        self._pv = epics.PV(
            name, form="ctrl", auto_monitor=True, callback=self._on_value, connection_callback=self._on_connection
        )
        self._desc_pv = epics.PV(record + ".DESC", auto_monitor=True, callback=self._on_desc)
        self._rtyp_pv = epics.PV(record + ".RTYP", auto_monitor=True, callback=self._on_rtyp)

    # ------------------------------------------------- CA callbacks (CA thread)
    def _on_connection(self, conn, **kw):
        self._connected = conn
        if not conn:
            self._value = None  # no stale values: the GUI shows ---

    def _on_value(self, value, units=None, precision=None, enum_strs=None, **kw):
        self.egu = units or ""
        self.prec = precision
        self.enums = list(enum_strs) if enum_strs else None
        self.lo, self.hi = _limits(kw)
        self._value = value

    def _on_desc(self, value, **kw):
        self.label = value or self.name
        self.desc = (value or "")[:DESC_CHARS]

    def _on_rtyp(self, value, **kw):
        self._rtype = value

    # ------------------------------------------------------ Source interface
    @property
    def connected(self):
        return self._connected and self._value is not None

    @property
    def writable(self):
        """output records only (like the other backends), if CA allows writes"""
        return self._rtype in _OUT_TYPES and bool(self._pv.write_access)

    def get(self):
        return self._value if self._connected else None

    def _put(self, value):
        if not self._connected:
            raise RuntimeError(f"can't write {self.name}: not connected")
        self._pv.put(value, wait=False)

    def _complete(self):
        """connected, with value, DESC and RTYP"""
        return self.connected and self._desc_pv.connected and self._rtype is not None


def _limits(kw):
    """(lo, hi) from the CA ctrl data: control limits (DRVL / DRVH for output
    records), else display limits (LOPR / HOPR). (None, None) if neither is set."""
    for lo, hi in (
        (kw.get("lower_ctrl_limit"), kw.get("upper_ctrl_limit")),
        (kw.get("lower_disp_limit"), kw.get("upper_disp_limit")),
    ):
        if lo is not None and hi is not None and lo < hi:
            return float(lo), float(hi)
    return None, None
