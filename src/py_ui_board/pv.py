"""Data sources for widgets: softioc records, record names, plain functions.

A widget never talks to a record directly; it wraps whatever it gets with
`source()` and then uses the uniform interface:

    s.get()       current value
    s.set(v)      write (only if s.writable)
    s.text(v)     value formatted with precision / enum strings (no unit)
    s.label, s.egu, s.prec, s.lo, s.hi, s.enums, s.writable
"""

import math
import sys


def _record_wrapper():
    """softioc's RecordWrapper class, or None if softioc is not in use.
    (softioc is optional, and must be imported by the application first)"""
    mod = sys.modules.get("softioc.pythonSoftIoc")
    return getattr(mod, "RecordWrapper", None)


_ENUM_FIELDS = ["ZR", "ON", "TW", "TH", "FR", "FV", "SX", "SV", "EI", "NI", "TE", "EL", "TV", "TT", "FT", "FF"]
_OUT_TYPES = {"ao", "bo", "longout", "int64out", "mbbo", "stringout", "long_stringout", "waveform_out"}


def find_record(name):
    """Look up a softioc record by its full PV name"""
    rw = _record_wrapper()
    if rw is not None:
        for r in rw._RecordWrapper__Instances:
            if str(r) == name:
                return r
    raise KeyError(f"no softioc record named {name!r}")


class Source:
    """Base class. Subclasses override get() and optionally set()."""

    label = ""
    egu = ""
    prec = None
    lo = None
    hi = None
    enums = None  # list of strings for bi/bo/mbbi/mbbo
    writable = False

    def get(self):
        raise NotImplementedError

    def set(self, value):
        raise TypeError(f"{self.label} is read only")

    def text(self, value=None):
        """Format a value (default: the current one) as string, without unit"""
        if value is None:
            value = self.get()
        if value is None:
            return "---"
        if self.enums is not None and isinstance(value, (int, float)):
            i = int(value)
            return self.enums[i] if 0 <= i < len(self.enums) else str(i)
        if isinstance(value, float):
            if math.isnan(value):
                return "NaN"
            if self.prec is not None:
                return f"{value:.{self.prec}f}"
            return f"{value:g}"
        if isinstance(value, bool):
            return "ON" if value else "OFF"
        return str(value)


class FuncSource(Source):
    """Value from a python function (and optionally written by another one)"""

    def __init__(self, getter, setter=None, label="", egu="", prec=None, lo=None, hi=None, enums=None):
        self._get, self._set = getter, setter
        self.label, self.egu, self.prec = label, egu, prec
        self.lo, self.hi, self.enums = lo, hi, enums
        self.writable = setter is not None

    def get(self):
        return self._get()

    def set(self, value):
        if self._set is None:
            super().set(value)
        self._set(value)


class RecordSource(Source):
    """Wraps a softioc record (RecordWrapper). Metadata is read from the
    builder fields, so create widgets before LoadDatabase()/iocInit()."""

    def __init__(self, rec):
        self.rec = rec
        fields = self._fields(rec)
        self.rtype = type(rec._RecordWrapper__device).__name__
        self.label = fields.get("DESC") or str(rec)
        self.egu = fields.get("EGU", "")
        p = fields.get("PREC")
        self.prec = int(p) if p is not None else None
        lo = fields.get("DRVL", fields.get("LOPR"))
        hi = fields.get("DRVH", fields.get("HOPR"))
        self.lo = float(lo) if lo is not None else None
        self.hi = float(hi) if hi is not None else None
        if "ZNAM" in fields or "ONAM" in fields:
            self.enums = [fields.get("ZNAM", "0"), fields.get("ONAM", "1")]
        elif any(f + "ST" in fields for f in _ENUM_FIELDS):
            names = [fields.get(f + "ST") for f in _ENUM_FIELDS]
            while names and names[-1] is None:
                names.pop()
            self.enums = [n if n is not None else str(i) for i, n in enumerate(names)]
        self.writable = self.rtype in _OUT_TYPES

    @staticmethod
    def _fields(rec):
        try:
            b = rec._RecordWrapper__builder
            return dict(b._Record__fields) if b is not None else {}
        except AttributeError:
            return {}

    def get(self):
        return self.rec.get()

    def set(self, value):
        if not self.writable:
            super().set(value)
        self.rec.set(value)


class FakeRecord(Source):
    """Stand-in for a record, for demos and tests"""

    def __init__(self, value=0.0, label="", egu="", prec=None, lo=None, hi=None, enums=None, writable=False):
        self.value = value
        self.label, self.egu, self.prec = label, egu, prec
        self.lo, self.hi, self.enums, self.writable = lo, hi, enums, writable

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def source(x, **overrides):
    """Turn a record / record name / function / Source into a Source.
    Keyword arguments (label, egu, prec, lo, hi, enums) override the metadata."""
    if isinstance(x, Source):
        s = x
    elif isinstance(x, str):
        s = RecordSource(find_record(x))
    elif _record_wrapper() is not None and isinstance(x, _record_wrapper()):
        s = RecordSource(x)
    elif callable(x):
        s = FuncSource(x)
    else:
        raise TypeError(f"don't know how to display {x!r}")
    for k, v in overrides.items():
        if v is not None:
            setattr(s, k, v)
    return s
