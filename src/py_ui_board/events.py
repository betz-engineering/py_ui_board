"""Event flags returned by get_event_flags() of the ui_board driver / simulator"""

from enum import IntFlag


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
    # Encoder ticks. Alternative to get_encoder_ticks()
    ROT_CCW = 1 << 16
    ROT_CW = 1 << 17
