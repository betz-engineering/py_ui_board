# py_ui_board

Python based GUI with widgets and menu for the **ui_board** front panel display:

* Designed for a 256 x 64, 16 grey levels OLED display
* Only user input is a rotary encoder
* Chassis status display with 1 or 2 multi color LEDs

This library was initially developed to implement the front panel user interface for a LLRF chassis at LBNL.
It can be useful for other projects too:

  * Designed to run on an embedded linux board (Raspberry PI, Zynq, mini PC)
  * Conceptually everything is a menu-item. This goes well with encoder navigation
  * Easy to extend with custom menu items
  * Integrated with the python `softioc` library. It's very easy to build a menu from existing epics PVs
  * For non-epics projects, it's also possible to use python lambda functions instead of PVs
  * Includes drivers for attaching to a ui_board_1u over USB through ui_to_usb or through litex (memory mapped interface or litex_server)
  * Includes a simulator to preview the custom GUIs on a host PC, mocking all PVs if needed.

Some example screenshots from the simulator.

![Overview screen with sub-system status](examples/ui0.png)

![Viewer for python log messages](examples/ui1.png)

## Installation

```bash
pip install -e ".[dev]"  # from a checkout, for development
```

Dependencies: `pygame-ce`. `softioc` is optional (`pip install "py_ui_board[softioc]"`).

## Try it

```bash
python examples/demo.py            # ui_board_1u (2x RGB LEDs & back button)
python examples/demo.py --legacy   # ui_board    (1x RG LED)
```

Simulator keys:

| Key        | Function                        |
|------------|---------------------------------|
| Left/Right | turn the encoder (also: mouse wheel) |
| Down    | push the encoder. Selects items. Long push = cancel / go back 1 level |
| Up  | back button (`ui_board_1u` only). Short push = go back. Long push = go home |


## Screens
These are full-screen objects. Most of the time you will use the `Menu` object.

| Screen                          | Description                                              |
|---------------------------------|----------------------------------------------------------|
| `Menu` | 1 or more columns. Filled from top to bottom with selectable `Items` |
| `LogView(title)`                | python log message viewer |
| `Confirm(question, func)`       | yes / no dialog |
| Plot       | A trend plot over time or a XY plot. Not implemented yet |
| Custom       | Fully custom screens are supported (dashboards) |

## Items (menu-widgets)
Items are elements in the menu the user can interact with. They are sometimes called `Widgets` as well. Usually they consist of a left-aligned label and a right aligned value. If the value is editable, it is drawn with an underline.
To display or edit dynamic values you can pass a softioc
record, a record name, a function, or a `Source` object. The keyword arguments `label`, `egu`,
`prec`, `lo`, `hi`, `enums` override the metadata from the epics record.

```python
Value("LLRF:ioc:MEM_FREE", prec=0)
Value("LLRF:ioc:UPTIME")
Action("Reboot IOC", lambda: source("LLRF:ioc:SYSRESET", writable=True).set(1), confirm="Reboot?")
```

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

Every Item takes `goto=screen` to open that screen when clicked, and `desc="..."`: a help
text shown on the right of the title bar while the row is selected.
If the value is an epics record, the DESC field is used for that.

When `cursor_timeout` is non zero, the cursor will become invisible after N seconds and the title bar will show the date and time.

When the read-back and the set-point are separate records (`<name>:RBV` and `<name>`),
the rows that write take `output_pv`. The row shows `src`, and writes go to `output_pv`:

```python
Edit(P + "amp:RBV", output_pv=P + "amp")  # edits start from the set-point
Check(P + "loop:RBV", output_pv=P + "loop")  # push writes the inverted read-back
Permit(P + "fast", "Fast", latched=P + "fast:LATCHED", output_pv=P + "fast:RESET")  # push writes 1
```


## Custom widgets

Subclass `Item` (a menu row) or `Screen` (full screen) and draw with the `Canvas`
(`text`, `icon`, `rect`, `line`, `circle`, ...; colours are grey levels 0..15).
Rounded rectangles, circles and lines are antialiased.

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

## softioc mockups

To simulate the GUI on a host-pc, use `FakeRecord` to create mockups of all the needed PVs. They will be treated as real PVs by this library. Their value can be updated from a background thread if needed. See `examples/demo.py`.

```python
# mockup.py
FakeRecord(1.5, name="LLRF:AMP", DESC="Amplitude", EGU="MV", PREC=3, DRVL=0, DRVH=5, writable=True)
FakeRecord(0, name="LLRF:LOOP", DESC="Loop", ZNAM="Open", ONAM="Closed", writable=True)

# menus.py, shared by mockup and real application
Menu("LLRF", [Edit("LLRF:AMP"), Edit("LLRF:LOOP")])
```

Alternatively, if access to an already existing (and running) softioc is possible, you can create a PV dump.
Use the following snippet in the REPL of the running IOC:

```python
from py_ui_board.epics_db import dump_csv

dump_csv("ioc_dump.csv")
```

Then load it into the simulator to create FakeRecords automatically with `load_fake_records("ioc_dump.csv")`.


## Hardware driver interface

`Gui` only needs an object with these methods (implemented by `py_ui_board.drivers.sim.UiBoard`):

* `get_event_flags()` → `EV` flags (sticky bits, cleared on read). `ROT_CW` / `ROT_CCW` are ignored.
* `get_encoder_ticks(delta=False)` → absolute encoder count (int16, wraps around). The GUI
  computes the ticks per frame from it, so fast turns are not lost and drive the acceleration.
* `send_fb_image(data)` → 256 * 64 bytes, 8 bit grey, row major (the 4 MSBs are shown)
* `set_led(leda=None, ledb=None)` → colour bits 0..2 = R, G, B
