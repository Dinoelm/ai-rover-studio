"""End-to-end verification suite for Linux Gamepad commands, speed/turbo, motor scaling, and WeDo I/O parsing.

Run from ai-rover-studio/ using:
    ./.venv/bin/python -m tools.test_gamepad
"""

from __future__ import annotations

import asyncio
import glob
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.drivers.lego_ble import WeDo2Driver
from src.drivers.manager import HardwareManager
from src.gamepad import (
    JS_EVENT_AXIS,
    JS_EVENT_BUTTON,
    JS_EVENT_INIT,
    LinuxGamepadMonitor,
    _read_js_name,
    _read_kernel_btn_map,
)


def _new_mon(speed: int = 55) -> LinuxGamepadMonitor:
    mon = LinuxGamepadMonitor(deadzone=0.22, initial_speed=speed)
    mon._connected = True
    mon._name = "SelfTest Xbox 360 Controller"
    mon._device = "/dev/input/js_test"
    # Neutral triggers (-32767) & sticks (0) via INIT events
    mon.process_js_event(JS_EVENT_AXIS | JS_EVENT_INIT, 2, -32767)
    mon.process_js_event(JS_EVENT_AXIS | JS_EVENT_INIT, 5, -32767)
    for ax in (0, 1, 3, 4, 6, 7):
        mon.process_js_event(JS_EVENT_AXIS | JS_EVENT_INIT, ax, 0)
    return mon


def test_live_device_probe() -> None:
    nodes = sorted(glob.glob("/dev/input/js*"))
    if not nodes:
        print("[SKIP] No /dev/input/js* hardware currently attached (synthetic tests still run).")
        return
    for path in nodes:
        if not os.access(path, os.R_OK):
            print(f"[WARN] Found {path} but not readable by current user.")
            continue
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            name = _read_js_name(path)
            bmap = _read_kernel_btn_map(fd)
        finally:
            os.close(fd)
        print(f"[LIVE] {path}: {name} -> map={bmap}")
        assert "a" in bmap.values() and "b" in bmap.values(), f"Missing A/B in {bmap}"
        assert "lb" in bmap.values() and "rb" in bmap.values(), f"Missing LB/RB in {bmap}"


def test_all_drive_and_speed_commands() -> None:
    mon = _new_mon(speed=55)
    assert mon.snapshot()["speed"] == 55

    # 1. D-pad button drive (buttons 11..14)
    mon.process_js_event(JS_EVENT_BUTTON, 11, 1)  # dpad_up -> forward
    assert mon.compute_drive() == (True, 55, 55), mon.compute_drive()
    mon.process_js_event(JS_EVENT_BUTTON, 11, 0)
    assert mon.compute_drive() == (False, 0, 0)

    mon.process_js_event(JS_EVENT_BUTTON, 12, 1)  # dpad_down -> backward
    assert mon.compute_drive() == (True, -55, -55)
    mon.process_js_event(JS_EVENT_BUTTON, 12, 0)

    mon.process_js_event(JS_EVENT_BUTTON, 13, 1)  # dpad_left -> left spin
    assert mon.compute_drive() == (True, -55, 55)
    mon.process_js_event(JS_EVENT_BUTTON, 13, 0)

    mon.process_js_event(JS_EVENT_BUTTON, 14, 1)  # dpad_right -> right spin
    assert mon.compute_drive() == (True, 55, -55)
    mon.process_js_event(JS_EVENT_BUTTON, 14, 0)
    mon.pop_button_events()

    # 2. D-pad HAT0 axes (6, 7) on wired/other modes
    mon.process_js_event(JS_EVENT_AXIS, 7, -32767)  # hat up
    assert mon.compute_drive() == (True, 55, 55)
    mon.process_js_event(JS_EVENT_AXIS, 7, 32767)   # hat down
    assert mon.compute_drive() == (True, -55, -55)
    mon.process_js_event(JS_EVENT_AXIS, 7, 0)
    mon.process_js_event(JS_EVENT_AXIS, 6, -32767)  # hat left
    assert mon.compute_drive() == (True, -55, 55)
    mon.process_js_event(JS_EVENT_AXIS, 6, 32767)   # hat right
    assert mon.compute_drive() == (True, 55, -55)
    mon.process_js_event(JS_EVENT_AXIS, 6, 0)

    # 3. Analog Left Stick drive (axes 0, 1)
    mon.process_js_event(JS_EVENT_AXIS, 1, -32767)  # Stick Up = forward
    assert mon.compute_drive() == (True, 55, 55)
    mon.process_js_event(JS_EVENT_AXIS, 1, 32767)   # Stick Down = backward
    assert mon.compute_drive() == (True, -55, -55)
    mon.process_js_event(JS_EVENT_AXIS, 1, 0)
    mon.process_js_event(JS_EVENT_AXIS, 0, -32767)  # Stick Left = spin left
    assert mon.compute_drive() == (True, -55, 55)
    mon.process_js_event(JS_EVENT_AXIS, 0, 32767)   # Stick Right = spin right
    assert mon.compute_drive() == (True, 55, -55)
    mon.process_js_event(JS_EVENT_AXIS, 0, 0)

    # 4. RB (btn 5) accelerates: 55 -> 70 -> 85 -> 100 -> 100
    expected_up = [70, 85, 100, 100]
    for exp in expected_up:
        mon.process_js_event(JS_EVENT_BUTTON, 5, 1)
        mon.process_js_event(JS_EVENT_BUTTON, 5, 0)
        assert mon.snapshot()["speed"] == exp, f"Expected RB speed {exp}, got {mon.snapshot()['speed']}"
    mon.process_js_event(JS_EVENT_BUTTON, 11, 1)
    assert mon.compute_drive() == (True, 100, 100), mon.compute_drive()
    mon.process_js_event(JS_EVENT_BUTTON, 11, 0)

    # 5. LB (btn 4) slows down: 100 -> 85 -> 70 -> 55 -> 40 -> 25 -> 25
    for exp in [85, 70, 55, 40, 25, 25]:
        mon.process_js_event(JS_EVENT_BUTTON, 4, 1)
        mon.process_js_event(JS_EVENT_BUTTON, 4, 0)
        assert mon.snapshot()["speed"] == exp, f"Expected LB speed {exp}, got {mon.snapshot()['speed']}"
    mon.set_speed_gear(55)

    # 6. Racing-Game Style Trigger Driving: RT = Gas (alone!), LT = Brake/Reverse (alone!), L-Stick/D-Pad = Steer!
    # 6a. Pull RT alone (no D-pad Up held!) -> rover moves straight forward proportionally
    mon.process_js_event(JS_EVENT_AXIS, 5, 0)  # ~50% RT pull -> ~61% forward
    active, l_rt_mid, r_rt_mid = mon.compute_drive()
    assert active and 55 <= l_rt_mid <= 68 and l_rt_mid == r_rt_mid, (active, l_rt_mid, r_rt_mid)

    mon.process_js_event(JS_EVENT_AXIS, 5, 32767)  # 100% RT pull -> 100% forward!
    assert mon.compute_drive() == (True, 100, 100), mon.compute_drive()
    assert mon.snapshot()["effective_speed"] == 100

    # 6b. Steering WHILE holding RT gas (racing-style arcade steering!)
    mon.process_js_event(JS_EVENT_AXIS, 0, 19660)  # ~50% Left Stick right
    active, l_curve, r_curve = mon.compute_drive()
    assert active and l_curve == 100 and 5 <= r_curve <= 45, (l_curve, r_curve)
    mon.process_js_event(JS_EVENT_AXIS, 0, 32767)  # Full Left Stick right -> sharp right turn
    assert mon.compute_drive() == (True, 100, -60), mon.compute_drive()
    mon.process_js_event(JS_EVENT_AXIS, 0, 0)
    mon.process_js_event(JS_EVENT_BUTTON, 13, 1)   # D-pad Left while full RT -> sharp left turn
    assert mon.compute_drive() == (True, -60, 100), mon.compute_drive()
    mon.process_js_event(JS_EVENT_BUTTON, 13, 0)
    mon.process_js_event(JS_EVENT_AXIS, 5, -32767) # Release RT -> stop

    # 6c. Pull LT alone -> reverse! And steer in reverse
    mon.process_js_event(JS_EVENT_AXIS, 2, 32767)  # 100% LT pull -> -100% reverse
    assert mon.compute_drive() == (True, -100, -100), mon.compute_drive()
    mon.process_js_event(JS_EVENT_AXIS, 0, 32767)  # Steer right while reversing -> (-100, +60)
    assert mon.compute_drive() == (True, -100, 60), mon.compute_drive()
    mon.process_js_event(JS_EVENT_AXIS, 0, 0)
    mon.process_js_event(JS_EVENT_AXIS, 2, -32767)

    # 7. Optional Turbo Nitro button ("y") for D-pad cruise + legacy turbo="rt_btn" does not block RT gas
    mon.set_button_map({"turbo": "y"})
    mon.process_js_event(JS_EVENT_BUTTON, 11, 1)
    mon.process_js_event(JS_EVENT_BUTTON, 3, 1)  # Y boost
    assert mon.compute_drive() == (True, 100, 100)
    mon.process_js_event(JS_EVENT_BUTTON, 3, 0)
    mon.process_js_event(JS_EVENT_BUTTON, 11, 0)

    mon.set_button_map({"turbo": "rt_btn"})
    mon.process_js_event(JS_EVENT_AXIS, 5, 32767)  # Full RT still drives forward 100% even with legacy map!
    assert mon.compute_drive() == (True, 100, 100)
    mon.process_js_event(JS_EVENT_AXIS, 5, -32767)
    mon.set_button_map({"turbo": ""})
    mon.pop_button_events()

    # 8. Face buttons + Start + Back + Stick clicks + Thumbstick virtual events
    btn_checks = [
        (0, "a", "sound_1"),
        (1, "b", "stop"),
        (2, "x", "sound_2"),
        (3, "y", "led_cycle"),
        (7, "start", "run_toggle"),
    ]
    for bidx, expected_btn, expected_act in btn_checks:
        mon.process_js_event(JS_EVENT_BUTTON, bidx, 1)
        mon.process_js_event(JS_EVENT_BUTTON, bidx, 0)
        evs = mon.pop_button_events()
        assert evs == [expected_btn], (expected_btn, evs)
        assert expected_act in mon.get_action_for_button(expected_btn)

    # Left-stick custom direction event + Right-stick Robot 2 + Turbo
    mon.process_js_event(JS_EVENT_AXIS, 4, -32767)  # Right stick Up -> r2 A fwd (+55)
    assert mon.compute_robot2_drive() == (True, 55, 0), mon.compute_robot2_drive()
    mon.process_js_event(JS_EVENT_AXIS, 5, 32767)   # Full RT while operating Robot 2 -> +100
    assert mon.compute_robot2_drive() == (True, 100, 0), mon.compute_robot2_drive()
    mon.process_js_event(JS_EVENT_AXIS, 5, -32767)
    mon.process_js_event(JS_EVENT_AXIS, 4, 0)
    mon.process_js_event(JS_EVENT_AXIS, 3, 32767)   # Right stick Right -> r2 B +55
    assert mon.compute_robot2_drive() == (True, 0, 55), mon.compute_robot2_drive()
    mon.process_js_event(JS_EVENT_AXIS, 3, 0)

    # Remapped Robot 2 buttons
    mon.set_button_map({"r2_a_fwd": "rs_up", "r2_b_rev": "rs_left"})
    mon.process_js_event(JS_EVENT_AXIS, 4, -32767)
    assert mon.compute_robot2_drive() == (True, 55, 0)
    mon.process_js_event(JS_EVENT_AXIS, 4, 0)
    mon.process_js_event(JS_EVENT_AXIS, 3, -32767)
    assert mon.compute_robot2_drive() == (True, 0, -55)
    mon.process_js_event(JS_EVENT_AXIS, 3, 0)


async def test_hardware_full_power_and_rate() -> None:
    hw = HardwareManager(
        {
            "driver": "sim",
            "mode": "tank",
            "invert_left": False,
            "invert_right": True,
            "max_power": 100,
            "min_power": 22,
        },
        force_sim=True,
    )
    await hw.start()
    try:
        # 55% followed immediately (<35ms!) by 100% turbo with force=True
        await hw.set_motors(55, 55, force=True)
        assert hw.left_power == 55 and hw.right_power == 55
        await hw.set_motors(100, 100, force=True)
        assert hw.left_power == 100 and hw.right_power == 100, (hw.left_power, hw.right_power)
        assert hw.driver.shape_power(100, False) == 100
        assert hw.driver.shape_power(100, True) == -100
    finally:
        await hw.shutdown()


def test_wedo_attached_io_formats() -> None:
    drv = WeDo2Driver({"mode": "tank"})
    # 4-byte LEGO WeDo 2.0 motor attach on Port 1 & Port 2
    drv._handle_attached_io(bytes([0x01, 0x01, 0x00, 0x01]))
    drv._handle_attached_io(bytes([0x02, 0x01, 0x00, 0x02]))
    assert drv.sensors["ports"] == {"1": "motor", "2": "motor"}, drv.sensors["ports"]
    # Detach Port 2
    drv._handle_attached_io(bytes([0x02, 0x00]))
    assert drv.sensors["ports"] == {"1": "motor"}
    # 2-byte compact clone motor attach on Port 2
    drv._handle_attached_io(bytes([0x02, 0x01]))
    assert drv.sensors["ports"]["2"] == "motor"
    # 3-byte clone tilt attach on Port 1
    drv._handle_attached_io(bytes([0x01, 0x01, 0x22]))
    assert drv.sensors["ports"]["1"] == "tilt"
    # 6-byte LWP3 Attached I/O distance attach on Port 2
    drv._handle_attached_io(bytes([0x06, 0x00, 0x04, 0x02, 0x01, 0x23]))
    assert drv.sensors["ports"]["2"] == "distance"

    # Also verify GatttoolWeDoTransport parses BOTH Notification AND Indication lines
    from src.drivers.lego_ble import GatttoolWeDoTransport

    received = []
    tr = GatttoolWeDoTransport("00:00:00:00:00:00", on_notify=lambda h, d: received.append((h, d)))
    tr._handle_chunk("Notification handle = 0x0015 value: 01 01 00 01 \n")
    tr._handle_chunk("Indication   handle = 0x0015 value: 02 01 00 02 \n")
    assert received == [
        (0x0015, bytes([0x01, 0x01, 0x00, 0x01])),
        (0x0015, bytes([0x02, 0x01, 0x00, 0x02])),
    ], received

    # Also simulate 'sav' clone hub behavior: internal ports 3/4 present, passive P1/P2 motors auto-exposed
    clone = WeDo2Driver({"mode": "tank"})
    clone._connected = True
    clone._client = type("DummyClient", (), {"is_connected": True})()
    clone._handle_attached_io(bytes([0x03, 0x01, 0x00, 0x15]))  # current
    clone._handle_attached_io(bytes([0x04, 0x01, 0x00, 0x14]))  # voltage
    clone._sync_passive_motor_ports()
    assert clone.sensors["ports"].get("1") == "motor" and clone.sensors["ports"].get("2") == "motor", clone.sensors["ports"]
    clone.mode = "single_diff"
    clone._sync_passive_motor_ports(rebuild=True)
    assert clone.sensors["ports"].get("1") == "motor" and "2" not in clone.sensors["ports"], clone.sensors["ports"]
    # Real sensor attaching on Port 1 replaces passive motor fallback immediately
    clone._handle_attached_io(bytes([0x01, 0x01, 0x00, 0x23]))
    assert clone.sensors["ports"]["1"] == "distance", clone.sensors["ports"]

    # Verify snapshot never confuses laptop/mouse batteries with Xbox 360 USB RX
    snap = _new_mon(55).snapshot()
    assert snap["battery"] is None and snap["battery_source"] in ("usb_rx", ""), snap

    # Verify voltage & current sensor decode in WeDo2Driver
    drv._handle_attached_io(bytes([0x04, 0x01, 0x00, 0x14]))  # voltage on port 4
    drv._handle_sensor_value(bytes([0x00, 0x04, 0xE8, 0x0F]))  # 4072 mV = 4.07V
    assert drv.sensors.get("voltage_v") == 4.07, drv.sensors
    drv._handle_attached_io(bytes([0x03, 0x01, 0x00, 0x15]))  # current on port 3
    drv._handle_sensor_value(bytes([0x00, 0x03, 0x78, 0x00]))  # 120 mA
    assert drv.sensors.get("current_ma") == 120, drv.sensors

    import yaml

    cfg_path = PROJECT_ROOT / "config.yaml"
    if not cfg_path.exists():
        cfg_path = PROJECT_ROOT / "config.example.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    assert int(cfg["hardware"]["max_power"]) == 100, cfg["hardware"]["max_power"]


def test_persistent_user_data_migration() -> None:
    import tempfile
    from src.custom_ai import CustomAIEngine
    from src.main import resolve_user_data_root
    from src.sound_library import SoundLibrary

    with tempfile.TemporaryDirectory() as tmp:
        tmp_p = Path(tmp)
        repo_dir = tmp_p / "repo"
        data_dir = tmp_p / "persistent_data"
        (repo_dir / "custom_ai" / "dataset" / "my_cat").mkdir(parents=True)
        (repo_dir / "custom_ai" / "sounds").mkdir(parents=True)
        (repo_dir / "photos").mkdir(parents=True)
        (repo_dir / "projects").mkdir(parents=True)
        (repo_dir / "custom_ai" / "dataset" / "my_cat" / "01.jpg").write_bytes(b"img")
        (repo_dir / "custom_ai" / "sounds" / "meow.wav").write_bytes(b"RIFF")
        (repo_dir / "photos" / "snap.jpg").write_bytes(b"jpg")
        (repo_dir / "projects" / "autosave.json").write_text("{}", encoding="utf-8")

        old_env = os.environ.get("AI_ROVER_DATA_DIR")
        os.environ["AI_ROVER_DATA_DIR"] = str(data_dir)
        try:
            resolved = resolve_user_data_root(repo_dir)
            assert resolved == data_dir
            assert (data_dir / "custom_ai" / "dataset" / "my_cat" / "01.jpg").exists()
            assert (data_dir / "custom_ai" / "sounds" / "meow.wav").exists()
            assert (data_dir / "photos" / "snap.jpg").exists()
            assert (data_dir / "projects" / "autosave.json").exists()

            # Verify fresh re-cloned repo (without user files) still sees persisted sounds & datasets!
            fresh_repo = tmp_p / "fresh_repo"
            fresh_repo.mkdir()
            resolved2 = resolve_user_data_root(fresh_repo)
            ai = CustomAIEngine(fresh_repo, device="cpu", data_root=resolved2)
            snd = SoundLibrary(fresh_repo, data_root=resolved2)
            assert (ai.dataset_dir / "my_cat" / "01.jpg").exists()
            assert "meow" in snd.sound_names(), snd.sound_names()
        finally:
            if old_env is None:
                os.environ.pop("AI_ROVER_DATA_DIR", None)
            else:
                os.environ["AI_ROVER_DATA_DIR"] = old_env


def main() -> int:
    test_live_device_probe()
    test_all_drive_and_speed_commands()
    asyncio.run(test_hardware_full_power_and_rate())
    test_wedo_attached_io_formats()
    test_persistent_user_data_migration()
    print("[PASS] All gamepad commands, RT/RB 100% turbo, hardware scaling, WeDo I/O, and persistent data tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
