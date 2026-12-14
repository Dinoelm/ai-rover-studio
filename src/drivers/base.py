"""Abstract base class shared by all AI-Rover hardware drivers."""

from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from typing import Any, Dict, Optional


def clamp_power(value: int, limit: int = 100) -> int:
    return max(-limit, min(limit, int(round(value))))


def to_signed_byte(power: int) -> int:
    p = max(-100, min(100, int(round(power))))
    return p & 0xFF


class RoverHardwareDriver(ABC):
    """Common interface for every supported robotics kit (LEGO, Chinese BLE, Arduino, Wi-Fi)."""

    driver_id: str = "base"
    display_name: str = "Generic Robot"

    def __init__(self, cfg: Dict[str, Any]) -> None:
        self.cfg = cfg
        self.mode: str = str(cfg.get("mode", "tank"))
        if self.mode not in ("tank", "single_diff"):
            self.mode = "tank"

        self.invert_left: bool = bool(cfg.get("invert_left", False))
        self.invert_right: bool = bool(cfg.get("invert_right", True))
        self.swap_ports: bool = bool(cfg.get("swap_ports", False))
        self.max_power: int = max(10, min(100, int(cfg.get("max_power", 100))))
        self.min_power: int = max(0, min(50, int(cfg.get("min_power", 22))))

        self.left_power: int = 0
        self.right_power: int = 0
        self.led_color: str = "blue"
        self.battery_level: Optional[int] = None
        self.device_label: str = self.display_name
        self.sensors: Dict[str, Any] = {
            "distance": None,     # 0..10 (WeDo Motion/Distance or Powered Up Color+Distance)
            "tilt_x": 0,          # -45..+45 degrees
            "tilt_y": 0,          # -45..+45 degrees
            "tilt_dir": "flat",   # flat | forward | backward | left | right
            "color": "",          # hardware color sensor name if attached
            "button": False,      # physical hub button state
            "ports": {},          # e.g. {"1": "motor", "2": "distance"}
        }
        self._last_write_ts: float = 0.0

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        """True when actively linked to the physical robot (or always True for Simulator)."""

    @abstractmethod
    async def start(self) -> None:
        """Start background discovery / connection maintenance."""

    @abstractmethod
    async def shutdown(self) -> None:
        """Stop motors safely and release hardware resources."""

    @abstractmethod
    async def _send_motor_values(self, left_hw: int, right_hw: int, force: bool = False) -> None:
        """Send shaped motor power values (-max_power..+max_power) to the physical hardware."""

    @abstractmethod
    async def _send_led_color(self, color: str) -> None:
        """Send normalized LED color name (blue, green, yellow, red, white, off) to hardware."""

    def shape_power(self, value: int, invert: bool) -> int:
        p = clamp_power(value, self.max_power)
        if p != 0 and self.min_power > 0 and abs(p) < self.min_power:
            p = self.min_power if p > 0 else -self.min_power
        if invert:
            p = -p
        return p

    async def set_motors(self, left: int, right: int, force: bool = False) -> None:
        """Set logical motor powers (-100..100), handling tank vs single_diff chassis mapping."""
        left = clamp_power(left, 100)
        right = clamp_power(right, 100)

        now = time.monotonic()
        last_l, last_r = getattr(self, "_last_motor_cmd", (0, 0))
        big_jump = abs(left - last_l) >= 10 or abs(right - last_r) >= 10
        if not force and not big_jump and (now - self._last_write_ts) < 0.035 and (left != 0 or right != 0):
            return
        self._last_motor_cmd = (left, right)

        if self.mode == "single_diff":
            if left == 0 and right == 0:
                single = 0
            elif left > 0 and right > 0 and abs(left - right) <= 15:
                single = int(round((left + right) / 2.0))
            else:
                single = -max(abs(left), abs(right))
            self.left_power = single
            self.right_power = 0
            hw_l = self.shape_power(single, self.invert_left)
            await self._send_motor_values(hw_l, 0, force=force)
        else:
            self.left_power = left
            self.right_power = right
            hw_l = self.shape_power(left, self.invert_left)
            hw_r = self.shape_power(right, self.invert_right)
            if self.swap_ports:
                hw_l, hw_r = hw_r, hw_l
            await self._send_motor_values(hw_l, hw_r, force=force)

        self._last_write_ts = now

    async def set_port_motor(self, port: str, power: int) -> None:
        """Control a single physical motor port ('A'/'1' or 'B'/'2') independently."""
        p_norm = str(port or "A").strip().upper()
        is_b = p_norm in ("B", "2", "RIGHT")
        val = clamp_power(power, 100)
        if is_b:
            self.right_power = val
            if self.mode == "single_diff":
                return
            hw_l = self.shape_power(self.left_power, self.invert_left)
            hw_r = self.shape_power(val, self.invert_right)
        else:
            self.left_power = val
            hw_l = self.shape_power(val, self.invert_left)
            hw_r = self.shape_power(self.right_power, self.invert_right)
        if self.swap_ports:
            hw_l, hw_r = hw_r, hw_l
        await self._send_motor_values(hw_l, hw_r, force=True)

    async def drive_direction(self, direction: str, speed: int = 60) -> None:
        d = (direction or "").strip().lower()
        spd = max(0, min(100, abs(int(round(speed)))))

        if self.mode == "single_diff":
            if d == "forward":
                await self.set_motors(spd, spd)
            elif d in ("backward", "left", "right"):
                await self.set_motors(-spd, -spd)
            else:
                await self.smooth_stop()
            return

        if d == "forward":
            await self.set_motors(spd, spd)
        elif d == "backward":
            await self.set_motors(-spd, -spd)
        elif d == "left":
            await self.set_motors(-spd, spd)
        elif d == "right":
            await self.set_motors(spd, -spd)
        else:
            await self.smooth_stop()

    async def smooth_stop(self, steps: int = 3, duration: float = 0.15) -> None:
        start_l, start_r = self.left_power, self.right_power
        if start_l == 0 and start_r == 0:
            await self.set_motors(0, 0, force=True)
            return
        steps = max(1, int(steps))
        delay = duration / steps
        for i in range(steps - 1, 0, -1):
            factor = i / float(steps)
            await self.set_motors(int(start_l * factor), int(start_r * factor), force=True)
            await asyncio.sleep(delay)
        await self.set_motors(0, 0, force=True)

    async def emergency_stop(self) -> None:
        await self.set_motors(0, 0, force=True)

    async def set_led(self, color: str) -> None:
        norm = (color or "blue").strip().lower()
        if norm not in ("green", "red", "blue", "yellow", "white", "purple", "pink", "cyan", "orange", "off"):
            norm = "blue"
        self.led_color = norm
        await self._send_led_color(norm)

    async def play_buzzer(self, freq_hz: int = 440, duration_ms: int = 300) -> None:
        """Sound the hub's built-in piezo buzzer if supported (e.g. LEGO WeDo 2.0 SmartHub)."""
        pass

    def get_sensors(self) -> Dict[str, Any]:
        """Return a snapshot of hardware sensor readings (distance, tilt, color, button, ports)."""
        return {
            "distance": self.sensors.get("distance"),
            "tilt_x": int(self.sensors.get("tilt_x", 0)),
            "tilt_y": int(self.sensors.get("tilt_y", 0)),
            "tilt_dir": str(self.sensors.get("tilt_dir", "flat")),
            "color": str(self.sensors.get("color", "")),
            "button": bool(self.sensors.get("button", False)),
            "ports": dict(self.sensors.get("ports") or {}),
        }
