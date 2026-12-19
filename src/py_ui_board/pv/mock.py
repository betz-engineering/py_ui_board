"""Mock backend, pv.use("mock"): MockSources (alias FakeRecord) stand in for
real records, for demos, tests and mockups. load_fake_records() creates them
from an IOC dump."""

import csv

from .base import _DB_KINDS, _OUT_TYPES, FuncSource, Source, _apply_fields


class MockSource(Source):
    """Stand-in for a record, for demos, tests and mockups.

    With a name it is registered, and found by source(name) if the mock
    backend is selected (pv.use("mock")). Without a name it can still be passed
    to widgets directly, with any backend. Metadata can also be given as EPICS
    fields, like for softioc's builder (DESC, EGU, PREC, DRVL, DRVH, LOPR, HOPR,
    ZNAM, ONAM, ZRST, ...); the lower case arguments override them:

        FakeRecord(1.5, name="LLRF:AMP", DESC="Amplitude", EGU="MV", PREC=3, DRVL=0, DRVH=5, writable=True)

    Change the value from a background thread to animate a mockup.
    """

    registry: dict = {}  # name: MockSource, of all named ones

    @classmethod
    def from_name(cls, name):
        """A view of the named MockSource: shared value, own metadata (so
        overrides of one widget don't leak into others)"""
        try:
            rec = cls.registry[name]
        except KeyError:
            raise KeyError(f"no FakeRecord named {name!r}") from None
        setter = rec.set if rec.writable else None
        s = FuncSource(rec.get, setter, rec.label, rec.egu, rec.prec, rec.lo, rec.hi, rec.enums)
        s.desc = rec.desc
        return s

    def __init__(
        self,
        value=0.0,
        label="",
        egu="",
        prec=None,
        lo=None,
        hi=None,
        enums=None,
        writable=False,
        *,
        name=None,
        **fields,
    ):
        bad = [k for k in fields if not k.isupper()]
        if bad:
            raise TypeError(f"unexpected keyword arguments {bad} (EPICS fields are upper case)")
        if name is not None and name in self.registry:
            raise ValueError(f"duplicate FakeRecord {name!r}")
        self.value = value
        self.name = name
        _apply_fields(self, fields, name or "")
        for k, v in dict(label=label, egu=egu, prec=prec, lo=lo, hi=hi, enums=enums).items():
            if v is not None and v != "":
                setattr(self, k, v)
        self.writable = writable
        if name is not None:
            self.registry[name] = self

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


FakeRecord = MockSource  # the original name, used by existing mockups


def _parse_val(s, kind):
    """VAL string from an IOC dump -> python value (None: unsupported type)"""
    if kind is None:
        return None
    if kind == "string":
        return s or ""
    try:
        return float(s or 0) if kind == "double" else int(s or 0)
    except ValueError:
        return None


def load_fake_records(path: str):
    """Create a named FakeRecord for every record of an IOC dump (made with
    epics_db.dump_csv()), with the dumped value and metadata, for mockups.
    Names which already have a FakeRecord are skipped, so create hand-made ones
    (e.g. animated) before. Returns {name: FakeRecord} of the new ones."""
    recs = {}
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            rtype, fields = recs.setdefault(row["name"], (row["type"], {}))
            fields[row["field"]] = row["value"]
    new = {}
    for name, (rtype, fields) in recs.items():
        if name in MockSource.registry:
            continue
        value = _parse_val(fields.pop("VAL", None), _DB_KINDS.get(rtype))
        new[name] = MockSource(value, name=name, writable=rtype in _OUT_TYPES, **fields)
    return new
