"""Computer vision engine: YOLO11n object detection + QR code decoding + Custom Teachable AI.

Outputs:
  - main_object: name of the largest/primary target in view (prioritizes custom-trained objects)
  - objects: list of all currently detected class names (YOLO + custom)
  - qr_text: decoded QR code text with short anti-flicker hold
  - normalized target coordinates:
      target_x    in range -100..+100 (0 = dead center)
      target_size in range    0..100  (object width as % of frame width — distance proxy)
  - custom_scores: live 0..100% match scores for every student-trained class
  - top_matches: top detections (name, conf_pct, is_custom) for the AI X-Ray display
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import torch
from ultralytics import YOLO

if TYPE_CHECKING:
    from .custom_ai import CustomAIEngine

logger = logging.getLogger("rover.vision")


@dataclass
class DetectedObject:
    name: str
    conf: float
    x: int              # -100 .. +100
    size: int           # 0 .. 100 (% of frame width)
    area: float         # bounding box area in pixels
    bbox: Tuple[int, int, int, int]  # (x1, y1, x2, y2)
    is_custom: bool = False


@dataclass
class VisionResult:
    main_object: str = ""
    objects: List[str] = field(default_factory=list)
    qr_text: str = ""
    qr_polygon: Optional[np.ndarray] = None
    target_x: int = 0
    target_size: int = 0
    detections: List[DetectedObject] = field(default_factory=list)
    primary_detection: Optional[DetectedObject] = None
    custom_scores: Dict[str, int] = field(default_factory=dict)
    all_scores: Dict[str, int] = field(default_factory=dict)
    top_matches: List[Dict[str, Any]] = field(default_factory=list)
    center_color: str = ""
    center_hex: str = "#64748b"
    timestamp: float = field(default_factory=time.monotonic)


def classify_center_color(frame: np.ndarray) -> Tuple[str, str]:
    """Sample a small patch at the center crosshair and classify dominant color + hex swatch."""
    if frame is None or frame.size == 0:
        return "", "#64748b"
    h, w = frame.shape[:2]
    r = max(8, min(h, w) // 16)
    cx, cy = w // 2, h // 2
    patch = frame[max(0, cy - r):min(h, cy + r), max(0, cx - r):min(w, cx + r)]
    if patch.size == 0:
        return "", "#64748b"

    # Median BGR for noise immunity
    med_bgr = np.median(patch.reshape(-1, 3), axis=0).astype(np.uint8)
    b, g, red = int(med_bgr[0]), int(med_bgr[1]), int(med_bgr[2])
    hex_col = f"#{red:02x}{g:02x}{b:02x}"

    hsv = cv2.cvtColor(med_bgr.reshape(1, 1, 3), cv2.COLOR_BGR2HSV)[0, 0]
    hue, sat, val = int(hsv[0]), int(hsv[1]), int(hsv[2])

    if val < 52:
        return "black", hex_col
    if sat < 40:
        if val > 185:
            return "white", hex_col
        return "gray", hex_col

    if hue < 8 or hue >= 170:
        return ("pink" if val > 185 and sat < 145 else "red"), hex_col
    if hue < 21:
        return "orange", hex_col
    if hue < 35:
        return "yellow", hex_col
    if hue < 82:
        return "green", hex_col
    if hue < 102:
        return "cyan", hex_col
    if hue < 132:
        return "blue", hex_col
    if hue < 156:
        return "purple", hex_col
    return "pink", hex_col


class VisionEngine:
    """Combines YOLO11, OpenCV QR decoding, and optional student-trained Custom AI."""

    def __init__(
        self,
        model_path: Path,
        device: str = "auto",
        imgsz: int = 320,
        conf_threshold: float = 0.40,
        ignore_classes: Optional[Sequence[str]] = None,
        preferred_classes: Optional[Sequence[str]] = None,
        qr_hold_sec: float = 0.40,
        yolo_every_n_frames: int = 1,
        custom_ai: Optional["CustomAIEngine"] = None,
    ) -> None:
        self.model_path = Path(model_path)
        if not self.model_path.exists():
            raise FileNotFoundError(
                f"YOLO model file not found: {self.model_path}. "
                "Run ./install.sh or check vision.model_path in config.yaml."
            )

        if device == "auto":
            self.device = "cuda:0" if torch.cuda.is_available() else "cpu"
        else:
            self.device = device

        self.imgsz = int(imgsz)
        self.conf_threshold = float(conf_threshold)
        self.ignore_classes = {c.strip().lower() for c in (ignore_classes or []) if c.strip()}
        self.preferred_classes = {c.strip().lower() for c in (preferred_classes or []) if c.strip()}
        self.qr_hold_sec = float(qr_hold_sec)
        self.yolo_every_n_frames = max(1, int(yolo_every_n_frames))
        self.custom_ai = custom_ai

        logger.info("Loading YOLO model: %s (device=%s, imgsz=%d)...", self.model_path, self.device, self.imgsz)
        self.model = YOLO(str(self.model_path))
        self.qr_detector = cv2.QRCodeDetector()

        self._frame_counter = 0
        self._state_by_cam: Dict[str, Dict[str, Any]] = {}

    def _cam_state(self, cam_id: str) -> Dict[str, Any]:
        st = self._state_by_cam.get(cam_id)
        if st is None:
            st = {
                "counter": 0,
                "detections": [],
                "custom_scores": {},
                "yolo_scores": {},
                "qr_text": "",
                "qr_poly": None,
                "qr_ts": 0.0,
            }
            self._state_by_cam[cam_id] = st
        return st

    def _detect_qr(self, frame: np.ndarray, cam_id: str = "cam1") -> Tuple[str, Optional[np.ndarray]]:
        """Detect and decode a QR code in the frame, guarding against OpenCV geometry errors."""
        st = self._cam_state(cam_id)
        now = time.monotonic()
        decoded_text = ""
        polygon: Optional[np.ndarray] = None

        try:
            ok, texts, points, _ = self.qr_detector.detectAndDecodeMulti(frame)
            if ok and texts:
                for idx, txt in enumerate(texts):
                    cleaned = (txt or "").strip()
                    if cleaned:
                        decoded_text = cleaned
                        if points is not None and idx < len(points):
                            polygon = points[idx].astype(np.int32)
                        break
        except cv2.error:
            try:
                txt, pts, _ = self.qr_detector.detectAndDecode(frame)
                cleaned = (txt or "").strip()
                if cleaned:
                    decoded_text = cleaned
                    if pts is not None and len(pts) > 0:
                        polygon = pts[0].astype(np.int32)
            except cv2.error:
                pass

        if decoded_text:
            st["qr_text"] = decoded_text
            st["qr_poly"] = polygon
            st["qr_ts"] = now
            return decoded_text, polygon

        if st["qr_text"] and (now - st["qr_ts"]) <= self.qr_hold_sec:
            return st["qr_text"], st["qr_poly"]

        st["qr_text"] = ""
        st["qr_poly"] = None
        return "", None

    def _detect_yolo(self, frame: np.ndarray) -> Tuple[List[DetectedObject], Dict[str, int]]:
        h, w = frame.shape[:2]
        if w <= 0 or h <= 0:
            return [], {}

        # Run YOLO with a low floor (10%) so Scratch blocks like "confidence > 20%" work even when HUD filter is 40%
        low_floor = min(0.10, self.conf_threshold)
        results = self.model.predict(
            source=frame,
            imgsz=self.imgsz,
            conf=low_floor,
            device=self.device,
            verbose=False,
        )

        detections: List[DetectedObject] = []
        yolo_scores: Dict[str, int] = {}
        if not results:
            return detections, yolo_scores

        res = results[0]
        names = res.names or {}
        if res.boxes is None or len(res.boxes) == 0:
            return detections, yolo_scores

        xyxy_list = res.boxes.xyxy.cpu().numpy()
        conf_list = res.boxes.conf.cpu().numpy()
        cls_list = res.boxes.cls.cpu().numpy()

        half_w = w / 2.0
        for box, conf, cls_id in zip(xyxy_list, conf_list, cls_list):
            cls_name = str(names.get(int(cls_id), f"class_{int(cls_id)}")).strip()
            if cls_name.lower() in self.ignore_classes:
                continue

            pct = int(round(float(conf) * 100.0))
            if pct > yolo_scores.get(cls_name.lower(), 0):
                yolo_scores[cls_name.lower()] = pct

            if float(conf) < self.conf_threshold:
                continue

            x1, y1, x2, y2 = [int(round(v)) for v in box]
            x1 = max(0, min(w - 1, x1))
            x2 = max(0, min(w - 1, x2))
            y1 = max(0, min(h - 1, y1))
            y2 = max(0, min(h - 1, y2))

            bw = max(1, x2 - x1)
            bh = max(1, y2 - y1)
            cx = (x1 + x2) / 2.0

            norm_x = int(round(((cx - half_w) / half_w) * 100.0))
            norm_x = max(-100, min(100, norm_x))

            norm_size = int(round((bw / float(w)) * 100.0))
            norm_size = max(0, min(100, norm_size))

            detections.append(
                DetectedObject(
                    name=cls_name,
                    conf=float(conf),
                    x=norm_x,
                    size=norm_size,
                    area=float(bw * bh),
                    bbox=(x1, y1, x2, y2),
                    is_custom=False,
                )
            )

        detections.sort(key=lambda d: d.area, reverse=True)
        return detections, yolo_scores

    def _run_custom_ai(
        self,
        frame: np.ndarray,
        yolo_detections: List[DetectedObject],
    ) -> Tuple[List[DetectedObject], Dict[str, int]]:
        """Run student-trained Custom AI on center ROI + top YOLO bounding boxes."""
        if self.custom_ai is None or not self.custom_ai.is_trained:
            return [], {}

        h, w = frame.shape[:2]
        side = max(64, int(min(h, w) * 0.62))
        cx1 = max(0, (w - side) // 2)
        cy1 = max(0, (h - side) // 2)
        cx2 = min(w, cx1 + side)
        cy2 = min(h, cy1 + side)
        center_crop = frame[cy1:cy2, cx1:cx2]

        crops: List[np.ndarray] = [center_crop]
        crop_dets: List[Optional[DetectedObject]] = [None]

        # Also evaluate top 3 YOLO object crops to preserve exact X/size tracking for custom items
        for det in yolo_detections[:3]:
            x1, y1, x2, y2 = det.bbox
            if (x2 - x1) >= 24 and (y2 - y1) >= 24:
                crops.append(frame[y1:y2, x1:x2])
                crop_dets.append(det)

        results = self.custom_ai.classify_crops(crops)
        center_pred, center_scores = results[0]

        custom_dets: List[DetectedObject] = []
        merged_scores = dict(center_scores)

        # Match any YOLO boxes first (gives precise bounding box + X offset + distance size!)
        for det, (pred, box_scores) in zip(crop_dets[1:], results[1:]):
            for k, v in box_scores.items():
                if v > merged_scores.get(k, 0):
                    merged_scores[k] = v
            if pred is not None and det is not None:
                custom_dets.append(
                    DetectedObject(
                        name=pred.name,
                        conf=pred.score,
                        x=det.x,
                        size=det.size,
                        area=det.area,
                        bbox=det.bbox,
                        is_custom=True,
                    )
                )

        # If no YOLO box matched, check the center ROI prediction (recognizes toys unknown to YOLO11!)
        if not custom_dets and center_pred is not None:
            bw = cx2 - cx1
            bh = cy2 - cy1
            custom_dets.append(
                DetectedObject(
                    name=center_pred.name,
                    conf=center_pred.score,
                    x=0,
                    size=int(round((bw / float(w)) * 100.0)),
                    area=float(bw * bh),
                    bbox=(cx1, cy1, cx2, cy2),
                    is_custom=True,
                )
            )

        custom_dets.sort(key=lambda d: d.conf, reverse=True)
        return custom_dets, merged_scores

    def _choose_primary(self, detections: List[DetectedObject]) -> Optional[DetectedObject]:
        if not detections:
            return None
        # Student-trained custom objects always take priority when spotted!
        custom = [d for d in detections if d.is_custom]
        if custom:
            return custom[0]
        if self.preferred_classes:
            preferred = [d for d in detections if d.name.lower() in self.preferred_classes]
            if preferred:
                return preferred[0]
        return detections[0]

    def process(self, frame: np.ndarray, cam_id: str = "cam1") -> VisionResult:
        """Process a single BGR frame for cam_id and return YOLO + QR + Custom AI vision telemetry."""
        st = self._cam_state(cam_id)
        st["counter"] += 1
        qr_text, qr_poly = self._detect_qr(frame, cam_id=cam_id)

        if st["counter"] % self.yolo_every_n_frames == 0 or not st["detections"]:
            yolo_dets, yolo_scores = self._detect_yolo(frame)
            custom_dets, custom_scores = self._run_custom_ai(frame, yolo_dets)
            st["detections"] = custom_dets + yolo_dets
            st["custom_scores"] = custom_scores
            st["yolo_scores"] = yolo_scores

        detections = st["detections"]
        custom_scores = st["custom_scores"]
        all_scores = dict(st.get("yolo_scores", {}))
        for k, v in custom_scores.items():
            all_scores[k.lower()] = max(v, all_scores.get(k.lower(), 0))
        primary = self._choose_primary(detections)

        unique_names: List[str] = []
        seen = set()
        for det in detections:
            key = det.name.lower()
            if key not in seen:
                seen.add(key)
                unique_names.append(det.name)

        # Build compact top matches list for the live AI X-Ray panel
        top_matches: List[Dict[str, Any]] = []
        seen_matches = set()
        for det in detections:
            key = (det.name.lower(), det.is_custom)
            if key in seen_matches:
                continue
            seen_matches.add(key)
            top_matches.append(
                {
                    "name": det.name,
                    "conf": int(round(det.conf * 100)),
                    "is_custom": det.is_custom,
                }
            )
            if len(top_matches) >= 5:
                break

        center_color, center_hex = classify_center_color(frame)

        return VisionResult(
            main_object=primary.name if primary else "",
            objects=unique_names,
            qr_text=qr_text,
            qr_polygon=qr_poly,
            target_x=primary.x if primary else 0,
            target_size=primary.size if primary else 0,
            detections=detections,
            primary_detection=primary,
            custom_scores=custom_scores,
            all_scores=all_scores,
            top_matches=top_matches,
            center_color=center_color,
            center_hex=center_hex,
            timestamp=time.monotonic(),
        )
