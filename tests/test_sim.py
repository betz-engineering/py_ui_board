import time

import pygame

from py_ui_board.drivers.sim import BOARD_TYPE, EV, UiBoard


def key(k, down):
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN if down else pygame.KEYUP, key=k, mod=0))


def flags(ui):
    return ui.read_inputs()[1]


def test_short_long_and_ticks():
    ui = UiBoard()
    key(pygame.K_DOWN, True)
    f = flags(ui)
    assert f & EV.ENC_P and f & EV.ENC
    assert flags(ui) == EV.ENC  # sticky bits cleared
    key(pygame.K_DOWN, False)
    assert flags(ui) == EV.ENC_S
    key(pygame.K_BACKSPACE, True)
    flags(ui)
    time.sleep(0.55)
    f = flags(ui)
    assert f & EV.BACK_L and f & EV.BACK  # long fires while held
    key(pygame.K_BACKSPACE, False)
    assert flags(ui) == 0  # no _S after _L
    for _ in range(3):
        key(pygame.K_RIGHT, True)
    key(pygame.K_LEFT, True)
    assert ui.read_inputs() == (2, 0)  # absolute count, all ticks in one read
    assert ui.read_inputs() == (2, 0)
    ui.send_fb_image(bytes([200]) * (256 * 64))
    ui.set_led(5, 3)


def test_legacy():
    ui = UiBoard(board_type=BOARD_TYPE.UI_BOARD)
    key(pygame.K_BACKSPACE, True)
    key(pygame.K_BACKSPACE, False)
    assert flags(ui) == 0
    ui.set_led(ledb=7)
    assert ui._ledb == 3
