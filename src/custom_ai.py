"""Few-Shot Teachable AI Engine (100% offline, ~1-2s training on CPU).

Uses MobileNetV3-Small (from torchvision, ~9.8 MB weights cached in models/) as a
frozen visual feature extractor and trains a calibrated cosine-similarity prototype
classifier on student-captured or uploaded photos.

Features:
  - Works with 1 class OR multiple classes (handles single-object detection cleanly!)
  - Evaluates both YOLO bounding box crops (preserving exact target_x / target_size)
    and a center ROI crop (so even objects unknown to COCO YOLO11 are recognized!)
  - Persists dataset photos in custom_ai/dataset/<class>/ and trained brain in custom_ai/brain.npz
"""

from __future__ import annotations

import base64
import json
import logging
import re
import shutil
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import torch
from torchvision import models

logger = logging.getLogger("rover.custom_ai")

# ImageNet normalization constants for MobileNetV3-Small
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


@dataclass
class CustomPrediction:
    name: str
    score: float        # calibrated confidence 0.0 .. 1.0
    raw_sim: float      # cosine similarity -1.0 .. 1.0


_CYR_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def sanitize_class_name(raw: str) -> str:
    """Keep class names clean, readable, and safe for folder paths (transliterates Cyrillic)."""
    text = (raw or "").strip().lower()
    translit = "".join(_CYR_MAP.get(ch, ch) for ch in text)
    cleaned = re.sub(r"[^a-z0-9_\- ]+", "", translit)
    cleaned = re.sub(r"\s+", "_", cleaned).strip("_-")
    return cleaned[:28]


class CustomAIEngine:
    """Manage student datasets, fast CPU/GPU training, and live custom object inference."""

    def __init__(
        self,
        project_root: Path,
        device: str = "auto",
        sim_threshold: float = 0.62,
        data_root: Optional[Path] = None,
    ) -> None:
        self.project_root = Path(project_root)
        self.models_dir = self.project_root / "models"
        self.weights_path = self.models_dir / "mobilenet_v3_small.pth"

        data_base = Path(data_root) if data_root is not None else self.project_root
        self.custom_dir = data_base / "custom_ai"
        self.dataset_dir = self.custom_dir / "dataset"
        self.brain_path = self.custom_dir / "brain.npz"
        self.meta_path = self.custom_dir / "meta.json"

        self.dataset_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)

        if device == "auto":
            self.device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
        else:
            self.device = torch.device(device)

        self.sim_threshold = float(sim_threshold)

        self._lock = threading.RLock()
        self._backbone: Optional[torch.nn.Module] = None

        # Trained brain tensors (numpy float32 for instant zero-overhead cosine matching)
        self._class_names: List[str] = []
        self._prototypes: Optional[np.ndarray] = None  # (C, D)
        self._sample_embs: Dict[str, np.ndarray] = {}  # name -> (N_i, D)
        self._last_trained_at: Optional[str] = None
        self._last_train_sec: float = 0.0

        self._load_brain()

    @property
    def is_trained(self) -> bool:
        with self._lock:
            return len(self._class_names) > 0 and self._prototypes is not None

    @property
    def class_names(self) -> List[str]:
        with self._lock:
            return list(self._class_names)

    MOBILENET_URL = "https://download.pytorch.org/models/mobilenet_v3_small-047dcff4.pth"

    def _ensure_backbone(self) -> torch.nn.Module:
        """Lazy-load MobileNetV3-Small feature extractor from local offline weights."""
        if self._backbone is not None:
            return self._backbone

        logger.info("Loading Custom AI backbone (MobileNetV3-Small on %s)...", self.device)
        if not self.weights_path.exists():
            logger.info("Downloading MobileNetV3-Small weights once to %s...", self.weights_path)
            tmp_path = self.weights_path.with_suffix(".pth.part")
            urllib.request.urlretrieve(self.MOBILENET_URL, str(tmp_path))
            tmp_path.replace(self.weights_path)

        net = models.mobilenet_v3_small(weights=None)
        state_dict = torch.load(str(self.weights_path), map_location="cpu", weights_only=True)
        net.load_state_dict(state_dict)

        # Replace final classifier with Identity -> outputs 576-dim visual feature vector
        net.classifier = torch.nn.Identity()
        net.eval()
        net.to(self.device)
        self._backbone = net
        return self._backbone

    def _preprocess_bgr(self, img_bgr: np.ndarray) -> torch.Tensor:
        rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (224, 224), interpolation=cv2.INTER_AREA)
        arr = resized.astype(np.float32) / 255.0
        arr = (arr - IMAGENET_MEAN) / IMAGENET_STD
        # HWC -> CHW
        chw = np.transpose(arr, (2, 0, 1))
        return torch.from_numpy(chw)

    def _embed_batch(self, images_bgr: List[np.ndarray]) -> np.ndarray:
        if not images_bgr:
            return np.zeros((0, 576), dtype=np.float32)
        backbone = self._ensure_backbone()
        batch = torch.stack([self._preprocess_bgr(img) for img in images_bgr], dim=0).to(self.device)
        with torch.no_grad():
            feats = backbone(batch)
            feats = torch.nn.functional.normalize(feats, p=2, dim=1)
        return feats.cpu().numpy().astype(np.float32)

    @staticmethod
    def extract_center_crop(frame: np.ndarray, frac: float = 0.62) -> np.ndarray:
        """Extract the centered training/recognition ROI from a rover POV frame."""
        h, w = frame.shape[:2]
        side = int(min(h, w) * frac)
        side = max(64, side)
        cx, cy = w // 2, h // 2
        x1 = max(0, cx - side // 2)
        y1 = max(0, cy - side // 2)
        x2 = min(w, x1 + side)
        y2 = min(h, y1 + side)
        return frame[y1:y2, x1:x2]

    # =========================================================================
    # Dataset Management (Capture / Upload / List / Delete)
    # =========================================================================

    def list_dataset(self) -> List[Dict[str, Any]]:
        """Return every custom class folder with sample count and recent thumbnail filenames."""
        items: List[Dict[str, Any]] = []
        if not self.dataset_dir.exists():
            return items
        for cls_dir in sorted(self.dataset_dir.iterdir()):
            if not cls_dir.is_dir():
                continue
            imgs = sorted(
                [p.name for p in cls_dir.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")],
                reverse=True,
            )
            items.append(
                {
                    "name": cls_dir.name,
                    "count": len(imgs),
                    "trained": cls_dir.name in self._class_names,
                    "thumbs": imgs[:6],
                }
            )
        return items

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "classes": self.list_dataset(),
                "trained_classes": list(self._class_names),
                "is_trained": self.is_trained,
                "last_trained_at": self._last_trained_at,
                "last_train_sec": round(self._last_train_sec, 2),
                "sim_threshold": round(self.sim_threshold, 2),
            }

    def create_class(self, class_name: str) -> Dict[str, Any]:
        """Persist an empty class folder immediately so newly added objects never vanish on refresh."""
        clean = sanitize_class_name(class_name)
        if not clean:
            raise ValueError("Please enter a valid object name (letters or numbers).")
        cls_dir = self.dataset_dir / clean
        cls_dir.mkdir(parents=True, exist_ok=True)
        logger.info("Created custom AI class folder: '%s'", clean)
        return {"ok": True, "class_name": clean, "classes": self.list_dataset()}

    def rename_class(self, old_name: str, new_name: str) -> Dict[str, Any]:
        """Rename an existing custom object class cleanly and re-train if needed."""
        old_clean = sanitize_class_name(old_name)
        new_clean = sanitize_class_name(new_name)
        if not old_clean or not new_clean:
            raise ValueError("Both old and new class names must contain letters or numbers.")
        if old_clean == new_clean:
            return {"ok": True, "class_name": new_clean, "classes": self.list_dataset()}
        old_dir = self.dataset_dir / old_clean
        new_dir = self.dataset_dir / new_clean
        if not old_dir.exists():
            raise ValueError(f"Object '{old_clean}' not found.")
        if new_dir.exists():
            raise ValueError(f"Object '{new_clean}' already exists.")
        old_dir.rename(new_dir)
        with self._lock:
            was_trained = old_clean in self._class_names
        if was_trained:
            try:
                self.train()
            except ValueError:
                self._clear_brain()
        logger.info("Renamed custom AI class '%s' -> '%s'", old_clean, new_clean)
        return {"ok": True, "old_name": old_clean, "class_name": new_clean, "classes": self.list_dataset()}

    def add_captured_frame(self, class_name: str, frame: np.ndarray, crop_mode: str = "center") -> Dict[str, Any]:
        clean = sanitize_class_name(class_name)
        if not clean:
            raise ValueError("Class name must contain letters or numbers.")

        cls_dir = self.dataset_dir / clean
        cls_dir.mkdir(parents=True, exist_ok=True)

        img = self.extract_center_crop(frame) if crop_mode == "center" else frame
        fname = f"cap_{int(time.time() * 1000)}.jpg"
        out_path = cls_dir / fname
        cv2.imwrite(str(out_path), img, [cv2.IMWRITE_JPEG_QUALITY, 90])

        count = len(list(cls_dir.glob("*.jpg"))) + len(list(cls_dir.glob("*.png")))
        logger.info("Captured sample for custom class '%s' (total: %d)", clean, count)
        return {"ok": True, "class_name": clean, "filename": fname, "count": count}

    def add_uploaded_images(self, class_name: str, data_urls: List[str]) -> Dict[str, Any]:
        clean = sanitize_class_name(class_name)
        if not clean:
            raise ValueError("Class name must contain letters or numbers.")

        cls_dir = self.dataset_dir / clean
        cls_dir.mkdir(parents=True, exist_ok=True)

        saved = 0
        for idx, item in enumerate(data_urls):
            if not isinstance(item, str) or not item.strip():
                continue
            b64 = item.split(",", 1)[1] if "," in item else item
            try:
                raw = base64.b64decode(b64)
                arr = np.frombuffer(raw, dtype=np.uint8)
                img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if img is None:
                    continue
                # Resize oversized smartphone photos to max 640px for compact disk storage
                h, w = img.shape[:2]
                max_side = max(h, w)
                if max_side > 640:
                    scale = 640.0 / max_side
                    img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
                fname = f"upl_{int(time.time() * 1000)}_{idx}.jpg"
                cv2.imwrite(str(cls_dir / fname), img, [cv2.IMWRITE_JPEG_QUALITY, 90])
                saved += 1
            except Exception as exc:
                logger.debug("Skipping invalid uploaded image: %s", exc)

        count = len([p for p in cls_dir.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")])
        logger.info("Uploaded %d sample(s) for custom class '%s' (total: %d)", saved, clean, count)
        return {"ok": True, "class_name": clean, "saved": saved, "count": count}

    def delete_class(self, class_name: str) -> Dict[str, Any]:
        clean = sanitize_class_name(class_name)
        cls_dir = self.dataset_dir / clean
        if cls_dir.exists() and cls_dir.is_dir():
            shutil.rmtree(cls_dir)
        # Re-train remaining classes or clear brain cleanly
        remaining = [d for d in self.dataset_dir.iterdir() if d.is_dir()]
        if remaining:
            try:
                self.train()
            except ValueError:
                self._clear_brain()
        else:
            self._clear_brain()
        return {"ok": True, "deleted": clean}

    def get_sample_path(self, class_name: str, filename: str) -> Optional[Path]:
        clean = sanitize_class_name(class_name)
        safe_name = Path(filename).name
        p = self.dataset_dir / clean / safe_name
        return p if p.exists() and p.is_file() else None

    # =========================================================================
    # Fast Transfer-Learning Training (~1s on CPU)
    # =========================================================================

    def _clear_brain(self) -> None:
        with self._lock:
            self._class_names = []
            self._prototypes = None
            self._sample_embs = {}
            self._last_trained_at = None
            if self.brain_path.exists():
                self.brain_path.unlink()
            if self.meta_path.exists():
                self.meta_path.unlink()

    def train(self) -> Dict[str, Any]:
        t0 = time.monotonic()
        class_dirs = sorted([d for d in self.dataset_dir.iterdir() if d.is_dir()])

        new_names: List[str] = []
        prototypes: List[np.ndarray] = []
        sample_embs: Dict[str, np.ndarray] = {}
        total_images = 0

        for cls_dir in class_dirs:
            imgs: List[np.ndarray] = []
            for p in sorted(cls_dir.iterdir()):
                if p.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
                    continue
                im = cv2.imread(str(p))
                if im is not None:
                    imgs.append(im)
                    # Horizontal flip augmentation doubles viewpoint robustness for free
                    imgs.append(cv2.flip(im, 1))

            if not imgs:
                continue

            embs = self._embed_batch(imgs)
            proto = embs.mean(axis=0)
            norm = float(np.linalg.norm(proto))
            if norm > 1e-6:
                proto = proto / norm

            new_names.append(cls_dir.name)
            prototypes.append(proto.astype(np.float32))
            sample_embs[cls_dir.name] = embs
            total_images += len(imgs) // 2

        if not new_names:
            self._clear_brain()
            raise ValueError("No training photos found. Capture or upload at least 1 class first.")

        proto_mat = np.stack(prototypes, axis=0)
        elapsed = time.monotonic() - t0
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")

        with self._lock:
            self._class_names = new_names
            self._prototypes = proto_mat
            self._sample_embs = sample_embs
            self._last_trained_at = now_str
            self._last_train_sec = elapsed
            self._save_brain()

        logger.info(
            "Custom AI trained on %d class(es), %d photos in %.2fs: %s",
            len(new_names),
            total_images,
            elapsed,
            ", ".join(new_names),
        )
        return {
            "ok": True,
            "classes": new_names,
            "total_photos": total_images,
            "train_sec": round(elapsed, 2),
        }

    def _save_brain(self) -> None:
        if self._prototypes is None or not self._class_names:
            return
        save_dict: Dict[str, np.ndarray] = {"prototypes": self._prototypes}
        for idx, name in enumerate(self._class_names):
            save_dict[f"samples_{idx}"] = self._sample_embs[name]
        np.savez_compressed(str(self.brain_path), **save_dict)
        meta = {
            "classes": self._class_names,
            "last_trained_at": self._last_trained_at,
            "last_train_sec": self._last_train_sec,
        }
        self.meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    def _load_brain(self) -> None:
        if not self.brain_path.exists() or not self.meta_path.exists():
            return
        try:
            meta = json.loads(self.meta_path.read_text(encoding="utf-8"))
            names = list(meta.get("classes", []))
            if not names:
                return
            npz = np.load(str(self.brain_path))
            protos = npz["prototypes"].astype(np.float32)
            samples: Dict[str, np.ndarray] = {}
            for idx, name in enumerate(names):
                samples[name] = npz[f"samples_{idx}"].astype(np.float32)
            self._class_names = names
            self._prototypes = protos
            self._sample_embs = samples
            self._last_trained_at = meta.get("last_trained_at")
            self._last_train_sec = float(meta.get("last_train_sec", 0.0))
            logger.info("Loaded saved Custom AI brain (%d classes: %s)", len(names), ", ".join(names))
        except Exception as exc:
            logger.warning("Could not load saved Custom AI brain: %s", exc)

    # =========================================================================
    # Live Inference (Cosine Prototype + Top-K Nearest Sample Blend)
    # =========================================================================

    def _score_embedding(self, emb: np.ndarray) -> Tuple[Optional[CustomPrediction], Dict[str, int]]:
        with self._lock:
            if not self._class_names or self._prototypes is None:
                return None, {}

            proto_sims = self._prototypes @ emb  # (C,)
            scores_pct: Dict[str, int] = {}
            best_name = ""
            best_raw = -1.0

            for idx, name in enumerate(self._class_names):
                p_sim = float(proto_sims[idx])
                s_embs = self._sample_embs.get(name)
                if s_embs is not None and len(s_embs) > 0:
                    sims = s_embs @ emb
                    k = min(3, len(sims))
                    top_k_sim = float(np.mean(np.sort(sims)[-k:]))
                    blended = 0.55 * p_sim + 0.45 * top_k_sim
                else:
                    blended = p_sim

                # Calibrate raw cosine similarity (~0.25..0.95) into intuitive 0..100% meter
                pct = int(round(max(0.0, min(100.0, ((blended - 0.25) / 0.65) * 100.0))))
                scores_pct[name] = pct

                if blended > best_raw:
                    best_raw = blended
                    best_name = name

            # Ignore explicit "background" class as a positive detection target
            if best_name == "background":
                return None, scores_pct

            if best_raw >= self.sim_threshold:
                conf = max(0.0, min(1.0, (best_raw - 0.25) / 0.65))
                return CustomPrediction(name=best_name, score=conf, raw_sim=best_raw), scores_pct

            return None, scores_pct

    def classify_crops(self, crops_bgr: List[np.ndarray]) -> List[Tuple[Optional[CustomPrediction], Dict[str, int]]]:
        """Batch-classify multiple BGR crops in a single fast forward pass."""
        if not self.is_trained or not crops_bgr:
            return [(None, {}) for _ in crops_bgr]
        embs = self._embed_batch(crops_bgr)
        return [self._score_embedding(e) for e in embs]
