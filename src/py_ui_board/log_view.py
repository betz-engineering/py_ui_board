import collections
import logging
import time

from .drivers.ui_board_base import EV
from .gfx import H, W
from .gui import Menu, Screen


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
    the first turn or push then only shows it again (like Menu cursor_timeout).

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
