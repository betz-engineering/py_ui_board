"""Menu rows. Each row is drawn by Menu into a rectangle and receives the
encoder events when it is selected / being edited."""

import time

from .pv import source


def _condition(x):
    """None, a bool, or a PV name / function / Source -> None or a Source"""
    if x is None:
        return None
    if isinstance(x, bool):
        return source(lambda: x)
    return source(x)


class Item:
    """Base class of a menu row.

    enabled: None (always), a bool, or a PV name / function / Source. While
             false, the row is drawn dimmed and doesn't react to a push (no
             edit, no goto); editable rows lose their dotted underline.
    """

    selectable = True  # reacts to a push
    focusable = True  # the cursor can stop here
    row_span = 1  # rows of the Menu it takes; draw() gets h = row_span * Menu.ROW_H
    context = None  # in the side column of a Menu: its selected row (e.g. for Help)
    DIM = 6  # grey level of a disabled row

    goto = None  # Screen to jump to on a push (see Gui.goto)
    _enabled = None  # Source of the enabled condition, None: always enabled

    def __init__(self, label="", goto=None, desc="", enabled=None):
        self.label = label
        self.goto = goto
        self.desc = desc or ""  # help text, shown in the title bar while selected
        self._enabled = _condition(enabled)

    @property
    def enabled(self):
        return self._enabled is None or bool(self._enabled.get())

    @property
    def clickable(self):
        return (self.selectable or self.goto is not None) and self.enabled

    icon_slot = 0  # px, set by Menu(icon_column=True): labels start after an icon column

    def draw(self, cv, x, y, w, h, selected, editing):
        """Draw the row. selected: the cursor is on this row (Menu draws the
        outline), editing: the row is being edited."""
        self.draw_label(cv, x, y, h, self.fg(selected))

    def draw_label(self, cv, x, y, h, c, icon=None):
        """The label at the left of the row. icon: a fixed icon in front of it
        (e.g. Action's), else an icon at the start of the label."""
        if icon and not self.icon_slot:
            x += cv.icon(x, y, icon, c, height=h) + 4
        elif icon:
            cv.icon(x, y, icon, c, align="center", width=self.icon_slot - 3, height=h)
            return cv.text(x + self.icon_slot, y, self.label, c, height=h)
        return cv.text(x, y, self.label, c, height=h, icon_slot=self.icon_slot)

    def fg(self, selected):
        """text colour (rows are not inverted by the cursor), dimmed if disabled"""
        return 15 if self.enabled else self.DIM

    def activate(self, gui) -> bool:
        """Short push on the row. Return True to enter edit mode."""
        return False

    # edit mode (only used if activate() returned True)
    def adjust(self, steps):
        pass

    def commit(self):
        """Push in edit mode. Return True to stay in edit mode (e.g. to edit
        the next part of the value)."""
        pass

    def cancel(self):
        pass


class Separator(Item):
    """Non-selectable heading / spacer row"""

    selectable = False
    focusable = False

    def draw(self, cv, x, y, w, h, selected, editing):
        tw = cv.text(x, y, self.label, 8, font=cv.small, height=h)
        cv.hline(x + tw + 4 if tw else x, x + w, y + h // 2, 4)


class ColumnBreak(Item):
    """In a multi-column Menu the following items start in the next column
    (on the next page, if it was the last column). Takes no space itself and
    is ignored in single-column menus."""

    selectable = False
    focusable = False

    def draw(self, cv, x, y, w, h, selected, editing):
        pass


class Help(Item):
    """For the side column of a Menu (side=[Help()]): the desc of the selected
    row, word-wrapped. The title bar of such a menu shows no desc."""

    selectable = False
    focusable = False
    row_span = 4  # the whole side column

    def __init__(self, row_span=4):
        super().__init__()
        self.row_span = row_span

    def draw(self, cv, x, y, w, h, selected, editing):
        text = self.context.desc if self.context else ""
        lh = cv.line_height(cv.small)
        for i, line in enumerate(cv.wrap_text(text, w - 4, cv.small)[: h // lh]):
            cv.text(x + 2, y + i * lh, line, 12, font=cv.small)


class SourceItem(Item):
    """Base class of a row which shows a Source (PV, function, ...).

    label and desc are read from the Source each time, not copied: a CA
    channel only delivers its metadata (DESC, ...) once it connects. The
    keyword arguments (label, desc, egu, prec, ...) override the metadata
    of the Source."""

    def __init__(self, src, goto=None, enabled=None, **meta):
        self.src = source(src, **meta)
        self.goto = goto
        self._enabled = _condition(enabled)

    @property
    def label(self):
        return self.src.label

    @property
    def desc(self):
        return self.src.desc


RBV_SUFFIX = ":RBV"  # read-back PV of a set-point PV: name + RBV_SUFFIX
NO_SPACE_UNITS = {"°", "′", "″"}  # angles: "12.4°" (but "48.2 °C")


def _rbv(src, rbv_pv, use_rbv):
    """The read-back shown by an Edit / Check which writes src: rbv_pv, or
    for use_rbv=True the PV name src + RBV_SUFFIX. None: src itself."""
    if rbv_pv is None and use_rbv:
        if not isinstance(src, str):
            raise TypeError(f"use_rbv=True needs a PV name, not {src!r} (or give rbv_pv)")
        rbv_pv = src + RBV_SUFFIX
    return rbv_pv


class Value(SourceItem):
    """Label on the left, formatted value + unit on the right. Read only.

    Value("LLRF:AMP_RBV")                 # PV name
    Value(rec, label="Amplitude")         # record object, label override
    Value(lambda: get_ip(), label="IP")   # any function
    """

    selectable = False

    def __init__(self, src, label=None, egu=None, prec=None, fmt=None, goto=None, desc=None, **kw):
        super().__init__(src, goto, label=label, egu=egu, prec=prec, desc=desc, **kw)
        self.fmt = fmt  # optional: function value -> string

    def value_text(self, value=None, src=None):
        """value (default: the current one of src) with unit. src: Source
        whose metadata formats it (default: self.src)"""
        src = src or self.src
        if self.fmt:
            return self.fmt(src.get() if value is None else value)
        t = src.text(value)
        if not src.egu:
            return t
        return t + src.egu if src.egu in NO_SPACE_UNITS else f"{t} {src.egu}"

    def draw(self, cv, x, y, w, h, selected, editing):
        c = self.fg(selected)
        vt = self.value_text()
        vw = cv.text(x, y, vt, c, align="right", width=w, height=h)
        cv.clip((x, y, w - vw - 4, h))
        self.draw_label(cv, x, y, h, c)
        cv.clip(None)


class Text(Value):
    """Free text, e.g. Text("IP", get_ip)"""

    def __init__(self, label, func=lambda: "", goto=None, desc=None, enabled=None):
        super().__init__(func, label=label, goto=goto, desc=desc, enabled=enabled)


def fmt_bytes(value):
    """A number of bytes as text with IEC binary unit (1 KiB = 1024 B),
    e.g. 3.4 * 2**30 -> "3.4 GiB". For Value / Bar(..., fmt=fmt_bytes)."""
    if value is None:
        return "---"
    v = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if abs(v) < 999.5 or unit == "PiB":  # no 4 digits: 1000 .. 1023 MiB -> "1.0 GiB"
            break
        v /= 1024
    return f"{v:.1f} {unit}" if abs(v) < 9.95 and unit != "B" else f"{v:.0f} {unit}"


class Bar(Value):
    """Label on the left, a bar on the right, filled from lo to the value,
    with the value (and unit) in its centre. Read only.

    Bar("X:TEMP")                                       # limits of the PV (LOPR / HOPR)
    Bar("X:FAN", hi=6000)                               # static limit
    Bar("IOC:MEM_USED", hi="IOC:MEM_MAX", fmt=fmt_bytes)  # dynamic limit: another PV

    lo, hi: number (static), or PV name / function / Source (read every frame).
            None: the limit of src; lo falls back to 0.
    No value or no valid range (hi <= lo): the bar stays empty.
    """

    BAR_W = 0.5  # width of the bar, fraction of the row: bars in a column line up

    def __init__(self, src, label=None, lo=None, hi=None, fmt=None, goto=None, desc=None, **kw):
        super().__init__(src, label=label, fmt=fmt, goto=goto, desc=desc, **kw)
        self._lo = lo if lo is None or isinstance(lo, (int, float)) else source(lo)
        self._hi = hi if hi is None or isinstance(hi, (int, float)) else source(hi)

    def limits(self):
        """(lo, hi), None where unknown"""

        def get(limit, default):
            if limit is None:
                return default
            return limit if isinstance(limit, (int, float)) else limit.get()

        lo = get(self._lo, self.src.lo if self.src.lo is not None else 0)
        return lo, get(self._hi, self.src.hi)

    def fraction(self):
        """filled part of the bar: 0..1, None if there is no value or valid range"""
        v, (lo, hi) = self.src.get(), self.limits()
        try:
            return min(1.0, max(0.0, (float(v) - lo) / (hi - lo))) if hi > lo else None
        except (TypeError, ValueError):  # None or not a number
            return None

    def draw(self, cv, x, y, w, h, selected, editing):
        c = self.fg(selected)
        bw = int(w * self.BAR_W) - 1
        bx = x + w - bw - 1  # 1 px off the right edge: room for the cursor
        cv.clip((x, y, bx - x - 4, h))
        self.draw_label(cv, x, y, h, c)
        cv.clip(None)
        cv.text(bx, y, self.value_text(), c, align="center", width=bw, height=h, font=cv.small)
        f = self.fraction()
        fw = round((bw - 2) * f) if f else 0
        if fw > 0:  # inverted: the text turns dark where the bar is filled
            cv.rect(bx + 1, y + 2, fw, h - 4, invert=True)
        # outline last: inverting its antialiased corner pixels would leave them grey
        cv.rect(bx, y + 1, bw, h - 2, c, fill=False, radius=2)


class Edit(Value):
    """Editable value. Push to edit, turn to change, push to write,
    long push (or back) to cancel.

    Numbers: step (default 10**-prec), clamped to lo/hi.
    Enums (bo/mbbo records or enums=[...]): turning cycles the choices.

    Acceleration: the encoder speed (ticks/s, smoothed) is estimated from the
    ticks per frame. Above each ACCEL threshold the step is multiplied by the
    given factor, e.g. ((15, 10), (50, 100)): > 15 ticks/s -> 10x, > 50 -> 100x.

    src is the PV which is written. A read-back in a separate PV:

        Edit("LLRF:AMP", use_rbv=True)              # shows LLRF:AMP:RBV, writes LLRF:AMP
        Edit("LLRF:AMP", rbv_pv="LLRF:AMP_MON")     # other names

    The row then shows the read-back (and its label). Editing starts from the
    value of src and writes there; the metadata of src (limits, enums,
    precision) is used while editing.
    """

    ACCEL = ((25, 10), (50, 100))  # (ticks/s, step multiplier), ascending
    ACCEL_PAUSE = 0.25  # s without ticks after which the speed estimate restarts

    selectable = True

    def __init__(self, src, label=None, step=None, lo=None, hi=None, on_write=None, use_rbv=False, rbv_pv=None, **kw):
        rbv_pv = _rbv(src, rbv_pv, use_rbv)
        if rbv_pv is None:  # shows and writes src
            super().__init__(src, label=label, lo=lo, hi=hi, **kw)
            self.out = self.src
        else:  # shows the read-back, writes src
            super().__init__(rbv_pv, label=label, lo=lo, hi=hi, **kw)
            meta = {k: kw[k] for k in ("egu", "prec", "enums") if k in kw}
            self.out = source(src, lo=lo, hi=hi, **meta)
        self._desc_given = kw.get("desc") is not None
        self._step = step
        self.on_write = on_write
        self.edit_value = None
        self._t_last = 0.0
        self._speed = 0.0

    @property
    def desc(self):
        """the desc of src, else the one of the output PV"""
        if self._desc_given or self.src.desc:
            return self.src.desc
        return self.out.desc

    @property
    def step(self):
        """the step given, else one digit of the output's precision"""
        if self._step is not None:
            return self._step
        return 10.0**-self.out.prec if self.out.prec else 1

    def activate(self, gui):
        self.edit_value = self.out.get()
        if self.edit_value is None:  # no value yet (e.g. IOC not running)
            return False
        self._t_last = 0.0  # no acceleration on the first ticks
        return True

    def adjust(self, steps):
        v = self.edit_value
        out = self.out
        if out.enums is not None:
            n = len(out.enums)
            self.edit_value = (int(v) + steps) % n
            return
        v = v + steps * self.step * self._multiplier(steps)
        if out.lo is not None and out.hi is not None and out.lo < out.hi:
            v = max(out.lo, min(out.hi, v))
        if isinstance(self.edit_value, int) and isinstance(self.step, int):
            v = int(v)
        elif out.prec is not None:
            v = round(v, out.prec)  # no float drift
        self.edit_value = v

    def _multiplier(self, steps):
        """step multiplier from the encoder speed. `steps` are the ticks of
        one frame, so the speed is steps / (time since the previous frame)."""
        now = time.monotonic()
        dt = now - self._t_last
        self._t_last = now
        if dt > self.ACCEL_PAUSE:  # first ticks after a pause: no acceleration
            self._speed = 0.0
            return 1
        speed = abs(steps) / max(dt, 1e-3)
        self._speed = 0.5 * self._speed + 0.5 * speed  # smooth out frame jitter
        mult = 1
        for threshold, m in self.ACCEL:
            if self._speed > threshold:
                mult = m
        return mult

    def commit(self):
        value, self.edit_value = self.edit_value, None  # edit done, also if the write fails
        self.out.set(value)
        if self.on_write:
            self.on_write(value)

    def cancel(self):
        self.edit_value = None

    def draw(self, cv, x, y, w, h, selected, editing):
        c = self.fg(selected)
        vt = self.value_text(self.edit_value, self.out) if editing else self.value_text()
        vw = cv.text_width(vt)
        uy = y + h - 2  # underline: marks the value as editable
        aw = 0
        if editing:  # arrows left/right of the value
            aw = cv.icon_width("caret_left") + 2
            vx = x + w - vw - aw
            cv.icon(vx - aw, y, "caret_left", c, height=h)
            cv.icon(x + w - aw + 2, y, "caret_right", c, height=h)
        else:  # dotted underline, if it can be edited
            vx = x + w - vw
            if self.enabled:
                for ux in range(vx, vx + vw, 2):
                    cv.hline(ux, ux, uy, 10)
        cv.text(vx, y, vt, c, height=h)
        cv.clip((x, y, vx - x - 4 - aw * 2, h))
        self.draw_label(cv, x, y, h, c)
        cv.clip(None)


class IpEdit(Edit):
    """IPv4 address with prefix length, as text: "192.168.1.3/24".

    Push to edit: turning changes the active field (marked with arrows), a push
    moves to the next field, the push on the last field writes the address.
    Long push (or back) cancels.

        IpEdit("SYS:net:ip")                                 # string PV
        IpEdit(FuncSource(get_ip, set_ip), "IP address")     # python functions
        IpEdit(FuncSource(get_gw, set_gw), "Gateway", prefix=False)
        IpEdit(..., rbv_pv=current_ip, enabled=lambda: not dhcp.get())  # DHCP: shows the leased address

    No dotted underline: it makes the address hard to read.
    """

    ACCEL = ((25, 10),)  # fields up to 255: x10 is enough

    def __init__(self, src, label=None, prefix=True, goto=None, desc=None, use_rbv=False, rbv_pv=None, enabled=None):
        super().__init__(src, label=label, goto=goto, desc=desc, use_rbv=use_rbv, rbv_pv=rbv_pv, enabled=enabled)
        self.prefix = prefix
        self.field = 0  # index of the field being edited

    def maxima(self):
        """the largest value of each field"""
        return [255] * 4 + ([32] if self.prefix else [])

    def parse(self, text):
        """Address text "a.b.c.d/p" -> [a, b, c, d, p] (p only with prefix,
        missing: 32). None if the text is no address."""
        addr, _, p = str(text).strip().partition("/")
        parts = addr.split(".")
        try:
            fields = [int(s) for s in parts] + ([int(p) if p else 32] if self.prefix else [])
        except ValueError:
            return None
        if len(parts) != 4 or not all(0 <= f <= m for f, m in zip(fields, self.maxima(), strict=True)):
            return None
        return fields

    def format(self, fields):
        """[a, b, c, d, p] -> "a.b.c.d/p" """
        text = ".".join(str(f) for f in fields[:4])
        return f"{text}/{fields[4]}" if self.prefix else text

    def activate(self, gui):
        value = self.out.get()
        if value is None:  # no value yet (e.g. not connected)
            return False
        self.edit_value = self.parse(value) or [0, 0, 0, 0] + ([24] if self.prefix else [])
        self.field = 0
        self._t_last = 0.0
        return True

    def adjust(self, steps):
        f = self.field
        v = self.edit_value[f] + steps * self._multiplier(steps)
        self.edit_value[f] = max(0, min(self.maxima()[f], v))

    def commit(self):
        if self.field < len(self.edit_value) - 1:  # next field
            self.field += 1
            self._t_last = 0.0
            return True
        self.field = 0
        self.edit_value = self.format(self.edit_value)
        return super().commit()  # writes it

    def cancel(self):
        super().cancel()
        self.field = 0

    def draw(self, cv, x, y, w, h, selected, editing):
        if not editing:
            return Value.draw(self, cv, x, y, w, h, selected, editing)  # no underline
        c = self.fg(selected)
        aw = cv.icon_width("caret_left") + 4  # room for an arrow: 2 px to the digits (as in Edit), 2 to the dots
        texts = [str(f) for f in self.edit_value]
        seps = [".", ".", "."] + (["/"] if self.prefix else [])
        total = sum(cv.text_width(t) for t in texts + seps) + 2 * aw
        px = x + w - total
        cv.clip((x, y, px - x - 4, h))
        self.draw_label(cv, x, y, h, c)
        cv.clip(None)
        for i, t in enumerate(texts):
            if i == self.field:  # arrows around the active field only
                cv.icon(px + 2, y, "caret_left", c, height=h)
                px += aw
            px += cv.text(px, y, t, c, height=h)
            if i == self.field:
                cv.icon(px + 2, y, "caret_right", c, height=h)
                px += aw
            if i < len(seps):
                px += cv.text(px, y, seps[i], c, height=h)


def _ok_fail(value):
    return "\uf00c OK" if value else "\uf00d FAIL"


class Status(SourceItem):
    """Label plus a state text, e.g. "\\uf00c OK". A Font Awesome code point as
    first character is drawn as icon (\\uf00c check, \\uf00d cross, \\uf071 warning).

    states: list (index = value), dict (value -> text) or function value -> text.
            Default: "\\uf00c OK" if the value is true, else "\\uf00d FAIL".
    A value which states doesn't cover is shown as it is, no value as ---.

        Status("LLRF:ref_ok")
        Status("LLRF:psu", states=["\\uf00d FAULT", "\\uf00c OK", "\\uf071 DEGRADED"])
    """

    selectable = False  # a push only does goto

    def __init__(self, src, label=None, states=None, goto=None, desc=None, enabled=None):
        super().__init__(src, goto, enabled, label=label, desc=desc)
        self.states = _ok_fail if states is None else states

    def state(self):
        """the text shown for the current value"""
        v = self.src.get()
        if v is None:
            return "---"
        s = self.states
        try:
            if callable(s):
                return s(v)
            if isinstance(s, dict):
                return s[v]
            i = int(v)
            if 0 <= i < len(s):
                return s[i]
        except Exception:  # e.g. not in the dict, or a failing function: show the value
            pass
        return str(v)

    def draw(self, cv, x, y, w, h, selected, editing):
        c = self.fg(selected)
        tw = cv.text(x, y, self.state(), c, align="right", width=w, height=h)
        cv.clip((x, y, w - tw - 4, h))
        self.draw_label(cv, x, y, h, c)
        cv.clip(None)


class Permit(SourceItem):
    """Interlock permit: label, circle = instantaneous permit, square = latched
    permit (filled = permit OK, outline = no permit / tripped).

    Permit("Fast permit", fast_ok)                       # circle only, no latch
    Permit("Fast permit", fast_ok, software_latch=True)  # latch kept in software
    Permit("Fast permit", fast_ok, latched=fast_latch)   # latch from hardware / record
    Permit("Fast permit", fast_ok, latched=fast_latch, reset=reset_fast)
    Permit("Fast permit", fast_ok, latched=fast_latch, output_pv="LLRF:FAST_RESET")

    latched:        source of the latched permit (square). None: no square.
    software_latch: keep the latch in software instead (latched is ignored): it
                    trips when the permit drops and stays tripped until a push.
    reset:          function called on a push to reset the latch (also clears
                    the software latch).
    output_pv:      record which is written to 1 on a push to reset the latch.
    Interactive rows (reset, output_pv or software latch) are marked with a
    dotted underline.
    """

    SIZE = 8  # px, diameter of the circle / side of the square

    def __init__(
        self,
        src,
        label,
        latched=None,
        reset=None,
        software_latch=False,
        goto=None,
        output_pv=None,
        desc=None,
        enabled=None,
    ):
        super().__init__(src, goto, enabled, label=label, desc=desc)
        self.software_latch = software_latch
        self.latched_src = source(latched) if latched is not None and not software_latch else None
        self.has_latch = software_latch or self.latched_src is not None
        self.reset = reset
        self.out = source(output_pv) if output_pv is not None else None
        self._sw_latch = True  # software latch: permit OK since the last reset
        self.selectable = reset is not None or self.out is not None or software_latch

    def permit(self):
        """instantaneous permit"""
        try:
            return bool(self.src.get())
        except Exception:
            return False

    def latched(self):
        """latched permit (False once tripped, until reset). None without latch."""
        if not self.has_latch:
            return None
        ok = self.permit()
        if self.latched_src is not None:
            try:
                return bool(self.latched_src.get())
            except Exception:
                return False
        self._sw_latch = self._sw_latch and ok
        return self._sw_latch

    def activate(self, gui):
        if self.out is not None:
            self.out.set(1)
        if self.reset is not None:
            self.reset()
        self._sw_latch = self.permit()
        return False

    def draw(self, cv, x, y, w, h, selected, editing):
        c = self.fg(selected)
        s = self.SIZE
        cy = y + h // 2
        r = s // 2
        sx = x + w - s  # square at the right edge
        ccx = sx - 3 - s // 2 - 1  # circle on the left
        cv.circle(ccx, cy, r, c, fill=False)
        if self.permit():
            cv.circle(ccx, cy, r - 2, c)
        if self.has_latch:
            cv.rect(sx, cy - r, s, s, c, fill=False)
            if self.latched():
                cv.rect(sx + 2, cy - r + 2, s - 4, s - 4, c)
        if self.selectable and self.enabled:  # dotted underline under the rightmost indicator
            for ux in range(sx - 1, x + w + 1, 2):
                cv.hline(ux, ux, y + h - 2, 10)
        cv.clip((x, y, ccx - s // 2 - 4 - x, h))
        self.draw_label(cv, x, y, h, c)
        cv.clip(None)


class Check(SourceItem):
    """Checkbox. toggle=True lets the user flip it with a push.

    src is the PV which is written. With a read-back in a separate PV, the box
    shows the read-back and a push writes its flipped state to src. Implies
    toggle=True.

        Check("LLRF:LOOP", use_rbv=True)            # shows LLRF:LOOP:RBV, writes LLRF:LOOP
        Check("LLRF:LOOP", rbv_pv="LLRF:LOOP_MON")  # other names
    """

    def __init__(self, src, label=None, toggle=False, goto=None, desc=None, use_rbv=False, rbv_pv=None, enabled=None):
        rbv_pv = _rbv(src, rbv_pv, use_rbv)
        if rbv_pv is None:  # shows and writes src
            super().__init__(src, goto, enabled, label=label, desc=desc)
            self.out = self.src
        else:  # shows the read-back, writes src
            super().__init__(rbv_pv, goto, enabled, label=label, desc=desc)
            self.out = source(src)
        self.toggle = toggle or rbv_pv is not None

    @property
    def selectable(self):
        """a CA channel knows if it is writable only once connected"""
        return self.toggle and self.out.writable

    def activate(self, gui):
        if self.toggle:
            self.out.set(int(not self.src.get()))
        return False

    def draw(self, cv, x, y, w, h, selected, editing):
        c = self.fg(selected)
        if self.src.get():
            cv.icon(x, y, "box_checked", c, align="right", width=w, height=h)
        else:  # the solid font has no empty box
            bw = cv.icon_width("box_checked")
            cv.rect(x + w - bw, y + (h - bw + 1) // 2, bw, bw, c, fill=False, radius=2)
        self.draw_label(cv, x, y, h, c)


class Action(Item):
    """Button. confirm: question string (or True) to ask before running func."""

    def __init__(self, label, func, confirm=None, desc="", enabled=None):
        super().__init__(label, desc=desc, enabled=enabled)
        self.func = func
        self.confirm = confirm

    def activate(self, gui):
        if self.confirm:
            from .gui import Confirm

            q = self.confirm if isinstance(self.confirm, str) else self.label + "?"
            gui.push(Confirm(q, self.func))
        else:
            self.func()
        return False

    def draw(self, cv, x, y, w, h, selected, editing):
        self.draw_label(cv, x, y, h, self.fg(selected), icon="play")


class Link(Item):
    """Row which opens another screen (Menu, LogView, ...)"""

    def __init__(self, screen, label=None, desc=""):
        super().__init__(label or screen.title, desc=desc)
        self.screen = screen

    def activate(self, gui):
        gui.push(self.screen)
        return False

    def draw(self, cv, x, y, w, h, selected, editing):
        c = self.fg(selected)
        self.draw_label(cv, x, y, h, c)
        cv.icon(x, y, "right", c, align="right", width=w, height=h)


class Back(Item):
    """Goes one level up. Appended automatically to every Menu."""

    def __init__(self, label="Back"):
        super().__init__(label)

    def activate(self, gui):
        gui.pop()
        return False

    def draw(self, cv, x, y, w, h, selected, editing):
        self.draw_label(cv, x, y, h, self.fg(selected), icon="left")
