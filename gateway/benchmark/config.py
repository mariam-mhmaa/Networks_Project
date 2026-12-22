"""Validated run settings and the official benchmark matrix."""

from dataclasses import dataclass
from enum import Enum
from itertools import product
import math

from .atr import PAYLOAD_SIZES


class Profile(str, Enum):
    USB_SERIAL = "usb-serial"
    TCP = "tcp"
    UDP = "udp"
    MQTT_QOS_0 = "mqtt-qos-0"
    MQTT_QOS_1 = "mqtt-qos-1"
    MODBUS_TCP = "modbus-tcp"


class Condition(str, Enum):
    NORMAL = "normal"
    CONTROLLED_FAULT = "controlled-fault"


@dataclass(frozen=True)
class RunConfig:
    test_id: int
    payload_size: int
    rate: int
    repetition: int
    profile: Profile
    condition: Condition = Condition.NORMAL
    message_count: int = 500
    response_deadline_s: float = 0.25
    post_send_window_s: float = 0.25
    max_outstanding: int = 32
    software: bool = False
    pilot: bool = False

    def __post_init__(self) -> None:
        for name, low, high in (
            ("test_id", 1, 65535), ("repetition", 1, 3),
            ("message_count", 1, 500), ("max_outstanding", 1, 500),
        ):
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{name} must be an integer in {low}..{high}")
        if type(self.payload_size) is not int or self.payload_size not in PAYLOAD_SIZES:
            raise ValueError("payload_size must be 16, 64 or 128")
        if type(self.rate) is not int or self.rate not in (10, 50):
            raise ValueError("rate must be 10 or 50")
        if not isinstance(self.profile, Profile) or not isinstance(self.condition, Condition):
            raise ValueError("profile and condition must be benchmark enum values")
        if type(self.software) is not bool or type(self.pilot) is not bool or (self.software and self.pilot):
            raise ValueError("software and physical pilot labels are mutually exclusive")
        if self.message_count != 500 and not (self.software or self.pilot):
            raise ValueError("short runs require the software or physical pilot label")
        for name in ("response_deadline_s", "post_send_window_s"):
            seconds = getattr(self, name)
            if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0:
                raise ValueError(f"{name} must be finite and nonnegative")
        if self.response_deadline_s == 0:
            raise ValueError("response_deadline_s must be positive")


def test_matrix() -> tuple[RunConfig, ...]:
    """Enumerate the 216 conditions with one distinct test ID per run."""
    conditions = product(Profile, PAYLOAD_SIZES, (10, 50), range(1, 4), Condition)
    return tuple(
        RunConfig(test_id, size, rate, repetition, profile, condition)
        for test_id, (profile, size, rate, repetition, condition) in enumerate(conditions, 1)
    )
