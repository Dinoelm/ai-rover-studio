"""OpenCV POV Telemetry HUD renderer.

Draws a clean cockpit-style overlay: center crosshair, deadzone guide rails,
YOLO bounding boxes, QR code polygon & banner, WeDo 2.0 connection status,
battery percentage, bipolar motor power bars, and hub LED indicator.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

from .vision import VisionResult


@dataclass
class HudState:
    wedo_connected: bool = False
    wedo_enabled: bool = True
    wedo_mode: str = "tank"
    battery: Optional[int] = None
    left_motor: int = 0
    right_motor: int = 0
    led_color: str = "blue"
    ws_clients: int = 0
    control_mode: str = "SCRATCH"  # SCRATCH | DEMO | MANUAL
    fps: float = 0.0
    camera_source: str = ""
    camera_paused: bool = False


LED_BGR_MAP = {
    "green": (60, 230, 80),
    "red": (60, 60, 240),
    "blue": (245, 160, 40),
    "yellow": (40, 230, 250),
    "white": (245, 245, 245),
    "off": (90, 90, 90),
}


def _draw_translucent_rect(
    img: np.ndarray,
    pt1: tuple[int, int],
    pt2: tuple[int, int],
    color: tuple[int, int, int] = (18, 22, 28),
    alpha: float = 0.68,
) -> None:
    x1, y1 = max(0, pt1[0]), max(0, pt1[1])
    x2, y2 = min(img.shape[1], pt2[0]), min(img.shape[0], pt2[1])
    if x2 <= x1 or y2 <= y1:
        return
    roi = img[y1:y2, x1:x2]
    overlay = np.full_like(roi, color, dtype=np.uint8)
    cv2.addWeighted(overlay, alpha, roi, 1.0 - alpha, 0.0, roi)


def _draw_motor_bar(
    img: np.ndarray,
    x: int,
    y: int,
    w: int,
    h: int,
    power: int,
    label: str,
) -> None:
    """Draw a bipolar motor power gauge (-100% .. +100%)."""
    cv2.rectangle(img, (x, y), (x + w, y + h), (95, 105, 115), 1)
    mid_x = x + w // 2
    cv2.line(img, (mid_x, y), (mid_x, y + h), (160, 170, 180), 1)

    clamped = max(-100, min(100, int(power)))
    fill_w = int((abs(clamped) / 100.0) * (w // 2 - 2))
    if clamped > 0:
        cv2.rectangle(img, (mid_x + 1, y + 2), (mid_x + 1 + fill_w, y + h - 2), (60, 225, 90), -1)
    elif clamped < 0:
        cv2.rectangle(img, (mid_x - 1 - fill_w, y + 2), (mid_x - 1, y + h - 2), (60, 140, 255), -1)

    text = f"{label}: {clamped:+4d}%"
    cv2.putText(
        img,
        text,
        (x, y - 5),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        (230, 235, 240),
        1,
        cv2.LINE_AA,
    )


def render_hud(
    frame: Optional[np.ndarray],
    vision: Optional[VisionResult],
    state: HudState,
    center_deadzone: int = 15,
    width: int = 640,
    height: int = 480,
) -> np.ndarray:
    """Compose the final HUD image for display in the OpenCV window."""
    if frame is None:
        canvas = np.zeros((height, width, 3), dtype=np.uint8)
        canvas[:] = (24, 28, 34)
        if state.camera_paused:
            cv2.putText(
                canvas,
                "CAMERA OFF (PAUSED)",
                (165, height // 2 - 15),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.78,
                (148, 163, 184),
                2,
                cv2.LINE_AA,
            )
            cv2.putText(
                canvas,
                "Network polling stopped (0% camera CPU)",
                (135, height // 2 + 20),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.52,
                (100, 185, 140),
                1,
                cv2.LINE_AA,
            )
            cv2.putText(
                canvas,
                "Click OFF -> ON button above when camera is ready",
                (105, height // 2 + 50),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.48,
                (140, 150, 160),
                1,
                cv2.LINE_AA,
            )
        else:
            cv2.putText(
                canvas,
                "WAITING FOR CAMERA STREAM...",
                (115, height // 2 - 15),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.75,
                (80, 200, 255),
                2,
                cv2.LINE_AA,
            )
            cv2.putText(
                canvas,
                f"Source: {state.camera_source}",
                (95, height // 2 + 20),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.52,
                (180, 190, 200),
                1,
                cv2.LINE_AA,
            )
            cv2.putText(
                canvas,
                "Check IP Webcam or click ON -> OFF to pause polling",
                (100, height // 2 + 50),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.48,
                (140, 150, 160),
                1,
                cv2.LINE_AA,
            )
    else:
        canvas = frame.copy()

    h, w = canvas.shape[:2]
    cx, cy = w // 2, h // 2

    # 1. Center crosshair and deadzone guide rails
    dz_px = int((center_deadzone / 100.0) * (w / 2.0))
    cv2.line(canvas, (cx - dz_px, 46), (cx - dz_px, h - 68), (80, 95, 110), 1, cv2.LINE_AA)
    cv2.line(canvas, (cx + dz_px, 46), (cx + dz_px, h - 68), (80, 95, 110), 1, cv2.LINE_AA)
    cv2.line(canvas, (cx - 16, cy), (cx + 16, cy), (180, 240, 255), 1, cv2.LINE_AA)
    cv2.line(canvas, (cx, cy - 16), (cx, cy + 16), (180, 240, 255), 1, cv2.LINE_AA)
    cv2.circle(canvas, (cx, cy), 4, (180, 240, 255), 1, cv2.LINE_AA)

    # 2. YOLO & Custom AI bounding boxes and vector to the primary target
    if vision is not None:
        for det in vision.detections:
            x1, y1, x2, y2 = det.bbox
            is_primary = det is vision.primary_detection
            if det.is_custom:
                color = (240, 80, 255)  # Vivid magenta for student-trained Custom AI
                thickness = 3 if is_primary else 2
                label = f"*CUSTOM* {det.name} {int(det.conf * 100)}%"
            else:
                color = (50, 245, 90) if is_primary else (210, 190, 50)
                thickness = 2 if is_primary else 1
                label = f"{det.name} {int(det.conf * 100)}%"

            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, thickness)

            if is_primary:
                label += f" | X:{det.x:+d} SZ:{det.size}%"
                tx = (x1 + x2) // 2
                ty = (y1 + y2) // 2
                cv2.line(canvas, (cx, cy), (tx, ty), color, 1, cv2.LINE_AA)
                cv2.circle(canvas, (tx, ty), 5, color, -1)

            ty_text = max(58, y1 - 8)
            cv2.putText(
                canvas,
                label,
                (x1, ty_text),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.50,
                color,
                2 if is_primary or det.is_custom else 1,
                cv2.LINE_AA,
            )

        # 3. QR code polygon and banner
        if vision.qr_text:
            if vision.qr_polygon is not None and len(vision.qr_polygon) >= 4:
                pts = vision.qr_polygon.reshape((-1, 1, 2))
                cv2.polylines(canvas, [pts], True, (0, 230, 255), 3, cv2.LINE_AA)
            _draw_translucent_rect(canvas, (cx - 125, 48), (cx + 125, 82), (20, 45, 55), 0.80)
            cv2.putText(
                canvas,
                f"QR: {vision.qr_text[:20]}",
                (cx - 110, 71),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.68,
                (0, 235, 255),
                2,
                cv2.LINE_AA,
            )

    # 4. Top telemetry status bar (adaptive for landscape 640x480 and portrait 480x640)
    _draw_translucent_rect(canvas, (0, 0), (w, 42), (14, 18, 24), 0.78)
    compact = w < 560

    if not state.wedo_enabled:
        wedo_str = "WEDO: SIM"
        wedo_col = (200, 190, 90)
    elif state.wedo_connected:
        bat = f" {state.battery}%" if state.battery is not None else ""
        wedo_str = f"WEDO: OK{bat}"
        wedo_col = (70, 240, 100)
    else:
        wedo_str = "WEDO: SCAN" if compact else "WEDO: SCANNING..."
        wedo_col = (70, 180, 255)

    cv2.putText(canvas, wedo_str, (10, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.48 if compact else 0.56, wedo_col, 2, cv2.LINE_AA)

    if not compact:
        mode_str = f"CHASSIS:{state.wedo_mode.upper()}"
        cv2.putText(canvas, mode_str, (200, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (200, 210, 220), 1, cv2.LINE_AA)

    ctrl_col = (60, 230, 255) if state.control_mode == "DEMO" else (210, 220, 230)
    if state.control_mode == "MANUAL":
        ctrl_col = (80, 160, 255)
    cv2.putText(
        canvas,
        f"MODE:{state.control_mode}",
        (165 if compact else 370, 27),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.44 if compact else 0.50,
        ctrl_col,
        2 if state.control_mode != "SCRATCH" else 1,
        cv2.LINE_AA,
    )

    ws_str = f"TW:{state.ws_clients} | {state.fps:4.1f}FPS"
    cv2.putText(canvas, ws_str, (w - (132 if compact else 145), 27), cv2.FONT_HERSHEY_SIMPLEX, 0.43 if compact else 0.46, (185, 200, 215), 1, cv2.LINE_AA)

    # 5. Bottom motor gauges, LED indicator, and keybindings hint
    _draw_translucent_rect(canvas, (0, h - 66), (w, h), (14, 18, 24), 0.78)

    bar_w = 115 if compact else 150
    bar2_x = 142 if compact else 182
    _draw_motor_bar(canvas, 12, h - 42, bar_w, 16, state.left_motor, "L(A)" if compact else "MOTOR L(A)")
    if state.wedo_mode == "tank":
        _draw_motor_bar(canvas, bar2_x, h - 42, bar_w, 16, state.right_motor, "R(B)" if compact else "MOTOR R(B)")
    else:
        cv2.putText(
            canvas,
            "SINGLE_DIFF: REV=TURN",
            (bar2_x, h - 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.42 if compact else 0.46,
            (170, 200, 220),
            1,
            cv2.LINE_AA,
        )

    # SmartHub RGB LED indicator dot
    led_bgr = LED_BGR_MAP.get(state.led_color, (180, 180, 180))
    led_x = w - (120 if compact else 195)
    cv2.circle(canvas, (led_x, h - 35), 8, led_bgr, -1, cv2.LINE_AA)
    cv2.circle(canvas, (led_x, h - 35), 8, (230, 230, 230), 1, cv2.LINE_AA)
    cv2.putText(
        canvas,
        f"LED:{state.led_color.upper()}" if compact else f"LED: {state.led_color.upper()}",
        (led_x + 15, h - 30),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.42 if compact else 0.48,
        (225, 230, 235),
        1,
        cv2.LINE_AA,
    )

    # Keyboard shortcuts footer
    footer = "[SPACE] Stop [M] Demo [WASD] Drive [Q] Quit" if compact else "Keys: [SPACE] E-Stop  [M] Toggle Demo  [W/A/S/D] Manual  [Q] Quit"
    cv2.putText(
        canvas,
        footer,
        (12, h - 8),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.38 if compact else 0.42,
        (150, 165, 180),
        1,
        cv2.LINE_AA,
    )

    return canvas
