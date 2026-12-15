"""Main entry point for the AI-Rover on LEGO WeDo 2.0 software stack.

Threading architecture (deadlock-free on Ubuntu/GTK/Qt):
  - Main thread: computer vision loop (YOLO11n + QR), OpenCV HUD rendering, keyboard input.
  - VideoGrabber thread: continuous MJPEG capture with frame-buffer flushing.
  - Background asyncio thread: LEGO WeDo 2.0 BLE driver (bleak) + TurboWarp WebSocket/HTTP bridge.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import shutil
import signal
import socket
import sys
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
import yaml

from .camera import VideoGrabber
from .custom_ai import CustomAIEngine
from .drivers import HardwareManager
from .gamepad import LinuxGamepadMonitor
from .hud import HudState, render_hud
from .sound_library import SoundLibrary
from .tts_engine import RoverTTSEngine
from .vision import VisionEngine, VisionResult
from .ws_bridge import RoverBridge

PROJECT_ROOT = Path(__file__).resolve().parent.parent

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("rover.main")


USER_OVERRIDE_CONFIG = Path.home() / ".config" / "ai-rover-studio" / "user_override.yaml"


def resolve_user_data_root(project_root: Path) -> Path:
    """Return persistent user data dir (~/.local/share/ai-rover-studio) and migrate legacy files once.

    Storing trained Custom AI models, recorded voices, photos, and autosaved block programs
    outside the Git checkout guarantees nothing is lost if the repo folder is deleted or reinstalled.
    """
    override = os.environ.get("AI_ROVER_DATA_DIR", "").strip()
    data_root = Path(override).expanduser() if override else (Path.home() / ".local" / "share" / "ai-rover-studio")
    data_root.mkdir(parents=True, exist_ok=True)

    for sub in ("custom_ai", "photos", "projects"):
        legacy_dir = Path(project_root) / sub
        target_dir = data_root / sub
        if not legacy_dir.is_dir():
            continue
        for item in legacy_dir.rglob("*"):
            if not item.is_file() or item.name == ".gitkeep":
                continue
            rel = item.relative_to(legacy_dir)
            dest = target_dir / rel
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(item, dest)
                except OSError:
                    pass
    return data_root


def _detect_lan_ip() -> str:
    """Detect the PC's primary LAN IPv4 address so phones on Wi-Fi can reach Phone Speaker."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.168.1.1", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except Exception:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith("127."):
                return ip
    except Exception:
        pass
    return "127.0.0.1"


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if USER_OVERRIDE_CONFIG.exists():
        try:
            with USER_OVERRIDE_CONFIG.open("r", encoding="utf-8") as fh2:
                over = yaml.safe_load(fh2) or {}
            if isinstance(over, dict):
                data = _deep_merge(data, over)
        except Exception:
            pass
    return data


def _persist_yaml_sections(path: Path, patch: Dict[str, Any]) -> bool:
    """Save mutable settings both locally (config.yaml) and persistently (~/.config/ai-rover-studio/)."""
    saved_any = False
    try:
        USER_OVERRIDE_CONFIG.parent.mkdir(parents=True, exist_ok=True)
        prev = {}
        if USER_OVERRIDE_CONFIG.exists():
            with USER_OVERRIDE_CONFIG.open("r", encoding="utf-8") as fh:
                prev = yaml.safe_load(fh) or {}
        merged_u = _deep_merge(prev, patch)
        with USER_OVERRIDE_CONFIG.open("w", encoding="utf-8") as fh:
            yaml.safe_dump(merged_u, fh, sort_keys=False, allow_unicode=True)
        saved_any = True
    except Exception as exc:
        logger.debug("Could not write persistent config %s: %s", USER_OVERRIDE_CONFIG, exc)

    try:
        cfg = {}
        if path.exists():
            with path.open("r", encoding="utf-8") as fh:
                cfg = yaml.safe_load(fh) or {}
        merged = _deep_merge(cfg, patch)
        with path.open("w", encoding="utf-8") as fh:
            yaml.safe_dump(merged, fh, sort_keys=False, allow_unicode=True)
        try:
            os.chmod(path, 0o664)
        except OSError:
            pass
        saved_any = True
    except Exception as exc:
        logger.debug("Could not write %s (%s)", path, exc)
    return saved_any


def save_camera_settings_to_yaml(
    path: Path,
    cam1: VideoGrabber,
    cam2: VideoGrabber,
) -> bool:
    """Persist camera sources, rotations, pause states, and flip flags cleanly."""
    patch = {
        "camera": {
            "source": cam1.source,
            "rotate": cam1.rotate,
            "flip_h": cam1.flip_h,
            "flip_v": cam1.flip_v,
            "paused": cam1.is_paused,
            "source2": cam2.source,
            "rotate2": cam2.rotate,
            "flip_h2": cam2.flip_h,
            "flip_v2": cam2.flip_v,
            "paused2": cam2.is_paused,
        }
    }
    return _persist_yaml_sections(path, patch)


def save_hardware_settings_to_yaml(path: Path, hw: HardwareManager) -> bool:
    """Persist Robot 1 & Robot 2 drivers, BLE/serial addresses, and motor inversions."""
    return _persist_yaml_sections(path, {"hardware": hw.export_persistent_config()})


class DemoAutopilot:
    """Built-in autonomous demo mode for verifying hardware before opening Scratch.

    Priority 1: QR road signs (STOP, LEFT, RIGHT, FORWARD, TURBO, BASE_A).
    Priority 2: Smooth proportional tracking of a target object (ball, cat, cup, etc.).
    """

    def __init__(self, cfg: Dict[str, Any]) -> None:
        self.track_classes = {c.strip().lower() for c in cfg.get("track_classes", ["sports ball", "cat"])}
        self.base_speed = int(cfg.get("base_speed", 50))
        self.turn_gain = int(cfg.get("turn_gain", 40))
        self.deadzone_x = int(cfg.get("deadzone_x", 15))
        self.stop_size = int(cfg.get("stop_size", 42))
        self.qr_speed = int(cfg.get("qr_speed", 55))
        self.qr_turbo_speed = int(cfg.get("qr_turbo_speed", 85))

    async def step(self, vision: VisionResult, wedo: HardwareManager) -> None:
        # 1. QR code sign reactions
        qr = vision.qr_text.upper()
        if qr:
            if "STOP" in qr:
                await wedo.emergency_stop()
                await wedo.set_led("red")
                return
            if "LEFT" in qr:
                await wedo.drive_direction("left", self.qr_speed)
                await wedo.set_led("yellow")
                return
            if "RIGHT" in qr:
                await wedo.drive_direction("right", self.qr_speed)
                await wedo.set_led("yellow")
                return
            if "TURBO" in qr:
                await wedo.drive_direction("forward", self.qr_turbo_speed)
                await wedo.set_led("yellow")
                return
            if "FORWARD" in qr:
                await wedo.drive_direction("forward", self.qr_speed)
                await wedo.set_led("yellow")
                return
            if "BASE_A" in qr:
                await wedo.smooth_stop()
                await wedo.set_led("green")
                return

        # 2. Chase the largest matching object from track_classes (or any object if empty)
        target = None
        for det in vision.detections:
            if not self.track_classes or det.name.lower() in self.track_classes:
                target = det
                break

        if target is None:
            await wedo.set_motors(0, 0)
            await wedo.set_led("green" if wedo.is_connected else "blue")
            return

        # Close enough — stop gently
        if target.size >= self.stop_size:
            await wedo.smooth_stop()
            await wedo.set_led("green")
            return

        await wedo.set_led("green")

        if wedo.mode == "single_diff":
            # Single-motor differential chassis: reverse to steer when target is off-center
            if abs(target.x) > self.deadzone_x:
                await wedo.set_motors(-self.base_speed, -self.base_speed)
            else:
                await wedo.set_motors(self.base_speed, self.base_speed)
        else:
            # Tank differential proportional steering (P-controller)
            if abs(target.x) <= self.deadzone_x:
                turn_adj = 0
            else:
                turn_adj = int(round((target.x / 100.0) * self.turn_gain))
            left_p = max(-100, min(100, self.base_speed + turn_adj))
            right_p = max(-100, min(100, self.base_speed - turn_adj))
            await wedo.set_motors(left_p, right_p)


class RoverApp:
    """Top-level orchestrator for all AI-Rover subsystems."""

    def __init__(self, cfg: Dict[str, Any], args: argparse.Namespace) -> None:
        self.cfg = cfg
        self.args = args

        cam_cfg = cfg.get("camera", {})
        vis_cfg = cfg.get("vision", {})
        hw_cfg = dict(cfg.get("hardware", cfg.get("wedo", {})))
        if args.driver:
            hw_cfg["driver"] = args.driver
        bridge_cfg = cfg.get("bridge", {})
        hud_cfg = cfg.get("hud", {})
        demo_cfg = cfg.get("demo", {})

        cam_source = args.camera if args.camera is not None else cam_cfg.get("source", 0)
        cam_source2 = args.camera2 if args.camera2 is not None else cam_cfg.get("source2", "")
        self.cam_width = int(cam_cfg.get("width", 640))
        self.cam_height = int(cam_cfg.get("height", 480))
        self.camera = VideoGrabber(
            source=cam_source,
            width=self.cam_width,
            height=self.cam_height,
            rotate=int(cam_cfg.get("rotate", 0)),
            flip_h=bool(cam_cfg.get("flip_h", False)),
            flip_v=bool(cam_cfg.get("flip_v", False)),
            reconnect_delay=float(cam_cfg.get("reconnect_delay_sec", 1.5)),
            paused=bool(cam_cfg.get("paused", False)) if args.camera is None else False,
        )
        self.camera2 = VideoGrabber(
            source=cam_source2,
            width=self.cam_width,
            height=self.cam_height,
            rotate=int(cam_cfg.get("rotate2", 0)),
            flip_h=bool(cam_cfg.get("flip_h2", False)),
            flip_v=bool(cam_cfg.get("flip_v2", False)),
            reconnect_delay=float(cam_cfg.get("reconnect_delay_sec", 1.5)),
            paused=bool(cam_cfg.get("paused2", False)) if args.camera2 is None else False,
        )

        model_path = Path(vis_cfg.get("model_path", "models/yolo11n.pt"))
        if not model_path.is_absolute():
            model_path = PROJECT_ROOT / model_path

        self.data_root = resolve_user_data_root(PROJECT_ROOT)
        vis_device = str(args.device if args.device else vis_cfg.get("device", "auto"))
        self.custom_ai = CustomAIEngine(
            project_root=PROJECT_ROOT,
            device=vis_device,
            sim_threshold=float(vis_cfg.get("custom_threshold", 0.62)),
            data_root=self.data_root,
        )

        self.vision = VisionEngine(
            model_path=model_path,
            device=vis_device,
            imgsz=int(vis_cfg.get("imgsz", 320)),
            conf_threshold=float(vis_cfg.get("conf_threshold", 0.40)),
            ignore_classes=vis_cfg.get("ignore_classes", []),
            preferred_classes=vis_cfg.get("preferred_classes", []),
            qr_hold_sec=float(vis_cfg.get("qr_hold_sec", 0.40)),
            yolo_every_n_frames=int(vis_cfg.get("yolo_every_n_frames", 1)),
            custom_ai=self.custom_ai,
        )

        self.wedo = HardwareManager(hw_cfg, force_sim=bool(args.no_wedo))
        self.gamepad = LinuxGamepadMonitor(initial_speed=55)
        self._gamepad_drive_enabled: bool = True
        self._gamepad_target: str = "all"
        self._led_cycle = ["green", "blue", "yellow", "red", "purple", "white"]
        self._led_cycle_idx = 0
        self.tts = RoverTTSEngine(PROJECT_ROOT, data_root=self.data_root)
        self.sounds = SoundLibrary(PROJECT_ROOT, data_root=self.data_root)
        photos_cfg = str(cam_cfg.get("photos_dir", "")).strip()
        self.photos_dir = (
            Path(photos_cfg)
            if (photos_cfg and Path(photos_cfg).is_absolute())
            else (self.data_root / (photos_cfg or "photos"))
        )
        self.photos_dir.mkdir(parents=True, exist_ok=True)
        self.projects_dir = self.data_root / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.autosave_path = self.projects_dir / "autosave.json"
        self._last_photo_ts: Dict[str, float] = {}
        self._latest_vision: Dict[str, VisionResult] = {"cam1": VisionResult(), "cam2": VisionResult()}

        self.stop_on_disconnect = bool(bridge_cfg.get("stop_on_disconnect", True))
        self.telemetry_interval = 1.0 / max(1.0, float(bridge_cfg.get("telemetry_hz", 15)))
        self.bridge = RoverBridge(
            host=str(bridge_cfg.get("host", "127.0.0.1")),
            ws_port=int(bridge_cfg.get("ws_port", 8765)),
            http_port=int(bridge_cfg.get("http_port", 8766)),
            ws_fallback_port=int(bridge_cfg.get("ws_fallback_port", 8785)),
            http_fallback_port=int(bridge_cfg.get("http_fallback_port", 8786)),
            editor_dir=PROJECT_ROOT / "editor",
            extension_dir=PROJECT_ROOT / "turbowarp",
            chassis_mode=self.wedo.mode,
            camera_source=str(self.camera.source),
            extra_config_provider=self._extra_public_config,
            on_command=self._handle_scratch_command,
            on_all_disconnected=self._handle_all_disconnected,
            on_api_get=self._handle_api_get,
            on_api_post=self._handle_api_post,
            thumb_resolver=self.custom_ai.get_sample_path,
            tts_synthesizer=self.tts.synthesize_audio,
            sound_resolver=self.sounds.resolve_sound,
            photo_resolver=self._resolve_photo_path,
        )

        self.hud_enabled = bool(hud_cfg.get("enabled", True)) and (not args.no_hud)
        self.hud_window = str(hud_cfg.get("window_name", "AI-Rover POV Telemetry"))
        self.center_deadzone = int(hud_cfg.get("center_deadzone", 15))

        self.demo_mode = bool(demo_cfg.get("enabled", False)) or bool(args.demo)
        self.demo = DemoAutopilot(demo_cfg)

        # Manual keyboard test state (W/A/S/D)
        self._manual_until: float = 0.0
        self._manual_led_override_until: float = 0.0
        self._running = True

        # Background asyncio event loop for BLE and WebSocket I/O
        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(
            target=self._run_async_loop,
            name="RoverAsyncThread",
            daemon=True,
        )

    def _extra_public_config(self) -> Dict[str, Any]:
        lan_ip = _detect_lan_ip()
        spk_url = f"http://{lan_ip}:{self.bridge.active_http_port}/phone_speaker.html?ws_port={self.bridge.active_ws_port}"
        return {
            "conf_threshold": round(self.vision.conf_threshold, 2),
            "custom_threshold": round(self.custom_ai.sim_threshold, 2),
            "custom_classes": self.custom_ai.class_names,
            "custom_sounds": self.sounds.sound_names(),
            "photos_dir": str(self.photos_dir),
            "photos_count": len(list(self.photos_dir.glob("*.jpg"))),
            "hardware": self.wedo.get_status(),
            "gamepad": self.gamepad.snapshot(),
            "lan_ip": lan_ip,
            "speaker_url": spk_url,
            "speaker_count": self.bridge.speaker_count,
            "cameras": {
                "cam1": {
                    "source": self.camera.source,
                    "enabled": self.camera.is_enabled,
                    "connected": self.camera.is_connected,
                    "paused": self.camera.is_paused,
                    "rotate": self.camera.rotate,
                    "flip_h": self.camera.flip_h,
                    "flip_v": self.camera.flip_v,
                },
                "cam2": {
                    "source": self.camera2.source,
                    "enabled": self.camera2.is_enabled,
                    "connected": self.camera2.is_connected,
                    "paused": self.camera2.is_paused,
                    "rotate": self.camera2.rotate,
                    "flip_h": self.camera2.flip_h,
                    "flip_v": self.camera2.flip_v,
                },
            },
        }

    def _handle_api_get(self, path: str) -> Optional[Dict[str, Any]]:
        if path == "/api/custom_ai/status":
            status = self.custom_ai.get_status()
            status["conf_threshold"] = round(self.vision.conf_threshold, 2)
            return status
        if path == "/api/hardware/status":
            return self.wedo.get_status()
        if path == "/api/sounds/list":
            return {"ok": True, "sounds": self.sounds.list_sounds()}
        if path == "/api/photos/list":
            return self._list_evidence_photos()
        if path == "/api/projects/autosave":
            if self.autosave_path.exists():
                try:
                    ws_data = json.loads(self.autosave_path.read_text(encoding="utf-8"))
                    return {"ok": True, "exists": True, "workspace": ws_data}
                except Exception:
                    pass
            return {"ok": True, "exists": False, "workspace": None}
        return None

    def _resolve_photo_path(self, filename: str) -> Optional[Path]:
        safe = Path(filename).name
        if not safe.lower().endswith((".jpg", ".jpeg", ".png")):
            return None
        p = self.photos_dir / safe
        return p if p.exists() and p.is_file() else None

    def _list_evidence_photos(self) -> Dict[str, Any]:
        items: List[Dict[str, Any]] = []
        if self.photos_dir.exists():
            files = sorted(
                [p for p in self.photos_dir.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png")],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for p in files[:120]:
                st = p.stat()
                dt_str = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                parts = p.stem.split("_", 3)
                cam = parts[2] if len(parts) >= 3 else "cam1"
                label = parts[3] if len(parts) >= 4 else "snapshot"
                items.append(
                    {
                        "filename": p.name,
                        "created": dt_str,
                        "cam": cam,
                        "label": label,
                        "size_kb": max(1, int(round(st.st_size / 1024.0))),
                    }
                )
        return {
            "ok": True,
            "folder": str(self.photos_dir),
            "count": len(items),
            "photos": items,
        }

    def _capture_evidence_photo(
        self,
        cam_id: str = "cam1",
        label: str = "snapshot",
        manual: bool = True,
        cooldown_sec: float = 3.0,
    ) -> Dict[str, Any]:
        """Save a timestamped JPEG photo into ai-rover-studio/photos/ with date, time & detected label."""
        cid = "cam2" if str(cam_id or "").strip().lower() == "cam2" and self.camera2.is_enabled else "cam1"
        raw_lbl = (label or "snapshot").strip().lower()
        safe_lbl = re.sub(r"[^a-z0-9_\-]+", "_", raw_lbl).strip("_")[:24] or "snapshot"

        now = time.monotonic()
        cd_key = f"{cid}:{safe_lbl}"
        if not manual and (now - self._last_photo_ts.get(cd_key, 0.0)) < cooldown_sec:
            return {
                "ok": True,
                "skipped": True,
                "reason": "cooldown",
                "folder": str(self.photos_dir),
                "count": len(list(self.photos_dir.glob("*.jpg"))),
            }

        grabber = self.camera2 if cid == "cam2" else self.camera
        frame, _ = grabber.get_frame()
        if frame is None:
            raise ValueError(f"Camera {cid.upper()} has no live frame yet. Connect the camera first!")

        img = frame.copy()
        vis = self._latest_vision.get(cid)
        if vis is not None:
            for det in vis.detections:
                x1, y1, x2, y2 = det.bbox
                col = (240, 80, 255) if det.is_custom else (50, 245, 90)
                cv2.rectangle(img, (x1, y1), (x2, y2), col, 2)
                cv2.putText(
                    img,
                    f"{det.name} {int(det.conf * 100)}%",
                    (x1, max(24, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.52,
                    col,
                    2,
                    cv2.LINE_AA,
                )

        # Crisp bottom date/time + caught-item evidence stamp
        h, w = img.shape[:2]
        stamp_dt = datetime.now()
        dt_human = stamp_dt.strftime("%Y-%m-%d %H:%M:%S")
        dt_file = stamp_dt.strftime("%Y-%m-%d_%H-%M-%S")
        cv2.rectangle(img, (0, h - 34), (w, h), (15, 20, 28), -1)
        banner = f"{dt_human}  |  {cid.upper()}  |  {safe_lbl.upper()}"
        cv2.putText(img, banner, (10, h - 11), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (90, 245, 160), 2, cv2.LINE_AA)

        self.photos_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{dt_file}_{cid}_{safe_lbl}.jpg"
        out_path = self.photos_dir / fname
        cv2.imwrite(str(out_path), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
        self._last_photo_ts[cd_key] = now
        logger.info("Saved evidence photo: %s", out_path)
        return {
            "ok": True,
            "filename": fname,
            "path": str(out_path),
            "folder": str(self.photos_dir),
            "created": dt_human,
            "label": safe_lbl,
            "cam": cid,
            "count": len(list(self.photos_dir.glob("*.jpg"))),
        }

    def _handle_api_post(self, path: str, data: Dict[str, Any]) -> Dict[str, Any]:
        if path == "/api/camera/toggle":
            cam_id = str(data.get("cam", "cam1")).strip().lower()
            grabber = self.camera2 if cam_id == "cam2" else self.camera
            want_paused = (not grabber.is_paused) if "paused" not in data else bool(data.get("paused"))
            grabber.set_paused(want_paused)
            save_camera_settings_to_yaml(self.args.config, self.camera, self.camera2)
            return {
                "ok": True,
                "cam": "cam2" if cam_id == "cam2" else "cam1",
                "paused": grabber.is_paused,
                "connected": grabber.is_connected,
                "enabled": grabber.is_enabled,
            }

        if path == "/api/camera/config":
            if "cam1" in data:
                self.camera.set_source(data["cam1"])
            if "cam1_paused" in data:
                self.camera.set_paused(bool(data["cam1_paused"]))
            self.camera.set_transform(
                rotate=data.get("cam1_rotate"),
                flip_h=data.get("cam1_flip_h"),
                flip_v=data.get("cam1_flip_v"),
            )
            if "cam2" in data:
                self.camera2.set_source(data["cam2"])
            if "cam2_paused" in data:
                self.camera2.set_paused(bool(data["cam2_paused"]))
            self.camera2.set_transform(
                rotate=data.get("cam2_rotate"),
                flip_h=data.get("cam2_flip_h"),
                flip_v=data.get("cam2_flip_v"),
            )
            self.bridge.camera_source = str(self.camera.source)
            saved_ok = save_camera_settings_to_yaml(self.args.config, self.camera, self.camera2)
            return {
                "ok": True,
                "saved_to_disk": saved_ok,
                "cam1": {
                    "source": self.camera.source,
                    "enabled": self.camera.is_enabled,
                    "paused": self.camera.is_paused,
                    "rotate": self.camera.rotate,
                    "flip_h": self.camera.flip_h,
                    "flip_v": self.camera.flip_v,
                },
                "cam2": {
                    "source": self.camera2.source,
                    "enabled": self.camera2.is_enabled,
                    "paused": self.camera2.is_paused,
                    "rotate": self.camera2.rotate,
                    "flip_h": self.camera2.flip_h,
                    "flip_v": self.camera2.flip_v,
                },
            }

        if path == "/api/sounds/save":
            return self.sounds.save_sound(
                name=str(data.get("name", "")),
                data_url=str(data.get("data_url", "")),
                filename_hint=str(data.get("filename", "")),
            )
        if path == "/api/sounds/delete":
            return self.sounds.delete_sound(str(data.get("name", "")))

        if path == "/api/photos/capture":
            return self._capture_evidence_photo(
                cam_id=str(data.get("cam", "cam1")),
                label=str(data.get("label", "snapshot")),
                manual=bool(data.get("manual", True)),
                cooldown_sec=float(data.get("cooldown_sec", 3.0)),
            )

        if path == "/api/photos/delete":
            fname = str(data.get("filename", ""))
            p = self._resolve_photo_path(fname)
            if p is not None and p.exists():
                p.unlink()
            return self._list_evidence_photos()

        if path == "/api/hardware/switch":
            driver_id = str(data.get("driver", "auto"))
            new_mode = data.get("mode")
            slot = str(data.get("slot", "robot1"))
            ble_addr = data.get("ble_address")
            ser_port = data.get("serial_port")
            fut = asyncio.run_coroutine_threadsafe(
                self.wedo.switch_driver(
                    driver_id,
                    new_mode=new_mode,
                    slot=slot,
                    ble_address=ble_addr,
                    serial_port=ser_port,
                ),
                self._loop,
            )
            res = fut.result(timeout=10.0)
            self.bridge.chassis_mode = self.wedo.mode
            save_hardware_settings_to_yaml(self.args.config, self.wedo)
            return {"ok": True, **res}

        if path == "/api/hardware/motor_config":
            res = self.wedo.set_motor_config(
                slot=str(data.get("slot", "robot1")),
                invert_left=data.get("invert_left"),
                invert_right=data.get("invert_right"),
                swap_ports=data.get("swap_ports"),
                mode=data.get("mode"),
                max_power=data.get("max_power"),
            )
            self.bridge.chassis_mode = self.wedo.mode
            save_hardware_settings_to_yaml(self.args.config, self.wedo)
            return {"ok": True, **res}

        if path == "/api/hardware/rediscover_ports":
            fut = asyncio.run_coroutine_threadsafe(self.wedo.rediscover_ports(), self._loop)
            fut.result(timeout=5.0)
            return {"ok": True, "sensors": self.wedo.get_sensors()}

        if path == "/api/hardware/scan":
            scan_sec = max(2.0, min(8.0, float(data.get("timeout", 4.0))))
            include_unknown = bool(data.get("include_unknown", False))
            fut = asyncio.run_coroutine_threadsafe(
                self.wedo.scan_nearby_devices(timeout=scan_sec, include_unknown=include_unknown),
                self._loop,
            )
            devices = fut.result(timeout=scan_sec + 5.0)
            return {"ok": True, "devices": devices}

        if path == "/api/custom_ai/create":
            class_name = str(data.get("class_name", ""))
            return self.custom_ai.create_class(class_name)

        if path == "/api/custom_ai/rename":
            old_name = str(data.get("old_name", ""))
            new_name = str(data.get("new_name", ""))
            return self.custom_ai.rename_class(old_name, new_name)

        if path == "/api/custom_ai/capture":
            class_name = str(data.get("class_name", ""))
            crop_mode = str(data.get("crop", "center"))
            cam_id = str(data.get("cam", "cam1")).strip().lower()
            grabber = self.camera2 if (cam_id == "cam2" and self.camera2.is_enabled) else self.camera
            frame, _ = grabber.get_frame()
            if frame is None:
                raise ValueError(f"Camera frame not available on {cam_id}. Check IP Webcam stream.")
            return self.custom_ai.add_captured_frame(class_name, frame, crop_mode=crop_mode)

        if path == "/api/custom_ai/upload":
            class_name = str(data.get("class_name", ""))
            images = data.get("images", [])
            if not isinstance(images, list) or not images:
                raise ValueError("Please choose at least one photo to upload.")
            return self.custom_ai.add_uploaded_images(class_name, images)

        if path == "/api/custom_ai/train":
            return self.custom_ai.train()

        if path == "/api/custom_ai/delete":
            class_name = str(data.get("class_name", ""))
            return self.custom_ai.delete_class(class_name)

        if path == "/api/vision/config":
            if "conf_threshold" in data:
                val = max(0.15, min(0.90, float(data["conf_threshold"])))
                self.vision.conf_threshold = val
            if "custom_threshold" in data:
                cval = max(0.40, min(0.90, float(data["custom_threshold"])))
                self.custom_ai.sim_threshold = cval
            return {
                "ok": True,
                "conf_threshold": round(self.vision.conf_threshold, 2),
                "custom_threshold": round(self.custom_ai.sim_threshold, 2),
            }

        if path == "/api/projects/autosave":
            ws_data = data.get("workspace")
            if not isinstance(ws_data, dict):
                raise ValueError("Missing workspace JSON")
            self.projects_dir.mkdir(parents=True, exist_ok=True)
            self.autosave_path.write_text(json.dumps(ws_data, indent=2, ensure_ascii=False), encoding="utf-8")
            try:
                os.chmod(self.autosave_path, 0o664)
            except OSError:
                pass
            return {"ok": True, "path": str(self.autosave_path)}

        raise ValueError(f"Unknown API route: {path}")

    def _run_async_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _submit(self, coro) -> None:
        if self._loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, self._loop)

    async def _handle_scratch_command(self, payload: Dict[str, Any]) -> None:
        # Ignore Scratch commands while autonomous demo mode is active (press M to toggle)
        if self.demo_mode:
            return

        cmd = str(payload.get("cmd", "")).strip().lower()
        target = str(payload.get("target", "all")).strip().lower()
        if cmd == "drive":
            left = int(payload.get("left", 0))
            right = int(payload.get("right", 0))
            await self.wedo.set_motors(left, right, target=target)
        elif cmd == "motor_port":
            port = str(payload.get("port", "A"))
            power = int(payload.get("power", 0))
            await self.wedo.set_port_motor(port, power, target=target)
        elif cmd == "turn":
            direction = str(payload.get("direction", "forward"))
            speed = int(payload.get("speed", 60))
            await self.wedo.drive_direction(direction, speed, target=target)
        elif cmd == "stop":
            await self.wedo.smooth_stop(target=target)
        elif cmd == "led":
            color = str(payload.get("color", "green"))
            self._manual_led_override_until = time.monotonic() + 3.0
            await self.wedo.set_led(color, target=target)
        elif cmd == "buzzer":
            freq = int(payload.get("freq", 440))
            dur = int(payload.get("duration_ms", 300))
            await self.wedo.play_buzzer(freq, dur, target=target)
        elif cmd == "gamepad_drive":
            self._gamepad_drive_enabled = bool(payload.get("enabled", True))
        elif cmd == "gamepad_speed":
            self.gamepad.set_speed_gear(int(payload.get("speed", 65)))
        elif cmd == "gamepad_map":
            self.gamepad.set_button_map(
                payload.get("map") or {},
                stick_drive=payload.get("stick_drive"),
                right_stick_r2=payload.get("right_stick_r2"),
            )
        elif cmd == "gamepad_target":
            t = str(payload.get("target", "all")).strip().lower()
            self._gamepad_target = t if t in ("all", "robot1", "robot2") else "all"

    async def _handle_all_disconnected(self) -> None:
        if self.stop_on_disconnect and not self.demo_mode:
            logger.info("All Scratch clients disconnected — stopping motors for safety.")
            await self.wedo.smooth_stop()

    async def _auto_led_feedback(self, vision: VisionResult) -> None:
        """Automatic status LED feedback when Scratch has not set a color in the last 3 seconds."""
        if time.monotonic() < self._manual_led_override_until:
            return
        if not self.wedo.is_connected:
            return
        if vision.qr_text:
            await self.wedo.set_led("yellow")
        elif vision.main_object:
            await self.wedo.set_led("green")

    def _handle_key(self, key: int) -> None:
        if key == -1:
            return
        k = key & 0xFF
        if k in (ord("q"), ord("Q"), 27):  # Q or ESC
            self._running = False
            return
        if k == ord(" "):  # SPACE — emergency stop
            logger.info("EMERGENCY STOP (SPACE)")
            self.demo_mode = False
            self._manual_until = 0.0
            self._manual_led_override_until = time.monotonic() + 4.0
            self._submit(self.wedo.emergency_stop())
            self._submit(self.wedo.set_led("red"))
            return
        if k in (ord("m"), ord("M")):
            self.demo_mode = not self.demo_mode
            logger.info("Autonomous demo mode: %s", "ON" if self.demo_mode else "OFF")
            if not self.demo_mode:
                self._submit(self.wedo.smooth_stop())
            return

        # Quick manual chassis test using W / A / S / D keys
        manual_map = {
            ord("w"): "forward",
            ord("W"): "forward",
            ord("s"): "backward",
            ord("S"): "backward",
            ord("a"): "left",
            ord("A"): "left",
            ord("d"): "right",
            ord("D"): "right",
        }
        if k in manual_map:
            self.demo_mode = False
            self._manual_until = time.monotonic() + 0.35
            self._submit(self.wedo.drive_direction(manual_map[k], 55))

    def run(self) -> None:
        logger.info("============================================================")
        logger.info("  AI-Rover LEGO WeDo 2.0 — Systems Starting")
        logger.info("  Chassis mode: %s | Auto-demo: %s", self.wedo.mode, self.demo_mode)
        logger.info("============================================================")

        self._loop_thread.start()
        asyncio.run_coroutine_threadsafe(self.wedo.start(), self._loop).result(timeout=5.0)
        asyncio.run_coroutine_threadsafe(self.bridge.start(), self._loop).result(timeout=5.0)
        self.camera.start()
        self.camera2.start()
        self.gamepad.start()

        if self.args.open_browser:
            logger.info("Opening AI-Rover Studio in browser: %s", self.bridge.studio_url)
            threading.Timer(0.6, lambda: webbrowser.open(self.bridge.studio_url)).start()

        def _sig_handler(_signum, _frame):
            self._running = False

        signal.signal(signal.SIGINT, _sig_handler)
        signal.signal(signal.SIGTERM, _sig_handler)

        last_telemetry_ts = 0.0
        last_frame_ts = 0.0
        last_frame2_ts = 0.0
        fps_smooth = 0.0
        prev_loop_ts = time.monotonic()
        start_ts = prev_loop_ts
        frames_processed = 0
        last_frame = None
        last_frame2 = None
        last_vision = VisionResult()
        last_vision2 = VisionResult()
        was_manual = False
        was_gp_driving = False
        last_gp_drive: tuple[int, int] = (0, 0)
        last_gp_send_ts = 0.0
        was_gp_r2_driving = False
        last_gp_r2_drive: tuple[int, int] = (0, 0)
        last_gp_r2_send_ts = 0.0
        pending_gp_events: list[str] = []
        last_log_ts = 0.0
        last_idle_hud_ts = 0.0
        last_idle_paused: Optional[bool] = None

        try:
            while self._running:
                now = time.monotonic()
                if self.args.duration > 0 and (now - start_ts) >= self.args.duration:
                    break

                if self.camera.is_paused:
                    frame, frame_ts = None, 0.0
                    last_frame = None
                    last_vision = VisionResult()
                    self._latest_vision["cam1"] = last_vision
                else:
                    frame, frame_ts = self.camera.get_frame()

                if frame is not None and frame_ts != last_frame_ts:
                    dt = max(1e-4, now - prev_loop_ts)
                    prev_loop_ts = now
                    last_frame_ts = frame_ts
                    last_frame = frame
                    last_vision = self.vision.process(frame, cam_id="cam1")
                    self._latest_vision["cam1"] = last_vision
                    frames_processed += 1
                    inst_fps = 1.0 / dt
                    fps_smooth = inst_fps if fps_smooth == 0.0 else (0.85 * fps_smooth + 0.15 * inst_fps)

                    if self.demo_mode:
                        self._submit(self.demo.step(last_vision, self.wedo))
                    else:
                        self._submit(self._auto_led_feedback(last_vision))

                    if self.args.duration > 0 and (now - last_log_ts) >= 1.0:
                        last_log_ts = now
                        det_summary = ", ".join(
                            f"{d.name}({int(d.conf*100)}% X:{d.x:+d} SZ:{d.size}%)"
                            for d in last_vision.detections[:5]
                        ) or "none"
                        logger.info(
                            "Vision [%s | %.1f FPS] cam1=[%s] qr=%r",
                            self.vision.device,
                            fps_smooth,
                            det_summary,
                            last_vision.qr_text,
                        )

                # Optional Camera 2 processing (zero CPU cost when camera2 is disabled or paused)
                if self.camera2.is_enabled and not self.camera2.is_paused:
                    frame2, frame2_ts = self.camera2.get_frame()
                    if frame2 is not None and frame2_ts != last_frame2_ts:
                        last_frame2_ts = frame2_ts
                        last_frame2 = frame2
                        last_vision2 = self.vision.process(frame2, cam_id="cam2")
                        self._latest_vision["cam2"] = last_vision2
                else:
                    frame2 = None
                    last_frame2 = None
                    last_vision2 = VisionResult()
                    self._latest_vision["cam2"] = last_vision2

                # End short manual drive pulse from W/A/S/D
                in_manual = now < self._manual_until
                if was_manual and not in_manual:
                    self._submit(self.wedo.smooth_stop())
                was_manual = in_manual

                # Live Microsoft Xbox 360 / Linux Gamepad (/dev/input/js*) control
                gp_events = self.gamepad.pop_button_events()
                if gp_events:
                    pending_gp_events.extend(gp_events)
                    for bname in gp_events:
                        actions = self.gamepad.get_action_for_button(bname)
                        if "stop" in actions:
                            self.demo_mode = False
                            self._manual_led_override_until = now + 3.5
                            self._submit(self.wedo.emergency_stop(target="all"))
                            self._submit(self.wedo.set_led("red", target="all"))
                        if "led_cycle" in actions and self._gamepad_drive_enabled:
                            self._led_cycle_idx = (self._led_cycle_idx + 1) % len(self._led_cycle)
                            self._manual_led_override_until = now + 3.5
                            self._submit(
                                self.wedo.set_led(
                                    self._led_cycle[self._led_cycle_idx],
                                    target=self._gamepad_target,
                                )
                            )

                if self._gamepad_drive_enabled:
                    r2_enabled = self.wedo.get_status()["slots"]["robot2"]["selected_driver"] != "none"
                    gp_active, gp_l, gp_r = self.gamepad.compute_drive()
                    gp_r2_active, gp_r2_a, gp_r2_b = self.gamepad.compute_robot2_drive() if r2_enabled else (False, 0, 0)

                    # If Robot 2 has its own dedicated input right now, keep primary stick on robot1 so they don't overwrite each other!
                    primary_target = "robot1" if (r2_enabled and (gp_r2_active or was_gp_r2_driving)) else self._gamepad_target

                    if gp_active:
                        self.demo_mode = False
                        changed_gp = (gp_l, gp_r) != last_gp_drive
                        if changed_gp or (now - last_gp_send_ts) >= 0.12:
                            self._submit(
                                self.wedo.set_motors(gp_l, gp_r, force=changed_gp, target=primary_target)
                            )
                            last_gp_drive = (gp_l, gp_r)
                            last_gp_send_ts = now
                        was_gp_driving = True
                    elif was_gp_driving:
                        self._submit(self.wedo.smooth_stop(target=primary_target))
                        last_gp_drive = (0, 0)
                        was_gp_driving = False

                    if r2_enabled:
                        if gp_r2_active:
                            self.demo_mode = False
                            changed_r2 = (gp_r2_a, gp_r2_b) != last_gp_r2_drive
                            if changed_r2 or (now - last_gp_r2_send_ts) >= 0.12:
                                self._submit(
                                    self.wedo.set_motors(
                                        gp_r2_a, gp_r2_b, force=changed_r2, target="robot2"
                                    )
                                )
                                last_gp_r2_drive = (gp_r2_a, gp_r2_b)
                                last_gp_r2_send_ts = now
                            was_gp_r2_driving = True
                        elif was_gp_r2_driving:
                            self._submit(self.wedo.smooth_stop(target="robot2"))
                            last_gp_r2_drive = (0, 0)
                            was_gp_r2_driving = False
                    elif was_gp_r2_driving:
                        was_gp_r2_driving = False
                        last_gp_r2_drive = (0, 0)
                else:
                    if was_gp_driving:
                        was_gp_driving = False
                        last_gp_drive = (0, 0)
                    if was_gp_r2_driving:
                        was_gp_r2_driving = False
                        last_gp_r2_drive = (0, 0)

                # Broadcast telemetry JSON to connected Scratch / AI-Rover Studio clients
                if now - last_telemetry_ts >= self.telemetry_interval:
                    last_telemetry_ts = now
                    telemetry = {
                        "type": "telemetry",
                        "object": last_vision.main_object,
                        "objects": last_vision.objects,
                        "qr": last_vision.qr_text,
                        "x": last_vision.target_x,
                        "size": last_vision.target_size,
                        "wedo_connected": self.wedo.is_connected,
                        "hardware_driver": self.wedo.active_driver_id,
                        "hardware_selected": self.wedo.selected_driver_id,
                        "hardware_label": self.wedo.device_label,
                        "hardware_slots": self.wedo.get_status()["slots"],
                        "chassis_mode": self.wedo.mode,
                        "battery": self.wedo.battery_level,
                        "left_motor": self.wedo.left_power,
                        "right_motor": self.wedo.right_power,
                        "led": self.wedo.led_color,
                        "sensors": self.wedo.get_sensors(),
                        "color": last_vision.center_color,
                        "color_hex": last_vision.center_hex,
                        "custom_scores": last_vision.custom_scores,
                        "scores": last_vision.all_scores,
                        "custom_classes": self.custom_ai.class_names,
                        "top_matches": last_vision.top_matches,
                        "gamepad": self.gamepad.snapshot(),
                        "gamepad_events": list(pending_gp_events),
                        "speaker_count": self.bridge.speaker_count,
                        "cameras": {
                            "cam1": {
                                "enabled": self.camera.is_enabled,
                                "connected": self.camera.is_connected,
                                "paused": self.camera.is_paused,
                                "source": str(self.camera.source),
                                "object": last_vision.main_object,
                                "objects": last_vision.objects,
                                "qr": last_vision.qr_text,
                                "x": last_vision.target_x,
                                "size": last_vision.target_size,
                                "color": last_vision.center_color,
                                "color_hex": last_vision.center_hex,
                                "custom_scores": last_vision.custom_scores,
                                "scores": last_vision.all_scores,
                                "top_matches": last_vision.top_matches,
                            },
                            "cam2": {
                                "enabled": self.camera2.is_enabled,
                                "connected": self.camera2.is_connected,
                                "paused": self.camera2.is_paused,
                                "source": str(self.camera2.source),
                                "object": last_vision2.main_object,
                                "objects": last_vision2.objects,
                                "qr": last_vision2.qr_text,
                                "x": last_vision2.target_x,
                                "size": last_vision2.target_size,
                                "color": last_vision2.center_color,
                                "color_hex": last_vision2.center_hex,
                                "custom_scores": last_vision2.custom_scores,
                                "scores": last_vision2.all_scores,
                                "top_matches": last_vision2.top_matches,
                            },
                        },
                    }
                    pending_gp_events.clear()
                    self._submit(self.bridge.broadcast(telemetry))

                # Render HUD for Cam 1 (throttle static placeholder encoding when no frame / paused)
                need_hud_img = self.hud_enabled or self.bridge.has_cam_viewers("cam1")
                should_render_hud = need_hud_img and (
                    frame is not None
                    or self.hud_enabled
                    or last_idle_paused != self.camera.is_paused
                    or (now - last_idle_hud_ts) >= 0.45
                )
                if should_render_hud:
                    if frame is None:
                        last_idle_hud_ts = now
                        last_idle_paused = self.camera.is_paused
                    ctrl_mode = "DEMO" if self.demo_mode else ("MANUAL" if in_manual else "SCRATCH")
                    hud_state = HudState(
                        wedo_connected=self.wedo.is_connected,
                        wedo_enabled=self.wedo.enabled,
                        wedo_mode=self.wedo.mode,
                        battery=self.wedo.battery_level,
                        left_motor=self.wedo.left_power,
                        right_motor=self.wedo.right_power,
                        led_color=self.wedo.led_color,
                        ws_clients=self.bridge.client_count,
                        control_mode=ctrl_mode,
                        fps=fps_smooth,
                        camera_source=str(self.camera.source),
                        camera_paused=self.camera.is_paused,
                    )
                    hud_img = render_hud(
                        frame=frame,
                        vision=last_vision if frame is not None else None,
                        state=hud_state,
                        center_deadzone=self.center_deadzone,
                        width=self.cam_width,
                        height=self.cam_height,
                    )

                    if self.bridge.has_cam_viewers("cam1"):
                        ok_enc, buf = cv2.imencode(".jpg", hud_img, [cv2.IMWRITE_JPEG_QUALITY, 75])
                        if ok_enc:
                            self.bridge.update_hud_jpeg(buf.tobytes(), cam_id="cam1")

                    if self.hud_enabled:
                        cv2.imshow(self.hud_window, hud_img)
                        key = cv2.waitKey(1)
                        self._handle_key(key)
                        try:
                            if cv2.getWindowProperty(self.hud_window, cv2.WND_PROP_VISIBLE) < 1:
                                self._running = False
                        except cv2.error:
                            pass
                    else:
                        time.sleep(0.015)
                else:
                    time.sleep(0.01)

                # Render Cam 2 MJPEG stream only when enabled and viewed in browser
                if self.camera2.is_enabled and self.bridge.has_cam_viewers("cam2"):
                    hud_state2 = HudState(
                        wedo_connected=self.wedo.is_connected,
                        wedo_enabled=self.wedo.enabled,
                        wedo_mode=self.wedo.mode,
                        battery=self.wedo.battery_level,
                        left_motor=self.wedo.left_power,
                        right_motor=self.wedo.right_power,
                        led_color=self.wedo.led_color,
                        ws_clients=self.bridge.client_count,
                        control_mode="CAM2",
                        fps=fps_smooth,
                        camera_source=str(self.camera2.source),
                        camera_paused=self.camera2.is_paused,
                    )
                    hud_img2 = render_hud(
                        frame=last_frame2,
                        vision=last_vision2 if last_frame2 is not None else None,
                        state=hud_state2,
                        center_deadzone=self.center_deadzone,
                        width=self.cam_width,
                        height=self.cam_height,
                    )
                    ok_enc2, buf2 = cv2.imencode(".jpg", hud_img2, [cv2.IMWRITE_JPEG_QUALITY, 75])
                    if ok_enc2:
                        self.bridge.update_hud_jpeg(buf2.tobytes(), cam_id="cam2")

        finally:
            if self.args.snapshot is not None:
                snap_state = HudState(
                    wedo_connected=self.wedo.is_connected,
                    wedo_enabled=self.wedo.enabled,
                    wedo_mode=self.wedo.mode,
                    battery=self.wedo.battery_level,
                    left_motor=self.wedo.left_power,
                    right_motor=self.wedo.right_power,
                    led_color=self.wedo.led_color,
                    ws_clients=self.bridge.client_count,
                    control_mode="DEMO" if self.demo_mode else "SCRATCH",
                    fps=fps_smooth,
                    camera_source=str(self.camera.source),
                )
                hud_snap = render_hud(
                    frame=last_frame,
                    vision=last_vision if last_frame is not None else None,
                    state=snap_state,
                    center_deadzone=self.center_deadzone,
                    width=self.cam_width,
                    height=self.cam_height,
                )
                self.args.snapshot.parent.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(self.args.snapshot), hud_snap)
                logger.info(
                    "Saved HUD snapshot: %s (frames=%d, avg_fps=%.1f)",
                    self.args.snapshot,
                    frames_processed,
                    fps_smooth,
                )

            logger.info("Shutting down AI-Rover...")
            self.gamepad.stop()
            self.camera.stop()
            self.camera2.stop()
            if self.hud_enabled:
                cv2.destroyAllWindows()

            try:
                asyncio.run_coroutine_threadsafe(self.wedo.shutdown(), self._loop).result(timeout=5.0)
            except Exception:
                pass
            try:
                asyncio.run_coroutine_threadsafe(self.bridge.stop(), self._loop).result(timeout=5.0)
            except Exception:
                pass

            self._loop.call_soon_threadsafe(self._loop.stop)
            self._loop_thread.join(timeout=2.0)
            logger.info("AI-Rover stopped cleanly.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AI-Rover on LEGO WeDo 2.0 (Vision Brain + TurboWarp Bridge)")
    parser.add_argument(
        "--config",
        type=Path,
        default=PROJECT_ROOT / "config.yaml",
        help="Path to YAML configuration file (default: config.yaml)",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run built-in autonomous demo mode (ball/QR following without Scratch)",
    )
    parser.add_argument(
        "--no-wedo",
        action="store_true",
        help="Simulation mode without physical robot hardware (same as --driver sim)",
    )
    parser.add_argument(
        "--driver",
        type=str,
        default=None,
        help="Override hardware driver (auto, wedo2, powered_up, spike_usb, ble_uart, serial, wifi_http, sim)",
    )
    parser.add_argument(
        "--no-hud",
        action="store_true",
        help="Run headless without the OpenCV HUD window",
    )
    parser.add_argument(
        "--camera",
        type=str,
        default=None,
        help="Override Camera 1 source (IP Webcam URL, IP:port, or 0 for built-in webcam)",
    )
    parser.add_argument(
        "--camera2",
        type=str,
        default=None,
        help="Override Camera 2 source (second phone IP Webcam URL or 0 for built-in webcam)",
    )
    parser.add_argument(
        "--device",
        type=str,
        default=None,
        help="Override YOLO inference device (auto, cpu, cuda:0)",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=0.0,
        help="Run for N seconds then exit cleanly (0 = run indefinitely)",
    )
    parser.add_argument(
        "--snapshot",
        type=Path,
        default=None,
        help="Save a rendered HUD snapshot PNG on exit (useful for headless testing)",
    )
    parser.add_argument(
        "--open-browser",
        action="store_true",
        help="Automatically open the built-in AI-Rover Studio web editor in the default browser",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.config.exists():
        logger.error("Configuration file not found: %s", args.config)
        sys.exit(1)
    cfg = load_config(args.config)
    app = RoverApp(cfg, args)
    app.run()


if __name__ == "__main__":
    main()
