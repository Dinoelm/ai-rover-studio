"""Native Raspberry Pi GPIO driver (for running AI-Rover Studio directly on a Raspberry Pi 3/4/5/Zero 2W).

Uses standard `gpiozero` (pre-installed on Raspberry Pi OS) to drive L298N / TB6612 / MX1508
H-bridge motor boards and an optional RGB LED directly from BCM GPIO pins.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from .base import RoverHardwareDriver

logger = logging.getLogger("rover.drivers.rpi_gpio")

RGB_MAP = {
    "green": (0.0, 1.0, 0.0),
    "red": (1.0, 0.0, 0.0),
    "blue": (0.0, 0.4, 1.0),
    "yellow": (1.0, 0.85, 0.0),
    "white": (1.0, 1.0, 1.0),
    "off": (0.0, 0.0, 0.0),
}


class RaspberryPiGPIODriver(RoverHardwareDriver):
    """Direct local GPIO motor + RGB LED driver for Raspberry Pi."""

    driver_id = "rpi_gpio"
    display_name = "Raspberry Pi GPIO (Local)"

    def __init__(self, cfg: Dict[str, Any]) -> None:
        super().__init__(cfg)
        pi_cfg = cfg.get("rpi_gpio", {})
        self.left_fwd = int(pi_cfg.get("left_fwd", 17))
        self.left_rev = int(pi_cfg.get("left_rev", 27))
        self.left_ena = pi_cfg.get("left_ena", 12)  # optional PWM enable pin (None for 2-pin MX1508)
        self.right_fwd = int(pi_cfg.get("right_fwd", 22))
        self.right_rev = int(pi_cfg.get("right_rev", 23))
        self.right_ena = pi_cfg.get("right_ena", 13)
        self.led_pins = pi_cfg.get("led_pins", None)  # optional [R, G, B] BCM pins

        self._motor_l: Any = None
        self._motor_r: Any = None
        self._rgb_led: Any = None
        self._ready = False
        self.device_label = "Raspberry Pi GPIO"

    @property
    def is_connected(self) -> bool:
        return self._ready

    async def start(self) -> None:
        try:
            from gpiozero import Motor, RGBLED  # type: ignore

            l_kwargs: Dict[str, Any] = {"forward": self.left_fwd, "backward": self.left_rev}
            if self.left_ena is not None:
                l_kwargs["enable"] = int(self.left_ena)
            self._motor_l = Motor(**l_kwargs)

            r_kwargs: Dict[str, Any] = {"forward": self.right_fwd, "backward": self.right_rev}
            if self.right_ena is not None:
                r_kwargs["enable"] = int(self.right_ena)
            self._motor_r = Motor(**r_kwargs)

            if isinstance(self.led_pins, (list, tuple)) and len(self.led_pins) == 3:
                self._rgb_led = RGBLED(int(self.led_pins[0]), int(self.led_pins[1]), int(self.led_pins[2]))

            self._ready = True
            self.device_label = f"RPi GPIO (L:{self.left_fwd}/{self.left_rev} R:{self.right_fwd}/{self.right_rev})"
            logger.info("Raspberry Pi GPIO driver initialized (%s)", self.device_label)
        except Exception as exc:
            self._ready = False
            self.device_label = "RPi GPIO (Not on Pi)"
            logger.warning(
                "Raspberry Pi GPIO unavailable on this machine (%s). "
                "For a remote Raspberry Pi rover over Wi-Fi, use driver 'wifi_http' + firmware/raspberry_pi_rover/pi_rover_server.py.",
                exc,
            )

    async def shutdown(self) -> None:
        await self.emergency_stop()
        for dev in (self._motor_l, self._motor_r, self._rgb_led):
            if dev is not None:
                try:
                    dev.close()
                except Exception:
                    pass
        self._motor_l = self._motor_r = self._rgb_led = None
        self._ready = False

    @staticmethod
    def _drive_motor(motor: Any, power: int) -> None:
        if motor is None:
            return
        spd = max(0.0, min(1.0, abs(power) / 100.0))
        if power > 0:
            motor.forward(spd)
        elif power < 0:
            motor.backward(spd)
        else:
            motor.stop()

    async def _send_motor_values(self, left_hw: int, right_hw: int, force: bool = False) -> None:
        if not self._ready:
            return
        self._drive_motor(self._motor_l, left_hw)
        if self.mode == "tank":
            self._drive_motor(self._motor_r, right_hw)

    async def _send_led_color(self, color: str) -> None:
        if self._rgb_led is None:
            return
        try:
            self._rgb_led.color = RGB_MAP.get(color, (0.0, 0.4, 1.0))
        except Exception:
            pass
