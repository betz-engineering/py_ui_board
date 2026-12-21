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

![Overview screen with sub-system status](docs/img/ui0.png)

![Viewer for python log messages](docs/img/ui1.png)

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

![demo_mock.py running on ui_board over ui_to_usb](docs/img/ui_to_usb.jpg)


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
The rows of a `Menu`. `src` is a PV name (see [PV backends](#pv-backends)), a softioc record, a function or a
`Source`. Label, unit, precision, limits and enums come from the PV; `label`, `desc`, `egu`, `prec`, `lo`, `hi`,
`enums`, `writable` override them. All items take `goto=`, `desc=` (see [Menus](#menus)) and `enabled=` (false:
dimmed, not editable).

The screenshots are made from the examples by `docs/make_screenshots.py`.

| Item | Description |
|------|-------------|
| [`Value(src)`](#value) | label + formatted value + unit, read only |
| [`Text(label, func)`](#text) | free text (IP address, git hash, ...) |
| [`Bar(src, lo=..., hi=..., fmt=...)`](#bar) | label + bar filled from `lo` to the value, the value in the bar |
| [`Edit(src, step=..., use_rbv=False, rbv_pv=...)`](#edit) | editable number or enum |
| [`IpEdit(src, label, prefix=True, ...)`](#ipedit) | editable IPv4 address `192.168.1.3/24` |
| [`Status(src, label, states=...)`](#status) | state text with icon, e.g. OK / FAIL |
| [`Permit(src, label, latched=..., ...)`](#permit) | interlock permit, instantaneous and latched |
| [`Check(src, toggle=False, use_rbv=False, rbv_pv=...)`](#check) | check box |
| [`Action(label, func, confirm=...)`](#action) | button, optionally with a yes / no question |
| [`Separator(label)`, `ColumnBreak()`, `Back()`, submenus](#menus) | menu structure, see [Menus](#menus) |

### Value
A non-editable value with unit and precision.
<!-- screenshot: value -->
```python
Value("LLRF:amp:RBV")
Value("LLRF:phs:RBV", label="Phase readback", prec=2)
Value(lambda: 48.25, label="Board temp.", egu="°C", prec=1)
Value("LLRF:ioc:MEM_FREE", fmt=fmt_bytes)
```
![Value](docs/img/value.png)

### Text
An arbitrary dynamic string returned from a python function.

Icons: a [Font Awesome](https://fontawesome.com/search?ic=free&s=solid) code point as the first character of a
string is drawn as icon. This works almost everywhere: labels, values, states, menu titles.
`Menu(..., icon_column=True)` lines up labels with and without icon.

<!-- screenshot: text -->
```python
Text("IP address", lambda: "192.168.1.42")
Text("Firmware", lambda: "v1.4.2-g1a2b3c4")
Text("Uptime", lambda: "3 days 04:12")
Text("\uf0e7 Power", lambda: "\uf00c on")
```
![Text](docs/img/text.png)

### Bar
Bar-graph. `lo`, `hi` are the limits defined as `float` (static) or `source` (dynamic). Default: the PV's LOPR / HOPR.

<!-- screenshot: bar -->
```python
Bar("LLRF:amp:RBV")
Bar("LLRF:fan1", hi=6000)
Bar("LLRF:ioc:MEM_USED", label="IOC memory", hi="LLRF:ioc:MEM_MAX", fmt=fmt_bytes)
mem_max, mem_free = source("LLRF:ioc:MEM_MAX"), source("LLRF:ioc:MEM_FREE")
Bar(lambda: mem_max.get() - mem_free.get(), label="RAM used", hi=mem_max, fmt=fmt_bytes)
```
![Bar](docs/img/bar.png)

### Edit
Editable value. Writes to the PV.
Push, turn, push to write; long push cancels. Turning fast multiplies the step by 10 / 100.
`src` is written; `use_rbv=True` shows `<src>:RBV` (or `rbv_pv=`).

<!-- screenshot: edit inputs="push cw cw cw" -->
<!-- screenshot: edit_enum inputs="cw cw push cw" -->
```python
Edit("LLRF:amp")
Edit("LLRF:phs", use_rbv=True, step=0.5)
Edit("LLRF:trg:src")  # enum
```
![Edit a number](docs/img/edit.png)
![Edit an enum](docs/img/edit_enum.png)

### IpEdit
A push moves to the next field, the last one writes. `prefix=False`: no `/24`.

<!-- screenshot: ipedit width=252 inputs="cw cw push push cw" -->
```python
dhcp = FuncSource(net.get_dhcp, net.set_dhcp)
Status(net.link_state, "eth0", states=["\uf00d DOWN", "\uf00d NO CABLE", "\uf071 NO IP", "\uf00c UP"])
Check(dhcp, "DHCP", toggle=True)
IpEdit(FuncSource(net.get_ip, net.set_ip), "IP address", rbv_pv=net.current_ip, enabled=lambda: not dhcp.get())
IpEdit(FuncSource(net.get_gw, net.set_gw), "Gateway", prefix=False, enabled=lambda: not dhcp.get())
```
![IpEdit](docs/img/ipedit.png)

### Status
A status indicator for error, warning, OK state.

`states=`: list (index = value), dict or function value → text. Default: `"\uf00c OK"` if true, else
`"\uf00d FAIL"` (icons: see [Text](#text)).

<!-- screenshot: status -->
```python
Status("LLRF:ref_ok")
Status("LLRF:pll_lock")
Status("LLRF:psu", states=["\uf00d FAULT", "\uf00c OK", "\uf071 DEGRADED"])
Status(net.link_state, "eth0", states=["\uf00d DOWN", "\uf00d NO CABLE", "\uf071 NO IP", "\uf00c UP"])
```
![Status](docs/img/status.png)

### Permit
A interlock status indicator as commonly used at the Advanced Light Source.
Circle: instantaneous permit, square: latched permit (`latched=` or `software_latch=True`). A push resets the latch (`reset=`, `output_pv=`).

<!-- screenshot: permit -->
```python
Permit("LLRF:ilk:slow", "Slow permit", software_latch=True)
Permit("LLRF:ilk:fast", "Fast permit", latched="LLRF:ilk:fast_latch", output_pv="LLRF:ilk:fast_reset")
Permit(lambda: True, "MPS permit")
```
![Permit](docs/img/permit.png)

### Check
A check-box.
`toggle=True`: a push flips it. `use_rbv` / `rbv_pv` as for `Edit`.

<!-- screenshot: check -->
```python
Check("LLRF:loop", use_rbv=True)
Check("LLRF:ext_trg", toggle=True)
Check(lambda: True, "Network up")
```
![Check](docs/img/check.png)

### Action
Calls a function on push. Optional: displays a confirmation dialog.
<!-- screenshot: action inputs="cw" -->
<!-- screenshot: action_confirm inputs="cw push" -->
```python
Action("Fire trigger", lambda: log.info("manual trigger"))
reset = source("LLRF:ioc:SYSRESET", writable=True)  # look PVs up once, not in the lambda (CA: connects now)
Action("Reboot IOC", lambda: reset.set(1), confirm="Reboot the IOC?")
```
![Action](docs/img/action.png)
![Action with confirm](docs/img/action_confirm.png)

## Menus
The framework holding the `Items` together.

`Menu(title, items, columns=1, back=True, cursor_timeout=None, icon_column=False, side=(), side_width=100)`

* **Title bar:** the title, and on the right the help text of the selected row (`desc=`, else the PV's DESC).
  Without a help text, or while the cursor is hidden (`cursor_timeout=N`: after N s without input), the date and
  time. Multi-page menus show page dots.
* **Columns:** one column scrolls; with `columns=2` items fill the columns top to bottom, page by page.
  `ColumnBreak()` starts the next column, `Separator(label)` is a heading (the cursor skips it).
* **Submenus:** a screen in the items (`Menu`, `LogView`, ...) becomes a row which opens it. `goto=screen` makes any
  item do that on a push.
* **Back:** a `Back` row is appended (`back=False`: none, e.g. on the home screen). Long push or the back button: one
  level up.

<!-- screenshot: menu inputs="cw cw" -->
```python
llrf = Menu("LLRF", [Edit("LLRF:amp"), Edit("LLRF:phs", use_rbv=True)])
Menu("RF Station", [
    Separator("Clocks"),
    Status("LLRF:ref_ok"),
    Status("LLRF:pll_lock"),
    ColumnBreak(),
    Separator("RF"),
    Value("LLRF:amp:RBV", label="Amp", desc="RF amplitude readback", goto=llrf),
    llrf,
], columns=2)
```
![Menu](docs/img/menu.png)

* **Side column:** `side=[...]` items stay fixed on the right of a one-column menu, `side_width` px wide.
  `Help()` there shows the `desc` of the selected row (instead of the title bar).

<!-- screenshot: menu_side inputs="cw" -->
```python
Menu("Commands", [
    Action("Fire trigger", lambda: None, desc="Fires one trigger, independent of the timing system."),
    Action("Reset interlocks", lambda: None, desc="Resets all latched interlocks. Find the cause first!"),
    Edit("LLRF:amp"),
], side=[Help()], side_width=110)
```
![Menu with side column](docs/img/menu_side.png)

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
