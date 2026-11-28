import atexit
import json
from pathlib import Path
from time import sleep

import numpy as np
from pynq import DefaultIP

from .ui_board_base import BOARD_TYPE, EV, UiBoardBase


class UiBoardHardIp(DefaultIP):
    bindto = ["xilinx.com:module_ref:ui_board_hard_axi:1.0"]

    def __init__(self, description):
        """PYNQ driver for the ui_board using the ui_board_hard memory-mapped interface"""
        json_path = Path(__file__).parent / "ui_board_hard_axi.json"
        with open(json_path) as f:
            self.json_dat = json.load(f)

        description["registers"] = self.json_dat["csr_registers"]
        super().__init__(description)

        # `fb` = uint32 view of the framebuffer region
        # CAREFUL: never print the `fb`. Numpy will try 64 bit access on the AXI-lite bus,
        # which will fail the whole process with an BUS_ERROR exception.
        FB_BASE = self.json_dat["csr_bases"]["ui_ssd1322_framebuffer"] // 4  # offset in [32 bit words]
        self.fb = self.mmio.array[FB_BASE : FB_BASE + 2048]


class UiBoard(UiBoardBase):
    def __init__(self, ip: UiBoardHardIp, board_type=BOARD_TYPE.UI_BOARD_1U):
        """
        Usage:
            ol = Overlay("design.bit")
            ui = UiBoard(ol.ui_board_hard_axi_0, board_type=BOARD_TYPE.UI_BOARD)
        """
        self.ip = ip

        # shortcuts for register-map and framebuffer (which are used here a lot)
        self.rm = ip.register_map
        self.fb = ip.fb
        self.reset(board_type)
        atexit.register(self.clear)

    def clear(self):
        """clear the screen, disable LEDs. Call it on shutdown."""
        self.set_led(0, 0)
        self.fb[:] = 0
        self.rm.ui_send_fb[:] = 1

    def reset(self, board_type: BOARD_TYPE | None = None):
        """reset the ui_board hardware, clear the screen
        board_type: Which version of the ui_board is connected"""
        if board_type is None:
            board_type = self.board_type
        else:
            self.board_type = board_type

        self.rm.ui_reset[:] = 1
        sleep(0.01)

        # Reset line
        # Note the LSB is connected to the SSD1322 reset pin on legacy ui_board
        self.mcp_output_state = 1 if self.board_type == BOARD_TYPE.UI_BOARD else 0xFFFF
        self.rm.ui_outputs[:] = self.mcp_output_state

        # How many buttons do we have?
        self.rm.ui_event_active[:] = 0b01 if self.board_type == BOARD_TYPE.UI_BOARD else 0b11
        # Always active low
        self.rm.ui_event_invert[:] = 0b11
        self.rm.ui_enable_interrupt[:] = 1

        # Read once to clear
        self.rm.ui_event_flags[:]
        self._last_enc = self.rm.ui_encoder[:]
        self._enc_count = 0

        self.clear()

    def send_fb_image(self, img: bytes):
        """Display the bitmap image on the OLED
        img must be 256 x 64 pixels with 8 bit greyscale (L)
        only the 4 MSBs of each pixel are sent to the display
        """
        img_np = np.frombuffer(img, dtype=np.uint8)
        bytes_np = (img_np[0::2] & 0xF0) | ((img_np[1::2] >> 4) & 0xF)
        self.fb[:] = bytes_np.view("<u4")
        self.rm.ui_send_fb[:] = 1

    def read_inputs(self):
        # Unwrap encoder count
        raw = self.rm.ui_encoder[:]
        self._enc_count += self._sign_extend(raw - self._last_enc, 16)
        self._last_enc = raw

        # ui_board_1u encoder has a 4 times higher resolution
        enc = self._enc_count
        if self.board_type == BOARD_TYPE.UI_BOARD_1U:
            enc = self._enc_count // 4

        return enc, EV(self.rm.ui_event_flags[:])

    def set_led(self, leda=None, ledb=None):
        """set the RGB-LED color to the 3 LSBs. Value is from 0 - 7.
        Legacy UI_BOARD only supports the 2 LSBs of ledb"""

        # Only supported on ui_board_1u
        if leda is not None and self.board_type != BOARD_TYPE.UI_BOARD:
            # LEDs are active high for the legacy ui_board and active low for ui_board_1u
            leda = ~leda
            self.mcp_output_state &= ~(7 << 8)
            self.mcp_output_state |= (leda & 7) << 8

        # 2 bits on ui_board, 3 bits on ui_board_1u
        if ledb is not None:
            if self.board_type != BOARD_TYPE.UI_BOARD:
                ledb = ~ledb
            self.mcp_output_state &= ~(7 << 4)
            self.mcp_output_state |= (ledb & 7) << 4

        self.rm.ui_outputs[:] = self.mcp_output_state
