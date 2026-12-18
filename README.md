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

## Quick start guide
This needs a linux PC (debian / ubuntu).
For running on hardware it needs a [ui_to_usb](https://betz-engineering.ch/open_hardware/ui_to_usb/) adapter board connected to an ui_board or [ui_board_1u](https://betz-engineering.ch/open_hardware/ui_board_1u/).


```bash
# First make a virtual environment.
python -m venv py_ui_board
source py_ui_board/bin/activate

# Install py_ui_board and dependencies for development
git clone https://github.com/betz-engineering/py_ui_board.git
cd py_ui_board/
pip install -e ".[dev,softioc]"
# note that dev = development tools and softioc = epics integration are optional
```

### udev rule
To access the ui_to_usb without sudo, a udev rule is needed. Copy and activate it:

```bash
sudo cp examples/99-ui-to-usb.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```

### Run the demo
A demo GUI supporting multiple drivers is in `examples/demo.py`. This is a good starting point for your own developments.

```bash
python demo.py -h
usage: demo.py [-h] [--legacy] [--driver {sim,litex,usb,ftdi}] [--ftdi-url FTDI_URL]

Demo the py_ui_board GUI demo in the SDL simulator or on real hardware.
Fake PVs for this demo are defined in ioc_dump.csv.

Supported hardware drivers:
  * sim: Simulator running on the host
  * litex: ui_board_hard IP through LiteX server memory map
  * usb: libusb for ui_to_usb rev 1 (based on CH32V203)
  * ftdi: pyftdi for ui_to_usb rev - (based on FT232H)

By default runs on the ui_board_1u.
Use the --legacy argument to run on the original ui_board.

options:
  -h, --help            show this help message and exit
  --legacy              If given, use the legacy ui_board
  --driver {sim,litex,usb,ftdi}
                        Which hardware-driver to use. Default: sim
  --ftdi-url FTDI_URL   pyftdi URL of the FT232H (--driver ftdi)


# For example, ui_board on ui_to_usb rev: 1 ...
python demo.py --driver usb --legacy
```

![demo.py running on ui_board over ui_to_usb](examples/ui_to_usb.jpg)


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
