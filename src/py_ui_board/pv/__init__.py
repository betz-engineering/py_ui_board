"""Data sources for widgets: softioc records, record names, plain functions.

A record name is looked up among the named FakeRecords first, then among the
python (builder) records. Names of records which only exist in the IOC
database (e.g. from softioc.devIocStats()) fall back to DbSource. So the same
widget code runs as a mockup (FakeRecords with the real PV names) or on the
real IOC. load_fake_records() creates these FakeRecords from an IOC dump.

A widget never talks to a record directly; it wraps whatever it gets with
`source()` and then uses the uniform interface:

    s.get()       current value
    s.set(v)      write (only if s.writable)
    s.text(v)     value formatted with precision / enum strings (no unit)
    s.label, s.egu, s.prec, s.lo, s.hi, s.enums, s.writable
"""

from .base import DESC_CHARS, FuncSource, Source
from .mock import FakeRecord, _fake_records, load_fake_records
from .softioc import DbSource, RecordSource, _record_wrapper

__all__ = [
    "DESC_CHARS",
    "DbSource",
    "FakeRecord",
    "FuncSource",
    "RecordSource",
    "Source",
    "find_record",
    "load_fake_records",
    "source",
]


def find_record(name: str):
    """Look up a record by its full PV name: a named FakeRecord, or else a
    softioc (python) record"""
    if name in _fake_records:
        return _fake_records[name]
    rw = _record_wrapper()
    if rw is not None:
        for r in rw._RecordWrapper__Instances:
            if str(r) == name:
                return r
    raise KeyError(f"no softioc record named {name!r}")


def source(x, **overrides):
    """Turn a record / record name / function / Source into a Source.
    Keyword arguments (label, desc, egu, prec, lo, hi, enums) override the metadata."""
    if isinstance(x, Source):
        s = x
    elif isinstance(x, str):
        try:
            rec = find_record(x)
        except KeyError:
            if _record_wrapper() is None:
                raise
            rec = None
        if isinstance(rec, FakeRecord):
            # own metadata (overrides must not leak into other users), shared value
            s = FuncSource(
                rec.get, rec.set if rec.writable else None, rec.label, rec.egu, rec.prec, rec.lo, rec.hi, rec.enums
            )
            s.desc = rec.desc
        elif rec is not None:
            s = RecordSource(rec)
        else:
            s = DbSource(x)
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
