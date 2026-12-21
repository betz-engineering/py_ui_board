"""Screens and the event loop.

Navigation:
  turn            move selection / change value while editing
  short push      activate row (enter submenu, start edit, commit edit, ...)
  long push       one level back (cancels an edit)
  back button     straight to the home screen (1U board only)
  idle timeout    back to the home screen
"""

import asyncio
import logging
import math
import time
from typing import NamedTuple

from .drivers.ui_board_base import EV, UiBoardBase
from .gfx import Canvas, H, W
from .items import Back, ColumnBreak, Help, Item, Link

log = logging.getLogger(__name__)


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

    def draw_title(self, cv, text, info="", right=W - 2):
        """Title bar: `text` on the left, `info` right aligned at x = right.
        info wins if both don't fit, but the title keeps up to a third of the bar."""
        h = self.TITLE_H - 1
        cv.rect(0, 0, W, h, 3)
        x = right
        if info:
            x = max(min(cv.text_width(text, cv.bold) + 8, W // 3), right - cv.text_width(info))
            cv.clip((x, 0, right - x, h))
            cv.text(x, 0, info, 12, height=h)
            cv.clip(None)
        cv.clip((0, 0, x - 4, h))
        cv.text(2, 0, text, 15, font=cv.bold, height=h)
        cv.clip(None)


class Slot(NamedTuple):
    """Where Menu.layout puts an item"""

    page: int
    col: int
    row: int  # from the top of the page (one column: of the whole list), in rows of Menu.ROW_H
    span: int  # rows it takes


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

    The title bar shows the help text (desc) of the selected row on the right.

    icon_column=True: the labels start after a column for icons (a Font
    Awesome code point as first character of the label, Action's and Back's
    icons), so labels with and without icon line up.

    With cursor_timeout (s) the cursor is hidden after that time without
    input and when the menu is entered; the first turn or push then only
    shows it again. While it is hidden (or the selected row has no help
    text), the title bar shows the date and time (CLOCK_FMT). Typical home screen:

    Menu("RF Station", [
        Status(clocks_ok, "Clocks", goto=clocks_menu),
        Value(amp_rb, goto=llrf_menu),
        main_menu,
    ], columns=2, back=False, cursor_timeout=5)
    """

    ROW_H = 13
    COL_GAP = 5  # px between columns (the divider line is in the middle)
    CURSOR_RADIUS = 3  # corner radius of the cursor outline
    ICON_SLOT = 15  # px, icon column of the labels with icon_column=True (icons up to 12 px + gap)
    PAGE_DOT = 8  # px per page dot in the title bar (dot + spacing)
    CLOCK_FMT = "%Y-%m-%d %H:%M:%S"  # title bar clock (time.strftime)

    def __init__(
        self,
        title: str,
        items: list[Item | Screen],
        columns=1,
        back=True,
        cursor_timeout=None,
        icon_column=False,
        side=(),
        side_width=100,
    ):
        self.title = title
        self.side = list(side)  # display only items in a fixed column on the right, e.g. Help()
        self.side_width = side_width
        if self.side and columns != 1:
            raise ValueError(f"menu {title!r}: a side column needs columns=1")
        if sum(i.row_span for i in self.side) > self.rows:
            raise ValueError(f"menu {title!r}: the side items take more than {self.rows} rows")
        self.icon_column = icon_column  # labels start after a column for icons, so they line up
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
        self.top_row = 0  # one column: the first row on the screen (see window())
        self.editing = False
        self._layout = None
        self.cursor_timeout = cursor_timeout
        self._t_input = -1e9  # time of the last input; cursor hidden at start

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
        """rows on the screen"""
        return (H - self.TITLE_H) // self.ROW_H

    @property
    def layout(self):
        """The Slot of every item (None for a ColumnBreak).

        Each item takes item.row_span rows. Columns are filled top to bottom. A ColumnBreak, or an item which
        doesn't fit into the rest of the column, continues in the next column;
        after the last column on the next page. One column: a single column of
        unlimited height, which scrolls (see window())."""
        if self._layout is None:
            height = self.rows if self.columns > 1 else math.inf
            slots, col, row = [], 0, 0
            for item in self.items:
                if isinstance(item, ColumnBreak):
                    slots.append(None)
                    if row:
                        col, row = col + 1, 0
                    continue
                span = item.row_span
                if span > self.rows:
                    raise ValueError(f"menu {self.title!r}: row_span {span} of {item!r} > {self.rows} rows")
                if row + span > height:
                    col, row = col + 1, 0
                slots.append(Slot(col // self.columns, col % self.columns, row, span))
                row += span
            self._layout = slots
        return self._layout

    @property
    def pages(self):
        return 1 + max((s.page for s in self.layout if s), default=0)

    @property
    def page(self):
        """the page of the selected item"""
        return self.layout[self.sel].page if self.sel >= 0 else 0

    def window(self):
        """The first row on the screen. Pages are shown whole (0); one column
        scrolls just enough to show the selected item completely."""
        if self.columns == 1 and self.sel >= 0:
            s = self.layout[self.sel]
            self.top_row = min(self.top_row, s.row)  # above the screen: scroll up
            self.top_row = max(self.top_row, s.row + s.span - self.rows)  # below: scroll down
            return self.top_row
        return 0

    def title_info(self):
        """Right part of the title bar: the help text (desc) of the selected
        row. Menus with cursor_timeout (home screen) show the clock instead
        while the cursor is hidden or the selected row has no help text.
        With a Help() in the side column, the desc is shown there instead."""
        show_desc = self.sel >= 0 and self.cursor_visible() and not any(isinstance(i, Help) for i in self.side)
        desc = self.items[self.sel].desc if show_desc else ""
        if not desc and self.cursor_timeout is not None:
            return time.strftime(self.CLOCK_FMT)
        return desc

    def draw_title(self, cv, text):
        dots = self.columns > 1 and self.pages > 1
        right = W - 3 - self.PAGE_DOT * self.pages - 4 if dots else W - 2
        super().draw_title(cv, text, self.title_info(), right)
        if dots:
            self.draw_page_dots(cv, W - 3)

    def draw_page_dots(self, cv, right):
        """page indicator dots, right aligned at x = right"""
        d, gap = 5, self.PAGE_DOT - 5  # dot diameter, spacing
        x = right - self.pages * (d + gap) + gap
        cy = (self.TITLE_H - 1) // 2
        for p in range(self.pages):
            cx = x + p * (d + gap) + d // 2
            cv.circle(cx, cy, d // 2, 15, fill=p == self.page)

    def handle(self, gui, ev, n):
        if self.cursor_timeout is not None and (ev & EV.ENC_S or n):
            visible = self.cursor_visible()
            self._t_input = time.monotonic()
            if not visible:  # first input only shows the cursor
                return True
        if self.sel < 0:
            return False
        item = self.items[self.sel]
        if self.editing:
            if n:
                item.adjust(n)
            if ev & EV.ENC_S:
                self.editing = False  # also if the write fails
                self.editing = bool(item.commit())  # True: e.g. the next field of an IpEdit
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

    def on_enter(self, gui):
        self._t_input = -1e9

    def cursor_visible(self) -> bool:
        return self.cursor_timeout is None or time.monotonic() - self._t_input < self.cursor_timeout

    def leave(self):
        """Called when the menu is left (back / home): cancel any edit"""
        if self.editing:
            self.items[self.sel].cancel()
            self.editing = False

    def draw(self, cv, gui):
        """The items of the current page, or of the scrolled window of one column"""
        self.draw_title(cv, self.title)
        top, rows, page, gap = self.window(), self.rows, self.page, self.COL_GAP
        length = max((s.row + s.span for s in self.layout if s), default=0)  # one column: rows of all items
        scroll = self.columns == 1 and length > rows
        side_x = W - self.side_width if self.side else W + gap  # x of the side column
        list_w = side_x - gap  # width of the menu items
        if self.columns > 1:
            cw = (list_w - (self.columns - 1) * gap) // self.columns  # column width without the gap
        else:
            cw = list_w - (4 if scroll else 0) - 1  # room for the scroll bar
        for i, s in enumerate(self.layout):
            if s and s.page == page and top <= s.row and s.row + s.span <= top + rows:
                y = self.TITLE_H + (s.row - top) * self.ROW_H
                self._draw_item(cv, i, s.col * (cw + gap), y, cw, s.span * self.ROW_H)
        for c in range(1, self.columns):  # divider line in the middle of the gap
            cv.vline(c * (cw + gap) - gap // 2 - 1, self.TITLE_H, H - 1, 3)
        if scroll:
            self._draw_scroll_bar(cv, top, length, list_w)
        if self.side:
            if not scroll:  # else the scroll bar divides
                cv.vline(side_x - gap // 2 - 1, self.TITLE_H, H - 1, 3)
            self._draw_side(cv, side_x)

    def _draw_item(self, cv, i, x, y, w, h):
        item = self.items[i]
        selected = i == self.sel and self.cursor_visible()
        if selected:  # cursor: always an outline, the row is never inverted
            cv.rect(x, y, w, h, 15, fill=False, radius=self.CURSOR_RADIUS)
        cv.clip((x, y, w, h))
        item.icon_slot = self.ICON_SLOT if self.icon_column else 0
        item.draw(cv, x + 2, y, w - 4, h, selected, selected and self.editing)
        cv.clip(None)

    def _draw_scroll_bar(self, cv, top, length, right):
        """one column: the window (top, self.rows) on the list (length rows), at x = right"""
        total = H - self.TITLE_H
        bh = max(4, total * self.rows // length)
        by = self.TITLE_H + (total - bh) * top // (length - self.rows)
        cv.vline(right - 2, self.TITLE_H, H - 1, 3)
        cv.rect(right - 3, by, 3, bh, 12)

    def _draw_side(self, cv, x):
        """the side items, top to bottom, never scrolled. Their context: the selected row."""
        y, w = self.TITLE_H, W - x
        selected = self.items[self.sel] if self.sel >= 0 else None
        for item in self.side:
            h = item.row_span * self.ROW_H
            item.context = selected
            cv.clip((x, y, w, h))
            item.draw(cv, x, y, w, h, False, False)
            cv.clip(None)
            y += h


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
            cv.text(
                x,
                36,
                txt,
                0 if self.yes == val else 15,
                align="center",
                width=50,
                height=14,
            )


class Gui:
    """Owns the screen stack, reads events from the board and redraws.

    gui = Gui(board, home, leds=func)
    gui.run()           # blocking loop
    # or call gui.tick() regularly from your own loop / thread

    leds: optional function gui -> (leda, ledb), called every tick.
          None: the LEDs are left alone.

    fps: maximum frames per second

    idle_timeout: go back to home screen after X seconds. 0 = never.

    invert_timeout: invert screen after X seconds (to prevent burn-in). 0 = disable inversion.

    The screen is rendered every tick; a frame or LED state is sent to the
    board only if it differs from the last one.
    """

    def __init__(self, board: UiBoardBase, home, idle_timeout=120, fps=30, leds=None, invert_timeout=0):
        self.board = board
        self.home = home
        self.stack = [home]
        self.idle_timeout = idle_timeout
        self.period = 1 / fps
        self.leds = leds
        self.invert_timeout = invert_timeout
        self._last_inversion = time.monotonic()
        self._is_inverted = False
        self.cv = Canvas()
        self._t_input = time.monotonic()
        self._last_fb = None
        self._last_leds = None
        self._enc_count = None  # last absolute encoder count for deltas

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

    def handle(self, ev: EV, n=0):
        if ev & ~(EV.ENC | EV.BACK) or n:
            self._t_input = time.monotonic()
        if ev & EV.BACK_L:
            self.go_home()
            return
        screen = self.screen
        try:
            consumed = screen.handle(self, ev, n)
        except Exception:
            # e.g. an Action, or a write to a disconnected PV: the GUI keeps running
            log.exception("%s: input failed", getattr(screen, "title", type(screen).__name__))
            return
        if ev & (EV.ENC_L | EV.BACK_S) and not consumed:
            self.pop()

    def tick(self):
        enc_count, ev = self.board.read_inputs()

        # Encoder ticks since the last frame
        if self._enc_count is None:
            self._enc_count = enc_count
        enc_delta = enc_count - self._enc_count
        self._enc_count = enc_count

        self.handle(ev, enc_delta)
        now = time.monotonic()

        if self.idle_timeout > 0 and now - self._t_input > self.idle_timeout:
            self.go_home()
            self._t_input = now

        if self.invert_timeout > 0 and now - self._last_inversion > self.invert_timeout:
            self._is_inverted = not self._is_inverted
            self._last_inversion = now

        self.cv.clear()
        self.screen.draw(self.cv, self)
        fb = self.cv.tobytes(self._is_inverted)
        if fb != self._last_fb:  # only send changed frames
            self.board.send_fb_image(fb)
            self._last_fb = fb
        leds = self.leds(self) if self.leds else None
        if leds is not None and leds != self._last_leds:
            self.board.set_led(*leds)
            self._last_leds = leds

    def run(self):
        """blocks forever"""
        while True:
            t0 = time.monotonic()
            self.tick()
            time.sleep(max(0.0, self.period - (time.monotonic() - t0)))

    async def async_run(self):
        """run this with: asyncio.run_coroutine_threadsafe(gui.async_run(), dispatcher.loop)"""
        asyncio.current_task().set_name("fp_gui")
        while True:
            t0 = time.monotonic()
            self.tick()
            await asyncio.sleep(max(0.0, self.period - (time.monotonic() - t0)))
