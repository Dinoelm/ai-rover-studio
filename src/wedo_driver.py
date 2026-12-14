"""Asynchronous BLE driver for LEGO WeDo 2.0 SmartHub powered by bleak.

Features:
  - Auto-discovery by advertised WeDo 2.0 BLE Service UUID (no Ubuntu OS pairing needed)
  - Supports two chassis modes:
      * "tank"        — 2 motors (Port A = left, Port B = right)
      * "single_diff" — 1 motor on Port A (forward = straight, reverse = turn via differential/ratchet)
  - Hub RGB LED control (blue, green, yellow, red, white, off)
  - Smooth braking and instant emergency stop
  - BLE command deduplication & rate limiting (prevents GATT queue flooding from Scratch loops)
  - Automatic reconnection on Bluetooth disconnect
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

from bleak import BleakClient, BleakScanner

logger = logging.getLogger("rover.wedo")

# Official LEGO WeDo 2.0 SmartHub (LPF2) GATT UUIDs
WEDO_ADV_SERVICE_UUID = "00001523-1212-efde-1523-785feabcd123"
WEDO_INPUT_CMD_UUID = "00001563-1212-efde-1523-785feabcd123"
WEDO_OUTPUT_CMD_UUID = "00001565-1212-efde-1523-785feabcd123"
BATTERY_LEVEL_UUID = "00002a19-0000-1000-8000-00805f9b34fb"

# Built-in SmartHub RGB LED connect ID
HUB_LED_PORT = 0x06

# Discrete LED palette indices (Mode 0)
LED_COLOR_INDEX = {
    "off": 0,
    "pink": 1,
    "purple": 2,
    "blue": 3,
    "cyan": 4,
    "teal": 5,
    "green": 6,
    "yellow": 7,
    "orange": 8,
    "red": 9,
    "white": 10,
}


def _to_signed_byte(power: int) -> int:
    """Convert -100..100 motor power to a WeDo 2.0 signed int8 protocol byte."""
    p = max(-100, min(100, int(power)))
    return p & 0xFF


class WeDoDriver:
    """Manages BLE connection, motor commands, and LED state for a LEGO WeDo 2.0 SmartHub."""

    def __init__(
        self,
        enabled: bool = True,
        mode: str = "tank",
        port_left: int = 1,
        port_right: int = 2,
        invert_left: bool = False,
        invert_right: bool = True,
        max_power: int = 85,
        min_power: int = 22,
        ble_address: str = "",
        scan_timeout: float = 5.0,
        reconnect_delay: float = 2.0,
    ) -> None:
        self.enabled = bool(enabled)
        self.mode = mode if mode in ("tank", "single_diff") else "tank"
        self.port_left = int(port_left)
        self.port_right = int(port_right)
        self.invert_left = bool(invert_left)
        self.invert_right = bool(invert_right)
        self.max_power = max(10, min(100, int(max_power)))
        self.min_power = max(0, min(50, int(min_power)))
        self.ble_address = (ble_address or "").strip()
        self.scan_timeout = float(scan_timeout)
        self.reconnect_delay = float(reconnect_delay)

        self._client: Optional[BleakClient] = None
        self._connected = False
        self._stopping = False
        self._connect_task: Optional[asyncio.Task] = None
        self._io_lock = asyncio.Lock()

        # Live telemetry state and BLE deduplication tracking
        self.left_power: int = 0
        self.right_power: int = 0
        self.led_color: str = "blue"
        self.battery_level: Optional[int] = None

        self._last_sent_a: Optional[int] = None
        self._last_sent_b: Optional[int] = None
        self._last_sent_led: Optional[str] = None
        self._last_motor_write_ts: float = 0.0

    @property
    def is_connected(self) -> bool:
        return self._connected and self._client is not None and self._client.is_connected

    async def start(self) -> None:
        """Start the background BLE discovery and auto-reconnect loop."""
        self._stopping = False
        if not self.enabled:
            logger.info("WeDo BLE disabled (simulation mode --no-wedo)")
            return
        if self._connect_task is None or self._connect_task.done():
            self._connect_task = asyncio.create_task(self._connection_loop(), name="WeDoBLELoop")

    async def shutdown(self) -> None:
        """Stop motors safely and close the BLE connection."""
        self._stopping = True
        try:
            await self.emergency_stop()
        except Exception:
            pass

        if self._connect_task is not None:
            self._connect_task.cancel()
            try:
                await self._connect_task
            except asyncio.CancelledError:
                pass
            self._connect_task = None

        await self._disconnect_client()

    async def _disconnect_client(self) -> None:
        client = self._client
        self._client = None
        self._connected = False
        self._last_sent_a = None
        self._last_sent_b = None
        self._last_sent_led = None
        if client is not None:
            try:
                if client.is_connected:
                    await client.disconnect()
            except Exception as exc:
                logger.debug("Error during BLE disconnect: %s", exc)

    def _on_disconnected(self, _client: BleakClient) -> None:
        logger.warning("Connection to LEGO WeDo 2.0 SmartHub lost. Waiting to reconnect...")
        self._connected = False
        self._last_sent_a = None
        self._last_sent_b = None
        self._last_sent_led = None
        self.led_color = "blue"

    async def _find_hub_address(self) -> Optional[str]:
        if self.ble_address:
            return self.ble_address

        logger.info("Scanning BLE for LEGO WeDo 2.0 SmartHub (press the green button on the hub)...")
        discovered = await BleakScanner.discover(timeout=self.scan_timeout, return_adv=True)
        for address, (device, adv_data) in discovered.items():
            uuids = [u.lower() for u in (adv_data.service_uuids or [])]
            name = (device.name or adv_data.local_name or "").lower()
            if WEDO_ADV_SERVICE_UUID in uuids or "smart hub" in name or "lpf2" in name or "wedo" in name:
                logger.info("Found LEGO WeDo 2.0 SmartHub: %s (%s)", device.name or "WeDo", address)
                return address
        return None

    async def _connection_loop(self) -> None:
        last_bat_check = 0.0

        while not self._stopping:
            if not self.is_connected:
                self.led_color = "blue"
                try:
                    address = await self._find_hub_address()
                    if not address:
                        await asyncio.sleep(self.reconnect_delay)
                        continue

                    client = BleakClient(address, disconnected_callback=self._on_disconnected)
                    await client.connect(timeout=10.0)
                    self._client = client
                    self._connected = True
                    self._last_sent_a = None
                    self._last_sent_b = None
                    self._last_sent_led = None
                    logger.info("Connected to LEGO WeDo 2.0 SmartHub (%s)", address)

                    # Set hub LED to discrete color mode (Mode 0) and turn green
                    await self._init_led_mode()
                    await self.set_led("green")
                    await self._read_battery()
                    last_bat_check = time.monotonic()

                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Failed to connect to WeDo 2.0: %s", exc)
                    await self._disconnect_client()
                    await asyncio.sleep(self.reconnect_delay)
            else:
                # Refresh battery level every 30 seconds
                if time.monotonic() - last_bat_check > 30.0:
                    await self._read_battery()
                    last_bat_check = time.monotonic()
                await asyncio.sleep(0.5)

    async def _init_led_mode(self) -> None:
        if not self.is_connected or self._client is None:
            return
        # Input Format Write: connect_id=0x06 (LED), type=0x17, mode=0x00 (discrete color index)
        cmd = bytes([0x01, 0x02, HUB_LED_PORT, 0x17, 0x00, 0x01, 0x00, 0x00, 0x00, 0x02, 0x01])
        try:
            async with self._io_lock:
                await self._client.write_gatt_char(WEDO_INPUT_CMD_UUID, cmd, response=False)
        except Exception as exc:
            logger.debug("Could not write LED init mode (Mode 0 is typically active by default): %s", exc)

    async def _read_battery(self) -> None:
        if not self.is_connected or self._client is None:
            return
        try:
            async with self._io_lock:
                raw = await self._client.read_gatt_char(BATTERY_LEVEL_UUID)
            if raw and len(raw) >= 1:
                self.battery_level = int(raw[0])
        except Exception:
            pass

    def _shape_power(self, value: int, invert: bool) -> int:
        p = max(-self.max_power, min(self.max_power, int(round(value))))
        if p != 0 and self.min_power > 0 and abs(p) < self.min_power:
            p = self.min_power if p > 0 else -self.min_power
        if invert:
            p = -p
        return p

    async def _write_motor_raw(self, port: int, power: int) -> None:
        if not self.enabled or not self.is_connected or self._client is None:
            return
        payload = bytes([port & 0xFF, 0x01, 0x01, _to_signed_byte(power)])
        try:
            async with self._io_lock:
                await self._client.write_gatt_char(WEDO_OUTPUT_CMD_UUID, payload, response=False)
        except Exception as exc:
            logger.warning("Failed to send motor command (port %d): %s", port, exc)

    async def set_motors(self, left: int, right: int, force: bool = False) -> None:
        """Set motor power according to the configured chassis mode."""
        left = max(-100, min(100, int(round(left))))
        right = max(-100, min(100, int(round(right))))

        now = time.monotonic()
        if self.mode == "single_diff":
            # 1 motor on Port A: positive = forward, negative = turn via differential/ratchet
            if left == 0 and right == 0:
                single_cmd = 0
            elif left > 0 and right > 0 and abs(left - right) <= 15:
                single_cmd = int(round((left + right) / 2.0))
            else:
                # Differential steering or reverse engages reverse rotation
                single_cmd = -max(abs(left), abs(right))

            self.left_power = single_cmd
            self.right_power = 0

            hw_a = self._shape_power(single_cmd, self.invert_left)
            if not force and hw_a == self._last_sent_a and (now - self._last_motor_write_ts) < 0.5:
                return
            if not force and (now - self._last_motor_write_ts) < 0.035 and hw_a != 0:
                return

            await self._write_motor_raw(self.port_left, hw_a)
            self._last_sent_a = hw_a
            self._last_motor_write_ts = now
            return

        # "tank" mode (2 motors: Port A and Port B)
        self.left_power = left
        self.right_power = right

        hw_a = self._shape_power(left, self.invert_left)
        hw_b = self._shape_power(right, self.invert_right)

        changed = (hw_a != self._last_sent_a) or (hw_b != self._last_sent_b)
        if not force and not changed and (now - self._last_motor_write_ts) < 0.5:
            return
        if not force and (now - self._last_motor_write_ts) < 0.035 and (hw_a != 0 or hw_b != 0):
            return

        if force or hw_a != self._last_sent_a:
            await self._write_motor_raw(self.port_left, hw_a)
            self._last_sent_a = hw_a
        if force or hw_b != self._last_sent_b:
            await self._write_motor_raw(self.port_right, hw_b)
            self._last_sent_b = hw_b
        self._last_motor_write_ts = now

    async def drive_direction(self, direction: str, speed: int = 60) -> None:
        """High-level directional drive helper: forward, backward, left, right."""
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
        """Ramp motors down smoothly so the mounted phone does not pitch forward."""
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
        """Cut power to both motors immediately."""
        await self.set_motors(0, 0, force=True)

    async def set_led(self, color: str) -> None:
        """Set the SmartHub RGB LED color (blue, green, yellow, red, white, off)."""
        norm = (color or "blue").strip().lower()
        if norm not in LED_COLOR_INDEX:
            norm = "blue"

        self.led_color = norm
        if norm == self._last_sent_led:
            return
        if not self.enabled or not self.is_connected or self._client is None:
            return

        payload = bytes([HUB_LED_PORT, 0x04, 0x01, LED_COLOR_INDEX[norm]])
        try:
            async with self._io_lock:
                await self._client.write_gatt_char(WEDO_OUTPUT_CMD_UUID, payload, response=False)
            self._last_sent_led = norm
        except Exception as exc:
            logger.debug("Failed to change LED color (%s): %s", norm, exc)
