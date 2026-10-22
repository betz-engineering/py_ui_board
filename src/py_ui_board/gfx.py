"""Drawing on the 256 x 64 greyscale framebuffer, based on pygame-ce.

Colours are plain ints 0..15 (OLED grey levels), internally scaled to 0..255.
"""

import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame
import pygame.freetype

W, H = 256, 64

FONT_DIR = os.path.join(os.path.dirname(__file__), "fonts")


def font_path(name):
    """path of a font bundled with the package"""
    return os.path.join(FONT_DIR, name)


# Font Awesome 7 Free Solid code points
ICONS = {
    "ok": "\uf00c",  # check
    "fail": "\uf00d",  # xmark
    "warn": "\uf071",  # triangle-exclamation
    "ok_circle": "\uf058",
    "fail_circle": "\uf057",
    "warn_circle": "\uf06a",
    "right": "\uf054",  # chevron-right
    "left": "\uf053",  # chevron-left
    "caret_left": "\uf0d9",
    "caret_right": "\uf0da",
    "play": "\uf04b",
    "home": "\uf015",
    "box": "\uf0c8",  # square
    "box_checked": "\uf14a",  # square-check
    "bolt": "\uf0e7",
    "wifi": "\uf1eb",
    "chip": "\uf2db",
    "gear": "\uf013",
    "lock": "\uf023",
    "unlock": "\uf09c",
    "clock": "\uf017",
    "list": "\uf03a",
}


def grey(c):
    v = max(0, min(15, int(c))) * 17
    return (v, v, v)


def load_font(name, size, antialiased=True):
    """Load a bundled (or absolute path) font. Use antialiased=False only for
    pixel fonts drawn at their native size."""
    f = pygame.freetype.Font(font_path(name) if not os.path.isabs(name) else name, size)
    f.antialiased = antialiased
    f.pad = False
    return f


class Canvas:
    def __init__(self):
        """A 256 x 64 drawing surface with a few convenience functions."""
        pygame.freetype.init()
        self.surf = pygame.Surface((W, H))

        self.font = load_font("PixeloidSans.otf", 9, antialiased=False)  # default font
        self.bold = load_font("PixeloidSans-Bold.otf", 9, antialiased=False)
        self.mono = load_font("PixeloidMono.otf", 9, antialiased=False)
        self.small = load_font("lemon.bdf", 10, antialiased=False)  # for log window

        self.icons = load_font("FontAwesome7Free-Solid-900.otf", 9)

    # ---------------------------------------------------------------- basics
    def clear(self, c=0):
        self.surf.set_clip(None)
        self.surf.fill(grey(c))

    def clip(self, rect=None):
        self.surf.set_clip(rect)

    def rect(self, x, y, w, h, c=15, fill=True, radius=0):
        pygame.draw.rect(self.surf, grey(c), (x, y, w, h), 0 if fill else 1, border_radius=radius)

    def hline(self, x0, x1, y, c=15):
        pygame.draw.line(self.surf, grey(c), (x0, y), (x1, y))

    def vline(self, x, y0, y1, c=15):
        pygame.draw.line(self.surf, grey(c), (x, y0), (x, y1))

    def line(self, x0, y0, x1, y1, c=15, width=1):
        pygame.draw.line(self.surf, grey(c), (x0, y0), (x1, y1), width)

    def circle(self, x, y, r, c=15, fill=True):
        pygame.draw.circle(self.surf, grey(c), (x, y), r, 0 if fill else 1)

    # ------------------------------------------------------------------ text
    def text_width(self, s, font=None):
        return (font or self.font).get_rect(s).width if s else 0

    def text(self, x, y, s, c=15, font=None, align="left", width=None, height=None):
        """Draw text. align: left / right / center within width (or relative to x
        if width is None). If height is given, the capital letters are centred
        vertically in the box y .. y + height, otherwise y is the top of the font."""
        if not s:
            return 0
        f = font or self.font
        r = f.get_rect(s)
        if height is not None:
            cap = f.get_rect("H").y  # cap height: top of "H" above the baseline
            y += (height - cap + 1) // 2 - (f.get_sized_ascender() - cap)
        if align == "right":
            x = (x + width if width is not None else x) - r.width
        elif align == "center":
            x = (x + width // 2 if width is not None else x) - r.width // 2
        # place the text relative to the font ascender, so different strings line up
        pos = (x, y + f.get_sized_ascender() - r.y)
        if self.surf.get_clip() == self.surf.get_rect():
            f.render_to(self.surf, pos, s, grey(c))
        else:  # freetype's render_to ignores the clip rectangle, blit() honours it
            img, _ = f.render(s, grey(c))
            self.surf.blit(img, pos)
        return r.width

    def line_height(self, font=None):
        return (font or self.font).get_sized_height()

    def icon(self, x, y, name, c=15, align="left", width=None, height=13):
        """Draw an icon (key of ICONS or a code point) vertically centred in the
        box y .. y + height. Returns its width."""
        ch = ICONS.get(name, name)
        r = self.icons.get_rect(ch)
        if align == "right":
            x = (x + width if width is not None else x) - r.width
        elif align == "center":
            x = (x + width // 2 if width is not None else x) - r.width // 2
        img, _ = self.icons.render(ch, grey(c))
        self.surf.blit(img, (x, y + (height - r.height + 1) // 2))
        return r.width

    def icon_width(self, name):
        return self.icons.get_rect(ICONS.get(name, name)).width

    # -------------------------------------------------------------- output
    def tobytes(self):
        """8 bit greyscale, 1 byte per pixel, row major (256 * 64 bytes)"""
        return pygame.image.tobytes(self.surf, "RGB")[::3]
