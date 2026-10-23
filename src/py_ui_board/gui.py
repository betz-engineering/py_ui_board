"""Screens and the event loop.

Navigation:
  turn            move selection / change value while editing
  short push      activate row (enter submenu, start edit, commit edit, ...)
  long push       one level back (cancels an edit)
  back button     straight to the home screen (1U board only)
  idle timeout    back to the home screen
"""

import collections
import logging
import time

from .events import EV
from .gfx import Canvas, H, W
from .items import Back, ColumnBreak, Item, Link, Status


class Screen:
    """Base class of a full screen view"""

    title = ""
    TITLE_H = 12

    def handle(self, gui, ev, n) -> bool:
        """Process event flags `ev` and `n` encoder ticks (signed, can be more
        than one per frame). Return True if consumed (long push then does not go back)."""
        return False

    def draw(self, cv, gui):
        pass

    def on_enter(self, gui):
        pass

    def draw_title(self, cv, text):
        cv.rect(0, 0, W, self.TITLE_H - 1, 3)
        cv.text(2, 0, text, 15, font=cv.bold, height=self.TITLE_H - 1)


class Menu(Screen):
    """Scrollable Prusa-style list, optionally in several columns.

    Menu("LLRF", [
        Edit("LLRF:AMP_SP"),
        Menu("Trigger", [...]),       # submenu (any Screen becomes a Link row)
        Action("Reset", reset_func, confirm=True),
    ])
    Menu("Voltages", [Value(v) for v in volts], columns=2)

    One column: the list scrolls row by row (scroll bar on the right).
    Several columns: page based. Items fill the first column top to bottom,
    then the next one; when a page is full, the next page starts. Moving the
    cursor past the last item of a page flips to the next page. The pages are
    shown as dots in the title bar (filled = current page).

    The cursor (an outline) visits every row, so read-only rows can be
    scrolled to. Editable values are underlined. A "Back" row is appended
    unless back=False.
    """

    ROW_H = 13
    COL_GAP = 5  # px between columns (the divider line is in the middle)
    CURSOR_RADIUS = 3  # corner radius of the cursor outline

    def __init__(self, title: str, items: list[Item | Screen], columns=1, back=True):
        self.title = title
        self.items = [Link(i) if isinstance(i, Screen) else i for i in items]
        for i in self.items:
            if not isinstance(i, Item):
                raise TypeError(f"menu {title!r}: {i!r} is not a menu item")
        if back:
            self.items.append(Back())
        if columns == 1:  # column breaks have no meaning in a single list
            self.items = [i for i in self.items if not isinstance(i, ColumnBreak)]
        self.columns = columns
        self.sel = self._next(-1, 1)
        self.top = 0  # first visible row
        self.editing = False
        self._slots = None

    def _next(self, start, d):
        """index of the next focusable item in direction d (stays at the end)"""
        i = start + d
        while 0 <= i < len(self.items):
            if self.items[i].focusable:
                return i
            i += d
        return start if 0 <= start < len(self.items) else -1

    @property
    def rows(self):
        return (H - self.TITLE_H) // self.ROW_H

    @property
    def slots(self):
        """(page, column, row) of every item in a multi-column menu (None for
        a ColumnBreak). Columns fill top to bottom; a ColumnBreak or a full
        column continues in the next column, after the last column on the next page."""
        if self._slots is None:
            slots, col, row = [], 0, 0
            for item in self.items:
                if isinstance(item, ColumnBreak):
                    slots.append(None)
                    if row:
                        col, row = col + 1, 0
                    continue
                if row == self.rows:
                    col, row = col + 1, 0
                slots.append((col // self.columns, col % self.columns, row))
                row += 1
            self._slots = slots
        return self._slots

    @property
    def pages(self):
        if self.columns == 1:
            return 1
        return 1 + max((s[0] for s in self.slots if s), default=0)

    @property
    def page(self):
        if self.columns == 1 or self.sel < 0:
            return 0
        return self.slots[self.sel][0]

    def draw_title(self, cv, text):
        super().draw_title(cv, text)
        if self.columns > 1 and self.pages > 1:
            self.draw_page_dots(cv, W - 3 - self.title_right_width(cv))

    def title_right_width(self, cv):
        """width of extra content right-aligned in the title bar (e.g. clock)"""
        return 0

    def draw_page_dots(self, cv, right):
        """page indicator dots, right aligned at x = right"""
        d, gap = 5, 3  # dot diameter, spacing
        x = right - self.pages * (d + gap) + gap
        cy = (self.TITLE_H - 1) // 2
        for p in range(self.pages):
            cx = x + p * (d + gap) + d // 2
            cv.circle(cx, cy, d // 2, 15, fill=p == self.page)

    def handle(self, gui, ev, n):
        if self.sel < 0:
            return False
        item = self.items[self.sel]
        if self.editing:
            if n:
                item.adjust(n)
            if ev & EV.ENC_S:
                item.commit()
                self.editing = False
            if ev & (EV.ENC_L | EV.BACK_S):
                item.cancel()
                self.editing = False
                return True
            return False
        for _ in range(abs(n)):
            self.sel = self._next(self.sel, 1 if n > 0 else -1)
        if ev & EV.ENC_S and item is not None and item.clickable:
            if item.selectable:
                self.editing = bool(item.activate(gui))
            if item.goto is not None and not self.editing:
                gui.goto(item.goto)
        return False

    def cursor_visible(self) -> bool:
        return True

    def leave(self):
        """Called when the menu is left (back / home): cancel any edit"""
        if self.editing:
            self.items[self.sel].cancel()
            self.editing = False

    def draw(self, cv, gui):
        self.draw_title(cv, self.title)
        if self.columns > 1:
            self._draw_page(cv)
        else:
            self._draw_list(cv)

    def _draw_item(self, cv, i, x, y, w):
        item = self.items[i]
        selected = i == self.sel and self.cursor_visible()
        if selected:  # cursor: always an outline, the row is never inverted
            cv.rect(x, y, w, self.ROW_H, 15, fill=False, radius=self.CURSOR_RADIUS)
        cv.clip((x, y, w, self.ROW_H))
        item.draw(cv, x + 2, y, w - 4, self.ROW_H, selected, selected and self.editing)
        cv.clip(None)

    def _draw_page(self, cv):
        cols, gap = self.columns, self.COL_GAP
        cw = (W - (cols - 1) * gap) // cols  # column width without the gap
        page = self.page
        for i, slot in enumerate(self.slots):
            if slot and slot[0] == page:
                _, c, r = slot
                self._draw_item(cv, i, c * (cw + gap), self.TITLE_H + r * self.ROW_H, cw)
        for c in range(1, cols):  # divider line in the middle of the gap
            cv.vline(c * (cw + gap) - gap // 2 - 1, self.TITLE_H, H - 1, 3)

    def _draw_list(self, cv):
        rows = self.rows
        if self.sel >= 0:  # keep selection visible
            self.top = max(min(self.top, self.sel), self.sel - rows + 1)
        scroll = len(self.items) > rows
        w = W - (4 if scroll else 0) - 1
        for r in range(min(rows, len(self.items) - self.top)):
            self._draw_item(cv, self.top + r, 0, self.TITLE_H + r * self.ROW_H, w)
        if scroll:  # scroll bar
            total = H - self.TITLE_H
            bh = max(4, total * rows // len(self.items))
            by = self.TITLE_H + (total - bh) * self.top // (len(self.items) - rows)
            cv.vline(W - 2, self.TITLE_H, H - 1, 3)
            cv.rect(W - 3, by, 3, bh, 12)


class Home(Menu):
    """Status overview (default / idle screen), in two columns.

    Every row can jump to the screen with the details (goto=...); Back
    from there returns to Home. A "Menu" row is appended which opens `menu`.

    The cursor is hidden after `cursor_timeout` s without input. While it
    is hidden, the first turn or push only makes it visible again.

    Home("RF Station 1", [
        Status("Clocks", clocks_ok, goto=clocks_menu),
        Value(amp_rb, goto=llrf_menu),
    ], menu)
    """

    def __init__(self, title, items, menu=None, columns=2, cursor_timeout=5):
        items = list(items)
        if menu is not None:
            items.append(Link(menu, "Menu"))
        super().__init__(title, items, columns=columns, back=False)
        self.menu = menu
        self.cursor_timeout = cursor_timeout
        self._t_input = -1e9  # cursor hidden at start

    def cursor_visible(self):
        return time.monotonic() - self._t_input < self.cursor_timeout

    def on_enter(self, gui):
        self._t_input = -1e9

    def handle(self, gui, ev, n):
        if not (ev & EV.ENC_S or n):
            return False
        visible = self.cursor_visible()
        self._t_input = time.monotonic()
        if not visible:  # first input only wakes up the cursor
            return True
        return super().handle(gui, ev, n)

    def draw_title(self, cv, text):
        super().draw_title(cv, text)
        cv.text(0, 0, self._clock(), 15, font=cv.bold, align="right", width=W - 2, height=self.TITLE_H - 1)

    @staticmethod
    def _clock():
        return time.strftime("%H:%M:%S")

    def title_right_width(self, cv):
        return cv.text_width(self._clock(), cv.bold) + 6

    def health(self):
        """Worst state of all Status rows: True / None (warning) / False"""
        states = [i.state() for i in self.items if isinstance(i, Status)]
        if False in states:
            return False
        if None in states:
            return None
        return True


class Confirm(Screen):
    """Yes / No question. Runs func on Yes, then closes itself."""

    def __init__(self, question, func):
        self.title = question
        self.func = func
        self.yes = False

    def on_enter(self, gui):
        self.yes = False

    def handle(self, gui, ev, n):
        if n % 2:
            self.yes = not self.yes
        if ev & EV.ENC_S:
            gui.pop()
            if self.yes:
                self.func()
        return False

    def draw(self, cv, gui):
        cv.rect(16, 6, W - 32, H - 12, 15, fill=False, radius=4)
        cv.text(0, 12, self.title, 15, font=cv.bold, align="center", width=W, height=13)
        for k, (txt, val) in enumerate((("No", False), ("Yes", True))):
            x = W // 2 - 60 + k * 70
            if self.yes == val:
                cv.rect(x, 36, 50, 14, 15, radius=3)
            cv.text(x, 36, txt, 0 if self.yes == val else 15, align="center", width=50, height=14)


class LogHandler(logging.Handler):
    """Keeps the last `n` log records in memory"""

    def __init__(self, n=500, level=logging.DEBUG):
        super().__init__(level)
        self.records = collections.deque(maxlen=n)
        self.count = 0  # total number of records seen (to detect changes)

    def emit(self, record):
        self.records.append(record)
        self.count += 1


class LogView(Screen):
    """Scrollable log viewer, newest entry at the bottom.

    Turning moves a line cursor. One step above the top line the cursor
    selects the level filter in the title bar; turning further back scrolls
    the log, turning forward past the bottom line scrolls towards the newest.
    With the cursor on the newest entry the view follows new entries ("LIVE");
    otherwise it stays put (pause icon + number of newer lines). A scroll
    bar shows the position.

    Push on a line opens a LogDetail page with the whole message. Push on
    the filter edits it like an Edit value (arrows, turn, push = apply,
    long push / back = cancel).

    In live mode the cursor is hidden after `cursor_timeout` s without input;
    the first turn or push then only shows it again (like on Home).

    log = LogView("Log")            # attaches a LogHandler to the root logger
    """

    FILTER = -1  # cursor value: level filter in the title bar
    cursor_timeout = 5  # s

    LINE_H = 10
    LEVELS = [logging.DEBUG, logging.INFO, logging.WARNING, logging.ERROR]
    LETTER = {logging.DEBUG: "D", logging.INFO: "I", logging.WARNING: "W", logging.ERROR: "E", logging.CRITICAL: "C"}

    def __init__(self, title="Log", handler=None, logger=None, level=logging.INFO):
        self.title = title
        if handler is None:
            handler = LogHandler()
            (logger or logging.getLogger()).addHandler(handler)
        self.handler = handler
        self.level = level
        self.anchor = None  # last shown record when not live
        self.cur = None  # cursor: None = newest entry (live), FILTER, or row on screen
        self.edit_level = None  # level while editing the filter, None = not editing
        self._t_input = time.monotonic()

    def on_enter(self, gui):
        self._t_input = time.monotonic()

    def cursor_visible(self):
        """the cursor only hides in live mode"""
        return not self.live or time.monotonic() - self._t_input < self.cursor_timeout

    @property
    def rows(self):
        return (H - self.TITLE_H) // self.LINE_H

    def lines(self):
        return [r for r in self.handler.records if r.levelno >= self.level]

    @property
    def live(self):
        return self.cur is None

    def _end(self, lines):
        """index after the last shown line"""
        if self.live:
            return len(lines)
        try:
            return lines.index(self.anchor) + 1
        except ValueError:  # anchor dropped out of the buffer: oldest lines
            return min(self.rows, len(lines))

    def _view(self, lines):
        """(start, end, cursor row) of the shown lines; cursor row FILTER or 0..end-start-1"""
        end = self._end(lines)
        start = max(0, end - self.rows)
        cur = end - start - 1 if self.live else min(self.cur, end - start - 1)
        return start, end, cur

    def selected(self):
        """record under the cursor, None if the cursor is on the filter / log empty"""
        lines = self.lines()
        start, end, cur = self._view(lines)
        return lines[start + cur] if cur >= 0 else None

    def select(self, record):
        """put the cursor on a record (view only scrolls if it is not visible)"""
        lines = self.lines()
        try:
            i = lines.index(record)
        except ValueError:
            return
        start, end, _ = self._view(lines)
        if not start <= i < end:
            end = max(i + 1, min(self.rows, len(lines)))
            start = max(0, end - self.rows)
        if i == len(lines) - 1 and end == len(lines):
            self.cur, self.anchor = None, None  # newest entry: live
        else:
            self.cur, self.anchor = i - start, lines[end - 1]

    def move(self, n):
        """move the cursor n steps (positive = towards newer), scrolling at the edges"""
        lines = self.lines()
        start, end, cur = self._view(lines)
        for _ in range(abs(n)):
            vis = end - start
            if n < 0:
                if cur == self.FILTER:  # above the top: scroll back
                    if start > 0:
                        start, end = start - 1, end - 1
                else:
                    cur -= 1  # row 0 -> filter
            elif cur < vis - 1:
                cur += 1
            elif end < len(lines):  # bottom row: scroll forward
                start, end = start + 1, end + 1
        vis = end - start
        if cur >= 0 and cur == vis - 1 and end == len(lines):
            self.cur, self.anchor = None, None  # on the newest entry: live
        else:
            self.cur, self.anchor = cur, lines[end - 1] if lines else None

    def handle(self, gui, ev, n):
        if n or ev & EV.ENC_S:
            visible = self.cursor_visible()
            self._t_input = time.monotonic()
            if not visible:  # first input only shows the cursor again
                return False
        if self.edit_level is not None:  # editing the level filter
            if n:
                i = self.LEVELS.index(self.edit_level)
                self.edit_level = self.LEVELS[max(0, min(len(self.LEVELS) - 1, i + n))]
            if ev & EV.ENC_S:
                self.level, self.edit_level = self.edit_level, None
                self.cur = self.anchor = None  # new filter: back to live
            if ev & (EV.ENC_L | EV.BACK_S):
                self.edit_level = None  # cancel
                return True
            return False
        if n:
            self.move(n)
        if ev & EV.ENC_S:
            if self.cur == self.FILTER:
                self.edit_level = self.level if self.level in self.LEVELS else self.LEVELS[0]
            elif (rec := self.selected()) is not None:
                gui.push(LogDetail(rec, self))
        return False

    def draw_title(self, cv, text):
        super().draw_title(cv, text)
        th = self.TITLE_H - 1
        x = cv.text_width(text, cv.bold) + 10
        name = logging.getLevelName(self.edit_level if self.edit_level is not None else self.level)
        nw = cv.text_width(name, cv.bold)
        if self.edit_level is not None:  # edit mode: arrows around the level
            aw = cv.icon_width("caret_left") + 2
            cv.icon(x, 0, "caret_left", 15, height=th)
            cv.text(x + aw, 0, name, 15, font=cv.bold, height=th)
            cv.icon(x + aw + nw + 2, 0, "caret_right", 15, height=th)
        else:  # dotted underline = editable
            cv.text(x, 0, name, 15, font=cv.bold, height=th)
            for ux in range(x, x + nw, 2):
                cv.hline(ux, ux, th - 1, 10)
            if self.cur == self.FILTER:  # cursor on the filter
                cv.rect(x - 3, 0, nw + 6, th + 1, 15, fill=False, radius=Menu.CURSOR_RADIUS)

    def draw(self, cv, gui):
        lines = self.lines()
        lh, rows = self.LINE_H, self.rows
        start, end, cur = self._view(lines)
        self.draw_title(cv, self.title)
        th = self.TITLE_H - 1
        if self.live:
            cv.text(0, 0, "LIVE", 15, font=cv.bold, align="right", width=W - 2, height=th)
        else:  # paused: number of newer lines below the view
            tw = cv.text(0, 0, f"+{len(lines) - end}", 15, font=cv.bold, align="right", width=W - 2, height=th)
            cv.icon(W - 2 - tw - 3 - cv.icon_width("pause"), 0, "pause", 15, height=th)
        f = cv.small
        lw = cv.text_width("W", f) + 3  # width of the level letter box
        tw_max = W - 5  # room for the scroll bar
        for r, rec in enumerate(lines[start:end]):
            y = self.TITLE_H + r * lh
            ts = time.strftime("%H:%M:%S", time.localtime(rec.created))
            c = 15 if rec.levelno >= logging.WARNING else 10
            letter = self.LETTER.get(rec.levelno, "?")
            if rec.levelno >= logging.ERROR:
                cv.rect(0, y, lw, lh, 15)
                cv.text(0, y, letter, 0, font=f, align="center", width=lw, height=lh)
            else:
                cv.text(0, y, letter, c, font=f, align="center", width=lw, height=lh)
            cv.clip((0, y, tw_max - 2, lh))  # stay inside the line cursor
            tw = cv.text(lw + 3, y, ts, 7, font=f, height=lh)
            cv.text(lw + 7 + tw, y, rec.getMessage(), c, font=f, height=lh)
            cv.clip(None)
            if r == cur and self.edit_level is None and self.cursor_visible():  # line cursor
                cv.rect(lw + 1, y, tw_max - lw - 1, lh, 15, fill=False, radius=Menu.CURSOR_RADIUS)
        if len(lines) > rows:  # scroll bar
            total = H - self.TITLE_H
            bh = max(4, total * rows // len(lines))
            by = self.TITLE_H + (total - bh) * start // (len(lines) - rows)
            cv.vline(W - 2, self.TITLE_H, H - 1, 3)
            cv.rect(W - 3, by, 3, bh, 12)


def wrap_text(cv, text, width, font):
    """split text into lines no wider than width px (word wrap, long words are broken)"""
    out = []
    for para in text.splitlines() or [""]:
        line = ""
        for word in para.split(" "):
            cand = f"{line} {word}" if line else word
            if cv.text_width(cand, font) <= width:
                line = cand
                continue
            if line:
                out.append(line)
            while cv.text_width(word, font) > width:  # break words longer than a line
                k = len(word)
                while k > 1 and cv.text_width(word[:k], font) > width:
                    k -= 1
                out.append(word[:k])
                word = word[k:]
            line = word
        out.append(line)
    return out


class LogDetail(Screen):
    """Full log entry: level, logger name, date and time in the title, the
    word-wrapped message (plus traceback) below. Turn to scroll; scrolling
    past the end / start continues with the next / previous entry of `view`
    (whose cursor follows). Push or long push / back to return."""

    LINE_H = LogView.LINE_H

    def __init__(self, record, view=None):
        self.view = view
        self.show(record)

    def show(self, record, at_end=False):
        """show a record, from the top or (at_end) its last page"""
        self.record = record
        self.title = record.levelname
        self._lines = None
        self.top = 10**9 if at_end else 0  # clamped in draw()
        if self.view is not None:
            self.view.select(record)

    def text(self):
        r = self.record
        txt = r.getMessage()
        if r.exc_info and not r.exc_text:
            r.exc_text = logging.Formatter().formatException(r.exc_info)
        if r.exc_text:
            txt += "\n" + r.exc_text
        if r.stack_info:
            txt += "\n" + r.stack_info
        return txt

    def lines(self, cv):
        if self._lines is None:  # wrapped once, the record does not change
            self._lines = wrap_text(cv, self.text(), W - 7, cv.small)
        return self._lines

    @property
    def rows(self):
        return (H - self.TITLE_H) // self.LINE_H

    def _neighbour(self, d):
        """next (d=1) / previous (d=-1) record in the view, or None"""
        if self.view is None:
            return None
        records = self.view.lines()
        try:
            i = records.index(self.record) + d
        except ValueError:  # dropped out of the buffer / filtered
            return None
        return records[i] if 0 <= i < len(records) else None

    def handle(self, gui, ev, n):
        if ev & EV.ENC_S:
            gui.pop()
            return False
        last = max(0, len(self.lines(gui.cv)) - self.rows)
        self.top = min(self.top, last)
        for _ in range(abs(n)):
            if n > 0 and self.top < last:
                self.top += 1
            elif n < 0 and self.top > 0:
                self.top -= 1
            elif (rec := self._neighbour(1 if n > 0 else -1)) is not None:
                self.show(rec, at_end=n < 0)
                last = max(0, len(self.lines(gui.cv)) - self.rows)
                self.top = min(self.top, last)
            else:
                break
        return False

    def draw_title(self, cv, text):
        super().draw_title(cv, text)
        th = self.TITLE_H - 1
        ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.record.created))
        tsw = cv.text(0, 0, ts, 15, align="right", width=W - 2, height=th)
        x = cv.text_width(text, cv.bold) + 8
        cv.clip((x, 0, W - 2 - tsw - 6 - x, th))  # logger name between level and time
        cv.text(x, 0, self.record.name, 12, height=th)
        cv.clip(None)

    def draw(self, cv, gui):
        self.draw_title(cv, self.title)
        lines, rows, lh = self.lines(cv), self.rows, self.LINE_H
        self.top = min(self.top, max(0, len(lines) - rows))
        for i, s in enumerate(lines[self.top : self.top + rows]):
            cv.text(0, self.TITLE_H + i * lh, s, 15, font=cv.small, height=lh)
        if len(lines) > rows:  # scroll bar
            total = H - self.TITLE_H
            bh = max(4, total * rows // len(lines))
            by = self.TITLE_H + (total - bh) * self.top // (len(lines) - rows)
            cv.vline(W - 2, self.TITLE_H, H - 1, 3)
            cv.rect(W - 3, by, 3, bh, 12)


class Gui:
    """Owns the screen stack, reads events from the board and redraws.

    gui = Gui(board, home, leds=func)
    gui.run()           # blocking loop
    # or call gui.tick() regularly from your own loop / thread

    leds: optional function gui -> (leda, ledb), called on every redraw.
          Default: LED A (1U) / LED (legacy) shows Home.health().

    Inputs are read every tick (fps). The screen is only rendered after an
    input / navigation, or every `refresh` seconds to show new values. Call
    gui.invalidate() to force a redraw on the next tick (e.g. from a PV
    callback). A frame is sent to the board only if it differs from the last one.
    """

    def __init__(self, board, home, idle_timeout=120, fps=30, leds=None, refresh=0.1):
        self.board = board
        self.home = home
        self.stack = [home]
        self.idle_timeout = idle_timeout
        self.period = 1 / fps
        self.refresh = refresh
        self.leds = leds if leds is not None else self.default_leds
        self.cv = Canvas()
        self._invalid = True
        self._t_draw = 0.0
        self._t_input = time.monotonic()
        self._last_fb = None
        self._last_leds = None
        self._enc = None  # last absolute encoder count

    @property
    def screen(self):
        return self.stack[-1]

    def push(self, screen):
        self.stack.append(screen)
        screen.on_enter(self)

    def pop(self):
        if len(self.stack) > 1:
            s = self.stack.pop()
            if isinstance(s, Menu):
                s.leave()

    def goto(self, screen):
        """Open a screen on top of the current one (Back returns here)"""
        self.push(screen)

    def go_home(self):
        while len(self.stack) > 1:
            self.pop()
        self.home.on_enter(self)

    def read_ticks(self):
        """Encoder ticks since the last call, from the absolute (int16) hardware
        counter. Can be several ticks per frame when the encoder is turned fast."""
        enc = self.board.get_encoder_ticks(delta=False)
        if self._enc is None:
            self._enc = enc
        n = ((enc - self._enc + 0x8000) & 0xFFFF) - 0x8000  # int16 wrap around
        self._enc = enc
        return n

    def invalidate(self):
        """render the screen on the next tick"""
        self._invalid = True

    def handle(self, ev, n=0):
        ev &= ~(EV.ROT_CW | EV.ROT_CCW)  # ticks come from read_ticks()
        if ev & ~(EV.ENC | EV.BACK) or n:
            self._t_input = time.monotonic()
            self._invalid = True
        if ev & EV.BACK_L:
            self.go_home()
            return
        consumed = self.screen.handle(self, ev, n)
        if ev & (EV.ENC_L | EV.BACK_S) and not consumed:
            self.pop()

    def tick(self):
        ev = self.board.get_event_flags()
        self.handle(ev, self.read_ticks())
        now = time.monotonic()
        if self.idle_timeout and now - self._t_input > self.idle_timeout:
            self.go_home()
            self._t_input = now
            self._invalid = True
        if not self._invalid and now - self._t_draw < self.refresh:
            self.board.draw()
            return
        self._invalid = False
        self._t_draw = now
        self.cv.clear()
        self.screen.draw(self.cv, self)
        fb = self.cv.tobytes()
        if fb != self._last_fb:  # only send changed frames
            self.board.send_fb_image(fb)
            self._last_fb = fb
        leds = self.leds(self)
        if leds != self._last_leds:
            self.board.set_led(*leds)
            self._last_leds = leds
        self.board.draw()

    def run(self):
        while True:
            t0 = time.monotonic()
            self.tick()
            time.sleep(max(0.0, self.period - (time.monotonic() - t0)))

    @staticmethod
    def default_leds(gui):
        h = gui.home.health() if isinstance(gui.home, Home) else True
        c = {True: 2, None: 3, False: 1}[h]  # green / orange / red
        return (c, c)
