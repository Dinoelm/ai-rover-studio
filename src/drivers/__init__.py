"""Universal Hardware Abstraction Layer for AI-Rover Studio.

Supports LEGO WeDo 2.0, LEGO Powered Up / Technic / BOOST / SPIKE (LWP3.0 BLE),
LEGO SPIKE Prime/Essential (USB Serial REPL), Chinese BLE UART kits (HM-10/JDY-08/NUS),
Arduino/ESP32/micro:bit USB Serial kits, Wi-Fi HTTP robots, and Simulator mode.
"""

from .base import RoverHardwareDriver, clamp_power, to_signed_byte
from .manager import DRIVER_CATALOG, HardwareManager

__all__ = [
    "RoverHardwareDriver",
    "HardwareManager",
    "DRIVER_CATALOG",
    "clamp_power",
    "to_signed_byte",
]
