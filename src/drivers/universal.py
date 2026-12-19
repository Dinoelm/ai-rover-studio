"""Universal Drivers for Chinese STEM Kits, LEGO SPIKE USB, Arduino/ESP32, Wi-Fi Robots & Simulator:

  1. SpikeUSBDriver  — LEGO SPIKE Prime / Essential / Robot Inventor via USB Serial MicroPython REPL
  2. BleUartDriver   — Chinese BLE kits (HM-10 / JDY-08 / AT-09 / BT05 FFE0-FFE1, Nordic NUS, ESP32 BLE, micro:bit)
  3. SerialDriver    — Arduino, ESP32, Raspberry Pi Pico, Makeblock, micro:bit, HC-05/HC-06 Bluetooth SPP
  4. WifiHttpDriver  — ESP32 / ESP8266 / Raspberry Pi Wi-Fi rovers via configurable HTTP endpoints
  5. SimulatorDriver — Virtual rover for coding & testing without hardware attached
"""

from __future__ import annotations

import asyncio
import glob
import logging
import urllib.request
from typing import Any, Dict, List, Optional

from bleak import BleakClient, BleakScanner

from .base import RoverHardwareDriver

logger = logging.getLogger("rover.drivers.universal")

# Standard BLE UART UUIDs used across 90%+ of Chinese & DIY BLE robotics kits
NUS_SERVICE_UUID = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
NUS_RX_CHAR_UUID = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"

HM10_SERVICE_UUID = "0000ffe0-0000-1000-8000-00805f9b34fb"
HM10_CHAR_UUID = "0000ffe1-0000-1000-8000-00805f9b34fb"

SPIKE_LED_RGB = {
    "green": (0, 255, 0),
    "red": (255, 0, 0),
    "blue": (0, 110, 255),
    "yellow": (255, 220, 0),
    "white": (255, 255, 255),
    "off": (0, 0, 0),
}


def _import_serial():
    try:
        import serial  # type: ignore
        import serial.tools.list_ports as list_ports  # type: ignore
        return serial, list_ports
    except ImportError:
        return None, None


class SimulatorDriver(RoverHardwareDriver):
    """Virtual rover simulator — always ready for coding without physical hardware."""

    driver_id = "sim"
    display_name = "Virtual Simulator"

    def __init__(self, cfg: Dict[str, Any]) -> None:
        super().__init__(cfg)
        self.device_label = "Virtual Rover (SIM)"
        self.battery_level = 100

    @property
    def is_connected(self) -> bool:
        return True

    async def start(self) -> None:
        logger.info("Virtual Simulator driver active (no physical hardware required).")

    async def shutdown(self) -> None:
        self.left_power = 0
        self.right_power = 0

    async def _send_motor_values(self, left_hw: int, right_hw: int, force: bool = False) -> None:
        pass

    async def _send_led_color(self, color: str) -> None:
        pass


class BleUartDriver(RoverHardwareDriver):
    """Universal BLE UART driver for Chinese robotics kits & DIY ESP32/micro:bit rovers.

    Auto-detects HM-10 / JDY-08 / AT-09 / BT05 (0xFFE0/0xFFE1) and Nordic UART (6E400001).
    Supports customizable text command templates in config.yaml (hardware.ble_uart).
    Default protocol:
      drive: "M,{left},{right}\\n"
      stop:  "S\\n"
      led:   "L,{color}\\n"
    """

    driver_id = "ble_uart"
    display_name = "BLE UART (HM-10 / ESP32 / Chinese Kits)"

    def __init__(self, cfg: Dict[str, Any]) -> None:
        super().__init__(cfg)
        u_cfg = cfg.get("ble_uart", {})
        self.name_filter = str(u_cfg.get("device_name", cfg.get("ble_name", ""))).strip().lower()
        self.ble_address = str(u_cfg.get("ble_address", cfg.get("ble_address", ""))).strip()
        self.custom_tx_uuid = str(u_cfg.get("tx_char_uuid", "")).strip().lower()
        self.drive_tpl = str(u_cfg.get("drive_template", "M,{left},{right}\n"))
        self.stop_tpl = str(u_cfg.get("stop_template", "S\n"))
        self.led_tpl = str(u_cfg.get("led_template", "L,{color}\n"))
        self.scan_timeout = float(cfg.get("scan_timeout_sec", 5.0))
        self.reconnect_delay = float(cfg.get("reconnect_delay_sec", 2.0))

        self._client: Optional[BleakClient] = None
        self._tx_uuid: Optional[str] = None
        self._connected = False
        self._stopping = False
        self._task: Optional[asyncio.Task] = None
        self._io_lock = asyncio.Lock()
        self._last_cmd: Optional[str] = None

    @property
    def is_connected(self) -> bool:
        return self._connected and self._client is not None and self._client.is_connected

    async def start(self) -> None:
        self._stopping = False
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="BleUartLoop")

    async def shutdown(self) -> None:
        self._stopping = True
        try:
            await self.emergency_stop()
        except Exception:
            pass
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        await self._disconnect()

    async def _disconnect(self) -> None:
        client = self._client
        self._client = None
        self._tx_uuid = None
        self._connected = False
        self._last_cmd = None
        if client is not None:
            try:
                if client.is_connected:
                    await client.disconnect()
            except Exception:
                pass

    def _on_disc(self, _client: BleakClient) -> None:
        logger.warning("BLE UART robot disconnected — waiting to reconnect...")
        self._connected = False
        self._last_cmd = None

    async def _find_device(self) -> Optional[str]:
        if self.ble_address:
            return self.ble_address
        logger.info("Scanning BLE for HM-10 / JDY-08 / Nordic NUS / Chinese BLE robotics kits...")
        found = await BleakScanner.discover(timeout=self.scan_timeout, return_adv=True)
        for addr, (dev, adv) in found.items():
            uuids = [u.lower() for u in (adv.service_uuids or [])]
            name = (dev.name or adv.local_name or "").lower()
            if self.name_filter and self.name_filter in name:
                self.device_label = dev.name or "BLE Kit"
                return addr
            if HM10_SERVICE_UUID in uuids or NUS_SERVICE_UUID in uuids:
                self.device_label = dev.name or "BLE UART Robot"
                return addr
            if any(tag in name for tag in ("hm-10", "bt05", "jdy", "elegoo", "mbot", "esp32", "rover", "robot", "cada")):
                self.device_label = dev.name or "BLE Robot"
                return addr
        return None

    def _resolve_tx_char(self, client: BleakClient) -> Optional[str]:
        if self.custom_tx_uuid:
            return self.custom_tx_uuid
        for svc in client.services:
            for ch in svc.characteristics:
                uid = ch.uuid.lower()
                if uid in (NUS_RX_CHAR_UUID, HM10_CHAR_UUID):
                    return uid
        # Fallback: log all services and pick first writable characteristic
        first_writable: Optional[str] = None
        for svc in client.services:
            chars_info = []
            for ch in svc.characteristics:
                props = set(ch.properties or [])
                chars_info.append(f"{ch.uuid}({','.join(sorted(props))})")
                if ("write" in props or "write-without-response" in props) and first_writable is None:
                    first_writable = ch.uuid
            logger.info("BLE Kit GATT service %s -> %s", svc.uuid, " | ".join(chars_info))
        return first_writable

    async def _loop(self) -> None:
        while not self._stopping:
            if not self.is_connected:
                try:
                    addr = await self._find_device()
                    if not addr:
                        await asyncio.sleep(self.reconnect_delay)
                        continue
                    client = BleakClient(addr, disconnected_callback=self._on_disc)
                    await client.connect(timeout=10.0)
                    tx = self._resolve_tx_char(client)
                    if not tx:
                        logger.warning("No writable BLE UART characteristic on %s", addr)
                        await client.disconnect()
                        await asyncio.sleep(self.reconnect_delay)
                        continue
                    self._client = client
                    self._tx_uuid = tx
                    self._connected = True
                    self._last_cmd = None
                    logger.info("Connected to BLE UART robot %s (%s, char=%s)", self.device_label, addr, tx)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("BLE UART connect error: %s", exc)
                    await self._disconnect()
                    await asyncio.sleep(self.reconnect_delay)
            else:
                await asyncio.sleep(0.5)

    async def _write_text(self, text: str, force: bool = False) -> None:
        if not self.is_connected or self._client is None or not self._tx_uuid:
            return
        if not force and text == self._last_cmd:
            return
        data = text.encode("utf-8")
        try:
            async with self._io_lock:
                # Split into 20-byte BLE MTU chunks for maximum compatibility with HM-10
                for i in range(0, len(data), 20):
                    await self._client.write_gatt_char(self._tx_uuid, data[i : i + 20], response=False)
            self._last_cmd = text
        except Exception as exc:
            logger.debug("BLE UART write error: %s", exc)

    async def _send_motor_values(self, left_hw: int, right_hw: int, force: bool = False) -> None:
        if left_hw == 0 and right_hw == 0:
            await self._write_text(self.stop_tpl, force=force)
        else:
            cmd = self.drive_tpl.format(left=left_hw, right=right_hw)
            await self._write_text(cmd, force=force)

    async def _send_led_color(self, color: str) -> None:
        await self._write_text(self.led_tpl.format(color=color), force=True)


class SerialDriver(RoverHardwareDriver):
    """USB / Bluetooth SPP Serial driver for Arduino, ESP32, Pico, micro:bit, Makeblock, HC-05 kits."""

    driver_id = "serial"
    display_name = "USB / BT Serial (Arduino / ESP32 / Chinese Kits)"

    def __init__(self, cfg: Dict[str, Any]) -> None:
        super().__init__(cfg)
        s_cfg = cfg.get("serial", {})
        self.port = str(s_cfg.get("port", "auto")).strip()
        self.baudrate = int(s_cfg.get("baudrate", 115200))
        self.drive_tpl = str(s_cfg.get("drive_template", "M,{left},{right}\n"))
        self.stop_tpl = str(s_cfg.get("stop_template", "S\n"))
        self.led_tpl = str(s_cfg.get("led_template", "L,{color}\n"))
        self.reconnect_delay = float(cfg.get("reconnect_delay_sec", 2.0))

        self._ser: Any = None
        self._stopping = False
        self._task: Optional[asyncio.Task] = None
        self._last_cmd: Optional[str] = None

    @property
    def is_connected(self) -> bool:
        return self._ser is not None and bool(getattr(self._ser, "is_open", False))

    async def start(self) -> None:
        self._stopping = False
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="SerialRobotLoop")

    async def shutdown(self) -> None:
        self._stopping = True
        try:
            await self.emergency_stop()
        except Exception:
            pass
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self._close()

    def _close(self) -> None:
        if self._ser is not None:
            try:
                self._ser.close()
            except Exception:
                pass
            self._ser = None
        self._last_cmd = None

    def _detect_port(self) -> Optional[str]:
        if self.port and self.port.lower() != "auto":
            return self.port
        candidates: List[str] = sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*") + glob.glob("/dev/rfcomm*"))
        return candidates[0] if candidates else None

    async def _loop(self) -> None:
        serial_mod, _ = _import_serial()
        if serial_mod is None:
            logger.warning("pyserial not installed — run ./install.sh to enable USB/Serial robot support.")
            return

        while not self._stopping:
            if not self.is_connected:
                port = self._detect_port()
                if not port:
                    await asyncio.sleep(self.reconnect_delay)
                    continue
                try:
                    self._ser = serial_mod.Serial(port, self.baudrate, timeout=0.2, write_timeout=0.5)
                    self.device_label = f"Serial ({port})"
                    self._last_cmd = None
                    logger.info("Connected to Serial robot on %s @ %d baud", port, self.baudrate)
                except Exception as exc:
                    logger.warning("Serial open failed (%s): %s", port, exc)
                    self._close()
                    await asyncio.sleep(self.reconnect_delay)
            else:
                await asyncio.sleep(0.5)

    async def _write_line(self, text: str, force: bool = False) -> None:
        if not self.is_connected:
            return
        if not force and text == self._last_cmd:
            return
        try:
            self._ser.write(text.encode("utf-8"))
            self._ser.flush()
            self._last_cmd = text
        except Exception as exc:
            logger.warning("Serial write lost: %s", exc)
            self._close()

    async def _send_motor_values(self, left_hw: int, right_hw: int, force: bool = False) -> None:
        if left_hw == 0 and right_hw == 0:
            await self._write_line(self.stop_tpl, force=force)
        else:
            await self._write_line(self.drive_tpl.format(left=left_hw, right=right_hw), force=force)

    async def _send_led_color(self, color: str) -> None:
        await self._write_line(self.led_tpl.format(color=color), force=True)


class SpikeUSBDriver(RoverHardwareDriver):
    """LEGO SPIKE Prime / SPIKE Essential / Robot Inventor over USB Serial MicroPython REPL."""

    driver_id = "spike_usb"
    display_name = "LEGO SPIKE Prime / Essential (USB)"

    def __init__(self, cfg: Dict[str, Any]) -> None:
        super().__init__(cfg)
        sp_cfg = cfg.get("spike_usb", {})
        self.port = str(sp_cfg.get("port", "auto")).strip()
        self.port_left = str(sp_cfg.get("port_left", "A")).strip().upper()
        self.port_right = str(sp_cfg.get("port_right", "B")).strip().upper()
        self.reconnect_delay = float(cfg.get("reconnect_delay_sec", 2.0))

        self._ser: Any = None
        self._stopping = False
        self._task: Optional[asyncio.Task] = None
        self._last_pair: Optional[tuple[int, int]] = None

    @property
    def is_connected(self) -> bool:
        return self._ser is not None and bool(getattr(self._ser, "is_open", False))

    async def start(self) -> None:
        self._stopping = False
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="SpikeUSBLoop")

    async def shutdown(self) -> None:
        self._stopping = True
        try:
            await self.emergency_stop()
        except Exception:
            pass
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self._close()

    def _close(self) -> None:
        if self._ser is not None:
            try:
                self._ser.close()
            except Exception:
                pass
            self._ser = None
        self._last_pair = None

    def _find_spike_port(self) -> Optional[str]:
        if self.port and self.port.lower() != "auto":
            return self.port
        _, list_ports = _import_serial()
        if list_ports is not None:
            for p in list_ports.comports():
                # LEGO System A/S USB Vendor ID = 0x0694
                if p.vid == 0x0694 or "lego" in (p.manufacturer or "").lower() or "spike" in (p.description or "").lower():
                    return p.device
        acm = sorted(glob.glob("/dev/ttyACM*"))
        return acm[0] if acm else None

    async def _loop(self) -> None:
        serial_mod, _ = _import_serial()
        if serial_mod is None:
            logger.warning("pyserial not installed — run ./install.sh to enable LEGO SPIKE USB support.")
            return

        while not self._stopping:
            if not self.is_connected:
                port = self._find_spike_port()
                if not port:
                    await asyncio.sleep(self.reconnect_delay)
                    continue
                try:
                    self._ser = serial_mod.Serial(port, 115200, timeout=0.2, write_timeout=0.5)
                    # Break into clean MicroPython REPL and import motor/hub helpers safely
                    self._ser.write(b"\x03\r\nimport hub\r\n")
                    self._ser.flush()
                    self.device_label = f"LEGO SPIKE ({port})"
                    self._last_pair = None
                    logger.info("Connected to LEGO SPIKE USB REPL on %s", port)
                except Exception as exc:
                    logger.warning("SPIKE USB open failed (%s): %s", port, exc)
                    self._close()
                    await asyncio.sleep(self.reconnect_delay)
            else:
                await asyncio.sleep(0.5)

    def _repl(self, line: str) -> None:
        if not self.is_connected:
            return
        try:
            self._ser.write((line + "\r\n").encode("utf-8"))
            self._ser.flush()
        except Exception as exc:
            logger.warning("SPIKE USB write lost: %s", exc)
            self._close()

    async def _send_motor_values(self, left_hw: int, right_hw: int, force: bool = False) -> None:
        pair = (left_hw, right_hw)
        if not force and pair == self._last_pair:
            return
        self._last_pair = pair
        # Works on SPIKE Legacy (hub.port.X.motor.pwm) with safe fallback for SPIKE 3 (motor.run)
        cmd = (
            f"try:\n"
            f" hub.port.{self.port_left}.motor.pwm({left_hw})\n"
            f" hub.port.{self.port_right}.motor.pwm({right_hw})\n"
            f"except Exception:\n"
            f" import motor,hub as _h\n"
            f" motor.run(getattr(_h.port,'{self.port_left}'),{left_hw * 10})\n"
            f" motor.run(getattr(_h.port,'{self.port_right}'),{right_hw * 10})\n"
        )
        self._repl(cmd)

    async def _send_led_color(self, color: str) -> None:
        r, g, b = SPIKE_LED_RGB.get(color, (0, 110, 255))
        self._repl(f"try:\n hub.led({r},{g},{b})\nexcept Exception:\n pass\n")


class WifiHttpDriver(RoverHardwareDriver):
    """Wi-Fi HTTP driver for ESP32 / ESP8266 / Raspberry Pi / Yahboom / Freenove Wi-Fi robots."""

    driver_id = "wifi_http"
    display_name = "Wi-Fi HTTP Robot (ESP32 / RPi)"

    def __init__(self, cfg: Dict[str, Any]) -> None:
        super().__init__(cfg)
        w_cfg = cfg.get("wifi_http", {})
        self.base_url = str(w_cfg.get("base_url", "http://raspberrypi.local:5000")).rstrip("/")
        self.drive_path = str(w_cfg.get("drive_path", "/drive?left={left}&right={right}"))
        self.stop_path = str(w_cfg.get("stop_path", "/stop"))
        self.led_path = str(w_cfg.get("led_path", "/led?color={color}"))
        self._reachable = False
        self._last_url: Optional[str] = None
        self.device_label = f"Wi-Fi ({self.base_url})"

    @property
    def is_connected(self) -> bool:
        return self._reachable

    async def start(self) -> None:
        self._reachable = True
        logger.info("Wi-Fi HTTP robot driver ready (target: %s)", self.base_url)

    async def shutdown(self) -> None:
        await self.emergency_stop()
        self._reachable = False

    def _http_get(self, url: str) -> None:
        try:
            with urllib.request.urlopen(url, timeout=1.0):
                self._reachable = True
        except Exception as exc:
            self._reachable = False
            logger.debug("Wi-Fi HTTP robot request failed (%s): %s", url, exc)

    async def _send_motor_values(self, left_hw: int, right_hw: int, force: bool = False) -> None:
        path = self.stop_path if (left_hw == 0 and right_hw == 0) else self.drive_path.format(left=left_hw, right=right_hw)
        url = self.base_url + path
        if not force and url == self._last_url:
            return
        self._last_url = url
        await asyncio.to_thread(self._http_get, url)

    async def _send_led_color(self, color: str) -> None:
        url = self.base_url + self.led_path.format(color=color)
        await asyncio.to_thread(self._http_get, url)
