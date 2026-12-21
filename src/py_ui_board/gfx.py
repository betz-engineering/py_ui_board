"""Drawing on the 256 x 64 greyscale framebuffer, based on pygame-ce.

Colours are plain ints 0..15 (OLED grey levels), internally scaled to 0..255.
"""

import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

W, H = 256, 64

FONT_DIR = os.path.join(os.path.dirname(__file__), "fonts")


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
    "pause": "\uf04c",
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


def load_font(name, size):
    """Load a bundled font."""
    return pygame.font.Font(os.path.join(FONT_DIR, name), size)


class Canvas:
    SUPERSAMPLE = 4  # oversampling factor for antialiased shapes

    def __init__(self):
        """A 256 x 64 drawing surface with a few convenience functions.
        Rounded corners, circles and lines are antialiased."""
        pygame.font.init()
        self.surf = pygame.Surface((W, H))
        self._shape_cache = {}

        # pixel fonts, drawn at their native size without antialiasing
        self.font = load_font("PixeloidSans.otf", 9)  # default font
        self.bold = load_font("PixeloidSans-Bold.otf", 9)
        self.mono = load_font("PixeloidMono.otf", 9)
        self.small = load_font("lemon.bdf", 10)  # for log window

        self.icons = load_font("FontAwesome7Free-Solid-900.otf", 10)  # antialiased

    # ---------------------------------------------------------------- basics
    def clear(self, c=0):
        self.surf.set_clip(None)
        self.surf.fill(grey(c))

    def clip(self, rect=None):
        self.surf.set_clip(rect)

    def rect(self, x, y, w, h, c=15, fill=True, radius=0, invert=False):
        """Rectangle. With radius > 0 the rounded corners are antialiased,
        straight edges stay sharp. invert: instead of drawing in grey level c,
        invert the pixels below (c -> 15 - c), e.g. text on a progress bar."""
        if radius > 0 or invert:

            def draw(s, k):
                pygame.draw.rect(
                    s,
                    (255, 255, 255),
                    (0, 0, w * k, h * k),
                    0 if fill else k,
                    border_radius=radius * k,
                )

            self.shape(x, y, w, h, draw, c, key=("rect", w, h, fill, radius), invert=invert)
        else:
            pygame.draw.rect(self.surf, grey(c), (x, y, w, h), 0 if fill else 1)

    def hline(self, x0, x1, y, c=15):
        pygame.draw.line(self.surf, grey(c), (x0, y), (x1, y))

    def vline(self, x, y0, y1, c=15):
        pygame.draw.line(self.surf, grey(c), (x, y0), (x, y1))

    def line(self, x0, y0, x1, y1, c=15, width=1):
        pygame.draw.aaline(self.surf, grey(c), (x0, y0), (x1, y1), width)

    def circle(self, x, y, r, c=15, fill=True):
        pygame.draw.aacircle(self.surf, grey(c), (x, y), r, 0 if fill else 1)

    def shape(self, x, y, w, h, draw, c=15, key=None, invert=False):
        """Draw an arbitrary antialiased shape by supersampling.

        draw(surface, k) paints white on a (w * k) x (h * k) surface with alpha;
        the result is scaled down and blitted at (x, y) in grey level c, or with
        invert=True inverts the pixels below it. Pass a hashable key to cache the
        rendered shape (e.g. the cursor outline).
        """
        mask = self._shape_cache.get(key) if key is not None else None
        if mask is None:
            k = self.SUPERSAMPLE
            big = pygame.Surface((w * k, h * k), pygame.SRCALPHA)
            draw(big, k)
            mask = pygame.transform.smoothscale(big, (w, h))
            # smoothscale darkens the colour of edge pixels by their coverage;
            # make it white, so the coverage (alpha) only counts once when blitting
            mask.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_MAX)
            if key is not None:
                if len(self._shape_cache) > 256:
                    self._shape_cache.clear()
                self._shape_cache[key] = mask
        if invert:
            # the pixels below the shape, inverted (255 - p), with the coverage of the shape as alpha
            r = pygame.Rect(x, y, w, h).clip(self.surf.get_rect())
            img = pygame.Surface(r.size, pygame.SRCALPHA)
            img.fill((255, 255, 255, 255))
            img.blit(self.surf, (0, 0), r, special_flags=pygame.BLEND_RGB_SUB)
            img.blit(mask, (0, 0), (r.x - x, r.y - y, r.w, r.h), special_flags=pygame.BLEND_RGBA_MULT)
            self.surf.blit(img, r)
        else:
            img = mask.copy()
            img.fill(grey(c) + (255,), special_flags=pygame.BLEND_RGBA_MULT)  # white -> grey c, alpha kept
            self.surf.blit(img, (x, y))

    # ------------------------------------------------------------------ text
    @staticmethod
    def _split_icon(s):
        """(icon, rest): a first character from Unicode's private use area
        (Font Awesome icons, e.g. "\\uf00c OK") is drawn with the icon font"""
        if s and "\ue000" <= s[0] <= "\uf8ff":
            return s[0], s[1:]
        return None, s

    def text_width(self, s, font=None):
        icon, s = self._split_icon(s)
        w = (font or self.font).size(s)[0] if s else 0
        return w + (self.icon_width(icon) if icon else 0)

    def text(self, x, y, s, c=15, font=None, align="left", width=None, height=None, icon_slot=None):
        """Draw text. align: left / right / center within width (or relative to x
        if width is None). If height is given, the capital letters are centred
        vertically in the box y .. y + height, otherwise y is the top of the font.
        A Font Awesome code point as the first character is drawn as icon.
        icon_slot (px, left aligned text only): the icon is centred in a column
        of this width and the text starts after it, with or without icon."""
        if not s:
            return 0
        f = font or self.font
        icon_box_h = height if height is not None else f.get_height()
        if icon_slot:
            icon, s = self._split_icon(s)
            if icon:
                self.icon(x, y, icon, c, align="center", width=icon_slot - 3, height=icon_box_h)
            return icon_slot + self.text(x + icon_slot, y, s.lstrip(" "), c, f, height=height)
        w = self.text_width(s, f)
        if align == "right":
            x = (x + width if width is not None else x) - w
        elif align == "center":
            x = (x + width // 2 if width is not None else x) - w // 2
        icon, s = self._split_icon(s)
        if icon:
            x += self.icon(x, y, icon, c, height=icon_box_h)
        if s:
            if height is not None:
                cap = f.metrics("H")[0][3]  # cap height: top of "H" above the baseline
                y += (height - cap + 1) // 2 - (f.get_ascent() - cap)
            self.surf.blit(f.render(s, False, grey(c)), (x, y))
        return w

    def line_height(self, font=None):
        return (font or self.font).get_height()

    def wrap_text(self, text, width, font=None):
        """split text into lines no wider than width px (word wrap, long words are broken)"""
        out = []
        for para in text.splitlines() or [""]:
            line = ""
            for word in para.split(" "):
                cand = f"{line} {word}" if line else word
                if self.text_width(cand, font) <= width:
                    line = cand
                    continue
                if line:
                    out.append(line)
                while self.text_width(word, font) > width:  # break words longer than a line
                    k = len(word)
                    while k > 1 and self.text_width(word[:k], font) > width:
                        k -= 1
                    out.append(word[:k])
                    word = word[k:]
                line = word
            out.append(line)
        return out

    def icon(self, x, y, name, c=15, align="left", width=None, height=13):
        """Draw an icon (key of ICONS or a code point) vertically centred in the
        box y .. y + height. Returns its width."""
        img = self.icons.render(ICONS.get(name, name), True, grey(c))
        ink = img.get_bounding_rect()  # the icon without the line spacing
        if align == "right":
            x = (x + width if width is not None else x) - ink.w
        elif align == "center":
            x = (x + width // 2 if width is not None else x) - ink.w // 2
        self.surf.blit(img, (x, y + (height - ink.h + 1) // 2), ink)
        return ink.w

    def icon_width(self, name):
        return self.icons.render(ICONS.get(name, name), True, (255, 255, 255)).get_bounding_rect().w

    # -------------------------------------------------------------- output
    def tobytes(self, inverted=False):
        """8 bit greyscale, 1 byte per pixel, row major (256 * 64 bytes)"""
        out_surf = self.surf

        if inverted:
            # Create a temporary white surface of the same size
            inv_surf = pygame.Surface(self.surf.get_size())
            inv_surf.fill((255, 255, 255))
            # Subtract your surface from white to invert it instantly
            inv_surf.blit(self.surf, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
            out_surf = inv_surf

        return pygame.image.tobytes(out_surf, "RGB")[::3]
