"""Drawing on the 256 x 64 greyscale framebuffer, based on pygame-ce.

Colours are plain ints 0..15 (OLED grey levels), internally scaled to 0..255.
"""

import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame
import pygame.freetype

W, H = 256, 64

FONT_DIR = os.path.join(os.path.dirname(__file__), "fonts")
FONT = os.path.join(FONT_DIR, "DejaVuSans.ttf")  # bundled with the package
FONT_BOLD = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")


def grey(c):
    v = max(0, min(15, int(c))) * 17
    return (v, v, v)


class Canvas:
    def __init__(self, font_size=10, font=None, bold_font=None):
        """A 256 x 64 drawing surface with a few convenience functions"""
        pygame.freetype.init()
        self.surf = pygame.Surface((W, H))
        self.font = pygame.freetype.Font(font or FONT, font_size)
        self.bold = pygame.freetype.Font(bold_font or FONT_BOLD, font_size)
        self.small = pygame.freetype.Font(font or FONT, font_size - 2)
        for f in (self.font, self.bold, self.small):
            f.antialiased = True
            f.pad = False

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

    def text(self, x, y, s, c=15, font=None, align="left", width=None):
        """Draw text with its top at y. align: left / right / center within width
        (or relative to x if width is None)."""
        if not s:
            return 0
        f = font or self.font
        r = f.get_rect(s)
        if align == "right":
            x = (x + width if width is not None else x) - r.width
        elif align == "center":
            x = (x + width // 2 if width is not None else x) - r.width // 2
        # place the text relative to the font ascender, so different strings line up
        f.render_to(self.surf, (x, y + f.get_sized_ascender() - r.y), s, grey(c))
        return r.width

    def line_height(self, font=None):
        return (font or self.font).get_sized_height()

    # -------------------------------------------------------------- output
    def tobytes(self):
        """8 bit greyscale, 1 byte per pixel, row major (256 * 64 bytes)"""
        return pygame.image.tobytes(self.surf, "RGB")[::3]
