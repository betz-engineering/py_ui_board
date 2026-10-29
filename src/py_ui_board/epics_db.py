"""ctypes access to the EPICS database of the running softioc, for records
which have no python RecordWrapper (e.g. the ones loaded by devIocStats()).

Metadata comes from dbStaticLib (available as soon as the .db file is loaded),
values from dbGetField / dbPutField (only after iocInit()).

records() / dump_csv() list every record of the IOC with its fields, e.g. in
the IOC REPL:

    from py_ui_board.epics_db import dump_csv
    dump_csv("pvs.csv")
"""

import csv
from ctypes import addressof, c_char, c_char_p, c_double, c_int, c_int32, c_long, c_uint16, c_void_p
from functools import cache
from types import SimpleNamespace


@cache
def _lib():
    from epicscorelibs.ioc import dbCore
    from softioc import fields, imports

    def fn(name, restype, *argtypes):
        f = dbCore[name]  # fresh function object, don't touch the shared one
        f.restype, f.argtypes = restype, argtypes
        return f

    return SimpleNamespace(
        pdbbase=c_void_p.in_dll(dbCore, "pdbbase"),
        interruptAccept=c_int.in_dll(dbCore, "interruptAccept"),
        dbAllocEntry=fn("dbAllocEntry", c_void_p, c_void_p),
        dbFreeEntry=fn("dbFreeEntry", None, c_void_p),
        dbFindRecord=fn("dbFindRecord", c_long, c_void_p, c_char_p),
        dbFindField=fn("dbFindField", c_long, c_void_p, c_char_p),
        dbGetRecordTypeName=fn("dbGetRecordTypeName", c_char_p, c_void_p),
        dbGetString=fn("dbGetString", c_char_p, c_void_p),
        dbIsDefaultValue=fn("dbIsDefaultValue", c_int, c_void_p),
        dbIsAlias=fn("dbIsAlias", c_int, c_void_p),
        dbFirstRecordType=fn("dbFirstRecordType", c_long, c_void_p),
        dbNextRecordType=fn("dbNextRecordType", c_long, c_void_p),
        dbFirstRecord=fn("dbFirstRecord", c_long, c_void_p),
        dbNextRecord=fn("dbNextRecord", c_long, c_void_p),
        dbGetRecordName=fn("dbGetRecordName", c_char_p, c_void_p),
        dbFirstField=fn("dbFirstField", c_long, c_void_p, c_int),
        dbNextField=fn("dbNextField", c_long, c_void_p, c_int),
        dbGetFieldName=fn("dbGetFieldName", c_char_p, c_void_p),
        db_get_field=imports.db_get_field,
        db_put_field_process=imports.db_put_field_process,
        # kind: (DBR type, ctypes buffer)
        kinds={
            "double": (fields.DBF_DOUBLE, c_double),
            "long": (fields.DBF_LONG, c_int32),
            "enum": (fields.DBF_ENUM, c_uint16),
            "string": (fields.DBF_STRING, c_char * 40),
        },
    )


def ioc_running():
    """True once iocInit() is done (dbGetField / dbPutField are safe)"""
    return bool(_lib().interruptAccept.value)


def static_fields(name, fields):
    """Record type and the non-default values of `fields` (as strings) of
    record `name`. Works before iocInit. KeyError if there is no such record."""
    lib = _lib()
    entry = lib.dbAllocEntry(lib.pdbbase.value)
    try:
        if lib.dbFindRecord(entry, name.encode()) != 0:
            raise KeyError(f"no record named {name!r} (python or database)")
        rtype = lib.dbGetRecordTypeName(entry).decode()
        vals = {}
        for f in fields:
            if lib.dbFindField(entry, f.encode()) == 0 and not lib.dbIsDefaultValue(entry):
                s = lib.dbGetString(entry)
                if s:
                    vals[f] = s.decode(errors="replace")
        return rtype, vals
    finally:
        lib.dbFreeEntry(entry)


def records(all_fields=False):
    """Yield (name, rtype, {field: string}) for every record of the IOC (no
    aliases). Fields: VAL plus the non-default ones settable in a .db file, or
    all of those with all_fields=True. After iocInit the values are live, but
    read without locking: fine for diagnostics, not for control."""
    lib = _lib()
    entry = lib.dbAllocEntry(lib.pdbbase.value)
    try:
        st = lib.dbFirstRecordType(entry)
        while st == 0:
            rtype = lib.dbGetRecordTypeName(entry).decode()
            sr = lib.dbFirstRecord(entry)
            while sr == 0:
                if not lib.dbIsAlias(entry):
                    fields = {}
                    sf = lib.dbFirstField(entry, 1)  # 1: only fields settable in a .db file
                    while sf == 0:
                        f = lib.dbGetFieldName(entry).decode()
                        if f == "VAL" or all_fields or not lib.dbIsDefaultValue(entry):
                            s = lib.dbGetString(entry)
                            if s is not None:
                                fields[f] = s.decode(errors="replace")
                        sf = lib.dbNextField(entry, 1)
                    yield lib.dbGetRecordName(entry).decode(), rtype, fields
                sr = lib.dbNextRecord(entry)
            st = lib.dbNextRecordType(entry)
    finally:
        lib.dbFreeEntry(entry)


def dump_csv(path, all_fields=False):
    """Write all records to a csv file, one row per field:
    name, type, field, value. Returns the number of records."""
    n = 0
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "type", "field", "value"])
        for name, rtype, fields in records(all_fields):
            n += 1
            for f, v in fields.items():
                w.writerow([name, rtype, f, v])
    return n


def get_value(name, kind):
    """Current value of `name` (kind: double, long, enum or string)"""
    lib = _lib()
    dbr, ctype = lib.kinds[kind]
    buf = ctype()
    lib.db_get_field(name, dbr, addressof(buf), 1)
    return buf.value.decode(errors="replace") if kind == "string" else buf.value


def put_value(name, kind, value):
    """Write `value` to `name` and process the record (in the calling thread)"""
    lib = _lib()
    if not ioc_running():
        raise RuntimeError(f"can't write {name}: IOC is not running")
    dbr, ctype = lib.kinds[kind]
    buf = ctype()
    if kind == "string":
        buf.value = str(value).encode()[:39]
    else:
        buf.value = float(value) if kind == "double" else int(value)
    lib.db_put_field_process(name, dbr, addressof(buf), 1, True)
