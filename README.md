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
  * Integrated with EPICS. It's very easy to build a menu from existing PVs. The GUI can run inside a python `softioc`, or anywhere else as a Channel Access client (`pyepics`), with the same menu code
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
python -m venv py_ui_env
source py_ui_env/bin/activate

# Install py_ui_board and dependencies for development
git clone https://github.com/betz-engineering/py_ui_board.git
cd py_ui_board/
pip install -e ".[dev,softioc,ca]"
# all optional:
#   dev = development tools,
#   softioc = GUI inside a python IOC,
#   ca = GUI as a Channel Access client (pyepics)
```

### udev rule
To access the ui_to_usb without sudo, a udev rule is needed. Copy and activate it:

```bash
sudo cp examples/99-ui-to-usb.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```

### Run the demos
`examples/` has three demos of the same GUI, one per [PV backend](#pv-backends). They are a good starting point for your own developments.

| Demo              | PVs                                                    | Needs     |
|-------------------|--------------------------------------------------------|-----------|
| `demo_mock.py`    | mockups (FakeRecords), no EPICS                        |           |
| `demo_softioc.py` | the GUI runs inside a python softioc. Doubles as a test IOC for CA clients | `softioc` |
| `demo_ca.py`      | the GUI is a Channel Access client of `demo_softioc.py` | `pyepics` |

They share the menus, the simulated process and the hardware drivers (`common.py`). The PVs are defined in
`ioc_dump.csv`. All demos take the same arguments to select the hardware:

```bash
cd examples
python demo_mock.py -h
usage: demo_mock.py [-h] [--driver {sim,litex,usb,ftdi}] [--legacy] [--ftdi-url FTDI_URL]

The demo GUI with mockups of all PVs: no EPICS needed.
...
Supported hardware drivers (--driver):
  * sim: Simulator running on the host (default)
  * litex: ui_board_hard IP through LiteX server memory map
  * usb: libusb for ui_to_usb rev 1 (based on CH32V203)
  * ftdi: pyftdi for ui_to_usb rev - (based on FT232H)

By default runs on the ui_board_1u.
Use the --legacy argument to run on the original ui_board.

# For example, ui_board on ui_to_usb rev: 1 ...
python demo_mock.py --driver usb --legacy

# ... or the GUI inside the IOC on the simulator, and a second GUI as a Channel Access client
python demo_softioc.py    # in one terminal (or on another machine)
python demo_ca.py         # in another one
```

![demo_mock.py running on ui_board over ui_to_usb](examples/ui_to_usb.jpg)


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
To display or edit dynamic values you can pass a PV name (resolved by the selected
[PV backend](#pv-backends)), a softioc record, a function, or a `Source` object. The keyword arguments `label`, `desc`, `egu`,
`prec`, `lo`, `hi`, `enums`, `writable` override the metadata from the epics record (only for that widget).

```python
Value("LLRF:ioc:MEM_FREE", prec=0)
Value("LLRF:ioc:UPTIME")
Bar("LLRF:ioc:MEM_USED", label="IOC memory", hi="LLRF:ioc:MEM_MAX", fmt=fmt_bytes)  # "65 MiB", limit from a PV
mem_max, mem_free = source("LLRF:ioc:MEM_MAX"), source("LLRF:ioc:MEM_FREE")
Bar(lambda: mem_max.get() - mem_free.get(), label="RAM used", hi=mem_max, fmt=fmt_bytes)  # "3.4 GiB"
reset = source("LLRF:ioc:SYSRESET", writable=True)  # look it up once, not in the lambda (CA: connects now)
Action("Reboot IOC", lambda: reset.set(1), confirm="Reboot?")
```

| Widget                         | Description                                                    |
|--------------------------------|----------------------------------------------------------------|
| `Value(src)`                   | label + formatted value + unit, read only                      |
| `Text(label, func)`            | free text (IP address, git hash, ...)                          |
| `Bar(src, lo=..., hi=..., fmt=...)` | label + bar filled from `lo` to the value, the value in the bar. Limits: numbers, or PVs / functions (dynamic); default: the PV's LOPR / HOPR |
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
Rounded rectangles, circles and lines are antialiased. `rect(..., invert=True)` inverts the
pixels below it instead of drawing (`c -> 15 - c`), e.g. text on a filled bar.

A minimal example (the built-in `Bar` does this with PVs, limits and the value in the bar):

```python
from py_ui_board import Item


class Meter(Item):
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

## PV backends

PV names are resolved by a PV backend, which the application selects once, **before building the menus**:

```python
from py_ui_board import pv

pv.use("mock")     # MockSource: FakeRecords, for demos and mockups. No EPICS needed
pv.use("softioc")  # SoftIocSource: records of the python softioc running in this process
pv.use("ca")       # CaSource: any IOC, over Channel Access (pyepics)
```

| Backend   | GUI runs                                   | Values                        | Metadata (DESC, EGU, PREC, limits, enums) |
|-----------|--------------------------------------------|-------------------------------|-------------------------------------------|
| `mock`    | anywhere                                   | FakeRecords in memory         | given to the FakeRecord, or from a dump   |
| `softioc` | inside the IOC process                     | python records and the IOC database (e.g. `devIocStats`) | builder fields / database; create the widgets before `iocInit()` |
| `ca`      | anywhere on the network, e.g. a Raspberry Pi next to the chassis | CA monitors, cached | CA ctrl data + `<record>.DESC` and `<record>.RTYP` |

Without a backend, using a PV name raises an error. Functions and `Source` objects (e.g. a `FakeRecord` without
name) work with any backend. Only output records (`ao`, `bo`, `longout`, `mbbo`, ...) are writable.

With `ca`, the GUI never blocks on the network: values and metadata arrive with CA monitors. Until a PV connects,
its row shows the PV name and `---`, and it can't be edited. At startup, `pv.CaSource.wait_connected(timeout=2)`
waits for all PVs, which avoids a few frames of PV names. The usual EPICS environment variables apply
(`EPICS_CA_ADDR_LIST`, `EPICS_CA_NAME_SERVERS`, ...).

So one menu definition serves all use cases:

```python
# menus.py
def build():
    return Menu("LLRF", [Edit("LLRF:AMP"), Edit("LLRF:LOOP")])

# chassis_ioc.py: the GUI inside the IOC
pv.use("softioc")
# ... create the records ...
home = menus.build()  # before iocInit(): python records give their metadata until then
builder.LoadDatabase()
softioc.iocInit(dispatcher)
asyncio.run_coroutine_threadsafe(Gui(board, home).async_run(), dispatcher.loop)

# remote_gui.py: the same GUI on a Raspberry Pi
pv.use("ca")
Gui(board, menus.build()).run()
```

## Mockups

To simulate the GUI on a host-pc, select the `mock` backend and use `FakeRecord` to create mockups of all the needed PVs. They will be treated as real PVs by this library. Their value can be updated from a background thread if needed (assign `.value`). See `examples/demo_mock.py`.

```python
# mockup.py
pv.use("mock")
FakeRecord(1.5, name="LLRF:AMP", DESC="Amplitude", EGU="MV", PREC=3, DRVL=0, DRVH=5, writable=True)
FakeRecord(0, name="LLRF:LOOP", DESC="Loop", ZNAM="Open", ONAM="Closed", writable=True)
Gui(board, menus.build()).run()  # menus.py, shared by mockup and real application
```

Alternatively, if access to an already existing (and running) softioc is possible, you can create a PV dump.
Use the following snippet in the REPL of the running IOC:

```python
from py_ui_board.epics_db import dump_csv

dump_csv("ioc_dump.csv")
```

Then load it into the simulator to create FakeRecords automatically with `load_fake_records("ioc_dump.csv")`.
