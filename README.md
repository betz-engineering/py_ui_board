# py_ui_board

Python based GUI with widgets and menu for the **ui_board** front panel display:

* 256 x 64 OLED, 16 grey levels
* LEDs: `ui_board` (legacy) has a green power LED and one red/green LED,
  `ui_board_1u` has two RGB LEDs
* rotary encoder with push button, and on `ui_board_1u` a separate back button

It includes an SDL simulator (pygame-ce) with the same interface as the hardware
driver, so GUIs can be developed on a PC.

## Installation

```bash
pip install -e ".[dev]"  # from a checkout, for development
```

Dependencies: `pygame-ce`. `softioc` is optional (`pip install "py_ui_board[softioc]"`).

## Try it

```bash
python examples/demo.py            # ui_board_1u
python examples/demo.py --legacy   # ui_board
```

Simulator keys:

| Key        | Function                        |
|------------|---------------------------------|
| Left/Right | turn the encoder (also: mouse wheel) |
| Down    | push the encoder. Selects items. Long push = cancel / go back 1 level |
| Up  | back button (`ui_board_1u` only). Short push = go back. Long push = go home |


## Example code

```python
from softioc import asyncio_dispatcher, builder, softioc  # optional, any function works as a value source

from py_ui_board import Action, Check, Edit, Gui, LogView, Menu, Status, Text, Value
from py_ui_board.sim import UiBoard  # on the hardware: use the ui_board driver instead

builder.SetDeviceName("LLRF")
amp_sp = builder.aOut("AMP_SP", EGU="MV", PREC=3, DRVL=0, DRVH=5, DESC="Amplitude SP")
amp_rb = builder.aIn("AMP_RBV", EGU="MV", PREC=3, DESC="Amplitude")
trg_src = builder.mbbOut("TRG_SRC", "Manual", "MRF event", DESC="Trigger source")
ref_ok = builder.boolIn("REF_OK", DESC="Ref. clock")
pll_ok = builder.boolIn("PLL_OK", DESC="PLL locked")
permit = builder.boolIn("PERMIT", DESC="Permit")

# Label, unit, precision, limits and enum strings are taken from the record.
# Create the widgets before LoadDatabase() / iocInit().
llrf = Menu(
    "LLRF",
    [
        Edit(amp_sp),  # push to edit, turn, push to write
        Value(amp_rb),
        Edit("LLRF:TRG_SRC"),  # records can also be given by name
        Menu("Advanced", [...]),  # sub menu
    ],
)
clocks = Menu(
    "Clocks",
    [
        Status(ref_ok),
        Status(pll_ok, sticky=True),  # remembers errors until clicked
    ],
    columns=2,
)
interlock = Menu(
    "Interlock",
    [
        Check(permit),
        Action("Reset interlock", lambda: print("reset"), confirm="Reset interlock?"),
    ],
)
menu = Menu("Main menu", [llrf, clocks, interlock, LogView("Log")])

home = Menu(
    "RF Station",
    [
        Status(lambda: ref_ok.get() and pll_ok.get(), "Clocks", goto=clocks),
        Status(permit, "Interlock", goto=interlock),
        Value(amp_rb, label="Amp", goto=llrf),
        Text("IP", lambda: "10.0.0.1"),
        menu,
    ],
    columns=2,
    back=False,
    cursor_timeout=5,  # hide the cursor after 5 s without input
)

builder.LoadDatabase()
softioc.iocInit(asyncio_dispatcher.AsyncioDispatcher())

gui = Gui(UiBoard(), home)
gui.run()  # blocking; or call gui.tick() regularly (~25 Hz) from your own loop/thread
```

## Widgets

Menu rows (`py_ui_board.items`). Wherever a value is expected you can pass a softioc
record, a record name, a function, or a `Source`. The keyword arguments `label`, `egu`,
`prec`, `lo`, `hi`, `enums` override the metadata from the record.

Record names that are not python (builder) records are looked up in the IOC database
instead (`DbSource`), e.g. the ones loaded by `softioc.devIocStats("LLRF:ioc")`.
Their values show "---" until `iocInit()`. Only plain record types are supported
(ai/ao, longin/longout, bi/bo, mbbi/mbbo, stringin/stringout, calc/calcout, sub), and only
out records are writable unless you pass `writable=True`:

```python
Value("LLRF:ioc:MEM_FREE", prec=0)
Value("LLRF:ioc:UPTIME")
Action("Reboot IOC", lambda: source("LLRF:ioc:SYSRESET", writable=True).set(1), confirm="Reboot?")
```

For a mockup without hardware, give `FakeRecord`s the real PV names. Record names are
resolved to named FakeRecords first, so the same menu code runs as a mockup or on the IOC.
Metadata can be written as EPICS fields, like in the `builder` calls:

```python
# mockup.py
FakeRecord(1.5, name="LLRF:AMP", DESC="Amplitude", EGU="MV", PREC=3, DRVL=0, DRVH=5, writable=True)
FakeRecord(0, name="LLRF:LOOP", DESC="Loop", ZNAM="Open", ONAM="Closed", writable=True)

# menus.py, shared by mockup and real application
Menu("LLRF", [Edit("LLRF:AMP"), Edit("LLRF:LOOP")])
```

Or create all of them at once from a dump of the real IOC (see below):
`load_fake_records("ioc_dump.csv")`. It uses the dumped values and metadata, and makes
out records writable. Records that already have a FakeRecord are skipped, so define
hand-made ones (e.g. animated values) first.

To see which records exist, dump all of them with their fields from the IOC REPL:
`from py_ui_board.epics_db import dump_csv; dump_csv("pvs.csv")` (one row per field;
`all_fields=True` includes default values too).

| Widget                         | Description                                                    |
|--------------------------------|----------------------------------------------------------------|
| `Value(src)`                   | label + formatted value + unit, read only                      |
| `Text(label, func)`            | free text (IP address, git hash, ...)                          |
| `Edit(src, step=..., output_pv=...)` | editable number (clamped to limits, step × 10 / × 100 above 15 / 50 ticks/s, see `Edit.ACCEL`) or enum |
| `Status(src, label, ok=..., sticky=...)` | OK / FAIL / WARN indicator                           |
| `Check(src, toggle=False, output_pv=...)` | check box                                           |
| `Action(label, func, confirm=...)` | button, optionally with a yes/no question                  |
| `Permit(src, label, latched=..., reset=..., software_latch=False, output_pv=...)` | interlock permit: circle = instantaneous, square = latched (only with `latched` or `software_latch`; filled = OK); push resets the latch |
| `Separator(label)`             | heading, not selectable                                        |
| `ColumnBreak()`                | multi-column menus: the following items start in the next column (or next page) |
| `Back()`                       | added automatically as the last row of every `Menu`            |

Every row takes `goto=screen` to open that screen when clicked, and `desc="..."`: a help
text shown on the right of the title bar while the row is selected. Rows with a record
use its DESC field by default (clipped to `pv.DESC_CHARS` = 28 characters); `desc=""`
turns that off. On a menu with `cursor_timeout`, the title bar shows the date and time
while the cursor is hidden or the selected row has no help text (format: `Menu.CLOCK_FMT`).

When the read-back and the set-point are separate records (`<name>:RBV` and `<name>`),
the rows that write take `output_pv`. The row shows `src`, and writes go to `output_pv`:

```python
Edit(P + "amp:RBV", output_pv=P + "amp")  # edits start from the set-point
Check(P + "loop:RBV", output_pv=P + "loop")  # push writes the inverted read-back
Permit(P + "fast", "Fast", latched=P + "fast:LATCHED", output_pv=P + "fast:RESET")  # push writes 1
```

Screens (`py_ui_board.gui`):

| Screen                          | Description                                              |
|---------------------------------|----------------------------------------------------------|
| `Menu(title, items, columns=1, back=True, cursor_timeout=None)` | 1 column: scrolling list; more columns: pages (columns fill top to bottom, page dots in the title bar); a `Screen` in `items` becomes a sub menu row; `cursor_timeout` hides the cursor after that many s without input (home screen) |
| `LogView(title)`                | python `logging` viewer: line cursor, push opens the full entry; level filter one step above the top line |
| `Confirm(question, func)`       | yes / no dialog                                          |

### Fonts and icons

Fonts bundled with the package. Pixel fonts are drawn without antialiasing, vector fonts (icons) with it:

| `Canvas` attribute | Font                                   | Used for                       |
|--------------------|----------------------------------------|--------------------------------|
| `cv.font`          | PixeloidSans, 9 px                     | default, menu rows             |
| `cv.bold`          | PixeloidSans Bold, 9 px                | titles, status texts           |
| `cv.mono`          | PixeloidMono, 9 px                     | monospaced output (aligned numbers) |
| `cv.small`         | lemon, 10 px                           | log viewer                     |
| `cv.icons`         | Font Awesome 7 Free Solid, 9 px        | `cv.icon(x, y, name)`          |

Icon names are listed in `py_ui_board.gfx.ICONS` (`ok`, `fail`, `warn`, `right`, `left`,
`home`, `gear`, `bolt`, `wifi`, ...); any Font Awesome code point works too.
See `src/py_ui_board/fonts/LICENSES.md` for the font licences.

### Custom widgets

Subclass `Item` (a menu row) or `Screen` (full screen) and draw with the `Canvas`
(`text`, `icon`, `rect`, `line`, `circle`, ...; colours are grey levels 0..15).
Rounded rectangles, circles and lines are antialiased. For other smooth shapes use `cv.shape(x, y, w, h, draw, c, key=...)`: `draw(surface, k)`
paints white on a k-times supersampled surface, which is scaled down and cached under `key`.

A menu row is `h` = 13 px high:

```python
from py_ui_board import Item


class Bar(Item):
    def __init__(self, label, func, full=1.0):
        super().__init__(label)
        self.func, self.full = func, full
        self.selectable = False

    def draw(self, cv, x, y, w, h, selected, editing):
        cv.text(x, y, self.label, self.fg(selected), height=h)
        bw = int((w // 2) * min(1.0, self.func() / self.full))
        cv.rect(x + w // 2, y + 2, w // 2, h - 4, 4, fill=False)
        cv.rect(x + w // 2, y + 2, bw, h - 4, 12)
```

## Hardware driver interface

`Gui` only needs an object with these methods (implemented by `py_ui_board.sim.UiBoard`):

* `get_event_flags()` → `EV` flags (sticky bits, cleared on read). `ROT_CW` / `ROT_CCW` are ignored.
* `get_encoder_ticks(delta=False)` → absolute encoder count (int16, wraps around). The GUI
  computes the ticks per frame from it, so fast turns are not lost and drive the acceleration.
* `send_fb_image(data)` → 256 * 64 bytes, 8 bit grey, row major (the 4 MSBs are shown)
* `set_led(leda=None, ledb=None)` → colour bits 0..2 = R, G, B
