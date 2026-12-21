"""Menu / widget library for the 256 x 64 greyscale OLED of the ui_board.

The simulator lives in py_ui_board.drivers.sim (not imported here).
"""

__version__ = "0.1.0"

from .drivers.ui_board_base import BOARD_TYPE, EV
from .gfx import Canvas
from .gui import Confirm, Gui, Menu, Screen
from .items import (
    Action,
    Back,
    Bar,
    Check,
    ColumnBreak,
    Edit,
    Help,
    IpEdit,
    Item,
    Link,
    Permit,
    Separator,
    Status,
    Text,
    Value,
    fmt_bytes,
)
from .log_view import LogDetail, LogHandler, LogView
from .pv import (
    CaSource,
    DbSource,
    FakeRecord,
    FuncSource,
    MockSource,
    RecordSource,
    SoftIocSource,
    Source,
    load_fake_records,
    source,
)

__all__ = [
    "BOARD_TYPE",
    "EV",
    "Canvas",
    "Confirm",
    "Gui",
    "LogHandler",
    "LogView",
    "LogDetail",
    "Menu",
    "Screen",
    "Action",
    "Back",
    "Bar",
    "fmt_bytes",
    "Check",
    "ColumnBreak",
    "Edit",
    "Help",
    "IpEdit",
    "Item",
    "Link",
    "Permit",
    "Separator",
    "Status",
    "Text",
    "Value",
    "CaSource",
    "DbSource",
    "FakeRecord",
    "FuncSource",
    "MockSource",
    "RecordSource",
    "SoftIocSource",
    "Source",
    "load_fake_records",
    "source",
]
