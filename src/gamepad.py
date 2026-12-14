"""Zero-dependency Linux Gamepad / Joystick driver (/dev/input/js*).

Supports Microsoft Xbox 360 Wireless Receiver (xpad), Xbox One/Series, PlayStation,
Logitech F310/F710, and generic USB/Bluetooth gamepads out of the box on Ubuntu —
with hot-plugging, analog deadzone filtering, arcade-tank motor mixing, and
button edge events for AI-Rover Studio and Scratch blocks.
"""

from __future__ import annotations

import fcntl
import glob
import logging
import os
import select
import struct
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("rover.gamepad")

# Linux joystick API event format & ioctl to read exact kernel BTN_* codes
JS_EVENT_FORMAT = "<IhBB"
JS_EVENT_SIZE = struct.calcsize(JS_EVENT_FORMAT)
JS_EVENT_BUTTON = 0x01
JS_EVENT_AXIS = 0x02
JS_EVENT_INIT = 0x80
JSIOCGBUTTONS = 0x80016A12
JSIOCGBTNMAP = 0x84006A34
JSIOCGBTNMAP_COMPACT = 0x80406A34

# Linux input-event-codes.h BTN_* -> canonical Studio button names
LINUX_BTN_CODE_NAMES = {
    0x130: "a",          # BTN_SOUTH / A / Cross
    0x131: "b",          # BTN_EAST  / B / Circle
    0x133: "x",          # BTN_NORTH / X / Square
    0x134: "y",          # BTN_WEST  / Y / Triangle
    0x136: "lb",         # BTN_TL
    0x137: "rb",         # BTN_TR
    0x138: "lt_btn",     # BTN_TL2
    0x139: "rt_btn",     # BTN_TR2
    0x13A: "back",       # BTN_SELECT
    0x13B: "start",      # BTN_START
    0x13C: "guide",      # BTN_MODE (Xbox button)
    0x13D: "ls",         # BTN_THUMBL (Left stick click)
    0x13E: "rs",         # BTN_THUMBR (Right stick click)
    0x220: "dpad_up",    # BTN_DPAD_UP
    0x221: "dpad_down",  # BTN_DPAD_DOWN
    0x222: "dpad_left",  # BTN_DPAD_LEFT
    0x223: "dpad_right", # BTN_DPAD_RIGHT
    0x2C0: "dpad_left",  # BTN_TRIGGER_HAPPY1 (older xpad fallback)
    0x2C1: "dpad_right", # BTN_TRIGGER_HAPPY2
    0x2C2: "dpad_up",    # BTN_TRIGGER_HAPPY3
    0x2C3: "dpad_down",  # BTN_TRIGGER_HAPPY4
}

# Fallback Linux xpad (Microsoft Xbox 360 Wireless Receiver) index map
BUTTON_MAP = {
    0: "a",
    1: "b",
    2: "x",
    3: "y",
    4: "lb",
    5: "rb",
    6: "back",
    7: "start",
    8: "guide",
    9: "ls",
    10: "rs",
    11: "dpad_up",
    12: "dpad_down",
    13: "dpad_left",
    14: "dpad_right",
}


def _read_kernel_btn_map(fd: int) -> Dict[int, str]:
    """Query Linux joydev JSIOCGBTNMAP so D-pad & face buttons match kernel BTN_* codes exactly."""
    bmap = dict(BUTTON_MAP)
    try:
        n_buf = bytearray(1)
        fcntl.ioctl(fd, JSIOCGBUTTONS, n_buf)
        n_btns = int(n_buf[0])
        if 1 <= n_btns <= 64:
            # KEY_MAX - BTN_MISC + 1 = 512 uint16 entries (1024 bytes) for JSIOCGBTNMAP
            raw_map = bytearray(512 * 2)
            try:
                fcntl.ioctl(fd, JSIOCGBTNMAP, raw_map)
            except OSError:
                fcntl.ioctl(fd, JSIOCGBTNMAP_COMPACT, raw_map)
            codes = struct.unpack(f"<{n_btns}H", raw_map[: n_btns * 2])
            for idx, code in enumerate(codes):
                bmap[idx] = LINUX_BTN_CODE_NAMES.get(code, f"btn{idx}")
    except Exception as exc:
        logger.debug("Using fallback Xbox 360 button map (%s)", exc)
    return bmap


def _read_js_name(dev_path: str) -> str:
    js_node = Path(dev_path).name  # e.g. js0
    sys_name = Path("/sys/class/input") / js_node / "device" / "name"
    try:
        if sys_name.exists():
            name = sys_name.read_text(encoding="utf-8", errors="ignore").strip()
            if name:
                return name
    except Exception:
        pass
    return f"Gamepad ({js_node})"


def _apply_deadzone(raw_val: int, deadzone: float = 0.16) -> int:
    """Normalize int16 (-32767..32767) to -100..100 with smooth deadzone rescaling."""
    norm = max(-1.0, min(1.0, float(raw_val) / 32767.0))
    if abs(norm) < deadzone:
        return 0
    scaled = (abs(norm) - deadzone) / (1.0 - deadzone)
    return int(round(scaled * 100.0 * (1.0 if norm > 0 else -1.0)))


def _trigger_percent(raw_val: int) -> int:
    """Normalize Linux xpad trigger (-32767=released .. +32767=pressed) to 0..100."""
    norm = (float(raw_val) + 32767.0) / 65534.0
    pct = int(round(max(0.0, min(1.0, norm)) * 100.0))
    return 0 if pct < 6 else pct


class LinuxGamepadMonitor:
    """Background hot-plug reader for /dev/input/js* gamepads."""

    def __init__(self, deadzone: float = 0.22, initial_speed: int = 55) -> None:
        self.deadzone = float(deadzone)
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._connected: bool = False
        self._name: str = ""
        self._device: str = ""
        self._axes: Dict[int, int] = {}
        self._active_btn_map: Dict[int, str] = dict(BUTTON_MAP)
        self._buttons: Dict[str, bool] = {v: False for v in BUTTON_MAP.values()}
        self._virtual_buttons: Dict[str, bool] = {
            "dpad_up": False,
            "dpad_down": False,
            "dpad_left": False,
            "dpad_right": False,
            "lt_btn": False,
            "rt_btn": False,
            "ls_up": False,
            "ls_down": False,
            "ls_left": False,
            "ls_right": False,
            "rs_up": False,
            "rs_down": False,
            "rs_left": False,
            "rs_right": False,
        }
        self._speed_gear: int = max(25, min(100, int(initial_speed)))
        self._button_map: Dict[str, str] = {
            "forward": "dpad_up",
            "backward": "dpad_down",
            "left": "dpad_left",
            "right": "dpad_right",
            "stop": "b",
            "speed_down": "lb",
            "speed_up": "rb",
            "turbo": "",
            "sound_1": "a",
            "sound_2": "x",
            "sound_3": "",
            "sound_4": "",
            "led_cycle": "y",
            "take_photo": "",
            "run_toggle": "start",
            "r2_a_fwd": "",
            "r2_a_rev": "",
            "r2_b_fwd": "",
            "r2_b_rev": "",
        }
        self._stick_drive_enabled: bool = True
        self._right_stick_r2_enabled: bool = True
        self._events: List[str] = []
        self._last_activity: float = 0.0
        self._battery: Optional[int] = None
        self._battery_status: str = ""
        self._last_bat_poll: float = 0.0

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop,
            name="LinuxGamepadMonitor",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None

    def set_speed_gear(self, speed: int) -> int:
        with self._lock:
            self._speed_gear = max(25, min(100, int(speed)))
            return self._speed_gear

    def set_button_map(
        self,
        mapping: Dict[str, Any],
        stick_drive: Optional[bool] = None,
        right_stick_r2: Optional[bool] = None,
    ) -> None:
        """Apply custom button bindings sent from AI-Rover Studio."""
        with self._lock:
            if isinstance(mapping, dict):
                for action, btn in mapping.items():
                    self._button_map[str(action)] = str(btn or "").strip().lower()
            if stick_drive is not None:
                self._stick_drive_enabled = bool(stick_drive)
            if right_stick_r2 is not None:
                self._right_stick_r2_enabled = bool(right_stick_r2)

    def get_action_for_button(self, bname: str) -> List[str]:
        """Return action names currently bound to this button."""
        target = str(bname or "").strip().lower()
        with self._lock:
            return [act for act, btn in self._button_map.items() if btn == target]

    def _compute_speed_cap_locked(self) -> Tuple[int, bool]:
        """Return effective drive speed (25..100) and whether Turbo/Trigger boost is engaged."""
        turbo_btn = self._button_map.get("turbo", "")
        rt = _trigger_percent(self._axes.get(5, -32767))
        lt = _trigger_percent(self._axes.get(2, -32767))
        speed_cap = self._speed_gear
        turbo_active = False

        # Racing-style analog triggers drive directly from 22..100%
        if self._trigger_drive_active_locked("rt_btn") and rt > 0:
            rt_cap = min(100, int(round(22.0 + 78.0 * (rt / 100.0))))
            speed_cap = max(speed_cap, rt_cap)
            turbo_active = rt >= 80
        elif self._trigger_drive_active_locked("lt_btn") and lt > 0:
            lt_cap = min(100, int(round(22.0 + 78.0 * (lt / 100.0))))
            speed_cap = max(speed_cap, lt_cap)
            turbo_active = lt >= 80

        if turbo_btn == "rt_btn" and (rt > 10 or self._is_btn_held_locked("rt_btn")):
            speed_cap = min(100, int(round(self._speed_gear + (100 - self._speed_gear) * (max(rt, 100 if self._is_btn_held_locked("rt_btn") else 0) / 100.0))))
            turbo_active = True
        elif turbo_btn == "lt_btn" and (lt > 10 or self._is_btn_held_locked("lt_btn")):
            speed_cap = min(100, int(round(self._speed_gear + (100 - self._speed_gear) * (max(lt, 100 if self._is_btn_held_locked("lt_btn") else 0) / 100.0))))
            turbo_active = True
        elif turbo_btn and self._is_btn_held_locked(turbo_btn):
            speed_cap = 100
            turbo_active = True

        return speed_cap, turbo_active

    def _trigger_drive_active_locked(self, trig_btn: str) -> bool:
        """Use RT/LT as racing-style analog Gas/Reverse unless explicitly mapped to another non-drive action."""
        drive_like = {"", "turbo", "forward", "backward"}
        for act, bound in self._button_map.items():
            if bound == trig_btn and act not in drive_like:
                return False
        return True

    def _on_button_edge_locked(self, bname: str) -> None:
        self._last_activity = time.monotonic()
        if self._button_map.get("speed_down") == bname:
            self._speed_gear = max(25, self._speed_gear - 15)
        elif self._button_map.get("speed_up") == bname:
            self._speed_gear = min(100, self._speed_gear + 15)
        self._events.append(bname)

    def process_js_event(self, ev_type: int, number: int, value: int) -> None:
        """Process one raw Linux joystick event (used by live reader and unit self-tests)."""
        is_init = bool(ev_type & JS_EVENT_INIT)
        base_type = ev_type & ~JS_EVENT_INIT

        with self._lock:
            if base_type == JS_EVENT_AXIS:
                self._axes[number] = int(value)
                # Generate virtual button edges for BOTH Thumbsticks (axes 0,1,3,4),
                # Triggers (axes 2,5), and D-pad axes (axes 6,7)
                v_updates: List[Tuple[str, bool]] = []
                if number == 0:
                    v_updates = [("ls_left", value < -17500), ("ls_right", value > 17500)]
                elif number == 1:
                    v_updates = [("ls_up", value < -17500), ("ls_down", value > 17500)]
                elif number == 3:
                    v_updates = [("rs_left", value < -17500), ("rs_right", value > 17500)]
                elif number == 4:
                    v_updates = [("rs_up", value < -17500), ("rs_down", value > 17500)]
                elif number == 6:
                    v_updates = [("dpad_left", value < -16000), ("dpad_right", value > 16000)]
                elif number == 7:
                    v_updates = [("dpad_up", value < -16000), ("dpad_down", value > 16000)]
                elif number == 2:
                    v_updates = [("lt_btn", _trigger_percent(value) > 55)]
                elif number == 5:
                    v_updates = [("rt_btn", _trigger_percent(value) > 55)]

                for vname, vpressed in v_updates:
                    was_v = self._virtual_buttons.get(vname, False)
                    self._virtual_buttons[vname] = vpressed
                    if not is_init and vpressed and not was_v:
                        self._on_button_edge_locked(vname)
                if not is_init:
                    self._last_activity = time.monotonic()
            elif base_type == JS_EVENT_BUTTON:
                bname = self._active_btn_map.get(number, f"btn{number}")
                pressed = bool(value)
                was_pressed = self._buttons.get(bname, False)
                self._buttons[bname] = pressed
                if not is_init and pressed and not was_pressed:
                    self._on_button_edge_locked(bname)

    def _is_btn_held_locked(self, bname: str) -> bool:
        if not bname:
            return False
        return bool(self._buttons.get(bname, False) or self._virtual_buttons.get(bname, False))

    def pop_button_events(self) -> List[str]:
        """Return and clear newly pressed button names since the last poll."""
        with self._lock:
            if not self._events:
                return []
            ev = list(self._events)
            self._events.clear()
            return ev

    def compute_drive(self) -> Tuple[bool, int, int]:
        """Compute proportional racing-game style trigger + steering (left, right) powers (-100..100).

        - RT (Right Trigger) = Smooth analog forward gas (22%..100%)
        - LT (Left Trigger)  = Smooth analog reverse/brake (-22%..-100%)
        - Left Stick / D-pad Left-Right = Steer smoothly while moving, or spin in place
        - D-pad Up/Down & Left Stick Y also work as classic cruise drive (at speed_gear)
        Returns (is_active, left_power, right_power).
        """
        with self._lock:
            if not self._connected:
                return False, 0, 0

            # If the user explicitly mapped Left Stick directions (ls_up/down/left/right) to custom
            # bindings, let the custom button map drive instead of double-mixing analog Left Stick
            ls_custom_used = any(
                str(btn).startswith("ls_") for btn in self._button_map.values()
            )
            lx = _apply_deadzone(self._axes.get(0, 0), self.deadzone) if (self._stick_drive_enabled and not ls_custom_used) else 0
            ly = -_apply_deadzone(self._axes.get(1, 0), self.deadzone) if (self._stick_drive_enabled and not ls_custom_used) else 0

            # Digital drive from whichever buttons the user mapped to forward/backward/left/right
            dx = 0
            dy = 0
            if self._is_btn_held_locked(self._button_map.get("left", "dpad_left")):
                dx -= 1
            if self._is_btn_held_locked(self._button_map.get("right", "dpad_right")):
                dx += 1
            if self._is_btn_held_locked(self._button_map.get("forward", "dpad_up")):
                dy += 1
            if self._is_btn_held_locked(self._button_map.get("backward", "dpad_down")):
                dy -= 1

            # Racing-style triggers: analog Gas (RT) and Reverse/Brake (LT)
            rt = _trigger_percent(self._axes.get(5, -32767)) if self._trigger_drive_active_locked("rt_btn") else 0
            lt = _trigger_percent(self._axes.get(2, -32767)) if self._trigger_drive_active_locked("lt_btn") else 0
            trig_fwd = ((22.0 + 78.0 * (rt / 100.0)) / 100.0) if rt > 0 else 0.0
            trig_rev = ((22.0 + 78.0 * (lt / 100.0)) / 100.0) if lt > 0 else 0.0
            trig_throttle = trig_fwd - trig_rev

            speed_cap, _turbo_active = self._compute_speed_cap_locked()
            turbo_btn = self._button_map.get("turbo", "")
            digital_turbo = bool(turbo_btn and self._is_btn_held_locked(turbo_btn))
            cruise_cap = 100 if digital_turbo else self._speed_gear

            # Steering always comes from Left Stick X or D-pad Left/Right
            steer = float(dx) if dx != 0 else (lx / 100.0 if lx != 0 else 0.0)

            if abs(trig_throttle) > 0.01:
                throttle = trig_throttle
                motor_scale = 100.0
            elif dy != 0:
                throttle = float(dy)
                motor_scale = float(cruise_cap)
            elif ly != 0:
                throttle = ly / 100.0
                motor_scale = float(cruise_cap)
            elif steer != 0.0:
                # Zero throttle + steering = crisp tank spin in place
                left = max(-1.0, min(1.0, steer)) * float(cruise_cap)
                right = max(-1.0, min(1.0, -steer)) * float(cruise_cap)
                return True, int(round(left)), int(round(right))
            else:
                return False, 0, 0

            # Smooth arcade car differential steering while moving forward or backward
            abs_t = min(1.0, abs(throttle))
            sign_t = 1.0 if throttle >= 0 else -1.0
            if steer == 0.0:
                raw_l = sign_t * abs_t
                raw_r = sign_t * abs_t
            else:
                turn_factor = max(-1.0, min(1.0, 1.0 - 1.6 * abs(steer)))
                if steer > 0:
                    raw_l = sign_t * abs_t
                    raw_r = sign_t * abs_t * turn_factor
                else:
                    raw_l = sign_t * abs_t * turn_factor
                    raw_r = sign_t * abs_t

            left = max(-1.0, min(1.0, raw_l)) * motor_scale
            right = max(-1.0, min(1.0, raw_r)) * motor_scale
            return True, int(round(left)), int(round(right))

    def compute_robot2_drive(self) -> Tuple[bool, int, int]:
        """Compute independent simultaneous motor commands for Robot 2 (e.g. crane / lift / claw).

        Driven by Right Stick (ry -> Motor A lift, rx -> Motor B turret/claw) AND/OR
        dedicated remapped buttons (r2_a_fwd, r2_a_rev, r2_b_fwd, r2_b_rev).
        """
        with self._lock:
            if not self._connected:
                return False, 0, 0

            speed_cap, _turbo_active = self._compute_speed_cap_locked()
            a_val = 0.0
            b_val = 0.0

            rs_custom_used = any(
                str(btn).startswith("rs_") for btn in self._button_map.values()
            )
            if self._right_stick_r2_enabled and not rs_custom_used:
                rx = _apply_deadzone(self._axes.get(3, 0), self.deadzone)
                ry = -_apply_deadzone(self._axes.get(4, 0), self.deadzone)
                a_val = ry / 100.0
                b_val = rx / 100.0

            if self._is_btn_held_locked(self._button_map.get("r2_a_fwd", "")):
                a_val = 1.0
            elif self._is_btn_held_locked(self._button_map.get("r2_a_rev", "")):
                a_val = -1.0

            if self._is_btn_held_locked(self._button_map.get("r2_b_fwd", "")):
                b_val = 1.0
            elif self._is_btn_held_locked(self._button_map.get("r2_b_rev", "")):
                b_val = -1.0

            if a_val == 0.0 and b_val == 0.0:
                return False, 0, 0
            return True, int(round(a_val * speed_cap)), int(round(b_val * speed_cap))

    def _poll_gamepad_battery_locked(self) -> Tuple[Optional[int], str]:
        """Read controller battery % from Linux sysfs /sys/class/power_supply if exposed by hardware."""
        now = time.monotonic()
        if (now - self._last_bat_poll) < 10.0 and self._last_bat_poll > 0.0:
            return self._battery, self._battery_status
        self._last_bat_poll = now

        if not self._connected:
            self._battery = None
            self._battery_status = ""
            return None, ""

        ps_root = Path("/sys/class/power_supply")
        if not ps_root.exists():
            return None, "usb_rx"

        js_dev_real = ""
        if self._device:
            try:
                js_dev_real = os.path.realpath(str(Path("/sys/class/input") / Path(self._device).name / "device"))
            except OSError:
                js_dev_real = ""

        level_map = {"full": 100, "high": 75, "normal": 50, "low": 25, "critical": 10}
        gamepad_tokens = ("xbox", "xone", "xpad", "sony", "playstation", "dualshock", "dualsense", "nintendo", "switch", "joycon", "procon", "gamepad")

        for entry in sorted(ps_root.iterdir()):
            name_low = entry.name.lower()
            try:
                dev_link = os.path.realpath(str(entry / "device")) if (entry / "device").exists() else ""
            except OSError:
                dev_link = ""

            matched_ancestor = bool(js_dev_real and dev_link and (js_dev_real.startswith(dev_link) or dev_link.startswith(js_dev_real)))
            matched_token = any(tok in name_low for tok in gamepad_tokens)
            if not (matched_ancestor or matched_token):
                continue

            cap_val: Optional[int] = None
            cap_file = entry / "capacity"
            lvl_file = entry / "capacity_level"
            if cap_file.exists():
                try:
                    cap_val = max(0, min(100, int(cap_file.read_text(encoding="utf-8", errors="ignore").strip())))
                except ValueError:
                    cap_val = None
            if cap_val is None and lvl_file.exists():
                lvl_txt = lvl_file.read_text(encoding="utf-8", errors="ignore").strip().lower()
                cap_val = level_map.get(lvl_txt)
            if cap_val is not None:
                stat_txt = ""
                st_file = entry / "status"
                if st_file.exists():
                    stat_txt = st_file.read_text(encoding="utf-8", errors="ignore").strip().lower()
                self._battery = cap_val
                self._battery_status = stat_txt or "discharging"
                return self._battery, self._battery_status

        self._battery = None
        self._battery_status = "usb_rx"
        return None, "usb_rx"

    def snapshot(self) -> Dict[str, Any]:
        """Serializable gamepad telemetry for WebSocket -> Studio & Scratch blocks."""
        with self._lock:
            lx = _apply_deadzone(self._axes.get(0, 0), self.deadzone)
            ly = -_apply_deadzone(self._axes.get(1, 0), self.deadzone)
            rx = _apply_deadzone(self._axes.get(3, 0), self.deadzone)
            ry = -_apply_deadzone(self._axes.get(4, 0), self.deadzone)
            lt = _trigger_percent(self._axes.get(2, -32767))
            rt = _trigger_percent(self._axes.get(5, -32767))

            btns = dict(self._buttons)
            for vk, vv in self._virtual_buttons.items():
                if vv:
                    btns[vk] = True

            eff_speed, turbo_active = self._compute_speed_cap_locked()
            bat_pct, bat_src = self._poll_gamepad_battery_locked() if self._connected else (None, "")
            pressed_list = [k for k, v in btns.items() if v]
            return {
                "connected": self._connected,
                "name": self._name,
                "device": self._device,
                "lx": lx,
                "ly": ly,
                "rx": rx,
                "ry": ry,
                "lt": lt,
                "rt": rt,
                "speed": self._speed_gear,
                "effective_speed": eff_speed,
                "turbo": turbo_active,
                "battery": bat_pct,
                "battery_source": bat_src,
                "buttons": pressed_list,
            }

    def _find_js_device(self) -> Optional[str]:
        candidates = sorted(glob.glob("/dev/input/js*"))
        for path in candidates:
            if os.access(path, os.R_OK):
                return path
        return None

    def _reset_state(self) -> None:
        with self._lock:
            self._connected = False
            self._name = ""
            self._device = ""
            self._axes.clear()
            for k in self._buttons:
                self._buttons[k] = False

    def _loop(self) -> None:
        fd: Optional[int] = None
        while not self._stop_event.is_set():
            if fd is None:
                path = self._find_js_device()
                if not path:
                    self._stop_event.wait(1.0)
                    continue
                try:
                    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                    name = _read_js_name(path)
                    kmap = _read_kernel_btn_map(fd)
                    with self._lock:
                        self._connected = True
                        self._name = name
                        self._device = path
                        self._active_btn_map = kmap
                        self._axes.clear()
                        for k in self._buttons:
                            self._buttons[k] = False
                        for k in self._virtual_buttons:
                            self._virtual_buttons[k] = False
                    logger.info("Gamepad connected: %s (%s) [dpad=%s/%s/%s/%s]", name, path, kmap.get(11), kmap.get(12), kmap.get(13), kmap.get(14))
                except OSError as exc:
                    logger.debug("Could not open gamepad %s: %s", path, exc)
                    fd = None
                    self._stop_event.wait(1.5)
                    continue

            try:
                ready, _, _ = select.select([fd], [], [], 0.25)
                if not ready:
                    continue
                raw = os.read(fd, JS_EVENT_SIZE)
                if len(raw) < JS_EVENT_SIZE:
                    raise OSError("Gamepad device closed")
                _ts, value, ev_type, number = struct.unpack(JS_EVENT_FORMAT, raw)
                self.process_js_event(ev_type, number, value)
            except BlockingIOError:
                continue
            except OSError:
                logger.info("Gamepad disconnected (%s)", self._name or self._device)
                try:
                    if fd is not None:
                        os.close(fd)
                except OSError:
                    pass
                fd = None
                self._reset_state()
                self._stop_event.wait(1.0)

        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        self._reset_state()
