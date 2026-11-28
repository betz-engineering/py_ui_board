"""Driver for the ui_to_usb Rev: - based on FT232H

Supports the legacy ui_board (MCP23S08) and the ui_board_1u (MCP23S17).
The MCP23 handling follows the ui_to_usb (Rev: 1) firmware.

!!! OBSOLETE !!!
Note that the FT232H has major problems polling the encoder fast enough, especially
while the framebuffer is written and with the higher resolution encoder of ui_board_1u.
Try to use Rev: 1 of the hardware if possible.
"""

import threading
import time
from enum import IntEnum, IntFlag

from pyftdi.spi import SpiController, SpiGpioPort, SpiPort

from .ui_board_base import BOARD_TYPE, EV, UiBoardBase

# FT232H GPIO pins (ADBUS). 0x80 is the reset, 0x20 is CS_IO, 0x10 is D/C of the OLED
GPIO_DIR = 0xB0
GPIO_RESET = 0x30  # reset active (low)
GPIO_IDLE = 0xB0  # out of reset, CS_IO high, D/C = data
GPIO_CMD = 0xA0  # D/C = command
GPIO_CS_IO = 0x90  # CS_IO low: MCP23 selected


class B_IO(IntFlag):
    # MCP23 pinout, PORTA (the only port of the MCP23S08)
    OLED_RES_N = 1 << 0  # only on ui_board, not connected on ui_board_1u
    ENC_A = 1 << 1
    ENC_B = 1 << 2
    ENC_SW = 1 << 3
    LEDB_R = 1 << 4  # ui_board: only R and G
    LEDB_G = 1 << 5
    LEDB_B = 1 << 6
    BACK_SW = 1 << 7  # only on ui_board_1u
    # PORTB, only on ui_board_1u
    LEDA_R = 1 << 0
    LEDA_G = 1 << 1
    LEDA_B = 1 << 2


class R_MCP(IntEnum):
    # Registers of the MCP23S08. We enable the BANK bit on the MCP23S17 and always use
    # 8 bit SPI transactions, so these are valid for both. Add PORTB for the upper bank.
    IODIR = 0
    IPOL = 1
    GPINTEN = 2
    DEFVAL = 3
    INTCON = 4
    IOCON = 5
    GPPU = 6
    INTF = 7
    INTCAP = 8
    GPIO = 9
    OLAT = 10
    # IOCON of the MCP23S17 when the BANK bit is 0 (like after RESET)
    IOCON_INTERLEAVED = 0x0B


PORTB = 0x10  # register offset of PORTB on the MCP23S17 (BANK = 1)


class B_IOCON(IntFlag):
    # Bit definition of the MCP23 IOCON register
    BANK = 1 << 7  # Separate register addresses into 2 banks
    MIRROR = 1 << 6  # OR the 2 interrupts from bank A and B together
    SEQOP = 1 << 5  # Disable sequential operation (no auto increment)
    DISSLW = 1 << 4  # Slew rate limit disabled on SDA
    HAEN = 1 << 3  # Enable hardware address strapping pins
    ODR = 1 << 2  # Open drain interrupt pin
    INTPOL = 1 << 1  # active high interrupt pin


class _Button:
    """push / short / long detection for one button, same behaviour as the FPGA:
    _P on push, _L as soon as the long push timeout expires (while held),
    _S on release if no _L was sent."""

    T_LONG = 0.5  # Min. duration of a long button push [s]

    def __init__(self, ev_inst, ev_p, ev_s, ev_l):
        self.ev_inst, self.ev_p, self.ev_s, self.ev_l = ev_inst, ev_p, ev_s, ev_l
        self.pressed = False
        self.t_push = 0.0
        self.long_sent = False

    def update(self, pressed, ts):
        """returns the EV flags caused by the new button state"""
        flags = 0
        if pressed and not self.pressed:
            self.t_push = ts
            self.long_sent = False
            flags |= self.ev_p
        if self.pressed and not self.long_sent and ts - self.t_push >= self.T_LONG:
            self.long_sent = True
            flags |= self.ev_l
        if self.pressed and not pressed and not self.long_sent:
            flags |= self.ev_s
        self.pressed = pressed
        return flags


class Mcp23:
    """MCP23S17 IO expander: LEDs, buttons and the rotary encoder.
    The inputs are polled from a background thread."""

    OPCODE_W = 0x40
    OPCODE_R = 0x41

    # 4 bit lookup table for Gray-code transitions
    GRAY_TABLE = (0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0)

    def __init__(self, p: SpiPort, gpio: SpiGpioPort, lock: threading.Lock, board_type: BOARD_TYPE):
        self.p = p
        self.gpio = gpio
        self.lock = lock  # shared with the OLED, they are on the same SPI bus
        self.board_type = board_type
        self._is_1u = board_type != BOARD_TYPE.UI_BOARD  # MCP23S17, active low LEDs, back button

        # Use _banked_ register access on the MCP23S17, for compatibility with the MCP23S08.
        # IOCON is at 0x0B while BANK = 0 (after reset) and at 0x05 once BANK = 1 (or on the MCP23S08)
        iocon = int(B_IOCON.INTPOL | B_IOCON.DISSLW | B_IOCON.SEQOP | B_IOCON.BANK)
        self.mcp_write(R_MCP.IOCON_INTERLEAVED, iocon)
        self.mcp_write(R_MCP.IOCON_INTERLEAVED, iocon)
        self.mcp_write(R_MCP.IOCON, iocon)

        # GPIO direction, clear a bit to configure the corresponding GPIO as output.
        # With OLAT = 0 this asserts the OLED reset on ui_board
        self.mcp_write(R_MCP.OLAT, 0)
        self.mcp_write(R_MCP.IODIR, ~(B_IO.OLED_RES_N | B_IO.LEDB_R | B_IO.LEDB_G | B_IO.LEDB_B) & 0xFF)
        if self._is_1u:
            self.mcp_write(R_MCP.IODIR + PORTB, ~(B_IO.LEDA_R | B_IO.LEDA_G | B_IO.LEDA_B) & 0xFF)

        # LEDs off, release the OLED reset (ui_board)
        self.olat_a = int(B_IO.OLED_RES_N)
        self.olat_b = 0
        self.set_led(0, 0)

        # Internal state for decoding encoder / buttons, initialized from the current pin state
        # so the first poll() does not see any edges
        self.io_state = self.mcp_read8(R_MCP.GPIO)
        self.enc = self._enc_bits(self.io_state)
        self.enc_sum = 0  # electrical steps, 4 / detent on ui_board_1u, 1 / detent on ui_board
        self.flags = 0  # EV flags accumulated since the last read_inputs()
        self._btn_enc = _Button(EV.ENC, EV.ENC_P, EV.ENC_S, EV.ENC_L)
        self._btn_back = _Button(EV.BACK, EV.BACK_P, EV.BACK_S, EV.BACK_L)
        self._t_is_running = False

    def mcp_write(self, addr: int, val: int):
        with self.lock:
            self.gpio.write(GPIO_CS_IO)
            self.p.write(bytes([Mcp23.OPCODE_W, addr, val & 0xFF]), start=False, stop=False)
            self.gpio.write(GPIO_IDLE)

    def mcp_read8(self, addr: int) -> int:
        with self.lock:
            self.gpio.write(GPIO_CS_IO)
            dat = self.p.exchange(bytes([Mcp23.OPCODE_R, addr]), readlen=1, start=False, stop=False)
            self.gpio.write(GPIO_IDLE)
        return dat[0]

    def set_led(self, leda=None, ledb=None):
        """Set the state of the LEDs from 0 - 7. The bits correspond to [R, G, B]
        Legacy ui_board only has ledb with R and G."""
        # LEDs are active high for the legacy ui_board and active low for ui_board_1u
        if leda is not None and self._is_1u:
            # LEDA is connected to the lower 3 bits of PORTB
            self.olat_b = ~leda & 7
            self.mcp_write(R_MCP.OLAT + PORTB, self.olat_b)

        if ledb is not None:
            # LEDB is connected to bit 4, 5, 6 of PORTA
            ledb = ~ledb & 7 if self._is_1u else ledb & 3
            self.olat_a = (self.olat_a & ~0x70) | (ledb << 4)
            self.mcp_write(R_MCP.OLAT, self.olat_a)

    @staticmethod
    def _enc_bits(io_state):
        """current encoder state as {B, A}"""
        return (io_state >> 1) & 3

    def poll(self):
        """Decodes buttons and encoder. Run this in a tight loop > 100 Hz"""
        io_state = self.mcp_read8(R_MCP.GPIO)  # PORTA only
        ts = time.monotonic()

        with self.lock:
            # Buttons are active low. Also called when nothing changed, for the long push timeout
            self.flags |= self._btn_enc.update(not io_state & B_IO.ENC_SW, ts)
            if self._is_1u:
                self.flags |= self._btn_back.update(not io_state & B_IO.BACK_SW, ts)

            # Decode current and previous encoder state with a 4 bit lookup table, accumulate steps
            enc = self._enc_bits(io_state)
            self.enc_sum -= Mcp23.GRAY_TABLE[(self.enc << 2) | enc]
            if self._is_1u and enc == 3:
                # Force the LSBs of enc_sum to zero in the detent position
                # This keeps the mechanical detents aligned with enc_sum // 4
                self.enc_sum &= ~3
            self.enc = enc
            self.io_state = io_state

    def read_inputs(self):
        """returns enc_count, event_flags (see UiBoardBase)"""
        with self.lock:
            flags = self.flags
            self.flags = 0
            if self._btn_enc.pressed:
                flags |= EV.ENC
            if self._btn_back.pressed:
                flags |= EV.BACK
            # Electrical steps / detent is 4 times higher for ui_board_1u
            enc = self.enc_sum // 4 if self._is_1u else self.enc_sum
            return enc, EV(flags)

    def start_poll_thread(self, t_delay=5e-3):
        if self._t_is_running:
            raise RuntimeError("thread already running")
        self._t_is_running = True

        def loop():
            while self._t_is_running:
                self.poll()
                time.sleep(t_delay)

        self._t = threading.Thread(target=loop, daemon=True, name="ui_board_ftdi poll")
        self._t.start()

    def stop_poll_thread(self):
        if not self._t_is_running:
            return
        self._t_is_running = False
        self._t.join()


class Ssd1322:
    # Initialization for NHD-2.8-25664UCB2 OLED display
    # negative = command, positive = data
    # fmt: off
    INIT_VALS = [
        -0xFD, 0x12,     # Unlock OLED driver IC
        -0xAE,           # Display OFF (blank)
        -0x15, 0x1C, 0x5B,  # Set column address to 1C, 5B
        -0x75, 0x00, 0x3F,  # Set row address to 00, 3F
        -0xB3, 0x91,     # set clock to 80 fps
        -0xCA, 0x3F,     # Multiplex ratio, 1/64, 64 COMS enabled
        -0xA2, 0x00,     # Set offset, the display map starting line is COM0
        -0xA1, 0x00,     # Set start line position
        -0xA0, 0x14, 0x11,   # Set remap, horiz address increment, disable colum address remap,
                         #  enable nibble remap, scan from com[N-1] to COM0, disable COM split odd even
        -0xB5, 0x00,     # Disable GPIO inputs
        -0xAB, 0x01,     # Select external VDD
        # Display enhancement A, 0xA0: external VSL, 0xA2: internal VSL, 0xB5: normal, 0xFD: enhanced low GS
        -0xB4, 0xA0, 0xB5,
        -0xC1, 0x7F,     # Contrast current, 256 steps, default is 0x7F
        -0xC7, 0x0B,     # Master contrast current (brightness), 16 steps, default is 0x0F
        -0xB9,           # load linear gamma table
        -0xB1, 0xF4,     # Reset period / first pre-charge period Length
        -0xD1, 0xa2, 0x20,  # Display enhancement B
        -0xBB, 0x17,     # Pre-charge voltage
        -0xB6, 0x08,     # Second pre-charge period = 8 clks
        -0xBE, 0x04,     # VCOMH: Set Common Pins Deselect Voltage Level as 0.8 * VCC
        -0xA6,           # Normal display
        -0xA9,           # Disable partial display mode
        -0xAF            # Display ON
    ]
    # fmt: on

    def __init__(self, spi_p: SpiPort, gpio: SpiGpioPort, lock: threading.Lock):
        self._spi_p = spi_p
        self._gpio = gpio
        self.lock = lock  # shared with the MCP23, they are on the same SPI bus
        self.last_cmd = None
        self.send_init()
        self.set_gamma()

    def _D_C(self, v=0):
        self._gpio.write(GPIO_IDLE if v else GPIO_CMD)

    def send_cmd(self, cmds=(), datas=()):
        with self.lock:
            self._D_C(0)
            self._spi_p.write(bytes(cmds), stop=False)  # write commands
            self._D_C(1)
            self._spi_p.write(bytes(datas), start=False)  # write datas
            self.last_cmd = cmds[-1]

    def send_init(self):
        last = len(Ssd1322.INIT_VALS) - 1
        with self.lock:
            for i, v in enumerate(Ssd1322.INIT_VALS):
                self._D_C(v >= 0)
                self._spi_p.write(bytes([abs(v)]), start=(i == 0), stop=(i == last))

    def set_inverted(self, v=False):
        """Invert the display shades.
        Useful to toggle this every now and then avoid burn-in."""
        self.send_cmd([0xA7] if v else [0xA6])

    def set_brightness(self, val=16):
        """Set overall brightness of OLED from 0 - 16
        0 means the OLED will power down"""
        val = min(max(val, 0), 16)
        if val == 0:
            self.send_cmd([0xAE])  # display off
        else:
            # display on, set brightness (0 - 15)
            self.send_cmd([0xAF, 0xC7], [val - 1])

    def set_gamma(self, max_value=180, vals=None):
        # Load custom gamma table
        if vals is None:
            vals = [round(i * i / 196 * max_value) for i in range(15)]
        self.send_cmd([0xB8], vals)
        self.send_cmd([0x00])

    def send_fb(self, buf: bytes):
        """send a packed (4 bit / pixel) framebuffer to the display"""
        # Only send the command if we really have to.
        if self.last_cmd != 0x5C:
            self.send_cmd([0x5C])
        with self.lock:
            self._spi_p.write(buf)


class UiBoard(UiBoardBase):
    def __init__(self, url="ftdi://ftdi:232h/1", board_type=BOARD_TYPE.UI_BOARD_1U, freq=10e6):
        """url: pyftdi URL of the FT232H
        board_type: Which version of the ui_board is connected"""
        # Somewhat annoyingly, pyftdi expects that all CS signals are
        # next to each other. Unfortunately that's not how I designed the PCB
        # so we have to manually control the CS_IO pin through the GPIO class
        spi = SpiController()
        spi.configure(url, cs_count=1)
        self._spi_p = spi.get_port(cs=0, freq=freq, mode=0)

        # Get GPIO port to manage extra pins
        self._gpio = spi.get_gpio()
        self._gpio.set_direction(GPIO_DIR, GPIO_DIR)

        # SPI bus and the shared GPIO port are used by the poll thread and the caller
        self._lock = threading.RLock()
        self.mcp = None
        self.reset(board_type)

    def reset(self, board_type: BOARD_TYPE | None = None):
        """reset the ui_board hardware, clear the screen
        board_type: Which version of the ui_board is connected"""
        if board_type is not None:
            self.board_type = board_type

        if self.mcp is not None:
            self.mcp.stop_poll_thread()

        with self._lock:
            # Reset the chips
            self._gpio.write(GPIO_RESET)
            time.sleep(10e-3)
            # Release the reset
            self._gpio.write(GPIO_IDLE)
            time.sleep(10e-3)

        # The MCP23 comes first: on ui_board it pulses the OLED reset
        self.mcp = Mcp23(self._spi_p, self._gpio, self._lock, self.board_type)
        time.sleep(10e-3)
        self.ssd1322 = Ssd1322(self._spi_p, self._gpio, self._lock)
        self.ssd1322.send_fb(bytes(256 * 64 // 2))
        self.mcp.start_poll_thread()

    def send_fb_image(self, img: bytes):
        self.ssd1322.send_fb(self._pack_fb_bytes(img))

    def read_inputs(self):
        return self.mcp.read_inputs()

    def set_led(self, leda=None, ledb=None):
        self.mcp.set_led(leda, ledb)

    def set_inverted(self, v=False):
        """invert the display (prevents burn-in if done periodically)"""
        self.ssd1322.set_inverted(v)

    def set_brightness(self, val=16):
        """set OLED brightness (0 = off, 1 - 16 = on)"""
        self.ssd1322.set_brightness(val)
