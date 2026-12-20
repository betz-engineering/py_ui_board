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

## Items (menu widgets)
Items are the rows of a `Menu`. The user moves the cursor (an outline) with the encoder and pushes to act on the
selected row. Most items have a label on the left and a value on the right; editable values are underlined.

Items which show a value take a source `src`:

* a PV name, resolved by the selected [PV backend](#pv-backends): `"LLRF:amp"`
* a softioc record (with the `softioc` backend)
* a function, e.g. `lambda: 48.2`
* a `Source` object, e.g. from `source(...)`

Label, unit, precision, limits and enum strings come from the PV (DESC, EGU, PREC, DRVL / DRVH or LOPR / HOPR,
ZNAM / ONAM, ZRST ...). The keyword arguments `label`, `desc`, `egu`, `prec`, `lo`, `hi`, `enums` and `writable`
override them for that one row.

The screenshots below are made from the code shown with them, with mockup PVs (`docs/make_screenshots.py`
runs the examples of this README).

| Item | Description |
|------|-------------|
| [`Value(src)`](#value) | label + formatted value + unit, read only |
| [`Text(label, func)`](#text) | free text (IP address, git hash, ...) |
| [`Bar(src, lo=..., hi=..., fmt=...)`](#bar) | label + bar filled from `lo` to the value, the value in the bar |
| [`Edit(src, step=..., use_rbv=False, rbv_pv=...)`](#edit) | editable number or enum |
| [`Status(src, label, ok=..., sticky=...)`](#status) | OK / FAIL / WARN indicator |
| [`Permit(src, label, latched=..., ...)`](#permit) | interlock permit, instantaneous and latched |
| [`Check(src, toggle=False, use_rbv=False, rbv_pv=...)`](#check) | check box |
| [`Action(label, func, confirm=...)`](#action) | button, optionally with a yes / no question |
| [`Separator(label)`, `ColumnBreak()`](#separator-and-columnbreak) | headings and columns |
| [`Menu`, `LogView`, ... as an item; `Back()`](#submenus-and-back) | rows which open another screen; one level up |
| [`goto=`, `desc=`](#goto-and-desc) | any row opens a screen; help text in the title bar |

### Value
The most common item: a read-only value with its unit, formatted with the precision of the PV.
Typical use: read-backs, measurements, counters.

<!-- screenshot: value title="Readbacks" -->
```python
Value("LLRF:amp:RBV")                                  # label, unit and precision from the PV
Value("LLRF:phs:RBV", label="Phase readback", prec=2)  # metadata overridden
Value(lambda: 48.25, label="Board temp.", egu="C", prec=1)  # any function
Value("LLRF:ioc:MEM_FREE", fmt=fmt_bytes)              # fmt: own formatting of the value
```
![Value](docs/img/value.png)

### Text
Free text from a function, for information which isn't a number: IP address, host name, firmware version.

<!-- screenshot: text title="System" -->
```python
Text("IP address", lambda: "192.168.1.42")
Text("Firmware", lambda: "v1.4.2-g1a2b3c4")
Text("Uptime", lambda: "3 days 04:12")
```
![Text](docs/img/text.png)

### Bar
A value as a bar, filled from `lo` to the value, with the value in its centre. Typical use: fill levels, memory,
fan speeds, anything where the value relative to a range matters more than the number.

`lo` and `hi` are numbers (static limits) or a PV name, function or `Source` (dynamic limits, read every frame).
Without them, the limits of the PV are used (LOPR / HOPR), and `lo` falls back to 0. Without a value or valid
range, the bar stays empty.

<!-- screenshot: bar title="Hardware" -->
```python
Bar("LLRF:amp:RBV")                                   # limits of the PV: 0 .. 5 MV
Bar("LLRF:fan1", hi=6000)                             # static limit
Bar("LLRF:ioc:MEM_USED", label="IOC memory", hi="LLRF:ioc:MEM_MAX", fmt=fmt_bytes)  # limit from a PV
mem_max, mem_free = source("LLRF:ioc:MEM_MAX"), source("LLRF:ioc:MEM_FREE")
Bar(lambda: mem_max.get() - mem_free.get(), label="RAM used", hi=mem_max, fmt=fmt_bytes)
```
![Bar](docs/img/bar.png)

### Edit
An editable value: push to edit, turn to change, push to write, long push to cancel. While editing, arrows mark
the value.

* Numbers: the step is one digit of the precision (or `step=`), the value is clamped to the limits (DRVL / DRVH).
  Turning faster multiplies the step by 10 and 100 (see `Edit.ACCEL`).
* Enums (bo / mbbo records or `enums=[...]`): turning cycles through the choices.
* `src` is the PV which is written: the set-point. If its read-back is a separate PV, the row shows the read-back:
  `use_rbv=True` for the common naming `<src>:RBV`, or `rbv_pv=` for any other PV. Editing starts from the
  value of the set-point, with its limits and precision.

<!-- screenshot: edit title="LLRF" inputs="push cw cw cw" -->
<!-- screenshot: edit_enum title="LLRF" inputs="cw cw push cw" -->
```python
Edit("LLRF:amp")                                 # number, step 0.001 (PREC = 3), 0 .. 5 MV
Edit("LLRF:phs", use_rbv=True, step=0.5)         # shows LLRF:phs:RBV, writes LLRF:phs
Edit("LLRF:trg:src")                             # enum
```
Editing the amplitude (push, three steps clockwise), and the trigger source:

![Edit a number](docs/img/edit.png)
![Edit an enum](docs/img/edit_enum.png)

### Status
An OK / FAIL / WARN indicator. Bad states are drawn inverted, so they stand out. Typical use: health of a
subsystem, lock and link indicators, and on the home screen with `goto=` to the details.

By default the value is OK when it's true. `ok=` is a function value → `True` (OK), `False` (FAIL) or `None`
(WARN). With `sticky=True` a FAIL is remembered: when the value is good again, the row shows WARN and a `*`
until the user pushes it.

<!-- screenshot: status title="Health" -->
```python
Status("LLRF:ref_ok")                                    # 1 = OK, 0 = FAIL
Status("LLRF:pll_lock", sticky=True)                     # remembers a loss of lock
Status("LLRF:psu", ok=lambda v: [False, True, None][v])  # FAULT / OK / DEGRADED (= WARN)
Status(lambda: True, "IOC")                              # any function
```
![Status](docs/img/status.png)

### Permit
An interlock permit: the circle is the instantaneous permit, the square the latched one (filled = OK). The
latch comes from a PV (`latched=`), or is kept in software (`software_latch=True`: trips when the permit drops).
A push resets the latch: it calls `reset=`, writes 1 to `output_pv=`, or clears the software latch. Rows which
react to a push have a dotted underline.

<!-- screenshot: permit title="Interlocks" -->
```python
Permit("LLRF:ilk:slow", "Slow permit", software_latch=True)
Permit("LLRF:ilk:fast", "Fast permit", latched="LLRF:ilk:fast_latch", output_pv="LLRF:ilk:fast_reset")
Permit(lambda: True, "MPS permit")                       # instantaneous only
```
Here the fast interlock tripped: the permit is back (circle), the latch (square) waits for a reset.

![Permit](docs/img/permit.png)

### Check
A check box for on / off values. Display only by default; with `toggle=True` a push flips the PV. With a
separate read-back (`use_rbv=True` for `<src>:RBV`, or `rbv_pv=`), the box shows the read-back and a push writes
its inverted state to the set-point `src`.

<!-- screenshot: check title="Settings" -->
```python
Check("LLRF:loop", use_rbv=True)               # shows LLRF:loop:RBV, a push writes LLRF:loop
Check("LLRF:ext_trg", toggle=True)             # push toggles the PV
Check(lambda: True, "Network up")              # display only
```
![Check](docs/img/check.png)

### Action
A button which runs a function on a push, optionally after a yes / no question (`confirm=True` asks
"label?", or give the question).

<!-- screenshot: action title="Commands" inputs="cw" -->
<!-- screenshot: action_confirm title="Commands" inputs="cw push" -->
```python
Action("Fire trigger", lambda: log.info("manual trigger"))
reset = source("LLRF:ioc:SYSRESET", writable=True)  # look PVs up once, not in the lambda (CA: connects now)
Action("Reboot IOC", lambda: reset.set(1), confirm="Reboot the IOC?")
```
![Action](docs/img/action.png)
![Action with confirm](docs/img/action_confirm.png)

### Separator and ColumnBreak
`Separator(label)` is a heading between groups of rows; the cursor skips it. In menus with several columns
(`columns=2`), `ColumnBreak()` starts the next column (or page); without it the columns are filled top to bottom.

<!-- screenshot: columns -->
```python
Menu("Clocks & Timing", [
    Separator("Reference"),
    Status("LLRF:ref_ok"),
    Value("LLRF:clk:freq"),
    ColumnBreak(),
    Separator("PLL"),
    Status("LLRF:pll_lock", sticky=True),
    Value("LLRF:clk:glitches"),
], columns=2, back=False)
```
![Separator and ColumnBreak](docs/img/columns.png)

### Submenus and Back
Any screen in the items of a `Menu` becomes a row which opens it: submenus, a `LogView`, own screens. A `Back` row
is appended to every menu (`back=False`: none, e.g. for the home screen). A long push or the back button also goes
one level up.

<!-- screenshot: submenus -->
```python
Menu("Main menu", [
    Menu("LLRF", [Edit("LLRF:amp"), Edit("LLRF:phs")]),
    LogView("Log"),
    Action("Fire trigger", lambda: log.info("manual trigger")),
])
```
![Submenus and Back](docs/img/submenus.png)

### goto and desc
Every item takes `goto=screen`: a push opens that screen. Typical use: a home screen with one row per subsystem,
each opening its details. `desc="..."` is a help text, shown on the right of the title bar while the row is
selected (for PVs: the DESC field, if not overridden). Without a help text, or when the cursor is hidden
(`cursor_timeout=`), the title bar shows the date and time.

<!-- screenshot: goto title="RF Station" inputs="cw" -->
```python
llrf = Menu("LLRF", [Edit("LLRF:amp"), Edit("LLRF:phs")])
clocks = Menu("Clocks", [Status("LLRF:ref_ok"), Status("LLRF:pll_lock")])
Menu("RF Station", [
    Status("LLRF:ref_ok", "Clocks", desc="Clock subsystem", goto=clocks),
    Value("LLRF:amp:RBV", label="Amp", desc="RF amplitude readback", goto=llrf),
    Value("LLRF:phs:RBV", label="Phase", goto=llrf),
], back=False)
```
![goto and desc](docs/img/goto.png)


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
