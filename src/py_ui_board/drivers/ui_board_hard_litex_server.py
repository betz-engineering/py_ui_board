"""
Interface class to attach the python UI demo to real ui_board hardware
through the litex-server.

Tested with an Obsidian board running this LiteX code:
https://gitlab.lbl.gov/llrf-projects/litex_obsidian/-/blob/rev110/utils/ui_board_example/ui_board_hard_soc.py

Needs litex_server to be running. For example with:
    litex_server --uart --uart-port /dev/ttyUSB1 --uart-baudrate 2000000 &
"""

from time import sleep

from litex import RemoteClient

from .ui_board_base import BOARD_TYPE, EV, UiBoardBase


class UiBoard(UiBoardBase):
    def __init__(self, rc: RemoteClient, board_type=BOARD_TYPE.UI_BOARD_1U):
        """
        rc: Litex RemoteClient for interfacing with litex-server
        """
        self.rc = rc
        self.FB_BASE = rc.bases.ui_ssd1322_framebuffer

        self.reset(board_type)

    def reset(self, board_type: BOARD_TYPE | None = None):
        """reset the ui_board hardware, clear the screen
        board_type: Which version of the ui_board is connected"""
        if board_type is None:
            board_type = self.board_type
        else:
            self.board_type = board_type

        self.rc.regs.ui_reset.write(1)
        sleep(0.01)

        # Disable the LEDs
        self.mcp_output_state = 1 if self.board_type == BOARD_TYPE.UI_BOARD else 0xFFFF
        self.rc.regs.ui_outputs.write(self.mcp_output_state)

        # How many buttons do we have?
        self.rc.regs.ui_event_active.write(0b01 if self.board_type == BOARD_TYPE.UI_BOARD else 0b11)
        # Always active low
        self.rc.regs.ui_event_invert.write(0b11)
        self.rc.regs.ui_enable_interrupt.write(1)

        # Read once to clear
        self.rc.regs.ui_event_flags.read()
        self._last_enc = self.rc.regs.ui_encoder.read()
        self._enc_count = 0

        # Clear the screen
        self.rc.write(self.FB_BASE, [0] * (256 * 64 // 8))
        self.rc.regs.ui_send_fb.write(1)

    def send_fb_image(self, img: bytes):
        """Display the bitmap Image on the OLED
        img must be 256 x 64 pixels with 8 bit greyscale per pixel (L)
        only the 4 MSBs are sent to the display
        """
        packed8 = self._pack_fb_bytes(img)
        packed32 = memoryview(packed8).cast("I")
        self.rc.write(self.FB_BASE, packed32.tolist())
        self.rc.regs.ui_send_fb.write(1)

    def read_inputs(self):
        # Unwrap encoder count
        raw = self.rc.regs.ui_encoder.read()
        self._enc_count += self._sign_extend(raw - self._last_enc, 16)
        self._last_enc = raw

        # ui_board_1u encoder has a 4 times higher resolution
        enc = self._enc_count
        if self.board_type == BOARD_TYPE.UI_BOARD_1U:
            enc = self._enc_count // 4

        return enc, EV(self.rc.regs.ui_event_flags.read())

    def set_led(self, leda=None, ledb=None):
        """set the RGB-LED color to the 3 LSBs. Value is from 0 - 7.
        Legacy UI_BOARD only supports the 2 LSBs of ledb"""

        # Only supported on ui_board_1u
        if leda is not None and self.board_type > BOARD_TYPE.UI_BOARD:
            # LEDs are active high for the legacy ui_board and active low for ui_board_1u
            leda = ~leda
            self.mcp_output_state &= ~(7 << 8)
            self.mcp_output_state |= (leda & 7) << 8

        # 2 bits on ui_board, 3 bits on ui_board_1u
        if ledb is not None:
            if self.board_type == BOARD_TYPE.UI_BOARD_1U:
                ledb = ~ledb
            self.mcp_output_state &= ~(7 << 4)
            self.mcp_output_state |= (ledb & 7) << 4

        self.rc.regs.ui_outputs.write(self.mcp_output_state)
