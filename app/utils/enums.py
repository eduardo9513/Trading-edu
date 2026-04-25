from enum import Enum

class Decision(str, Enum):
    ENTER_NOW = "enter_now"
    WAIT_CONFIRMATION = "wait_confirmation"
    NO_TRADE = "no_trade"
