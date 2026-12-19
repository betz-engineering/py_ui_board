"""Data sources for widgets: PV names, record objects, plain functions.

A widget never talks to a PV directly; it wraps whatever it gets with
`source()` and then uses the uniform Source interface:

    s.get()       current value (None: not available)
    s.set(v)      write (only if s.writable)
    s.text(v)     value formatted with precision / enum strings (no unit)
    s.label, s.desc, s.egu, s.prec, s.lo, s.hi, s.enums, s.writable, s.connected

PV names are resolved by the PV backend, which the application selects once,
before building its menus:

    from py_ui_board import pv
    pv.use("mock")      # MockSource: named FakeRecords, for demos and mockups
    pv.use("softioc")   # SoftIocSource: records of the softioc in this process
    pv.use("ca")        # CaSource: any IOC over Channel Access (pyepics)

So the same menu code runs as a mockup, on the real IOC or as a remote CA
client. Functions and Source objects (e.g. a FakeRecord without name) work
with any backend.
"""

from .base import DESC_CHARS, FuncSource, Source, SourceView
from .ca import CaSource
from .mock import FakeRecord, MockSource, load_fake_records
from .softioc import DbSource, RecordSource, SoftIocSource

__all__ = [
    "DESC_CHARS",
    "CaSource",
    "DbSource",
    "FakeRecord",
    "FuncSource",
    "MockSource",
    "RecordSource",
    "SoftIocSource",
    "Source",
    "SourceView",
    "backend",
    "load_fake_records",
    "source",
    "use",
]

BACKENDS = {"mock": MockSource, "softioc": SoftIocSource, "ca": CaSource}

_backend: type[Source] | None = None  # selected by use()
_in_use = False  # True once a name / object was resolved: use() can't switch any more


def use(backend: str | type[Source]):
    """Select the PV backend: one of BACKENDS by name, or a Source subclass
    implementing from_name(). Call it before building the menus."""
    global _backend
    if isinstance(backend, str):
        try:
            backend = BACKENDS[backend]
        except KeyError:
            raise ValueError(f"unknown PV backend {backend!r}, use one of {list(BACKENDS)}") from None
    if not (isinstance(backend, type) and issubclass(backend, Source)):
        raise TypeError(f"PV backend must be a Source subclass, not {backend!r}")
    if _in_use and backend is not _backend:
        raise RuntimeError("PV backend can't be changed: widgets already use the previous one")
    _backend = backend


def backend() -> type[Source]:
    """The selected PV backend (RuntimeError if use() wasn't called)"""
    if _backend is None:
        raise RuntimeError(f"no PV backend selected: call py_ui_board.pv.use({' | '.join(map(repr, BACKENDS))}) first")
    return _backend


def _reset():
    """forget the selected backend (for tests)"""
    global _backend, _in_use
    _backend, _in_use = None, False


def _from_object(x):
    """Source for a backend specific object (e.g. a softioc record), from the
    selected backend. An object which only another backend knows is an error."""
    if _backend is not None and (s := _backend.from_object(x)) is not None:
        return s
    for name, b in BACKENDS.items():
        if b is not _backend and b.from_object(x) is not None:
            raise RuntimeError(f"{x!r} needs the {b.__name__} backend: pv.use({name!r})")
    return None


def source(x, **overrides):
    """Turn a PV name / record object / function / Source into a Source.
    Keyword arguments (label, desc, egu, prec, lo, hi, enums, writable)
    override the metadata, in a SourceView: the Source itself, which other
    widgets may show too, is not changed."""
    global _in_use
    if isinstance(x, Source):
        s = x
    elif isinstance(x, str):
        s = backend().from_name(x)
        _in_use = True
    elif (s := _from_object(x)) is not None:  # before callable: softioc records are callable
        _in_use = True
    elif callable(x):
        s = FuncSource(x)
    else:
        raise TypeError(f"don't know how to display {x!r}")
    overrides = {k: v for k, v in overrides.items() if v is not None}
    return SourceView(s, **overrides) if overrides else s
