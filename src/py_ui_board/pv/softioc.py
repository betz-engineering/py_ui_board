"""softioc backend: python (builder) records and records of the IOC database,
for a GUI running in the same process as the IOC."""

import sys

from .base import _DB_KINDS, _ENUM_FIELDS, _OUT_TYPES, Source, _apply_fields

_META_FIELDS = ["DESC", "EGU", "PREC", "DRVL", "DRVH", "LOPR", "HOPR", "ZNAM", "ONAM"] + [
    f + "ST" for f in _ENUM_FIELDS
]


def _record_wrapper():
    """softioc's RecordWrapper class, or None if softioc is not in use.
    (softioc is optional, and must be imported by the application first)"""
    mod = sys.modules.get("softioc.pythonSoftIoc")
    return getattr(mod, "RecordWrapper", None)


class RecordSource(Source):
    """Wraps a softioc record (RecordWrapper). Metadata is read from the
    builder fields, so create widgets before LoadDatabase()/iocInit()."""

    def __init__(self, rec):
        self.rec = rec
        self.rtype = type(rec._RecordWrapper__device).__name__
        _apply_fields(self, self._fields(rec), str(rec))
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


class DbSource(Source):
    """Any record of the IOC database by name, also ones without a python
    RecordWrapper (e.g. loaded from a .db file by softioc.devIocStats()).
    Metadata is available once the database is loaded, values after iocInit().

    set() processes the record in the calling thread. Don't write records
    which forward-link into python records (GIL vs. record lock deadlock).
    Records without an _OUT_TYPES type (e.g. the sub record ioc:SYSRESET)
    can be made writable with source(name, writable=True)."""

    def __init__(self, name: str):
        from .. import epics_db

        self._db = epics_db
        self.name = name
        self.rtype, fields = epics_db.static_fields(name, _META_FIELDS)
        self.kind = _DB_KINDS.get(self.rtype)
        if self.kind is None:
            raise TypeError(f"{name}: record type {self.rtype} is not supported")
        _apply_fields(self, fields, name)
        self.writable = self.rtype in _OUT_TYPES

    def get(self):
        if not self._db.ioc_running():
            return None
        return self._db.get_value(self.name, self.kind)

    def set(self, value):
        if not self.writable:
            super().set(value)
        self._db.put_value(self.name, self.kind, value)
