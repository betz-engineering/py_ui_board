"""The Source interface shared by all PV backends, and FuncSource (python
functions), which works without any backend."""

import math
from abc import ABC, abstractmethod

_ENUM_FIELDS = ["ZR", "ON", "TW", "TH", "FR", "FV", "SX", "SV", "EI", "NI", "TE", "EL", "TV", "TT", "FT", "FF"]
_OUT_TYPES = {"ao", "bo", "longout", "int64out", "mbbo", "stringout", "long_stringout", "waveform_out"}
# record types DbSource / load_fake_records support, and how their VAL is transported
_DB_KINDS = {
    **dict.fromkeys(["ai", "ao", "calc", "calcout", "sub"], "double"),
    **dict.fromkeys(["longin", "longout"], "long"),
    **dict.fromkeys(["bi", "bo", "mbbi", "mbbo"], "enum"),
    **dict.fromkeys(["stringin", "stringout"], "string"),
}
DESC_CHARS = 28  # the DESC field is clipped to this length for Source.desc (title bar)


class Source(ABC):
    """A value shown by a widget, with its metadata.

    Subclasses implement get() and, if writable, _put(). A PV backend
    (MockSource, SoftIocSource, CaSource) also implements from_name(), and
    from_object() if it has its own record objects; pv.use() selects which
    backend resolves names for source().

    The metadata attributes are the ones of the backend; it may update them
    any time (e.g. when a CA channel connects). Overrides of the user (e.g.
    Value(pv, label="Amp")) live in a SourceView on top."""

    label = ""
    desc = ""  # help text, shown in the title bar while the row is selected
    egu = ""
    prec: int | None = None
    lo: float | None = None
    hi: float | None = None
    enums: list[str] | None = None  # list of strings for bi/bo/mbbi/mbbo
    writable = False
    connected = True  # False: no value available (e.g. CA channel disconnected)

    META = ("label", "desc", "egu", "prec", "lo", "hi", "enums", "writable")  # can be overridden

    @classmethod
    def from_name(cls, name: str) -> "Source":
        """Source for the PV `name`. KeyError if there is no such PV."""
        raise KeyError(f"{cls.__name__} can't look up PV names ({name!r})")

    @classmethod
    def from_object(cls, obj) -> "Source | None":
        """Source for a backend specific object (e.g. a softioc record), or
        None if `obj` is not one of them."""
        return None

    @abstractmethod
    def get(self):
        """current value, None if not available"""

    def set(self, value) -> None:
        """write `value` (RuntimeError if not connected, TypeError if not writable)"""
        if not self.connected:
            raise RuntimeError(f"{self.label} is not connected")
        if not self.writable:
            raise TypeError(f"{self.label} is read only")
        self._put(value)

    def _put(self, value) -> None:
        """write `value`, implemented by backends which can"""
        raise TypeError(f"{self.label} can't be written")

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


def _apply_fields(s: Source, fields, name: str):
    """Set the metadata of Source `s` from a {field: string} dict"""
    s.label = fields.get("DESC") or name
    s.desc = (fields.get("DESC") or "")[:DESC_CHARS]
    s.egu = fields.get("EGU", "")
    p = fields.get("PREC")
    s.prec = int(p) if p is not None else None
    # drive limits, else display limits. Like in EPICS, a missing one is 0
    # (dumps leave out default values); they apply only if hi > lo
    for flo, fhi in (("DRVL", "DRVH"), ("LOPR", "HOPR")):
        if flo in fields or fhi in fields:
            s.lo, s.hi = float(fields.get(flo, 0)), float(fields.get(fhi, 0))
            break
    else:
        s.lo = s.hi = None
    if "ZNAM" in fields or "ONAM" in fields:
        s.enums = [fields.get("ZNAM", "0"), fields.get("ONAM", "1")]
    elif any(f + "ST" in fields for f in _ENUM_FIELDS):
        names = [fields.get(f + "ST") for f in _ENUM_FIELDS]
        while names and names[-1] is None:
            names.pop()
        s.enums = [n if n is not None else str(i) for i, n in enumerate(names)]


class FuncSource(Source):
    """Value from a python function (and optionally written by another one)"""

    def __init__(self, getter, setter=None, label="", egu="", prec=None, lo=None, hi=None, enums=None):
        self._get, self._set = getter, setter
        self.label, self.egu, self.prec = label, egu, prec
        self.lo, self.hi, self.enums = lo, hi, enums
        self.writable = setter is not None

    def get(self):
        return self._get()

    def _put(self, value):
        if self._set is None:
            super()._put(value)
        self._set(value)


class SourceView(Source):
    """`base` with some metadata overridden, e.g. for Value(pv, label="Amp").
    Value, writes and all other metadata are the ones of `base`, live. So
    several widgets can show one Source with their own labels."""

    def __init__(self, base: Source, **overrides):
        bad = set(overrides) - set(self.META)
        if bad:
            raise TypeError(f"unknown metadata {sorted(bad)}, valid: {self.META}")
        self.base = base
        self.overrides = overrides

    def get(self):
        return self.base.get()

    def _put(self, value):
        self.base._put(value)

    @property
    def connected(self):
        return self.base.connected

    def __getattr__(self, name):
        """other attributes of the base (e.g. DbSource.rtype)"""
        if name == "base":
            raise AttributeError(name)
        return getattr(self.base, name)


def _meta_property(name):
    def get(self):
        return self.overrides[name] if name in self.overrides else getattr(self.base, name)

    return property(get, doc=f"{name}: overridden, else the one of the base")


for _name in Source.META:
    setattr(SourceView, _name, _meta_property(_name))
