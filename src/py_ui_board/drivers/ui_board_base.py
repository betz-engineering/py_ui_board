"""Event flags returned by get_event_flags() of the ui_board driver / simulator"""

from abc import ABC, abstractmethod
from enum import IntEnum, IntFlag


# // We support:
# //   * legacy ui_board, dual color LED, no back button, using 8-bit MCP23S08
# //   * ui_board_1u, 2x RGB LED, back button, using 16 bit MCP23S17
class BOARD_TYPE(IntEnum):
    UI_BOARD = 0
    UI_BOARD_1U = 1


class EV(IntFlag):
    # Meaning of the bits in the value returned by get_event_flags()
    # It indicates which events happened since the last call
    # Instantaneous value (1 = pushed)
    ENC = 1 << 0  # encoder button
    BACK = 1 << 1  # back button
    # On push
    ENC_P = 1 << 4
    BACK_P = 1 << 5
    # Short push and release
    ENC_S = 1 << 8
    BACK_S = 1 << 9
    # Long push
    ENC_L = 1 << 12
    BACK_L = 1 << 13


# Lookup tables (half a kB) for _pack_fb_bytes
_HI = bytes(v & 0xF0 for v in range(256))
_LO = bytes(v >> 4 for v in range(256))


class UiBoardBase(ABC):
    @abstractmethod
    def reset(self):
        """reset the chips, clear the screen"""

    @abstractmethod
    def send_fb_image(self, img: bytes):
        """Display an image on the OLED.
        img is bytes object of size 256 * 64 bytes, 8 bit greyscale, row major.
        Only the 4 MSBs of each byte are sent to the display
        """

    @abstractmethod
    def read_inputs(self) -> tuple[int, EV]:
        """returns enc_count, event_flags
        enc_count is the current absolute encoder count.
            it shouldn't wrap over within at least the int32 range
        event_flags are button pushes, as defined in EV
        """

    @abstractmethod
    def set_led(self, leda=None, ledb=None):
        """set the RGB-LED color to the 3 LSBs. Value is from 0 - 7.
        Legacy UI_BOARD only supports the 2 LSBs of ledb"""

    def _pack_fb_bytes(self, img8: bytes) -> bytes:
        """convert 8 bpp image to 4 bpp (2 pixels per byte, first pixel in the MSBs)"""
        if len(img8) != 256 * 64:
            raise ValueError(f"expected {256 * 64} bytes, got {len(img8)}")
        # using 2 huge integers (65536 bits wide) to do the bit manipulation.
        # Sounds crazy but it's 10 times faster than a python loop.
        hi = int.from_bytes(img8[0::2].translate(_HI), "big")
        lo = int.from_bytes(img8[1::2].translate(_LO), "big")
        return (hi | lo).to_bytes(8192, "big")

    def _sign_extend(self, value: int, bits: int):
        sign_bit = 1 << (bits - 1)
        return (value & (sign_bit - 1)) - (value & sign_bit)
