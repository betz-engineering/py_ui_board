"""
Interface class to attach the python UI demo to real ui_board hardware
through the litex-server.

Tested with an Obsidian board running this LiteX code:
https://gitlab.lbl.gov/llrf-projects/litex_obsidian/-/blob/rev110/utils/ui_board_example/ui_board_hard_soc.py

Needs litex_server to be running. For example with:
    litex_server --uart --uart-port /dev/ttyUSB1 --uart-baudrate 2000000 &
"""

from time import sleep

import numpy as np
from litex import RemoteClient

from .events import EV


def sign_extend(value, bits):
    shift = bits - 1
    return (value ^ (1 << shift)) - (1 << shift)


class UiBoard:
    def __init__(self, rc: RemoteClient, is_legacy=False):
        """
        rc: Litex RemoteClient for interfacing with litex-server
        is_legacy: True for ui_board, False for ui_board_1u
        """
        self.rc = rc
        self.FB_BASE = rc.bases.ui_ssd1322_framebuffer
        self.is_legacy = is_legacy

        # Note the LSB is connected to the SSD1322 reset pin on legacy ui_board
        self.mcp_output_state = 1 if is_legacy else 0xFFFF

        # We keep some state here to generate the encoder EV events
        self.last_enc = 0
        self.processed_ticks = 0

        self.reset()

    def reset(self):
        """reset the chips, clear the screen"""
        self.rc.regs.ui_reset.write(1)
        sleep(0.01)

        # Disable the LEDs
        self.mcp_output_state = 1 if self.is_legacy else 0xFFFF
        self.rc.regs.ui_outputs.write(self.mcp_output_state)

        # How many buttons do we have?
        self.rc.regs.ui_event_active.write(0b01 if self.is_legacy else 0b11)
        # Always active low
        self.rc.regs.ui_event_invert.write(0b11)
        self.rc.regs.ui_enable_interrupt.write(1)

        # Read once to clear
        self.rc.regs.ui_event_flags.read()

        # Clear the screen
        self.rc.write(self.FB_BASE, [0] * (256 * 64 // 8))
        self.rc.regs.ui_send_fb.write(1)

    def send_fb_image(self, img: bytes):
        """Display the bitmap Image on the OLED
        img must be 256 x 64 pixels with 8 bit greyscale per pixel (L)
        only the 4 MSBs are sent to the display
        """
        img_np = np.frombuffer(img, dtype=np.uint8)
        bytes_np = (img_np[0::2] & 0xF0) | ((img_np[1::2] >> 4) & 0xF)
        words_np = bytes_np.view("<u4")

        self.rc.write(self.FB_BASE, words_np.tolist())
        self.rc.regs.ui_send_fb.write(1)

    def get_encoder_ticks(self, delta=False):
        """returns encoder count as int16
        if delta is true, returns number of encoder ticks (and direction) since last call
        if delta is false, returns accumulated encoder ticks since bit-file load
        """
        enc = sign_extend(self.rc.regs.ui_encoder.read(), 16)
        if not self.is_legacy:
            enc = enc // 4

        if not delta:
            return enc

        enc_diff = enc - self.last_enc
        self.last_enc = enc
        return enc_diff

    def set_led(self, leda=None, ledb=None):
        """set the RGB-LED color to the 3 LSBs. Value is from 0 - 7.
        Legacy UI_BOARD only supports the 2 LSBs of ledb"""

        # Only supported on ui_board_1u
        if leda is not None and not self.is_legacy:
            # LEDs are active high for the legacy ui_board and active low for ui_board_1u
            leda = ~leda
            self.mcp_output_state &= ~(7 << 8)
            self.mcp_output_state |= (leda & 7) << 8

        # 2 bits on ui_board, 3 bits on ui_board_1u
        if ledb is not None:
            if not self.is_legacy:
                ledb = ~ledb
            self.mcp_output_state &= ~(7 << 4)
            self.mcp_output_state |= (ledb & 7) << 4

        self.rc.regs.ui_outputs.write(self.mcp_output_state)

    def _get_rotate_events(self):
        """Converts the encoder number into a series of left / right events"""
        flags = 0
        ticks = self.get_encoder_ticks(False)

        if ticks < self.processed_ticks:
            flags |= EV.ROT_CCW
            self.processed_ticks -= 1
        elif ticks > self.processed_ticks:
            flags |= EV.ROT_CW
            self.processed_ticks += 1

        return flags

    def get_event_flags(self):
        """returns the event-flags as defined in EV"""
        return EV(self.rc.regs.ui_event_flags.read() | self._get_rotate_events())


if __name__ == "__main__":
    main()
