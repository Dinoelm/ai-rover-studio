"""Universal Hardware Manager with Smart Auto-Discovery & Live Hot-Switching.

When driver == "auto":
  Scans BLE to automatically identify and connect to:
    - LEGO WeDo 2.0 SmartHub (00001523)
    - LEGO Powered Up / Technic / City / BOOST / SPIKE BLE (00001623)
    - Chinese BLE UART robotics kits (HM-10 / JDY-08 / Nordic NUS / ESP32)
  Or switches instantly to any specific driver selected in AI-Rover Studio!
"""

from __future__ import annotations

import asyncio
import glob
import logging
from typing import Any, Dict, List, Optional

from bleak import BleakScanner

from .base import RoverHardwareDriver
from .lego_ble import (
    LWP3_SERVICE_UUID,
    WEDO_ADV_UUID,
    PoweredUpDriver,
    WeDo2Driver,
    is_wedo_advertisement,
    is_wedo_short_uuid_adv,
)
from .rpi_gpio import RaspberryPiGPIODriver
from .universal import (
    HM10_SERVICE_UUID,
    NUS_SERVICE_UUID,
    BleUartDriver,
    SerialDriver,
    SimulatorDriver,
    SpikeUSBDriver,
    WifiHttpDriver,
)

logger = logging.getLogger("rover.hardware")

DRIVER_CATALOG: List[Dict[str, str]] = [
    {
        "id": "auto",
        "name": "Auto-Detect (Any BLE Hub)",
        "desc": "Automatically finds LEGO WeDo 2.0, LEGO Powered Up / Technic / SPIKE BLE, or Chinese BLE kits",
    },
    {
        "id": "wedo2",
        "name": "LEGO WeDo 2.0",
        "desc": "LEGO WeDo 2.0 SmartHub over Bluetooth LE (Ports A & B + RGB LED)",
    },
    {
        "id": "powered_up",
        "name": "LEGO Powered Up / SPIKE BLE",
        "desc": "LEGO Technic Hub, City Hub, BOOST Move Hub, SPIKE Prime/Essential (LWP3.0 BLE)",
    },
    {
        "id": "spike_usb",
        "name": "LEGO SPIKE Prime / Essential (USB)",
        "desc": "Direct USB cable connection to LEGO SPIKE Prime / Essential / Robot Inventor",
    },
    {
        "id": "ble_uart",
        "name": "Chinese BLE Kits (HM-10 / ESP32 / NUS)",
        "desc": "Elegoo, Cada, JDY-08, HM-10, micro:bit BLE, ESP32 BLE & DIY rovers",
    },
    {
        "id": "serial",
        "name": "Arduino / ESP32 / USB Serial Kits",
        "desc": "Any Chinese 2WD/4WD Arduino, ESP32, Pico, Makeblock, or HC-05 Bluetooth kit",
    },
    {
        "id": "wifi_http",
        "name": "Wi-Fi HTTP Robot (Raspberry Pi / ESP32)",
        "desc": "Remote Raspberry Pi (pi_rover_server.py), ESP32, or ESP8266 Wi-Fi rovers",
    },
    {
        "id": "rpi_gpio",
        "name": "Raspberry Pi GPIO (Local)",
        "desc": "Run AI-Rover Studio directly on a Raspberry Pi 3/4/5 with local L298N/TB6612 GPIO pins",
    },
    {
        "id": "sim",
        "name": "Virtual Simulator (No Hardware)",
        "desc": "Practice Scratch blocks & AI Vision with zero physical hardware attached",
    },
    {
        "id": "none",
        "name": "Disabled (Slot Off)",
        "desc": "Turn off this robot slot when not in use",
    },
]


class DisabledDriver(RoverHardwareDriver):
    """Inactive placeholder driver for an unused multi-robot slot."""

    driver_id = "none"
    display_name = "Slot Off"

    def __init__(self, cfg: Dict[str, Any]) -> None:
        super().__init__(cfg)
        self.device_label = "Slot Off"

    @property
    def is_connected(self) -> bool:
        return False

    async def start(self) -> None:
        pass

    async def shutdown(self) -> None:
        self.left_power = 0
        self.right_power = 0

    async def _send_motor_values(self, left_hw: int, right_hw: int, force: bool = False) -> None:
        pass

    async def _send_led_color(self, color: str) -> None:
        pass


class AutoDetectBLEDriver(RoverHardwareDriver):
    """Scans BLE once and delegates automatically to WeDo 2.0, Powered Up/SPIKE, or BLE UART."""

    driver_id = "auto"
    display_name = "Auto-Detect BLE"

    def __init__(self, cfg: Dict[str, Any]) -> None:
        super().__init__(cfg)
        self._delegate: Optional[RoverHardwareDriver] = None
        self._stopping = False
        self._scan_task: Optional[asyncio.Task] = None
        self.scan_timeout = float(cfg.get("scan_timeout_sec", 4.5))
        self.reconnect_delay = float(cfg.get("reconnect_delay_sec", 2.0))
        self.device_label = "Scanning (WeDo / SPIKE / BLE)..."

    @property
    def is_connected(self) -> bool:
        return self._delegate is not None and self._delegate.is_connected

    @property
    def active_driver_id(self) -> str:
        return self._delegate.driver_id if self._delegate is not None else "auto"

    async def start(self) -> None:
        self._stopping = False
        if self._scan_task is None or self._scan_task.done():
            self._scan_task = asyncio.create_task(self._auto_loop(), name="AutoDetectBLELoop")

    async def shutdown(self) -> None:
        self._stopping = True
        if self._scan_task is not None:
            self._scan_task.cancel()
            try:
                await self._scan_task
            except asyncio.CancelledError:
                pass
            self._scan_task = None
        if self._delegate is not None:
            await self._delegate.shutdown()
            self._delegate = None

    async def _detect_hub_type(self) -> tuple[Optional[str], Any, bool]:
        logger.info("Auto-scanning BLE for LEGO WeDo 2.0, Powered Up / SPIKE, or Chinese BLE kits...")
        found = await BleakScanner.discover(timeout=self.scan_timeout, return_adv=True)
        target_name = str(self.cfg.get("ble_name", "")).strip()
        for _addr, (dev, adv) in found.items():
            uuids = [u.lower() for u in (adv.service_uuids or [])]
            name = (dev.name or adv.local_name or "").lower()
            if is_wedo_advertisement(dev, adv, target_name):
                return "wedo2", dev, is_wedo_short_uuid_adv(adv)
            if LWP3_SERVICE_UUID in uuids or any(k in name for k in ("technic hub", "move hub", "spike", "lego hub")):
                return "powered_up", dev, False
            if HM10_SERVICE_UUID in uuids or NUS_SERVICE_UUID in uuids or any(
                k in name for k in ("hm-10", "bt05", "jdy", "elegoo", "mbot", "esp32", "rover", "cada")
            ):
                return "ble_uart", dev, False
        return None, None, False

    async def _auto_loop(self) -> None:
        while not self._stopping:
            if self._delegate is None:
                try:
                    detected, dev, use_gatttool = await self._detect_hub_type()
                    if detected:
                        logger.info(
                            "Auto-detected robotics hardware: %s (%s)",
                            detected,
                            getattr(dev, "name", "") or getattr(dev, "address", ""),
                        )
                        sub_cfg = dict(self.cfg)
                        sub_cfg["_ble_device"] = dev
                        sub_cfg["_use_gatttool"] = use_gatttool
                        self._delegate = _instantiate_driver(detected, sub_cfg)
                        await self._delegate.start()
                    else:
                        await asyncio.sleep(self.reconnect_delay)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.debug("Auto BLE scan error: %s", exc)
                    await asyncio.sleep(self.reconnect_delay)
            else:
                # Mirror telemetry properties & live sensors from the active delegate
                self.battery_level = self._delegate.battery_level
                self.device_label = self._delegate.device_label
                self.left_power = self._delegate.left_power
                self.right_power = self._delegate.right_power
                self.led_color = self._delegate.led_color
                self.sensors = self._delegate.get_sensors()
                await asyncio.sleep(0.1)

    async def set_motors(self, left: int, right: int, force: bool = False) -> None:
        self.left_power = left
        self.right_power = right
        if self._delegate is not None:
            await self._delegate.set_motors(left, right, force=force)

    async def set_port_motor(self, port: str, power: int) -> None:
        p_norm = str(port or "A").strip().upper()
        if p_norm in ("B", "2", "RIGHT"):
            self.right_power = power
        else:
            self.left_power = power
        if self._delegate is not None:
            await self._delegate.set_port_motor(port, power)

    async def drive_direction(self, direction: str, speed: int = 60) -> None:
        if self._delegate is not None:
            await self._delegate.drive_direction(direction, speed)

    async def smooth_stop(self, steps: int = 3, duration: float = 0.15) -> None:
        self.left_power = 0
        self.right_power = 0
        if self._delegate is not None:
            await self._delegate.smooth_stop(steps=steps, duration=duration)

    async def emergency_stop(self) -> None:
        self.left_power = 0
        self.right_power = 0
        if self._delegate is not None:
            await self._delegate.emergency_stop()

    async def set_led(self, color: str) -> None:
        self.led_color = color
        if self._delegate is not None:
            await self._delegate.set_led(color)

    async def play_buzzer(self, freq_hz: int = 440, duration_ms: int = 300) -> None:
        if self._delegate is not None:
            await self._delegate.play_buzzer(freq_hz, duration_ms)

    def get_sensors(self) -> Dict[str, Any]:
        if self._delegate is not None:
            return self._delegate.get_sensors()
        return super().get_sensors()

    async def _send_motor_values(self, left_hw: int, right_hw: int, force: bool = False) -> None:
        pass

    async def _send_led_color(self, color: str) -> None:
        pass


def _instantiate_driver(driver_id: str, cfg: Dict[str, Any]) -> RoverHardwareDriver:
    d = (driver_id or "auto").strip().lower()
    mapping = {
        "auto": AutoDetectBLEDriver,
        "wedo2": WeDo2Driver,
        "powered_up": PoweredUpDriver,
        "spike_usb": SpikeUSBDriver,
        "ble_uart": BleUartDriver,
        "serial": SerialDriver,
        "wifi_http": WifiHttpDriver,
        "rpi_gpio": RaspberryPiGPIODriver,
        "sim": SimulatorDriver,
        "none": DisabledDriver,
    }
    cls = mapping.get(d, WeDo2Driver)
    return cls(cfg)


class HardwareManager:
    """Simultaneous Multi-Robot Hardware Manager (Robot 1 + Robot 2) with live BLE/USB scanner.

    Backward-compatible with all single-robot calls while supporting two independent kits
    connected at the same time (e.g. LEGO WeDo 2.0 on Robot 1 + Chinese BLE/Arduino kit on Robot 2).
    """

    def __init__(self, cfg: Dict[str, Any], force_sim: bool = False) -> None:
        self.cfg = dict(cfg)
        self._forced_sim: bool = bool(force_sim)
        enabled = bool(self.cfg.get("enabled", True)) and (not force_sim)
        r1_driver = "sim" if not enabled else str(self.cfg.get("driver", "auto")).strip().lower()
        r2_cfg_in = self.cfg.get("robot2", {}) if isinstance(self.cfg.get("robot2"), dict) else {}
        r2_driver = "none" if not enabled else str(r2_cfg_in.get("driver", "none")).strip().lower()

        self._slot_cfgs: Dict[str, Dict[str, Any]] = {
            "robot1": dict(self.cfg),
            "robot2": {**self.cfg, **r2_cfg_in, "driver": r2_driver},
        }
        self._selected_ids: Dict[str, str] = {
            "robot1": r1_driver,
            "robot2": r2_driver,
        }
        self.slots: Dict[str, RoverHardwareDriver] = {
            "robot1": _instantiate_driver(r1_driver, self._slot_cfgs["robot1"]),
            "robot2": _instantiate_driver(r2_driver, self._slot_cfgs["robot2"]),
        }
        self._switch_lock = asyncio.Lock()

    @property
    def driver(self) -> RoverHardwareDriver:
        return self.slots["robot1"]

    @property
    def selected_driver_id(self) -> str:
        return self._selected_ids["robot1"]

    @property
    def enabled(self) -> bool:
        return any(sid not in ("sim", "none") for sid in self._selected_ids.values())

    @property
    def is_connected(self) -> bool:
        return any(drv.is_connected for drv in self.slots.values())

    @property
    def mode(self) -> str:
        return self.slots["robot1"].mode

    @property
    def left_power(self) -> int:
        return self.slots["robot1"].left_power

    @property
    def right_power(self) -> int:
        return self.slots["robot1"].right_power

    @property
    def led_color(self) -> str:
        return self.slots["robot1"].led_color

    @property
    def battery_level(self) -> Optional[int]:
        return self.slots["robot1"].battery_level

    @property
    def device_label(self) -> str:
        connected_labels = [
            drv.device_label for drv in self.slots.values() if drv.is_connected
        ]
        if len(connected_labels) >= 2:
            return " + ".join(connected_labels)
        if len(connected_labels) == 1:
            return connected_labels[0]
        return self.slots["robot1"].device_label

    @staticmethod
    def _active_id_for(drv: RoverHardwareDriver) -> str:
        if isinstance(drv, AutoDetectBLEDriver):
            return drv.active_driver_id
        return drv.driver_id

    @property
    def active_driver_id(self) -> str:
        return self._active_id_for(self.slots["robot1"])

    def _slot_status(self, slot_id: str) -> Dict[str, Any]:
        drv = self.slots[slot_id]
        scfg = self._slot_cfgs[slot_id]
        return {
            "slot": slot_id,
            "selected_driver": self._selected_ids[slot_id],
            "active_driver": self._active_id_for(drv),
            "device_label": drv.device_label,
            "connected": drv.is_connected,
            "battery": drv.battery_level,
            "mode": drv.mode,
            "invert_left": drv.invert_left,
            "invert_right": drv.invert_right,
            "swap_ports": drv.swap_ports,
            "max_power": drv.max_power,
            "left_motor": drv.left_power,
            "right_motor": drv.right_power,
            "led": drv.led_color,
            "ble_address": str(scfg.get("ble_address", "")),
            "serial_port": str((scfg.get("serial") or {}).get("port", "auto")),
        }

    def export_persistent_config(self) -> Dict[str, Any]:
        """Serialize hardware slot options for saving into config.yaml."""
        s1 = self.slots["robot1"]
        c1 = self._slot_cfgs["robot1"]
        r1_drv = str(self.cfg.get("driver", "auto")) if self._forced_sim else self._selected_ids["robot1"]
        out: Dict[str, Any] = {
            "driver": r1_drv,
            "mode": s1.mode,
            "invert_left": s1.invert_left,
            "invert_right": s1.invert_right,
            "swap_ports": s1.swap_ports,
            "max_power": s1.max_power,
            "ble_address": str(c1.get("ble_address", "")),
        }
        r2_drv = self._selected_ids["robot2"]
        s2 = self.slots["robot2"]
        c2 = self._slot_cfgs["robot2"]
        out["robot2"] = {
            "driver": r2_drv,
            "mode": s2.mode,
            "invert_left": s2.invert_left,
            "invert_right": s2.invert_right,
            "swap_ports": s2.swap_ports,
            "ble_address": str(c2.get("ble_address", "")),
        }
        return out

    def set_motor_config(
        self,
        slot: str = "robot1",
        invert_left: Optional[bool] = None,
        invert_right: Optional[bool] = None,
        swap_ports: Optional[bool] = None,
        mode: Optional[str] = None,
        max_power: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Apply live wheel/motor direction flips and port swapping without disconnecting."""
        slot_key = "robot2" if str(slot).strip().lower() in ("robot2", "2", "r2") else "robot1"
        drv = self.slots[slot_key]
        scfg = self._slot_cfgs[slot_key]
        targets = [drv]
        if isinstance(drv, AutoDetectBLEDriver) and drv._delegate is not None:
            targets.append(drv._delegate)

        for t in targets:
            if invert_left is not None:
                t.invert_left = bool(invert_left)
            if invert_right is not None:
                t.invert_right = bool(invert_right)
            if swap_ports is not None:
                t.swap_ports = bool(swap_ports)
            if mode in ("tank", "single_diff"):
                t.mode = mode
            if max_power is not None:
                t.max_power = max(10, min(100, int(max_power)))
            sync_ports = getattr(t, "_sync_passive_motor_ports", None)
            if callable(sync_ports) and mode in ("tank", "single_diff"):
                sync_ports(rebuild=True)

        if invert_left is not None:
            scfg["invert_left"] = bool(invert_left)
        if invert_right is not None:
            scfg["invert_right"] = bool(invert_right)
        if swap_ports is not None:
            scfg["swap_ports"] = bool(swap_ports)
        if mode in ("tank", "single_diff"):
            scfg["mode"] = mode
        if max_power is not None:
            scfg["max_power"] = max(10, min(100, int(max_power)))
        return self.get_status()

    async def rediscover_ports(self) -> None:
        """Ask active WeDo hubs to re-send their attached sensor/motor port notifications."""
        for drv in self.slots.values():
            target = drv._delegate if isinstance(drv, AutoDetectBLEDriver) and drv._delegate is not None else drv
            fn = getattr(target, "rediscover_ports", None)
            if callable(fn):
                await fn()

    def get_status(self) -> Dict[str, Any]:
        return {
            "selected_driver": self.selected_driver_id,
            "active_driver": self.active_driver_id,
            "device_label": self.device_label,
            "connected": self.is_connected,
            "battery": self.battery_level,
            "mode": self.mode,
            "slots": {
                "robot1": self._slot_status("robot1"),
                "robot2": self._slot_status("robot2"),
            },
            "catalog": DRIVER_CATALOG,
        }

    async def start(self) -> None:
        await asyncio.gather(*(drv.start() for drv in self.slots.values()))

    async def shutdown(self) -> None:
        await asyncio.gather(*(drv.shutdown() for drv in self.slots.values()), return_exceptions=True)

    async def switch_driver(
        self,
        new_driver_id: str,
        new_mode: Optional[str] = None,
        slot: str = "robot1",
        ble_address: Optional[str] = None,
        serial_port: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Hot-switch a specific robot slot (robot1 or robot2) without restarting AI-Rover Studio."""
        slot_key = "robot2" if str(slot).strip().lower() in ("robot2", "2", "r2") else "robot1"
        valid_ids = {item["id"] for item in DRIVER_CATALOG}
        target = (new_driver_id or "").strip().lower()
        if target not in valid_ids:
            raise ValueError(f"Unknown hardware driver: {new_driver_id}")

        async with self._switch_lock:
            old = self.slots[slot_key]
            scfg = dict(self._slot_cfgs[slot_key])
            if new_mode in ("tank", "single_diff"):
                scfg["mode"] = new_mode
            if ble_address is not None:
                addr_clean = str(ble_address).strip()
                scfg["ble_address"] = addr_clean
                ble_u = dict(scfg.get("ble_uart") or {})
                ble_u["ble_address"] = addr_clean
                scfg["ble_uart"] = ble_u
                pu = dict(scfg.get("powered_up") or {})
                pu["ble_address"] = addr_clean
                scfg["powered_up"] = pu
            if serial_port is not None:
                port_clean = str(serial_port).strip() or "auto"
                ser = dict(scfg.get("serial") or {})
                ser["port"] = port_clean
                scfg["serial"] = ser
                sp = dict(scfg.get("spike_usb") or {})
                sp["port"] = port_clean
                scfg["spike_usb"] = sp

            scfg["driver"] = target
            self._slot_cfgs[slot_key] = scfg
            self._selected_ids[slot_key] = target

            await old.shutdown()
            new_drv = _instantiate_driver(target, scfg)
            self.slots[slot_key] = new_drv
            await new_drv.start()
            logger.info(
                "Switched %s driver to '%s' (chassis=%s, ble=%s)",
                slot_key,
                target,
                new_drv.mode,
                scfg.get("ble_address", ""),
            )
            return self.get_status()

    async def scan_nearby_devices(self, timeout: float = 4.5, include_unknown: bool = False) -> List[Dict[str, Any]]:
        """Discover nearby Bluetooth LE robotics hubs AND plugged-in USB serial controllers.

        Filters out background consumer beacons (Google Nearby 0xFEF3, Eddystone, keyboards,
        mice, TVs, headphones) by default so kids only see real robotics kits (unless
        include_unknown=True is requested for inspecting an unknown Chinese kit).
        """
        results: List[Dict[str, Any]] = []

        # Known non-robot consumer BLE service UUID prefixes (Google Fast Pair/Nearby, Exposure, Tile, etc.)
        NON_ROBOT_UUID_PREFIXES = (
            "0000fef3-", "0000fe9f-", "0000fd6f-", "0000feaa-", "0000fd5a-",
            "0000fe03-", "0000feed-", "0000febe-", "0000fdaf-", "00001812-",
            "0000180d-", "0000181d-",
        )
        NON_ROBOT_NAME_TAGS = (
            "mx anywhere", "magic keyboard", "openrun", "samsung", "[tv]",
            "airpods", "galaxy", "iphone", "ipad", "yunmai", "luna", "mi band",
            "amazfit", "garmin", "shokz", "jbl", "sony", "bose", "logi",
        )
        ROBOT_NAME_TAGS = (
            "hm-10", "bt05", "jdy", "elegoo", "mbot", "esp32", "rover", "robot",
            "cada", "mould", "mk", "arduino", "microbit", "bbc micro", "motor",
            "smart hub", "wedo", "lpf2", "technic", "spike", "boost", "lego",
        )

        # 1. USB Serial devices (/dev/ttyUSB*, /dev/ttyACM*)
        for port in sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*")):
            results.append(
                {
                    "name": f"USB Controller ({port})",
                    "address": port,
                    "rssi": 0,
                    "transport": "usb",
                    "suggested_driver": "serial",
                    "is_robot": True,
                    "uuids": [],
                }
            )

        # 2. Bluetooth LE scan
        try:
            found = await BleakScanner.discover(timeout=timeout, return_adv=True)
            for addr, (dev, adv) in found.items():
                name = (dev.name or adv.local_name or "").strip()
                name_low = name.lower()
                uuids = [u.lower() for u in (adv.service_uuids or [])]
                sdata_keys = [k.lower() for k in (getattr(adv, "service_data", None) or {}).keys()]
                all_u = sorted(set(uuids + sdata_keys))

                # Skip obvious consumer devices & phone beacons
                if any(tag in name_low for tag in NON_ROBOT_NAME_TAGS):
                    continue
                if any(u.startswith(NON_ROBOT_UUID_PREFIXES) for u in all_u):
                    if not include_unknown:
                        continue

                suggested = "unknown"
                is_robot = False
                if is_wedo_advertisement(dev, adv):
                    suggested = "wedo2"
                    is_robot = True
                elif LWP3_SERVICE_UUID in all_u or any(
                    k in name_low for k in ("technic hub", "move hub", "spike", "lego hub")
                ):
                    suggested = "powered_up"
                    is_robot = True
                elif (
                    HM10_SERVICE_UUID in all_u
                    or NUS_SERVICE_UUID in all_u
                    or any(u.startswith("0000fff0-") for u in all_u)
                    or any(k in name_low for k in ROBOT_NAME_TAGS)
                ):
                    suggested = "ble_uart"
                    is_robot = True
                else:
                    if not include_unknown:
                        continue
                    if not name and not all_u:
                        continue
                    suggested = "ble_uart"

                results.append(
                    {
                        "name": name or f"Unknown BLE ({addr})",
                        "address": addr,
                        "rssi": int(getattr(adv, "rssi", -99) or -99),
                        "transport": "ble",
                        "suggested_driver": suggested,
                        "is_robot": is_robot,
                        "uuids": all_u[:4],
                    }
                )
        except Exception as exc:
            logger.warning("BLE scan error: %s", exc)

        # Sort: USB first, then confirmed LEGO/robotics hubs, then unknown BLE by strongest RSSI
        def _rank(item: Dict[str, Any]) -> tuple[int, int]:
            if item["transport"] == "usb":
                return (0, 0)
            if item.get("is_robot"):
                return (1 if item["suggested_driver"] in ("wedo2", "powered_up") else 2, -item["rssi"])
            return (3, -item["rssi"])

        results.sort(key=_rank)
        return results

    def _resolve_targets(self, target: str = "all") -> List[RoverHardwareDriver]:
        t = str(target or "all").strip().lower()
        if t in ("robot1", "1", "r1"):
            return [self.slots["robot1"]]
        if t in ("robot2", "2", "r2"):
            return [self.slots["robot2"]]
        # "all": command every active slot (excluding disabled 'none' slots)
        active = [
            drv for key, drv in self.slots.items() if self._selected_ids.get(key) != "none"
        ]
        return active or [self.slots["robot1"]]

    # Delegate all motion & LED commands seamlessly across 1 or multiple robots
    async def set_motors(self, left: int, right: int, force: bool = False, target: str = "all") -> None:
        targets = self._resolve_targets(target)
        await asyncio.gather(*(d.set_motors(left, right, force=force) for d in targets))

    async def set_port_motor(self, port: str, power: int, target: str = "all") -> None:
        targets = self._resolve_targets(target)
        await asyncio.gather(*(d.set_port_motor(port, power) for d in targets))

    async def drive_direction(self, direction: str, speed: int = 60, target: str = "all") -> None:
        targets = self._resolve_targets(target)
        await asyncio.gather(*(d.drive_direction(direction, speed) for d in targets))

    async def smooth_stop(self, steps: int = 3, duration: float = 0.15, target: str = "all") -> None:
        targets = self._resolve_targets(target)
        await asyncio.gather(*(d.smooth_stop(steps=steps, duration=duration) for d in targets))

    async def emergency_stop(self, target: str = "all") -> None:
        targets = self._resolve_targets(target)
        await asyncio.gather(*(d.emergency_stop() for d in targets))

    async def set_led(self, color: str, target: str = "all") -> None:
        targets = self._resolve_targets(target)
        await asyncio.gather(*(d.set_led(color) for d in targets))

    async def play_buzzer(self, freq_hz: int = 440, duration_ms: int = 300, target: str = "all") -> None:
        targets = self._resolve_targets(target)
        await asyncio.gather(*(d.play_buzzer(freq_hz, duration_ms) for d in targets))

    def get_sensors(self) -> Dict[str, Any]:
        """Combine live hardware sensors from Robot 1 & Robot 2 (distance, tilt, color, button, ports)."""
        s1 = self.slots["robot1"].get_sensors()
        s2 = self.slots["robot2"].get_sensors()
        merged = dict(s1)
        if merged.get("distance") is None and s2.get("distance") is not None:
            merged["distance"] = s2["distance"]
        if merged.get("tilt_dir") == "flat" and s2.get("tilt_dir") != "flat":
            merged["tilt_x"] = s2["tilt_x"]
            merged["tilt_y"] = s2["tilt_y"]
            merged["tilt_dir"] = s2["tilt_dir"]
        if not merged.get("color") and s2.get("color"):
            merged["color"] = s2["color"]
        merged["button"] = bool(s1.get("button") or s2.get("button"))
        return merged
