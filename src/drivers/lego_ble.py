"""LEGO BLE Drivers:
  1. WeDo2Driver     — LEGO WeDo 2.0 SmartHub (Service 00001523)
  2. PoweredUpDriver — LEGO Wireless Protocol 3.0 (Service 00001623):
                       City Hub, Technic Hub, BOOST Move Hub, SPIKE Prime/Essential (LWP3/Pybricks)
"""

from __future__ import annotations

import asyncio
import logging
import os
import pty
import re
import shutil
import struct
import time
from typing import Any, Callable, Dict, Optional, Set

from bleak import BleakClient, BleakScanner

from .base import RoverHardwareDriver, to_signed_byte

logger = logging.getLogger("rover.drivers.lego")

# --- LEGO WeDo 2.0 GATT UUIDs ---
WEDO_ADV_UUID = "00001523-1212-efde-1523-785feabcd123"
WEDO_SHORT_UUID = "00001523-0000-1000-8000-00805f9b34fb"
WEDO_BUTTON_UUID = "00001526-1212-efde-1523-785feabcd123"
WEDO_ATTACHED_IO_UUID = "00001527-1212-efde-1523-785feabcd123"
WEDO_IO_SERVICE_UUID = "00004f0e-1212-efde-1523-785feabcd123"
WEDO_SENSOR_VAL_UUID = "00001560-1212-efde-1523-785feabcd123"
WEDO_INPUT_CMD_UUID = "00001563-1212-efde-1523-785feabcd123"
WEDO_OUTPUT_CMD_UUID = "00001565-1212-efde-1523-785feabcd123"
BATTERY_LEVEL_UUID = "00002a19-0000-1000-8000-00805f9b34fb"

# --- LEGO / Compatible BLE device type IDs reported on 00001527 (Attached I/O) ---
WEDO_DEV_TYPES = {
    0x01: "motor",
    0x02: "motor",
    0x14: "voltage",
    0x15: "current",
    0x16: "buzzer",
    0x17: "led",
    0x1D: "color",
    0x1E: "color",
    0x21: "motor",
    0x22: "tilt",
    0x23: "distance",
    0x24: "color",
    0x25: "color_distance",
    0x26: "motor",
    0x2E: "motor",
    0x2F: "motor",
    0x30: "motor",
    0x31: "motor",
    0x3D: "color",
    0x3E: "distance",
    0x3F: "force",
    0x41: "motor",
}

LEGO_COLOR_INDEX = {
    0: "black",
    1: "pink",
    2: "purple",
    3: "blue",
    4: "cyan",
    5: "teal",
    6: "green",
    7: "yellow",
    8: "orange",
    9: "red",
    10: "white",
}


def is_wedo_short_uuid_adv(adv: Any) -> bool:
    """Detect WeDo 2.0 compatible hubs (e.g. PHY62xx/JL 'sav') that advertise the 16-bit
    0x1523 ServiceData UUID and expose an OTA service ending at 0xffff (which stalls BlueZ
    ServicesResolved)."""
    uuids = [u.lower() for u in (getattr(adv, "service_uuids", None) or [])]
    sdata_keys = [k.lower() for k in (getattr(adv, "service_data", None) or {}).keys()]
    return WEDO_SHORT_UUID in uuids or WEDO_SHORT_UUID in sdata_keys


def is_wedo_advertisement(dev: Any, adv: Any, target_name: str = "") -> bool:
    """Match genuine LEGO WeDo 2.0 AND compatible/renamed SmartHubs (e.g. 'sav')."""
    uuids = [u.lower() for u in (adv.service_uuids or [])]
    sdata_keys = [k.lower() for k in (getattr(adv, "service_data", None) or {}).keys()]
    all_uuids = uuids + sdata_keys
    name = (dev.name or adv.local_name or "").strip().lower()
    if WEDO_ADV_UUID in all_uuids or WEDO_SHORT_UUID in all_uuids:
        return True
    if any("00001523-" in u for u in all_uuids):
        return True
    if target_name and name == target_name.strip().lower():
        return True
    if "smart hub" in name or "lpf2" in name or "wedo" in name:
        return True
    return False


class GatttoolWeDoTransport:
    """Direct ATT/L2CAP persistent WeDo 2.0 transport via BlueZ `gatttool -I`.

    Bypasses BlueZ `ServicesResolved` hangs on compatible WeDo 2.0 hubs whose
    firmware exposes an OTA service ending at handle 0xffff (e.g. PHY62xx/JL
    hubs such as 'sav').
    """

    def __init__(
        self,
        address: str,
        on_disconnect: Optional[Callable[[], None]] = None,
        on_notify: Optional[Callable[[int, bytes], None]] = None,
    ) -> None:
        self.address = address
        self._on_disconnect = on_disconnect
        self._on_notify = on_notify
        self.button_handle: str = "0x0011"
        self.button_cccd: str = "0x0012"
        self.button_props: int = 0x10
        self.attached_handle: str = "0x0015"
        self.attached_cccd: str = "0x0016"
        self.attached_props: int = 0x10
        self.sensor_handle: str = "0x0032"
        self.sensor_cccd: str = "0x0033"
        self.sensor_props: int = 0x10
        self.input_handle: str = "0x003a"
        self.input_write_req: bool = True
        self.output_handle: str = "0x003d"
        self.output_write_req: bool = False
        self.battery_handle: str = "0x0048"
        self._cccd_handles: list[int] = []
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._master_fd: Optional[int] = None
        self._connected: bool = False
        self._buf: str = ""
        self._connect_event: Optional[asyncio.Event] = None
        self._read_event: Optional[asyncio.Event] = None
        self._write_event: Optional[asyncio.Event] = None
        self._last_write_ok: bool = False
        self._char_done_event: Optional[asyncio.Event] = None
        self._desc_done_event: Optional[asyncio.Event] = None
        self._last_read_bytes: Optional[bytes] = None
        self._reader_task: Optional[asyncio.Task] = None

    @property
    def is_connected(self) -> bool:
        return self._connected and self._proc is not None and self._proc.returncode is None

    async def _discover_handles(self) -> None:
        """Query characteristic value handles once so 1563/1565/2a19 always match."""
        gatttool_bin = shutil.which("gatttool")
        if not gatttool_bin:
            return
        try:
            proc = await asyncio.create_subprocess_exec(
                gatttool_bin,
                "-b",
                self.address,
                "--characteristics",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=6.0)
            text = stdout.decode("utf-8", errors="ignore")
            pat = re.compile(r"char value handle\s*=\s*(0x[0-9a-fA-F]+),\s*uuid\s*=\s*([0-9a-fA-F-]+)")
            for hnd, uuid in pat.findall(text):
                u = uuid.lower()
                if "1563" in u:
                    self.input_handle = hnd
                elif "1565" in u:
                    self.output_handle = hnd
                elif "2a19" in u:
                    self.battery_handle = hnd
            logger.info(
                "Gatttool resolved WeDo handles on %s: in=%s out=%s bat=%s",
                self.address,
                self.input_handle,
                self.output_handle,
                self.battery_handle,
            )
        except Exception as exc:
            logger.debug("Gatttool handle discovery skipped (%s); using defaults", exc)

    def _handle_chunk(self, chunk: str) -> None:
        self._buf += chunk
        lines = self._buf.splitlines(keepends=True)
        if lines and not lines[-1].endswith(("\n", "\r")):
            self._buf = lines.pop()
        else:
            self._buf = ""

        for raw_line in lines:
            line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", raw_line).strip()
            if not line:
                continue
            low = line.lower()
            if "connection successful" in low:
                self._connected = True
                if self._connect_event is not None:
                    self._connect_event.set()
            elif "char value handle" in low and "uuid" in low:
                m = re.search(
                    r"char properties\s*=\s*(0x[0-9a-fA-F]+).*?char value handle\s*=\s*(0x[0-9a-fA-F]+),\s*uuid\s*=\s*([0-9a-fA-F-]+)",
                    line,
                )
                if not m:
                    m2 = re.search(
                        r"char value handle\s*=\s*(0x[0-9a-fA-F]+),\s*uuid\s*=\s*([0-9a-fA-F-]+)",
                        line,
                    )
                    props_int = 0x0C
                    hnd = m2.group(1) if m2 else ""
                    uuid = m2.group(2).lower() if m2 else ""
                else:
                    props_int = int(m.group(1), 16)
                    hnd = m.group(2)
                    uuid = m.group(3).lower()
                if hnd and uuid:
                    if "1526" in uuid:
                        self.button_handle = hnd
                        self.button_props = props_int
                    elif "1527" in uuid:
                        self.attached_handle = hnd
                        self.attached_props = props_int
                    elif "1560" in uuid:
                        self.sensor_handle = hnd
                        self.sensor_props = props_int
                    elif "1563" in uuid:
                        self.input_handle = hnd
                        # Prefer write-with-response for input config if write-without-response (0x04) is absent or write (0x08) is set
                        self.input_write_req = bool((props_int & 0x08) or not (props_int & 0x04))
                    elif "1565" in uuid:
                        self.output_handle = hnd
                        self.output_write_req = not bool(props_int & 0x04)
                    elif "2a19" in uuid:
                        self.battery_handle = hnd
                        if self._char_done_event is not None:
                            self._char_done_event.set()
            elif "uuid:" in low and "handle:" in low:
                m_desc = re.search(r"handle:\s*(0x[0-9a-fA-F]+).*?uuid:\s*([0-9a-fA-F-]+)", line, re.IGNORECASE)
                if m_desc:
                    try:
                        h_int = int(m_desc.group(1), 16)
                        u_low = m_desc.group(2).lower()
                        if "2902" in u_low and h_int not in self._cccd_handles:
                            self._cccd_handles.append(h_int)
                        if h_int >= 0x0046 and self._desc_done_event is not None:
                            self._desc_done_event.set()
                    except ValueError:
                        pass
            elif "characteristic value was written successfully" in low:
                self._last_write_ok = True
                if self._write_event is not None:
                    self._write_event.set()
            elif "characteristic write request failed" in low or "invalid handle" in low:
                self._last_write_ok = False
                if self._write_event is not None:
                    self._write_event.set()
            elif ("notification" in low or "indication" in low) and "handle" in low and "value:" in low:
                m_ntf = re.search(
                    r"(?:notification|indication)\s+handle\s*=\s*(0x[0-9a-fA-F]+)\s+value:\s*(.+)",
                    line,
                    re.IGNORECASE,
                )
                if m_ntf and self._on_notify is not None:
                    try:
                        hnd_int = int(m_ntf.group(1), 16)
                        hex_tokens = re.findall(r"\b[0-9a-fA-F]{2}\b", m_ntf.group(2))
                        if hex_tokens:
                            raw_bytes = bytes(int(tok, 16) for tok in hex_tokens)
                            self._on_notify(hnd_int, raw_bytes)
                    except ValueError:
                        pass
            elif "characteristic value/descriptor:" in low:
                hex_part = line.split(":", 1)[1].strip()
                try:
                    self._last_read_bytes = bytes(int(tok, 16) for tok in hex_part.split())
                except ValueError:
                    self._last_read_bytes = None
                if self._read_event is not None:
                    self._read_event.set()
            elif "disconnected" in low or "connect error" in low:
                if "connect error" in low and self._connect_event is not None:
                    self._connect_event.set()
                if self._connected and ("disconnected" in low or "not connected" in low):
                    self._connected = False
                    if self._on_disconnect is not None:
                        self._on_disconnect()
            elif "error:" in low:
                logger.debug("gatttool notice (%s): %s", self.address, line)
                if self._write_event is not None:
                    self._write_event.set()
                if self._desc_done_event is not None:
                    self._desc_done_event.set()

    async def _pty_reader_loop(self) -> None:
        loop = asyncio.get_running_loop()
        while self._master_fd is not None:
            try:
                data = await loop.run_in_executor(None, os.read, self._master_fd, 1024)
                if not data:
                    break
                self._handle_chunk(data.decode("utf-8", errors="ignore"))
            except OSError:
                break
        was_connected = self._connected
        self._connected = False
        if self._connect_event is not None:
            self._connect_event.set()
        if was_connected and self._on_disconnect is not None:
            self._on_disconnect()

    def _send_line(self, cmd: str) -> None:
        if self._master_fd is not None:
            os.write(self._master_fd, (cmd + "\n").encode("ascii"))

    async def connect(self, timeout: float = 8.0) -> None:
        gatttool_bin = shutil.which("gatttool")
        if not gatttool_bin:
            raise RuntimeError("gatttool not installed (sudo apt install bluez)")

        master_fd, slave_fd = pty.openpty()
        self._master_fd = master_fd
        self._connect_event = asyncio.Event()
        self._connected = False

        try:
            self._proc = await asyncio.create_subprocess_exec(
                gatttool_bin,
                "-b",
                self.address,
                "-I",
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
            )
        finally:
            os.close(slave_fd)

        self._reader_task = asyncio.create_task(self._pty_reader_loop(), name="GatttoolPTYReader")
        await asyncio.sleep(0.12)
        self._send_line("connect")

        try:
            await asyncio.wait_for(self._connect_event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            await self.disconnect()
            raise TimeoutError(f"gatttool timed out connecting to {self.address}")

        if not self._connected:
            await self.disconnect()
            raise RuntimeError(f"gatttool failed to connect to {self.address}")

        # Discover exact characteristic handles AND 0x2902 CCCD descriptor handles over the open link
        self._cccd_handles.clear()
        self._char_done_event = asyncio.Event()
        self._send_line("characteristics")
        try:
            await asyncio.wait_for(self._char_done_event.wait(), timeout=1.6)
            await asyncio.sleep(0.15)
        except asyncio.TimeoutError:
            pass
        finally:
            self._char_done_event = None

        self._desc_done_event = asyncio.Event()
        self._send_line("char-desc 0x0001 0x0060")
        try:
            await asyncio.wait_for(self._desc_done_event.wait(), timeout=2.0)
            await asyncio.sleep(0.15)
        except asyncio.TimeoutError:
            pass
        finally:
            self._desc_done_event = None
        self._match_cccd_handles()

    def _match_cccd_handles(self) -> None:
        """Bind each WeDo notify characteristic (1526, 1527, 1560) to its exact 0x2902 CCCD handle."""
        if not self._cccd_handles:
            return
        cccds = sorted(self._cccd_handles)
        for attr_val, attr_cccd in (
            ("button_handle", "button_cccd"),
            ("attached_handle", "attached_cccd"),
            ("sensor_handle", "sensor_cccd"),
        ):
            vh = int(getattr(self, attr_val), 16)
            # First 0x2902 descriptor strictly after value handle (within +3 handles)
            match = next((h for h in cccds if vh < h <= vh + 3), None)
            if match is not None:
                setattr(self, attr_cccd, f"0x{match:04x}")
        logger.info(
            "Gatttool CCCD handles on %s: btn=%s->%s(0x%02x) attached=%s->%s(0x%02x) sensor=%s->%s(0x%02x)",
            self.address,
            self.button_handle,
            self.button_cccd,
            self.button_props,
            self.attached_handle,
            self.attached_cccd,
            self.attached_props,
            self.sensor_handle,
            self.sensor_cccd,
            self.sensor_props,
        )

    async def write_handle(self, handle: str, payload: bytes, with_response: bool = False) -> None:
        if not self.is_connected:
            return
        if with_response:
            self._last_write_ok = False
            self._write_event = asyncio.Event()
            self._send_line(f"char-write-req {handle} {payload.hex()}")
            try:
                await asyncio.wait_for(self._write_event.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                pass
            finally:
                self._write_event = None
        else:
            self._send_line(f"char-write-cmd {handle} {payload.hex()}")

    async def enable_notify_cccd(self, cccd_handle: str, props: int = 0x10) -> bool:
        """Enable BLE notifications/indications by writing 0100 (or 0200 if indicate-only) to 0x2902 CCCD."""
        if not self.is_connected:
            return False
        # 0x10 = Notify -> 0100; 0x20 without 0x10 = Indicate only -> 0200
        val_hex = "0200" if ((props & 0x20) and not (props & 0x10)) else "0100"
        self._last_write_ok = False
        self._write_event = asyncio.Event()
        try:
            self._send_line(f"char-write-req {cccd_handle} {val_hex}")
            await asyncio.wait_for(self._write_event.wait(), timeout=1.2)
            return self._last_write_ok
        except Exception:
            return False
        finally:
            self._write_event = None

    async def read_handle(self, handle: str, timeout: float = 2.0) -> Optional[bytes]:
        if not self.is_connected:
            return None
        self._last_read_bytes = None
        self._read_event = asyncio.Event()
        self._send_line(f"char-read-hnd {handle}")
        try:
            await asyncio.wait_for(self._read_event.wait(), timeout=timeout)
            return self._last_read_bytes
        except asyncio.TimeoutError:
            return None
        finally:
            self._read_event = None

    async def disconnect(self) -> None:
        self._connected = False
        try:
            if self._master_fd is not None:
                try:
                    self._send_line("disconnect")
                    self._send_line("quit")
                except OSError:
                    pass
        except Exception:
            pass
        if self._proc is not None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=1.5)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
        if self._master_fd is not None:
            fd = self._master_fd
            self._master_fd = None
            try:
                os.close(fd)
            except OSError:
                pass
        if self._reader_task is not None:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
            self._reader_task = None

# --- LEGO Powered Up / LWP3.0 GATT UUIDs ---
LWP3_SERVICE_UUID = "00001623-1212-efde-1623-785feabcd123"
LWP3_CHAR_UUID = "00001624-1212-efde-1623-785feabcd123"

# Shared LEGO discrete LED color indices (0..10)
LEGO_LED_INDEX = {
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

# LWP3.0 port letter -> numeric port ID
LWP3_PORT_MAP = {"a": 0, "b": 1, "c": 2, "d": 3, "e": 4, "f": 5}


def _parse_lwp3_port(val: Any, default: int) -> int:
    if isinstance(val, int):
        return max(0, min(15, val))
    s = str(val or "").strip().lower()
    if s in LWP3_PORT_MAP:
        return LWP3_PORT_MAP[s]
    if s.isdigit():
        return int(s)
    return default


class WeDo2Driver(RoverHardwareDriver):
    """BLE driver for LEGO WeDo 2.0 SmartHub."""

    driver_id = "wedo2"
    display_name = "LEGO WeDo 2.0"

    def __init__(self, cfg: Dict[str, Any]) -> None:
        super().__init__(cfg)
        self.port_left = int(cfg.get("port_left", 1))
        self.port_right = int(cfg.get("port_right", 2))
        self.ble_address = str(cfg.get("ble_address", "")).strip()
        self.ble_name = str(cfg.get("ble_name", "")).strip()
        self.scan_timeout = float(cfg.get("scan_timeout_sec", 5.0))
        self.reconnect_delay = float(cfg.get("reconnect_delay_sec", 2.0))
        self._prefound_device: Any = cfg.get("_ble_device")
        self._prefound_use_gatttool: bool = bool(cfg.get("_use_gatttool", False))

        self._client: Optional[BleakClient] = None
        self._gatt: Optional[GatttoolWeDoTransport] = None
        self._prefer_gatttool: Set[str] = set()
        if self._prefound_use_gatttool and self._prefound_device is not None:
            addr_pre = getattr(self._prefound_device, "address", "")
            if addr_pre:
                self._prefer_gatttool.add(str(addr_pre).upper())
        self._connected = False
        self._stopping = False
        self._task: Optional[asyncio.Task] = None
        self._io_lock = asyncio.Lock()
        self._last_a: Optional[int] = None
        self._last_b: Optional[int] = None
        self._last_led: Optional[str] = None
        self._input_char_uuid: str = WEDO_INPUT_CMD_UUID
        self._output_char_uuid: str = WEDO_OUTPUT_CMD_UUID
        self._output_with_response: bool = False
        self._detected_io_ports: Dict[str, str] = {}
        self._last_logged_battery: Optional[int] = None

    @property
    def is_connected(self) -> bool:
        if self._gatt is not None:
            return self._connected and self._gatt.is_connected
        return self._connected and self._client is not None and self._client.is_connected

    async def start(self) -> None:
        self._stopping = False
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="WeDo2BLELoop")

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
        gatt = self._gatt
        self._client = None
        self._gatt = None
        self._connected = False
        self._last_a = self._last_b = self._last_led = None
        self._detected_io_ports.clear()
        self._last_logged_battery = None
        self.sensors["ports"] = {}
        self.sensors.pop("voltage_v", None)
        self.sensors.pop("current_ma", None)
        if gatt is not None:
            try:
                await gatt.disconnect()
            except Exception:
                pass
        if client is not None:
            try:
                if client.is_connected:
                    await client.disconnect()
            except Exception:
                pass

    def _on_disc(self, _client: Any = None) -> None:
        logger.warning("WeDo 2.0 SmartHub disconnected — waiting to reconnect...")
        self._connected = False
        self._last_a = self._last_b = self._last_led = None
        self._detected_io_ports.clear()
        self._last_logged_battery = None
        self.sensors["ports"] = {}
        self.sensors.pop("voltage_v", None)
        self.sensors.pop("current_ma", None)
        self.led_color = "blue"

    async def _find_device(self) -> Any:
        if self._prefound_device is not None:
            dev = self._prefound_device
            self._prefound_device = None
            self.device_label = getattr(dev, "name", None) or "LEGO WeDo 2.0"
            return dev
        if self.ble_address:
            dev = await BleakScanner.find_device_by_address(self.ble_address, timeout=self.scan_timeout)
            return dev or self.ble_address
        logger.info("Scanning BLE for LEGO WeDo 2.0 SmartHub (press green button)...")
        found = await BleakScanner.discover(timeout=self.scan_timeout, return_adv=True)
        for addr, (dev, adv) in found.items():
            if is_wedo_advertisement(dev, adv, self.ble_name):
                self.device_label = dev.name or adv.local_name or "LEGO WeDo 2.0"
                if is_wedo_short_uuid_adv(adv) and shutil.which("gatttool"):
                    self._prefer_gatttool.add(str(addr).upper())
                logger.info("Found WeDo 2.0 hub: %s (%s)", self.device_label, addr)
                return dev
        return None

    def _resolve_gatt_chars(self, client: BleakClient) -> None:
        """Inspect connected hub GATT services and resolve Input/Output command UUIDs."""
        self._input_char_uuid = WEDO_INPUT_CMD_UUID
        self._output_char_uuid = WEDO_OUTPUT_CMD_UUID
        self._output_with_response = False

        services = getattr(client, "services", None)
        if not services:
            return
        for svc in services:
            chars_desc = []
            for ch in svc.characteristics:
                cu = ch.uuid.lower()
                props = list(ch.properties or [])
                chars_desc.append(f"{cu}({','.join(props)})")
                if "1563" in cu:
                    self._input_char_uuid = ch.uuid
                elif "1565" in cu:
                    self._output_char_uuid = ch.uuid
                    # Respect characteristic write capability (some clones require write-with-response)
                    self._output_with_response = (
                        "write-without-response" not in props and "write" in props
                    )
            logger.info("WeDo GATT service %s -> %s", svc.uuid, " | ".join(chars_desc))

    async def _loop(self) -> None:
        last_bat = 0.0
        while not self._stopping:
            if not self.is_connected:
                self.led_color = "blue"
                try:
                    target = await self._find_device()
                    if not target:
                        await asyncio.sleep(self.reconnect_delay)
                        continue
                    addr_str = getattr(target, "address", str(target))
                    use_gatt = addr_str.upper() in self._prefer_gatttool

                    if not use_gatt:
                        logger.info("Connecting to WeDo 2.0 hub %s (%s)...", self.device_label, addr_str)
                        try:
                            client = BleakClient(target, disconnected_callback=self._on_disc)
                            await client.connect(timeout=5.5)
                            self._client = client
                            self._gatt = None
                            self._connected = True
                            self._last_a = self._last_b = self._last_led = None
                            self._detected_io_ports.clear()
                            self.sensors["ports"] = {}
                            self._resolve_gatt_chars(client)
                            logger.info(
                                "Connected to %s (%s) via Bleak [out=%s, resp=%s]",
                                self.device_label,
                                addr_str,
                                self._output_char_uuid,
                                self._output_with_response,
                            )
                        except asyncio.CancelledError:
                            raise
                        except Exception as bleak_exc:
                            if shutil.which("gatttool"):
                                logger.info(
                                    "Bleak connect timed out on %s (%s) — switching to fast direct ATT transport...",
                                    addr_str,
                                    type(bleak_exc).__name__,
                                )
                                self._prefer_gatttool.add(addr_str.upper())
                                use_gatt = True
                            else:
                                raise

                    if use_gatt:
                        gatt = GatttoolWeDoTransport(
                            addr_str,
                            on_disconnect=self._on_disc,
                            on_notify=self._on_gatt_notify,
                        )
                        await gatt.connect(timeout=8.0)
                        self._gatt = gatt
                        self._client = None
                        self._connected = True
                        self._last_a = self._last_b = self._last_led = None
                        self._detected_io_ports.clear()
                        self.sensors["ports"] = {}
                        logger.info(
                            "Connected to %s (%s) via direct ATT [in=%s out=%s bat=%s]",
                            self.device_label,
                            addr_str,
                            gatt.input_handle,
                            gatt.output_handle,
                            gatt.battery_handle,
                        )

                    await self._init_sensors_and_led()
                    await self.set_led("green")
                    await self._read_battery()
                    last_bat = time.monotonic()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("WeDo 2.0 BLE connect error (%s): %s", type(exc).__name__, exc)
                    await self._disconnect()
                    await asyncio.sleep(self.reconnect_delay)
            else:
                if time.monotonic() - last_bat > 30.0:
                    await self._read_battery()
                    last_bat = time.monotonic()
                await asyncio.sleep(0.5)

    async def _write_input_cmd(self, cmd: bytes) -> None:
        if not self.is_connected:
            return
        try:
            async with self._io_lock:
                if self._gatt is not None:
                    await self._gatt.write_handle(
                        self._gatt.input_handle,
                        cmd,
                        with_response=self._gatt.input_write_req,
                    )
                elif self._client is not None:
                    await self._client.write_gatt_char(
                        self._input_char_uuid, cmd, response=self._output_with_response
                    )
        except Exception as exc:
            logger.debug("WeDo input cmd warning: %s", exc)

    def _on_gatt_notify(self, handle_int: int, data: bytes) -> None:
        if self._gatt is None or not data:
            return
        try:
            if handle_int == int(self._gatt.button_handle, 16):
                self._handle_hub_button(data)
            elif handle_int == int(self._gatt.attached_handle, 16):
                self._handle_attached_io(data)
            elif handle_int == int(self._gatt.sensor_handle, 16):
                self._handle_sensor_value(data)
            else:
                logger.info("WeDo notify on handle 0x%04x: %s", handle_int, data.hex(" "))
        except Exception as exc:
            logger.debug("WeDo notify parse warning: %s", exc)

    def _handle_hub_button(self, data: bytes) -> None:
        if data:
            self.sensors["button"] = bool(data[0])

    def _activate_attached_port(self, port: int, dev_type: int, dev_name: str) -> None:
        """Enable live notifications on 00001563 for Distance, Tilt, Color, Voltage, Current, or sensors."""
        if not self.is_connected:
            return
        if dev_name in ("motor", "buzzer", "led"):
            return
        # Larger delta (20) for internal voltage/current ports (3 & 4) to avoid busy notification chatter
        delta = 20 if dev_name in ("voltage", "current") else 1
        cmd = bytes([0x01, 0x02, port & 0xFF, dev_type & 0xFF, 0x00, delta, 0x00, 0x00, 0x00, 0x00, 0x01])
        try:
            asyncio.get_running_loop().create_task(self._write_input_cmd(cmd))
        except RuntimeError:
            pass

    def _handle_attached_io(self, data: bytes) -> None:
        """Auto-detect WeDo 2.0 Motor, Tilt, Distance, and Color sensors on ports 1 & 2."""
        if len(data) < 2:
            return
        logger.info("WeDo 1527 Attached I/O: %s", data.hex(" "))

        # Handle LWP3-style Hub Attached I/O framing [len, 0x00, 0x04, port, event, type_lo, ...]
        if len(data) >= 6 and data[0] == len(data) and data[1] == 0x00 and data[2] == 0x04:
            port = int(data[3])
            event = int(data[4])
            dev_type = int(data[5])
        elif len(data) == 2:
            # Compact clone packet [port, dev_type] (dev_type == 0 means detached)
            port = int(data[0])
            dev_type = int(data[1])
            event = 0 if dev_type == 0 else 1
        elif len(data) == 3:
            # Short packet [port, event, dev_type]
            port = int(data[0])
            event = int(data[1])
            dev_type = int(data[2])
        else:
            # Standard LEGO WeDo 2.0 packet [port, event, flags/ver, dev_type, ...]
            port = int(data[0])
            event = int(data[1])
            dev_type = int(data[3])

        ports = self.sensors.setdefault("ports", {})
        if event == 0:
            self._detected_io_ports.pop(str(port), None)
            old = ports.pop(str(port), None)
            if old in ("distance", "color_distance"):
                self.sensors["distance"] = None
            if old in ("color", "color_distance"):
                self.sensors["color"] = ""
            if old == "tilt":
                self.sensors["tilt_x"] = 0
                self.sensors["tilt_y"] = 0
                self.sensors["tilt_dir"] = "flat"
            logger.info("WeDo port %d detached (%s)", port, old or "device")
            return

        if dev_type > 0:
            dev_name = WEDO_DEV_TYPES.get(dev_type, f"type_{dev_type:02x}")
            self._detected_io_ports[str(port)] = dev_name
            ports[str(port)] = dev_name
            if port in (1, 2):
                logger.info("WeDo port %d attached: %s (0x%02x)", port, dev_name, dev_type)
            self._activate_attached_port(port, dev_type, dev_name)

    def _handle_sensor_value(self, data: bytes) -> None:
        """Parse live WeDo 2.0 Distance, Tilt, and Color sensor notifications."""
        if len(data) < 3:
            return
        port = int(data[1])
        dev_name = (self.sensors.get("ports") or {}).get(str(port), "")
        payload = data[2:]

        if dev_name in ("color", "color_distance"):
            col_id = int(payload[0])
            col_name = LEGO_COLOR_INDEX.get(col_id, "")
            if col_name:
                self.sensors["color"] = col_name
            if dev_name == "color_distance" and len(payload) >= 2:
                self.sensors["distance"] = round(min(10.0, float(int(payload[1]))), 1)
            return

        if dev_name == "distance":
            if len(payload) >= 4:
                try:
                    val = struct.unpack("<f", payload[:4])[0]
                    if 0.0 <= val <= 10.5:
                        self.sensors["distance"] = round(float(val), 1)
                        return
                except struct.error:
                    pass
            raw_d = int(payload[0])
            self.sensors["distance"] = round(min(10.0, float(raw_d)), 1)
        elif dev_name == "voltage" and len(payload) >= 2:
            volts: Optional[float] = None
            if len(payload) >= 4:
                try:
                    vf = struct.unpack("<f", payload[:4])[0]
                    if 1.5 <= vf <= 12.0:
                        volts = round(float(vf), 2)
                except struct.error:
                    pass
            if volts is None:
                mv = int.from_bytes(payload[:2], "little")
                if 1500 <= mv <= 12000:
                    volts = round(mv / 1000.0, 2)
            if volts is not None:
                self.sensors["voltage_v"] = volts
        elif dev_name == "current" and len(payload) >= 2:
            ma: Optional[int] = None
            if len(payload) >= 4:
                try:
                    cf = struct.unpack("<f", payload[:4])[0]
                    if 0.0 <= cf <= 6000.0:
                        ma = int(round(cf if cf > 10.0 else cf * 1000.0))
                except struct.error:
                    pass
            if ma is None:
                raw_ma = int.from_bytes(payload[:2], "little")
                if 0 <= raw_ma <= 6000:
                    ma = raw_ma
            if ma is not None:
                self.sensors["current_ma"] = ma
        elif dev_name == "tilt":
            if len(payload) >= 2:
                tx = struct.unpack("<b", payload[0:1])[0]
                ty = struct.unpack("<b", payload[1:2])[0]
                self.sensors["tilt_x"] = int(tx)
                self.sensors["tilt_y"] = int(ty)
                if abs(tx) < 10 and abs(ty) < 10:
                    tdir = "flat"
                elif abs(ty) >= abs(tx):
                    tdir = "forward" if ty > 0 else "backward"
                else:
                    tdir = "right" if tx > 0 else "left"
                self.sensors["tilt_dir"] = tdir
            else:
                code_map = {0: "flat", 3: "backward", 5: "right", 7: "left", 9: "forward"}
                self.sensors["tilt_dir"] = code_map.get(int(payload[0]), "flat")

    async def _probe_attached_read(self) -> None:
        """Try reading 00001527 directly for hubs that cache attached devices on read."""
        raw: Optional[bytes] = None
        try:
            async with self._io_lock:
                if self._gatt is not None:
                    raw = await self._gatt.read_handle(self._gatt.attached_handle, timeout=1.0)
                elif self._client is not None:
                    raw = bytes(await self._client.read_gatt_char(WEDO_ATTACHED_IO_UUID))
        except Exception as exc:
            logger.debug("WeDo 1527 read probe skipped: %s", exc)
            return
        if raw:
            logger.info("WeDo 1527 direct read: %s", raw.hex(" "))
            self._handle_attached_io(raw)

    def _sync_passive_motor_ports(self, rebuild: bool = False) -> None:
        """Expose configured motor ports on clone hubs whose 1527 stream omits 2-wire motor IDs."""
        if not self.is_connected:
            return
        if rebuild:
            ports = dict(self._detected_io_ports)
            self.sensors["ports"] = ports
        else:
            ports = self.sensors.setdefault("ports", {})
        active_motor_ports = [str(self.port_left)]
        if self.mode == "tank" and str(self.port_right) not in active_motor_ports:
            active_motor_ports.append(str(self.port_right))
        added = []
        for p in active_motor_ports:
            if p not in self._detected_io_ports and not ports.get(p):
                ports[p] = "motor"
                added.append(p)
        if added:
            logger.info(
                "WeDo clone hub reported %s without external motor IDs — showing active motor port(s) %s",
                dict(self._detected_io_ports),
                added,
            )

    async def rediscover_ports(self) -> None:
        """Force the WeDo SmartHub to replay Attached I/O events for all plugged sensors/motors."""
        if not self.is_connected:
            return
        if self._gatt is not None:
            # Toggle 1527 CCCD off->on so even clone firmware replays attached port packets
            await self._gatt.write_handle(self._gatt.attached_cccd, bytes([0x00, 0x00]), with_response=True)
            await asyncio.sleep(0.08)
            ok1 = await self._gatt.enable_notify_cccd(self._gatt.attached_cccd, self._gatt.attached_props)
            ok2 = await self._gatt.enable_notify_cccd(self._gatt.sensor_cccd, self._gatt.sensor_props)
            ok3 = await self._gatt.enable_notify_cccd(self._gatt.button_cccd, self._gatt.button_props)
            logger.info("WeDo port rediscovery CCCD enabled: attached=%s sensor=%s button=%s", ok1, ok2, ok3)
        await self._probe_attached_read()
        self._sync_passive_motor_ports()

    async def _init_sensors_and_led(self) -> None:
        """Enable LED index mode AND subscribe to Attached I/O, Distance, Tilt, Color, and Hub Button."""
        # 1. Subscribe to notifications/indications on exact 0x2902 CCCD handles
        if self._gatt is not None:
            ok_a = await self._gatt.enable_notify_cccd(self._gatt.attached_cccd, self._gatt.attached_props)
            ok_s = await self._gatt.enable_notify_cccd(self._gatt.sensor_cccd, self._gatt.sensor_props)
            ok_b = await self._gatt.enable_notify_cccd(self._gatt.button_cccd, self._gatt.button_props)
            logger.info("WeDo CCCD notify enabled: attached=%s sensor=%s button=%s", ok_a, ok_s, ok_b)
        elif self._client is not None:
            for uuid, cb in (
                (WEDO_ATTACHED_IO_UUID, lambda _s, d: self._handle_attached_io(bytes(d))),
                (WEDO_SENSOR_VAL_UUID, lambda _s, d: self._handle_sensor_value(bytes(d))),
                (WEDO_BUTTON_UUID, lambda _s, d: self._handle_hub_button(bytes(d))),
            ):
                try:
                    await self._client.start_notify(uuid, cb)
                except Exception:
                    pass
        # 2. Configure Hub RGB LED discrete color mode (port 6, type 0x17)
        await self._write_input_cmd(bytes([0x01, 0x02, 0x06, 0x17, 0x00, 0x01, 0x00, 0x00, 0x00, 0x02, 0x01]))
        # 3. Wait briefly for initial 1527 replay; if empty, toggle CCCD & try direct char-read
        await asyncio.sleep(0.35)
        ports = self.sensors.get("ports") or {}
        if "1" not in ports and "2" not in ports:
            await self.rediscover_ports()
        self._sync_passive_motor_ports()

    async def play_buzzer(self, freq_hz: int = 440, duration_ms: int = 300) -> None:
        """Play a real piezo beep/tone right on the physical LEGO WeDo 2.0 SmartHub (port 5)."""
        if not self.is_connected:
            return
        freq = max(100, min(4000, int(freq_hz)))
        dur = max(30, min(5000, int(duration_ms)))
        payload = bytes([0x05, 0x02, 0x04]) + struct.pack("<HH", freq, dur)
        try:
            async with self._io_lock:
                if self._gatt is not None:
                    await self._gatt.write_handle(self._gatt.output_handle, payload)
                elif self._client is not None:
                    await self._client.write_gatt_char(
                        self._output_char_uuid, payload, response=self._output_with_response
                    )
        except Exception as exc:
            logger.debug("WeDo buzzer write warning: %s", exc)

    async def _read_battery(self) -> None:
        if not self.is_connected:
            return
        try:
            async with self._io_lock:
                if self._gatt is not None:
                    raw = await self._gatt.read_handle(self._gatt.battery_handle)
                elif self._client is not None:
                    raw = await self._client.read_gatt_char(BATTERY_LEVEL_UUID)
                else:
                    raw = None
            if raw:
                lvl = int(raw[0])
                self.battery_level = lvl
                if lvl != self._last_logged_battery:
                    logger.info("WeDo 2.0 battery: %d%%", lvl)
                    self._last_logged_battery = lvl
                else:
                    logger.debug("WeDo 2.0 battery: %d%% (unchanged)", lvl)
        except Exception:
            pass

    async def _write_motor(self, port: int, power: int) -> None:
        if not self.is_connected:
            return
        # Safety: never send motor PWM to a port currently occupied by a sensor
        attached = (self.sensors.get("ports") or {}).get(str(port), "")
        if attached in ("distance", "tilt", "color", "color_distance", "force"):
            return
        payload = bytes([port & 0xFF, 0x01, 0x01, to_signed_byte(power)])
        try:
            async with self._io_lock:
                if self._gatt is not None:
                    await self._gatt.write_handle(self._gatt.output_handle, payload)
                elif self._client is not None:
                    await self._client.write_gatt_char(
                        self._output_char_uuid, payload, response=self._output_with_response
                    )
        except Exception as exc:
            logger.warning("WeDo motor write error: %s", exc)

    async def _send_motor_values(self, left_hw: int, right_hw: int, force: bool = False) -> None:
        if force or left_hw != self._last_a:
            await self._write_motor(self.port_left, left_hw)
            self._last_a = left_hw
        if self.mode == "tank" and (force or right_hw != self._last_b):
            await self._write_motor(self.port_right, right_hw)
            self._last_b = right_hw

    async def set_port_motor(self, port: str, power: int) -> None:
        """Write only Port A (1) or Port B (2) without touching the other port's motor/sensor."""
        p_norm = str(port or "A").strip().upper()
        is_b = p_norm in ("B", "2", "RIGHT")
        val = max(-100, min(100, int(round(power))))
        if is_b:
            self.right_power = val
            hw = self.shape_power(val, self.invert_right)
            target_port = self.port_left if self.swap_ports else self.port_right
            self._last_b = hw
        else:
            self.left_power = val
            hw = self.shape_power(val, self.invert_left)
            target_port = self.port_right if self.swap_ports else self.port_left
            self._last_a = hw
        await self._write_motor(target_port, hw)

    async def _send_led_color(self, color: str) -> None:
        if color == self._last_led or not self.is_connected:
            return
        idx = LEGO_LED_INDEX.get(color, 3)
        payload = bytes([0x06, 0x04, 0x01, idx])
        try:
            async with self._io_lock:
                if self._gatt is not None:
                    await self._gatt.write_handle(self._gatt.output_handle, payload)
                elif self._client is not None:
                    await self._client.write_gatt_char(
                        self._output_char_uuid, payload, response=self._output_with_response
                    )
            self._last_led = color
        except Exception as exc:
            logger.debug("WeDo LED write warning: %s", exc)


class PoweredUpDriver(RoverHardwareDriver):
    """BLE driver for LEGO Wireless Protocol 3.0 (LWP3.0) hubs:
    LEGO Technic Hub, City Hub, BOOST Move Hub, SPIKE Prime / Essential (BLE LWP3 / Pybricks).
    """

    driver_id = "powered_up"
    display_name = "LEGO Powered Up / SPIKE BLE"

    def __init__(self, cfg: Dict[str, Any]) -> None:
        super().__init__(cfg)
        pu_cfg = cfg.get("powered_up", {})
        self.port_left = _parse_lwp3_port(pu_cfg.get("port_left", "A"), 0)
        self.port_right = _parse_lwp3_port(pu_cfg.get("port_right", "B"), 1)
        self.led_port = int(pu_cfg.get("led_port", 0x32))
        self.ble_address = str(pu_cfg.get("ble_address", cfg.get("ble_address", ""))).strip()
        self.scan_timeout = float(cfg.get("scan_timeout_sec", 5.0))
        self.reconnect_delay = float(cfg.get("reconnect_delay_sec", 2.0))

        self._client: Optional[BleakClient] = None
        self._connected = False
        self._stopping = False
        self._task: Optional[asyncio.Task] = None
        self._io_lock = asyncio.Lock()
        self._last_a: Optional[int] = None
        self._last_b: Optional[int] = None
        self._last_led: Optional[str] = None

    @property
    def is_connected(self) -> bool:
        return self._connected and self._client is not None and self._client.is_connected

    async def start(self) -> None:
        self._stopping = False
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="PoweredUpBLELoop")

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
        self._connected = False
        self._last_a = self._last_b = self._last_led = None
        if client is not None:
            try:
                if client.is_connected:
                    await client.disconnect()
            except Exception:
                pass

    def _on_disc(self, _client: BleakClient) -> None:
        logger.warning("LEGO Powered Up / SPIKE hub disconnected — waiting to reconnect...")
        self._connected = False
        self._last_a = self._last_b = self._last_led = None
        self._detected_io_ports.clear()
        self._last_logged_battery = None
        self.sensors["ports"] = {}
        self.sensors.pop("voltage_v", None)
        self.sensors.pop("current_ma", None)
        self.led_color = "blue"

    def _on_notify(self, _sender: Any, data: bytearray) -> None:
        # Parse LWP3.0 Hub Property Battery Voltage % response: [len, 0x00, 0x01, 0x06, 0x06, pct]
        if len(data) >= 6 and data[2] == 0x01 and data[3] == 0x06 and data[4] == 0x06:
            self.battery_level = int(data[5])

    async def _find_address(self) -> Optional[str]:
        if self.ble_address:
            return self.ble_address
        logger.info("Scanning BLE for LEGO Powered Up / Technic / BOOST / SPIKE hub...")
        found = await BleakScanner.discover(timeout=self.scan_timeout, return_adv=True)
        for addr, (dev, adv) in found.items():
            uuids = [u.lower() for u in (adv.service_uuids or [])]
            name = (dev.name or adv.local_name or "").lower()
            if LWP3_SERVICE_UUID in uuids or any(k in name for k in ("technic hub", "move hub", "hub no.", "spike", "lego hub")):
                self.device_label = dev.name or "LEGO Powered Up"
                return addr
        return None

    async def _loop(self) -> None:
        last_bat = 0.0
        while not self._stopping:
            if not self.is_connected:
                self.led_color = "blue"
                try:
                    addr = await self._find_address()
                    if not addr:
                        await asyncio.sleep(self.reconnect_delay)
                        continue
                    client = BleakClient(addr, disconnected_callback=self._on_disc)
                    await client.connect(timeout=10.0)
                    self._client = client
                    self._connected = True
                    self._last_a = self._last_b = self._last_led = None
                    logger.info("Connected to %s (%s)", self.device_label, addr)
                    try:
                        await client.start_notify(LWP3_CHAR_UUID, self._on_notify)
                        # Request battery percentage
                        await client.write_gatt_char(LWP3_CHAR_UUID, bytes([0x05, 0x00, 0x01, 0x06, 0x05]), response=False)
                    except Exception:
                        pass
                    await self.set_led("green")
                    last_bat = time.monotonic()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Powered Up BLE connect error: %s", exc)
                    await self._disconnect()
                    await asyncio.sleep(self.reconnect_delay)
            else:
                if time.monotonic() - last_bat > 30.0:
                    try:
                        if self._client:
                            await self._client.write_gatt_char(
                                LWP3_CHAR_UUID, bytes([0x05, 0x00, 0x01, 0x06, 0x05]), response=False
                            )
                    except Exception:
                        pass
                    last_bat = time.monotonic()
                await asyncio.sleep(0.5)

    async def _write_lwp3_motor(self, port_id: int, power: int) -> None:
        if not self.is_connected or self._client is None:
            return
        # LWP3.0 Port Output Command: WriteDirectModeData -> StartPower(port, power)
        payload = bytes([0x08, 0x00, 0x81, port_id & 0xFF, 0x11, 0x51, 0x00, to_signed_byte(power)])
        try:
            async with self._io_lock:
                await self._client.write_gatt_char(LWP3_CHAR_UUID, payload, response=False)
        except Exception as exc:
            logger.debug("LWP3.0 motor write error: %s", exc)

    async def _send_motor_values(self, left_hw: int, right_hw: int, force: bool = False) -> None:
        if force or left_hw != self._last_a:
            await self._write_lwp3_motor(self.port_left, left_hw)
            self._last_a = left_hw
        if self.mode == "tank" and (force or right_hw != self._last_b):
            await self._write_lwp3_motor(self.port_right, right_hw)
            self._last_b = right_hw

    async def _send_led_color(self, color: str) -> None:
        if color == self._last_led or not self.is_connected or self._client is None:
            return
        idx = LEGO_LED_INDEX.get(color, 3)
        payload = bytes([0x08, 0x00, 0x81, self.led_port & 0xFF, 0x11, 0x51, 0x00, idx])
        try:
            async with self._io_lock:
                await self._client.write_gatt_char(LWP3_CHAR_UUID, payload, response=False)
            self._last_led = color
        except Exception:
            pass
