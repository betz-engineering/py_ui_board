import time

import pygame

from py_ui_board.sim import EV, UiBoard


def key(k, down):
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN if down else pygame.KEYUP, key=k, mod=0))


def test_short_long_and_ticks():
    ui = UiBoard()
    key(pygame.K_DOWN, True)
    f = ui.get_event_flags()
    assert f & EV.ENC_P and f & EV.ENC
    assert ui.get_event_flags() == EV.ENC  # sticky bits cleared
    key(pygame.K_DOWN, False)
    assert ui.get_event_flags() == EV.ENC_S
    key(pygame.K_BACKSPACE, True)
    ui.get_event_flags()
    time.sleep(0.55)
    f = ui.get_event_flags()
    assert f & EV.BACK_L and f & EV.BACK  # long fires while held
    key(pygame.K_BACKSPACE, False)
    assert ui.get_event_flags() == 0  # no _S after _L
    for _ in range(3):
        key(pygame.K_RIGHT, True)
    key(pygame.K_LEFT, True)
    assert [ui.get_event_flags() for _ in range(3)] == [EV.ROT_CW, EV.ROT_CW, 0]
    assert ui.get_encoder_ticks() == 2 and ui.get_encoder_ticks(delta=True) == 2
    assert ui.get_encoder_ticks(delta=True) == 0
    ui.send_fb_image(bytes([200]) * (256 * 64))
    ui.set_led(5, 3)


def test_legacy():
    ui = UiBoard(is_legacy=True)
    key(pygame.K_BACKSPACE, True)
    key(pygame.K_BACKSPACE, False)
    assert ui.get_event_flags() == 0
    ui.set_led(ledb=7)
    assert ui._ledb == 3
