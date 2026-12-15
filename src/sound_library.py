"""Student Custom Sound Library (microphone recordings & uploaded MP3/WAV/OGG clips).

Stores audio files inside custom_ai/sounds/ so student-recorded voices and sound effects
survive restarts, work 100% offline, and appear automatically in Sound blocks.
"""

from __future__ import annotations

import base64
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("rover.sounds")

ALLOWED_MIME_EXT = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mp4": ".m4a",
}

EXT_MIME = {
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
}


def sanitize_sound_name(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_\- ]+", "", (raw or "").strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("_-").lower()
    return cleaned[:28]


class SoundLibrary:
    """Manages recorded and uploaded custom sound files on disk."""

    def __init__(self, project_root: Path, data_root: Optional[Path] = None) -> None:
        base = Path(data_root) if data_root is not None else Path(project_root)
        self.sounds_dir = base / "custom_ai" / "sounds"
        self.sounds_dir.mkdir(parents=True, exist_ok=True)

    def list_sounds(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        if not self.sounds_dir.exists():
            return items
        for p in sorted(self.sounds_dir.iterdir()):
            if p.is_file() and p.suffix.lower() in EXT_MIME:
                items.append(
                    {
                        "name": p.stem,
                        "filename": p.name,
                        "size_kb": round(p.stat().st_size / 1024.0, 1),
                    }
                )
        return items

    def sound_names(self) -> List[str]:
        return [item["name"] for item in self.list_sounds()]

    def save_sound(self, name: str, data_url: str, filename_hint: str = "") -> Dict[str, Any]:
        clean = sanitize_sound_name(name)
        if not clean:
            raise ValueError("Sound name must contain letters or numbers.")

        ext = ".webm"
        b64 = data_url
        if "," in data_url and data_url.startswith("data:"):
            header, b64 = data_url.split(",", 1)
            mime = header.split(";")[0].removeprefix("data:").strip().lower()
            ext = ALLOWED_MIME_EXT.get(mime, ext)
        elif filename_hint:
            hint_ext = Path(filename_hint).suffix.lower()
            if hint_ext in EXT_MIME:
                ext = hint_ext

        raw = base64.b64decode(b64)
        if len(raw) < 100:
            raise ValueError("Audio clip is empty.")
        if len(raw) > 10 * 1024 * 1024:
            raise ValueError("Audio clip is too large (max 10 MB).")

        # Remove any previous file with the same stem and different extension
        for existing in self.sounds_dir.glob(f"{clean}.*"):
            existing.unlink(missing_ok=True)

        out_path = self.sounds_dir / f"{clean}{ext}"
        out_path.write_bytes(raw)
        logger.info("Saved custom sound '%s' (%s, %.1f KB)", clean, out_path.name, len(raw) / 1024.0)
        return {"ok": True, "name": clean, "filename": out_path.name, "sounds": self.list_sounds()}

    def delete_sound(self, name: str) -> Dict[str, Any]:
        clean = sanitize_sound_name(name)
        for existing in self.sounds_dir.glob(f"{clean}.*"):
            existing.unlink(missing_ok=True)
        return {"ok": True, "deleted": clean, "sounds": self.list_sounds()}

    def resolve_sound(self, name_or_file: str) -> Optional[Tuple[Path, str]]:
        safe = Path(name_or_file).name
        direct = self.sounds_dir / safe
        if direct.exists() and direct.is_file() and direct.suffix.lower() in EXT_MIME:
            return direct, EXT_MIME[direct.suffix.lower()]
        clean = sanitize_sound_name(safe)
        for candidate in self.sounds_dir.glob(f"{clean}.*"):
            if candidate.suffix.lower() in EXT_MIME:
                return candidate, EXT_MIME[candidate.suffix.lower()]
        return None
