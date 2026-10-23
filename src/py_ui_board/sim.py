"""SDL (pygame-ce) simulator of the ui_board / ui_board_1u hardware.

Same interface as the hardware driver.
"""

import os
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

from .events import EV

OLED_W, OLED_H = 256, 64
LONG_PUSH_S = 0.5


def _int16(v):
    return ((v + 0x8000) & 0xFFFF) - 0x8000


class _Button:
    """Emulates the push / short / long detection of the FPGA for one button"""

    def __init__(self, ev_inst, ev_p, ev_s, ev_l):
        self.ev_inst, self.ev_p, self.ev_s, self.ev_l = ev_inst, ev_p, ev_s, ev_l
        self.pressed = False
        self.t_push = 0.0
        self.long_sent = False

    def down(self):
        if self.pressed:
            return 0
        self.pressed = True
        self.t_push = time.monotonic()
        self.long_sent = False
        return self.ev_p

    def up(self):
        if not self.pressed:
            return 0
        flags = self.poll()  # long timeout may have expired since the last poll
        self.pressed = False
        return flags | (0 if self.long_sent else self.ev_s)

    def poll(self):
        """_L is set as soon as the long push timeout expires"""
        if self.pressed and not self.long_sent and time.monotonic() - self.t_push >= LONG_PUSH_S:
            self.long_sent = True
            return self.ev_l
        return 0


# keyboard mapping
KEYS_CW = (pygame.K_RIGHT,)
KEYS_CCW = (pygame.K_LEFT,)
KEYS_ENC = (pygame.K_DOWN,)
KEYS_BACK = (pygame.K_UP, pygame.K_BACKSPACE)


class UiBoard:
    def __init__(self, legacy=False, scale=3):
        """
        Simulation interface for ui-board
        legacy=True: ui_board (1 red/green LED, no back button)
        legacy=False: ui_board_1u (2 RGB LEDs, encoder button + back button)
        """
        self.legacy = legacy
        self.scale = scale

        # We keep some state here to generate the encoder EV events
        self.last_enc = 0
        self.processed_ticks = 0

        pygame.display.init()  # not pygame.init(): the audio subsystem alone costs ~6 % CPU
        pygame.font.init()
        pygame.key.set_repeat(250, 40)
        s = scale
        self._margin = 10 * s
        self._led_area = 64 * s
        w = OLED_W * s + 2 * self._margin + self._led_area
        h = OLED_H * s + 2 * self._margin
        title = "ui_board (legacy)" if legacy else "ui_board_1u"
        self._win = pygame.display.set_mode((w, h))
        pygame.display.set_caption(f"{title} simulator")
        self._font = pygame.font.Font(None, 6 * s)
        # OLED colour ramp for the 16 grey levels (slightly warm white)
        self._palette = [(int(g * 17), int(g * 17), int(g * 15.5)) for g in range(16)]
        self._lut = bytes(v >> 4 for v in range(256))

        self._btn_enc = _Button(EV.ENC, EV.ENC_P, EV.ENC_S, EV.ENC_L)
        self._btn_back = _Button(EV.BACK, EV.BACK_P, EV.BACK_S, EV.BACK_L)
        self.reset()

    # ----------------------------------------------------------- internals
    def _pump(self):
        """Process SDL events and redraw if something changed. Called from every
        public method."""
        for e in pygame.event.get():
            if e.type in (pygame.WINDOWEXPOSED, pygame.WINDOWRESTORED, pygame.WINDOWSIZECHANGED):
                self._dirty = True
            if e.type == pygame.QUIT:
                pygame.quit()
                raise SystemExit(0)
            elif e.type == pygame.KEYDOWN:
                if e.key in KEYS_CW:
                    self._ticks += 1
                elif e.key in KEYS_CCW:
                    self._ticks -= 1
                elif e.key in KEYS_ENC:
                    self._flags |= self._btn_enc.down()
                elif e.key in KEYS_BACK and not self.legacy:
                    self._flags |= self._btn_back.down()
            elif e.type == pygame.KEYUP:
                if e.key in KEYS_ENC:
                    self._flags |= self._btn_enc.up()
                elif e.key in KEYS_BACK and not self.legacy:
                    self._flags |= self._btn_back.up()
            elif e.type == pygame.MOUSEWHEEL:
                self._ticks += e.y
            elif e.type == pygame.WINDOWFOCUSLOST:
                # avoid stuck buttons when the key-up goes to another window
                self._flags |= self._btn_enc.up() | self._btn_back.up()
        self._flags |= self._btn_enc.poll() | self._btn_back.poll()

    def _led_rgb(self, v):
        if self.legacy:
            # 2 colours: red, green, both = orange
            return {0: (40, 40, 40), 1: (255, 0, 0), 2: (0, 220, 0), 3: (255, 150, 0)}[v & 3]
        if v & 7 == 0:
            return (40, 40, 40)
        return (255 if v & 1 else 0, 255 if v & 2 else 0, 255 if v & 4 else 0)

    def draw(self):
        if not self._dirty:  # redraw / flip only when the OLED, LEDs or window changed
            return

        self._dirty = False

        s, m = self.scale, self._margin
        win = self._win
        win.fill((60, 60, 66))  # chassis front panel
        ox = m + self._led_area  # OLED x position, LEDs are left of it
        pygame.draw.rect(win, (15, 15, 15), (ox - m // 2, m // 2, OLED_W * s + m, OLED_H * s + m))
        win.blit(pygame.transform.scale(self._oled, (OLED_W * s, OLED_H * s)), (ox, m))

        # 2 LEDs on a horizontal line, left of the OLED
        if self.legacy:
            leds = [("PWR", (0, 220, 0)), ("LED", self._led_rgb(self._ledb))]  # left one: green, always on
        else:
            leds = [("A", self._led_rgb(self._leda)), ("B", self._led_rgb(self._ledb))]
        y = m + OLED_H * s // 2
        for i, (name, rgb) in enumerate(leds):
            x = self._led_area * (2 * i + 1) // 4
            pygame.draw.circle(win, (20, 20, 20), (x, y), 7 * s)
            pygame.draw.circle(win, rgb, (x, y), 5 * s)
            t = self._font.render(name, True, (200, 200, 200))
            win.blit(t, (x - t.get_width() // 2, y + 9 * s))

        pygame.display.flip()

    # ----------------------------------------------------------- public API
    def reset(self):
        """reset the chips, clear the screen"""
        self._oled = pygame.Surface((OLED_W, OLED_H))
        self._oled.fill(self._palette[0])
        self._leda = 0
        self._ledb = 0
        self._flags = 0
        self._ticks = 0
        self.last_enc = 0
        self.processed_ticks = 0
        self._btn_enc.pressed = self._btn_back.pressed = False
        self._fb = None
        self._dirty = True
        self._pump()

    def send_fb_image(self, img):
        """Display an image on the OLED. img is either
        - bytes-like, 256 * 64 bytes, 8 bit greyscale, row major, or
        - a PIL Image (256 x 64, converted to mode L)
        only the 4 MSBs are sent to the display
        """
        if hasattr(img, "tobytes") and hasattr(img, "size"):  # PIL Image
            if img.size != (OLED_W, OLED_H):
                raise ValueError(f"image must be {OLED_W}x{OLED_H}, got {img.size}")
            img = img.convert("L").tobytes()
        data = bytes(img)
        if len(data) != OLED_W * OLED_H:
            raise ValueError(f"expected {OLED_W * OLED_H} bytes, got {len(data)}")
        if data != self._fb:
            self._fb = data
            # keep only the 4 MSBs -> 16 grey levels, mapped through the OLED palette
            self._oled = pygame.image.frombytes(data.translate(self._lut), (OLED_W, OLED_H), "P")
            self._oled.set_palette(self._palette)
            self._dirty = True
        self._pump()

    def get_encoder_ticks(self, delta=False):
        """returns encoder count as int16
        if delta is true, returns number of encoder ticks (and direction) since last call
        if delta is false, returns accumulated encoder ticks since bit-file load
        """
        self._pump()
        if delta:
            d = _int16(self._ticks - self.last_enc)
            self.last_enc = self._ticks
            return d
        return _int16(self._ticks)

    def set_led(self, leda=None, ledb=None):
        """set the RGB-LED color to the 3 LSBs. Value is from 0 - 7.
        Legacy UI_BOARD only supports the 2 LSBs of ledb"""
        old = (self._leda, self._ledb)
        if leda is not None:
            self._leda = leda & 7
        if ledb is not None:
            self._ledb = ledb & (3 if self.legacy else 7)
        if (self._leda, self._ledb) != old:
            self._dirty = True
        self._pump()

    def get_event_flags(self):
        """returns the event-flags as defined in EV"""
        self._pump()
        f = self._flags
        self._flags = 0
        if self._btn_enc.pressed:
            f |= EV.ENC
        if self._btn_back.pressed:
            f |= EV.BACK
        # one encoder tick per call
        diff = _int16(self._ticks - self.processed_ticks)
        if diff > 0:
            f |= EV.ROT_CW
            self.processed_ticks += 1
        elif diff < 0:
            f |= EV.ROT_CCW
            self.processed_ticks -= 1
        return EV(f)
